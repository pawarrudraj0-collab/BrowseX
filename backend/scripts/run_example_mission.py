r"""Credential-free deterministic 3-source comparison example mission for BrowseX.

Runs the real AgentOrchestrator, ActionPolicy, PermissionEngine, ResearchVerifier,
ResearchReportGenerator, and SQLite persistence using deterministic local fixtures
so judges and developers can replay a complete 3-source research trace with zero
Gemini or Groq API keys.

Usage:
    backend\.venv\Scripts\python.exe backend\scripts\run_example_mission.py
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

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
from app.research.schemas import (
    EvidenceSnippet,
    MissingData,
    ResearchFinding,
    SourceRecord,
)

DEMO_COURSES: list[dict[str, str]] = [
    {
        "source_id": "src_1",
        "step_id": "step_1",
        "url": "https://courses.example.org/python-foundations",
        "title": "Python Foundations",
        "entity": "Python Foundations",
        "duration": "8 weeks",
        "price": "Free to audit ($49 certificate)",
        "curriculum": "Variables, control flow, functions, OOP, and unit testing",
        "beginner_suitability": "No prior programming experience required",
    },
    {
        "source_id": "src_2",
        "step_id": "step_2",
        "url": "https://academy.example.org/python-bootcamp",
        "title": "Practical Python Bootcamp",
        "entity": "Practical Python Bootcamp",
        "duration": "12 weeks",
        "price": "$199 one-time",
        "curriculum": "Data structures, APIs, SQL, Flask, and automation projects",
        "beginner_suitability": "Designed for complete beginners with guided labs",
    },
    {
        "source_id": "src_3",
        "step_id": "step_3",
        "url": "https://learn.example.org/python-for-all",
        "title": "Python for Everyone",
        "entity": "Python for Everyone",
        "duration": "6 weeks",
        "price": "$39 per month",
        "curriculum": "Syntax basics, files, JSON, web scraping, and data analysis",
        "beginner_suitability": "Beginner-friendly pace with zero prerequisites",
    },
]


def _page_text(course: dict[str, str]) -> str:
    return (
        f"{course['entity']} — "
        f"Duration: {course['duration']}. "
        f"Price: {course['price']}. "
        f"Curriculum: {course['curriculum']}. "
        f"Beginner suitability: {course['beginner_suitability']}."
    )


class DeterministicPlanner:
    """Returns a structured 3-source comparison plan with no external API calls."""

    async def generate_plan(self, request: object) -> tuple[ResearchPlan, PlannerMetadata]:
        plan = ResearchPlan(
            original_objective=(
                "Find three suitable online courses for learning Python. "
                "Compare their duration, price, curriculum, and beginner suitability."
            ),
            objective_summary="Compare three online Python courses across four verified criteria.",
            topic="Python Programming Online Courses",
            intent="comparison",
            target_source_count=3,
            criteria=[
                ResearchCriteria(name="duration", description="Course length", expected_data_type="text"),
                ResearchCriteria(name="price", description="Tuition or cost", expected_data_type="currency"),
                ResearchCriteria(name="curriculum", description="Core topics covered", expected_data_type="text"),
                ResearchCriteria(
                    name="beginner_suitability",
                    description="Suitability for beginners",
                    expected_data_type="text",
                ),
            ],
            sources=[
                ResearchSource(
                    source_id=c["source_id"],
                    purpose=f"Inspect {c['entity']} syllabus and pricing",
                    suggested_search_query=c["url"],
                )
                for c in DEMO_COURSES
            ],
            steps=[
                ResearchStep(
                    step_id=c["step_id"],
                    description=f"Navigate to {c['entity']} and collect verified criteria.",
                    source_id=c["source_id"],
                    expected_information="duration, price, curriculum, beginner suitability",
                    success_condition="duration price curriculum beginner",
                )
                for c in DEMO_COURSES
            ],
            verification_requirements=[
                VerificationRequirement(
                    requirement="All claims must match verbatim observed text.",
                    validation_method="exact_substring_match",
                )
            ],
            completion_conditions=[
                "All three Python course sources visited and verified across all four criteria."
            ],
        )
        return plan, PlannerMetadata(model="deterministic-replay", retries_used=0)


class DeterministicDecisionEngine(AgentDecisionEngine):
    """Proposes the next unvisited demo course URL deterministically."""

    def __init__(self) -> None:
        super().__init__(client=None)
        self._by_step = {c["step_id"]: c for c in DEMO_COURSES}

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
        course = self._by_step[current_step.step_id] if current_step else DEMO_COURSES[0]
        return ActionProposal(
            action_type="NAVIGATE",
            target=course["url"],
            reason=f"Visit {course['entity']} to gather verified comparison evidence.",
            expected_outcome="Duration, price, curriculum, and beginner suitability visible.",
            associated_research_step=course["step_id"],
        )


class DeterministicSession:
    session_id = "demo_session_01"

    def is_alive(self) -> bool:
        return True


class DeterministicSessionManager:
    async def create_session(self, **kwargs) -> DeterministicSession:
        return DeterministicSession()

    async def close_session(self, session_id: str) -> None:
        return None


class DeterministicBrowserExecutor:
    """Replays navigation and observation across the 3 deterministic course fixtures."""

    def __init__(self) -> None:
        self._by_url = {c["url"]: c for c in DEMO_COURSES}
        self._current_url = "about:blank"

    async def navigate(self, session, request) -> NavigateResponse:
        self._current_url = request.url
        course = self._by_url[request.url]
        return NavigateResponse(
            session_id=session.session_id,
            requested_url=request.url,
            final_url=request.url,
            title=course["title"],
            http_status=200,
        )

    async def observe(self, session) -> PageObservation:
        course = self._by_url[self._current_url]
        return PageObservation(
            session_id=session.session_id,
            url=course["url"],
            title=course["title"],
            visible_text=_page_text(course),
            text_truncated=False,
            metadata=PageMetadata(description=f"Official page for {course['entity']}"),
            interactive_elements=[],
            elements_truncated=False,
            observed_at=datetime.now(timezone.utc),
        )

    async def capture_screenshot(self, session, request):
        return None


class DeterministicExtractor:
    """Produces verbatim-backed findings strictly from the replayed observation text."""

    last_fallback_event = None

    def __init__(self) -> None:
        self._by_url = {c["url"]: c for c in DEMO_COURSES}

    async def extract(
        self,
        task_id: str,
        source: SourceRecord,
        observation: PageObservation,
        plan: ResearchPlan | None = None,
    ) -> tuple[list[ResearchFinding], list[EvidenceSnippet], list[MissingData]]:
        course = self._by_url[observation.url]
        text = observation.visible_text
        mapping = [
            ("duration", course["duration"], f"Duration: {course['duration']}."),
            ("price", course["price"], f"Price: {course['price']}."),
            ("curriculum", course["curriculum"], f"Curriculum: {course['curriculum']}."),
            (
                "beginner_suitability",
                course["beginner_suitability"],
                f"Beginner suitability: {course['beginner_suitability']}.",
            ),
        ]
        findings: list[ResearchFinding] = []
        snippets: list[EvidenceSnippet] = []
        for field_name, value, quote in mapping:
            offset = text.find(quote)
            assert offset != -1, f"Fixture quote missing from text: {quote}"
            snip = EvidenceSnippet(
                source_id=source.source_id,
                task_id=task_id,
                verbatim_quote=quote,
                offset_start=offset,
                offset_end=offset + len(quote),
            )
            snippets.append(snip)
            findings.append(
                ResearchFinding(
                    task_id=task_id,
                    source_id=source.source_id,
                    entity_name=course["entity"],
                    field_name=field_name,
                    value=value,
                    confidence=1.0,
                    evidence_snippet_id=snip.snippet_id,
                    verbatim_quote=quote,
                    verification_status="unverified",
                )
            )
        return findings, snippets, []


async def run_demo() -> Path:
    output_path = REPO_ROOT / "traces" / "demo_3course_comparison.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        db = TaskDatabase(Path(tmp_dir) / "demo_browsex.db")
        orchestrator = AgentOrchestrator(
            db=db,
            planner_service=DeterministicPlanner(),  # type: ignore[arg-type]
            browser_session_manager=DeterministicSessionManager(),  # type: ignore[arg-type]
            browser_executor=DeterministicBrowserExecutor(),  # type: ignore[arg-type]
            decision_engine=DeterministicDecisionEngine(),
        )
        orchestrator.extractor = DeterministicExtractor()  # type: ignore[assignment]

        # Allow deterministic example.org URLs without external DNS resolution
        with patch.object(url_policy, "validate_navigation_url", side_effect=lambda u: u):
            task = await orchestrator.create_task(
                CreateTaskRequest(
                    objective=(
                        "Find three suitable online courses for learning Python. "
                        "Compare their duration, price, curriculum, and beginner suitability."
                    ),
                    preferred_source_count=3,
                    comparison_criteria=[
                        "duration",
                        "price",
                        "curriculum",
                        "beginner_suitability",
                    ],
                )
            )

            for _ in range(50):
                await asyncio.sleep(0.1)
                current = orchestrator.get_task(task.task_id)
                if current.status in ("completed", "partial", "failed", "cancelled"):
                    break

        final_task = orchestrator.get_task(task.task_id)
        trace = orchestrator.export_task_trace(task.task_id, write_to_disk=False)
        report = orchestrator.get_task_report(task.task_id)

        payload = trace.model_dump(mode="json")
        payload["demo_replay"] = True
        payload["report_completion_status"] = report.completion_status if report else None

        output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        # Clean up auto-exported temp-id trace if created
        auto_trace = REPO_ROOT / "traces" / f"{task.task_id}.json"
        if auto_trace.exists() and auto_trace != output_path:
            auto_trace.unlink(missing_ok=True)

        print(f"Status: {final_task.status} ({final_task.current_state})")
        print(f"Sources: {len(trace.sources)} | Findings: {len(trace.findings)} | Actions: {trace.action_count}")
        print(f"Report status: {report.completion_status if report else 'none'}")
        print(f"Redaction verified: {trace.redaction_verified}")
        print(f"Saved trace: {output_path}")
        return output_path


if __name__ == "__main__":
    asyncio.run(run_demo())
