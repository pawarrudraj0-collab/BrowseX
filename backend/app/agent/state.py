"""State machine for BrowseX autonomous research agent tasks."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from app.agent.exceptions import InvalidStateTransitionError


class AgentState(str, Enum):
    """Enumeration of all explicit agent task states."""

    IDLE = "IDLE"
    VALIDATING = "VALIDATING"
    PLANNING = "PLANNING"
    POLICY_CHECK = "POLICY_CHECK"
    EXECUTING = "EXECUTING"
    OBSERVING = "OBSERVING"
    VERIFYING = "VERIFYING"
    RECOVERING = "RECOVERING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    REPORTING = "REPORTING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


TERMINAL_STATES = frozenset(
    {
        AgentState.COMPLETED,
        AgentState.PARTIAL,
        AgentState.FAILED,
        AgentState.BLOCKED,
        AgentState.CANCELLED,
    }
)

VALID_TRANSITIONS: dict[AgentState, frozenset[AgentState]] = {
    AgentState.IDLE: frozenset({AgentState.VALIDATING}),
    AgentState.VALIDATING: frozenset({AgentState.PLANNING}),
    AgentState.PLANNING: frozenset({AgentState.POLICY_CHECK}),
    AgentState.POLICY_CHECK: frozenset(
        {
            AgentState.EXECUTING,
            AgentState.BLOCKED,
            AgentState.WAITING_APPROVAL,
            AgentState.REPORTING,
            AgentState.COMPLETED,
        }
    ),
    AgentState.EXECUTING: frozenset({AgentState.OBSERVING, AgentState.RECOVERING}),
    AgentState.OBSERVING: frozenset({AgentState.VERIFYING, AgentState.RECOVERING}),
    AgentState.VERIFYING: frozenset(
        {
            AgentState.POLICY_CHECK,
            AgentState.REPORTING,
            AgentState.COMPLETED,
            AgentState.RECOVERING,
        }
    ),
    AgentState.RECOVERING: frozenset(
        {
            AgentState.POLICY_CHECK,
            AgentState.EXECUTING,
            AgentState.BLOCKED,
        }
    ),
    AgentState.WAITING_APPROVAL: frozenset({AgentState.EXECUTING, AgentState.BLOCKED}),
    AgentState.REPORTING: frozenset({AgentState.COMPLETED, AgentState.PARTIAL}),
    AgentState.COMPLETED: frozenset(),
    AgentState.PARTIAL: frozenset(),
    AgentState.FAILED: frozenset(),
    AgentState.BLOCKED: frozenset(),
    AgentState.CANCELLED: frozenset(),
}


@dataclass(frozen=True)
class TransitionRecord:
    """Historical log entry for an executed state transition."""

    from_state: AgentState
    to_state: AgentState
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    reason: str = ""


class AgentStateMachine:
    """Strictly validates and tracks lifecycle state transitions for an agent task."""

    def __init__(self, initial_state: AgentState = AgentState.IDLE) -> None:
        self._current_state = initial_state
        self._history: list[TransitionRecord] = []

    @property
    def current_state(self) -> AgentState:
        """Return the current agent state."""
        return self._current_state

    @property
    def is_terminal(self) -> bool:
        """Return True if the current state is a terminal state."""
        return self._current_state in TERMINAL_STATES

    @property
    def history(self) -> list[TransitionRecord]:
        """Return a copy of the state transition history."""
        return list(self._history)

    def can_transition_to(self, target: AgentState) -> bool:
        """Check whether a transition to target is legally permissible."""
        if self.is_terminal:
            return False

        # Any active state may transition to CANCELLED or FAILED
        if target in (AgentState.CANCELLED, AgentState.FAILED):
            return True

        allowed = VALID_TRANSITIONS.get(self._current_state, frozenset())
        return target in allowed

    def transition(self, target: AgentState, reason: str = "") -> None:
        """Execute a state transition or raise InvalidStateTransitionError."""
        if not self.can_transition_to(target):
            raise InvalidStateTransitionError(
                f"Cannot transition from state '{self._current_state.value}' to '{target.value}'. "
                f"Is terminal: {self.is_terminal}. Reason: {reason or 'none'}."
            )

        record = TransitionRecord(
            from_state=self._current_state,
            to_state=target,
            reason=reason,
        )
        self._current_state = target
        self._history.append(record)
