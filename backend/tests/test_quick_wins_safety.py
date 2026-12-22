"""Focused tests for Quick Wins #1: correctness & safety contradictions."""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from app.agent.exceptions import InvalidStateTransitionError
from app.agent.orchestrator import ActiveTaskHandle, AgentOrchestrator
from app.agent.persistence import TaskDatabase
from app.agent.redaction import contains_unredacted_secret, redact_secrets
from app.agent.schemas import ApprovalRequest, ResearchProgress
from app.agent.state import AgentState, AgentStateMachine
from app.browser.exceptions import BrowserOperationError
from app.browser.executor import BrowserExecutor
from app.browser.runtime import BrowserRuntime
from app.browser.schemas import ClickRequest
from app.browser.session import BrowserSessionManager


@pytest.mark.asyncio
async def test_executor_click_auth_approval_boundary_e2e() -> None:
    """Real Chromium E2E: unapproved Sign In is blocked; approved auth click succeeds; payment/delete stay blocked."""
    runtime = BrowserRuntime()
    manager = BrowserSessionManager(runtime)
    executor = BrowserExecutor()
    session = await manager.create_session(headless=True)
    try:
        await session.page.set_content(
            """
            <html><body>
              <button id="login-btn" onclick="this.dataset.clicked='true'">Sign In</button>
              <button id="buy-btn" onclick="this.dataset.clicked='true'">Buy Now</button>
              <button id="del-btn" onclick="this.dataset.clicked='true'">Delete Account</button>
              <input id="pw" type="password" />
            </body></html>
            """
        )

        # 1. Unapproved Sign In click MUST be blocked
        with pytest.raises(BrowserOperationError, match="requires human approval"):
            await executor.click(
                session,
                ClickRequest(
                    element_id="el_0",
                    expected_tag="button",
                    expected_text="Sign In",
                    allow_approved_auth=False,
                ),
            )

        # 2. Approved Sign In click MUST succeed
        res = await executor.click(
            session,
            ClickRequest(
                element_id="el_0",
                expected_tag="button",
                expected_text="Sign In",
                allow_approved_auth=True,
            ),
        )
        assert res.success is True
        clicked = await session.page.evaluate(
            "document.getElementById('login-btn').dataset.clicked"
        )
        assert clicked == "true"

        # 3. Payment / Destructive / Password stay strictly blocked even with allow_approved_auth=True
        for elem_id, tag, text in [
            ("el_1", "button", "Buy Now"),
            ("el_2", "button", "Delete Account"),
            ("el_3", "input", ""),
        ]:
            with pytest.raises(BrowserOperationError):
                await executor.click(
                    session,
                    ClickRequest(
                        element_id=elem_id,
                        expected_tag=tag,
                        expected_text=text or None,
                        allow_approved_auth=True,
                    ),
                )
    finally:
        await manager.close_session(session.session_id)
        await runtime.shutdown()


def _create_partial_task(tmp_path: Path) -> tuple[AgentOrchestrator, str, str]:
    db_path = tmp_path / "test_partial.db"
    orchestrator = AgentOrchestrator(
        db=TaskDatabase(str(db_path)),
        planner_service=MagicMock(),
        browser_session_manager=MagicMock(),
        browser_executor=MagicMock(),
    )
    task_id = "task-partial-001"
    now = datetime.now(timezone.utc)
    orchestrator.db.create_task(
        task_id=task_id,
        objective="Compare Python courses",
        status="partial",
        current_state=AgentState.PARTIAL.value,
        progress=ResearchProgress(),
        created_at=now.isoformat(),
        updated_at=now.isoformat(),
    )
    appr_id = "appr-partial-001"
    orchestrator.db.save_approval(
        ApprovalRequest(
            approval_id=appr_id,
            task_id=task_id,
            action_type="CLICK",
            requested_operation={"action_type": "CLICK", "target": "el_0", "text": "Sign In"},
            target_domain="example.com",
            explanation="Auth entry",
            risk_level="medium",
            operation_hash="abc123",
            status="pending",
            created_at=now,
            expires_at=now + timedelta(minutes=5),
        )
    )
    return orchestrator, task_id, appr_id


@pytest.mark.asyncio
async def test_partial_task_is_immutable_across_approvals_and_kill(tmp_path: Path) -> None:
    orchestrator, task_id, appr_id = _create_partial_task(tmp_path)

    with pytest.raises(InvalidStateTransitionError, match="PARTIAL"):
        orchestrator.approve_action(task_id, appr_id)
    with pytest.raises(InvalidStateTransitionError, match="PARTIAL"):
        orchestrator.reject_action(task_id, appr_id)
    with pytest.raises(InvalidStateTransitionError, match="PARTIAL"):
        orchestrator.cancel_approval(task_id, appr_id)

    killed = await orchestrator.kill_task(task_id)
    assert killed.status == "partial"
    assert killed.current_state == "PARTIAL"


def test_get_task_maps_partial_live_handle(tmp_path: Path) -> None:
    db_path = tmp_path / "test_live_partial.db"
    orchestrator = AgentOrchestrator(
        db=TaskDatabase(str(db_path)),
        planner_service=MagicMock(),
        browser_session_manager=MagicMock(),
        browser_executor=MagicMock(),
    )
    sm = AgentStateMachine()
    sm.transition(AgentState.VALIDATING, "start")
    sm.transition(AgentState.PLANNING, "plan")
    sm.transition(AgentState.POLICY_CHECK, "check")
    sm.transition(AgentState.EXECUTING, "exec")
    sm.transition(AgentState.OBSERVING, "obs")
    sm.transition(AgentState.VERIFYING, "verify")
    sm.transition(AgentState.REPORTING, "report")
    sm.transition(AgentState.PARTIAL, "partial done")

    handle = ActiveTaskHandle(
        task_id="live-partial-1",
        objective="Test",
        state_machine=sm,
    )
    orchestrator._active_tasks[handle.task_id] = handle

    resp = orchestrator.get_task(handle.task_id)
    assert resp.status == "partial"
    assert resp.current_state == "PARTIAL"


@pytest.mark.asyncio
async def test_shutdown_signals_cancel_and_approval_events(tmp_path: Path) -> None:
    db_path = tmp_path / "test_shutdown.db"
    orchestrator = AgentOrchestrator(
        db=TaskDatabase(str(db_path)),
        planner_service=MagicMock(),
        browser_session_manager=MagicMock(),
        browser_executor=MagicMock(),
    )
    sm = AgentStateMachine()
    handle = ActiveTaskHandle(
        task_id="shut-1",
        objective="Test shutdown",
        state_machine=sm,
    )

    async def waiter() -> None:
        await handle.cancel_event.wait()

    handle.asyncio_task = asyncio.create_task(waiter())
    orchestrator._active_tasks[handle.task_id] = handle

    await orchestrator.shutdown()
    assert handle.cancel_event.is_set()
    assert handle.approval_event.is_set()
    assert handle.kill_requested is True
    assert handle.cancelled is True


def test_contains_unredacted_secret_check() -> None:
    leaked = {"note": "token=supersecretvalue12345"}
    assert contains_unredacted_secret(leaked) is True
    cleaned = redact_secrets(leaked)
    assert contains_unredacted_secret(cleaned) is False

    aq_leaked = {"msg": "key AQ.AbCdEfGhIjKlMnOpQrStUvWxYz123456"}
    assert contains_unredacted_secret(aq_leaked) is True
    assert contains_unredacted_secret(redact_secrets(aq_leaked)) is False
