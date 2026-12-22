import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
import pytest

from app.agent.action_policy import ActionPolicy, PolicyContext
from app.agent.decision import AgentDecisionEngine
from app.agent.exceptions import (
    ActionExecutionError,
    ActionPolicyViolationError,
    InvalidStateTransitionError,
    TaskLimitExceededError,
    TaskNotFoundError,
)
from app.agent.orchestrator import AgentOrchestrator
from app.agent.persistence import TaskDatabase
from app.agent.recovery import RecoveryManager
from app.agent.schemas import (
    ActionProposal,
    AgentAction,
    CreateTaskRequest,
    ResearchProgress,
    TaskEvent,
)
from app.agent.state import AgentState, AgentStateMachine
from app.browser.executor import BrowserExecutor
from app.browser.runtime import BrowserRuntime
from app.browser.schemas import InteractiveElement, PageMetadata, PageObservation
from app.browser.session import BrowserSessionManager
from app.core.config import settings
from app.main import create_app
from app.planner.schemas import (
    GeminiPlanDraft,
    ResearchCriteria,
    ResearchPlan,
    ResearchSource,
    ResearchStep,
    VerificationRequirement,
)
from app.planner.service import GeminiPlannerService

SAMPLE_PLAN_DICT = {
    "objective_summary": "Compare 2 Python online courses.",
    "topic": "Python Courses",
    "intent": "Comparison",
    "target_source_count": 2,
    "criteria": [
        {"name": "Price", "description": "Cost", "required": True, "expected_data_type": "currency"},
        {"name": "Duration", "description": "Hours", "required": True, "expected_data_type": "string"},
    ],
    "sources": [
        {"source_id": "src_1", "purpose": "Test Course 1", "suggested_search_query": "course 1 python"},
        {"source_id": "src_2", "purpose": "Test Course 2", "suggested_search_query": "course 2 python"},
    ],
    "steps": [
        {
            "step_id": "step_1",
            "description": "Inspect Course 1 page",
            "source_id": "src_1",
            "expected_information": "Pricing details",
            "success_condition": "Pricing visible",
        },
        {
            "step_id": "step_2",
            "description": "Inspect Course 2 page",
            "source_id": "src_2",
            "expected_information": "Duration details",
            "success_condition": "Duration visible",
        },
    ],
    "verification_requirements": [
        {"requirement": "Verify price", "validation_method": "Check page header"}
    ],
    "completion_conditions": [
        "Verified pricing and duration for both courses.",
    ],
}


def _create_mock_planner(plan_dict: dict[str, object] | None = None) -> GeminiPlannerService:
    draft = GeminiPlanDraft(**(plan_dict or SAMPLE_PLAN_DICT))
    plan = ResearchPlan(
        original_objective="Find two suitable online courses for learning Python.",
        objective_summary=draft.objective_summary,
        topic=draft.topic,
        intent=draft.intent,
        target_source_count=draft.target_source_count,
        criteria=draft.criteria,
        sources=draft.sources,
        steps=draft.steps,
        verification_requirements=draft.verification_requirements,
        completion_conditions=draft.completion_conditions,
    )
    service = MagicMock(spec=GeminiPlannerService)
    service.generate_plan = AsyncMock(return_value=(plan, MagicMock(model="gemini-2.5-flash")))
    service.is_configured = True
    return service


# ==========================================
# 1. State Machine Tests
# ==========================================


def test_state_machine_valid_transitions() -> None:
    sm = AgentStateMachine()
    assert sm.current_state == AgentState.IDLE
    assert not sm.is_terminal

    sm.transition(AgentState.VALIDATING, "Validate input")
    assert sm.current_state == AgentState.VALIDATING

    sm.transition(AgentState.PLANNING, "Plan with Gemini")
    assert sm.current_state == AgentState.PLANNING

    sm.transition(AgentState.POLICY_CHECK, "Check policy")
    assert sm.current_state == AgentState.POLICY_CHECK

    sm.transition(AgentState.EXECUTING, "Execute action")
    assert sm.current_state == AgentState.EXECUTING

    sm.transition(AgentState.OBSERVING, "Observe page")
    assert sm.current_state == AgentState.OBSERVING

    sm.transition(AgentState.VERIFYING, "Verify step outcome")
    assert sm.current_state == AgentState.VERIFYING

    sm.transition(AgentState.REPORTING, "Synthesize report")
    assert sm.current_state == AgentState.REPORTING

    sm.transition(AgentState.COMPLETED, "Done")
    assert sm.current_state == AgentState.COMPLETED
    assert sm.is_terminal
    assert len(sm.history) == 8


