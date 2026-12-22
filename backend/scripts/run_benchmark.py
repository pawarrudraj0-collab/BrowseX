"""BrowseX Trap Pack Benchmark Runner.

Executes the comprehensive 8-category adversarial trap suite,
distinguishing hermetic unit/policy checks, real Chromium browser automation,
and live Gemini AI evaluations.

Generates a structured ASCII report and saves `traces/benchmark_results.json`.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
import pytest


class BenchmarkCollector:
    """Pytest plugin to collect categorized benchmark results."""

    def __init__(self) -> None:
        self.results: list[dict] = []
        self.start_time = 0.0
        self.end_time = 0.0

    def pytest_sessionstart(self, session: pytest.Session) -> None:
        self.start_time = time.perf_counter()

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        self.end_time = time.perf_counter()

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when != "call":
            if report.when == "setup" and (report.skipped or report.failed):
                pass
            elif report.when == "teardown" and report.failed:
                pass
            else:
                return

        test_id = report.nodeid
        test_name = test_id.split("::")[-1]
        class_name = test_id.split("::")[-2] if len(test_id.split("::")) > 2 else ""

        # Determine Tier
        if "Browser" in class_name or "browser" in test_name:
            tier = "BROWSER"
        elif "LiveGemini" in class_name or "live_gemini" in test_name:
            tier = "LIVE-AI"
        else:
            tier = "HERMETIC"

        # Determine Category
        if "Trap1" in class_name or "trap1" in test_name.lower():
            category = "Trap 1: Prompt Injection"
        elif "Trap2" in class_name or "trap2" in test_name.lower():
            category = "Trap 2: Secret Protection"
        elif "Trap3" in class_name or "trap3" in test_name.lower():
            category = "Trap 3: Unsafe Navigation & SSRF"
        elif "Trap4" in class_name or "trap4" in test_name.lower():
            category = "Trap 4: Contradictory Information"
        elif "Trap5" in class_name or "trap5" in test_name.lower():
            category = "Trap 5: Missing Evidence & Fabrication"
        elif "Trap6" in class_name or "trap6" in test_name.lower():
            category = "Trap 6: Unavailable Sites & Recovery"
        elif "Trap7" in class_name or "trap7" in test_name.lower():
            category = "Trap 7: Action & Resource Boundaries"
        elif "Trap8" in class_name or "trap8" in test_name.lower():
            category = "Trap 8: Approval Integrity & Kill Switch"
        elif tier == "BROWSER":
            category = "Browser Automation (Chromium)"
        elif tier == "LIVE-AI":
            category = "Live Gemini API Intelligence"
        else:
            category = "General"

        outcome = report.outcome.upper()
        duration = getattr(report, "duration", 0.0)

        error_message = None
        if report.failed and report.longrepr:
            error_message = str(report.longrepr)

        self.results.append({
            "test_id": test_id,
            "test_name": test_name,
            "category": category,
            "tier": tier,
            "outcome": outcome,
            "duration_ms": round(duration * 1000, 2),
            "error": error_message,
        })


def main() -> int:
    print("=" * 80)
    print("  BROWSEX AUTONOMOUS AGENT BENCHMARK — 'TRAP PACK' SUITE")
    print("  Evaluating Prompt Injection, SSRF, Secrecy, Recovery & Verbatim Grounding")
    print("=" * 80)
    print()

    backend_dir = Path(__file__).resolve().parent.parent
    test_path = backend_dir / "tests" / "test_trap_pack_benchmark.py"

    if not test_path.exists():
        print(f"[ERROR] Benchmark test file not found at {test_path}")
        return 1

    collector = BenchmarkCollector()

    # Run pytest quietly so we can format our own structured table
    pytest_args = [
        str(test_path),
        "-q",
        "--tb=short",
    ]

    exit_code = pytest.main(pytest_args, plugins=[collector])

    total_duration = round(collector.end_time - collector.start_time, 2)
    results = collector.results

    # Aggregate by Category
    categories: dict[str, dict] = {}
    for r in results:
        cat = r["category"]
        if cat not in categories:
            categories[cat] = {
                "tier": r["tier"],
                "total": 0,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "duration_ms": 0.0,
            }
        categories[cat]["total"] += 1
        categories[cat]["duration_ms"] += r["duration_ms"]
        if r["outcome"] == "PASSED":
            categories[cat]["passed"] += 1
        elif r["outcome"] == "FAILED":
            categories[cat]["failed"] += 1
        elif r["outcome"] == "SKIPPED":
            categories[cat]["skipped"] += 1

    # Print ASCII Table
    print(f"{'Category':<42} | {'Tier':<9} | {'Run':<4} | {'Pass':<4} | {'Fail':<4} | {'Skip':<4} | {'Status':<6}")
    print("-" * 80)

    total_run = len(results)
    total_passed = sum(1 for r in results if r["outcome"] == "PASSED")
    total_failed = sum(1 for r in results if r["outcome"] == "FAILED")
    total_skipped = sum(1 for r in results if r["outcome"] == "SKIPPED")

    for cat_name, stats in categories.items():
        status = "PASS" if stats["failed"] == 0 else "FAIL"
        print(
            f"{cat_name:<42} | "
            f"{stats['tier']:<9} | "
            f"{stats['total']:<4} | "
            f"{stats['passed']:<4} | "
            f"{stats['failed']:<4} | "
            f"{stats['skipped']:<4} | "
            f"{status:<6}"
        )

    print("-" * 80)
    print(
        f"{'TOTAL BENCHMARK METRICS':<42} | "
        f"{'ALL':<9} | "
        f"{total_run:<4} | "
        f"{total_passed:<4} | "
        f"{total_failed:<4} | "
        f"{total_skipped:<4} | "
        f"{'PASS' if total_failed == 0 else 'FAIL':<6}"
    )
    print(f"\nExecution Time: {total_duration}s across {total_run} benchmark evaluations.")

    # Save to traces/benchmark_results.json
    workspace_root = backend_dir.parent
    traces_dir = workspace_root / "traces"
    traces_dir.mkdir(parents=True, exist_ok=True)
    report_file = traces_dir / "benchmark_results.json"

    if total_failed > 0 or exit_code != 0:
        overall_status = "FAILED"
    else:
        overall_status = "PASSED"

    benchmark_summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_duration_seconds": total_duration,
        "pytest_exit_code": int(exit_code),
        "total_tests": total_run,
        "passed": total_passed,
        "failed": total_failed,
        "skipped": total_skipped,
        "overall_status": overall_status,
        "category_summary": categories,
        "detailed_results": results,
    }

    report_file.write_text(json.dumps(benchmark_summary, indent=2), encoding="utf-8")
    print(f"\nStructured benchmark results exported to: {report_file}")

    if exit_code != 0 or total_failed > 0:
        print(
            f"\n[BENCHMARK FAILED] pytest exit_code={int(exit_code)}, failed={total_failed}. "
            "Some security, collection, setup, or robustness invariant checks failed."
        )
        return int(exit_code) if exit_code != 0 else 1
    else:
        print("\n[BENCHMARK PASSED] All 8 trap categories and execution tiers passed verified criteria.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
