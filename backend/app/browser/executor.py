from datetime import datetime, timezone
import asyncio
import re
from uuid import uuid4

from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

from app.browser import url_policy
from app.browser.exceptions import (
    BrowserOperationError,
    BrowserTimeoutError,
    SessionClosedError,
    UnsafeDestinationError,
)
from app.browser.observer import PageObserver
from app.browser.schemas import (
    ClickRequest,
    ClickResponse,
    NavigateRequest,
    NavigateResponse,
    PageObservation,
    ScreenshotRequest,
    ScreenshotResponse,
    WaitRequest,
    WaitResponse,
)
from app.browser.session import BrowserSession
from app.core.config import settings


class BrowserExecutor:
    """Executes the restricted set of safe browser actions."""

    def __init__(self, observer: PageObserver | None = None) -> None:
        self._observer = observer or PageObserver()

    async def navigate(
        self,
        session: BrowserSession,
        request: NavigateRequest,
    ) -> NavigateResponse:
        """Navigate a session page to a validated HTTP/HTTPS URL with bounded timeout."""
        if not session.is_alive():
            raise SessionClosedError(
                f"Browser session '{session.session_id}' is closed or its page has crashed."
            )

        validated_url = await url_policy.async_validate_navigation_url(request.url)
        timeout_ms = request.timeout_ms or session.navigation_timeout_ms
        session.last_blocked_reason = None

        try:
            response = await session.page.goto(
                validated_url,
                wait_until=request.wait_until,
                timeout=timeout_ms,
            )
        except PlaywrightTimeoutError as exc:
            raise BrowserTimeoutError(
                f"Navigation to '{validated_url}' timed out after {timeout_ms} ms."
            ) from exc
        except PlaywrightError as exc:
            await asyncio.sleep(0)
            if session.last_blocked_reason is not None:
                reason = session.last_blocked_reason
                session.last_blocked_reason = None
                raise UnsafeDestinationError(reason) from exc
            message = str(exc)
            if "ERR_BLOCKED_BY_CLIENT" in message:
                raise UnsafeDestinationError(
                    "Navigation or redirect was blocked by the browser URL safety policy."
                ) from exc
            raise BrowserOperationError(f"Navigation failed: {message}") from exc

        # Brief 300ms settle wait after domcontentloaded for dynamic hydration
        await asyncio.sleep(0.3)

        http_status: int | None = None
        if response is not None:
            http_status = response.status
            content_length_raw = response.headers.get("content-length")
            if content_length_raw and content_length_raw.isdigit():
                if int(content_length_raw) > settings.browser_max_response_bytes:
                    raise BrowserOperationError(
                        f"Response size ({content_length_raw} bytes) exceeds maximum allowed limit."
                    )

        final_url = session.page.url
        if final_url and final_url != "about:blank":
            await url_policy.async_validate_navigation_url(final_url)

        try:
            title = await session.page.title()
        except PlaywrightError:
            title = None

        return NavigateResponse(
            session_id=session.session_id,
            requested_url=validated_url,
            final_url=final_url,
            title=title,
            http_status=http_status,
        )

    async def observe(self, session: BrowserSession) -> PageObservation:
        """Return structured page observation for the session."""
        return await self._observer.observe(session)

    async def capture_screenshot(
        self,
        session: BrowserSession,
        request: ScreenshotRequest,
    ) -> ScreenshotResponse:
        """Capture a PNG screenshot of the current page into the configured directory."""
        if not session.is_alive():
            raise SessionClosedError(
                f"Browser session '{session.session_id}' is closed or its page has crashed."
            )

        screenshot_dir = settings.resolved_screenshot_dir
        screenshot_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{session.session_id}_{uuid4().hex[:12]}.png"
        target_path = screenshot_dir / filename

        try:
            await session.page.screenshot(
                path=str(target_path),
                full_page=request.full_page,
                type="png",
                timeout=settings.browser_action_timeout_ms,
            )
        except PlaywrightTimeoutError as exc:
            raise BrowserTimeoutError("Screenshot capture timed out.") from exc
        except PlaywrightError as exc:
            raise BrowserOperationError(f"Failed to capture screenshot: {exc}") from exc

        if not target_path.exists():
            raise BrowserOperationError("Screenshot file was not created.")

        return ScreenshotResponse(
            session_id=session.session_id,
            filename=filename,
            relative_path=f"screenshots/{filename}",
            size_bytes=target_path.stat().st_size,
            captured_at=datetime.now(timezone.utc),
        )

    async def click(
        self,
        session: BrowserSession,
        request: ClickRequest,
    ) -> ClickResponse:
        """Click an observed element identified by element_id (e.g. 'el_0')."""
        if not session.is_alive():
            raise SessionClosedError(
                f"Browser session '{session.session_id}' is closed or its page has crashed."
            )

        match = re.match(r"^el_(\d+)$", request.element_id)
        if not match:
            raise BrowserOperationError(
                f"Invalid element_id '{request.element_id}'. Must match pattern 'el_<index>'."
            )
        index = int(match.group(1))

        # Check URL freshness if an expected URL was provided
        if request.expected_url and session.page.url != request.expected_url:
            raise BrowserOperationError(
                f"Stale element reference for '{request.element_id}': page URL changed from '{request.expected_url}' to '{session.page.url}'."
            )

        click_script = """
        (args) => {
            const { index, expectedTag, expectedText, expectedHref, expectedOccurrence, allowApprovedAuth } = args;
            const selector = [
                "a[href]",
                "button",
                "input",
                "select",
                "textarea",
                '[role="button"]',
                '[role="link"]'
            ].join(", ");
            const nodes = Array.from(document.querySelectorAll(selector))
                .filter(el => {
                    const tag = el.tagName.toLowerCase();
                    const inputType = tag === "input" ? (el.getAttribute("type") || "text").toLowerCase() : null;
                    return !(tag === "input" && inputType === "hidden");
                });

            if (index < 0 || index >= nodes.length) {
                return { found: false, error: "Element index out of bounds" };
            }
            const target = nodes[index];
            const actualTag = target.tagName.toLowerCase();

            // 1. Tag freshness check
            if (expectedTag && actualTag !== expectedTag.toLowerCase()) {
                return { found: true, stale: true, error: `Stale element tag: expected '${expectedTag}', found '${actualTag}'` };
            }

            // 2. Text freshness check
            const actualText = (target.innerText || target.textContent || target.getAttribute("value") || "").trim();
            if (expectedText && expectedText.trim()) {
                const exp = expectedText.trim().toLowerCase();
                const act = actualText.toLowerCase();
                if (act && !act.includes(exp) && !exp.includes(act)) {
                    return { found: true, stale: true, error: `Stale element text: expected '${expectedText}', found '${actualText}'` };
                }
            }

            // 3. Link destination freshness check
            if (expectedHref && actualTag === "a") {
                const actualHref = target.getAttribute("href") || "";
                if (actualHref !== expectedHref && !actualHref.endsWith(expectedHref)) {
                    return { found: true, stale: true, error: `Stale link destination: expected '${expectedHref}', found '${actualHref}'` };
                }
            }

            // 4. Ambiguity / Occurrence check among identical tag+text elements
            if (expectedOccurrence !== null && expectedOccurrence !== undefined && expectedTag && expectedText) {
                let matchCount = 0;
                let actualOccurrence = -1;
                for (let i = 0; i < nodes.length; i++) {
                    const n = nodes[i];
                    if (n.tagName.toLowerCase() === expectedTag.toLowerCase()) {
                        const nText = (n.innerText || n.textContent || n.getAttribute("value") || "").trim().toLowerCase();
                        if (nText.includes(expectedText.toLowerCase()) || expectedText.toLowerCase().includes(nText)) {
                            if (i === index) {
                                actualOccurrence = matchCount;
                            }
                            matchCount++;
                        }
                    }
                }
                if (actualOccurrence !== expectedOccurrence) {
                    return {
                        found: true,
                        stale: true,
                        error: `Ambiguous element shift: expected occurrence #${expectedOccurrence}, found #${actualOccurrence} of ${matchCount} matching elements`
                    };
                }
            }

            // 5. Sensitive action verification on live DOM
            const alwaysBlockedRegex = /\\b(password|checkout|buy\\s*now|credit\\s*card|delete\\s*account|billing|payment)\\b/i;
            const authEntryRegex = /\\b(sign\\s*in|log\\s*in|sign\\s*up)\\b/i;
            const fullTargetText = [
                actualText,
                target.getAttribute("aria-label") || "",
                target.getAttribute("placeholder") || "",
                target.getAttribute("name") || "",
                target.getAttribute("id") || "",
                target.getAttribute("type") || ""
            ].join(" ");

            if (actualTag === "input" && (target.getAttribute("type") || "").toLowerCase() === "password") {
                return { found: true, sensitive: true, error: "Target is a password input element" };
            }
            if (alwaysBlockedRegex.test(fullTargetText)) {
                return { found: true, sensitive: true, error: `Target element contains prohibited sensitive pattern in '${fullTargetText.slice(0, 50)}'` };
            }
            if (authEntryRegex.test(fullTargetText) && !allowApprovedAuth) {
                return { found: true, sensitive: true, error: `Target element requires human approval before interaction in '${fullTargetText.slice(0, 50)}'` };
            }

            // 6. Disabled state check
            if (target.disabled || target.getAttribute("aria-disabled") === "true") {
                return { found: true, disabled: true, error: "Target element is disabled" };
            }

            target.scrollIntoView({ block: "center", inline: "center" });
            target.click();
            return { found: true, disabled: false };
        }
        """

        try:
            result = await session.page.evaluate(
                click_script,
                {
                    "index": index,
                    "expectedTag": request.expected_tag,
                    "expectedText": request.expected_text,
                    "expectedHref": request.expected_href,
                    "expectedOccurrence": request.expected_occurrence,
                    "allowApprovedAuth": request.allow_approved_auth,
                },
            )
        except PlaywrightError as exc:
            raise BrowserOperationError(f"Failed to execute click: {exc}") from exc

        if not result.get("found"):
            raise BrowserOperationError(
                f"Element '{request.element_id}' not found on current page."
            )
        if result.get("sensitive"):
            raise BrowserOperationError(
                f"Sensitive element interaction prohibited for '{request.element_id}': {result.get('error')}"
            )
        if result.get("stale"):
            raise BrowserOperationError(
                f"Stale element reference for '{request.element_id}': {result.get('error')}"
            )
        if result.get("disabled"):
            raise BrowserOperationError(
                f"Element '{request.element_id}' is disabled and cannot be clicked."
            )

        # Wait briefly for potential navigation or DOM update
        try:
            await session.page.wait_for_load_state(
                "domcontentloaded",
                timeout=min(settings.browser_action_timeout_ms, 5000),
            )
        except (PlaywrightTimeoutError, PlaywrightError):
            pass

        final_url = session.page.url
        if final_url and final_url != "about:blank":
            await url_policy.async_validate_navigation_url(final_url)

        return ClickResponse(
            session_id=session.session_id,
            element_id=request.element_id,
            success=True,
            navigated_url=final_url,
        )

    async def wait(
        self,
        session: BrowserSession,
        request: WaitRequest,
    ) -> WaitResponse:
        """Wait for a bounded load condition in the session page."""
        if not session.is_alive():
            raise SessionClosedError(
                f"Browser session '{session.session_id}' is closed or its page has crashed."
            )

        timeout_ms = min(max(request.timeout_ms, 500), 15000)
        try:
            await session.page.wait_for_load_state(request.condition, timeout=timeout_ms)
        except PlaywrightTimeoutError:
            pass
        except PlaywrightError as exc:
            raise BrowserOperationError(f"Wait condition failed: {exc}") from exc

        return WaitResponse(
            session_id=session.session_id,
            condition=request.condition,
            completed=True,
        )
