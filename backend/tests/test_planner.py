import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
from google.genai import errors
import pytest

from app.core.config import settings
from app.main import create_app
from app.planner.exceptions import (
    PlannerAuthenticationError,
    PlannerConfigurationError,
    PlannerGenerationError,
    PlannerModelUnavailableError,
    PlannerRateLimitError,
    PlannerTimeoutError,
    PlannerValidationError,
)
from app.planner.schemas import (
    GeminiPlanDraft,
    PlanGenerationRequest,
    ResearchCriteria,
    ResearchSource,
    ResearchStep,
    VerificationRequirement,
)
from app.planner.service import GeminiPlannerService
from app.planner.validator import validate_plan_draft


@pytest.fixture(autouse=True)
def _isolate_gemini_provider(monkeypatch: pytest.MonkeyPatch):
    """Isolate planner unit tests from local .env Groq defaults."""
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "groq_api_key", None)
    settings.reset_active_model()
    yield
    settings.reset_active_model()


VALID_DRAFT_DICT = {
    "objective_summary": "Identify and compare 3 leading online Python courses.",
    "topic": "Python Programming Online Courses",
    "intent": "Course comparison and recommendation",
    "target_source_count": 3,
    "criteria": [
        {
            "name": "Price",
            "description": "Cost or subscription price of the course.",
            "required": True,
            "expected_data_type": "currency",
        },
        {
            "name": "Duration",
            "description": "Estimated hours or weeks to complete.",
            "required": True,
            "expected_data_type": "string",
        },
        {
            "name": "Curriculum",
            "description": "Topics covered and hands-on projects.",
            "required": True,
            "expected_data_type": "string",
        },
        {
            "name": "Beginner Suitability",
            "description": "Whether prior coding experience is expected.",
            "required": True,
            "expected_data_type": "boolean",
        },
    ],
    "sources": [
        {
            "source_id": "src_coursera",
            "purpose": "Coursera Python for Everybody specialization.",
            "suggested_search_query": "Coursera Python for Everybody Charles Severance",
        },
        {
            "source_id": "src_udemy",
            "purpose": "Udemy 100 Days of Code Python course.",
            "suggested_search_query": "Udemy 100 Days of Code Python Angela Yu",
        },
        {
            "source_id": "src_edx",
            "purpose": "edX CS50P Introduction to Programming with Python.",
            "suggested_search_query": "edX CS50P Introduction to Programming with Python",
        },
    ],
    "steps": [
        {
            "step_id": "step_1",
            "description": "Navigate to Coursera course page.",
            "source_id": "src_coursera",
            "expected_information": "Syllabus, pricing model, duration.",
            "success_condition": "Course details and curriculum visible.",
        },
        {
            "step_id": "step_2",
            "description": "Navigate to Udemy course page.",
            "source_id": "src_udemy",
            "expected_information": "Price, length in video hours, prerequisites.",
            "success_condition": "Tuition and content breakdown extracted.",
        },
        {
            "step_id": "step_3",
            "description": "Navigate to edX CS50P course page.",
            "source_id": "src_edx",
            "expected_information": "Free audit vs verified certificate options and duration.",
            "success_condition": "Course structure and prerequisites extracted.",
        },
    ],
    "verification_requirements": [
        {
            "requirement": "Verify current course pricing on official platform pages.",
            "validation_method": "Confirm currency amount from official course header.",
        },
        {
            "requirement": "Verify prerequisites state whether prior coding is required.",
            "validation_method": "Extract explicit prerequisite text from course overview.",
        },
    ],
    "completion_conditions": [
        "Extracted duration, pricing, and curriculum for all three courses.",
        "Verified all comparison criteria against official course landing pages.",
    ],
}


def _create_mock_client(response_text: str | None = None, side_effect: Exception | None = None) -> MagicMock:
    client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = response_text
    if side_effect:
        client.aio.models.generate_content = AsyncMock(side_effect=side_effect)
    else:
        client.aio.models.generate_content = AsyncMock(return_value=mock_response)
    return client


# --- 1. Validator Unit Tests ---


def test_validator_success() -> None:
    draft = GeminiPlanDraft(**VALID_DRAFT_DICT)
    plan = validate_plan_draft(draft, "Find three suitable online courses for learning Python.")
    assert plan.original_objective == "Find three suitable online courses for learning Python."
    assert plan.topic == "Python Programming Online Courses"
    assert len(plan.sources) == 3
    assert len(plan.steps) == 3
    assert len(plan.criteria) == 4
    assert plan.plan_id is not None
    assert plan.created_at is not None


def test_validator_rejects_empty_objective() -> None:
    draft = GeminiPlanDraft(**VALID_DRAFT_DICT)
    with pytest.raises(PlannerValidationError, match="Original objective must not be empty"):
        validate_plan_draft(draft, "   ")


