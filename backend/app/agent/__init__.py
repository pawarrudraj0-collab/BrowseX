"""BrowseX Autonomous Agent package."""

from app.agent.action_policy import ActionPolicy, ActionPolicyDecision, PolicyContext
from app.agent.decision import AgentDecisionEngine
from app.agent.exceptions import (
    ActionExecutionError,
    ActionPolicyViolationError,
    AgentOrchestrationError,
    InvalidStateTransitionError,
    RecoveryExhaustedError,
    TaskCancelledError,
    TaskLimitExceededError,
    TaskNotFoundError,
)
from app.agent.orchestrator import AgentOrchestrator
from app.agent.persistence import TaskDatabase
from app.agent.recovery import RecoveryManager
from app.agent.schemas import (
    ActionProposal,
    AgentAction,
    AgentActionType,
    ActionResult,
    CreateTaskRequest,
    ResearchProgress,
    TaskEvent,
    TaskEventsResponse,
    TaskEventType,
    TaskListResponse,
    TaskResponse,
)
from app.agent.state import AgentState, AgentStateMachine, TransitionRecord

__all__ = [
    "ActionExecutionError",
    "ActionPolicy",
    "ActionPolicyDecision",
    "ActionPolicyViolationError",
    "ActionProposal",
    "AgentAction",
    "AgentActionType",
    "AgentDecisionEngine",
    "AgentOrchestrationError",
    "AgentOrchestrator",
    "AgentState",
    "AgentStateMachine",
    "ActionResult",
    "CreateTaskRequest",
    "InvalidStateTransitionError",
    "PolicyContext",
    "RecoveryExhaustedError",
    "RecoveryManager",
    "ResearchProgress",
    "TaskCancelledError",
    "TaskDatabase",
    "TaskEvent",
    "TaskEventsResponse",
    "TaskEventType",
    "TaskLimitExceededError",
    "TaskListResponse",
    "TaskNotFoundError",
    "TaskResponse",
    "TransitionRecord",
]
