"""API routes for autonomous research agent task control and observability."""

from typing import NoReturn

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.agent.exceptions import (
    ActionPolicyViolationError,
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
from app.agent.orchestrator import AgentOrchestrator
from app.agent.schemas import (
    ApprovalDecisionRequest,
    ApprovalResponse,
    ApprovalsListResponse,
    CreateTaskRequest,
    ExecutionTrace,
    KillTaskResponse,
    TaskEventsResponse,
    TaskListResponse,
    TaskResponse,
)
from app.research.schemas import (
    FindingsResponse,
    ResearchReportResponse,
    SourcesResponse,
    VerificationSummaryResponse,
)

router = APIRouter(prefix="/agent", tags=["agent"])


def _get_orchestrator(request: Request) -> AgentOrchestrator:
    orchestrator: AgentOrchestrator | None = getattr(request.app.state, "agent_orchestrator", None)
    if orchestrator is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent orchestrator is not initialized.",
        )
    return orchestrator


def _raise_http_error(exc: AgentOrchestrationError) -> NoReturn:
    if isinstance(exc, (TaskNotFoundError, ApprovalNotFoundError)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, TaskLimitExceededError):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    if isinstance(exc, (InvalidStateTransitionError, ApprovalTamperedError, TaskKilledError)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if isinstance(exc, (ActionPolicyViolationError, SecurityViolationError)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if isinstance(exc, ApprovalExpiredError):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.post(
    "/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create and start a new autonomous research task",
)
async def create_agent_task(
    payload: CreateTaskRequest,
    request: Request,
) -> TaskResponse:
    """Submit a research objective and start background autonomous execution."""
    orchestrator = _get_orchestrator(request)
    try:
        return await orchestrator.create_task(payload)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}",
    response_model=TaskResponse,
    summary="Get task status and progress",
)
async def get_agent_task(task_id: str, request: Request) -> TaskResponse:
    """Retrieve full status, metrics, and plan for a specific task."""
    orchestrator = _get_orchestrator(request)
    try:
        return orchestrator.get_task(task_id)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/events",
    response_model=TaskEventsResponse,
    summary="Get paginated execution events for a task",
)
async def get_agent_task_events(
    task_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> TaskEventsResponse:
    """Retrieve chronological execution timeline events for an agent task."""
    orchestrator = _get_orchestrator(request)
    try:
        return orchestrator.get_task_events(task_id, limit=limit, offset=offset)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.post(
    "/tasks/{task_id}/cancel",
    response_model=TaskResponse,
    summary="Cancel an active research task",
)
async def cancel_agent_task(task_id: str, request: Request) -> TaskResponse:
    """Safely stop execution and clean up browser resources for a task."""
    orchestrator = _get_orchestrator(request)
    try:
        return orchestrator.cancel_task(task_id)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.post(
    "/tasks/{task_id}/kill",
    response_model=TaskResponse,
    summary="Immediately terminate a task via backend kill switch",
)
async def kill_agent_task(task_id: str, request: Request) -> TaskResponse:
    """Immediately abort task execution, cancel pending approvals, close browser session, and terminate."""
    orchestrator = _get_orchestrator(request)
    try:
        return await orchestrator.kill_task(task_id)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/approvals",
    response_model=ApprovalsListResponse,
    summary="Get recent security approval requests across all tasks",
)
async def list_all_agent_approvals(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
) -> ApprovalsListResponse:
    """Retrieve all pending or recent security approval requests across all tasks."""
    orchestrator = _get_orchestrator(request)
    try:
        approvals = orchestrator.list_all_approvals(status=status_filter, limit=limit)
        return ApprovalsListResponse(task_id="", total=len(approvals), approvals=approvals)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/approvals",
    response_model=ApprovalsListResponse,
    summary="Get security approval requests for a task",
)
async def list_agent_task_approvals(task_id: str, request: Request) -> ApprovalsListResponse:
    """Retrieve all pending and historical security approval requests for a task."""
    orchestrator = _get_orchestrator(request)
    try:
        approvals = orchestrator.list_approvals(task_id)
        return ApprovalsListResponse(task_id=task_id, total=len(approvals), approvals=approvals)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.post(
    "/tasks/{task_id}/approvals/{approval_id}/approve",
    response_model=ApprovalResponse,
    summary="Approve a pending security action",
)
async def approve_agent_task_action(
    task_id: str,
    approval_id: str,
    request: Request,
    payload: ApprovalDecisionRequest | None = None,
) -> ApprovalResponse:
    """Grant operator authorization for a sensitive browser operation."""
    orchestrator = _get_orchestrator(request)
    try:
        reason = payload.reason if payload else None
        updated = orchestrator.approve_action(task_id, approval_id, reason=reason)
        return ApprovalResponse(approval=updated, message="Action approved successfully.")
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.post(
    "/tasks/{task_id}/approvals/{approval_id}/reject",
    response_model=ApprovalResponse,
    summary="Reject a pending security action",
)
async def reject_agent_task_action(
    task_id: str,
    approval_id: str,
    request: Request,
    payload: ApprovalDecisionRequest | None = None,
) -> ApprovalResponse:
    """Reject operator authorization for a sensitive browser operation."""
    orchestrator = _get_orchestrator(request)
    try:
        reason = payload.reason if payload else None
        updated = orchestrator.reject_action(task_id, approval_id, reason=reason)
        return ApprovalResponse(approval=updated, message="Action rejected by operator.")
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.post(
    "/tasks/{task_id}/approvals/{approval_id}/cancel",
    response_model=ApprovalResponse,
    summary="Cancel a pending approval request",
)
async def cancel_agent_task_approval(
    task_id: str,
    approval_id: str,
    request: Request,
    payload: ApprovalDecisionRequest | None = None,
) -> ApprovalResponse:
    """Cancel a pending approval request."""
    orchestrator = _get_orchestrator(request)
    try:
        reason = payload.reason if payload else None
        updated = orchestrator.cancel_approval(task_id, approval_id, reason=reason)
        return ApprovalResponse(approval=updated, message="Approval cancelled.")
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks",
    response_model=TaskListResponse,
    summary="List recent research tasks",
)
async def list_agent_tasks(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> TaskListResponse:
    """List historical and active research tasks."""
    orchestrator = _get_orchestrator(request)
    try:
        return orchestrator.list_tasks(limit=limit, offset=offset)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


# --- Phase 5 Research Endpoints ---


@router.get(
    "/tasks/{task_id}/sources",
    response_model=SourcesResponse,
    summary="Get canonical sources visited during research",
)
async def get_agent_task_sources(
    task_id: str,
    request: Request,
) -> SourcesResponse:
    """Retrieve all canonical sources visited and analyzed for a task."""
    orchestrator = _get_orchestrator(request)
    try:
        sources = orchestrator.get_task_sources(task_id)
        return SourcesResponse(task_id=task_id, total=len(sources), sources=sources)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/findings",
    response_model=FindingsResponse,
    summary="Get extracted research findings for a task",
)
async def get_agent_task_findings(
    task_id: str,
    request: Request,
) -> FindingsResponse:
    """Retrieve all structured research findings extracted for a task."""
    orchestrator = _get_orchestrator(request)
    try:
        findings = orchestrator.get_task_findings(task_id)
        return FindingsResponse(task_id=task_id, total=len(findings), findings=findings)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/verification",
    response_model=VerificationSummaryResponse,
    summary="Get verification results and contradictions for a task",
)
async def get_agent_task_verification(
    task_id: str,
    request: Request,
) -> VerificationSummaryResponse:
    """Retrieve deterministic verification audit checks and cross-source contradictions."""
    orchestrator = _get_orchestrator(request)
    try:
        return orchestrator.get_task_verification(task_id)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/report",
    response_model=ResearchReportResponse,
    summary="Get synthesized research comparison report",
)
async def get_agent_task_report(
    task_id: str,
    request: Request,
) -> ResearchReportResponse:
    """Retrieve the finalized comparison report backed by verified evidence."""
    orchestrator = _get_orchestrator(request)
    try:
        report = orchestrator.get_task_report(task_id)
        return ResearchReportResponse(task_id=task_id, report=report)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/trace",
    response_model=ExecutionTrace,
    summary="Get structured, secret-scrubbed execution trace for a task",
)
async def get_agent_task_trace(
    task_id: str,
    request: Request,
) -> ExecutionTrace:
    """Retrieve full audit trace including decisions, policy outcomes, observations, and evidence."""
    orchestrator = _get_orchestrator(request)
    try:
        return orchestrator.export_task_trace(task_id, write_to_disk=False)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/telemetry",
    summary="Get per-task token usage, estimated cost, and phase timings",
)
async def get_agent_task_telemetry(
    task_id: str,
    request: Request,
) -> dict[str, object]:
    """Return cost ledger and phase latencies for an active or completed task."""
    orchestrator = _get_orchestrator(request)
    try:
        return orchestrator.get_task_telemetry(task_id)
    except AgentOrchestrationError as exc:
        _raise_http_error(exc)
