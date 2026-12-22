"""Recovery strategies and error mitigation for agent browser actions."""

from app.agent.schemas import AgentAction


class RecoveryManager:
    """Tracks recovery attempts and proposes mitigation actions for transient failures."""

    def __init__(self, max_recovery_per_action: int = 2) -> None:
        self.max_recovery_per_action = max_recovery_per_action
        self._action_recovery_counts: dict[str, int] = {}

    def get_recovery_count(self, action_id: str) -> int:
        """Return how many recovery attempts have occurred for the action."""
        return self._action_recovery_counts.get(action_id, 0)

    def can_recover(self, action_id: str) -> bool:
        """Return True if the action has not exhausted its recovery attempts."""
        return self.get_recovery_count(action_id) < self.max_recovery_per_action

    def record_attempt(self, action_id: str) -> int:
        """Increment and return the recovery count for this action."""
        count = self._action_recovery_counts.get(action_id, 0) + 1
        self._action_recovery_counts[action_id] = count
        return count

    def _stable_key(self, action: AgentAction, task_id: str | None = None) -> str:
        """Build a stable retry key across loop iterations (independent of random action_id)."""
        if task_id is None:
            return action.action_id
        target = (action.target or "").strip()
        return f"{task_id}::{action.associated_research_step}::{action.action_type}::{target}"

    def evict_task(self, task_id: str) -> None:
        """Remove all tracked recovery counts for a finished task to prevent memory leaks."""
        prefix = f"{task_id}::"
        stale_keys = [k for k in self._action_recovery_counts if k.startswith(prefix)]
        for k in stale_keys:
            self._action_recovery_counts.pop(k, None)

    def suggest_recovery_action(
        self,
        failed_action: AgentAction,
        error_message: str,
        task_id: str | None = None,
    ) -> AgentAction | None:
        """Propose a safe fallback or mitigation action, or None if unrecoverable."""
        key = self._stable_key(failed_action, task_id=task_id)
        if not self.can_recover(key):
            return None

        self.record_attempt(key)

        if failed_action.action_type == "NAVIGATE":
            # If navigation timed out or had a transient glitch, wait for domcontentloaded
            return AgentAction(
                action_type="WAIT",
                parameters={"condition": "domcontentloaded", "timeout_ms": 3000},
                reason=f"Recovery from failed navigation: {error_message[:100]}",
                expected_outcome="Allow page DOM to settle before retrying observation.",
                associated_research_step=failed_action.associated_research_step,
            )

        if failed_action.action_type == "CLICK":
            # If click failed, refresh observation to get updated element tree
            return AgentAction(
                action_type="OBSERVE",
                reason=f"Recovery from failed click: {error_message[:100]}",
                expected_outcome="Re-observe page to obtain refreshed interactive element tree.",
                associated_research_step=failed_action.associated_research_step,
            )

        if failed_action.action_type == "WAIT":
            return AgentAction(
                action_type="OBSERVE",
                reason="Recovery from wait failure: proceeding to inspect current page state.",
                expected_outcome="Capture whatever page content is currently available.",
                associated_research_step=failed_action.associated_research_step,
            )

        return None
