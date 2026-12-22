import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from urllib.parse import urljoin
from uuid import uuid4

from playwright.async_api import BrowserContext, Page, Response as PlaywrightResponse, Route

from app.browser import url_policy
from app.browser.exceptions import (
    InvalidUrlError,
    SessionClosedError,
    SessionNotFoundError,
    UnsafeDestinationError,
)
from app.browser.runtime import BrowserRuntime
from app.browser.schemas import SessionInfo
from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class BrowserSession:
    """Represents an isolated browser session bound to one context and page."""

    session_id: str
    context: BrowserContext
    page: Page
    headless: bool
    navigation_timeout_ms: int
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    closed: bool = False
    last_blocked_reason: str | None = None

    def is_alive(self) -> bool:
        """Return True if the session and its underlying page remain open."""
        if self.closed:
            return False
        try:
            return not self.page.is_closed()
        except Exception:
            return False

    async def to_info(self) -> SessionInfo:
        """Build a public SessionInfo snapshot without exposing sensitive state."""
        if not self.is_alive():
            return SessionInfo(
                session_id=self.session_id,
                status="closed",
                created_at=self.created_at,
                current_url=None,
                page_title=None,
                headless=self.headless,
            )

        current_url = self.page.url if self.page.url else None
        try:
            page_title = await self.page.title()
        except Exception:
            page_title = None

        return SessionInfo(
            session_id=self.session_id,
            status="active",
            created_at=self.created_at,
            current_url=current_url,
            page_title=page_title,
            headless=self.headless,
        )


class BrowserSessionManager:
    """Tracks and manages lifecycle of isolated browser sessions."""

    def __init__(self, runtime: BrowserRuntime) -> None:
        self._runtime = runtime
        self._sessions: dict[str, BrowserSession] = {}
        self._lock: asyncio.Lock | None = None

    def _get_lock(self) -> asyncio.Lock:
        """Return an asyncio.Lock safely bound to the currently running event loop."""
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            if self._lock is None:
                self._lock = asyncio.Lock()
            return self._lock

        lock_loop = getattr(self._lock, "_loop", None)
        if self._lock is None or (lock_loop is not None and lock_loop is not current_loop) or (lock_loop and lock_loop.is_closed()):
            self._lock = asyncio.Lock()
        return self._lock

    async def _enforce_request_policy(self, session: BrowserSession, route: Route) -> None:
        """Intercept outbound requests (including redirects) and block unsafe URLs."""
        request_url = route.request.url
        if request_url == "about:blank":
            await route.continue_()
            return

        try:
            await url_policy.async_validate_navigation_url(request_url)
        except (InvalidUrlError, UnsafeDestinationError) as exc:
            logger.warning("Blocked unsafe browser request to %s: %s", request_url, exc)
            session.last_blocked_reason = str(exc)
            await route.abort("blockedbyclient")
            return

        await route.continue_()

    async def _inspect_redirect_response(
        self, session: BrowserSession, response: PlaywrightResponse
    ) -> None:
        """Inspect HTTP 3xx redirect Location headers against the URL policy."""
        if not (300 <= response.status < 400):
            return
        location = response.headers.get("location")
        if not location:
            return
        target_url = urljoin(response.url, location)
        try:
            await url_policy.async_validate_navigation_url(target_url)
        except (InvalidUrlError, UnsafeDestinationError) as exc:
            logger.warning("Blocked unsafe redirect target %s: %s", target_url, exc)
            session.last_blocked_reason = str(exc)

    async def create_session(
        self,
        *,
        headless: bool | None = None,
        navigation_timeout_ms: int | None = None,
    ) -> BrowserSession:
        """Create and register a new isolated browser session."""
        resolved_headless = settings.browser_headless if headless is None else headless
        resolved_timeout = (
            settings.browser_navigation_timeout_ms
            if navigation_timeout_ms is None
            else navigation_timeout_ms
        )

        context, page = await self._runtime.create_context_and_page(
            headless=resolved_headless,
            navigation_timeout_ms=resolved_timeout,
        )

        session_id = uuid4().hex
        session = BrowserSession(
            session_id=session_id,
            context=context,
            page=page,
            headless=resolved_headless,
            navigation_timeout_ms=resolved_timeout,
        )

        try:
            await context.route(
                "**/*",
                lambda route: self._enforce_request_policy(session, route),
            )
            page.on(
                "response",
                lambda resp: self._inspect_redirect_response(session, resp),
            )
        except Exception:
            await self._runtime.close_context(context)
            raise

        async with self._get_lock():
            self._sessions[session_id] = session

        return session

    async def get_session(self, session_id: str) -> BrowserSession:
        """Retrieve an active session or raise SessionNotFoundError / SessionClosedError."""
        async with self._get_lock():
            session = self._sessions.get(session_id)

        if session is None:
            raise SessionNotFoundError(f"Browser session '{session_id}' was not found.")

        if not session.is_alive():
            raise SessionClosedError(
                f"Browser session '{session_id}' is closed or its page has crashed."
            )

        return session

    async def close_session(self, session_id: str) -> bool:
        """Close and remove a session. Raises SessionNotFoundError if unknown."""
        async with self._get_lock():
            session = self._sessions.pop(session_id, None)

        if session is None:
            raise SessionNotFoundError(f"Browser session '{session_id}' was not found.")

        session.closed = True
        try:
            await self._runtime.close_page(session.page)
        except Exception as exc:
            logger.debug("Ignored error closing page for session %s: %s", session_id, exc)
        try:
            await self._runtime.close_context(session.context)
        except Exception as exc:
            logger.debug("Ignored error closing context for session %s: %s", session_id, exc)
        return True

    async def close_all(self) -> None:
        """Close all active sessions and shut down the underlying browser runtime."""
        async with self._get_lock():
            sessions = list(self._sessions.values())
            self._sessions.clear()

        for session in sessions:
            session.closed = True
            try:
                await self._runtime.close_page(session.page)
            except Exception as exc:
                logger.debug("Ignored error closing page in close_all: %s", exc)
            try:
                await self._runtime.close_context(session.context)
            except Exception as exc:
                logger.debug("Ignored error closing context in close_all: %s", exc)

        await self._runtime.shutdown()
