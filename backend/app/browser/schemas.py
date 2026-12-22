from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SessionCreateRequest(BaseModel):
    """Optional parameters for creating a browser session."""

    headless: bool | None = Field(
        default=None,
        description="Override default headless mode for this session.",
    )
    navigation_timeout_ms: int | None = Field(
        default=None,
        ge=1000,
        le=120000,
        description="Override default navigation timeout in milliseconds.",
    )


class SessionInfo(BaseModel):
    """Public metadata describing an active browser session."""

    session_id: str
    status: Literal["active", "closed"]
    created_at: datetime
    current_url: str | None = None
    page_title: str | None = None
    headless: bool


class SessionDeleteResponse(BaseModel):
    """Confirmation payload returned when closing a browser session."""

    session_id: str
    closed: bool


class NavigateRequest(BaseModel):
    """Request payload for bounded page navigation."""

    url: str = Field(min_length=1, max_length=2048)
    wait_until: Literal["load", "domcontentloaded", "commit"] = "domcontentloaded"
    timeout_ms: int | None = Field(
        default=None,
        ge=1000,
        le=120000,
        description="Optional navigation timeout override in milliseconds.",
    )


class NavigateResponse(BaseModel):
    """Result of a completed navigation action."""

    session_id: str
    requested_url: str
    final_url: str
    title: str | None = None
    http_status: int | None = None


class InteractiveElement(BaseModel):
    """Structured representation of an interactive DOM element."""

    element_id: str | None = None
    tag: str
    role: str | None = None
    label: str | None = None
    text: str | None = None
    href: str | None = None
    input_type: str | None = None
    disabled: bool = False


class ClickRequest(BaseModel):
    """Request payload for clicking an observed element."""

    element_id: str = Field(min_length=1, max_length=50)
    expected_url: str | None = Field(
        default=None,
        description="Optional expected page URL to verify DOM freshness before clicking.",
    )
    expected_tag: str | None = Field(
        default=None,
        description="Optional expected HTML tag name to prevent misdirected clicks.",
    )
    expected_text: str | None = Field(
        default=None,
        description="Optional expected element text to prevent misdirected clicks on mutated DOM.",
    )
    expected_role: str | None = Field(
        default=None,
        description="Optional expected ARIA role of the element.",
    )
    expected_href: str | None = Field(
        default=None,
        description="Optional expected destination URL/href for link elements.",
    )
    expected_occurrence: int | None = Field(
        default=None,
        description="Optional occurrence index among identical tag+text elements to prevent ambiguous clicks.",
    )
    allow_approved_auth: bool = Field(
        default=False,
        description="Internal flag set only after a hash-bound human approval has been verified and consumed for an auth-entry click.",
    )


class ClickResponse(BaseModel):
    """Result of an executed element click."""

    session_id: str
    element_id: str
    success: bool
    navigated_url: str | None = None


class WaitRequest(BaseModel):
    """Request payload for bounded condition waiting."""

    condition: Literal["domcontentloaded", "load", "networkidle"] = "domcontentloaded"
    timeout_ms: int = Field(default=5000, ge=500, le=15000)


class WaitResponse(BaseModel):
    """Result of waiting for a browser condition."""

    session_id: str
    condition: str
    completed: bool


class PageMetadata(BaseModel):
    """Basic metadata extracted from the document head."""

    description: str | None = None
    language: str | None = None
    canonical_url: str | None = None


class PageObservation(BaseModel):
    """Structured, bounded snapshot of the current page state.

    All extracted page fields represent untrusted third-party web content.
    """

    session_id: str
    url: str
    title: str
    content_trust: Literal["untrusted_web_content"] = "untrusted_web_content"
    visible_text: str
    text_truncated: bool
    metadata: PageMetadata
    interactive_elements: list[InteractiveElement]
    elements_truncated: bool
    observed_at: datetime


class ScreenshotRequest(BaseModel):
    """Request payload for capturing a PNG screenshot."""

    full_page: bool = False


class ScreenshotResponse(BaseModel):
    """Metadata and safe relative reference for a captured PNG screenshot."""

    session_id: str
    filename: str
    relative_path: str
    content_type: Literal["image/png"] = "image/png"
    size_bytes: int
    captured_at: datetime