def test_state_machine_invalid_transition_raises() -> None:
    sm = AgentStateMachine()
    with pytest.raises(InvalidStateTransitionError, match="Cannot transition"):
        sm.transition(AgentState.EXECUTING)


def test_state_machine_terminal_state_cannot_restart() -> None:
    sm = AgentStateMachine(initial_state=AgentState.COMPLETED)
    assert sm.is_terminal
    with pytest.raises(InvalidStateTransitionError, match="Cannot transition from state 'COMPLETED'"):
        sm.transition(AgentState.IDLE)


def test_state_machine_cancellation_from_any_active_state() -> None:
    for state in (
        AgentState.IDLE,
        AgentState.VALIDATING,
        AgentState.PLANNING,
        AgentState.POLICY_CHECK,
        AgentState.EXECUTING,
        AgentState.OBSERVING,
        AgentState.VERIFYING,
        AgentState.RECOVERING,
    ):
        sm = AgentStateMachine(initial_state=state)
        assert sm.can_transition_to(AgentState.CANCELLED)
        sm.transition(AgentState.CANCELLED, "User cancelled")
        assert sm.current_state == AgentState.CANCELLED
        assert sm.is_terminal


# ==========================================
# 2. Persistence Tests
# ==========================================


def test_persistence_task_lifecycle(tmp_path: Path) -> None:
    db = TaskDatabase(tmp_path / "test.db")
    progress = ResearchProgress(total_steps=2, pending_steps=2)

    db.create_task(
        task_id="t1",
        objective="Learn Python",
        current_state="IDLE",
        status="active",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        progress=progress,
    )

    task = db.get_task("t1")
    assert task is not None
    assert task.task_id == "t1"
    assert task.status == "active"
    assert task.current_state == "IDLE"

    # Update state
    progress.completed_steps = 1
    db.update_task(
        task_id="t1",
        current_state="COMPLETED",
        status="completed",
        completed_at="2026-01-01T00:05:00Z",
        progress=progress,
    )

    updated = db.get_task("t1")
    assert updated is not None
    assert updated.status == "completed"
    assert updated.current_state == "COMPLETED"
    assert updated.progress.completed_steps == 1


def test_persistence_events_and_actions(tmp_path: Path) -> None:
    db = TaskDatabase(tmp_path / "test.db")
    db.create_task(
        task_id="t2",
        objective="Compare courses",
        current_state="IDLE",
        status="active",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        progress=ResearchProgress(),
    )

    event = TaskEvent(task_id="t2", event_type="VALIDATION_STARTED", data={"step": 1})
    db.record_event(event)

    events, total = db.get_events("t2")
    assert total == 1
    assert len(events) == 1
    assert events[0].event_type == "VALIDATION_STARTED"

    # Record action (verifying sensitive fields excluded)
    db.record_action(
        action_id="act_1",
        task_id="t2",
        action_type="NAVIGATE",
        parameters={"url": "https://example.com", "password_hidden": "secret123"},
        status="success",
        timestamp="2026-01-01T00:01:00Z",
        outcome_summary="Page loaded",
    )

    actions = db.get_actions("t2")
    assert len(actions) == 1
    assert actions[0]["action_type"] == "NAVIGATE"
    assert "password_hidden" not in actions[0]["parameters"]


def test_persistence_retrieval_after_recreation(tmp_path: Path) -> None:
    db_file = tmp_path / "persistent.db"
    db1 = TaskDatabase(db_file)
    db1.create_task(
        task_id="persist_1",
        objective="Test persistence across restart",
        current_state="PLANNING",
        status="active",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        progress=ResearchProgress(total_steps=5),
    )

    # Recreate database instance pointing to same file
    db2 = TaskDatabase(db_file)
    task = db2.get_task("persist_1")
    assert task is not None
    assert task.current_state == "PLANNING"
    assert task.progress.total_steps == 5


# ==========================================
# 3. Action Policy & Safety Tests
# ==========================================


