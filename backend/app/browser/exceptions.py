"""Domain exceptions for the BrowseX browser automation engine."""


class BrowserError(Exception):
    """Base exception for browser automation failures."""


class BrowserUnavailableError(BrowserError):
    """Raised when Playwright or the Chromium binary cannot be started."""


class SessionNotFoundError(BrowserError):
    """Raised when a requested browser session ID does not exist."""


class SessionClosedError(BrowserError):
    """Raised when attempting to use a session whose browser or page is closed."""


class InvalidUrlError(BrowserError):
    """Raised when a URL is malformed or uses an unsupported scheme."""


class UnsafeDestinationError(BrowserError):
    """Raised when a URL resolves to a blocked or non-public network address."""


class BrowserTimeoutError(BrowserError):
    """Raised when a browser navigation or operation exceeds its timeout."""


class BrowserOperationError(BrowserError):
    """Raised when a browser action or observation fails unexpectedly."""
