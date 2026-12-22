"""Secret scrubber and redaction utilities for BrowseX."""

import re
from typing import Any

# Match Google API keys (standard 39-character keys and variants)
_GEMINI_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z\-_]{25,45}")

# Match Google AI Studio / OAuth AQ. tokens
_AQ_KEY_PATTERN = re.compile(r"AQ\.[A-Za-z0-9_-]{20,}")

# Match Groq API keys
_GROQ_KEY_PATTERN = re.compile(r"gsk_[0-9A-Za-z]{20,}")

# Match JWTs
_JWT_PATTERN = re.compile(
    r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+"
)

# Match Authorization headers / Bearer tokens
_BEARER_PATTERN = re.compile(
    r"(?i)\bBearer\s+([A-Za-z0-9\-_.~+/]+=*)",
)

# Match generic credentials in key-value patterns
_KEY_VALUE_SECRET_PATTERN = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|passwd|auth[_-]?token)\b\s*[:=]\s*['\"]?([A-Za-z0-9\-_.~+/]{6,})['\"]?"
)

# Match sensitive query parameters in URLs
_URL_SECRET_PATTERN = re.compile(
    r"(?i)([?&](?:api[_-]?key|key|token|auth|password|secret)=)([^&#\s]+)"
)

_SENSITIVE_KEY_NAMES = frozenset(
    {
        "password",
        "passphrase",
        "secret",
        "token",
        "api_key",
        "apikey",
        "auth_token",
        "access_token",
        "refresh_token",
        "private_key",
        "client_secret",
        "gemini_api_key",
    }
)


def redact_secrets(val: Any) -> Any:
    """Recursively scrub secrets, credentials, and API keys from any data structure."""
    if isinstance(val, str):
        text = val

        # Redact configured Gemini/Groq API keys if present
        try:
            from app.core.config import settings

            if settings.gemini_api_key and len(settings.gemini_api_key.strip()) >= 8:
                text = text.replace(settings.gemini_api_key.strip(), "[REDACTED]")
            if settings.groq_api_key and len(settings.groq_api_key.strip()) >= 8:
                text = text.replace(settings.groq_api_key.strip(), "[REDACTED]")
        except Exception:
            pass

        # Apply regex filters
        text = _GEMINI_KEY_PATTERN.sub("[REDACTED_API_KEY]", text)
        text = _AQ_KEY_PATTERN.sub("[REDACTED_API_KEY]", text)
        text = _GROQ_KEY_PATTERN.sub("[REDACTED_API_KEY]", text)
        text = _JWT_PATTERN.sub("[REDACTED_JWT]", text)
        text = _BEARER_PATTERN.sub("Bearer [REDACTED_TOKEN]", text)
        text = _URL_SECRET_PATTERN.sub(r"\1[REDACTED]", text)
        text = _KEY_VALUE_SECRET_PATTERN.sub(r"\1=[REDACTED]", text)
        return text

    if isinstance(val, dict):
        scrubbed = {}
        for k, v in val.items():
            k_lower = str(k).lower()
            if any(sens in k_lower for sens in _SENSITIVE_KEY_NAMES):
                scrubbed[k] = "[REDACTED]"
            else:
                scrubbed[k] = redact_secrets(v)
        return scrubbed

    if isinstance(val, list):
        return [redact_secrets(item) for item in val]

    if isinstance(val, tuple):
        return tuple(redact_secrets(item) for item in val)

    return val


def contains_unredacted_secret(val: Any) -> bool:
    """Return True if any known secret pattern or configured API key remains unredacted."""
    if isinstance(val, str):
        if val in ("[REDACTED]", "[REDACTED_API_KEY]", "[REDACTED_JWT]", "Bearer [REDACTED_TOKEN]"):
            return False
        try:
            from app.core.config import settings

            if settings.gemini_api_key and len(settings.gemini_api_key.strip()) >= 8:
                if settings.gemini_api_key.strip() in val:
                    return True
            if settings.groq_api_key and len(settings.groq_api_key.strip()) >= 8:
                if settings.groq_api_key.strip() in val:
                    return True
        except Exception:
            pass

        if (
            _GEMINI_KEY_PATTERN.search(val)
            or _AQ_KEY_PATTERN.search(val)
            or _GROQ_KEY_PATTERN.search(val)
            or _JWT_PATTERN.search(val)
            or any(
                m.group(1) != "[REDACTED_TOKEN]"
                for m in _BEARER_PATTERN.finditer(val)
            )
            or any(
                m.group(2) != "[REDACTED]"
                for m in _URL_SECRET_PATTERN.finditer(val)
            )
            or any(
                m.group(2) != "[REDACTED]"
                for m in _KEY_VALUE_SECRET_PATTERN.finditer(val)
            )
        ):
            return True
        return False

    if isinstance(val, dict):
        return any(contains_unredacted_secret(v) for v in val.values())

    if isinstance(val, (list, tuple)):
        return any(contains_unredacted_secret(item) for item in val)

    return False
