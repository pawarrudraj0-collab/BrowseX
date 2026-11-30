from typing import NoReturn

from fastapi import APIRouter, Body, HTTPException, Request, status

from app.browser.exceptions import (
    BrowserError,
    BrowserOperationError,
    BrowserTimeoutError,
    BrowserUnavailableError,
    InvalidUrlError,
    SessionClosedError,
    SessionNotFoundError,
    UnsafeDestinationError,
)
from app.browser.executor import BrowserExecutor
from app.browser.schemas import (
    NavigateRequest,
    NavigateResponse,
    PageObservation,
    ScreenshotRequest,
    ScreenshotResponse,
    SessionCreateRequest,
    SessionDeleteResponse,
    SessionInfo,
)
from app.browser.session import BrowserSessionManager

router = APIRouter(prefix="/browser", tags=["browser"])


def _get_session_manager(request: Request) -> BrowserSessionManager:
    manager: BrowserSessionManager | None = getattr(
        request.app.state, "browser_session_manager", None
    )
    if manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Browser session manager is not initialized.",
        )
    return manager


def _get_executor(request: Request) -> BrowserExecutor:
    executor: BrowserExecutor | None = getattr(request.app.state, "browser_executor", None)
    if executor is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Browser executor is not initialized.",
        )
    return executor


def _raise_http_error(exc: BrowserError) -> NoReturn:
    if isinstance(exc, SessionNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, SessionClosedError):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    if isinstance(exc, (InvalidUrlError, UnsafeDestinationError)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exc, BrowserTimeoutError):
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    if isinstance(exc, BrowserUnavailableError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if isinstance(exc, BrowserOperationError):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
    ) from exc


@router.post(
    "/sessions",
    response_model=SessionInfo,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new isolated browser session",
)
async def create_browser_session(
    request: Request,
    payload: SessionCreateRequest | None = Body(default=None),
) -> SessionInfo:
    manager = _get_session_manager(request)
    opts = payload or SessionCreateRequest()
    try:
        session = await manager.create_session(
            headless=opts.headless,
            navigation_timeout_ms=opts.navigation_timeout_ms,
        )
        return await session.to_info()
    except BrowserError as exc:
        _raise_http_error(exc)


@router.get(
    "/sessions/{session_id}",
    response_model=SessionInfo,
    summary="Get browser session status",
)
async def get_browser_session(session_id: str, request: Request) -> SessionInfo:
    manager = _get_session_manager(request)
    try:
        session = await manager.get_session(session_id)
        return await session.to_info()
    except BrowserError as exc:
        _raise_http_error(exc)


@router.delete(
    "/sessions/{session_id}",
    response_model=SessionDeleteResponse,
    summary="Close and remove a browser session",
)
async def delete_browser_session(
    session_id: str, request: Request
) -> SessionDeleteResponse:
    manager = _get_session_manager(request)
    try:
        closed = await manager.close_session(session_id)
        return SessionDeleteResponse(session_id=session_id, closed=closed)
    except BrowserError as exc:
        _raise_http_error(exc)


@router.post(
    "/sessions/{session_id}/navigate",
    response_model=NavigateResponse,
    summary="Navigate a browser session to a validated HTTP/HTTPS URL",
)
async def navigate_browser_session(
    session_id: str,
    payload: NavigateRequest,
    request: Request,
) -> NavigateResponse:
    manager = _get_session_manager(request)
    executor = _get_executor(request)
    try:
        session = await manager.get_session(session_id)
        return await executor.navigate(session, payload)
    except BrowserError as exc:
        _raise_http_error(exc)


@router.get(
    "/sessions/{session_id}/observe",
    response_model=PageObservation,
    summary="Observe structured, bounded state of the current page",
)
async def observe_browser_session(
    session_id: str, request: Request
) -> PageObservation:
    manager = _get_session_manager(request)
    executor = _get_executor(request)
    try:
        session = await manager.get_session(session_id)
        return await executor.observe(session)
    except BrowserError as exc:
        _raise_http_error(exc)


@router.post(
    "/sessions/{session_id}/screenshot",
    response_model=ScreenshotResponse,
    summary="Capture a PNG screenshot of the current page",
)
async def screenshot_browser_session(
    session_id: str,
    request: Request,
    payload: ScreenshotRequest | None = Body(default=None),
) -> ScreenshotResponse:
    manager = _get_session_manager(request)
    executor = _get_executor(request)
    opts = payload or ScreenshotRequest()
    try:
        session = await manager.get_session(session_id)
        return await executor.capture_screenshot(session, opts)
    except BrowserError as exc:
        _raise_http_error(exc)
