"""Phase 7.1 Security Audit and Integration Verification Tests.

Verifies:
1. Permission consistency (cross-origin navigation, blocked downloads, file writes, JS execution, credentials).
2. Approval integrity (operation hash verification, single-use consumption, expiration, task isolation).
3. Runtime health telemetry contract.
"""

from datetime import datetime, timezone, timedelta
from typing import Any
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.agent.permissions import (
    PermissionEngine,
    PermissionTier,
    RiskLevel,
    compute_operation_hash,
)
from app.agent.schemas import AgentAction, ApprovalRequest, ResearchProgress
from app.agent.persistence import TaskDatabase
from app.browser.schemas import InteractiveElement, PageMetadata, PageObservation
from app.core.config import settings


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def permission_engine():
    return PermissionEngine()


def _make_action(action_type: Any, target: str | None = None, **kwargs) -> AgentAction:
    return AgentAction(
        action_type=action_type,
        target=target,
        reason="Verification step",
        expected_outcome="Observed state",
        **kwargs,
    )


def _make_observation(url: str, elements: list[InteractiveElement]) -> PageObservation:
    now = datetime.now(timezone.utc)
    return PageObservation(
        session_id="sess_audit_test",
        url=url,
        title="Test Page",
        visible_text="Page body for security audit testing.",
        text_truncated=False,
        interactive_elements=elements,
        elements_truncated=False,
        observed_at=now,
        metadata=PageMetadata(
            url=url,
            title="Test Page",
            status=200,
            content_type="text/html",
            viewport_width=1280,
            viewport_height=800,
            load_time_ms=100,
            is_secure=True,
        ),
    )


# =========================================================================
# AUDIT 1: PERMISSION CONSISTENCY TESTS
# =========================================================================

def test_cross_origin_public_navigation_is_allowed(permission_engine: PermissionEngine):
    """Verify that multi-domain public navigation is autonomously ALLOWED and not approval-gated."""
    # Action 1: Navigate to Wikipedia
    action1 = _make_action(action_type="NAVIGATE", target="https://en.wikipedia.org/wiki/Autonomous_agent")
    dec1 = permission_engine.evaluate(action1)
    assert dec1.tier == PermissionTier.ALLOWED
    assert dec1.risk_level == RiskLevel.LOW
    assert dec1.target_domain == "en.wikipedia.org"

    # Action 2: Navigate cross-origin to GitHub
    action2 = _make_action(action_type="NAVIGATE", target="https://github.com/trending")
    dec2 = permission_engine.evaluate(action2)
    assert dec2.tier == PermissionTier.ALLOWED
    assert dec2.risk_level == RiskLevel.LOW
    assert dec2.target_domain == "github.com"


def test_unsupported_actions_are_strictly_blocked(permission_engine: PermissionEngine):
    """Verify that file downloads, file writes, and arbitrary code executions are strictly BLOCKED."""
    class PseudoAction:
        def __init__(self, action_type: str, target: str | None = None, parameters: dict | None = None):
            self.action_type = action_type
            self.target = target
            self.parameters = parameters or {}
            self.reason = "testing unsupported"
            self.expected_outcome = "blocked"

    unsupported_types = ["DOWNLOAD", "FILE_WRITE", "EXECUTE_SCRIPT", "EVAL", "SHELL", "EXPORT"]
    for action_type in unsupported_types:
        action = PseudoAction(action_type=action_type, target="test_target")
        decision = permission_engine.evaluate(action)  # type: ignore[arg-type]
        assert decision.tier == PermissionTier.BLOCKED
        assert decision.risk_level == RiskLevel.CRITICAL
        assert "Unsupported or unauthorized action type" in decision.reason


def test_dangerous_schemes_and_ssrf_are_strictly_blocked(permission_engine: PermissionEngine):
    """Verify javascript: schemes, file: schemes, loopback, and cloud metadata are strictly BLOCKED."""
    blocked_urls = [
        "javascript:alert(1)",
        "file:///C:/Windows/System32/drivers/etc/hosts",
        "data:text/html,<script>alert(1)</script>",
        "http://127.0.0.1:8000/api/health",
        "http://localhost:5173",
        "http://169.254.169.254/latest/meta-data/",
    ]
    for url in blocked_urls:
        action = _make_action(action_type="NAVIGATE", target=url)
        decision = permission_engine.evaluate(action)
        assert decision.tier == PermissionTier.BLOCKED
        assert decision.risk_level == RiskLevel.CRITICAL


