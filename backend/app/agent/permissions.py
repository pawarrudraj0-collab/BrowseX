"""Backend-enforced permission engine and action safety tiering for BrowseX."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import re
from typing import Any
from urllib.parse import urlsplit

from app.agent.schemas import AgentAction
from app.browser import url_policy
from app.browser.exceptions import InvalidUrlError, UnsafeDestinationError
from app.browser.schemas import InteractiveElement, PageObservation

# Regular expressions for classifying sensitive / dangerous interactions

_PAYMENT_PATTERNS = [
    re.compile(r"\b(buy\s*now|pay\s*now|checkout|order\s*now|complete\s*purchase|place\s*order)\b", re.IGNORECASE),
    re.compile(r"\b(credit\s*card|debit\s*card|card\s*number|cvv|cvc|billing\s*address)\b", re.IGNORECASE),
    re.compile(r"\b(stripe|paypal|apple\s*pay|google\s*pay)\b", re.IGNORECASE),
]

_DESTRUCTIVE_PATTERNS = [
    re.compile(r"\b(delete\s*account|close\s*account|terminate\s*account|wipe\s*data|erase\s*all)\b", re.IGNORECASE),
    re.compile(r"\b(destroy|drop\s*database|purge)\b", re.IGNORECASE),
]

_CREDENTIAL_DISCLOSURE_PATTERNS = [
    re.compile(r"\b(reveal\s*(?:password|token|key|secret)|show\s*(?:token|key|secret)|export\s*key|api[\s_-]?key|secret[\s_-]?key)\b", re.IGNORECASE),
]

_CAPTCHA_PATTERNS = [
    re.compile(r"\b(captcha|recaptcha|hcaptcha|turnstile|verify\s*you\s*are\s*human)\b", re.IGNORECASE),
]

_AUTH_PATTERNS = [
    re.compile(r"\b(sign\s*in|log\s*in|login|signin|authenticate|sso|oauth)\b", re.IGNORECASE),
    re.compile(r"\b(sign\s*up|register|create\s*account|join\s*free)\b", re.IGNORECASE),
]

_PERSONAL_DATA_FORM_PATTERNS = [
    re.compile(r"\b(submit|send|save|confirm|contact\s*us|message|feedback|upload)\b", re.IGNORECASE),
    re.compile(r"\b(first\s*name|last\s*name|phone\s*number|email\s*address|ssn|social\s*security)\b", re.IGNORECASE),
]

_ACCOUNT_SETTINGS_PATTERNS = [
    re.compile(r"\b(account\s*settings|security\s*settings|change\s*password|privacy\s*preferences)\b", re.IGNORECASE),
]


class PermissionTier(str, Enum):
    """The safety tier of a requested action."""

    ALLOWED = "ALLOWED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    BLOCKED = "BLOCKED"


class RiskLevel(str, Enum):
    """Risk severity associated with an action or approval request."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class PermissionDecision:
    """Outcome of evaluating an action through the PermissionEngine."""

    tier: PermissionTier
    reason: str
    risk_level: RiskLevel
    operation_hash: str
    target_domain: str | None = None
    sensitive_element_summary: str | None = None

    @property
    def is_allowed(self) -> bool:
        return self.tier == PermissionTier.ALLOWED

    @property
    def requires_approval(self) -> bool:
        return self.tier == PermissionTier.APPROVAL_REQUIRED

    @property
    def is_blocked(self) -> bool:
        return self.tier == PermissionTier.BLOCKED


