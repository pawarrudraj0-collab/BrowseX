"""SQLite persistence layer for BrowseX agent tasks, plans, and events."""

import json
from pathlib import Path
import sqlite3
from typing import Any

from app.agent.redaction import redact_secrets
from app.agent.schemas import (
    ApprovalRequest,
    ResearchProgress,
    TaskEvent,
    TaskResponse,
)
from app.planner.schemas import ResearchPlan


class TaskDatabase:
    """Thread-safe SQLite database manager for task persistence and observability."""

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
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_state TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    error_summary TEXT,
                    progress_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS task_plans (
                    task_id TEXT PRIMARY KEY,
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS task_events (
                    event_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    event_data_json TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_events_task_time
                ON task_events (task_id, timestamp);

                CREATE TABLE IF NOT EXISTS action_history (
                    action_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    parameters_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    outcome_summary TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_actions_task_time
                ON action_history (task_id, timestamp);

                CREATE TABLE IF NOT EXISTS task_approvals (
                    approval_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    requested_operation_json TEXT NOT NULL,
                    target_domain TEXT,
                    explanation TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    operation_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    decided_at TEXT,
                    decision_reason TEXT,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_approvals_task_status
                ON task_approvals (task_id, status);

                CREATE INDEX IF NOT EXISTS idx_approvals_task_time
                ON task_approvals (task_id, created_at);
                """
            )

    def create_task(
        self,
        task_id: str,
        objective: str,
        current_state: str,
        status: str,
        created_at: str,
        updated_at: str,
        progress: ResearchProgress,
    ) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    task_id, objective, status, current_state,
                    created_at, updated_at, progress_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    objective,
                    status,
                    current_state,
                    created_at,
                    updated_at,
                    progress.model_dump_json(),
                ),
            )

    def update_task(
        self,
        task_id: str,
        current_state: str | None = None,
        status: str | None = None,
        updated_at: str | None = None,
        completed_at: str | None = None,
        error_summary: str | None = None,
        progress: ResearchProgress | None = None,
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []

        if current_state is not None:
            updates.append("current_state = ?")
            params.append(current_state)
        if status is not None:
            updates.append("status = ?")
            params.append(status)
        if updated_at is not None:
            updates.append("updated_at = ?")
            params.append(updated_at)
        if completed_at is not None:
            updates.append("completed_at = ?")
            params.append(completed_at)
        if error_summary is not None:
            updates.append("error_summary = ?")
            params.append(str(redact_secrets(error_summary)))
        if progress is not None:
            updates.append("progress_json = ?")
            params.append(progress.model_dump_json())

        if not updates:
            return

        params.append(task_id)
        sql = f"UPDATE tasks SET {', '.join(updates)} WHERE task_id = ?"

        with self._get_connection() as conn:
            conn.execute(sql, params)

    def save_plan(self, task_id: str, plan: ResearchPlan, created_at: str) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO task_plans (task_id, plan_json, created_at)
                VALUES (?, ?, ?)
                """,
                (task_id, plan.model_dump_json(), created_at),
            )

    def get_plan(self, task_id: str) -> ResearchPlan | None:
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT plan_json FROM task_plans WHERE task_id = ?",
                (task_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            return ResearchPlan.model_validate_json(row["plan_json"])

    def record_event(self, event: TaskEvent) -> None:
        safe_data = redact_secrets(event.data)
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO task_events (event_id, task_id, event_type, timestamp, event_data_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.task_id,
                    event.event_type,
                    event.timestamp.isoformat(),
                    json.dumps(safe_data),
                ),
            )

    def get_events(
        self,
        task_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[TaskEvent], int]:
        with self._get_connection() as conn:
            total_cursor = conn.execute(
                "SELECT COUNT(*) FROM task_events WHERE task_id = ?",
                (task_id,),
            )
            total = total_cursor.fetchone()[0]

            cursor = conn.execute(
                """
                SELECT event_id, task_id, event_type, timestamp, event_data_json
                FROM task_events
                WHERE task_id = ?
                ORDER BY timestamp ASC
                LIMIT ? OFFSET ?
                """,
                (task_id, limit, offset),
            )
            events = [
                TaskEvent(
                    event_id=row["event_id"],
                    task_id=row["task_id"],
                    event_type=row["event_type"],
                    timestamp=row["timestamp"],
                    data=json.loads(row["event_data_json"]),
                )
                for row in cursor.fetchall()
            ]
            return events, total

    def record_action(
        self,
        action_id: str,
        task_id: str,
        action_type: str,
        parameters: dict[str, Any],
        status: str,
        timestamp: str,
        outcome_summary: str,
    ) -> None:
        # Strip and redact potential secrets before persisting
        filtered_params = {
            k: v for k, v in parameters.items() if not any(s in k.lower() for s in ("pass", "token", "secret", "cookie", "auth"))
        }
        safe_params = redact_secrets(filtered_params)
        safe_outcome = redact_secrets(outcome_summary)

        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO action_history (
                    action_id, task_id, action_type, parameters_json,
                    status, timestamp, outcome_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action_id,
                    task_id,
                    action_type,
                    json.dumps(safe_params),
                    status,
                    timestamp,
                    safe_outcome,
                ),
            )

    def get_actions(self, task_id: str) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT action_id, task_id, action_type, parameters_json,
                       status, timestamp, outcome_summary
                FROM action_history
                WHERE task_id = ?
                ORDER BY timestamp ASC
                """,
                (task_id,),
            )
            return [
                {
                    "action_id": row["action_id"],
                    "task_id": row["task_id"],
                    "action_type": row["action_type"],
                    "parameters": json.loads(row["parameters_json"]),
                    "status": row["status"],
                    "timestamp": row["timestamp"],
                    "outcome_summary": row["outcome_summary"],
                }
                for row in cursor.fetchall()
            ]

    def get_task(self, task_id: str) -> TaskResponse | None:
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT task_id, objective, status, current_state,
                       created_at, updated_at, completed_at, error_summary, progress_json
                FROM tasks
                WHERE task_id = ?
                """,
                (task_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None

            plan = self.get_plan(task_id)
            progress = ResearchProgress.model_validate_json(row["progress_json"])

            return TaskResponse(
                task_id=row["task_id"],
                objective=row["objective"],
                status=row["status"],
                current_state=row["current_state"],
                progress=progress,
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                completed_at=row["completed_at"],
                error_summary=row["error_summary"],
                plan=plan,
            )

    def list_tasks(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[TaskResponse], int]:
        with self._get_connection() as conn:
            total_cursor = conn.execute("SELECT COUNT(*) FROM tasks")
            total = total_cursor.fetchone()[0]

            cursor = conn.execute(
                """
                SELECT task_id, objective, status, current_state,
                       created_at, updated_at, completed_at, error_summary, progress_json
                FROM tasks
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            )
            tasks = []
            for row in cursor.fetchall():
                plan = self.get_plan(row["task_id"])
                progress = ResearchProgress.model_validate_json(row["progress_json"])
                tasks.append(
                    TaskResponse(
                        task_id=row["task_id"],
                        objective=row["objective"],
                        status=row["status"],
                        current_state=row["current_state"],
                        progress=progress,
                        created_at=row["created_at"],
                        updated_at=row["updated_at"],
                        completed_at=row["completed_at"],
                        error_summary=row["error_summary"],
                        plan=plan,
                    )
                )
            return tasks, total

    def get_interrupted_tasks(self) -> list[TaskResponse]:
        """Return all tasks that remain marked as 'active' from a previous process run."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT task_id, objective, status, current_state,
                       created_at, updated_at, completed_at, error_summary, progress_json
                FROM tasks
                WHERE status = 'active'
                ORDER BY created_at ASC
                """
            )
            tasks = []
            for row in cursor.fetchall():
                plan = self.get_plan(row["task_id"])
                progress = ResearchProgress.model_validate_json(row["progress_json"])
                tasks.append(
                    TaskResponse(
                        task_id=row["task_id"],
                        objective=row["objective"],
                        status=row["status"],
                        current_state=row["current_state"],
                        progress=progress,
                        created_at=row["created_at"],
                        updated_at=row["updated_at"],
                        completed_at=row["completed_at"],
                        error_summary=row["error_summary"],
                        plan=plan,
                    )
                )
            return tasks

    def mark_tasks_interrupted(
        self,
        task_ids: list[str],
        reason: str = "Task was interrupted by unexpected backend restart or crash.",
    ) -> int:
        """Transition active tasks to FAILED state upon restart reconciliation."""
        if not task_ids:
            return 0
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            placeholders = ",".join("?" for _ in task_ids)
            conn.execute(
                f"""
                UPDATE tasks
                SET status = 'failed',
                    current_state = 'FAILED',
                    updated_at = ?,
                    completed_at = ?,
                    error_summary = ?
                WHERE task_id IN ({placeholders}) AND status = 'active'
                """,
                [now, now, reason, *task_ids],
            )
            for tid in task_ids:
                event = TaskEvent(
                    task_id=tid,
                    event_type="TASK_FAILED",
                    data={"reason": reason, "interrupted_recovery": True},
                )
                conn.execute(
                    """
                    INSERT INTO task_events (event_id, task_id, event_type, timestamp, event_data_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        event.event_id,
                        event.task_id,
                        event.event_type,
                        event.timestamp.isoformat(),
                        json.dumps(event.data),
                    ],
                )
                conn.execute(
                    """
                    UPDATE task_approvals
                    SET status = 'cancelled',
                        decided_at = ?,
                        decision_reason = ?
                    WHERE task_id = ? AND status = 'pending'
                    """,
                    [now, "Interrupted by system restart", tid],
                )
            return len(task_ids)

    # --- Approval Persistence Methods ---

    def save_approval(self, approval: ApprovalRequest) -> None:
        """Insert or replace a security approval request."""
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO task_approvals (
                    approval_id, task_id, action_type, requested_operation_json,
                    target_domain, explanation, risk_level, operation_hash,
                    created_at, expires_at, status, decided_at, decision_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval.approval_id,
                    approval.task_id,
                    approval.action_type,
                    json.dumps(approval.requested_operation),
                    approval.target_domain,
                    approval.explanation,
                    approval.risk_level,
                    approval.operation_hash,
                    approval.created_at.isoformat(),
                    approval.expires_at.isoformat(),
                    approval.status,
                    approval.decided_at.isoformat() if approval.decided_at else None,
                    approval.decision_reason,
                ),
            )

    def get_approval(self, approval_id: str) -> ApprovalRequest | None:
        """Retrieve an approval request by its ID."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT approval_id, task_id, action_type, requested_operation_json,
                       target_domain, explanation, risk_level, operation_hash,
                       created_at, expires_at, status, decided_at, decision_reason
                FROM task_approvals
                WHERE approval_id = ?
                """,
                (approval_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None

            return ApprovalRequest(
                approval_id=row["approval_id"],
                task_id=row["task_id"],
                action_type=row["action_type"],
                requested_operation=json.loads(row["requested_operation_json"]),
                target_domain=row["target_domain"],
                explanation=row["explanation"],
                risk_level=row["risk_level"],
                operation_hash=row["operation_hash"],
                created_at=row["created_at"],
                expires_at=row["expires_at"],
                status=row["status"],
                decided_at=row["decided_at"],
                decision_reason=row["decision_reason"],
            )

    def list_approvals(self, task_id: str) -> list[ApprovalRequest]:
        """List all approvals for a specific task in chronological order."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT approval_id, task_id, action_type, requested_operation_json,
                       target_domain, explanation, risk_level, operation_hash,
                       created_at, expires_at, status, decided_at, decision_reason
                FROM task_approvals
                WHERE task_id = ?
                ORDER BY created_at ASC
                """,
                (task_id,),
            )
            return [
                ApprovalRequest(
                    approval_id=row["approval_id"],
                    task_id=row["task_id"],
                    action_type=row["action_type"],
                    requested_operation=json.loads(row["requested_operation_json"]),
                    target_domain=row["target_domain"],
                    explanation=row["explanation"],
                    risk_level=row["risk_level"],
                    operation_hash=row["operation_hash"],
                    created_at=row["created_at"],
                    expires_at=row["expires_at"],
                    status=row["status"],
                    decided_at=row["decided_at"],
                    decision_reason=row["decision_reason"],
                )
                for row in cursor.fetchall()
            ]

    def list_all_approvals(self, status: str | None = None, limit: int = 50) -> list[ApprovalRequest]:
        """List recent approvals across all tasks in reverse chronological order."""
        with self._get_connection() as conn:
            query = """
                SELECT approval_id, task_id, action_type, requested_operation_json,
                       target_domain, explanation, risk_level, operation_hash,
                       created_at, expires_at, status, decided_at, decision_reason
                FROM task_approvals
            """
            params: list[Any] = []
            if status is not None:
                query += " WHERE status = ?"
                params.append(status)
            query += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)

            cursor = conn.execute(query, tuple(params))
            return [
                ApprovalRequest(
                    approval_id=row["approval_id"],
                    task_id=row["task_id"],
                    action_type=row["action_type"],
                    requested_operation=json.loads(row["requested_operation_json"]),
                    target_domain=row["target_domain"],
                    explanation=row["explanation"],
                    risk_level=row["risk_level"],
                    operation_hash=row["operation_hash"],
                    created_at=row["created_at"],
                    expires_at=row["expires_at"],
                    status=row["status"],
                    decided_at=row["decided_at"],
                    decision_reason=row["decision_reason"],
                )
                for row in cursor.fetchall()
            ]

    def get_pending_approval(self, task_id: str) -> ApprovalRequest | None:
        """Return the current pending approval request for a task, if any."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT approval_id, task_id, action_type, requested_operation_json,
                       target_domain, explanation, risk_level, operation_hash,
                       created_at, expires_at, status, decided_at, decision_reason
                FROM task_approvals
                WHERE task_id = ? AND status = 'pending'
                ORDER BY created_at ASC
                LIMIT 1
                """,
                (task_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None

            return ApprovalRequest(
                approval_id=row["approval_id"],
                task_id=row["task_id"],
                action_type=row["action_type"],
                requested_operation=json.loads(row["requested_operation_json"]),
                target_domain=row["target_domain"],
                explanation=row["explanation"],
                risk_level=row["risk_level"],
                operation_hash=row["operation_hash"],
                created_at=row["created_at"],
                expires_at=row["expires_at"],
                status=row["status"],
                decided_at=row["decided_at"],
                decision_reason=row["decision_reason"],
            )

    def update_approval_status(
        self,
        approval_id: str,
        status: str,
        decision_reason: str | None = None,
        decided_at: str | None = None,
        expected_status: str | None = None,
    ) -> ApprovalRequest | None:
        """Atomically update approval status, optionally verifying expected current status."""
        from datetime import datetime, timezone
        if decided_at is None:
            decided_at = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as conn:
            if expected_status is not None:
                cursor = conn.execute(
                    """
                    UPDATE task_approvals
                    SET status = ?, decision_reason = ?, decided_at = ?
                    WHERE approval_id = ? AND status = ?
                    """,
                    (status, decision_reason, decided_at, approval_id, expected_status),
                )
                if cursor.rowcount == 0:
                    return None
            else:
                conn.execute(
                    """
                    UPDATE task_approvals
                    SET status = ?, decision_reason = ?, decided_at = ?
                    WHERE approval_id = ?
                    """,
                    (status, decision_reason, decided_at, approval_id),
                )
        return self.get_approval(approval_id)

    def cancel_pending_approvals_for_task(
        self,
        task_id: str,
        reason: str = "Task was killed or cancelled.",
    ) -> int:
        """Cancel all pending approvals for a task."""
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                UPDATE task_approvals
                SET status = 'cancelled', decision_reason = ?, decided_at = ?
                WHERE task_id = ? AND status = 'pending'
                """,
                (reason, now, task_id),
            )
            return cursor.rowcount


