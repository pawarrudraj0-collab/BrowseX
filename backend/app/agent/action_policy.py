"""Action policy and safety boundary for autonomous browser actions."""

from dataclasses import dataclass
from datetime import datetime, timezone
import re

from app.agent.schemas import AgentAction
from app.browser import url_policy
from app.browser.exceptions import InvalidUrlError, UnsafeDestinationError
from app.browser.schemas import PageObservation

_SENSITIVE_TEXT_PATTERNS = [
    re.compile(r"\b(password|passphrase|secret|credential|token)\b", re.IGNORECASE),
    re.compile(r"\b(checkout|purchase|buy\s*now|pay\s*now|credit\s*card)\b", re.IGNORECASE),
    re.compile(r"\b(delete\s*account|terminate|cancel\s*subscription)\b", re.IGNORECASE),
]

_APPROVAL_GATED_AUTH_PATTERNS = [
    re.compile(r"\b(sign\s*in|log\s*in|login|signin|auth)\b", re.IGNORECASE),
]

_ALLOWED_WAIT_CONDITIONS = frozenset({"domcontentloaded", "load", "networkidle"})


@dataclass
class PolicyContext:
    """Contextual metrics evaluated by ActionPolicy before permitting execution."""

    task_id: str
    executed_actions: int
    max_actions: int
    started_at: datetime
    max_duration_seconds: int
    current_observation: PageObservation | None = None
    approved_operation_hash: str | None = None


@dataclass
class ActionPolicyDecision:
    """Result of policy evaluation."""

    allowed: bool
    reason: str | None = None


class ActionPolicy:
    """Strict gatekeeper verifying that proposed actions comply with BrowseX safety rules."""

    async def async_evaluate(self, action: AgentAction, context: PolicyContext) -> ActionPolicyDecision:
        """Async variant of evaluate() that validates NAVIGATE destinations off the event loop."""
        if action.action_type == "NAVIGATE" and action.target and action.target.strip():
            # Enforce budget/time checks first before DNS lookup
            if context.executed_actions >= context.max_actions:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Action budget exceeded: task reached limit of {context.max_actions} actions.",
                )
            now = datetime.now(timezone.utc)
            elapsed = (now - context.started_at).total_seconds()
            if elapsed > context.max_duration_seconds:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Task duration limit exceeded: {elapsed:.1f}s > {context.max_duration_seconds}s.",
                )
            try:
                await url_policy.async_validate_navigation_url(action.target)
            except (InvalidUrlError, UnsafeDestinationError) as exc:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Navigation destination rejected by URL policy: {exc}",
                )
            return ActionPolicyDecision(allowed=True)
        return self.evaluate(action, context)

    def evaluate(self, action: AgentAction, context: PolicyContext) -> ActionPolicyDecision:
        """Evaluate an action against resource limits, destination safety, and interaction rules."""
        # 1. Action budget enforcement
        if context.executed_actions >= context.max_actions:
            return ActionPolicyDecision(
                allowed=False,
                reason=f"Action budget exceeded: task reached limit of {context.max_actions} actions.",
            )

        # 2. Time limit enforcement
        now = datetime.now(timezone.utc)
        elapsed = (now - context.started_at).total_seconds()
        if elapsed > context.max_duration_seconds:
            return ActionPolicyDecision(
                allowed=False,
                reason=f"Task duration limit exceeded: {elapsed:.1f}s > {context.max_duration_seconds}s.",
            )

        # 3. Action type validation
        if action.action_type not in ("NAVIGATE", "CLICK", "WAIT", "OBSERVE", "SCREENSHOT", "FINISH"):
            return ActionPolicyDecision(
                allowed=False,
                reason=f"Unsupported action type: '{action.action_type}'.",
            )

        # 4. Action-specific validation
        if action.action_type == "NAVIGATE":
            if not action.target or not action.target.strip():
                return ActionPolicyDecision(
                    allowed=False,
                    reason="NAVIGATE action must include a target URL.",
                )
            try:
                url_policy.validate_navigation_url(action.target)
            except (InvalidUrlError, UnsafeDestinationError) as exc:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Navigation destination rejected by URL policy: {exc}",
                )

        elif action.action_type == "CLICK":
            if not action.target or not action.target.strip():
                return ActionPolicyDecision(
                    allowed=False,
                    reason="CLICK action must specify a target element_id.",
                )

            obs = context.current_observation
            if obs is None:
                return ActionPolicyDecision(
                    allowed=False,
                    reason="Cannot execute CLICK without an active page observation.",
                )

            matching_elem = next(
                (el for el in obs.interactive_elements if el.element_id == action.target),
                None,
            )
            if matching_elem is None:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Target element '{action.target}' is not among current observed interactive elements.",
                )

            if matching_elem.disabled:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Target element '{action.target}' is disabled.",
                )

            # Credential or sensitive interaction rejection
            if matching_elem.input_type in ("password", "hidden"):
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Interaction with '{matching_elem.input_type}' input element is strictly prohibited.",
                )

            searchable_text = " ".join(
                filter(None, [matching_elem.text, matching_elem.label, matching_elem.role])
            )
            for pattern in _SENSITIVE_TEXT_PATTERNS:
                if pattern.search(searchable_text):
                    return ActionPolicyDecision(
                        allowed=False,
                        reason=f"Interaction with sensitive element '{action.target}' is prohibited (matched '{pattern.pattern}').",
                    )

            for pattern in _APPROVAL_GATED_AUTH_PATTERNS:
                if pattern.search(searchable_text):
                    from app.agent.permissions import compute_operation_hash

                    expected_hash = compute_operation_hash(
                        action.action_type,
                        action.target,
                        action.parameters,
                    )
                    if context.approved_operation_hash != expected_hash:
                        return ActionPolicyDecision(
                            allowed=False,
                            reason=(
                                f"Authentication interaction with '{action.target}' requires "
                                f"explicit operator approval (matched '{pattern.pattern}')."
                            ),
                        )

        elif action.action_type == "WAIT":
            condition = action.parameters.get("condition", "domcontentloaded")
            if condition not in _ALLOWED_WAIT_CONDITIONS:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Invalid wait condition '{condition}'. Allowed: {sorted(_ALLOWED_WAIT_CONDITIONS)}.",
                )
            timeout = action.parameters.get("timeout_ms", 5000)
            if not isinstance(timeout, int) or timeout < 500 or timeout > 15000:
                return ActionPolicyDecision(
                    allowed=False,
                    reason=f"Wait timeout_ms must be an integer between 500 and 15000. Got: {timeout}.",
                )

        return ActionPolicyDecision(allowed=True)