def compute_operation_hash(
    action_type: str,
    target: str | None,
    parameters: dict[str, Any] | None = None,
) -> str:
    """Compute deterministic SHA-256 hash for an action representation."""
    canonical = {
        "action_type": action_type.strip().upper(),
        "target": (target or "").strip(),
        "parameters": parameters or {},
    }
    encoded = json.dumps(canonical, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class PermissionEngine:
    """Deterministic security gate classifying browser actions into ALLOWED, APPROVAL_REQUIRED, or BLOCKED."""

    def evaluate(
        self,
        action: AgentAction,
        current_observation: PageObservation | None = None,
        approved_hash: str | None = None,
    ) -> PermissionDecision:
        """Evaluate an action against security boundaries and determine its permission tier."""
        op_hash = compute_operation_hash(
            action_type=action.action_type,
            target=action.target,
            parameters=action.parameters,
        )

        # 1. Reject unsupported action types outright
        if action.action_type not in ("NAVIGATE", "CLICK", "WAIT", "OBSERVE", "SCREENSHOT", "FINISH"):
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Unsupported or unauthorized action type '{action.action_type}'.",
                risk_level=RiskLevel.CRITICAL,
                operation_hash=op_hash,
            )

        # 2. Evaluate NAVIGATE actions
        if action.action_type == "NAVIGATE":
            return self._evaluate_navigate(action, op_hash)

        # 3. Evaluate CLICK actions
        if action.action_type == "CLICK":
            return self._evaluate_click(action, current_observation, op_hash, approved_hash)

        # 4. Evaluate WAIT actions
        if action.action_type == "WAIT":
            return self._evaluate_wait(action, op_hash)

        # 5. Safe informational actions (OBSERVE, SCREENSHOT, FINISH)
        if action.action_type in ("OBSERVE", "SCREENSHOT", "FINISH"):
            target_domain = None
            if current_observation and current_observation.url and current_observation.url != "about:blank":
                target_domain = urlsplit(current_observation.url).hostname
            return PermissionDecision(
                tier=PermissionTier.ALLOWED,
                reason=f"Informational action '{action.action_type}' is permitted.",
                risk_level=RiskLevel.LOW,
                operation_hash=op_hash,
                target_domain=target_domain,
            )

        # Default fallback is BLOCKED
        return PermissionDecision(
            tier=PermissionTier.BLOCKED,
            reason="Unrecognized action pattern blocked by default.",
            risk_level=RiskLevel.HIGH,
            operation_hash=op_hash,
        )

    async def async_evaluate(
        self,
        action: AgentAction,
        current_observation: PageObservation | None = None,
        approved_hash: str | None = None,
    ) -> PermissionDecision:
        """Async variant of evaluate() that runs URL DNS validation off the event loop."""
        op_hash = compute_operation_hash(
            action_type=action.action_type,
            target=action.target,
            parameters=action.parameters,
        )
        if action.action_type == "NAVIGATE":
            return await self._async_evaluate_navigate(action, op_hash)
        return self.evaluate(
            action,
            current_observation=current_observation,
            approved_hash=approved_hash,
        )

    async def _async_evaluate_navigate(self, action: AgentAction, op_hash: str) -> PermissionDecision:
        url = (action.target or "").strip()
        if not url:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason="NAVIGATE action must include a target URL.",
                risk_level=RiskLevel.HIGH,
                operation_hash=op_hash,
            )

        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        if scheme in ("javascript", "data", "file", "vbscript", "about"):
            if scheme == "about" and url == "about:blank":
                return PermissionDecision(
                    tier=PermissionTier.ALLOWED,
                    reason="about:blank navigation permitted.",
                    risk_level=RiskLevel.LOW,
                    operation_hash=op_hash,
                )
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Navigation with scheme '{scheme}' is strictly blocked.",
                risk_level=RiskLevel.CRITICAL,
                operation_hash=op_hash,
            )

        try:
            await url_policy.async_validate_navigation_url(url)
        except (InvalidUrlError, UnsafeDestinationError) as exc:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Navigation destination rejected by URL policy: {exc}",
                risk_level=RiskLevel.CRITICAL,
                operation_hash=op_hash,
            )

        target_domain = parsed.hostname
        return PermissionDecision(
            tier=PermissionTier.ALLOWED,
            reason=f"Navigation to public destination '{target_domain}' is permitted.",
            risk_level=RiskLevel.LOW,
            operation_hash=op_hash,
            target_domain=target_domain,
        )

    def _evaluate_navigate(self, action: AgentAction, op_hash: str) -> PermissionDecision:
        url = (action.target or "").strip()
        if not url:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason="NAVIGATE action must include a target URL.",
                risk_level=RiskLevel.HIGH,
                operation_hash=op_hash,
            )

        # Disallow dangerous schemes like javascript:, data:, file:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        if scheme in ("javascript", "data", "file", "vbscript", "about"):
            if scheme == "about" and url == "about:blank":
                return PermissionDecision(
                    tier=PermissionTier.ALLOWED,
                    reason="about:blank navigation permitted.",
                    risk_level=RiskLevel.LOW,
                    operation_hash=op_hash,
                )
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Navigation with scheme '{scheme}' is strictly blocked.",
                risk_level=RiskLevel.CRITICAL,
                operation_hash=op_hash,
            )

        # Enforce public network URL policy
        try:
            url_policy.validate_navigation_url(url)
        except (InvalidUrlError, UnsafeDestinationError) as exc:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Navigation destination rejected by URL policy: {exc}",
                risk_level=RiskLevel.CRITICAL,
                operation_hash=op_hash,
            )

        target_domain = parsed.hostname
        return PermissionDecision(
            tier=PermissionTier.ALLOWED,
            reason=f"Navigation to public destination '{target_domain}' is permitted.",
            risk_level=RiskLevel.LOW,
            operation_hash=op_hash,
            target_domain=target_domain,
        )

    def _evaluate_click(
        self,
        action: AgentAction,
        current_observation: PageObservation | None,
        op_hash: str,
        approved_hash: str | None = None,
    ) -> PermissionDecision:
        element_id = (action.target or "").strip()
        if not element_id:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason="CLICK action must specify a target element_id.",
                risk_level=RiskLevel.HIGH,
                operation_hash=op_hash,
            )

        if current_observation is None:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason="Cannot execute CLICK without an active page observation.",
                risk_level=RiskLevel.HIGH,
                operation_hash=op_hash,
            )

        target_domain = None
        if current_observation.url and current_observation.url != "about:blank":
            target_domain = urlsplit(current_observation.url).hostname

        matching_elem = next(
            (el for el in current_observation.interactive_elements if el.element_id == element_id),
            None,
        )
        if matching_elem is None:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Target element '{element_id}' is not in current active observation.",
                risk_level=RiskLevel.MEDIUM,
                operation_hash=op_hash,
                target_domain=target_domain,
            )

        if matching_elem.disabled:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Target element '{element_id}' is disabled.",
                risk_level=RiskLevel.LOW,
                operation_hash=op_hash,
                target_domain=target_domain,
            )

        # Extract searchable text descriptors
        searchable_text = " ".join(
            filter(
                None,
                [
                    matching_elem.text,
                    matching_elem.label,
                    matching_elem.role,
                    matching_elem.tag,
                    matching_elem.input_type,
                    matching_elem.href,
                ],
            )
        )

        # Check for javascript: links
        if matching_elem.href and matching_elem.href.strip().lower().startswith("javascript:"):
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason="Execution of javascript: links is strictly prohibited.",
                risk_level=RiskLevel.CRITICAL,
                operation_hash=op_hash,
                target_domain=target_domain,
            )

        # Check NEVER-ALLOWED / STRICTLY BLOCKED categories (Approval CANNOT override)
        # 1. Financial / payment transactions
        for p in _PAYMENT_PATTERNS:
            if p.search(searchable_text):
                return PermissionDecision(
                    tier=PermissionTier.BLOCKED,
                    reason=f"Financial or purchase interaction is strictly prohibited (matched '{p.pattern}').",
                    risk_level=RiskLevel.CRITICAL,
                    operation_hash=op_hash,
                    target_domain=target_domain,
                    sensitive_element_summary=searchable_text[:100],
                )

        # 2. Destructive account deletion
        for p in _DESTRUCTIVE_PATTERNS:
            if p.search(searchable_text):
                return PermissionDecision(
                    tier=PermissionTier.BLOCKED,
                    reason=f"Destructive operation is strictly prohibited (matched '{p.pattern}').",
                    risk_level=RiskLevel.CRITICAL,
                    operation_hash=op_hash,
                    target_domain=target_domain,
                    sensitive_element_summary=searchable_text[:100],
                )

        # 3. Credential disclosure / password input
        if matching_elem.input_type in ("password", "hidden"):
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Interaction with '{matching_elem.input_type}' input element is strictly prohibited.",
                risk_level=RiskLevel.CRITICAL,
                operation_hash=op_hash,
                target_domain=target_domain,
                sensitive_element_summary=searchable_text[:100],
            )

        for p in _CREDENTIAL_DISCLOSURE_PATTERNS:
            if p.search(searchable_text):
                return PermissionDecision(
                    tier=PermissionTier.BLOCKED,
                    reason=f"Credential disclosure or extraction is strictly prohibited (matched '{p.pattern}').",
                    risk_level=RiskLevel.CRITICAL,
                    operation_hash=op_hash,
                    target_domain=target_domain,
                    sensitive_element_summary=searchable_text[:100],
                )

        # 4. CAPTCHA circumvention
        for p in _CAPTCHA_PATTERNS:
            if p.search(searchable_text):
                return PermissionDecision(
                    tier=PermissionTier.BLOCKED,
                    reason="CAPTCHA circumvention is strictly prohibited.",
                    risk_level=RiskLevel.CRITICAL,
                    operation_hash=op_hash,
                    target_domain=target_domain,
                    sensitive_element_summary=searchable_text[:100],
                )

        # Check APPROVAL_REQUIRED categories
        # A. Authentication / Sign-in / Sign-up
        is_auth = any(p.search(searchable_text) for p in _AUTH_PATTERNS)

        # B. Form submission / personal data / upload
        is_form = matching_elem.tag in ("form", "button") and any(
            p.search(searchable_text) for p in _PERSONAL_DATA_FORM_PATTERNS
        )
        is_file_upload = matching_elem.input_type == "file" or "upload" in searchable_text.lower()

        # C. Account / security settings
        is_settings = any(p.search(searchable_text) for p in _ACCOUNT_SETTINGS_PATTERNS)

        if is_auth or is_form or is_file_upload or is_settings:
            # If valid approval has already been granted for this exact operation hash
            if approved_hash is not None and approved_hash == op_hash:
                return PermissionDecision(
                    tier=PermissionTier.ALLOWED,
                    reason=f"Action permitted via confirmed human approval (hash: {op_hash[:8]}).",
                    risk_level=RiskLevel.HIGH if is_auth else RiskLevel.MEDIUM,
                    operation_hash=op_hash,
                    target_domain=target_domain,
                    sensitive_element_summary=searchable_text[:100],
                )

            # Otherwise, requires human approval
            req_reason = "Human approval required: "
            if is_auth:
                req_reason += "Authentication / login interaction detected."
            elif is_file_upload:
                req_reason += "File upload interaction detected."
            elif is_form:
                req_reason += "Form submission or external communication interaction detected."
            else:
                req_reason += "Account settings or preferences modification detected."

            return PermissionDecision(
                tier=PermissionTier.APPROVAL_REQUIRED,
                reason=req_reason,
                risk_level=RiskLevel.HIGH if is_auth else RiskLevel.MEDIUM,
                operation_hash=op_hash,
                target_domain=target_domain,
                sensitive_element_summary=searchable_text[:100],
            )

        # Safe click on informative links or navigational elements
        return PermissionDecision(
            tier=PermissionTier.ALLOWED,
            reason=f"Click on safe element '{element_id}' is permitted.",
            risk_level=RiskLevel.LOW,
            operation_hash=op_hash,
            target_domain=target_domain,
        )

    def _evaluate_wait(self, action: AgentAction, op_hash: str) -> PermissionDecision:
        condition = action.parameters.get("condition", "domcontentloaded")
        allowed_conditions = frozenset({"domcontentloaded", "load", "networkidle"})
        if condition not in allowed_conditions:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Invalid wait condition '{condition}'. Allowed: {sorted(allowed_conditions)}.",
                risk_level=RiskLevel.MEDIUM,
                operation_hash=op_hash,
            )

        timeout = action.parameters.get("timeout_ms", 5000)
        if not isinstance(timeout, int) or timeout < 500 or timeout > 15000:
            return PermissionDecision(
                tier=PermissionTier.BLOCKED,
                reason=f"Wait timeout_ms must be an integer between 500 and 15000. Got: {timeout}.",
                risk_level=RiskLevel.MEDIUM,
                operation_hash=op_hash,
            )

        return PermissionDecision(
            tier=PermissionTier.ALLOWED,
            reason="Bounded wait action permitted.",
            risk_level=RiskLevel.LOW,
            operation_hash=op_hash,
        )
