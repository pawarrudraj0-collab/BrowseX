"""Autonomous orchestration engine coordinating planning, policy, and browser execution."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.agent.action_policy import ActionPolicy, PolicyContext
from app.agent.decision import AgentDecisionEngine
from app.agent.exceptions import (
    ActionExecutionError,
    AgentOrchestrationError,
    ApprovalExpiredError,
    ApprovalNotFoundError,
    ApprovalRequiredError,
    ApprovalTamperedError,
    InvalidStateTransitionError,
    SecurityViolationError,
    TaskCancelledError,
    TaskKilledError,
    TaskLimitExceededError,
    TaskNotFoundError,
)
from app.agent.permissions import PermissionEngine, PermissionTier, RiskLevel
from app.agent.persistence import TaskDatabase
from app.agent.recovery import RecoveryManager
from app.agent.redaction import contains_unredacted_secret, redact_secrets
from app.agent.schemas import (
    ActionProposal,
    AgentAction,
    ApprovalRequest,
    CreateTaskRequest,
    ExecutionTrace,
    ResearchProgress,
    TaskEvent,
    TaskEventsResponse,
    TaskListResponse,
    TaskResponse,
)
from app.agent.state import AgentState, AgentStateMachine
from app.browser.executor import BrowserExecutor
from app.browser.schemas import (
    ClickRequest,
    NavigateRequest,
    PageObservation,
    ScreenshotRequest,
    WaitRequest,
)
from app.browser.session import BrowserSession, BrowserSessionManager
from app.core.config import settings
from app.core.telemetry import (
    TaskCostLedger,
    measure_phase,
    task_execution_context,
)
from app.planner.schemas import PlanGenerationRequest, ResearchPlan, ResearchStep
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
    VerificationSummaryResponse,
)
from app.research.source_manager import SourceManager
from app.research.verifier import ResearchVerifier

logger = logging.getLogger(__name__)


class ActiveTaskHandle:
    """Internal handle tracking an active in-flight orchestration task."""

    def __init__(
        self,
        task_id: str,
        objective: str,
        state_machine: AgentStateMachine,
    ) -> None:
        self.task_id = task_id
        self.objective = objective
        self.state_machine = state_machine
        self.asyncio_task: asyncio.Task[None] | None = None
        self.cancelled = False
        self.kill_requested = False
        self.browser_session: BrowserSession | None = None
        self.progress = ResearchProgress()
        self.plan: ResearchPlan | None = None
        self.current_observation: PageObservation | None = None
        self.executed_actions: list[AgentAction] = []
        self.started_at = datetime.now(timezone.utc)
        self.pending_approval: ApprovalRequest | None = None
        self.approval_event: asyncio.Event = asyncio.Event()
        self.cancel_event: asyncio.Event = asyncio.Event()
        self.llm_provider: str | None = None
        self.llm_model: str | None = None
        self.cost_ledger: TaskCostLedger = TaskCostLedger(
            task_id=task_id,
            max_cost_usd=settings.agent_max_task_cost_usd,
        )


class AgentOrchestrator:
    """Coordinates research plan generation, action verification, and autonomous browser runs."""

    def __init__(
        self,
        db: TaskDatabase,
        planner_service: GeminiPlannerService,
        browser_session_manager: BrowserSessionManager,
        browser_executor: BrowserExecutor,
        decision_engine: AgentDecisionEngine | None = None,
        action_policy: ActionPolicy | None = None,
        recovery_manager: RecoveryManager | None = None,
    ) -> None:
        self.db = db
        self.planner_service = planner_service
        self.browser_session_manager = browser_session_manager
        self.browser_executor = browser_executor
        self.decision_engine = decision_engine or AgentDecisionEngine(
            planner_service=planner_service
        )
        self.action_policy = action_policy or ActionPolicy()
        self.permission_engine = PermissionEngine()
        self.recovery_manager = recovery_manager or RecoveryManager(
            max_recovery_per_action=settings.agent_max_recovery_attempts
        )
        self.research_db = ResearchDatabase(self.db.db_path)
        self.source_manager = SourceManager()
        self.extractor = ResearchExtractor(planner_service=planner_service)
        self.verifier = ResearchVerifier()
        self.report_generator = ResearchReportGenerator()
        self._active_tasks: dict[str, ActiveTaskHandle] = {}
        self._telemetry_history: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        self.reconcile_interrupted_tasks()

    def reconcile_interrupted_tasks(self) -> list[str]:
        """Reconcile and fail any tasks left in 'active' state from previous process run."""
        interrupted = self.db.get_interrupted_tasks()
        if not interrupted:
            return []
        ids = [t.task_id for t in interrupted]
        self.db.mark_tasks_interrupted(ids)
        logger.warning("Reconciled %d interrupted active tasks on startup: %s", len(ids), ids)
        return ids

    def _record_event(
        self,
        task_id: str,
        event_type: Any,
        data: dict[str, Any] | None = None,
    ) -> TaskEvent:
        safe_data = redact_secrets(data or {})
        event = TaskEvent(
            task_id=task_id,
            event_type=event_type,
            data=safe_data,
        )
        self.db.record_event(event)
        return event

    def _update_task_state(
        self,
        handle: ActiveTaskHandle,
        target_state: AgentState,
        reason: str = "",
    ) -> None:
        if handle.state_machine.current_state == target_state:
            return
        handle.state_machine.transition(target_state, reason=reason)
        status_map = {
            AgentState.COMPLETED: "completed",
            AgentState.PARTIAL: "partial",
            AgentState.FAILED: "failed",
            AgentState.BLOCKED: "blocked",
            AgentState.CANCELLED: "cancelled",
        }
        status = status_map.get(target_state, "active")

        self.db.update_task(
            task_id=handle.task_id,
            current_state=target_state.value,
            status=status,
            updated_at=datetime.now(timezone.utc).isoformat(),
            progress=handle.progress,
        )
        self._record_event(
            handle.task_id,
            "STATE_CHANGED",
            {"from": handle.state_machine.history[-1].from_state.value, "to": target_state.value, "reason": reason},
        )

    async def create_task(self, request: CreateTaskRequest) -> TaskResponse:
        """Create and launch a new autonomous research mission in the background."""
        async with self._lock:
            active_count = len(self._active_tasks)
            if active_count >= settings.agent_max_parallel_tasks:
                raise TaskLimitExceededError(
                    f"Maximum parallel task limit ({settings.agent_max_parallel_tasks}) reached."
                )

            task_id = uuid4().hex
            now_iso = datetime.now(timezone.utc).isoformat()
            state_machine = AgentStateMachine(initial_state=AgentState.IDLE)
            handle = ActiveTaskHandle(task_id, request.objective, state_machine)
            handle.llm_provider = request.provider
            handle.llm_model = request.model

            self.db.create_task(
                task_id=task_id,
                objective=request.objective,
                current_state=AgentState.IDLE.value,
                status="active",
                created_at=now_iso,
                updated_at=now_iso,
                progress=handle.progress,
            )
            self._active_tasks[task_id] = handle

        self._record_event(task_id, "TASK_CREATED", {"objective": request.objective})

        # Start asynchronous orchestration worker
        asyncio_task = asyncio.create_task(self._run_task_pipeline(handle, request))
        handle.asyncio_task = asyncio_task

        return self.get_task(task_id)

    @staticmethod
    def _normalize_criterion(name: str) -> str:
        """Normalize a criterion/field name for deterministic coverage checks."""
        return "_".join(name.strip().lower().replace("-", " ").split())

    async def _await_with_cancellation(
        self,
        handle: ActiveTaskHandle,
        coro: Any,
        operation_name: str,
    ) -> Any:
        """Race an active browser tool call against handle.cancel_event for clean mid-action abort."""
        if handle.kill_requested or handle.cancel_event.is_set() and handle.kill_requested:
            coro.close()
            raise TaskKilledError(f"Task killed before {operation_name}")
        if handle.cancelled or handle.cancel_event.is_set():
            coro.close()
            raise TaskCancelledError(f"Task cancelled before {operation_name}")

        op_task = asyncio.create_task(coro)
        cancel_task = asyncio.create_task(handle.cancel_event.wait())
        try:
            done, pending = await asyncio.wait(
                {op_task, cancel_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if cancel_task in done and op_task in pending:
                # Cooperative mid-action abort: tear down browser context cleanly first
                if handle.browser_session is not None:
                    try:
                        await self.browser_session_manager.close_session(handle.browser_session.session_id)
                    except Exception as close_err:
                        logger.warning(
                            "Error closing browser session during mid-action cancel for task %s: %s",
                            handle.task_id,
                            close_err,
                        )
                    finally:
                        handle.browser_session = None

                op_task.cancel()
                try:
                    await op_task
                except (asyncio.CancelledError, Exception):
                    pass

                if handle.kill_requested:
                    raise TaskKilledError(f"Task killed mid-action during {operation_name}")
                raise TaskCancelledError(f"Task cancelled mid-action during {operation_name}")

            return op_task.result()
        finally:
            if not cancel_task.done():
                cancel_task.cancel()
                try:
                    await cancel_task
                except asyncio.CancelledError:
                    pass

    def _evaluate_completion_gate(
        self,
        handle: ActiveTaskHandle,
        request: CreateTaskRequest,
        sources: list[Any],
        findings: list[Any],
        report: Any,
    ) -> tuple[bool, list[str], dict[str, Any]]:
        """Verify source, entity, and criterion coverage before allowing COMPLETED."""
        reasons: list[str] = []

        target_source_count = (
            request.preferred_source_count
            if request.preferred_source_count is not None
            else (handle.plan.target_source_count if handle.plan else 1)
        )
        required_criteria = (
            [c.name for c in handle.plan.criteria]
            if (handle.plan and handle.plan.criteria)
            else (list(request.comparison_criteria) if request.comparison_criteria else [])
        )

        verified_findings = [
            f
            for f in findings
            if getattr(f, "verification_status", None) in ("verified", "contradictory")
        ]
        covered_source_ids = {f.source_id for f in verified_findings if getattr(f, "source_id", None)}
        covered_entities = {f.entity_name for f in verified_findings if getattr(f, "entity_name", None)}
        canonical_source_count = len({getattr(s, "canonical_url", s.source_id) for s in sources})

        if canonical_source_count < target_source_count:
            reasons.append(
                f"Only {canonical_source_count}/{target_source_count} requested source(s) were gathered."
            )

        if len(covered_entities) < target_source_count and len(covered_source_ids) < target_source_count:
            reasons.append(
                f"Verified evidence covers {max(len(covered_entities), len(covered_source_ids))}/{target_source_count} requested source(s)/entity(ies)."
            )

        norm_required = {self._normalize_criterion(c) for c in required_criteria if c.strip()}
        norm_covered = {
            self._normalize_criterion(f.field_name)
            for f in verified_findings
            if getattr(f, "field_name", "")
        }
        missing_criteria = sorted(norm_required - norm_covered)
        if missing_criteria:
            reasons.append(
                f"Missing verified evidence for comparison criteria: {', '.join(missing_criteria)}."
            )

        if handle.progress.failed_steps > 0:
            reasons.append(
                f"{handle.progress.failed_steps} planned step(s) failed or stopped early."
            )

        report_status = getattr(report, "completion_status", None)
        if report_status and report_status != "complete":
            reasons.append(
                f"Report completion status is '{report_status}' (not 'complete')."
            )

        coverage: dict[str, Any] = {
            "target_source_count": target_source_count,
            "sources_gathered": canonical_source_count,
            "verified_sources": len(covered_source_ids),
            "verified_entities": len(covered_entities),
            "required_criteria": sorted(norm_required),
            "covered_criteria": sorted(norm_covered),
            "missing_criteria": missing_criteria,
            "executed_actions": handle.progress.executed_actions,
            "completed_steps": handle.progress.completed_steps,
            "failed_steps": handle.progress.failed_steps,
            "report_completion_status": report_status,
        }
        return (len(reasons) == 0), reasons, coverage

    async def _run_task_pipeline(
        self,
        handle: ActiveTaskHandle,
        request: CreateTaskRequest,
    ) -> None:
        """Main autonomous execution loop running in the background."""
        with task_execution_context(
            task_id=handle.task_id,
            provider=request.provider,
            model=request.model,
            ledger=handle.cost_ledger,
        ):
            await self._run_task_pipeline_inner(handle, request)

    async def _run_task_pipeline_inner(
        self,
        handle: ActiveTaskHandle,
        request: CreateTaskRequest,
    ) -> None:
        """Inner pipeline executed inside the per-task telemetry & LLM context."""
        task_id = handle.task_id
        try:
            # 1. Validation phase
            self._update_task_state(handle, AgentState.VALIDATING, "Validating research objective")
            self._record_event(task_id, "VALIDATION_STARTED")
            await asyncio.sleep(0)
            if handle.cancelled:
                raise TaskCancelledError("Task cancelled during validation")

            # 2. Planning phase
            self._update_task_state(handle, AgentState.PLANNING, "Generating research plan")
            plan_req = PlanGenerationRequest(
                objective=request.objective,
                preferred_source_count=request.preferred_source_count,
                comparison_criteria=request.comparison_criteria,
            )
            with measure_phase("planning"):
                plan, metadata = await self.planner_service.generate_plan(plan_req)
            if isinstance(getattr(metadata, "model", None), str) and metadata.model.startswith("groq:"):
                self._record_event(
                    task_id,
                    "PROVIDER_FALLBACK",
                    {
                        "provider": "groq",
                        "stage": "planner",
                        "model": metadata.model,
                        "message": "PROVIDER_FALLBACK: groq",
                    },
                )
            handle.plan = plan
            handle.progress.total_steps = len(plan.steps)
            handle.progress.pending_steps = len(plan.steps)

            now_iso = datetime.now(timezone.utc).isoformat()
            self.db.save_plan(task_id, plan, now_iso)
            self._record_event(
                task_id,
                "PLAN_GENERATED",
                {"plan_id": plan.plan_id, "model": metadata.model, "steps_count": len(plan.steps)},
            )

            # 3. Create isolated browser session
            session = await self.browser_session_manager.create_session(
                headless=settings.browser_headless,
                navigation_timeout_ms=settings.browser_navigation_timeout_ms,
            )
            handle.browser_session = session
            self._record_event(task_id, "BROWSER_SESSION_CREATED", {"session_id": session.session_id})

            # 4. Sequential execution of research steps
            for step in plan.steps:
                if handle.kill_requested:
                    raise TaskKilledError("Task killed prior to step execution")
                if handle.cancelled:
                    raise TaskCancelledError("Task cancelled prior to step execution")

                handle.progress.current_step_id = step.step_id
                step_success = await self._execute_step(handle, step)
                if step_success:
                    handle.progress.completed_steps += 1
                    handle.progress.pending_steps = max(0, handle.progress.pending_steps - 1)
                    self._record_event(task_id, "STEP_COMPLETED", {"step_id": step.step_id})
                else:
                    handle.progress.failed_steps += 1
                    handle.progress.pending_steps = max(0, handle.progress.pending_steps - 1)

            # 5. Reporting and Completion
            if handle.kill_requested:
                raise TaskKilledError("Task killed prior to report generation")
            if handle.cancelled:
                raise TaskCancelledError("Task cancelled prior to report generation")

            if not handle.cancelled and not handle.kill_requested:
                self._update_task_state(handle, AgentState.REPORTING, "Synthesizing research execution results")
                sources: list[Any] = []
                findings: list[Any] = []
                report: Any = None
                report_error: str | None = None
                try:
                    sources = self.research_db.get_sources(task_id)
                    findings = self.research_db.get_findings(task_id)
                    missing_data = self.research_db.get_missing_data(task_id)

                    contradictions = self.verifier.detect_contradictions(findings)
                    for c in contradictions:
                        self.research_db.save_contradiction(c)

                    plan_fields = (
                        [c.name for c in handle.plan.criteria]
                        if (handle.plan and handle.plan.criteria)
                        else None
                    )
                    report = self.report_generator.generate_report(
                        task_id=task_id,
                        objective=handle.objective,
                        topic=handle.plan.topic if handle.plan else "Web Research",
                        sources=sources,
                        findings=findings,
                        missing_data=missing_data,
                        contradictions=contradictions,
                        required_fields=plan_fields,
                    )
                    self.research_db.save_report(report)
                    self._record_event(
                        task_id,
                        "REPORT_GENERATED",
                        {
                            "report_id": report.report_id,
                            "completion_status": report.completion_status,
                            "sources_count": len(sources),
                            "findings_count": len(findings),
                            "contradictions_count": len(contradictions),
                        },
                    )
                except Exception as rep_err:
                    report_error = str(redact_secrets(str(rep_err)))
                    logger.warning("Error generating research report for task %s: %s", task_id, report_error)
                    self._record_event(
                        task_id,
                        "REPORT_GENERATION_FAILED",
                        {"error": report_error},
                    )

                await asyncio.sleep(0.1)

                if report_error is not None:
                    verified_count = sum(
                        1
                        for f in findings
                        if getattr(f, "verification_status", None) in ("verified", "contradictory")
                    )
                    err_summary = f"Report generation failed: {report_error}"
                    if verified_count > 0:
                        self._update_task_state(handle, AgentState.PARTIAL, err_summary)
                        self._record_event(
                            task_id,
                            "TASK_PARTIAL",
                            {
                                "completed_steps": handle.progress.completed_steps,
                                "reasons": [err_summary],
                                "verified_findings_preserved": verified_count,
                            },
                        )
                        self.db.update_task(
                            task_id=task_id,
                            completed_at=datetime.now(timezone.utc).isoformat(),
                            status="partial",
                            error_summary=err_summary,
                        )
                    else:
                        self._update_task_state(handle, AgentState.FAILED, err_summary)
                        self._record_event(
                            task_id,
                            "TASK_FAILED",
                            {"error": err_summary},
                        )
                        self.db.update_task(
                            task_id=task_id,
                            completed_at=datetime.now(timezone.utc).isoformat(),
                            status="failed",
                            error_summary=err_summary,
                        )
                else:
                    gate_passed, gate_reasons, coverage = self._evaluate_completion_gate(
                        handle=handle,
                        request=request,
                        sources=sources,
                        findings=findings,
                        report=report,
                    )
                    self._record_event(
                        task_id,
                        "COMPLETION_GATE_EVALUATED",
                        {
                            "passed": gate_passed,
                            "reasons": gate_reasons,
                            "coverage": coverage,
                        },
                    )
                    if gate_passed:
                        self._update_task_state(handle, AgentState.COMPLETED, "All research steps and coverage criteria verified")
                        self._record_event(
                            task_id,
                            "TASK_COMPLETED",
                            {"completed_steps": handle.progress.completed_steps, "coverage": coverage},
                        )
                        self.db.update_task(
                            task_id=task_id,
                            completed_at=datetime.now(timezone.utc).isoformat(),
                            status="completed",
                        )
                    else:
                        partial_summary = "; ".join(gate_reasons)
                        self._update_task_state(handle, AgentState.PARTIAL, partial_summary)
                        self._record_event(
                            task_id,
                            "TASK_PARTIAL",
                            {
                                "completed_steps": handle.progress.completed_steps,
                                "reasons": gate_reasons,
                                "coverage": coverage,
                            },
                        )
                        self.db.update_task(
                            task_id=task_id,
                            completed_at=datetime.now(timezone.utc).isoformat(),
                            status="partial",
                            error_summary=partial_summary,
                        )

        except TaskKilledError as kill_err:
            logger.info("Task %s was aborted by kill switch: %s", task_id, kill_err)
            if not handle.state_machine.is_terminal:
                try:
                    handle.state_machine.transition(AgentState.CANCELLED, f"Killed: {kill_err}")
                except InvalidStateTransitionError:
                    pass
            self._record_event(task_id, "TASK_KILLED", {"reason": str(kill_err)})
            self.db.update_task(
                task_id=task_id,
                status="cancelled",
                current_state=AgentState.CANCELLED.value,
                error_summary=f"Killed: {kill_err}",
                completed_at=datetime.now(timezone.utc).isoformat(),
            )

        except TaskCancelledError:
            logger.info("Task %s was cancelled by user.", task_id)
            if not handle.state_machine.is_terminal:
                self._update_task_state(handle, AgentState.CANCELLED, "User requested cancellation")
            self._record_event(task_id, "TASK_CANCELLED")
            self.db.update_task(
                task_id=task_id,
                status="cancelled",
                completed_at=datetime.now(timezone.utc).isoformat(),
            )

        except asyncio.CancelledError:
            if handle.kill_requested:
                logger.info("Task %s asyncio task cancelled via kill switch.", task_id)
                if not handle.state_machine.is_terminal:
                    try:
                        handle.state_machine.transition(AgentState.CANCELLED, "Kill switch activated")
                    except InvalidStateTransitionError:
                        pass
                self._record_event(task_id, "TASK_KILLED", {"reason": "Kill switch activated"})
                self.db.update_task(
                    task_id=task_id,
                    status="cancelled",
                    error_summary="Killed: Kill switch activated",
                    completed_at=datetime.now(timezone.utc).isoformat(),
                )
            else:
                logger.info("Task %s was cancelled by user.", task_id)
                if not handle.state_machine.is_terminal:
                    try:
                        handle.state_machine.transition(AgentState.CANCELLED, "User requested cancellation")
                    except InvalidStateTransitionError:
                        pass
                self._record_event(task_id, "TASK_CANCELLED")
                self.db.update_task(
                    task_id=task_id,
                    status="cancelled",
                    completed_at=datetime.now(timezone.utc).isoformat(),
                )

        except Exception as exc:
            safe_err = str(redact_secrets(str(exc)))
            logger.exception("Task %s failed: %s", task_id, safe_err)
            if not handle.state_machine.is_terminal:
                self._update_task_state(handle, AgentState.FAILED, safe_err)
            self._record_event(task_id, "TASK_FAILED", {"error": safe_err})
            self.db.update_task(
                task_id=task_id,
                status="failed",
                error_summary=safe_err,
                completed_at=datetime.now(timezone.utc).isoformat(),
            )

        finally:
            # Clean up browser session
            if handle.browser_session is not None:
                try:
                    await self.browser_session_manager.close_session(handle.browser_session.session_id)
                except Exception as close_err:
                    logger.warning("Error closing browser session for task %s: %s", task_id, close_err)
                finally:
                    handle.browser_session = None

            # Automatically export structured execution trace to traces/ directory
            try:
                self.export_task_trace(task_id, write_to_disk=True)
            except Exception as trace_err:
                logger.warning("Error auto-exporting trace for task %s: %s", task_id, trace_err)

            self._telemetry_history[task_id] = handle.cost_ledger.to_dict()
            if len(self._telemetry_history) > 200:
                oldest_key = next(iter(self._telemetry_history))
                self._telemetry_history.pop(oldest_key, None)

            async with self._lock:
                self._active_tasks.pop(task_id, None)
            self.source_manager.evict_task(task_id)
            self.recovery_manager.evict_task(task_id)

    async def _execute_step(
        self,
        handle: ActiveTaskHandle,
        step: ResearchStep,
    ) -> bool:
        """Execute browser operations until the research step is satisfied or budget exhausted."""
        if handle.kill_requested:
            raise TaskKilledError("Task killed prior to action proposal")
        if handle.cancelled:
            raise TaskCancelledError("Task cancelled prior to action proposal")

        session = handle.browser_session
        if session is None or not session.is_alive():
            return False

        step_done = False
        step_attempts = 0

        while not step_done and step_attempts < 5 and not handle.cancelled and not handle.kill_requested:
            step_attempts += 1

            if handle.kill_requested:
                raise TaskKilledError("Task killed prior to action proposal")
            if handle.cancelled:
                raise TaskCancelledError("Task cancelled prior to action proposal")

            # 1. Policy check and action proposal
            self._update_task_state(handle, AgentState.POLICY_CHECK, f"Selecting action for step {step.step_id}")
            context = PolicyContext(
                task_id=handle.task_id,
                executed_actions=handle.progress.executed_actions,
                max_actions=settings.agent_max_actions,
                started_at=handle.started_at,
                max_duration_seconds=settings.agent_max_task_duration_seconds,
                current_observation=handle.current_observation,
            )

            # Propose next action via decision engine
            proposal = await self.decision_engine.propose_next_action(
                objective=handle.objective,
                plan=handle.plan,  # type: ignore[arg-type]
                current_step=step,
                current_observation=handle.current_observation,
                recent_actions=handle.executed_actions,
                remaining_budget=settings.agent_max_actions - handle.progress.executed_actions,
                visited_urls=handle.progress.visited_urls,
            )
            decision_fallback = getattr(self.decision_engine, "last_fallback_event", None)
            if isinstance(decision_fallback, dict):
                self._record_event(handle.task_id, "PROVIDER_FALLBACK", decision_fallback)

            if handle.kill_requested:
                raise TaskKilledError("Task killed during action proposal")
            if handle.cancelled:
                raise TaskCancelledError("Task cancelled during action proposal")

            action = AgentAction(
                action_type=proposal.action_type,
                target=proposal.target,
                parameters=(
                    proposal.parameters.model_dump(exclude_none=True)
                    if hasattr(proposal.parameters, "model_dump")
                    else (proposal.parameters or {})
                ),
                reason=proposal.reason,
                expected_outcome=proposal.expected_outcome,
                associated_research_step=step.step_id,
            )
            self._record_event(
                handle.task_id,
                "ACTION_PROPOSED",
                {"action_type": action.action_type, "target": action.target, "reason": action.reason},
            )

            if action.action_type == "FINISH":
                return True

            # Evaluate against backend PermissionEngine
            perm_decision = await self.permission_engine.async_evaluate(
                action,
                current_observation=handle.current_observation,
            )

            if perm_decision.is_blocked:
                self._record_event(
                    handle.task_id,
                    "ACTION_REJECTED",
                    {"action_type": action.action_type, "reason": perm_decision.reason, "tier": "BLOCKED"},
                )
                self._record_event(
                    handle.task_id,
                    "SECURITY_ALERT",
                    {
                        "action_type": action.action_type,
                        "target": action.target,
                        "reason": perm_decision.reason,
                        "risk_level": perm_decision.risk_level.value,
                    },
                )
                logger.warning(
                    "Action strictly blocked by PermissionEngine for task %s: %s",
                    handle.task_id,
                    perm_decision.reason,
                )
                return False

            if perm_decision.requires_approval:
                now_dt = datetime.now(timezone.utc)
                expires_dt = now_dt + timedelta(minutes=15)
                appr_id = f"appr_{uuid4().hex[:12]}"
                approval_req = ApprovalRequest(
                    approval_id=appr_id,
                    task_id=handle.task_id,
                    action_type=action.action_type,
                    requested_operation=action.model_dump(),
                    target_domain=perm_decision.target_domain,
                    explanation=perm_decision.reason,
                    risk_level=perm_decision.risk_level.value,
                    operation_hash=perm_decision.operation_hash,
                    created_at=now_dt,
                    expires_at=expires_dt,
                    status="pending",
                )
                self.db.save_approval(approval_req)
                handle.pending_approval = approval_req
                handle.approval_event.clear()

                self._update_task_state(handle, AgentState.WAITING_APPROVAL, perm_decision.reason)
                self._record_event(
                    handle.task_id,
                    "APPROVAL_REQUESTED",
                    {
                        "approval_id": appr_id,
                        "action_type": action.action_type,
                        "target": action.target,
                        "explanation": perm_decision.reason,
                        "risk_level": perm_decision.risk_level.value,
                        "expires_at": expires_dt.isoformat(),
                    },
                )

                approval_resolved = False
                while not approval_resolved:
                    if handle.kill_requested:
                        self.db.update_approval_status(appr_id, "cancelled", "Task killed")
                        raise TaskKilledError("Task killed while waiting for approval")
                    if handle.cancelled:
                        self.db.update_approval_status(appr_id, "cancelled", "Task cancelled")
                        raise TaskCancelledError("Task cancelled while waiting for approval")

                    try:
                        await asyncio.wait_for(handle.approval_event.wait(), timeout=1.0)
                    except asyncio.TimeoutError:
                        pass

                    if handle.kill_requested:
                        self.db.update_approval_status(appr_id, "cancelled", "Task killed")
                        raise TaskKilledError("Task killed while waiting for approval")
                    if handle.cancelled:
                        self.db.update_approval_status(appr_id, "cancelled", "Task cancelled")
                        raise TaskCancelledError("Task cancelled while waiting for approval")

                    current_appr = self.db.get_approval(appr_id)
                    if current_appr is None:
                        return False

                    if datetime.now(timezone.utc) > current_appr.expires_at and current_appr.status == "pending":
                        self.db.update_approval_status(appr_id, "expired", "Approval request expired.")
                        current_appr = self.db.get_approval(appr_id)

                    if current_appr and current_appr.status != "pending":
                        approval_resolved = True
                        handle.pending_approval = None
                        if current_appr.status == "approved":
                            if current_appr.operation_hash != perm_decision.operation_hash:
                                self._record_event(
                                    handle.task_id,
                                    "SECURITY_ALERT",
                                    {"reason": "Approved operation hash mismatch", "approval_id": appr_id},
                                )
                                raise ApprovalTamperedError("Approved operation hash does not match proposed action.")

                            recheck = await self.permission_engine.async_evaluate(
                                action,
                                current_observation=handle.current_observation,
                                approved_hash=current_appr.operation_hash,
                            )
                            if recheck.is_blocked:
                                self._record_event(
                                    handle.task_id,
                                    "SECURITY_ALERT",
                                    {"reason": "Attempted to approve blocked action", "approval_id": appr_id},
                                )
                                raise SecurityViolationError("Approval cannot override strictly blocked action.")

                            self._record_event(
                                handle.task_id,
                                "APPROVAL_GRANTED",
                                {"approval_id": appr_id, "action_type": action.action_type},
                            )
                            # Single-use atomic consumption of approval
                            consumed = self.db.update_approval_status(
                                appr_id,
                                "consumed",
                                "Action authorized and consumed for execution",
                                expected_status="approved",
                            )
                            if consumed is None:
                                self._record_event(
                                    handle.task_id,
                                    "SECURITY_ALERT",
                                    {"reason": "Approval already consumed or concurrently modified", "approval_id": appr_id},
                                )
                                raise ApprovalTamperedError("Approved action could not be atomically consumed (possible replay).")
                            context.approved_operation_hash = current_appr.operation_hash
                            break
                        elif current_appr.status == "rejected":
                            self._record_event(
                                handle.task_id,
                                "APPROVAL_REJECTED",
                                {"approval_id": appr_id, "reason": current_appr.decision_reason},
                            )
                            return False
                        else:
                            if handle.kill_requested:
                                raise TaskKilledError("Task killed while waiting for approval")
                            if handle.cancelled:
                                raise TaskCancelledError("Task cancelled while waiting for approval")
                            self._record_event(
                                handle.task_id,
                                "ACTION_REJECTED",
                                {"approval_id": appr_id, "reason": f"Approval {current_appr.status}"},
                            )
                            return False

            # Evaluate against backend action policy (resource limits)
            decision = await self.action_policy.async_evaluate(action, context)
            if not decision.allowed:
                self._record_event(
                    handle.task_id,
                    "ACTION_REJECTED",
                    {"action_type": action.action_type, "reason": decision.reason},
                )
                logger.warning("Action rejected for task %s: %s", handle.task_id, decision.reason)
                # If budget or time limit was reached, stop execution
                if "budget" in (decision.reason or "") or "time" in (decision.reason or ""):
                    raise TaskLimitExceededError(decision.reason or "Resource limit exceeded")
                return False

            if handle.kill_requested:
                raise TaskKilledError("Task killed before action execution")
            if handle.cancelled:
                raise TaskCancelledError("Task cancelled before action execution")

            # 2. Execution phase
            self._update_task_state(handle, AgentState.EXECUTING, f"Executing {action.action_type}")
            self._record_event(
                handle.task_id,
                "ACTION_STARTED",
                {"action_id": action.action_id, "action_type": action.action_type},
            )
            handle.progress.executed_actions += 1

            if handle.kill_requested:
                raise TaskKilledError("Task killed during action execution")
            if handle.cancelled:
                raise TaskCancelledError("Task cancelled during action execution")

            execution_error: str | None = None
            last_screenshot_url: str | None = None
            try:
                if action.action_type == "NAVIGATE":
                    nav_res = await self._await_with_cancellation(
                        handle,
                        self.browser_executor.navigate(
                            session, NavigateRequest(url=action.target or "")
                        ),
                        "NAVIGATE",
                    )
                    if nav_res.final_url and nav_res.final_url not in handle.progress.visited_urls:
                        handle.progress.visited_urls.append(nav_res.final_url)
                    if nav_res.final_url and nav_res.final_url != "about:blank":
                        src_rec = self.source_manager.register_or_update(
                            task_id=handle.task_id,
                            url=nav_res.final_url,
                            title=nav_res.title,
                            http_status=nav_res.http_status,
                        )
                        self.research_db.save_source(src_rec)

                elif action.action_type == "CLICK":
                    matching_elem = None
                    occurrence_index = None
                    if handle.current_observation:
                        matching_elem = next(
                            (
                                el
                                for el in handle.current_observation.interactive_elements
                                if el.element_id == action.target
                            ),
                            None,
                        )
                        if matching_elem:
                            same_tag_text = [
                                el
                                for el in handle.current_observation.interactive_elements
                                if el.tag == matching_elem.tag
                                and (el.text or "").strip() == (matching_elem.text or "").strip()
                            ]
                            if len(same_tag_text) > 1:
                                occurrence_index = next(
                                    (
                                        i
                                        for i, el in enumerate(same_tag_text)
                                        if el.element_id == matching_elem.element_id
                                    ),
                                    None,
                                )

                    click_req = ClickRequest(
                        element_id=action.target or "",
                        expected_url=handle.current_observation.url if handle.current_observation else None,
                        expected_tag=matching_elem.tag if matching_elem else None,
                        expected_text=matching_elem.text if matching_elem else None,
                        expected_role=matching_elem.role if matching_elem else None,
                        expected_href=matching_elem.href if matching_elem else None,
                        expected_occurrence=occurrence_index,
                        allow_approved_auth=bool(context.approved_operation_hash),
                    )
                    await self._await_with_cancellation(
                        handle,
                        self.browser_executor.click(session, click_req),
                        "CLICK",
                    )

                elif action.action_type == "WAIT":
                    condition = action.parameters.get("condition", "domcontentloaded")
                    timeout_ms = action.parameters.get("timeout_ms", 5000)
                    await self._await_with_cancellation(
                        handle,
                        self.browser_executor.wait(
                            session, WaitRequest(condition=condition, timeout_ms=timeout_ms)
                        ),
                        "WAIT",
                    )

                elif action.action_type == "SCREENSHOT":
                    shot_res = await self._await_with_cancellation(
                        handle,
                        self.browser_executor.capture_screenshot(
                            session, ScreenshotRequest(full_page=False)
                        ),
                        "SCREENSHOT",
                    )
                    shot_filename = getattr(shot_res, "filename", None)
                    if isinstance(shot_filename, str) and shot_filename:
                        last_screenshot_url = f"/api/screenshots/{shot_filename}"

            except (TaskKilledError, TaskCancelledError):
                raise
            except Exception as exc:
                execution_error = str(redact_secrets(str(exc)))
                logger.warning("Action %s failed: %s", action.action_id, execution_error)

            if handle.kill_requested:
                raise TaskKilledError(f"Task killed during action execution: {execution_error}")
            if handle.cancelled:
                raise TaskCancelledError(f"Task cancelled during action execution: {execution_error}")

            # Handle execution failure / recovery
            if execution_error:
                self._record_event(
                    handle.task_id,
                    "ACTION_FAILED",
                    {"action_id": action.action_id, "error": execution_error},
                )
                self._update_task_state(handle, AgentState.RECOVERING, f"Recovering from {action.action_type} failure")
                self._record_event(handle.task_id, "RECOVERY_STARTED", {"action_id": action.action_id})
                handle.progress.recovery_count += 1

                recovery_act = self.recovery_manager.suggest_recovery_action(
                    action, execution_error, task_id=handle.task_id
                )
                if recovery_act is not None:
                    try:
                        if recovery_act.action_type == "WAIT":
                            await self.browser_executor.wait(
                                session, WaitRequest(condition="domcontentloaded", timeout_ms=3000)
                            )
                        elif recovery_act.action_type == "OBSERVE":
                            handle.current_observation = await self.browser_executor.observe(session)
                    except Exception as rec_err:
                        logger.warning("Recovery action failed: %s", rec_err)
                else:
                    # Unrecoverable error on this step
                    return False

            if handle.kill_requested:
                raise TaskKilledError("Task killed before observation phase")
            if handle.cancelled:
                raise TaskCancelledError("Task cancelled before observation phase")

            # 3. Observation phase
            self._update_task_state(handle, AgentState.OBSERVING, "Observing browser state")
            try:
                obs = await self._await_with_cancellation(
                    handle,
                    self.browser_executor.observe(session),
                    "OBSERVE",
                )
                handle.current_observation = obs
                if (
                    last_screenshot_url is None
                    and not execution_error
                    and action.action_type in ("NAVIGATE", "OBSERVE", "CLICK")
                    and obs.url
                    and obs.url != "about:blank"
                ):
                    try:
                        shot_res = await self._await_with_cancellation(
                            handle,
                            self.browser_executor.capture_screenshot(
                                session, ScreenshotRequest(full_page=False)
                            ),
                            "AUTO_SCREENSHOT",
                        )
                        shot_filename = getattr(shot_res, "filename", None)
                        if isinstance(shot_filename, str) and shot_filename:
                            last_screenshot_url = f"/api/screenshots/{shot_filename}"
                    except (TaskKilledError, TaskCancelledError):
                        raise
                    except Exception as shot_err:
                        logger.debug("Best-effort auto-screenshot skipped for task %s: %s", handle.task_id, shot_err)

                completed_data: dict[str, Any] = {"action_id": action.action_id, "url": obs.url, "title": obs.title}
                if last_screenshot_url:
                    completed_data["screenshot_url"] = last_screenshot_url
                self._record_event(
                    handle.task_id,
                    "ACTION_COMPLETED",
                    completed_data,
                )
                self.db.record_action(
                    action_id=action.action_id,
                    task_id=handle.task_id,
                    action_type=action.action_type,
                    parameters=action.parameters,
                    status="failed" if execution_error else "success",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    outcome_summary=f"URL: {obs.url} - Title: {obs.title}",
                )
                handle.executed_actions.append(action)

                if handle.kill_requested:
                    raise TaskKilledError("Task killed after observation phase")
                if handle.cancelled:
                    raise TaskCancelledError("Task cancelled after observation phase")

                # Extract and verify research findings from observation
                if obs.url and obs.url != "about:blank" and obs.visible_text.strip():
                    src_rec = self.source_manager.register_or_update(
                        task_id=handle.task_id,
                        url=obs.url,
                        title=obs.title,
                    )
                    self.research_db.save_source(src_rec)

                    findings, snippets, missing = await self.extractor.extract(
                        task_id=handle.task_id,
                        source=src_rec,
                        observation=obs,
                        plan=handle.plan,
                    )
                    extractor_fallback = getattr(self.extractor, "last_fallback_event", None)
                    if isinstance(extractor_fallback, dict):
                        self._record_event(handle.task_id, "PROVIDER_FALLBACK", extractor_fallback)

                    for snip in snippets:
                        self.research_db.save_snippet(snip)

                    snippet_map = {s.snippet_id: s for s in snippets}
                    for finding in findings:
                        snip = snippet_map.get(finding.evidence_snippet_id)
                        if snip:
                            vr = self.verifier.verify_finding(
                                finding=finding,
                                snippet=snip,
                                source=src_rec,
                                observation_text=obs.visible_text,
                            )
                            self.research_db.save_verification_result(vr)
                        self.research_db.save_finding(finding)

                    for m in missing:
                        self.research_db.save_missing_data(m)
            except Exception as obs_err:
                logger.warning("Failed to refresh observation: %s", obs_err)
                return False

            # 4. Verification phase
            self._update_task_state(handle, AgentState.VERIFYING, f"Verifying step {step.step_id} outcome")
            if handle.current_observation is not None:
                obs_text = handle.current_observation.visible_text.lower()
                success_cond = step.success_condition.lower()
                expected_info = step.expected_information.lower()

                # Genuine observation verification: check evidence or key terms
                if any(term in obs_text for term in success_cond.split() if len(term) > 4) or \
                   any(term in obs_text for term in expected_info.split() if len(term) > 4):
                    step_done = True
                elif step_attempts >= 2:
                    # Allow progress if observation was made
                    step_done = True

        return step_done

    def cancel_task(self, task_id: str) -> TaskResponse:
        """Request safe, idempotent task cancellation."""
        handle = self._active_tasks.get(task_id)
        if handle is not None:
            if handle.state_machine.is_terminal:
                return self.get_task(task_id)
            handle.cancelled = True
            handle.cancel_event.set()
            handle.approval_event.set()
            if handle.asyncio_task and not handle.asyncio_task.done():
                handle.asyncio_task.cancel()

            try:
                handle.state_machine.transition(AgentState.CANCELLED, "Explicit user cancellation")
            except InvalidStateTransitionError:
                pass

            self.db.cancel_pending_approvals_for_task(task_id, reason="Task cancelled by user.")
            self._record_event(task_id, "TASK_CANCELLED", {"reason": "User cancellation"})
            self.db.update_task(
                task_id=task_id,
                current_state=AgentState.CANCELLED.value,
                status="cancelled",
                updated_at=datetime.now(timezone.utc).isoformat(),
                completed_at=datetime.now(timezone.utc).isoformat(),
            )
            return self.get_task(task_id)

        # If not active in memory, verify in DB
        task = self.db.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"Task '{task_id}' was not found.")

        self.db.cancel_pending_approvals_for_task(task_id, reason="Task cancelled by user.")
        if task.status not in ("completed", "partial", "failed", "blocked", "cancelled"):
            self.db.update_task(
                task_id=task_id,
                current_state=AgentState.CANCELLED.value,
                status="cancelled",
                updated_at=datetime.now(timezone.utc).isoformat(),
                completed_at=datetime.now(timezone.utc).isoformat(),
            )
            self._record_event(task_id, "TASK_CANCELLED", {"reason": "Idempotent cancellation"})

        return self.get_task(task_id)

    async def kill_task(
        self,
        task_id: str,
        reason: str = "Kill switch activated by operator",
    ) -> TaskResponse:
        """Immediately abort task execution, cancel pending approvals, close browser context, and terminate."""
        handle = self._active_tasks.get(task_id)
        if handle is None:
            existing = self.db.get_task(task_id)
            if existing is None:
                raise TaskNotFoundError(f"Task '{task_id}' was not found.")
            if existing.status in ("completed", "partial", "failed", "blocked", "cancelled") or existing.current_state in (
                "COMPLETED",
                "PARTIAL",
                "FAILED",
                "BLOCKED",
                "CANCELLED",
            ):
                return self.get_task(task_id)
        elif handle.state_machine.is_terminal:
            return self.get_task(task_id)

        if handle is not None:
            handle.kill_requested = True
            handle.cancelled = True
            handle.cancel_event.set()
            handle.approval_event.set()

            # Forcefully close browser session immediately to abort active Playwright calls
            if handle.browser_session is not None:
                try:
                    await self.browser_session_manager.close_session(handle.browser_session.session_id)
                except Exception as close_err:
                    logger.warning("Error closing browser session on kill for task %s: %s", task_id, close_err)
                finally:
                    handle.browser_session = None

            # Allow cooperative cancellation via cancel_event instead of unsafe raw task.cancel()
            if handle.asyncio_task and not handle.asyncio_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(handle.asyncio_task), timeout=2.0)
                except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                    pass

            if not handle.state_machine.is_terminal:
                try:
                    handle.state_machine.transition(AgentState.CANCELLED, f"Killed: {reason}")
                except InvalidStateTransitionError:
                    pass

        # Verify task exists in DB
        task = self.db.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"Task '{task_id}' was not found.")

        # Cancel any pending approvals in DB
        self.db.cancel_pending_approvals_for_task(task_id, reason=f"Task killed: {reason}")

        # Update DB task state to cancelled / killed
        self.db.update_task(
            task_id=task_id,
            current_state=AgentState.CANCELLED.value,
            status="cancelled",
            error_summary=f"Killed: {reason}",
            updated_at=datetime.now(timezone.utc).isoformat(),
            completed_at=datetime.now(timezone.utc).isoformat(),
        )

        self._record_event(task_id, "TASK_KILLED", {"reason": reason})
        self._record_event(task_id, "KILL_SWITCH_ACTIVATED", {"reason": reason})

        # Remove handle from active tasks to block any further actions
        async with self._lock:
            self._active_tasks.pop(task_id, None)

        return self.get_task(task_id)

    def list_approvals(self, task_id: str) -> list[ApprovalRequest]:
        """List all security approval requests for a task."""
        self.get_task(task_id)
        return self.db.list_approvals(task_id)

    def list_all_approvals(self, status: str | None = None, limit: int = 50) -> list[ApprovalRequest]:
        """List recent security approval requests across all tasks."""
        return self.db.list_all_approvals(status=status, limit=limit)

    def approve_action(
        self,
        task_id: str,
        approval_id: str,
        reason: str | None = None,
    ) -> ApprovalRequest:
        """Approve a pending security approval request."""
        task = self.get_task(task_id)
        if task.status in ("completed", "partial", "cancelled", "failed", "blocked") or task.current_state in (
            "COMPLETED",
            "PARTIAL",
            "CANCELLED",
            "FAILED",
            "BLOCKED",
        ):
            raise InvalidStateTransitionError(
                f"Cannot approve action for task '{task_id}' in terminal state '{task.current_state}'."
            )

        appr = self.db.get_approval(approval_id)
        if appr is None or appr.task_id != task_id:
            raise ApprovalNotFoundError(f"Approval '{approval_id}' was not found for task '{task_id}'.")

        now = datetime.now(timezone.utc)
        if appr.status == "expired" or (now > appr.expires_at and appr.status == "pending"):
            self.db.update_approval_status(approval_id, "expired", "Approval request has expired.")
            raise ApprovalExpiredError(f"Approval request '{approval_id}' has expired.")

        if appr.status == "rejected":
            raise InvalidStateTransitionError(f"Approval '{approval_id}' was already rejected and cannot be approved.")
        if appr.status == "cancelled":
            raise InvalidStateTransitionError(f"Approval '{approval_id}' was cancelled and cannot be approved.")
        if appr.status in ("consumed", "executed"):
            raise InvalidStateTransitionError(f"Approval '{approval_id}' was already consumed and cannot be replayed.")
        if appr.status == "approved":
            return appr

        now_iso = datetime.now(timezone.utc).isoformat()
        updated = self.db.update_approval_status(
            approval_id=approval_id,
            status="approved",
            decision_reason=reason or "Approved by operator",
            decided_at=now_iso,
            expected_status="pending",
        )
        if updated is None:
            latest = self.db.get_approval(approval_id)
            if latest and latest.status == "approved":
                return latest
            raise InvalidStateTransitionError(f"Approval '{approval_id}' was concurrently modified.")

        # Notify active task worker to resume
        handle = self._active_tasks.get(task_id)
        if handle is not None and handle.pending_approval and handle.pending_approval.approval_id == approval_id:
            handle.approval_event.set()

        return updated

    def reject_action(
        self,
        task_id: str,
        approval_id: str,
        reason: str | None = None,
    ) -> ApprovalRequest:
        """Reject a pending security approval request."""
        task = self.get_task(task_id)
        if task.status in ("completed", "partial", "cancelled", "failed", "blocked") or task.current_state in (
            "COMPLETED",
            "PARTIAL",
            "CANCELLED",
            "FAILED",
            "BLOCKED",
        ):
            raise InvalidStateTransitionError(
                f"Cannot reject action for task '{task_id}' in terminal state '{task.current_state}'."
            )

        appr = self.db.get_approval(approval_id)
        if appr is None or appr.task_id != task_id:
            raise ApprovalNotFoundError(f"Approval '{approval_id}' was not found for task '{task_id}'.")

        if appr.status == "rejected":
            return appr
        if appr.status in ("approved", "consumed"):
            raise InvalidStateTransitionError(f"Approval '{approval_id}' is already {appr.status} and cannot be rejected.")
        if appr.status == "cancelled":
            raise InvalidStateTransitionError(f"Approval '{approval_id}' was cancelled.")

        now_iso = datetime.now(timezone.utc).isoformat()
        updated = self.db.update_approval_status(
            approval_id=approval_id,
            status="rejected",
            decision_reason=reason or "Rejected by operator",
            decided_at=now_iso,
            expected_status="pending",
        )
        if updated is None:
            latest = self.db.get_approval(approval_id)
            if latest and latest.status == "rejected":
                return latest
            raise InvalidStateTransitionError(f"Approval '{approval_id}' was concurrently modified.")

        handle = self._active_tasks.get(task_id)
        if handle is not None and handle.pending_approval and handle.pending_approval.approval_id == approval_id:
            handle.approval_event.set()

        return updated

    def cancel_approval(
        self,
        task_id: str,
        approval_id: str,
        reason: str | None = None,
    ) -> ApprovalRequest:
        """Cancel a pending security approval request."""
        task = self.get_task(task_id)
        if task.status in ("completed", "partial", "cancelled", "failed", "blocked") or task.current_state in (
            "COMPLETED",
            "PARTIAL",
            "CANCELLED",
            "FAILED",
            "BLOCKED",
        ):
            raise InvalidStateTransitionError(
                f"Cannot cancel approval for task '{task_id}' in terminal state '{task.current_state}'."
            )

        appr = self.db.get_approval(approval_id)
        if appr is None or appr.task_id != task_id:
            raise ApprovalNotFoundError(f"Approval '{approval_id}' was not found for task '{task_id}'.")

        if appr.status == "cancelled":
            return appr
        if appr.status in ("consumed", "approved"):
            raise InvalidStateTransitionError(f"Approval '{approval_id}' is already {appr.status} and cannot be cancelled.")

        now_iso = datetime.now(timezone.utc).isoformat()
        updated = self.db.update_approval_status(
            approval_id=approval_id,
            status="cancelled",
            decision_reason=reason or "Cancelled by operator",
            decided_at=now_iso,
            expected_status="pending",
        )
        if updated is None:
            latest = self.db.get_approval(approval_id)
            if latest and latest.status == "cancelled":
                return latest
            raise InvalidStateTransitionError(f"Approval '{approval_id}' was concurrently modified.")

        handle = self._active_tasks.get(task_id)
        if handle is not None and handle.pending_approval and handle.pending_approval.approval_id == approval_id:
            handle.approval_event.set()

        return updated

    def get_task_telemetry(self, task_id: str) -> dict[str, Any]:
        """Return token usage, estimated cost, and phase latencies for a task."""
        handle = self._active_tasks.get(task_id)
        if handle is not None:
            return handle.cost_ledger.to_dict()
        cached = self._telemetry_history.get(task_id)
        if cached is not None:
            return cached
        # Ensure task exists before returning empty ledger
        self.get_task(task_id)
        return TaskCostLedger(
            task_id=task_id,
            max_cost_usd=settings.agent_max_task_cost_usd,
        ).to_dict()

    def get_task(self, task_id: str) -> TaskResponse:
        """Retrieve the current status and metrics of a task."""
        # Prefer live memory handle if active
        handle = self._active_tasks.get(task_id)
        if handle is not None:
            status_map = {
                AgentState.COMPLETED: "completed",
                AgentState.PARTIAL: "partial",
                AgentState.FAILED: "failed",
                AgentState.BLOCKED: "blocked",
                AgentState.CANCELLED: "cancelled",
            }
            status = status_map.get(handle.state_machine.current_state, "active")
            return TaskResponse(
                task_id=handle.task_id,
                objective=handle.objective,
                status=status,
                current_state=handle.state_machine.current_state.value,
                progress=handle.progress,
                created_at=handle.started_at,
                updated_at=datetime.now(timezone.utc),
                completed_at=datetime.now(timezone.utc) if handle.state_machine.is_terminal else None,
                plan=handle.plan,
            )

        task = self.db.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"Task '{task_id}' was not found.")
        return task

    def get_task_events(
        self,
        task_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> TaskEventsResponse:
        """Return paginated execution events for a task."""
        # Verify task exists
        self.get_task(task_id)
        events, total = self.db.get_events(task_id, limit=limit, offset=offset)
        return TaskEventsResponse(
            task_id=task_id,
            events=events,
            total=total,
            limit=limit,
            offset=offset,
        )

    def list_tasks(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> TaskListResponse:
        """Return paginated list of all persisted tasks."""
        tasks, total = self.db.list_tasks(limit=limit, offset=offset)
        return TaskListResponse(
            tasks=tasks,
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_task_sources(self, task_id: str) -> list[SourceRecord]:
        """Retrieve all sources visited and canonicalized for a specific task."""
        self.get_task(task_id)
        return self.research_db.get_sources(task_id)

    def get_task_findings(self, task_id: str) -> list[ResearchFinding]:
        """Retrieve all extracted research findings for a specific task."""
        self.get_task(task_id)
        return self.research_db.get_findings(task_id)

    def get_task_verification(self, task_id: str) -> VerificationSummaryResponse:
        """Retrieve verification results and contradictions for a task."""
        self.get_task(task_id)
        verifications = self.research_db.get_verification_results(task_id)
        contradictions = self.research_db.get_contradictions(task_id)

        verified_count = sum(1 for v in verifications if v.passed)
        rejected_count = sum(1 for v in verifications if not v.passed)
        contradiction_count = len(contradictions)

        return VerificationSummaryResponse(
            task_id=task_id,
            total_verifications=len(verifications),
            verified_count=verified_count,
            rejected_count=rejected_count,
            contradiction_count=contradiction_count,
            verifications=verifications,
            contradictions=contradictions,
        )

    def get_task_report(self, task_id: str) -> ResearchReport | None:
        """Retrieve the synthesized research report for a task."""
        self.get_task(task_id)
        return self.research_db.get_report(task_id)

    def export_task_trace(self, task_id: str, write_to_disk: bool = True) -> ExecutionTrace:
        """Export comprehensive, secret-redacted execution trace for a task."""
        task = self.get_task(task_id)
        events_resp = self.get_task_events(task_id, limit=500, offset=0)
        actions = self.db.get_actions(task_id)
        plan = self.db.get_plan(task_id)
        approvals = self.db.list_approvals(task_id)

        findings = [f.model_dump(mode="json") for f in self.research_db.get_findings(task_id)]
        missing = [m.model_dump(mode="json") for m in self.research_db.get_missing_data(task_id)]
        contradictions = [c.model_dump(mode="json") for c in self.research_db.get_contradictions(task_id)]
        sources = [s.model_dump(mode="json") for s in self.research_db.get_sources(task_id)]

        screenshots: list[str] = []
        for event in events_resp.events:
            if "screenshot_url" in event.data and event.data["screenshot_url"]:
                screenshots.append(str(event.data["screenshot_url"]))
            elif "screenshot_path" in event.data and event.data["screenshot_path"]:
                screenshots.append(str(event.data["screenshot_path"]))

        now = datetime.now(timezone.utc)
        completed_at = task.completed_at
        if completed_at:
            duration = max(0.0, (completed_at - task.created_at).total_seconds())
        else:
            duration = max(0.0, (now - task.created_at).total_seconds())

        trace = ExecutionTrace(
            task_id=task.task_id,
            objective=task.objective,
            status=task.status,
            current_state=task.current_state,
            created_at=task.created_at,
            completed_at=completed_at,
            duration_seconds=round(duration, 2),
            action_count=len(actions),
            plan=plan,
            events=events_resp.events,
            actions=actions,
            findings=findings,
            missing_data=missing,
            contradictions=contradictions,
            sources=sources,
            screenshots=list(dict.fromkeys(screenshots)),
            approvals=approvals,
            redaction_verified=False,
            exported_at=now,
        )

        trace_dict = redact_secrets(trace.model_dump(mode="json"))
        trace_dict["redaction_verified"] = not contains_unredacted_secret(trace_dict)

        if write_to_disk:
            trace_path = settings.resolved_traces_dir / f"{task_id}.json"
            try:
                with open(trace_path, "w", encoding="utf-8") as f:
                    json.dump(trace_dict, f, indent=2, default=str)
                logger.info("Saved structured execution trace to %s", trace_path)
            except Exception as write_err:
                logger.warning("Failed to write trace to %s: %s", trace_path, write_err)

        return ExecutionTrace.model_validate(trace_dict)

    async def shutdown(self) -> None:
        """Gracefully cancel and clean up all active tasks on application shutdown."""
        async with self._lock:
            active_handles = list(self._active_tasks.values())

        for handle in active_handles:
            handle.kill_requested = True
            handle.cancelled = True
            handle.cancel_event.set()
            handle.approval_event.set()
            if handle.browser_session is not None:
                try:
                    await self.browser_session_manager.close_session(handle.browser_session.session_id)
                except Exception as err:
                    logger.warning("Error closing session on shutdown: %s", err)
                finally:
                    handle.browser_session = None
            if handle.asyncio_task and not handle.asyncio_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(handle.asyncio_task), timeout=2.0)
                except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                    handle.asyncio_task.cancel()
