"""API authentication, correlation-ID, and per-caller rate-limiting middleware."""

from __future__ import annotations

import hmac
import threading
import time
from collections import deque
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.core.config import settings
from app.core.telemetry import request_correlation_context

PROTECTED_PATH_PREFIXES: tuple[str, ...] = (
    "/api/agent",
    "/api/browser",
    "/api/screenshots",
)
PROTECTED_EXACT_PATHS: frozenset[str] = frozenset({"/api/planner/model"})


def is_protected_path(path: str) -> bool:
    """Return True if the request path requires API key / bearer authentication."""
    if path in PROTECTED_EXACT_PATHS:
        return True
    return any(path == p or path.startswith(f"{p}/") for p in PROTECTED_PATH_PREFIXES)


def _extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "").strip()
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return token
    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        return api_key
    return None


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class _SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by caller IP."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> tuple[bool, int]:
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            dq = self._hits.setdefault(key, deque())
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(self._window - (now - dq[0])))
                return False, retry_after
            dq.append(now)
            # Periodic opportunistic cleanup if table grows large
            if len(self._hits) > 2048:
                stale = [k for k, v in self._hits.items() if not v or v[-1] < cutoff]
                for k in stale:
                    self._hits.pop(k, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = _SlidingWindowRateLimiter()


class SecurityAndTelemetryMiddleware(BaseHTTPMiddleware):
    """Attaches X-Request-ID, enforces API auth on protected routes, and applies rate limits."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        req_id = request.headers.get("x-request-id", "").strip() or f"req_{uuid4().hex[:12]}"
        path = request.url.path

        with request_correlation_context(req_id):
            # Allow CORS preflight requests through untouched
            if request.method == "OPTIONS":
                response = await call_next(request)
                response.headers["X-Request-ID"] = req_id
                return response

            # 1. Per-caller rate limiting (skip health check so orchestrators stay healthy)
            if path != "/api/health" and settings.rate_limit_per_minute > 0:
                allowed, retry_after = rate_limiter.allow(
                    _client_key(request),
                    settings.rate_limit_per_minute,
                )
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded. Please retry shortly."},
                        headers={"Retry-After": str(retry_after), "X-Request-ID": req_id},
                    )

            # 2. API-key / Bearer auth for protected routes when not explicitly bypassed
            if is_protected_path(path) and not settings.browsex_auth_disabled:
                configured_key = (settings.browsex_api_key or "").strip()
                if not configured_key:
                    # In production without bypass, refuse unauthenticated access loudly
                    if settings.environment.lower() == "production":
                        return JSONResponse(
                            status_code=401,
                            content={
                                "detail": "Authentication required: configure BROWSEX_API_KEY."
                            },
                            headers={"X-Request-ID": req_id},
                        )
                else:
                    provided = _extract_token(request)
                    if not provided or not hmac.compare_digest(provided, configured_key):
                        return JSONResponse(
                            status_code=401,
                            content={"detail": "Invalid or missing API credentials."},
                            headers={
                                "WWW-Authenticate": "Bearer",
                                "X-Request-ID": req_id,
                            },
                        )

            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
