"""Server-side admin gate for routes that must not be public.

The site uses a session flag, admin_authenticated, set only after a successful
password login. Pages redirect to /admin/login (303). API routes answer 401 JSON.
The public landing and the matches panel never link to the admin.
"""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

GATED_API = ("/api/tickets/auto", "/api/tickets/auto-multi", "/api/tickets/booking-code", "/api/tickets/save")
GATED_PAGES = ("/tickets",)


def is_admin(request: Request) -> bool:
    try:
        return bool(request.session.get("admin_authenticated"))
    except (AssertionError, AttributeError):
        return False


def require_admin(request: Request, api: bool = True):
    """None when the caller has an admin session; otherwise the 401 or redirect response."""
    if is_admin(request):
        return None
    if api:
        return JSONResponse(
            {"detail": "Authentication required", "errors": ["This action is available to the admin only."]},
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )
    return RedirectResponse("/admin/login", status_code=303, headers={"Cache-Control": "no-store"})