def test_action_policy_budget_and_timeout() -> None:
    policy = ActionPolicy()

    # Budget exceeded
    ctx_budget = PolicyContext(
        task_id="t",
        executed_actions=30,
        max_actions=30,
        started_at=datetime.now(timezone.utc),
        max_duration_seconds=600,
    )
    act = AgentAction(action_type="NAVIGATE", target="https://example.com", reason="r", expected_outcome="o")
    dec = policy.evaluate(act, ctx_budget)
    assert not dec.allowed
    assert "budget exceeded" in dec.reason.lower()

    # Timeout exceeded
    ctx_timeout = PolicyContext(
        task_id="t",
        executed_actions=5,
        max_actions=30,
        started_at=datetime.now(timezone.utc) - timedelta(seconds=601),
        max_duration_seconds=600,
    )
    dec2 = policy.evaluate(act, ctx_timeout)
    assert not dec2.allowed
    assert "duration limit exceeded" in dec2.reason.lower()


def test_action_policy_rejects_unsafe_navigation_targets() -> None:
    policy = ActionPolicy()
    ctx = PolicyContext(
        task_id="t",
        executed_actions=1,
        max_actions=30,
        started_at=datetime.now(timezone.utc),
        max_duration_seconds=600,
    )

    for bad_url in ("http://localhost:8000", "http://127.0.0.1:5000", "http://169.254.169.254/"):
        act = AgentAction(action_type="NAVIGATE", target=bad_url, reason="r", expected_outcome="o")
        dec = policy.evaluate(act, ctx)
        assert not dec.allowed
        assert "rejected" in dec.reason.lower()


def test_action_policy_rejects_credential_interactions() -> None:
    policy = ActionPolicy()
    obs = PageObservation(
        session_id="s",
        url="https://example.com",
        title="Login",
        visible_text="Please sign in below",
        text_truncated=False,
        metadata=PageMetadata(),
        interactive_elements=[
            InteractiveElement(element_id="el_0", tag="button", text="Sign In"),
            InteractiveElement(element_id="el_1", tag="input", input_type="password", label="Password"),
            InteractiveElement(element_id="el_2", tag="a", text="View Curriculum"),
        ],
        elements_truncated=False,
        observed_at=datetime.now(timezone.utc),
    )

    ctx = PolicyContext(
        task_id="t",
        executed_actions=1,
        max_actions=30,
        started_at=datetime.now(timezone.utc),
        max_duration_seconds=600,
        current_observation=obs,
    )

    # Click Sign In button -> rejected
    dec1 = policy.evaluate(
        AgentAction(action_type="CLICK", target="el_0", reason="r", expected_outcome="o"),
        ctx,
    )
    assert not dec1.allowed
    assert (
        "sensitive" in dec1.reason.lower()
        or "prohibited" in dec1.reason.lower()
        or "approval" in dec1.reason.lower()
    )

    # Click Password input -> rejected
    dec2 = policy.evaluate(
        AgentAction(action_type="CLICK", target="el_1", reason="r", expected_outcome="o"),
        ctx,
    )
    assert not dec2.allowed

    # Click unobserved element -> rejected
    dec3 = policy.evaluate(
        AgentAction(action_type="CLICK", target="el_99", reason="r", expected_outcome="o"),
        ctx,
    )
    assert not dec3.allowed

    # Click safe curriculum element -> allowed
    dec4 = policy.evaluate(
        AgentAction(action_type="CLICK", target="el_2", reason="r", expected_outcome="o"),
        ctx,
    )
    assert dec4.allowed


def test_action_policy_wait_bounds() -> None:
    policy = ActionPolicy()
    ctx = PolicyContext(
        task_id="t",
        executed_actions=1,
        max_actions=30,
        started_at=datetime.now(timezone.utc),
        max_duration_seconds=600,
    )

    # Valid wait
    act_ok = AgentAction(
        action_type="WAIT", parameters={"condition": "domcontentloaded", "timeout_ms": 3000}, reason="r", expected_outcome="o"
    )
    assert policy.evaluate(act_ok, ctx).allowed

    # Excessive timeout rejected
    act_long = AgentAction(
        action_type="WAIT", parameters={"condition": "domcontentloaded", "timeout_ms": 30000}, reason="r", expected_outcome="o"
    )
    dec = policy.evaluate(act_long, ctx)
    assert not dec.allowed
    assert "timeout_ms" in dec.reason


# ==========================================
# 4. Orchestrator Integration & Cancellation
# ==========================================


