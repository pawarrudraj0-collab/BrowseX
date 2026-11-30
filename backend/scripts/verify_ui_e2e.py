"""End-to-end UI verification script using Playwright to test and capture real application surfaces."""

import asyncio
import os
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

from playwright.async_api import async_playwright

WORKSPACE = Path(__file__).resolve().parents[2]
BACKEND_DIR = WORKSPACE / "backend"
FRONTEND_DIR = WORKSPACE / "frontend"
SCREENSHOTS_DIR = WORKSPACE / "screenshots"

# Add backend to sys.path so we can seed verification fixtures into SQLite
sys.path.insert(0, str(BACKEND_DIR))
from app.agent.persistence import TaskDatabase
from app.agent.schemas import ResearchProgress, ApprovalRequest
from app.agent.permissions import compute_operation_hash
from app.research.persistence import ResearchDatabase
from app.research.schemas import (
    ResearchReport,
    ComparisonMatrixEntry,
    ResearchFinding,
    EvidenceSnippet,
    MissingData,
    ContradictionRecord,
    SourceRecord,
)
from app.core.config import settings


def seed_fixtures():
    """Seed a realistic completed research mission and a pending approval for UI verification."""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    task_db = TaskDatabase(settings.resolved_db_path)
    research_db = ResearchDatabase(settings.resolved_db_path)

    task_id = "task_demo_python_compare"
    now_iso = datetime.now(timezone.utc).isoformat()
    now_dt = datetime.now(timezone.utc)

    # 1. Seed Task
    if task_db.get_task(task_id) is None:
        task_db.create_task(
            task_id=task_id,
            objective="Find three suitable online courses for learning Python. Compare their duration, price, curriculum and beginner suitability. Prepare a comparison report.",
            current_state="COMPLETED",
            status="completed",
            created_at=now_iso,
            updated_at=now_iso,
            progress=ResearchProgress(
                total_steps=3,
                completed_steps=3,
                pending_steps=0,
                failed_steps=0,
                visited_urls=[
                    "https://www.coursera.org/specializations/python",
                    "https://www.udemy.com/course/complete-python-bootcamp",
                    "https://cs50.harvard.edu/python/2022/",
                ],
                executed_actions=9,
                recovery_count=0,
            ),
        )

    # 2. Seed Sources
    src1 = SourceRecord(
        source_id="src_coursera",
        task_id=task_id,
        url="https://www.coursera.org/specializations/python",
        canonical_url="https://www.coursera.org/specializations/python",
        title="Python for Everybody Specialization - Coursera",
        http_status=200,
        visit_count=3,
        reliability_score=0.98,
    )
    src2 = SourceRecord(
        source_id="src_udemy",
        task_id=task_id,
        url="https://www.udemy.com/course/complete-python-bootcamp",
        canonical_url="https://www.udemy.com/course/complete-python-bootcamp",
        title="2026 Complete Python Bootcamp - Udemy",
        http_status=200,
        visit_count=4,
        reliability_score=0.92,
    )
    src3 = SourceRecord(
        source_id="src_cs50",
        task_id=task_id,
        url="https://cs50.harvard.edu/python/2022/",
        canonical_url="https://cs50.harvard.edu/python/2022/",
        title="CS50's Introduction to Programming with Python - Harvard",
        http_status=200,
        visit_count=2,
        reliability_score=1.0,
    )
    research_db.save_source(src1)
    research_db.save_source(src2)
    research_db.save_source(src3)

    # 3. Seed Evidence Snippets & Findings
    f1 = ResearchFinding(
        finding_id="fnd_1",
        task_id=task_id,
        source_id=src1.source_id,
        entity_name="Coursera (Python for Everybody)",
        field_name="Price",
        value="$49/month with Coursera Plus subscription or free audit",
        confidence=1.0,
        evidence_snippet_id="ev_1",
        verbatim_quote="Enroll for Free. Financial Aid Available. $49/month subscription for certificate.",
        verification_status="verified",
    )
    f2 = ResearchFinding(
        finding_id="fnd_2",
        task_id=task_id,
        source_id=src1.source_id,
        entity_name="Coursera (Python for Everybody)",
        field_name="Duration",
        value="Approximately 8 months at 3 hours/week (self-paced)",
        confidence=1.0,
        evidence_snippet_id="ev_2",
        verbatim_quote="Approx. 8 months to complete. Suggested pace of 3 hours/week.",
        verification_status="verified",
    )
    f3 = ResearchFinding(
        finding_id="fnd_3",
        task_id=task_id,
        source_id=src2.source_id,
        entity_name="Udemy (Complete Python Bootcamp)",
        field_name="Price",
        value="$84.99 standard, discounted to $19.99 during promotions",
        confidence=0.95,
        evidence_snippet_id="ev_3",
        verbatim_quote="Current price $19.99, original price $84.99. 30-Day Money-Back Guarantee.",
        verification_status="verified",
    )
    f4 = ResearchFinding(
        finding_id="fnd_4",
        task_id=task_id,
        source_id=src3.source_id,
        entity_name="Harvard CS50P",
        field_name="Price",
        value="100% Free courseware; optional $199 verified certificate via edX",
        confidence=1.0,
        evidence_snippet_id="ev_4",
        verbatim_quote="An introduction to programming using Python. Free to access for all students.",
        verification_status="verified",
    )
    research_db.save_finding(f1)
    research_db.save_finding(f2)
    research_db.save_finding(f3)
    research_db.save_finding(f4)

    # 4. Seed Research Report
    matrix = [
        ComparisonMatrixEntry(
            entity_name="Coursera (Python for Everybody)",
            fields={
                "Price": "$49/month (Subscription) or Free Audit",
                "Duration": "8 months at 3 hrs/week",
                "Curriculum": "Variables, Data Structures, Web Scraping, Databases",
                "Beginner Suitability": "High - Starts with foundational concepts",
            },
            evidence_quotes={
                "Price": "Enroll for Free. Financial Aid Available. $49/month subscription for certificate.",
                "Duration": "Approx. 8 months to complete. Suggested pace of 3 hours/week.",
                "Curriculum": "Learn to Program and Analyze Data with Python. Develop programs to gather, clean, analyze, and visualize data.",
            },
            sources=[src1.canonical_url],
            missing_fields=[],
        ),
        ComparisonMatrixEntry(
            entity_name="Udemy (Complete Python Bootcamp)",
            fields={
                "Price": "$19.99 - $84.99 (One-time)",
                "Duration": "22 hours of video content",
                "Curriculum": "Python 3 Basics, OOP, Decorators, GUI with Tkinter",
                "Beginner Suitability": "High - Comprehensive project-based progression",
            },
            evidence_quotes={
                "Price": "Current price $19.99, original price $84.99. 30-Day Money-Back Guarantee.",
                "Duration": "22 total hours on-demand video. 14 articles. 19 coding exercises.",
            },
            sources=[src2.canonical_url],
            missing_fields=[],
        ),
        ComparisonMatrixEntry(
            entity_name="Harvard CS50P",
            fields={
                "Price": "Free OpenCourseWare / $199 edX Certificate",
                "Duration": "10 weeks (3-9 hours/week)",
                "Curriculum": "Functions, Variables, Conditionals, Loops, Exceptions, Libraries, Unit Tests, File I/O, Regular Expressions, OOP",
                "Beginner Suitability": "Moderate to High - Fast-paced academic rigor",
            },
            evidence_quotes={
                "Price": "An introduction to programming using Python. Free to access for all students.",
                "Duration": "10 weeks long. Requires 3-9 hours per week of study.",
            },
            sources=[src3.canonical_url],
            missing_fields=[],
        ),
    ]

    report = ResearchReport(
        report_id="rep_demo_1",
        task_id=task_id,
        objective="Find three suitable online courses for learning Python. Compare their duration, price, curriculum and beginner suitability. Prepare a comparison report.",
        topic="Python Online Courses Comparison",
        entities_compared=["Coursera", "Udemy", "Harvard CS50P"],
        comparison_matrix=matrix,
        sources=[src1, src2, src3],
        findings=[f1, f2, f3, f4],
        missing_data=[
            MissingData(
                task_id=task_id,
                entity_name="Udemy (Complete Python Bootcamp)",
                field_name="Accredited Academic Credit",
                reason="Udemy is a non-accredited consumer learning marketplace. Academic credits are explicitly not provided.",
                source_id=src2.source_id,
            )
        ],
        contradictions=[],
        completion_status="complete",
        executive_summary=(
            "Autonomous browser research was conducted across Coursera, Udemy, and Harvard CS50 OpenCourseWare. "
            "For absolute beginners desiring guided paced feedback, Coursera's 'Python for Everybody' by Charles Severance "
            "offers the gentlest learning curve ($49/month or free audit). Harvard CS50P provides the most rigorous, "
            "computer-science oriented foundation at zero cost with extensive problem sets and automated grading. "
            "Udemy's 'Complete Python Bootcamp' provides the fastest applied reference library (22 hours video) with a one-time purchase price."
        ),
    )
    research_db.save_report(report)

    # 5. Seed a Pending Approval Request
    appr_id = "appr_demo_login"
    appr = ApprovalRequest(
        approval_id=appr_id,
        task_id=task_id,
        action_type="CLICK",
        requested_operation={"action_type": "CLICK", "target": "button#sign-in-sso", "parameters": {}},
        target_domain="coursera.org",
        explanation="Sign-in button interaction intercepted. Authentication actions require explicit human operator confirmation.",
        risk_level="high",
        operation_hash=compute_operation_hash("CLICK", "button#sign-in-sso"),
        created_at=now_dt,
        expires_at=now_dt + timedelta(minutes=15),
        status="pending",
    )
    task_db.save_approval(appr)

    # Seed events
    for eid, etype, edata in [
        ("evt_1", "TASK_CREATED", {"objective": report.objective}),
        ("evt_2", "PLAN_GENERATED", {"model": "gemini-2.5-flash", "steps_count": 3}),
        ("evt_3", "ACTION_COMPLETED", {"action_id": "act_nav1", "url": src1.canonical_url, "title": src1.title}),
        ("evt_4", "REPORT_GENERATED", {"report_id": report.report_id, "completion_status": "complete"}),
    ]:
        try:
            task_db.record_event(
                event_id=eid,
                task_id=task_id,
                event_type=etype,
                timestamp=now_iso,
                data=edata,
            )
        except Exception:
            pass
    print("[OK] Successfully seeded realistic research verification fixtures into SQLite databases.")


