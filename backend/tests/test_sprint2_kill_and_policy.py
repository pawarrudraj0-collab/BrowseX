"""Sprint 2 tests: mid-action kill-switch cancellation and SAFETY.md/ActionPolicy alignment."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import time
from unittest.mock import patch

import pytest

from app.agent.action_policy import ActionPolicy, PolicyContext
from app.agent.decision import AgentDecisionEngine
from app.agent.orchestrator import AgentOrchestrator
from app.agent.permissions import PermissionEngine, PermissionTier, compute_operation_hash
from app.agent.persistence import TaskDatabase
from app.agent.schemas import ActionProposal, AgentAction, CreateTaskRequest
from app.browser import url_policy
from app.browser.schemas import InteractiveElement, PageMetadata, PageObservation
from app.planner.schemas import (
    PlannerMetadata,
    ResearchCriteria,
    ResearchPlan,
    ResearchSource,
    ResearchStep,
    VerificationRequirement,
)


def _auth_observation() -> PageObservation:
    return PageObservation(
        session_id="sess_policy",
        url="https://example.com/auth",
        title="Account Portal",
        visible_text="Sign in or manage account.",
        text_truncated=False,
        metadata=PageMetadata(),
        interactive_elements=[
            InteractiveElement(element_id="el_signin", tag="button", text="Sign In"),
            InteractiveElement(element_id="el_password", tag="input", input_type="password", label="Password"),
            InteractiveElement(element_id="el_buy", tag="button", text="Buy Now"),
        ],
        elements_truncated=False,
        observed_at=datetime.now(timezone.utc),
    )


def test_login_click_policy_aligned_with_safety_md() -> None:
    """Sign-in clicks require hash-bound approval in both PermissionEngine and ActionPolicy."""
    obs = _auth_observation()
    pe = PermissionEngine()
    ap = ActionPolicy()

    signin_action = AgentAction(
        action_type="CLICK",
        target="el_signin",
        reason="Click login button",
        expected_outcome="Open sign-in form",
    )
    signin_hash = compute_operation_hash(
        signin_action.action_type,
        signin_action.target,
        signin_action.parameters,
    )

    # Without approval: APPROVAL_REQUIRED in PermissionEngine, rejected in ActionPolicy
    pe_unapproved = pe.evaluate(signin_action, current_observation=obs)
    assert pe_unapproved.tier == PermissionTier.APPROVAL_REQUIRED

    ctx_unapproved = PolicyContext(
        task_id="t_auth",
        executed_actions=0,
        max_actions=10,
        started_at=datetime.now(timezone.utc),
        max_duration_seconds=300,
        current_observation=obs,
    )
    ap_unapproved = ap.evaluate(signin_action, ctx_unapproved)
    assert not ap_unapproved.allowed
    assert "approval" in (ap_unapproved.reason or "").lower()

    # With matching SHA-256 approval hash: ALLOWED in both
    pe_approved = pe.evaluate(signin_action, current_observation=obs, approved_hash=signin_hash)
    assert pe_approved.is_allowed

    ctx_approved = PolicyContext(
        task_id="t_auth",
        executed_actions=0,
        max_actions=10,
        started_at=datetime.now(timezone.utc),
        max_duration_seconds=300,
        current_observation=obs,
        approved_operation_hash=signin_hash,
    )
    assert ap.evaluate(signin_action, ctx_approved).allowed

    # Password inputs and payments remain strictly BLOCKED even with a matching hash
    for blocked_target in ("el_password", "el_buy"):
        blocked_act = AgentAction(
            action_type="CLICK",
            target=blocked_target,
            reason="Blocked test",
            expected_outcome="Should stay blocked",
        )
        blocked_hash = compute_operation_hash(
            blocked_act.action_type,
            blocked_act.target,
            blocked_act.parameters,
        )
        assert pe.evaluate(blocked_act, obs, approved_hash=blocked_hash).is_blocked
        ctx_blocked = PolicyContext(
            task_id="t_auth",
            executed_actions=0,
            max_actions=10,
            started_at=datetime.now(timezone.utc),
            max_duration_seconds=300,
            current_observation=obs,
            approved_operation_hash=blocked_hash,
        )
        assert not ap.evaluate(blocked_act, ctx_blocked).allowed


@pytest.mark.asyncio
async def test_mid_action_kill_switch_aborts_slow_tool_call_cleanly(tmp_path: Path) -> None:
    """Kill switch aborts an active slow browser tool call via cancel_event with clean teardown."""
    started = asyncio.Event()
    aborted = asyncio.Event()
    closed_sessions: list[str] = []

    class _FakeSession:
        session_id = "sess_slow_01"

        def is_alive(self) -> bool:
            return True

    class _FakeSessionManager:
        async def create_session(self, **kwargs) -> _FakeSession:
            return _FakeSession()

        async def close_session(self, session_id: str) -> None:
            closed_sessions.append(session_id)

    class _SlowExecutor:
        async def navigate(self, session, request):
            started.set()
            try:
                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                aborted.set()
                raise

        async def observe(self, session):
            raise AssertionError("observe() must not run after mid-action kill")

        async def capture_screenshot(self, session, request):
            return None

    class _OneStepPlanner:
        async def generate_plan(self, request):
            plan = ResearchPlan(
                original_objective="Slow site test",
                objective_summary="Navigate to slow site",
                topic="Slow Site",
                intent="fact_finding",
                target_source_count=1,
                criteria=[ResearchCriteria(name="title", description="Title", expected_data_type="text")],
                sources=[ResearchSource(source_id="s1", purpose="Slow", suggested_search_query="https://slow.example.org")],
                steps=[
                    ResearchStep(
                        step_id="step_1",
                        description="Visit slow site",
                        source_id="s1",
                        expected_information="title",
                        success_condition="title",
                    )
                ],
                verification_requirements=[VerificationRequirement(requirement="exact", validation_method="verbatim")],
                completion_conditions=["Title verified"],
            )
            return plan, PlannerMetadata(model="stub", retries_used=0)

    class _NavDecision(AgentDecisionEngine):
        def __init__(self) -> None:
            super().__init__(client=None)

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
            return ActionProposal(
                action_type="NAVIGATE",
                target="https://slow.example.org",
                reason="Open slow page",
                expected_outcome="Page loaded",
                associated_research_step="step_1",
            )

    orch = AgentOrchestrator(
        db=TaskDatabase(tmp_path / "kill_mid_action.db"),
        planner_service=_OneStepPlanner(),  # type: ignore[arg-type]
        browser_session_manager=_FakeSessionManager(),  # type: ignore[arg-type]
        browser_executor=_SlowExecutor(),  # type: ignore[arg-type]
        decision_engine=_NavDecision(),
    )

    with patch.object(url_policy, "validate_navigation_url", side_effect=lambda u: u):
        task = await orch.create_task(CreateTaskRequest(objective="Slow site test"))
        await asyncio.wait_for(started.wait(), timeout=3.0)

        t0 = time.monotonic()
        killed = await orch.kill_task(task.task_id, reason="Mid-action operator abort")
        elapsed = time.monotonic() - t0

    assert elapsed < 3.0, f"Kill switch waited too long: {elapsed:.2f}s"
    assert aborted.is_set(), "Expected active navigate() call to be aborted mid-flight"
    assert "sess_slow_01" in closed_sessions, "Expected browser session to be cleanly closed"
    assert killed.status == "cancelled"
    assert killed.current_state == "CANCELLED"

    events = orch.get_task_events(task.task_id, limit=50, offset=0).events
    event_types = [e.event_type for e in events]
    assert "TASK_KILLED" in event_types
    assert "KILL_SWITCH_ACTIVATED" in event_types
