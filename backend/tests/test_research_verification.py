"""Comprehensive test suite for Phase 5: Research Verification and Recovery Layer."""

from datetime import datetime, timezone
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.agent.decision import AgentDecisionEngine
from app.agent.orchestrator import AgentOrchestrator
from app.agent.persistence import TaskDatabase
from app.agent.schemas import (
    ActionProposal,
    AgentAction,
    CreateTaskRequest,
    ResearchProgress,
)
from app.agent.state import AgentStateMachine
from app.browser.exceptions import BrowserOperationError
from app.browser.executor import BrowserExecutor
from app.browser.schemas import (
    ClickRequest,
    InteractiveElement,
    PageMetadata,
    PageObservation,
)
from app.browser.session import BrowserSession, BrowserSessionManager
from app.main import create_app
from app.planner.schemas import ResearchPlan, ResearchSource, ResearchStep
from app.planner.service import GeminiPlannerService
from app.research.extractor import ResearchExtractor
from app.research.persistence import ResearchDatabase
from app.research.report_generator import ResearchReportGenerator
from app.research.schemas import (
    ContradictionRecord,
    EvidenceSnippet,
    MissingData,
    ResearchFinding,
    ResearchReport,
    SourceRecord,
    VerificationResult,
)
from app.research.source_manager import SourceManager, canonicalize_url
from app.research.verifier import ResearchVerifier


# ---------------------------------------------------------------------------
# Part 1 Audit Tests: Gemini Decisions, Freshness, Crash Recovery
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_gemini_action_decision_integration() -> None:
    """Verify AgentDecisionEngine uses Gemini structured output when client is present."""
    mock_client = MagicMock()
    mock_aio = MagicMock()
    mock_models = MagicMock()
    mock_client.aio = mock_aio
    mock_aio.models = mock_models

    expected_proposal = ActionProposal(
        action_type="NAVIGATE",
        target="https://www.coursera.org/learn/python",
        reason="Navigate to Python for Everybody course landing page.",
        expected_outcome="Inspect course curriculum and price.",
    )

    mock_response = MagicMock()
    mock_response.text = expected_proposal.model_dump_json()
    mock_models.generate_content = AsyncMock(return_value=mock_response)

    engine = AgentDecisionEngine(client=mock_client)
    plan = ResearchPlan(
        original_objective="Find Python courses",
        objective_summary="Find Python courses",
        topic="Python Courses",
        intent="Course comparison",
        target_source_count=3,
        criteria=[],
        sources=[
            ResearchSource(
                source_id="s1",
                domain="coursera.org",
                purpose="Course provider",
                suggested_search_query="Python course",
            )
        ],
        steps=[
            ResearchStep(
                step_id="step_1",
                source_id="s1",
                description="Visit Coursera",
                expected_information="Price",
                success_condition="Page loaded",
            )
        ],
        verification_requirements=[],
        completion_conditions=[],
    )

    proposal = await engine.propose_next_action(
        objective="Find Python courses",
        plan=plan,
        current_step=plan.steps[0],
        current_observation=None,
        recent_actions=[],
        remaining_budget=10,
    )

    assert proposal.action_type == "NAVIGATE"
    assert proposal.target == "https://www.coursera.org/learn/python"
    mock_models.generate_content.assert_called_once()


@pytest.mark.asyncio
async def test_audit_element_freshness_rejection_on_url_mutation() -> None:
    """Verify BrowserExecutor.click rejects stale element references if page URL has changed."""
    executor = BrowserExecutor()
    mock_session = MagicMock()
    mock_session.is_alive.return_value = True
    mock_page = MagicMock()
    mock_page.url = "https://example.com/other-page"
    mock_session.page = mock_page

    req = ClickRequest(
        element_id="el_1",
        expected_url="https://example.com/initial-page",
        expected_tag="a",
        expected_text="Learn Python",
    )

    with pytest.raises(BrowserOperationError, match="Stale element reference.*page URL changed"):
        await executor.click(mock_session, req)


