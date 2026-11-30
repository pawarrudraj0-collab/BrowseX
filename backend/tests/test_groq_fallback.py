"""Tests for automatic Gemini -> Groq emergency fallback and PROVIDER_FALLBACK events."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.agent.decision import AgentDecisionEngine
from app.agent.schemas import ActionProposal
from app.browser.schemas import PageMetadata, PageObservation
from app.core.config import settings
from app.planner.schemas import (
    GeminiPlanDraft,
    PlanGenerationRequest,
    ResearchCriteria,
    ResearchPlan,
    ResearchSource,
    ResearchStep,
    VerificationRequirement,
)
from app.planner.service import GeminiPlannerService
from app.research.extractor import ResearchExtractor
from app.research.schemas import ExtractionDraft, ExtractedFindingDraft, SourceRecord


@pytest.mark.asyncio
async def test_planner_falls_back_to_groq_on_429(monkeypatch: pytest.MonkeyPatch) -> None:
    """When Gemini raises 429/rate-limit, planner falls back to Groq and returns groq:* metadata."""
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaSyD-FakeKeyForTest12345678901234")
    monkeypatch.setattr(settings, "groq_api_key", "gsk_FakeGroqKeyForTest12345678901234")
    monkeypatch.setattr(settings, "gemini_max_retries", 0)

    mock_client = MagicMock()
    err_429 = Exception("429 RESOURCE_EXHAUSTED: Quota exceeded")
    mock_client.aio.models.generate_content = AsyncMock(side_effect=err_429)

    draft = GeminiPlanDraft(
        topic="Python Courses",
        objective_summary="Compare Python courses",
        intent="comparison",
        target_source_count=1,
        criteria=[ResearchCriteria(name="Price", description="Course cost", expected_data_type="currency")],
        sources=[ResearchSource(source_id="src_1", purpose="Official", suggested_search_query="python course")],
        steps=[
            ResearchStep(
                step_id="step_1",
                description="Check price",
                source_id="src_1",
                expected_information="price",
                success_condition="found",
            )
        ],
        verification_requirements=[VerificationRequirement(requirement="exact", validation_method="verbatim")],
        completion_conditions=["All required research findings verified"],
    )

    with patch("app.planner.service.call_groq_json", new=AsyncMock(return_value=(draft, "openai/gpt-oss-20b"))):
        svc = GeminiPlannerService(client=mock_client)
        plan, meta = await svc.generate_plan(PlanGenerationRequest(objective="Find Python courses"))

    assert plan.topic == "Python Courses"
    assert meta.model == "groq:openai/gpt-oss-20b"


@pytest.mark.asyncio
async def test_decision_and_extractor_fallback_to_groq_and_verify_verbatim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision engine and extractor fall back to Groq on 429 while keeping strict verbatim check."""
    monkeypatch.setattr(settings, "gemini_api_key", "AIzaSyD-FakeKeyForTest12345678901234")
    monkeypatch.setattr(settings, "groq_api_key", "gsk_FakeGroqKeyForTest12345678901234")

    mock_client = MagicMock()
    mock_client.aio.models.generate_content = AsyncMock(side_effect=Exception("429 rate limit exceeded"))

    plan = ResearchPlan(
        original_objective="Check Python version",
        objective_summary="Check Python version",
        topic="Python",
        intent="fact_finding",
        target_source_count=1,
        criteria=[ResearchCriteria(name="version", description="Latest version", expected_data_type="text")],
        sources=[ResearchSource(source_id="src_1", purpose="Python.org", suggested_search_query="python")],
        steps=[
            ResearchStep(
                step_id="step_1",
                description="Visit python.org",
                source_id="src_1",
                expected_information="version",
                success_condition="found",
            )
        ],
        verification_requirements=[VerificationRequirement(requirement="exact", validation_method="verbatim")],
        completion_conditions=["All required research findings verified"],
    )
    obs = PageObservation(
        session_id="sess_1",
        url="https://www.python.org/downloads/",
        title="Download Python",
        visible_text="Latest Python 3.14.0 is now available for download.",
        text_truncated=False,
        metadata=PageMetadata(),
        interactive_elements=[],
        elements_truncated=False,
        observed_at=datetime.now(timezone.utc),
    )

    proposal_draft = ActionProposal(
        action_type="FINISH",
        reason="Found version",
        expected_outcome="Done",
    )
    with patch("app.agent.decision.call_groq_json", new=AsyncMock(return_value=(proposal_draft, "openai/gpt-oss-20b"))):
        engine = AgentDecisionEngine(client=mock_client)
        prop = await engine.propose_next_action(
            objective="Check Python version",
            plan=plan,
            current_step=plan.steps[0],
            current_observation=obs,
            recent_actions=[],
            remaining_budget=10,
        )
        assert prop.action_type == "FINISH"
        assert engine.last_fallback_event is not None
        assert engine.last_fallback_event["provider"] == "groq"

    extraction_draft = ExtractionDraft(
        findings=[
            ExtractedFindingDraft(
                entity_name="Python",
                field_name="version",
                value="3.14.0",
                verbatim_quote="Latest Python 3.14.0 is now available",
                confidence=0.95,
            ),
            ExtractedFindingDraft(
                entity_name="Python",
                field_name="price",
                value="Free",
                verbatim_quote="Hallucinated quote not in page",
                confidence=0.9,
            ),
        ],
        unmentioned_fields=[],
    )
    src = SourceRecord(
        source_id="src_1",
        task_id="task_1",
        url="https://www.python.org/downloads/",
        canonical_url="https://www.python.org/downloads/",
        domain="www.python.org",
        title="Download Python",
    )
    with patch("app.research.extractor.call_groq_json", new=AsyncMock(return_value=(extraction_draft, "openai/gpt-oss-20b"))):
        extractor = ResearchExtractor(client=mock_client)
        findings, snippets, missing = await extractor.extract(
            task_id="task_1",
            source=src,
            observation=obs,
            plan=plan,
        )
        assert len(findings) == 1
        assert findings[0].value == "3.14.0"
        assert len(snippets) == 1
        assert extractor.last_fallback_event is not None
        assert extractor.last_fallback_event["provider"] == "groq"