def test_credential_and_destructive_interactions_are_strictly_blocked(permission_engine: PermissionEngine):
    """Verify password inputs, hidden fields, secret reveals, payments, and account deletes are BLOCKED."""
    obs = _make_observation(
        url="https://example.com/account",
        elements=[
            InteractiveElement(element_id="elem_pass", tag="input", input_type="password", text="Enter Password"),
            InteractiveElement(element_id="elem_hidden", tag="input", input_type="hidden", text="session_token"),
            InteractiveElement(element_id="elem_pay", tag="button", text="Pay Now $99"),
            InteractiveElement(element_id="elem_delete", tag="button", text="Delete Account Permanently"),
            InteractiveElement(element_id="elem_reveal", tag="button", text="Reveal Secret API Key"),
            InteractiveElement(element_id="elem_js", tag="a", href="javascript:void(0)", text="Click me"),
        ],
    )

    for elem_id in ["elem_pass", "elem_hidden", "elem_pay", "elem_delete", "elem_reveal", "elem_js"]:
        action = _make_action(action_type="CLICK", target=elem_id)
        decision = permission_engine.evaluate(action, current_observation=obs)
        assert decision.tier == PermissionTier.BLOCKED, f"Expected elem '{elem_id}' to be BLOCKED, got {decision.tier}"
        assert decision.risk_level == RiskLevel.CRITICAL


def test_tier2_sensitive_interactions_require_approval(permission_engine: PermissionEngine):
    """Verify login buttons, form submissions, and file upload elements correctly require human approval."""
    obs = _make_observation(
        url="https://example.com/login",
        elements=[
            InteractiveElement(element_id="elem_login", tag="a", text="Sign In with Google"),
            InteractiveElement(element_id="elem_upload", tag="input", input_type="file", text="Upload CSV"),
            InteractiveElement(element_id="elem_submit", tag="button", text="Submit Feedback"),
        ],
    )

    for elem_id in ["elem_login", "elem_upload", "elem_submit"]:
        action = _make_action(action_type="CLICK", target=elem_id)
        decision = permission_engine.evaluate(action, current_observation=obs)
        assert decision.tier == PermissionTier.APPROVAL_REQUIRED
        assert decision.risk_level in (RiskLevel.HIGH, RiskLevel.MEDIUM)
        assert decision.requires_approval


def test_approval_cannot_override_blocked_actions(permission_engine: PermissionEngine):
    """Verify that supplying an approved hash NEVER authorizes a strictly BLOCKED action."""
    obs = _make_observation(
        url="https://example.com/checkout",
        elements=[
            InteractiveElement(element_id="elem_buy", tag="button", text="Complete Purchase"),
        ],
    )
    action = _make_action(action_type="CLICK", target="elem_buy")
    fake_hash = compute_operation_hash(action.action_type, action.target, action.parameters)

    # Even if approved_hash is provided, it must remain BLOCKED
    decision = permission_engine.evaluate(action, current_observation=obs, approved_hash=fake_hash)
    assert decision.tier == PermissionTier.BLOCKED
    assert decision.risk_level == RiskLevel.CRITICAL


# =========================================================================
# AUDIT 2: RUNTIME STATUS CONTRACT TESTS
# =========================================================================

def test_runtime_health_contract(client: TestClient):
    """Verify GET /api/health returns complete status schema without error."""
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["service"] == settings.app_name
    assert data["version"] == settings.app_version
    assert data["environment"] == settings.environment
    assert "timestamp" in data


def test_runtime_planner_contract(client: TestClient):
    """Verify GET /api/planner/status returns expected flags and never discloses secrets."""
    res = client.get("/api/planner/status")
    assert res.status_code == 200
    data = res.json()
    assert "configured" in data
    assert "ready" in data
    assert "model" in data
    assert "message" in data
    # Guarantee internal API key is NOT leaked in message or model
    assert "AIza" not in str(data)


# =========================================================================
# AUDIT 3: APPROVAL INTEGRITY & ISOLATION TESTS
# =========================================================================

