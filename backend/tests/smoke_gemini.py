"""Live Gemini smoke test script verifying action proposals, plan generation, and evidence extraction."""

import asyncio
from datetime import datetime, timezone
import sys

from app.agent.decision import AgentDecisionEngine
from app.browser.schemas import PageMetadata, PageObservation
from app.core.config import settings
from app.planner.schemas import PlanGenerationRequest, ResearchPlan, ResearchSource, ResearchStep
from app.planner.service import GeminiPlannerService
from app.research.extractor import ResearchExtractor
from app.research.schemas import SourceRecord


async def smoke_test() -> None:
    print("=== LIVE GEMINI SMOKE TEST ===")
    if not settings.is_gemini_configured:
        print("GEMINI_API_KEY is not configured.")
        sys.exit(1)

    print("1. Testing Planner Service...")
    planner = GeminiPlannerService()
    req = PlanGenerationRequest(objective="Find three suitable online courses for learning Python.")
    plan, meta = await planner.generate_plan(req)
    print(f"   [PASS] Plan generated: topic='{plan.topic}', steps={len(plan.steps)}, sources={len(plan.sources)}")

    print("2. Testing Agent Decision Engine...")
    decision_engine = AgentDecisionEngine()
    proposal = await decision_engine.propose_next_action(
        objective="Find three suitable online courses for learning Python.",
        plan=plan,
        current_step=plan.steps[0],
        current_observation=None,
        recent_actions=[],
        remaining_budget=10,
    )
    print(f"   [PASS] Action proposed: action_type={proposal.action_type}, target={proposal.target}")
    assert proposal.action_type in ("NAVIGATE", "CLICK", "WAIT", "OBSERVE", "SCREENSHOT", "FINISH")

    print("3. Testing Research Extractor with Live Gemini...")
    extractor = ResearchExtractor()
    page_text = (
        "Python for Everybody Specialization\n"
        "Offered By University of Michigan.\n"
        "Enroll for Free. Starts Nov 28.\n"
        "Approx. 8 months to complete (3 hours/week).\n"
        "Beginner Level: No prior experience required.\n"
        "Syllabus: Programming for Everybody, Python Data Structures, Using Python to Access Web Data."
    )
    source = SourceRecord(
        source_id="src_smoke_1",
        task_id="task_smoke_1",
        url="https://coursera.org/learn/python-for-everybody",
        canonical_url="https://coursera.org/learn/python-for-everybody",
        title="Python for Everybody Specialization",
    )
    obs = PageObservation(
        session_id="sess_smoke_1",
        url=source.canonical_url,
        title="Python for Everybody Specialization",
        visible_text=page_text,
        text_truncated=False,
        metadata=PageMetadata(),
        interactive_elements=[],
        elements_truncated=False,
        observed_at=datetime.now(timezone.utc),
    )
    findings, snippets, missing = await extractor.extract(
        task_id="task_smoke_1",
        source=source,
        observation=obs,
    )
    print(f"   [PASS] Extractor results: findings={len(findings)}, snippets={len(snippets)}, missing={len(missing)}")
    for f in findings:
        print(f"      - {f.field_name}: '{f.value}' | Quote in text: {f.verbatim_quote in page_text}")
        assert f.verbatim_quote in page_text

    print("=== ALL LIVE GEMINI SMOKE TESTS PASSED ===")


if __name__ == "__main__":
    asyncio.run(smoke_test())
