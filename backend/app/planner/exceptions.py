"""Domain exceptions for the BrowseX planner and intelligence layer."""


class PlannerError(Exception):
    """Base exception for planner operations."""


class PlannerConfigurationError(PlannerError):
    """Raised when the Gemini API key or client is missing or unconfigured."""


class PlannerAuthenticationError(PlannerError):
    """Raised when the Gemini API key is rejected or unauthorized."""


class PlannerRateLimitError(PlannerError):
    """Raised when Gemini quota or rate limits are exceeded."""


class PlannerModelUnavailableError(PlannerError):
    """Raised when the requested Gemini model is unavailable or not found."""


class PlannerTimeoutError(PlannerError):
    """Raised when the Gemini API call exceeds the configured timeout."""


class PlannerValidationError(PlannerError):
    """Raised when plan structure, constraints, or security checks fail."""


class PlannerGenerationError(PlannerError):
    """Raised when Gemini returns an empty or unparseable response."""