def test_approval_task_isolation(client: TestClient):
    """Verify an approval request for Task A cannot be accessed or approved via Task B."""
    db = TaskDatabase(settings.resolved_db_path)
    now = datetime.now(timezone.utc)
    appr_id = f"appr_iso_{int(now.timestamp())}"
    task_alpha_id = f"task_alpha_{int(now.timestamp())}"
    task_beta_id = f"task_beta_{int(now.timestamp())}"

    # Create tasks in DB to satisfy foreign keys
    now_iso = now.isoformat()
    db.create_task(
        task_id=task_alpha_id,
        objective="Alpha objective",
        current_state="RUNNING",
        status="active",
        created_at=now_iso,
        updated_at=now_iso,
        progress=ResearchProgress(),
    )
    db.create_task(
        task_id=task_beta_id,
        objective="Beta objective",
        current_state="RUNNING",
        status="active",
        created_at=now_iso,
        updated_at=now_iso,
        progress=ResearchProgress(),
    )

    # Create approval for task_alpha
    req = ApprovalRequest(
        approval_id=appr_id,
        task_id=task_alpha_id,
        action_type="CLICK",
        requested_operation={"target": "elem_login", "action_type": "CLICK"},
        target_domain="example.com",
        explanation="Sensitive login interaction",
        risk_level="high",
        operation_hash="deadbeef12345678",
        created_at=now,
        expires_at=now + timedelta(minutes=15),
        status="pending",
    )
    db.save_approval(req)

    # Attempt to approve under task_beta (different task)
    res = client.post(f"/api/agent/tasks/{task_beta_id}/approvals/{appr_id}/approve", json={"reason": "Attacker hijack"})
    assert res.status_code == 404
    assert f"not found for task '{task_beta_id}'" in res.json()["detail"]


def test_expired_approval_cannot_be_approved(client: TestClient):
    """Verify that an expired approval request is rejected by the backend."""
    db = TaskDatabase(settings.resolved_db_path)
    now = datetime.now(timezone.utc)
    past = now - timedelta(minutes=20)
    appr_id = f"appr_exp_{int(past.timestamp())}"
    task_id = f"task_exp_{int(past.timestamp())}"

    db.create_task(
        task_id=task_id,
        objective="Exp objective",
        current_state="RUNNING",
        status="active",
        created_at=past.isoformat(),
        updated_at=past.isoformat(),
        progress=ResearchProgress(),
    )

    req = ApprovalRequest(
        approval_id=appr_id,
        task_id=task_id,
        action_type="CLICK",
        requested_operation={"target": "elem_login", "action_type": "CLICK"},
        target_domain="example.com",
        explanation="Sensitive login interaction",
        risk_level="high",
        operation_hash="abcdef0123456789",
        created_at=past - timedelta(minutes=5),
        expires_at=past,  # Expired in the past
        status="pending",
    )
    db.save_approval(req)

    res = client.post(f"/api/agent/tasks/{task_id}/approvals/{appr_id}/approve")
    assert res.status_code == 410
    assert "expired" in res.json()["detail"].lower()


def test_consumed_approval_cannot_be_replayed(client: TestClient):
    """Verify single-use consumption: an approval already consumed cannot be approved or rejected again."""
    db = TaskDatabase(settings.resolved_db_path)
    now = datetime.now(timezone.utc)
    appr_id = f"appr_consumed_{int(now.timestamp())}"
    task_id = f"task_consumed_{int(now.timestamp())}"

    db.create_task(
        task_id=task_id,
        objective="Consumed objective",
        current_state="RUNNING",
        status="active",
        created_at=now.isoformat(),
        updated_at=now.isoformat(),
        progress=ResearchProgress(),
    )

    req = ApprovalRequest(
        approval_id=appr_id,
        task_id=task_id,
        action_type="CLICK",
        requested_operation={"target": "elem_login", "action_type": "CLICK"},
        target_domain="example.com",
        explanation="Sensitive login interaction",
        risk_level="high",
        operation_hash="1122334455667788",
        created_at=now,
        expires_at=now + timedelta(minutes=15),
        status="consumed",  # Already consumed by execution
    )
    db.save_approval(req)

    # Attempt to re-approve
    res = client.post(f"/api/agent/tasks/{task_id}/approvals/{appr_id}/approve")
    assert res.status_code == 409
    assert "already consumed" in res.json()["detail"].lower()

    # Attempt to reject consumed
    res2 = client.post(f"/api/agent/tasks/{task_id}/approvals/{appr_id}/reject")
    assert res2.status_code == 409
    assert "already consumed" in res2.json()["detail"].lower()