def test_validator_rejects_duplicate_source_ids() -> None:
    data = json.loads(json.dumps(VALID_DRAFT_DICT))
    data["sources"][1]["source_id"] = "src_coursera"  # duplicate
    draft = GeminiPlanDraft(**data)
    with pytest.raises(PlannerValidationError, match="Duplicate source_id detected"):
        validate_plan_draft(draft, "Compare courses")


def test_validator_rejects_duplicate_step_ids() -> None:
    data = json.loads(json.dumps(VALID_DRAFT_DICT))
    data["steps"][1]["step_id"] = "step_1"  # duplicate
    draft = GeminiPlanDraft(**data)
    with pytest.raises(PlannerValidationError, match="Duplicate step_id detected"):
        validate_plan_draft(draft, "Compare courses")


def test_validator_rejects_invalid_source_reference() -> None:
    data = json.loads(json.dumps(VALID_DRAFT_DICT))
    data["steps"][0]["source_id"] = "src_unknown_vendor"
    draft = GeminiPlanDraft(**data)
    with pytest.raises(PlannerValidationError, match="references unknown source_id"):
        validate_plan_draft(draft, "Compare courses")


def test_validator_rejects_excessive_sources() -> None:
    draft = GeminiPlanDraft(**VALID_DRAFT_DICT)
    with pytest.raises(PlannerValidationError, match="Plan exceeds maximum allowed sources"):
        validate_plan_draft(draft, "Compare courses", max_sources=2)


def test_validator_rejects_excessive_steps() -> None:
    draft = GeminiPlanDraft(**VALID_DRAFT_DICT)
    with pytest.raises(PlannerValidationError, match="Plan exceeds maximum allowed steps"):
        validate_plan_draft(draft, "Compare courses", max_steps=2)


@pytest.mark.parametrize(
    "forbidden_snippet",
    [
        "<script>alert(1)</script>",
        "javascript:void(0)",
        "eval('malicious')",
        "exec('import os')",
        "subprocess.run(['dir'])",
        "document.cookie",
        "rm -rf /",
        "file:///etc/passwd",
        "playwright.page.goto",
    ],
)
def test_validator_rejects_executable_or_dangerous_code(forbidden_snippet: str) -> None:
    data = json.loads(json.dumps(VALID_DRAFT_DICT))
    data["steps"][0]["description"] = f"Check course and run {forbidden_snippet}"
    draft = GeminiPlanDraft(**data)
    with pytest.raises(PlannerValidationError, match="forbidden executable code or script pattern"):
        validate_plan_draft(draft, "Compare courses")


def test_validator_rejects_empty_completion_conditions() -> None:
    data = json.loads(json.dumps(VALID_DRAFT_DICT))
    data["completion_conditions"] = ["   ", "ok"]  # too short / empty
    draft = GeminiPlanDraft(**data)
    with pytest.raises(PlannerValidationError, match="Completion condition"):
        validate_plan_draft(draft, "Compare courses")


# --- 2. Service Unit Tests ---


@pytest.mark.asyncio
async def test_service_unconfigured_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "groq_api_key", None)
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    settings.reset_active_model()
    service = GeminiPlannerService()
    assert not service.is_configured
    status = service.get_status()
    assert not status.ready
    assert not status.configured

    with pytest.raises(PlannerConfigurationError, match="Gemini API key is not configured"):
        await service.generate_plan(PlanGenerationRequest(objective="Compare Python courses"))


@pytest.mark.asyncio
async def test_service_successful_plan_generation() -> None:
    mock_client = _create_mock_client(response_text=json.dumps(VALID_DRAFT_DICT))
    service = GeminiPlannerService(client=mock_client)
    assert service.is_configured
    status = service.get_status()
    assert status.ready
    assert status.configured

    plan, metadata = await service.generate_plan(
        PlanGenerationRequest(objective="Compare three Python courses")
    )
    assert plan.topic == "Python Programming Online Courses"
    assert metadata.model == settings.gemini_model
    assert metadata.retries_used == 0


@pytest.mark.asyncio
async def test_service_timeout_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_max_retries", 0)
    mock_client = _create_mock_client(side_effect=asyncio.TimeoutError())
    service = GeminiPlannerService(client=mock_client)

    with pytest.raises(PlannerTimeoutError, match="timed out"):
        await service.generate_plan(PlanGenerationRequest(objective="Compare Python courses"))


@pytest.mark.asyncio
async def test_service_rate_limit_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_max_retries", 0)
    api_err = errors.APIError(429, {"error": {"message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED"}})
    mock_client = _create_mock_client(side_effect=api_err)
    service = GeminiPlannerService(client=mock_client)

    with pytest.raises(PlannerRateLimitError, match="rate limit or quota exceeded"):
        await service.generate_plan(PlanGenerationRequest(objective="Compare Python courses"))


@pytest.mark.asyncio
async def test_service_authentication_failure() -> None:
    api_err = errors.APIError(401, {"error": {"message": "Invalid API key", "status": "UNAUTHENTICATED"}})
    mock_client = _create_mock_client(side_effect=api_err)
    service = GeminiPlannerService(client=mock_client)

    with pytest.raises(PlannerAuthenticationError, match="authentication failed"):
        await service.generate_plan(PlanGenerationRequest(objective="Compare Python courses"))


