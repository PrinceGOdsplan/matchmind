from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.middleware.sessions import SessionMiddleware
from starlette.testclient import TestClient

from matchmind.security.ticket_gate import is_admin, require_admin
from matchmind.security.shadow import ShadowReadOnlyMiddleware


def build_app(shadow=False):
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="dev-test-key")
    app.add_middleware(ShadowReadOnlyMiddleware, enabled=shadow)

    @app.get("/public")
    def public():
        return {"ok": True}

    @app.get("/tickets")
    def tickets(request: Request):
        blocked = require_admin(request, api=False)
        if blocked:
            return blocked
        return PlainTextResponse("admin tickets")

    @app.post("/api/tickets/auto")
    def auto(request: Request):
        blocked = require_admin(request, api=True)
        if blocked:
            return blocked
        return JSONResponse({"ok": True})

    @app.post("/admin/login")
    def login(request: Request):
        request.session["admin_authenticated"] = True
        return JSONResponse({"ok": True})

    @app.get("/who")
    def who(request: Request):
        return {"admin": is_admin(request)}

    return app


def test_anonymous_is_redirected_or_401():
    c = TestClient(build_app(), follow_redirects=False)
    r = c.get("/tickets")
    assert r.status_code == 303 and r.headers["location"] == "/admin/login"
    r = c.post("/api/tickets/auto")
    assert r.status_code == 401
    assert r.json()["detail"] == "Authentication required"
    assert r.headers.get("cache-control") == "no-store"
    assert c.get("/public").status_code == 200
    assert c.get("/who").json() == {"admin": False}


def test_admin_session_is_allowed():
    c = TestClient(build_app(), follow_redirects=False)
    assert c.post("/admin/login").status_code == 200
    assert c.get("/who").json() == {"admin": True}
    assert c.get("/tickets").status_code == 200
    assert c.post("/api/tickets/auto").json() == {"ok": True}


def test_shadow_mode_blocks_writes_except_login():
    c = TestClient(build_app(shadow=True), follow_redirects=False)
    assert c.get("/public").status_code == 200
    assert c.post("/api/tickets/auto").status_code == 403
    assert c.post("/admin/login").status_code == 200
