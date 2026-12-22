"""Unit tests for the completion verification gate and report failure handling."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from app.agent.decision import AgentDecisionEngine
from app.agent.orchestrator import AgentOrchestrator
from app.agent.persistence import TaskDatabase
from app.agent.schemas import ActionProposal, CreateTaskRequest
from app.browser import url_policy
from app.browser.schemas import NavigateResponse, PageMetadata, PageObservation
from app.planner.schemas import (
    PlannerMetadata,
    ResearchCriteria,
    ResearchPlan,
    ResearchSource,
    ResearchStep,
    VerificationRequirement,
)
from app.research.schemas import EvidenceSnippet, MissingData, ResearchFinding, SourceRecord


def _build_plan(courses: list[dict[str, str]], target_source_count: int) -> ResearchPlan:
    return ResearchPlan(
        original_objective="Compare online Python courses on duration and price.",
        objective_summary="Compare Python courses across duration and price.",
        topic="Python Courses",
        intent="comparison",
        target_source_count=target_source_count,
        criteria=[
            ResearchCriteria(name="duration", description="Course length", expected_data_type="text"),
            ResearchCriteria(name="price", description="Course cost", expected_data_type="currency"),
        ],
        sources=[
            ResearchSource(
                source_id=c["source_id"],
                purpose=c["entity"],
                suggested_search_query=c["url"],
            )
            for c in courses
        ],
        steps=[
            ResearchStep(
                step_id=c["step_id"],
                description=f"Inspect {c['entity']}",
                source_id=c["source_id"],
                expected_information="duration price",
                success_condition="duration price",
            )
            for c in courses
        ],
        verification_requirements=[
            VerificationRequirement(requirement="verbatim", validation_method="exact_match")
        ],
        completion_conditions=["All requested courses compared across duration and price."],
    )


class _StubPlanner:
    def __init__(self, plan: ResearchPlan) -> None:
        self._plan = plan

    async def generate_plan(self, request: object) -> tuple[ResearchPlan, PlannerMetadata]:
        return self._plan, PlannerMetadata(model="stub-planner", retries_used=0)


class _StubSession:
    session_id = "sess_gate_test"

    def is_alive(self) -> bool:
        return True


class _StubSessionManager:
    async def create_session(self, **kwargs) -> _StubSession:
        return _StubSession()

    async def close_session(self, session_id: str) -> None:
        return None


class _StubExecutor:
    def __init__(self, courses: list[dict[str, str]]) -> None:
        self._by_url = {c["url"]: c for c in courses}
        self._current_url = "about:blank"

    async def navigate(self, session, request) -> NavigateResponse:
        self._current_url = request.url
        c = self._by_url[request.url]
        return NavigateResponse(
            session_id=session.session_id,
            requested_url=request.url,
            final_url=request.url,
            title=c["entity"],
            http_status=200,
        )

    async def observe(self, session) -> PageObservation:
        c = self._by_url[self._current_url]
        text = f"{c['entity']} — Duration: {c['duration']}. Price: {c['price']}."
        return PageObservation(
            session_id=session.session_id,
            url=c["url"],
            title=c["entity"],
            visible_text=text,
            text_truncated=False,
            metadata=PageMetadata(),
            interactive_elements=[],
            elements_truncated=False,
            observed_at=datetime.now(timezone.utc),
        )

    async def capture_screenshot(self, session, request):
        return None


class _StubDecision(AgentDecisionEngine):
    def __init__(self, courses: list[dict[str, str]]) -> None:
        super().__init__(client=None)
        self._by_step = {c["step_id"]: c for c in courses}

    async def propose_next_action(
        self,
        objective,
        plan,
        current_step,
        current_observation,
        recent_actions,
        remaining_budget,
        visited_urls=None,
    ) -> ActionProposal:
        c = self._by_step[current_step.step_id] if current_step else next(iter(self._by_step.values()))
        return ActionProposal(
            action_type="NAVIGATE",
            target=c["url"],
            reason=f"Visit {c['entity']}",
            expected_outcome="Duration and price visible",
            associated_research_step=c["step_id"],
        )


class _StubExtractor:
    last_fallback_event = None

    def __init__(self, courses: list[dict[str, str]], emit_findings: bool = True) -> None:
        self._by_url = {c["url"]: c for c in courses}
        self._emit_findings = emit_findings

    async def extract(
        self,
        task_id: str,
        source: SourceRecord,
        observation: PageObservation,
        plan: ResearchPlan | None = None,
    ) -> tuple[list[ResearchFinding], list[EvidenceSnippet], list[MissingData]]:
        if not self._emit_findings:
            return [], [], []
        c = self._by_url[observation.url]
        text = observation.visible_text
        findings: list[ResearchFinding] = []
        snippets: list[EvidenceSnippet] = []
        for field_name, val, quote in [
            ("duration", c["duration"], f"Duration: {c['duration']}."),
            ("price", c["price"], f"Price: {c['price']}."),
        ]:
            off = text.find(quote)
            snip = EvidenceSnippet(
                source_id=source.source_id,
                task_id=task_id,
                verbatim_quote=quote,
                offset_start=off,
                offset_end=off + len(quote),
            )
            snippets.append(snip)
            findings.append(
                ResearchFinding(
                    task_id=task_id,
                    source_id=source.source_id,
                    entity_name=c["entity"],
                    field_name=field_name,
                    value=val,
                    confidence=1.0,
                    evidence_snippet_id=snip.snippet_id,
                    verbatim_quote=quote,
                    verification_status="unverified",
                )
            )
        return findings, snippets, []


async def _wait_terminal(orch: AgentOrchestrator, task_id: str):
    for _ in range(60):
        await asyncio.sleep(0.05)
        cur = orch.get_task(task_id)
        if cur.status in ("completed", "partial", "failed", "cancelled"):
            return cur
    return orch.get_task(task_id)


@pytest.mark.asyncio
async def test_early_stop_with_missing_sources_marks_partial(tmp_path: Path) -> None:
    """Only 1 source gathered for a 3-course comparison must transition to PARTIAL, not COMPLETED."""
    one_course = [
        {
            "source_id": "src_1",
            "step_id": "step_1",
            "url": "https://courses.example.org/c1",
            "entity": "Course One",
            "duration": "6 weeks",
            "price": "$49",
        }
    ]
    plan = _build_plan(one_course, target_source_count=3)
    orch = AgentOrchestrator(
        db=TaskDatabase(tmp_path / "gate_partial.db"),
        planner_service=_StubPlanner(plan),  # type: ignore[arg-type]
        browser_session_manager=_StubSessionManager(),  # type: ignore[arg-type]
        browser_executor=_StubExecutor(one_course),  # type: ignore[arg-type]
        decision_engine=_StubDecision(one_course),
    )
    orch.extractor = _StubExtractor(one_course, emit_findings=True)  # type: ignore[assignment]

    with patch.object(url_policy, "validate_navigation_url", side_effect=lambda u: u):
        task = await orch.create_task(
            CreateTaskRequest(
                objective="Compare three online Python courses on duration and price.",
                preferred_source_count=3,
            )
        )
        final = await _wait_terminal(orch, task.task_id)

    assert final.status == "partial"
    assert final.current_state == "PARTIAL"
    assert final.error_summary is not None
    assert "1/3" in final.error_summary

    events = orch.get_task_events(task.task_id, limit=100, offset=0).events
    event_types = [e.event_type for e in events]
    assert "COMPLETION_GATE_EVALUATED" in event_types
    assert "TASK_PARTIAL" in event_types
    assert "TASK_COMPLETED" not in event_types


@pytest.mark.asyncio
async def test_report_generation_exception_marks_failed_not_completed(tmp_path: Path) -> None:
    """When report generation raises and no verified evidence exists, task MUST be FAILED."""
    one_course = [
        {
            "source_id": "src_1",
            "step_id": "step_1",
            "url": "https://courses.example.org/c1",
            "entity": "Course One",
            "duration": "6 weeks",
            "price": "$49",
        }
    ]
    plan = _build_plan(one_course, target_source_count=1)
    orch = AgentOrchestrator(
        db=TaskDatabase(tmp_path / "gate_report_fail.db"),
        planner_service=_StubPlanner(plan),  # type: ignore[arg-type]
        browser_session_manager=_StubSessionManager(),  # type: ignore[arg-type]
        browser_executor=_StubExecutor(one_course),  # type: ignore[arg-type]
        decision_engine=_StubDecision(one_course),
    )
    orch.extractor = _StubExtractor(one_course, emit_findings=False)  # type: ignore[assignment]

    with (
        patch.object(url_policy, "validate_navigation_url", side_effect=lambda u: u),
        patch.object(
            orch.report_generator,
            "generate_report",
            side_effect=RuntimeError("Report boom with key AIzaSyD-FakeSecretKey123456789012345"),
        ),
    ):
        task = await orch.create_task(
            CreateTaskRequest(
                objective="Compare one online Python course on duration and price.",
                preferred_source_count=1,
            )
        )
        final = await _wait_terminal(orch, task.task_id)

    assert final.status == "failed"
    assert final.current_state == "FAILED"
    assert final.error_summary is not None
    assert "Report generation failed" in final.error_summary
    assert "AIzaSyD-" not in final.error_summary

    events = orch.get_task_events(task.task_id, limit=100, offset=0).events
    event_types = [e.event_type for e in events]
    assert "REPORT_GENERATION_FAILED" in event_types
    assert "TASK_FAILED" in event_types
    assert "TASK_COMPLETED" not in event_types


@pytest.mark.asyncio
async def test_full_criteria_coverage_marks_completed(tmp_path: Path) -> None:
    """Visiting all 3 sources and verifying all requested criteria reaches COMPLETED."""
    three_courses = [
        {
            "source_id": "src_1",
            "step_id": "step_1",
            "url": "https://courses.example.org/c1",
            "entity": "Course One",
            "duration": "6 weeks",
            "price": "$49",
        },
        {
            "source_id": "src_2",
            "step_id": "step_2",
            "url": "https://courses.example.org/c2",
            "entity": "Course Two",
            "duration": "8 weeks",
            "price": "$79",
        },
        {
            "source_id": "src_3",
            "step_id": "step_3",
            "url": "https://courses.example.org/c3",
            "entity": "Course Three",
            "duration": "12 weeks",
            "price": "$199",
        },
    ]
    plan = _build_plan(three_courses, target_source_count=3)
    orch = AgentOrchestrator(
        db=TaskDatabase(tmp_path / "gate_complete.db"),
        planner_service=_StubPlanner(plan),  # type: ignore[arg-type]
        browser_session_manager=_StubSessionManager(),  # type: ignore[arg-type]
        browser_executor=_StubExecutor(three_courses),  # type: ignore[arg-type]
        decision_engine=_StubDecision(three_courses),
    )
    orch.extractor = _StubExtractor(three_courses, emit_findings=True)  # type: ignore[assignment]

    with patch.object(url_policy, "validate_navigation_url", side_effect=lambda u: u):
        task = await orch.create_task(
            CreateTaskRequest(
                objective="Compare three online Python courses on duration and price.",
                preferred_source_count=3,
            )
        )
        final = await _wait_terminal(orch, task.task_id)

    assert final.status == "completed"
    assert final.current_state == "COMPLETED"

    events = orch.get_task_events(task.task_id, limit=100, offset=0).events
    event_types = [e.event_type for e in events]
    assert "COMPLETION_GATE_EVALUATED" in event_types
    assert "TASK_COMPLETED" in event_types
    gate_evt = next(e for e in events if e.event_type == "COMPLETION_GATE_EVALUATED")
    assert gate_evt.data["passed"] is True
    assert gate_evt.data["coverage"]["sources_gathered"] == 3