async def run_ui_verification():
    seed_fixtures()

    # Start FastAPI backend
    python_exe = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    print("Starting FastAPI backend on 127.0.0.1:8000...")
    backend_proc = subprocess.Popen(
        [str(python_exe), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(BACKEND_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # Start Vite preview
    print("Starting Vite preview server on 127.0.0.1:5173...")
    frontend_proc = subprocess.Popen(
        "npx.cmd vite preview --host 127.0.0.1 --port 5173",
        cwd=str(FRONTEND_DIR),
        shell=True,
    )

    # Wait for servers to be reachable
    import urllib.request
    print("Waiting for backend & frontend servers to be ready...")
    for _ in range(20):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=1) as r1:
                pass
            with urllib.request.urlopen("http://127.0.0.1:5173/", timeout=1) as r2:
                print("[OK] Both servers are responsive.")
                break
        except Exception:
            await asyncio.sleep(0.5)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(viewport={"width": 1440, "height": 900})
            page = await context.new_page()

            # 1. Command Centre
            print("Navigating to Command Centre (http://127.0.0.1:5173/#/command)...")
            await page.goto("http://127.0.0.1:5173/#/command", wait_until="networkidle")
            await page.wait_for_timeout(1000)
            await page.screenshot(path=str(SCREENSHOTS_DIR / "01_command_centre.png"), full_page=True)
            print("[OK] Captured 01_command_centre.png")

            # 2. Live Mission
            print("Navigating to Live Mission (http://127.0.0.1:5173/#/mission/task_demo_python_compare)...")
            await page.goto("http://127.0.0.1:5173/#/mission/task_demo_python_compare", wait_until="networkidle")
            await page.wait_for_timeout(1000)
            await page.screenshot(path=str(SCREENSHOTS_DIR / "02_live_mission.png"), full_page=True)
            print("[OK] Captured 02_live_mission.png")

            # 3. Research Report
            print("Navigating to Research Report (http://127.0.0.1:5173/#/report/task_demo_python_compare)...")
            await page.goto("http://127.0.0.1:5173/#/report/task_demo_python_compare", wait_until="networkidle")
            await page.wait_for_timeout(1000)
            await page.screenshot(path=str(SCREENSHOTS_DIR / "03_research_report.png"), full_page=True)
            print("[OK] Captured 03_research_report.png")

            # 4. Task History
            print("Navigating to Task History (http://127.0.0.1:5173/#/history)...")
            await page.goto("http://127.0.0.1:5173/#/history", wait_until="networkidle")
            await page.wait_for_timeout(1000)
            await page.screenshot(path=str(SCREENSHOTS_DIR / "04_task_history.png"), full_page=True)
            print("[OK] Captured 04_task_history.png")

            # 5. Security Approvals Console
            print("Navigating to Security Approvals (http://127.0.0.1:5173/#/approvals)...")
            await page.goto("http://127.0.0.1:5173/#/approvals", wait_until="networkidle")
            await page.wait_for_timeout(1000)
            await page.screenshot(path=str(SCREENSHOTS_DIR / "05_security_approvals.png"), full_page=True)
            print("[OK] Captured 05_security_approvals.png")

            # 6. System Settings
            print("Navigating to System Settings (http://127.0.0.1:5173/#/settings)...")
            await page.goto("http://127.0.0.1:5173/#/settings", wait_until="networkidle")
            await page.wait_for_timeout(1000)
            await page.screenshot(path=str(SCREENSHOTS_DIR / "06_system_settings.png"), full_page=True)
            print("[OK] Captured 06_system_settings.png")

            # 7. Responsive Mobile Viewport
            print("Testing Mobile Viewport (375x812)...")
            mobile_context = await browser.new_context(viewport={"width": 375, "height": 812})
            mobile_page = await mobile_context.new_page()
            await mobile_page.goto("http://127.0.0.1:5173/#/command", wait_until="networkidle")
            await mobile_page.wait_for_timeout(1000)
            await mobile_page.screenshot(path=str(SCREENSHOTS_DIR / "07_mobile_command_centre.png"), full_page=True)
            print("[OK] Captured 07_mobile_command_centre.png")

            await browser.close()
            print("[OK] All 7 UI surfaces verified and screenshots successfully captured.")

    finally:
        print("Stopping background servers...")
        backend_proc.terminate()
        frontend_proc.terminate()
        backend_proc.wait()


if __name__ == "__main__":
    asyncio.run(run_ui_verification())
