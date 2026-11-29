"""Read-only shadow mode for a public copy that is not yet the locker.

When enabled, every method other than GET, HEAD, and OPTIONS is refused with
HTTP 403. This is how a second copy can be served to the internet, checked, and
kept unable to write locks or run admin jobs, until cutover.
"""
from __future__ import annotations

from starlette.responses import JSONResponse


class ShadowReadOnlyMiddleware:
    def __init__(self, app, enabled: bool):
        self.app = app
        self.enabled = enabled

    async def __call__(self, scope, receive, send):
        if (
            self.enabled
            and scope["type"] == "http"
            and scope.get("method") not in ("GET", "HEAD", "OPTIONS")
        ):
            path = scope.get("path") or ""
            # Login and logout still need POST so an operator can sign in on the copy.
            if path not in ("/admin/login", "/admin/logout"):
                response = JSONResponse(
                    {"detail": "Shadow copy: read-only (the live system runs elsewhere)"},
                    status_code=403,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
