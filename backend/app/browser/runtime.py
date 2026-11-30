import asyncio
import logging

from playwright.async_api import (
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    Page,
    Playwright,
    async_playwright,
)

from app.browser.exceptions import BrowserUnavailableError
from app.core.config import settings
from app.core.redaction import redact_secrets

logger = logging.getLogger(__name__)


class BrowserRuntime:
    """Manages Playwright lifecycle and Chromium browser instances with robust event-loop isolation."""

    def __init__(self) -> None:
        self._playwright: Playwright | None = None
        self._browsers: dict[bool, Browser] = {}
        self._lock: asyncio.Lock | None = None

    def _get_lock(self) -> asyncio.Lock:
        """Return an asyncio.Lock safely bound to the currently running event loop."""
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            if self._lock is None:
                self._lock = asyncio.Lock()
            return self._lock

        # If lock is unset or associated with a stale/closed loop, recreate it for the active loop
        lock_loop = getattr(self._lock, "_loop", None)
        if self._lock is None or (lock_loop is not None and lock_loop is not current_loop) or (lock_loop and lock_loop.is_closed()):
            self._lock = asyncio.Lock()
        return self._lock

    def _is_playwright_alive(self) -> bool:
        """Check if self._playwright is active, connected, and bound to the current running event loop."""
        if self._playwright is None:
            return False

        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            return False

        # Verify event loop alignment
        pw_loop = getattr(self._playwright, "_loop", None)
        if pw_loop is None or pw_loop is not current_loop or pw_loop.is_closed():
            return False

        # Verify underlying driver transport connection
        impl = getattr(self._playwright, "_impl_obj", None)
        conn = getattr(impl, "_connection", None)
        if conn is not None and getattr(conn, "_closed_error", None) is not None:
            return False

        return True

    @property
    def is_started(self) -> bool:
        """Return True if the Playwright driver is healthy and active."""
        return self._is_playwright_alive()

    async def start(self) -> None:
        """Initialize the Playwright driver if not already started or if stale."""
        async with self._get_lock():
            if not self._is_playwright_alive():
                # Clean up any stale or dead instance from a previous loop
                if self._playwright is not None:
                    logger.info("Resetting stale or disconnected Playwright instance...")
                    try:
                        await self._playwright.stop()
                    except Exception as stop_err:
                        logger.debug("Ignored exception during stale Playwright teardown: %s", stop_err)
                    self._playwright = None
                self._browsers.clear()

                try:
                    self._playwright = await async_playwright().start()
                    logger.debug("Playwright asynchronous runtime started successfully.")
                except Exception as exc:
                    err_type = type(exc).__name__
                    err_msg = redact_secrets(str(exc))
                    diagnostic = (
                        f"Failed to initialize Playwright runtime ({err_type}: {err_msg}). "
                        "Ensure Playwright and Chromium are installed (`playwright install chromium`)."
                    )
                    logger.exception(diagnostic)
                    raise BrowserUnavailableError(diagnostic) from exc

    async def _get_browser(self, headless: bool) -> Browser:
        """Return a running Chromium browser instance for the requested headless mode."""
        await self.start()
        async with self._get_lock():
            browser = self._browsers.get(headless)
            if browser is not None and browser.is_connected():
                return browser

            if not self._is_playwright_alive() or self._playwright is None:
                # If Playwright died between start() and acquisition, attempt re-initialization
                logger.warning("Playwright driver lost prior to Chromium launch. Re-initializing...")
                self._playwright = None
                self._browsers.clear()
                try:
                    self._playwright = await async_playwright().start()
                except Exception as exc:
                    err_type = type(exc).__name__
                    err_msg = redact_secrets(str(exc))
                    diagnostic = f"Failed to re-initialize Playwright runtime ({err_type}: {err_msg})."
                    logger.exception(diagnostic)
                    raise BrowserUnavailableError(diagnostic) from exc

            try:
                browser = await self._playwright.chromium.launch(
                    headless=headless,
                    args=[
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                        "--no-sandbox",
                        "--no-first-run",
                        "--no-default-browser-check",
                    ],
                )
            except Exception as exc:
                message = redact_secrets(str(exc))
                err_type = type(exc).__name__
                if "Executable doesn't exist" in message or "executable" in message.lower():
                    diagnostic = (
                        f"Playwright Chromium binary is missing ({err_type}: {message}). "
                        "Run `playwright install chromium` in the backend virtual environment."
                    )
                else:
                    diagnostic = f"Failed to launch Chromium ({err_type}: {message})"
                logger.exception(diagnostic)
                raise BrowserUnavailableError(diagnostic) from exc

            self._browsers[headless] = browser
            return browser

    async def create_context_and_page(
        self,
        *,
        headless: bool | None = None,
        navigation_timeout_ms: int | None = None,
        action_timeout_ms: int | None = None,
    ) -> tuple[BrowserContext, Page]:
        """Create an isolated BrowserContext and Page with bounded timeouts."""
        resolved_headless = settings.browser_headless if headless is None else headless
        nav_timeout = (
            settings.browser_navigation_timeout_ms
            if navigation_timeout_ms is None
            else navigation_timeout_ms
        )
        act_timeout = (
            settings.browser_action_timeout_ms
            if action_timeout_ms is None
            else action_timeout_ms
        )

        browser = await self._get_browser(resolved_headless)
        try:
            context = await browser.new_context(
                accept_downloads=False,
                ignore_https_errors=False,
            )
            context.set_default_navigation_timeout(nav_timeout)
            context.set_default_timeout(act_timeout)
            page = await context.new_page()
            return context, page
        except Exception as exc:
            err_type = type(exc).__name__
            err_msg = redact_secrets(str(exc))
            # If browser disconnected while creating context or page, drop it from cache
            if browser and not browser.is_connected():
                async with self._get_lock():
                    self._browsers.pop(resolved_headless, None)
            diagnostic = f"Failed to create browser context/page ({err_type}: {err_msg})"
            logger.exception(diagnostic)
            raise BrowserUnavailableError(diagnostic) from exc

    async def close_page(self, page: Page | None) -> None:
        """Safely close a Page if it is still open."""
        if page is None:
            return
        try:
            if not page.is_closed():
                await page.close()
        except Exception as exc:
            logger.warning("Failed to close browser page cleanly: %s", exc)

    async def close_context(self, context: BrowserContext | None) -> None:
        """Safely close a BrowserContext and its pages."""
        if context is None:
            return
        try:
            await context.close()
        except Exception as exc:
            logger.warning("Failed to close browser context cleanly: %s", exc)

    async def shutdown(self) -> None:
        """Close all managed Chromium browsers and stop Playwright."""
        async with self._get_lock():
            for headless_flag, browser in list(self._browsers.items()):
                try:
                    if browser.is_connected():
                        await browser.close()
                except Exception as exc:
                    logger.warning(
                        "Failed to close Chromium browser (headless=%s): %s",
                        headless_flag,
                        exc,
                    )
            self._browsers.clear()

            if self._playwright is not None:
                try:
                    await self._playwright.stop()
                except Exception as exc:
                    logger.warning("Failed to stop Playwright cleanly: %s", exc)
                finally:
                    self._playwright = None
