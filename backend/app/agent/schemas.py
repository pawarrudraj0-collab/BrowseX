"""Pydantic schemas for the BrowseX agent orchestration system."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.planner.schemas import ResearchPlan

AgentActionType = Literal["NAVIGATE", "CLICK", "WAIT", "OBSERVE", "SCREENSHOT", "FINISH"]

TaskEventType = Literal[
    "TASK_CREATED",
    "VALIDATION_STARTED",
    "PLAN_GENERATED",
    "BROWSER_SESSION_CREATED",
    "STATE_CHANGED",
    "ACTION_PROPOSED",
    "ACTION_REJECTED",
    "ACTION_STARTED",
    "ACTION_COMPLETED",
    "ACTION_FAILED",
    "RECOVERY_STARTED",
    "STEP_COMPLETED",
    "REPORT_GENERATED",
    "REPORT_GENERATION_FAILED",
    "COMPLETION_GATE_EVALUATED",
    "TASK_CANCELLED",
    "TASK_FAILED",
    "TASK_PARTIAL",
    "TASK_COMPLETED",
    "APPROVAL_REQUESTED",
    "APPROVAL_GRANTED",
    "APPROVAL_REJECTED",
    "APPROVAL_CANCELLED",
    "TASK_KILLED",
    "KILL_SWITCH_ACTIVATED",
    "SECURITY_ALERT",
    "PROVIDER_FALLBACK",
]


class ActionParameters(BaseModel):
    """Structured, strongly-typed parameters for browser actions."""

    condition: str | None = Field(
        default=None,
        description="Wait condition: 'domcontentloaded', 'load', or 'networkidle'.",
    )
    timeout_ms: int | None = Field(
        default=None,
        ge=500,
        le=15000,
        description="Optional timeout in milliseconds.",
    )
    full_page: bool | None = Field(
        default=None,
        description="For SCREENSHOT: whether to capture the full page.",
    )


class ActionProposal(BaseModel):
    """Proposal for the next browser action returned by decision logic."""

    action_type: AgentActionType = Field(description="Action to perform.")
    target: str | None = Field(
        default=None,
        description="Target destination (URL for NAVIGATE, element_id for CLICK, condition for WAIT).",
    )
    parameters: ActionParameters = Field(
        default_factory=ActionParameters,
        description="Optional action parameters.",
    )
    reason: str = Field(description="Reasoning why this action was selected.")
    expected_outcome: str = Field(description="What this action expects to discover or change.")
    associated_research_step: str | None = Field(
        default=None,
        description="ID of the research step this action supports.",
    )


class AgentAction(BaseModel):
    """Fully validated, executable browser action."""

    action_id: str = Field(default_factory=lambda: f"act_{uuid4().hex[:10]}")
    action_type: AgentActionType
    target: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="")
    expected_outcome: str = Field(default="")
    associated_research_step: str | None = None


class ActionResult(BaseModel):
    """Execution outcome of a completed or failed agent action."""

    action_id: str
    action_type: AgentActionType
    status: Literal["success", "failed", "blocked"]
    outcome_summary: str
    observed_url: str | None = None
    observed_title: str | None = None
    error: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TaskEvent(BaseModel):
    """Structured, observable event recording a milestone in task execution."""

    event_id: str = Field(default_factory=lambda: f"evt_{uuid4().hex[:12]}")
    task_id: str
    event_type: TaskEventType
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    data: dict[str, Any] = Field(default_factory=dict)


class ResearchProgress(BaseModel):
    """Execution metrics and progress tracking for an active research task."""

    total_steps: int = 0
    completed_steps: int = 0
    pending_steps: int = 0
    failed_steps: int = 0
    current_step_id: str | None = None
    visited_urls: list[str] = Field(default_factory=list)
    executed_actions: int = 0
    recovery_count: int = 0


class CreateTaskRequest(BaseModel):
    """User request to initiate an autonomous research mission."""

    objective: str = Field(
        min_length=3,
        max_length=2000,
        description="Natural language research objective.",
    )
    preferred_source_count: int | None = Field(
        default=None,
        ge=1,
        le=10,
        description="Optional preferred source count.",
    )
    comparison_criteria: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Optional list of comparison criteria.",
    )
    provider: Literal["groq", "gemini"] | None = Field(
        default=None,
        description="Optional per-task LLM provider override (does not mutate global defaults).",
    )
    model: str | None = Field(
        default=None,
        max_length=120,
        description="Optional per-task LLM model override (does not mutate global defaults).",
    )


class TaskResponse(BaseModel):
    """Full status and progress description of an agent task."""

    task_id: str
    objective: str
    status: Literal["active", "completed", "partial", "failed", "cancelled", "blocked"]
    current_state: str
    progress: ResearchProgress
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    error_summary: str | None = None
    plan: ResearchPlan | None = None


class TaskEventsResponse(BaseModel):
    """Paginated collection of execution events for a task."""

    task_id: str
    events: list[TaskEvent]
    total: int
    limit: int
    offset: int


class TaskListResponse(BaseModel):
    """Paginated list of historical and active tasks."""

    tasks: list[TaskResponse]
    total: int
    limit: int
    offset: int


ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "cancelled", "consumed"]


class ApprovalRequest(BaseModel):
    """Structured security approval request for sensitive browser operations."""

    approval_id: str = Field(default_factory=lambda: f"appr_{uuid4().hex[:12]}")
    task_id: str
    action_type: AgentActionType
    requested_operation: dict[str, Any]
    target_domain: str | None = None
    explanation: str
    risk_level: Literal["low", "medium", "high", "critical"] = "medium"
    operation_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime
    status: ApprovalStatus = "pending"
    decided_at: datetime | None = None
    decision_reason: str | None = None


class ApprovalDecisionRequest(BaseModel):
    """User input when approving or rejecting a pending action."""

    reason: str | None = Field(default=None, max_length=500, description="Optional explanation for decision.")


class ApprovalResponse(BaseModel):
    """Result of deciding on an approval request."""

    approval: ApprovalRequest
    message: str


class ApprovalsListResponse(BaseModel):
    """List of security approval requests for a task."""

    task_id: str
    total: int
    approvals: list[ApprovalRequest]


class KillTaskResponse(BaseModel):
    """Response returned upon invoking the backend kill switch."""

    task_id: str
    status: str
    message: str
    killed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExecutionTrace(BaseModel):
    """Structured, exportable execution trace for an autonomous research mission."""

    task_id: str
    objective: str
    status: str
    current_state: str
    created_at: datetime
    completed_at: datetime | None = None
    duration_seconds: float = 0.0
    action_count: int = 0
    plan: ResearchPlan | None = None
    events: list[TaskEvent] = Field(default_factory=list)
    actions: list[AgentAction | dict[str, Any]] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    missing_data: list[dict[str, Any]] = Field(default_factory=list)
    contradictions: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    screenshots: list[str] = Field(default_factory=list)
    approvals: list[ApprovalRequest] = Field(default_factory=list)
    redaction_verified: bool = True
    exported_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