def test_aq_token_redacted() -> None:
    """AQ. API tokens are scrubbed alongside AIza and gsk_ keys."""
    from app.core.redaction import redact_secrets

    sample = "Failed auth with token AQ.AbCdEfGhIjKlMnOpQrStUvWxYz1234567890"
    scrubbed = redact_secrets(sample)
    assert "AQ." not in scrubbed
    assert "[REDACTED_API_KEY]" in scrubbed


def test_report_generator_no_hardcoded_course_criteria_leak() -> None:
    """Report generator uses plan/finding criteria without injecting price/duration/curriculum/beginner_suitability."""
    from app.research.report_generator import ResearchReportGenerator
    from app.research.schemas import ResearchFinding

    gen = ResearchReportGenerator()
    src = SourceRecord(
        source_id="src_1",
        task_id="t_doc",
        url="https://fastapi.tiangolo.com/",
        canonical_url="https://fastapi.tiangolo.com/",
        domain="fastapi.tiangolo.com",
        title="FastAPI",
    )
    finding = ResearchFinding(
        task_id="t_doc",
        source_id="src_1",
        entity_name="FastAPI",
        field_name="core_positioning",
        value="Modern, fast web framework for building APIs with Python",
        confidence=0.95,
        evidence_snippet_id="snip_1",
        verbatim_quote="FastAPI is a modern, fast (high-performance), web framework for building APIs with Python",
        verification_status="verified",
    )

    report = gen.generate_report(
        task_id="t_doc",
        objective="Compare FastAPI and Flask",
        topic="Web Frameworks",
        sources=[src],
        findings=[finding],
        missing_data=[],
        contradictions=[],
        required_fields=["core_positioning", "primary_features"],
    )
    entry = report.comparison_matrix[0]
    assert "core_positioning" in entry.fields
    assert "primary_features" in entry.fields
    for leaked in ("price", "duration", "curriculum", "beginner_suitability"):
        assert leaked not in entry.fields
        assert leaked not in entry.missing_fields