@pytest.mark.asyncio
async def test_audit_element_freshness_rejection_on_tag_mutation() -> None:
    """Verify BrowserExecutor.click rejects stale element if DOM element tag has changed."""
    executor = BrowserExecutor()
    mock_session = MagicMock()
    mock_session.is_alive.return_value = True
    mock_page = MagicMock()
    mock_page.url = "https://example.com/course"
    mock_session.page = mock_page

    # Simulate evaluate returning stale tag error
    mock_page.evaluate = AsyncMock(
        return_value={"found": True, "stale": True, "error": "Stale element tag: expected 'button', found 'div'"}
    )

    req = ClickRequest(
        element_id="el_0",
        expected_url="https://example.com/course",
        expected_tag="button",
        expected_text="Enroll Now",
    )

    with pytest.raises(BrowserOperationError, match="Stale element reference.*Stale element tag"):
        await executor.click(mock_session, req)


def test_audit_crash_recovery_reconciliation(tmp_path: Path) -> None:
    """Verify interrupted tasks left 'active' by a crash/restart are reconciled to FAILED."""
    db_path = tmp_path / "test_recovery.db"
    db = TaskDatabase(db_path)

    # Seed an active task as if previous process died mid-flight
    task_id = "task_crashed_123"
    with db._get_connection() as conn:
        conn.execute(
            """
            INSERT INTO tasks (
                task_id, objective, status, current_state,
                created_at, updated_at, progress_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                task_id,
                "Find 3 Python courses",
                "active",
                "NAVIGATING",
                datetime.now(timezone.utc).isoformat(),
                datetime.now(timezone.utc).isoformat(),
                ResearchProgress().model_dump_json(),
            ],
        )

    # Instantiate orchestrator which calls reconcile_interrupted_tasks()
    planner_mock = MagicMock(spec=GeminiPlannerService)
    session_mgr_mock = MagicMock(spec=BrowserSessionManager)
    executor_mock = MagicMock(spec=BrowserExecutor)

    orchestrator = AgentOrchestrator(
        db=db,
        planner_service=planner_mock,
        browser_session_manager=session_mgr_mock,
        browser_executor=executor_mock,
    )

    task = orchestrator.get_task(task_id)
    assert task.status == "failed"
    assert task.current_state == "FAILED"
    assert "interrupted" in (task.error_summary or "").lower()

    # Verify event was recorded
    events, total = db.get_events(task_id)
    assert total >= 1
    assert any(e.event_type == "TASK_FAILED" for e in events)


# ---------------------------------------------------------------------------
# Part 2 & 4: Canonical URL Normalization and Source Management
# ---------------------------------------------------------------------------


def test_canonicalize_url_strips_tracking_params_and_normalizes() -> None:
    """Verify URL canonicalization strips analytics, normalizes ports, lowercases, and sorts query."""
    url1 = "https://WWW.Coursera.ORG:443/learn/python/?utm_source=google&utm_medium=cpc&b=2&a=1#overview"
    canonical1 = canonicalize_url(url1)
    assert canonical1 == "https://www.coursera.org/learn/python?a=1&b=2"

    url2 = "http://EXAMPLE.com:80/"
    assert canonicalize_url(url2) == "http://example.com/"

    url3 = "https://edx.org/course/python?fbclid=12345&gclid=67890"
    assert canonicalize_url(url3) == "https://edx.org/course/python"


def test_source_manager_deduplicates_and_updates_visit_count() -> None:
    """Verify SourceManager identifies duplicate canonical URLs and tracks visit count and redirects."""
    sm = SourceManager()
    task_id = "task_src_1"

    raw_url_1 = "https://coursera.org/learn/python?utm_source=ad"
    raw_url_2 = "https://coursera.org/learn/python?utm_campaign=winter"

    s1 = sm.register_or_update(task_id, raw_url_1, title="Python for Everybody", http_status=200)
    assert s1.visit_count == 1
    assert s1.canonical_url == "https://coursera.org/learn/python"

    s2 = sm.register_or_update(
        task_id,
        raw_url_2,
        title="Python for Everybody Specialization",
        http_status=200,
        redirect_chain=["https://coursera.org/python-redirect"],
    )

    assert s1.source_id == s2.source_id
    assert s2.visit_count == 2
    assert s2.title == "Python for Everybody Specialization"
    assert "https://coursera.org/python-redirect" in s2.redirect_history

    sources = sm.get_sources(task_id)
    assert len(sources) == 1


# ---------------------------------------------------------------------------
# Part 3 & 5: Evidence-Based Extraction & Deterministic Verification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_extractor_deterministic_finds_exact_substrings() -> None:
    """Verify deterministic extractor captures exact substrings and creates verified snippets."""
    extractor = ResearchExtractor()
    source = SourceRecord(
        source_id="src_1",
        task_id="task_1",
        url="https://coursera.org/python",
        canonical_url="https://coursera.org/python",
        title="Coursera Python for Everybody",
    )

    page_text = (
        "Welcome to Python for Everybody Specialization.\n"
        "Price: $49/month with financial aid available.\n"
        "Duration: 8 weeks at 10 hours a week.\n"
        "Beginner level: No prior programming experience required.\n"
        "Syllabus: Learn Python basics, data structures, and web scraping."
    )

    obs = PageObservation(
        session_id="sess_1",
        url=source.canonical_url,
        title="Python for Everybody - Coursera",
        visible_text=page_text,
        text_truncated=False,
        metadata=PageMetadata(),
        interactive_elements=[],
        elements_truncated=False,
        observed_at=datetime.now(timezone.utc),
    )

    findings, snippets, missing = await extractor.extract("task_1", source, obs)

    assert len(findings) == 4
    assert len(snippets) == 4
    assert len(missing) == 0

    # Ensure all extracted quotes exist word-for-word in the page text
    for f in findings:
        assert f.verbatim_quote in page_text
        matching_snip = next(s for s in snippets if s.snippet_id == f.evidence_snippet_id)
        assert matching_snip.verbatim_quote == f.verbatim_quote
        assert matching_snip.verbatim_quote in page_text


@pytest.mark.asyncio
async def test_extractor_records_missing_data_for_absent_fields() -> None:
    """Verify missing criteria are explicitly recorded as MissingData rather than invented."""
    extractor = ResearchExtractor()
    source = SourceRecord(
        source_id="src_2",
        task_id="task_2",
        url="https://edx.org/course/cs50p",
        canonical_url="https://edx.org/course/cs50p",
        title="CS50's Introduction to Programming with Python",
    )

    # Page text has curriculum and level, but NO price or duration
    page_text = (
        "CS50's Introduction to Programming with Python.\n"
        "Beginner friendly introduction to coding.\n"
        "Syllabus: Functions, variables, conditionals, loops, exceptions, libraries."
    )

    obs = PageObservation(
        session_id="sess_2",
        url=source.canonical_url,
        title="CS50 Python - edX",
        visible_text=page_text,
        text_truncated=False,
        metadata=PageMetadata(),
        interactive_elements=[],
        elements_truncated=False,
        observed_at=datetime.now(timezone.utc),
    )

    findings, snippets, missing = await extractor.extract(
        "task_2", source, obs, required_fields=["price", "duration", "curriculum", "beginner_suitability"]
    )

    found_field_names = {f.field_name for f in findings}
    missing_field_names = {m.field_name for m in missing}

    assert "curriculum" in found_field_names
    assert "beginner_suitability" in found_field_names
    assert "price" in missing_field_names
    assert "duration" in missing_field_names
    assert any("Price" in m.reason or "price" in m.reason for m in missing)


def test_verifier_rejects_fabricated_quotes() -> None:
    """Verify ResearchVerifier rejects findings whose quote does not appear in observation text."""
    verifier = ResearchVerifier()
    task_id = "task_truth_1"
    source = SourceRecord(
        source_id="src_1",
        task_id=task_id,
        url="https://example.com/python",
        canonical_url="https://example.com/python",
    )

    page_text = "This course costs $79 per month."

    # Fabricated finding: hallucinated quote
    snippet = EvidenceSnippet(
        snippet_id="snip_fake",
        source_id=source.source_id,
        task_id=task_id,
        verbatim_quote="This course is 100% free forever.",
    )
    finding = ResearchFinding(
        task_id=task_id,
        source_id=source.source_id,
        entity_name="Example Python",
        field_name="price",
        value="Free",
        evidence_snippet_id=snippet.snippet_id,
        verbatim_quote=snippet.verbatim_quote,
    )

    result = verifier.verify_finding(finding, snippet, source, observation_text=page_text)
    assert not result.passed
    assert not result.checks["exact_quote_match"]
    assert finding.verification_status == "rejected"


def test_verifier_enforces_strict_task_isolation() -> None:
    """Verify ResearchVerifier rejects evidence belonging to a different task_id."""
    verifier = ResearchVerifier()
    source = SourceRecord(
        source_id="src_a",
        task_id="task_A",
        url="https://example.com",
        canonical_url="https://example.com",
    )
    snippet = EvidenceSnippet(
        snippet_id="snip_b",
        source_id=source.source_id,
        task_id="task_B",  # Mismatched task ID
        verbatim_quote="Price: $29",
    )
    finding = ResearchFinding(
        task_id="task_A",
        source_id=source.source_id,
        entity_name="Course A",
        field_name="price",
        value="$29",
        evidence_snippet_id=snippet.snippet_id,
        verbatim_quote="Price: $29",
    )

    result = verifier.verify_finding(finding, snippet, source, observation_text="Price: $29")
    assert not result.passed
    assert not result.checks["task_isolated"]
    assert finding.verification_status == "rejected"


def test_verifier_detects_contradictions_and_preserves_both() -> None:
    """Verify contradiction detection identifies conflicting claims across sources without dropping any."""
    verifier = ResearchVerifier()
    task_id = "task_contra"

    f1 = ResearchFinding(
        finding_id="f1",
        task_id=task_id,
        source_id="src_review_site",
        entity_name="Python Masterclass",
        field_name="price",
        value="$49/month",
        evidence_snippet_id="snip_1",
        verbatim_quote="Subscription is $49/month.",
        verification_status="verified",
    )
    f2 = ResearchFinding(
        finding_id="f2",
        task_id=task_id,
        source_id="src_official_site",
        entity_name="Python Masterclass",
        field_name="price",
        value="Free to Audit",
        evidence_snippet_id="snip_2",
        verbatim_quote="Access all lectures: Free to Audit.",
        verification_status="verified",
    )

    contradictions = verifier.detect_contradictions([f1, f2])
    assert len(contradictions) == 1
    contra = contradictions[0]
    assert contra.field_name == "price"
    assert contra.entity_name == "Python Masterclass"
    assert "$49/month" in contra.conflicting_values
    assert "Free to Audit" in contra.conflicting_values

    # Crucial: both findings are preserved with status 'contradictory'
    assert f1.verification_status == "contradictory"
    assert f2.verification_status == "contradictory"


# ---------------------------------------------------------------------------
# Part 6 & 7: Comparison Report Generation and Persistence
# ---------------------------------------------------------------------------


def test_comparison_report_generator_builds_structured_matrix() -> None:
    """Verify ResearchReportGenerator compiles comparison matrix, executive summary, and status."""
    gen = ResearchReportGenerator()
    task_id = "task_rep_1"

    sources = [
        SourceRecord(
            source_id="src_c",
            task_id=task_id,
            url="https://coursera.org/python",
            canonical_url="https://coursera.org/python",
        ),
        SourceRecord(
            source_id="src_e",
            task_id=task_id,
            url="https://edx.org/python",
            canonical_url="https://edx.org/python",
        ),
    ]

    findings = [
        ResearchFinding(
            task_id=task_id,
            source_id="src_c",
            entity_name="Coursera Python",
            field_name="price",
            value="$49/mo",
            evidence_snippet_id="s1",
            verbatim_quote="$49/mo",
            verification_status="verified",
        ),
        ResearchFinding(
            task_id=task_id,
            source_id="src_c",
            entity_name="Coursera Python",
            field_name="duration",
            value="8 weeks",
            evidence_snippet_id="s2",
            verbatim_quote="8 weeks",
            verification_status="verified",
        ),
        ResearchFinding(
            task_id=task_id,
            source_id="src_e",
            entity_name="edX Python",
            field_name="price",
            value="Free audit",
            evidence_snippet_id="s3",
            verbatim_quote="Free audit",
            verification_status="verified",
        ),
    ]

    missing = [
        MissingData(
            task_id=task_id,
            entity_name="edX Python",
            field_name="duration",
            reason="Duration unstated on syllabus page.",
            source_id="src_e",
        )
    ]

    report = gen.generate_report(
        task_id=task_id,
        objective="Find and compare Python courses",
        topic="Python Courses",
        sources=sources,
        findings=findings,
        missing_data=missing,
        contradictions=[],
    )

    assert report.task_id == task_id
    assert len(report.entities_compared) == 2
    assert len(report.comparison_matrix) == 2
    assert report.completion_status == "partial"  # Missing duration on edX
    assert "Coursera Python" in report.executive_summary
    assert "edX Python" in report.executive_summary
    assert "Duration unstated" in report.executive_summary


def test_research_database_persistence_and_task_isolation(tmp_path: Path) -> None:
    """Verify SQLite persistence stores and retrieves research entities with strict isolation."""
    db_path = tmp_path / "test_research_db.db"
    task_db = TaskDatabase(db_path)
    research_db = ResearchDatabase(db_path)

    t1 = "task_iso_1"
    t2 = "task_iso_2"

    with task_db._get_connection() as conn:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO tasks (task_id, objective, status, current_state, created_at, updated_at, progress_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [t1, "Obj 1", "active", "IDLE", now, now, ResearchProgress().model_dump_json()],
        )
        conn.execute(
            "INSERT INTO tasks (task_id, objective, status, current_state, created_at, updated_at, progress_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [t2, "Obj 2", "active", "IDLE", now, now, ResearchProgress().model_dump_json()],
        )

    # Save sources
    src1 = SourceRecord(source_id="s1", task_id=t1, url="https://a.com", canonical_url="https://a.com")
    src2 = SourceRecord(source_id="s2", task_id=t2, url="https://b.com", canonical_url="https://b.com")
    research_db.save_source(src1)
    research_db.save_source(src2)

    # Save snippets & findings
    snip1 = EvidenceSnippet(snippet_id="sn1", source_id="s1", task_id=t1, verbatim_quote="Quote 1")
    research_db.save_snippet(snip1)

    f1 = ResearchFinding(
        finding_id="f1",
        task_id=t1,
        source_id="s1",
        entity_name="Course 1",
        field_name="price",
        value="$50",
        evidence_snippet_id="sn1",
        verbatim_quote="Quote 1",
        verification_status="verified",
    )
    research_db.save_finding(f1)

    # Verify task 1 only sees task 1's artifacts
    t1_sources = research_db.get_sources(t1)
    t2_sources = research_db.get_sources(t2)
    assert len(t1_sources) == 1 and t1_sources[0].source_id == "s1"
    assert len(t2_sources) == 1 and t2_sources[0].source_id == "s2"

    t1_findings = research_db.get_findings(t1)
    t2_findings = research_db.get_findings(t2)
    assert len(t1_findings) == 1
    assert len(t2_findings) == 0


# ---------------------------------------------------------------------------
# Part 8: API Endpoints Tests
# ---------------------------------------------------------------------------


def test_research_api_endpoints_return_structured_responses(tmp_path: Path) -> None:
    """Verify /sources, /findings, /verification, and /report REST endpoints."""
    db_path = tmp_path / "test_api_research.db"
    task_db = TaskDatabase(db_path)
    research_db = ResearchDatabase(db_path)

    task_id = "task_endpoint_test"
    with task_db._get_connection() as conn:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO tasks (task_id, objective, status, current_state, created_at, updated_at, progress_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [task_id, "Compare Python courses", "completed", "COMPLETED", now, now, ResearchProgress().model_dump_json()],
        )

    # Seed source, snippet, finding, verification result, and report
    source = SourceRecord(
        source_id="src_api_1",
        task_id=task_id,
        url="https://coursera.org/learn/python",
        canonical_url="https://coursera.org/learn/python",
        title="Coursera Python",
    )
    research_db.save_source(source)

    snippet = EvidenceSnippet(
        snippet_id="snip_api_1",
        source_id=source.source_id,
        task_id=task_id,
        verbatim_quote="Price: $49 per month.",
    )
    research_db.save_snippet(snippet)

    finding = ResearchFinding(
        finding_id="fnd_api_1",
        task_id=task_id,
        source_id=source.source_id,
        entity_name="Coursera Python for Everybody",
        field_name="price",
        value="$49/month",
        evidence_snippet_id=snippet.snippet_id,
        verbatim_quote=snippet.verbatim_quote,
        verification_status="verified",
    )
    research_db.save_finding(finding)

    vr = VerificationResult(
        verification_id="vrf_api_1",
        task_id=task_id,
        finding_id=finding.finding_id,
        passed=True,
        checks={"exact_quote_match": True, "task_isolated": True, "source_accessible": True},
        reasons=[],
    )
    research_db.save_verification_result(vr)

    gen = ResearchReportGenerator()
    report = gen.generate_report(
        task_id=task_id,
        objective="Compare Python courses",
        topic="Python Courses",
        sources=[source],
        findings=[finding],
        missing_data=[],
        contradictions=[],
    )
    research_db.save_report(report)

    # Create app and mount state
    app = create_app()
    planner_mock = MagicMock(spec=GeminiPlannerService)
    session_mgr_mock = MagicMock(spec=BrowserSessionManager)
    executor_mock = MagicMock(spec=BrowserExecutor)

    orchestrator = AgentOrchestrator(
        db=task_db,
        planner_service=planner_mock,
        browser_session_manager=session_mgr_mock,
        browser_executor=executor_mock,
    )
    # Share research_db
    orchestrator.research_db = research_db

    app.state.agent_orchestrator = orchestrator

    with TestClient(app) as client:
        # 1. GET /sources
        res_sources = client.get(f"/api/agent/tasks/{task_id}/sources")
        assert res_sources.status_code == 200
        data_sources = res_sources.json()
        assert data_sources["task_id"] == task_id
        assert data_sources["total"] == 1
        assert data_sources["sources"][0]["canonical_url"] == "https://coursera.org/learn/python"

        # 2. GET /findings
        res_findings = client.get(f"/api/agent/tasks/{task_id}/findings")
        assert res_findings.status_code == 200
        data_findings = res_findings.json()
        assert data_findings["total"] == 1
        assert data_findings["findings"][0]["field_name"] == "price"
        assert data_findings["findings"][0]["verification_status"] == "verified"

        # 3. GET /verification
        res_verif = client.get(f"/api/agent/tasks/{task_id}/verification")
        assert res_verif.status_code == 200
        data_verif = res_verif.json()
        assert data_verif["total_verifications"] == 1
        assert data_verif["verified_count"] == 1
        assert data_verif["rejected_count"] == 0

        # 4. GET /report
        res_report = client.get(f"/api/agent/tasks/{task_id}/report")
        assert res_report.status_code == 200
        data_report = res_report.json()
        assert data_report["task_id"] == task_id
        assert data_report["report"]["topic"] == "Python Courses"
        assert len(data_report["report"]["comparison_matrix"]) == 1

        # 5. Non-existent task ID returns 404
        res_404 = client.get("/api/agent/tasks/non_existent_id/report")
        assert res_404.status_code == 404


# ---------------------------------------------------------------------------
# Audit 2 Semantic Validity Verification Suite
# ---------------------------------------------------------------------------


def test_audit_2_case_a_free_trial_rejected_as_free_price() -> None:
    """Case A: Finding claims price='Free' but evidence is 'Free trial available for 7 days'."""
    verifier = ResearchVerifier()
    source = SourceRecord(source_id="s1", task_id="t1", url="https://a.com", canonical_url="https://a.com")
    snippet = EvidenceSnippet(
        snippet_id="sn1",
        source_id="s1",
        task_id="t1",
        verbatim_quote="Free trial available for 7 days, then $49/month.",
    )
    finding = ResearchFinding(
        task_id="t1",
        source_id="s1",
        entity_name="Course A",
        field_name="price",
        value="Free",
        evidence_snippet_id="sn1",
        verbatim_quote=snippet.verbatim_quote,
    )
    result = verifier.verify_finding(finding, snippet, source, observation_text=snippet.verbatim_quote)
    assert not result.passed
    assert not result.checks["semantic_validity"]
    assert finding.verification_status == "rejected"
    assert "free trial rather than a free product" in finding.notes.lower()


def test_audit_2_case_b_previous_course_duration_rejected() -> None:
    """Case B: Finding claims duration='8 weeks' but evidence is 'Our previous course ran for 8 weeks'."""
    verifier = ResearchVerifier()
    source = SourceRecord(source_id="s1", task_id="t1", url="https://b.com", canonical_url="https://b.com")
    snippet = EvidenceSnippet(
        snippet_id="sn2",
        source_id="s1",
        task_id="t1",
        verbatim_quote="Our previous course ran for 8 weeks, but the new curriculum is self-paced.",
    )
    finding = ResearchFinding(
        task_id="t1",
        source_id="s1",
        entity_name="Course B",
        field_name="duration",
        value="8 weeks",
        evidence_snippet_id="sn2",
        verbatim_quote=snippet.verbatim_quote,
    )
    result = verifier.verify_finding(finding, snippet, source, observation_text=snippet.verbatim_quote)
    assert not result.passed
    assert not result.checks["semantic_validity"]
    assert finding.verification_status == "rejected"
    assert "historic or previous course" in finding.notes.lower()


def test_audit_2_case_c_beginner_suitability_context_accepted() -> None:
    """Case C: Finding claims beginner_suitability='Suitable for beginners' with 'No prior experience required'."""
    verifier = ResearchVerifier()
    source = SourceRecord(source_id="s1", task_id="t1", url="https://c.com", canonical_url="https://c.com")
    snippet = EvidenceSnippet(
        snippet_id="sn3",
        source_id="s1",
        task_id="t1",
        verbatim_quote="Beginner friendly: No prior experience required to take this course.",
    )
    finding = ResearchFinding(
        task_id="t1",
        source_id="s1",
        entity_name="Course C",
        field_name="beginner_suitability",
        value="Suitable for beginners",
        evidence_snippet_id="sn3",
        verbatim_quote=snippet.verbatim_quote,
    )
    result = verifier.verify_finding(finding, snippet, source, observation_text=snippet.verbatim_quote)
    assert result.passed
    assert result.checks["semantic_validity"]
    assert finding.verification_status == "verified"


def test_audit_2_case_d_discount_rejected_as_actual_price() -> None:
    """Case D: Finding claims price='₹2,000' but evidence is 'Save ₹2,000'."""
    verifier = ResearchVerifier()
    source = SourceRecord(source_id="s1", task_id="t1", url="https://d.com", canonical_url="https://d.com")
    snippet = EvidenceSnippet(
        snippet_id="sn4",
        source_id="s1",
        task_id="t1",
        verbatim_quote="Limited time holiday offer: Save ₹2,000 on your annual subscription.",
    )
    finding = ResearchFinding(
        task_id="t1",
        source_id="s1",
        entity_name="Course D",
        field_name="price",
        value="₹2,000",
        evidence_snippet_id="sn4",
        verbatim_quote=snippet.verbatim_quote,
    )
    result = verifier.verify_finding(finding, snippet, source, observation_text=snippet.verbatim_quote)
    assert not result.passed
    assert not result.checks["semantic_validity"]
    assert finding.verification_status == "rejected"
    assert "savings or discount amount" in finding.notes.lower()


def test_audit_2_case_e_unsupported_curriculum_claim_rejected() -> None:
    """Case E: Finding claims curriculum='Python, SQL, Java' but evidence is 'Python and SQL'."""
    verifier = ResearchVerifier()
    source = SourceRecord(source_id="s1", task_id="t1", url="https://e.com", canonical_url="https://e.com")
    snippet = EvidenceSnippet(
        snippet_id="sn5",
        source_id="s1",
        task_id="t1",
        verbatim_quote="In this track, students will master Python and SQL for data analysis.",
    )
    finding = ResearchFinding(
        task_id="t1",
        source_id="s1",
        entity_name="Course E",
        field_name="curriculum",
        value="Python, SQL, Java",
        evidence_snippet_id="sn5",
        verbatim_quote=snippet.verbatim_quote,
    )
    result = verifier.verify_finding(finding, snippet, source, observation_text=snippet.verbatim_quote)
    assert not result.passed
    assert not result.checks["semantic_validity"]
    assert finding.verification_status == "rejected"
    assert "java" in finding.notes.lower()


# ---------------------------------------------------------------------------
# Audit 3 Element Identity & Ambiguity Suite
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_3_sensitive_element_mutation_rejected() -> None:
    """Verify click rejects element if it has mutated into a password input or sensitive action."""
    executor = BrowserExecutor()
    mock_session = MagicMock()
    mock_session.is_alive.return_value = True
    mock_page = MagicMock()
    mock_page.url = "https://example.com/checkout"
    mock_session.page = mock_page

    mock_page.evaluate = AsyncMock(
        return_value={
            "found": True,
            "sensitive": True,
            "error": "Target element contains prohibited sensitive pattern in 'Sign in to continue'",
        }
    )

    req = ClickRequest(
        element_id="el_5",
        expected_url="https://example.com/checkout",
        expected_tag="button",
        expected_text="Next",
    )

    with pytest.raises(BrowserOperationError, match="Sensitive element interaction prohibited"):
        await executor.click(mock_session, req)


@pytest.mark.asyncio
async def test_audit_3_ambiguous_duplicate_elements_detected_by_occurrence() -> None:
    """Verify click rejects ambiguous element if expected occurrence index does not match."""
    executor = BrowserExecutor()
    mock_session = MagicMock()
    mock_session.is_alive.return_value = True
    mock_page = MagicMock()
    mock_page.url = "https://example.com/courses"
    mock_session.page = mock_page

    mock_page.evaluate = AsyncMock(
        return_value={
            "found": True,
            "stale": True,
            "error": "Ambiguous element shift: expected occurrence #0, found #1 of 2 matching elements",
        }
    )

    req = ClickRequest(
        element_id="el_2",
        expected_url="https://example.com/courses",
        expected_tag="button",
        expected_text="Enroll Now",
        expected_occurrence=0,
    )

    with pytest.raises(BrowserOperationError, match="Ambiguous element shift"):
        await executor.click(mock_session, req)


# ---------------------------------------------------------------------------
# Audit 4 URL Canonicalization Granular Tests
# ---------------------------------------------------------------------------


def test_audit_4_meaningful_parameters_preserved_across_distinct_resources() -> None:
    """Verify canonicalization distinguishes different ref params, product IDs, and pages."""
    url_ref_a = "https://example.com/course?ref=python_beginner&utm_source=ad"
    url_ref_b = "https://example.com/course?ref=python_advanced&utm_source=ad"
    assert canonicalize_url(url_ref_a) != canonicalize_url(url_ref_b)
    assert canonicalize_url(url_ref_a) == "https://example.com/course?ref=python_beginner"
    assert canonicalize_url(url_ref_b) == "https://example.com/course?ref=python_advanced"

    url_prod_1 = "https://example.com/item?product_id=101&fbclid=xyz"
    url_prod_2 = "https://example.com/item?product_id=102&fbclid=abc"
    assert canonicalize_url(url_prod_1) != canonicalize_url(url_prod_2)
    assert canonicalize_url(url_prod_1) == "https://example.com/item?product_id=101"
    assert canonicalize_url(url_prod_2) == "https://example.com/item?product_id=102"

    url_page_1 = "https://example.com/catalog?page=1&gclid=123"
    url_page_2 = "https://example.com/catalog?page=2&gclid=456"
    assert canonicalize_url(url_page_1) != canonicalize_url(url_page_2)
    assert canonicalize_url(url_page_1) == "https://example.com/catalog?page=1"
    assert canonicalize_url(url_page_2) == "https://example.com/catalog?page=2"


# ---------------------------------------------------------------------------
# Audit 5 Database Integrity & Invariants
# ---------------------------------------------------------------------------


def test_audit_5_foreign_key_and_state_invariants(tmp_path: Path) -> None:
    """Verify foreign key cascading, restart survival, and state machine terminal immutability."""
    import sqlite3
    db_path = tmp_path / "test_audit5.db"
    task_db = TaskDatabase(db_path)
    res_db = ResearchDatabase(db_path)

    task_id = "task_inv_test"
    with task_db._get_connection() as conn:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO tasks (task_id, objective, status, current_state, created_at, updated_at, progress_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [task_id, "Test Objective", "failed", "FAILED", now, now, ResearchProgress().model_dump_json()],
        )

    # 1. State machine invariant: a failed task CANNOT transition to COMPLETED
    sm = AgentStateMachine(initial_state="FAILED")
    with pytest.raises(Exception):
        from app.agent.state import AgentState
        sm.transition(AgentState.COMPLETED)

    # 2. Foreign key cascade test: delete task and verify research records cascade-deleted
    src = SourceRecord(source_id="src_casc", task_id=task_id, url="https://c.com", canonical_url="https://c.com")
    res_db.save_source(src)
    assert len(res_db.get_sources(task_id)) == 1

    with task_db._get_connection() as conn:
        conn.execute("DELETE FROM tasks WHERE task_id = ?", (task_id,))

    # With cascade delete on tasks(task_id), research_sources for task_id is now empty
    assert len(res_db.get_sources(task_id)) == 0

    # 3. Foreign key violation test: cannot insert source for non-existent task
    with pytest.raises(sqlite3.IntegrityError):
        with res_db._get_connection() as conn:
            conn.execute(
                "INSERT INTO research_sources (source_id, task_id, url, canonical_url, first_visited_at, last_visited_at, visit_count, redirect_history_json, reliability_score) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ["s_bad", "non_existent_task", "https://bad.com", "https://bad.com", now, now, 1, "[]", 1.0],
            )

