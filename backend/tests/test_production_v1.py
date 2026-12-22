"""Focused unit & integration tests for Lean Production V1."""

import json
import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import is_protected_path, rate_limiter
from app.core.telemetry import (
    JsonLogFormatter,
    TaskBudgetExceededError,
    TaskCostLedger,
    record_gemini_response_usage,
    request_correlation_context,
    task_execution_context,
)
from app.main import create_app


def test_per_task_llm_context_isolation() -> None:
    """Per-task provider/model context overrides must not mutate global settings."""
    original_provider = settings._runtime_provider
    original_model = settings._runtime_model

    with task_execution_context(
        task_id="task-a",
        provider="gemini",
        model="gemini-3.1-flash-lite",
    ):
        assert settings.active_provider == "gemini"
        assert settings.active_model == "gemini-3.1-flash-lite"

        with task_execution_context(
            task_id="task-b",
            provider="groq",
            model="llama-3.3-70b-versatile",
        ):
            assert settings.active_provider == "groq"
            assert settings.active_model == "llama-3.3-70b-versatile"

        assert settings.active_provider == "gemini"
        assert settings.active_model == "gemini-3.1-flash-lite"

    assert settings._runtime_provider == original_provider
    assert settings._runtime_model == original_model


def test_protected_paths_matching() -> None:
    assert is_protected_path("/api/agent/tasks") is True
    assert is_protected_path("/api/agent/tasks/abc/kill") is True
    assert is_protected_path("/api/planner/model") is True
    assert is_protected_path("/api/browser/sessions") is True
    assert is_protected_path("/api/screenshots/foo.png") is True
    assert is_protected_path("/api/health") is False
    assert is_protected_path("/api/planner/status") is False


def test_auth_enforced_and_rate_limit_429(monkeypatch: pytest.MonkeyPatch) -> None:
    rate_limiter.reset()
    monkeypatch.setattr(settings, "browsex_auth_disabled", False)
    monkeypatch.setattr(settings, "browsex_api_key", "test-secret-key-123")
    monkeypatch.setattr(settings, "rate_limit_per_minute", 4)

    app = create_app()
    with TestClient(app) as client:
        # Health stays accessible
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.headers.get("X-Request-ID", "").startswith("req_")

        # Protected route rejects missing auth
        r_unauth = client.get("/api/agent/tasks")
        assert r_unauth.status_code == 401

        # Protected route accepts valid bearer token
        r_ok = client.get(
            "/api/agent/tasks",
            headers={"Authorization": "Bearer test-secret-key-123"},
        )
        assert r_ok.status_code == 200

        # Valid X-API-Key header works
        r_ok2 = client.get(
            "/api/agent/tasks",
            headers={"X-API-Key": "test-secret-key-123"},
        )
        assert r_ok2.status_code == 200

        # Rate limiter trips on 5th non-health call
        client.get("/api/planner/status")
        r_429 = client.get("/api/planner/status")
        assert r_429.status_code == 429
        assert "Retry-After" in r_429.headers

    rate_limiter.reset()


def test_production_cors_strips_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "cors_origins", "http://localhost:5173,https://browsex.app")
    monkeypatch.setattr(settings, "allowed_origins", None)
    monkeypatch.setattr(settings, "frontend_url", None)
    origins = settings.cors_origins_list
    assert "https://browsex.app" in origins
    assert "http://localhost:5173" not in origins


def test_token_cost_ledger_and_budget_cap() -> None:
    ledger = TaskCostLedger(task_id="cost-1", max_cost_usd=0.001)
    fake_resp = SimpleNamespace(
        usage_metadata=SimpleNamespace(
            prompt_token_count=1000,
            candidates_token_count=500,
            total_token_count=1500,
        )
    )
    with task_execution_context(task_id="cost-1", ledger=ledger):
        record_gemini_response_usage(fake_resp, "gemini-2.5-flash")
        assert ledger.prompt_tokens == 1000
        assert ledger.completion_tokens == 500
        assert ledger.total_tokens == 1500
        assert ledger.llm_calls == 1
        assert ledger.estimated_cost_usd > 0

        # Exceed budget cap
        with pytest.raises(TaskBudgetExceededError, match="exceeded cost budget"):
            ledger.record_usage(
                provider="groq",
                model="llama-3.3-70b-versatile",
                prompt_tokens=10_000,
                completion_tokens=10_000,
            )


def test_json_log_formatter_includes_correlation_ids() -> None:
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="browsex.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello structured log",
        args=(),
        exc_info=None,
    )
    with request_correlation_context("req_abc123"):
        with task_execution_context(task_id="task_xyz"):
            parsed = json.loads(formatter.format(record))
    assert parsed["message"] == "hello structured log"
    assert parsed["request_id"] == "req_abc123"
    assert parsed["task_id"] == "task_xyz"
    assert parsed["level"] == "INFO"