@pytest.mark.asyncio
async def test_multi_url_navigation_prevents_revisit_and_premature_finish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision engine redirects duplicate NAVIGATE or premature FINISH to unvisited target URLs."""
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "groq_api_key", None)

    plan = ResearchPlan(
        original_objective="Compare https://fastapi.tiangolo.com/ and https://flask.palletsprojects.com/",
        objective_summary="Compare FastAPI and Flask",
        topic="Frameworks",
        intent="comparison",
        target_source_count=2,
        criteria=[ResearchCriteria(name="core_positioning", description="Positioning", expected_data_type="text")],
        sources=[
            ResearchSource(source_id="src_1", purpose="FastAPI", suggested_search_query="https://fastapi.tiangolo.com/"),
            ResearchSource(source_id="src_2", purpose="Flask", suggested_search_query="https://flask.palletsprojects.com/"),
        ],
        steps=[
            ResearchStep(
                step_id="step_2",
                description="Visit Flask",
                source_id="src_2",
                expected_information="positioning",
                success_condition="found",
            )
        ],
        verification_requirements=[VerificationRequirement(requirement="exact", validation_method="verbatim")],
        completion_conditions=["All required research findings verified"],
    )
    obs = PageObservation(
        session_id="sess_1",
        url="https://fastapi.tiangolo.com/",
        title="FastAPI",
        visible_text="FastAPI framework",
        text_truncated=False,
        metadata=PageMetadata(),
        interactive_elements=[],
        elements_truncated=False,
        observed_at=datetime.now(timezone.utc),
    )

    engine = AgentDecisionEngine(client=None)
    # After visiting FastAPI, heuristic would normally propose FINISH, but Flask is still unvisited
    prop = await engine.propose_next_action(
        objective=plan.original_objective,
        plan=plan,
        current_step=plan.steps[0],
        current_observation=obs,
        recent_actions=[],
        remaining_budget=10,
        visited_urls=["https://fastapi.tiangolo.com/"],
    )
    assert prop.action_type == "NAVIGATE"
    assert prop.target == "https://flask.palletsprojects.com/"


@pytest.mark.asyncio
async def test_runtime_model_switcher_and_primary_groq(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify /api/planner/models, /api/planner/model, /api/health, and primary Groq routing."""
    from fastapi.testclient import TestClient
    from app.main import create_app

    monkeypatch.setattr(settings, "gemini_api_key", "AIzaSyD-FakeKeyForTest12345678901234")
    monkeypatch.setattr(settings, "groq_api_key", "gsk_FakeGroqKeyForTest12345678901234")
    settings.reset_active_model()

    app = create_app()
    with TestClient(app) as client:
        models_res = client.get("/api/planner/models")
        assert models_res.status_code == 200
        models_data = models_res.json()
        assert len(models_data["models"]) == 4
        assert all(m["available"] is True for m in models_data["models"])

        switch_res = client.post(
            "/api/planner/model",
            json={"provider": "groq", "model": "llama-3.3-70b-versatile"},
        )
        assert switch_res.status_code == 200
        assert switch_res.json()["label"] == "groq · llama-3.3-70b-versatile"

        health_res = client.get("/api/health")
        assert health_res.status_code == 200
        assert health_res.json()["planner_model"] == "groq · llama-3.3-70b-versatile"

        bad_res = client.post(
            "/api/planner/model",
            json={"provider": "groq", "model": "invalid-model"},
        )
        assert bad_res.status_code == 422

    # Verify primary Groq routing in GeminiPlannerService without touching Gemini
    draft = GeminiPlanDraft(
        topic="Web Frameworks",
        objective_summary="Compare FastAPI and Flask",
        intent="comparison",
        target_source_count=2,
        criteria=[ResearchCriteria(name="core_positioning", description="Positioning", expected_data_type="text")],
        sources=[
            ResearchSource(source_id="src_1", purpose="FastAPI", suggested_search_query="https://fastapi.tiangolo.com/"),
            ResearchSource(source_id="src_2", purpose="Flask", suggested_search_query="https://flask.palletsprojects.com/"),
        ],
        steps=[
            ResearchStep(
                step_id="step_1",
                description="Visit FastAPI",
                source_id="src_1",
                expected_information="positioning",
                success_condition="found",
            )
        ],
        verification_requirements=[VerificationRequirement(requirement="exact", validation_method="verbatim")],
        completion_conditions=["All required research findings verified"],
    )
    with patch("app.planner.service.call_groq_json", new=AsyncMock(return_value=(draft, "llama-3.3-70b-versatile"))):
        svc = GeminiPlannerService()
        plan, meta = await svc.generate_plan(PlanGenerationRequest(objective="Compare FastAPI and Flask"))
        assert meta.model == "groq:llama-3.3-70b-versatile"
        assert plan.topic == "Web Frameworks"

    settings.reset_active_model()
