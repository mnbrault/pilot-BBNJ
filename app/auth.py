"""Optional shared-token access control (P0 hardening #5).

OFF by default: with no ACCESS_TOKEN the app stays fully open, which is fine on
a closed, trusted ship wifi. When ACCESS_TOKEN is set, every /api/* call must
carry it — via the ``ocp_token`` cookie (set by /api/login) or an
``X-Access-Token`` header. A cookie is used so the QR <img> requests, which
can't send custom headers, authenticate automatically.
"""
from __future__ import annotations

import hmac

from fastapi import Request
from fastapi.responses import JSONResponse

from .config import settings

_EXEMPT = {"/api/login"}


def token_matches(supplied: str | None) -> bool:
    """Constant-time comparison. True when no token is configured (open mode)."""
    if not settings.access_token:
        return True
    if not supplied:
        return False
    return hmac.compare_digest(supplied, settings.access_token)


async def auth_middleware(request: Request, call_next):
    if settings.access_token:
        path = request.url.path
        if path.startswith("/api/") and path not in _EXEMPT:
            supplied = request.cookies.get("ocp_token") or request.headers.get(
                "x-access-token"
            )
            if not token_matches(supplied):
                return JSONResponse({"detail": "unauthorized"}, status_code=401)
    return await call_next(request)