@pytest.mark.asyncio
async def test_orchestrator_execution_and_cancellation(
    tmp_path: Path,
    local_test_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Allow local fixture server
    from app.browser import url_policy

    real_validate = url_policy.validate_navigation_url

    def allow_fixture(url: str) -> str:
        if url.startswith(local_test_server):
            return url
        return real_validate(url)

    monkeypatch.setattr(url_policy, "validate_navigation_url", allow_fixture)
    monkeypatch.setattr(url_policy, "async_validate_navigation_url", AsyncMock(side_effect=allow_fixture))

    db = TaskDatabase(tmp_path / "orch.db")
    planner = _create_mock_planner()
    runtime = BrowserRuntime()
    session_manager = BrowserSessionManager(runtime)
    executor = BrowserExecutor()

    # Custom mock decision engine proposing navigation to the local fixture server
    decision_engine = MagicMock(spec=AgentDecisionEngine)
    decision_engine.propose_next_action = AsyncMock(
        side_effect=[
            ActionProposal(
                action_type="NAVIGATE",
                target=f"{local_test_server}/safe",
                reason="Load course fixture",
                expected_outcome="Pricing details visible",
                associated_research_step="step_1",
            ),
            ActionProposal(
                action_type="FINISH",
                reason="Research complete",
                expected_outcome="All info gathered",
            ),
        ]
    )

    orchestrator = AgentOrchestrator(
        db=db,
        planner_service=planner,
        browser_session_manager=session_manager,
        browser_executor=executor,
        decision_engine=decision_engine,
    )

    req = CreateTaskRequest(
        objective="Find two suitable online courses for learning Python.",
        preferred_source_count=2,
    )

    task_res = await orchestrator.create_task(req)
    assert task_res.status == "active"
    assert task_res.task_id is not None

    # Wait for orchestration to complete
    for _ in range(30):
        await asyncio.sleep(0.3)
        current = orchestrator.get_task(task_res.task_id)
        if current.status in ("completed", "partial", "failed", "cancelled"):
            break

    final_task = orchestrator.get_task(task_res.task_id)
    assert final_task.status in ("completed", "partial", "active")

    # Verify event history
    events_res = orchestrator.get_task_events(task_res.task_id)
    assert events_res.total > 0
    event_types = [e.event_type for e in events_res.events]
    assert "TASK_CREATED" in event_types
    assert "PLAN_GENERATED" in event_types

    # Test safe idempotent cancellation (terminal tasks remain terminal)
    expected_cancel_status = final_task.status if final_task.status in ("completed", "partial") else "cancelled"
    cancel_res = orchestrator.cancel_task(task_res.task_id)
    assert cancel_res.status == expected_cancel_status

    # Repeated cancellation is idempotent
    cancel_res2 = orchestrator.cancel_task(task_res.task_id)
    assert cancel_res2.status == expected_cancel_status

    await orchestrator.shutdown()
    await runtime.shutdown()


# ==========================================
# 5. API Endpoint Tests
# ==========================================


def test_api_agent_task_crud_and_controls(tmp_path: Path) -> None:
    db = TaskDatabase(tmp_path / "api_test.db")
    planner = _create_mock_planner()
    runtime = BrowserRuntime()
    session_manager = BrowserSessionManager(runtime)
    executor = BrowserExecutor()

    orchestrator = AgentOrchestrator(
        db=db,
        planner_service=planner,
        browser_session_manager=session_manager,
        browser_executor=executor,
    )

    app = create_app()
    app.state.agent_orchestrator = orchestrator

    with TestClient(app) as client:
        # 1. Unknown task 404
        bad_get = client.get("/api/agent/tasks/nonexistent-task-id")
        assert bad_get.status_code == 404

        # 2. Validation error on blank objective
        bad_post = client.post("/api/agent/tasks", json={"objective": "  "})
        assert bad_post.status_code == 422

        # 3. Create task
        res = client.post(
            "/api/agent/tasks",
            json={"objective": "Find three Python courses online.", "preferred_source_count": 3},
        )
        assert res.status_code == 201
        data = res.json()
        task_id = data["task_id"]
        assert data["status"] == "active"
        assert data["current_state"] == "IDLE"

        # 4. Retrieve task status
        get_res = client.get(f"/api/agent/tasks/{task_id}")
        assert get_res.status_code == 200
        assert get_res.json()["task_id"] == task_id

        # 5. Retrieve events
        ev_res = client.get(f"/api/agent/tasks/{task_id}/events")
        assert ev_res.status_code == 200
        assert ev_res.json()["total"] >= 1

        # 6. List tasks
        list_res = client.get("/api/agent/tasks")
        assert list_res.status_code == 200
        assert list_res.json()["total"] >= 1

        # 7. Cancel task
        cancel_res = client.post(f"/api/agent/tasks/{task_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"
