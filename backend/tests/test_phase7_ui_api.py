"""Phase 7 API and UI contract verification tests."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.agent.schemas import CreateTaskRequest, ApprovalRequest
from app.agent.permissions import compute_operation_hash
from app.planner.schemas import ResearchCriteria, ResearchPlan, ResearchSource, ResearchStep
from datetime import datetime, timezone, timedelta


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_planner_endpoints(client: TestClient):
    """Verify health and planner status endpoints required by Navbar and Command Centre."""
    res = client.get("/api/health")
    assert res.status_code == 200
    health = res.json()
    assert health["status"] == "ok"
    assert "version" in health
    assert "service" in health

    p_res = client.get("/api/planner/status")
    assert p_res.status_code == 200
    planner = p_res.json()
    assert "configured" in planner
    assert "model" in planner
    assert "ready" in planner


def test_approvals_global_and_task_endpoints(client: TestClient):
    """Verify GET /api/agent/approvals across all tasks."""
    res = client.get("/api/agent/approvals")
    assert res.status_code == 200
    data = res.json()
    assert "approvals" in data
    assert "total" in data


def test_task_creation_and_lifecycle_flow(client: TestClient):
    """Verify task submission, listing, events, and kill controls."""
    import asyncio
    from unittest.mock import AsyncMock

    # Keep test hermetic: block planner so task remains active until kill switch runs
    planner = client.app.state.agent_orchestrator.planner_service  # type: ignore[attr-defined]
    original_generate = planner.generate_plan

    async def _slow_plan(*args, **kwargs):
        await asyncio.sleep(5.0)
        raise AssertionError("Should be killed before completing")

    planner.generate_plan = AsyncMock(side_effect=_slow_plan)
    try:
        payload = {
            "objective": "Find three Python web development frameworks. Compare their asynchronous support, speed, and ecosystem.",
            "preferred_source_count": 3
        }
        create_res = client.post("/api/agent/tasks", json=payload)
        assert create_res.status_code == 201
        task = create_res.json()
        task_id = task["task_id"]
        assert task["objective"] == payload["objective"]
        assert task["status"] == "active"

        # Get single task
        get_res = client.get(f"/api/agent/tasks/{task_id}")
        assert get_res.status_code == 200
        assert get_res.json()["task_id"] == task_id

        # List tasks
        list_res = client.get("/api/agent/tasks?limit=10")
        assert list_res.status_code == 200
        task_list = list_res.json()
        assert any(t["task_id"] == task_id for t in task_list["tasks"])

        # Get task events
        events_res = client.get(f"/api/agent/tasks/{task_id}/events")
        assert events_res.status_code == 200
        events_data = events_res.json()
        assert "events" in events_data
        assert len(events_data["events"]) >= 1

        # Kill task via kill switch
        kill_res = client.post(f"/api/agent/tasks/{task_id}/kill")
        assert kill_res.status_code == 200
        killed_task = kill_res.json()
        assert killed_task["status"] == "cancelled"
        assert killed_task["current_state"] == "CANCELLED"

        # Verify report endpoint handles cancelled/early task cleanly
        rep_res = client.get(f"/api/agent/tasks/{task_id}/report")
        assert rep_res.status_code == 200
        assert rep_res.json()["task_id"] == task_id
    finally:
        planner.generate_plan = original_generate