@pytest.mark.asyncio
async def test_service_model_unavailable() -> None:
    api_err = errors.APIError(404, {"error": {"message": "Model not found", "status": "NOT_FOUND"}})
    mock_client = _create_mock_client(side_effect=api_err)
    service = GeminiPlannerService(client=mock_client)

    with pytest.raises(PlannerModelUnavailableError, match="unavailable"):
        await service.generate_plan(PlanGenerationRequest(objective="Compare Python courses"))


@pytest.mark.asyncio
async def test_service_malformed_json_response() -> None:
    mock_client = _create_mock_client(response_text="{invalid json: not closed")
    service = GeminiPlannerService(client=mock_client)

    with pytest.raises(PlannerValidationError, match="did not conform to the plan schema"):
        await service.generate_plan(PlanGenerationRequest(objective="Compare Python courses"))


@pytest.mark.asyncio
async def test_service_empty_response() -> None:
    mock_client = _create_mock_client(response_text="")
    service = GeminiPlannerService(client=mock_client)

    with pytest.raises(PlannerGenerationError, match="empty response"):
        await service.generate_plan(PlanGenerationRequest(objective="Compare Python courses"))


# --- 3. API Integration Tests ---


def test_api_status_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "groq_api_key", None)
    settings.reset_active_model()
    app = create_app()
    with TestClient(app) as client:
        res = client.get("/api/planner/status")
        assert res.status_code == 200
        data = res.json()
        assert data["configured"] is False
        assert data["ready"] is False
        assert "not configured" in data["message"]


def test_api_plan_endpoint_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "groq_api_key", None)
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    settings.reset_active_model()
    app = create_app()
    with TestClient(app) as client:
        res = client.post("/api/planner/plan", json={"objective": "Find Python courses"})
        assert res.status_code == 503
        assert "Gemini API key is not configured" in res.json()["detail"]


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"objective": ""},
        {"objective": "   "},
        {"objective": "a"},
        {"objective": "a" * 2001},
        {"objective": "Valid objective", "preferred_source_count": 0},
        {"objective": "Valid objective", "preferred_source_count": 25},
    ],
)
def test_api_plan_validation_errors(invalid_payload: dict[str, object]) -> None:
    app = create_app()
    with TestClient(app) as client:
        res = client.post("/api/planner/plan", json=invalid_payload)
        assert res.status_code == 422


def test_api_plan_success_with_mocked_gemini() -> None:
    mock_client = _create_mock_client(response_text=json.dumps(VALID_DRAFT_DICT))
    planner_service = GeminiPlannerService(client=mock_client)

    app = create_app()
    app.state.planner_service = planner_service

    with TestClient(app) as client:
        res = client.post(
            "/api/planner/plan",
            json={
                "objective": "Find three suitable online courses for learning Python.",
                "preferred_source_count": 3,
                "comparison_criteria": ["Price", "Duration", "Curriculum"],
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert "plan" in data
        assert data["plan"]["topic"] == "Python Programming Online Courses"
        assert len(data["plan"]["sources"]) == 3
        assert len(data["plan"]["steps"]) == 3
        assert data["model"] == settings.gemini_model


def test_api_plan_timeout_returns_504(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_max_retries", 0)
    mock_client = _create_mock_client(side_effect=asyncio.TimeoutError())
    planner_service = GeminiPlannerService(client=mock_client)

    app = create_app()
    app.state.planner_service = planner_service

    with TestClient(app) as client:
        res = client.post(
            "/api/planner/plan",
            json={"objective": "Find three suitable online courses for learning Python."},
        )
        assert res.status_code == 504
        assert "timed out" in res.json()["detail"]


def test_api_plan_rate_limit_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_max_retries", 0)
    api_err = errors.APIError(429, {"error": {"message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED"}})
    mock_client = _create_mock_client(side_effect=api_err)
    planner_service = GeminiPlannerService(client=mock_client)

    app = create_app()
    app.state.planner_service = planner_service

    with TestClient(app) as client:
        res = client.post(
            "/api/planner/plan",
            json={"objective": "Find three suitable online courses for learning Python."},
        )
        assert res.status_code == 429
        assert "rate limit" in res.json()["detail"]


def test_api_plan_auth_failure_returns_502() -> None:
    api_err = errors.APIError(401, {"error": {"message": "Invalid API key", "status": "UNAUTHENTICATED"}})
    mock_client = _create_mock_client(side_effect=api_err)
    planner_service = GeminiPlannerService(client=mock_client)

    app = create_app()
    app.state.planner_service = planner_service

    with TestClient(app) as client:
        res = client.post(
            "/api/planner/plan",
            json={"objective": "Find three suitable online courses for learning Python."},
        )
        assert res.status_code == 502
        assert "authentication failed" in res.json()["detail"]
