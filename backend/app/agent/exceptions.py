"""Domain exceptions for the BrowseX agent orchestration engine."""


class AgentOrchestrationError(Exception):
    """Base exception for agent orchestration errors."""


class InvalidStateTransitionError(AgentOrchestrationError):
    """Raised when an illegal state machine transition is attempted."""


class TaskNotFoundError(AgentOrchestrationError):
    """Raised when a requested task_id does not exist."""


class TaskLimitExceededError(AgentOrchestrationError):
    """Raised when a task exceeds its action budget, duration, or active concurrency limit."""


class ActionPolicyViolationError(AgentOrchestrationError):
    """Raised when an agent action is blocked by the safety policy."""


class TaskCancelledError(AgentOrchestrationError):
    """Raised when execution stops because the task was cancelled."""


class ActionExecutionError(AgentOrchestrationError):
    """Raised when a browser action fails during execution."""


class RecoveryExhaustedError(AgentOrchestrationError):
    """Raised when an action cannot be recovered after maximum retry attempts."""


class ApprovalNotFoundError(AgentOrchestrationError):
    """Raised when a requested approval_id does not exist."""


class ApprovalRequiredError(AgentOrchestrationError):
    """Raised when an action requires human approval before proceeding."""


class ApprovalExpiredError(AgentOrchestrationError):
    """Raised when an approval has expired."""


class ApprovalTamperedError(AgentOrchestrationError):
    """Raised when the proposed action does not match the approved operation hash."""


class TaskKilledError(AgentOrchestrationError):
    """Raised when execution stops because the kill switch was activated."""


class SecurityViolationError(AgentOrchestrationError):
    """Raised when an action violates immutable safety rules and is strictly blocked."""

