"""SQLite persistence for sources, evidence snippets, findings, and research reports."""

from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.research.schemas import (
    ContradictionRecord,
    EvidenceSnippet,
    MissingData,
    ResearchFinding,
    ResearchReport,
    SourceRecord,
    VerificationResult,
)


class ResearchDatabase:
    """Thread-safe SQLite persistence manager for research verification entities."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS research_sources (
                    source_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    canonical_url TEXT NOT NULL,
                    title TEXT,
                    http_status INTEGER,
                    first_visited_at TEXT NOT NULL,
                    last_visited_at TEXT NOT NULL,
                    visit_count INTEGER NOT NULL,
                    redirect_history_json TEXT NOT NULL,
                    reliability_score REAL NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_sources_task_canonical
                ON research_sources (task_id, canonical_url);

                CREATE TABLE IF NOT EXISTS evidence_snippets (
                    snippet_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    verbatim_quote TEXT NOT NULL,
                    context_before TEXT,
                    context_after TEXT,
                    char_offset INTEGER,
                    extracted_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_snippets_task
                ON evidence_snippets (task_id);

                CREATE TABLE IF NOT EXISTS research_findings (
                    finding_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    entity_name TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    value TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    evidence_snippet_id TEXT NOT NULL,
                    verbatim_quote TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    notes TEXT,
                    extracted_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_findings_task
                ON research_findings (task_id);

                CREATE TABLE IF NOT EXISTS missing_data (
                    missing_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    entity_name TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    source_id TEXT,
                    reported_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_missing_task
                ON missing_data (task_id);

                CREATE TABLE IF NOT EXISTS contradiction_records (
                    contradiction_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    entity_name TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    finding_ids_json TEXT NOT NULL,
                    conflicting_values_json TEXT NOT NULL,
                    description TEXT NOT NULL,
                    detected_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_contradictions_task
                ON contradiction_records (task_id);

                CREATE TABLE IF NOT EXISTS verification_results (
                    verification_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    finding_id TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    checks_json TEXT NOT NULL,
                    reasons_json TEXT NOT NULL,
                    verified_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_verifications_task
                ON verification_results (task_id);

                CREATE TABLE IF NOT EXISTS research_reports (
                    report_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL UNIQUE,
                    report_json TEXT NOT NULL,
                    completion_status TEXT NOT NULL,
                    generated_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_reports_task
                ON research_reports (task_id);
                """
            )

    # --- Sources ---

    def save_source(self, source: SourceRecord) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO research_sources (
                    source_id, task_id, url, canonical_url, title, http_status,
                    first_visited_at, last_visited_at, visit_count,
                    redirect_history_json, reliability_score
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    last_visited_at = excluded.last_visited_at,
                    visit_count = excluded.visit_count,
                    title = excluded.title,
                    http_status = excluded.http_status,
                    redirect_history_json = excluded.redirect_history_json
                """,
                [
                    source.source_id,
                    source.task_id,
                    source.url,
                    source.canonical_url,
                    source.title,
                    source.http_status,
                    source.first_visited_at.isoformat(),
                    source.last_visited_at.isoformat(),
                    source.visit_count,
                    json.dumps(source.redirect_history),
                    source.reliability_score,
                ],
            )

    def get_sources(self, task_id: str) -> list[SourceRecord]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM research_sources WHERE task_id = ? ORDER BY first_visited_at ASC",
                (task_id,),
            ).fetchall()
            return [
                SourceRecord(
                    source_id=r["source_id"],
                    task_id=r["task_id"],
                    url=r["url"],
                    canonical_url=r["canonical_url"],
                    title=r["title"],
                    http_status=r["http_status"],
                    first_visited_at=datetime.fromisoformat(r["first_visited_at"]),
                    last_visited_at=datetime.fromisoformat(r["last_visited_at"]),
                    visit_count=r["visit_count"],
                    redirect_history=json.loads(r["redirect_history_json"]),
                    reliability_score=r["reliability_score"],
                )
                for r in rows
            ]

    # --- Evidence Snippets ---

    def save_snippet(self, snippet: EvidenceSnippet) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO evidence_snippets (
                    snippet_id, source_id, task_id, verbatim_quote,
                    context_before, context_after, char_offset, extracted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    snippet.snippet_id,
                    snippet.source_id,
                    snippet.task_id,
                    snippet.verbatim_quote,
                    snippet.context_before,
                    snippet.context_after,
                    snippet.char_offset,
                    snippet.extracted_at.isoformat(),
                ],
            )

    def get_snippets(self, task_id: str) -> list[EvidenceSnippet]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM evidence_snippets WHERE task_id = ? ORDER BY extracted_at ASC",
                (task_id,),
            ).fetchall()
            return [
                EvidenceSnippet(
                    snippet_id=r["snippet_id"],
                    source_id=r["source_id"],
                    task_id=r["task_id"],
                    verbatim_quote=r["verbatim_quote"],
                    context_before=r["context_before"],
                    context_after=r["context_after"],
                    char_offset=r["char_offset"],
                    extracted_at=datetime.fromisoformat(r["extracted_at"]),
                )
                for r in rows
            ]

    # --- Findings ---

    def save_finding(self, finding: ResearchFinding) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO research_findings (
                    finding_id, task_id, source_id, entity_name, field_name,
                    value, confidence, evidence_snippet_id, verbatim_quote,
                    verification_status, notes, extracted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(finding_id) DO UPDATE SET
                    verification_status = excluded.verification_status,
                    notes = excluded.notes
                """,
                [
                    finding.finding_id,
                    finding.task_id,
                    finding.source_id,
                    finding.entity_name,
                    finding.field_name,
                    finding.value,
                    finding.confidence,
                    finding.evidence_snippet_id,
                    finding.verbatim_quote,
                    finding.verification_status,
                    finding.notes,
                    finding.extracted_at.isoformat(),
                ],
            )

    def get_findings(self, task_id: str) -> list[ResearchFinding]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM research_findings WHERE task_id = ? ORDER BY extracted_at ASC",
                (task_id,),
            ).fetchall()
            return [
                ResearchFinding(
                    finding_id=r["finding_id"],
                    task_id=r["task_id"],
                    source_id=r["source_id"],
                    entity_name=r["entity_name"],
                    field_name=r["field_name"],
                    value=r["value"],
                    confidence=r["confidence"],
                    evidence_snippet_id=r["evidence_snippet_id"],
                    verbatim_quote=r["verbatim_quote"],
                    verification_status=r["verification_status"],
                    notes=r["notes"],
                    extracted_at=datetime.fromisoformat(r["extracted_at"]),
                )
                for r in rows
            ]

    # --- Missing Data ---

    def save_missing_data(self, missing: MissingData) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO missing_data (
                    missing_id, task_id, entity_name, field_name,
                    reason, source_id, reported_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    missing.missing_id,
                    missing.task_id,
                    missing.entity_name,
                    missing.field_name,
                    missing.reason,
                    missing.source_id,
                    missing.reported_at.isoformat(),
                ],
            )

    def get_missing_data(self, task_id: str) -> list[MissingData]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM missing_data WHERE task_id = ? ORDER BY reported_at ASC",
                (task_id,),
            ).fetchall()
            return [
                MissingData(
                    missing_id=r["missing_id"],
                    task_id=r["task_id"],
                    entity_name=r["entity_name"],
                    field_name=r["field_name"],
                    reason=r["reason"],
                    source_id=r["source_id"],
                    reported_at=datetime.fromisoformat(r["reported_at"]),
                )
                for r in rows
            ]

    # --- Contradictions ---

    def save_contradiction(self, contradiction: ContradictionRecord) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO contradiction_records (
                    contradiction_id, task_id, entity_name, field_name,
                    finding_ids_json, conflicting_values_json, description, detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    contradiction.contradiction_id,
                    contradiction.task_id,
                    contradiction.entity_name,
                    contradiction.field_name,
                    json.dumps(contradiction.finding_ids),
                    json.dumps(contradiction.conflicting_values),
                    contradiction.description,
                    contradiction.detected_at.isoformat(),
                ],
            )

    def get_contradictions(self, task_id: str) -> list[ContradictionRecord]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM contradiction_records WHERE task_id = ? ORDER BY detected_at ASC",
                (task_id,),
            ).fetchall()
            return [
                ContradictionRecord(
                    contradiction_id=r["contradiction_id"],
                    task_id=r["task_id"],
                    entity_name=r["entity_name"],
                    field_name=r["field_name"],
                    finding_ids=json.loads(r["finding_ids_json"]),
                    conflicting_values=json.loads(r["conflicting_values_json"]),
                    description=r["description"],
                    detected_at=datetime.fromisoformat(r["detected_at"]),
                )
                for r in rows
            ]

    # --- Verification Results ---

    def save_verification_result(self, result: VerificationResult) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO verification_results (
                    verification_id, task_id, finding_id, passed,
                    checks_json, reasons_json, verified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    result.verification_id,
                    result.task_id,
                    result.finding_id,
                    1 if result.passed else 0,
                    json.dumps(result.checks),
                    json.dumps(result.reasons),
                    result.verified_at.isoformat(),
                ],
            )

    def get_verification_results(self, task_id: str) -> list[VerificationResult]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM verification_results WHERE task_id = ? ORDER BY verified_at ASC",
                (task_id,),
            ).fetchall()
            return [
                VerificationResult(
                    verification_id=r["verification_id"],
                    task_id=r["task_id"],
                    finding_id=r["finding_id"],
                    passed=bool(r["passed"]),
                    checks=json.loads(r["checks_json"]),
                    reasons=json.loads(r["reasons_json"]),
                    verified_at=datetime.fromisoformat(r["verified_at"]),
                )
                for r in rows
            ]

    # --- Research Reports ---

    def save_report(self, report: ResearchReport) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO research_reports (
                    report_id, task_id, report_json, completion_status, generated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    report_json = excluded.report_json,
                    completion_status = excluded.completion_status,
                    generated_at = excluded.generated_at
                """,
                [
                    report.report_id,
                    report.task_id,
                    report.model_dump_json(),
                    report.completion_status,
                    report.generated_at.isoformat(),
                ],
            )

    def get_report(self, task_id: str) -> ResearchReport | None:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT report_json FROM research_reports WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if not row:
                return None
            return ResearchReport.model_validate_json(row["report_json"])
