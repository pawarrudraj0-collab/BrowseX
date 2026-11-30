from datetime import datetime, timezone

from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

from app.browser.exceptions import BrowserOperationError, BrowserTimeoutError, SessionClosedError
from app.browser.schemas import InteractiveElement, PageMetadata, PageObservation
from app.browser.session import BrowserSession
from app.core.config import settings

_OBSERVE_SCRIPT = """
(maxElements) => {
  const title = document.title || "";
  const descriptionEl = document.querySelector('meta[name="description"]');
  const canonicalEl = document.querySelector('link[rel="canonical"]');
  const lang = document.documentElement ? (document.documentElement.lang || null) : null;

  const bodyText = document.body ? (document.body.innerText || "") : "";
  let rawText = bodyText;
  if (bodyText.length > 8000) {
    const headings = Array.from(document.querySelectorAll("h1, h2, h3"))
      .map((h) => (h.innerText || "").trim())
      .filter(Boolean)
      .slice(0, 20)
      .join(" | ");
    const mainEl = document.querySelector('main, article, [role="main"]');
    const mainText = mainEl ? (mainEl.innerText || "").trim() : "";
    if (mainText.length >= 200) {
      rawText = (headings ? headings + "\\n\\n" : "") + mainText;
    } else if (headings) {
      rawText = headings + "\\n\\n" + bodyText;
    }
  }

  const selector = [
    "a[href]",
    "button",
    "input",
    "select",
    "textarea",
    '[role="button"]',
    '[role="link"]'
  ].join(", ");

  const allNodes = Array.from(document.querySelectorAll(selector));
  const elements = [];
  let truncated = false;

  const getLabel = (el) => {
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return aria.trim();

    if (el.id) {
      const assoc = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (assoc && assoc.innerText && assoc.innerText.trim()) {
        return assoc.innerText.trim();
      }
    }

    const parentLabel = el.closest("label");
    if (parentLabel && parentLabel.innerText && parentLabel.innerText.trim()) {
      return parentLabel.innerText.trim();
    }

    const placeholder = el.getAttribute("placeholder");
    if (placeholder && placeholder.trim()) return placeholder.trim();

    const titleAttr = el.getAttribute("title");
    if (titleAttr && titleAttr.trim()) return titleAttr.trim();

    return null;
  };

  for (const el of allNodes) {
    const tag = el.tagName.toLowerCase();
    const inputType = tag === "input" ? (el.getAttribute("type") || "text").toLowerCase() : null;

    // Never expose hidden form fields or input values (passwords, tokens, etc.).
    if (tag === "input" && inputType === "hidden") {
      continue;
    }

    if (elements.length >= maxElements) {
      truncated = true;
      break;
    }

    const role = el.getAttribute("role") || null;
    const label = getLabel(el);
    const textContent = (el.innerText || el.textContent || "").replace(/\\s+/g, " ").trim();
    const text = textContent ? textContent.slice(0, 120) : null;

    let href = null;
    if (tag === "a") {
      const rawHref = el.getAttribute("href");
      if (rawHref && !rawHref.trim().toLowerCase().startsWith("javascript:")) {
        href = el.href || rawHref;
      }
    }

    const disabled = Boolean(el.disabled || el.getAttribute("aria-disabled") === "true");

    elements.push({
      element_id: `el_${elements.length}`,
      tag,
      role,
      label: label ? label.slice(0, 120) : null,
      text,
      href,
      input_type: inputType,
      disabled,
    });
  }

  return {
    title,
    rawText,
    metadata: {
      description: descriptionEl ? (descriptionEl.getAttribute("content") || null) : null,
      language: lang,
      canonical_url: canonicalEl ? (canonicalEl.getAttribute("href") || null) : null,
    },
    elements,
    elementsTruncated: truncated,
  };
}
"""


class PageObserver:
    """Extracts structured, bounded, untrusted page observations."""

    async def observe(self, session: BrowserSession) -> PageObservation:
        """Inspect the current page state safely without reading sensitive input values."""
        if not session.is_alive():
            raise SessionClosedError(
                f"Browser session '{session.session_id}' is closed or its page has crashed."
            )

        page = session.page
        try:
            await page.wait_for_load_state(
                "domcontentloaded",
                timeout=min(settings.browser_action_timeout_ms, 5000),
            )
        except PlaywrightTimeoutError:
            # Proceed with best-effort observation if the page is still streaming.
            pass
        except PlaywrightError as exc:
            raise BrowserOperationError(f"Page is unavailable for observation: {exc}") from exc

        try:
            snapshot = await page.evaluate(_OBSERVE_SCRIPT, settings.browser_max_elements)
        except PlaywrightError as exc:
            raise BrowserOperationError(f"Failed to observe page DOM: {exc}") from exc

        raw_text: str = snapshot.get("rawText") or ""
        normalized_text = " ".join(raw_text.split())
        max_len = settings.browser_max_text_length
        text_truncated = len(normalized_text) > max_len
        bounded_text = normalized_text[:max_len]

        raw_meta = snapshot.get("metadata") or {}
        metadata = PageMetadata(
            description=raw_meta.get("description"),
            language=raw_meta.get("language"),
            canonical_url=raw_meta.get("canonical_url"),
        )

        elements = [
            InteractiveElement(**item) for item in (snapshot.get("elements") or [])
        ]

        return PageObservation(
            session_id=session.session_id,
            url=page.url,
            title=snapshot.get("title") or "",
            visible_text=bounded_text,
            text_truncated=text_truncated,
            metadata=metadata,
            interactive_elements=elements,
            elements_truncated=bool(snapshot.get("elementsTruncated", False)),
            observed_at=datetime.now(timezone.utc),
        )
