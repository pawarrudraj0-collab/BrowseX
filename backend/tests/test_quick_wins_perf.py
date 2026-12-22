"""Focused tests for Quick Wins #2: event-loop DNS cache, SQLite busy_timeout, and leak eviction."""

import socket
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from app.agent.action_policy import ActionPolicy, PolicyContext
from app.agent.persistence import TaskDatabase
from app.agent.permissions import PermissionEngine, PermissionTier
from app.agent.recovery import RecoveryManager
from app.agent.schemas import AgentAction
from app.browser import url_policy
from app.research.persistence import ResearchDatabase
from app.research.source_manager import SourceManager


def test_dns_cache_reuses_public_lookup() -> None:
    url_policy.clear_dns_cache()
    fake_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    with patch("app.browser.url_policy.socket.getaddrinfo", return_value=fake_addr) as mock_dns:
        assert url_policy.validate_navigation_url("https://example.com/a") == "https://example.com/a"
        assert url_policy.validate_navigation_url("https://example.com/b") == "https://example.com/b"
        assert mock_dns.call_count == 1
    url_policy.clear_dns_cache()


@pytest.mark.asyncio
async def test_async_permission_and_action_policy_evaluate() -> None:
    perm = PermissionEngine()
    policy = ActionPolicy()
    ctx = PolicyContext(
        task_id="t1",
        executed_actions=0,
        max_actions=10,
        started_at=datetime.now(timezone.utc),
        max_duration_seconds=60,
    )

    blocked = AgentAction(
        action_type="NAVIGATE",
        target="http://127.0.0.1:8000/secret",
        reason="Test SSRF",
        expected_outcome="Blocked",
        associated_research_step="step_1",
    )
    assert (await perm.async_evaluate(blocked)).tier == PermissionTier.BLOCKED
    assert (await policy.async_evaluate(blocked, ctx)).allowed is False

    url_policy.clear_dns_cache()
    fake_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    with patch("app.browser.url_policy.socket.getaddrinfo", return_value=fake_addr):
        allowed = AgentAction(
            action_type="NAVIGATE",
            target="https://example.com/course",
            reason="Research",
            expected_outcome="Loaded",
            associated_research_step="step_1",
        )
        assert (await perm.async_evaluate(allowed)).tier == PermissionTier.ALLOWED
        assert (await policy.async_evaluate(allowed, ctx)).allowed is True
    url_policy.clear_dns_cache()


def test_sqlite_busy_timeout_configured(tmp_path: Path) -> None:
    db_file = str(tmp_path / "busy.db")
    tdb = TaskDatabase(db_file)
    rdb = ResearchDatabase(db_file)
    with tdb._get_connection() as conn:
        assert conn.execute("PRAGMA busy_timeout;").fetchone()[0] == 5000
    with rdb._get_connection() as conn:
        assert conn.execute("PRAGMA busy_timeout;").fetchone()[0] == 5000


def test_recovery_manager_stable_key_and_eviction() -> None:
    mgr = RecoveryManager(max_recovery_per_action=2)

    def make_action() -> AgentAction:
        return AgentAction(
            action_type="NAVIGATE",
            target="https://example.com/slow",
            reason="Visit",
            expected_outcome="Loaded",
            associated_research_step="step_1",
        )

    assert mgr.suggest_recovery_action(make_action(), "timeout", task_id="task-a") is not None
    assert mgr.suggest_recovery_action(make_action(), "timeout", task_id="task-a") is not None
    # Third attempt with a BRAND NEW action_id MUST be refused
    assert mgr.suggest_recovery_action(make_action(), "timeout", task_id="task-a") is None

    # Task B is independent
    assert mgr.suggest_recovery_action(make_action(), "timeout", task_id="task-b") is not None

    # Evicting task-a frees its state without affecting task-b
    mgr.evict_task("task-a")
    assert mgr.suggest_recovery_action(make_action(), "timeout", task_id="task-a") is not None
    assert len([k for k in mgr._action_recovery_counts if k.startswith("task-b::")]) == 1


def test_source_manager_evict_task() -> None:
    sm = SourceManager()
    sm.register_or_update(task_id="t1", url="https://example.com/1")
    sm.register_or_update(task_id="t2", url="https://example.com/2")
    assert len(sm.get_sources("t1")) == 1
    assert len(sm.get_sources("t2")) == 1

    sm.evict_task("t1")
    assert len(sm.get_sources("t1")) == 0
    assert len(sm.get_sources("t2")) == 1
