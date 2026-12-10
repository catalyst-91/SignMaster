"""FastAPI application factory."""
from __future__ import annotations

import logging
import mimetypes
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import get_settings

log = logging.getLogger("signmaster")

FALLBACK_HTML = """<!doctype html><html><head><meta charset=utf-8><title>SIGNMASTER</title>
<style>body{background:#0b0d12;color:#e6e8ee;font-family:system-ui;padding:3rem}</style></head>
<body><h1>SIGNMASTER server is running</h1><p>The web dashboard build was not found. Build it with
<code>npm --prefix web run build</code> or use the API at <a href="/api/docs" style="color:#6aa8ff">/api/docs</a>.</p></body></html>"""

mimetypes.add_type("application/manifest+json", ".webmanifest")


def create_app(start_background: bool | None = None) -> FastAPI:
    from .api import ai, auth, phone, conditions, content, expiring, notifications, walls, deployments, device, emergency, media, ops, pairing, players, schedules, sites, system, users
    from .api import trash as trash_api
    from .api import search as search_api
    from .api import previews
    from .api import qrlinks
    from .api import cast as cast_api
    from .api import passkeys as passkeys_api
    from .api import venue as venue_api
    from .api import fleet as fleet_api
    from .api import roadmap as roadmap_api
    from .api import extras as extras_api
    from .backup import apply_pending_restore
    from .db import migrate
    from .discovery import DiscoveryResponder
    from .events import hub
    from .jobs import worker
    from . import webhooks

    s = get_settings()
    s.ensure_dirs()
    background = s.enable_background if start_background is None else start_background
    discovery = DiscoveryResponder()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        import asyncio
        if apply_pending_restore():
            log.warning("Applied staged restore")
        migrate()
        from . import updates
        try:
            updates.record_install_outcome()
        except Exception:
            log.exception("could not record the update outcome")
        hub.loop = asyncio.get_running_loop()
        webhooks.install()
        from . import notify
        notify.install()
        if background:
            worker.start()
            if s.discovery_enabled:
                discovery.start()
        log.info("SIGNMASTER %s started (data=%s)", __version__, s.data_dir)
        yield
        if background:
            worker.stop()
            discovery.stop()

    app = FastAPI(title="SIGNMASTER API", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/v1/openapi.json")
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                           allow_methods=["*"], allow_headers=["*"])

    # Packaged players (Electron app://, Tizen/webOS/Android file://, BrightSign) call the device API
    # from another origin. Device requests authenticate with an Authorization header, never cookies,
    # so these paths allow any origin without credentials. Dashboard routes keep same-origin rules.
    device_paths = ("/api/v1/device/", "/api/v1/pairing/", "/api/v1/system/info")
    cors_headers = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, PUT, OPTIONS",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type, Range, If-None-Match, X-Pairing-Secret",
                    "Access-Control-Expose-Headers": "Content-Length, Content-Range, ETag, Accept-Ranges",
                    "Access-Control-Max-Age": "86400"}

    @app.middleware("http")
    async def device_cors(request: Request, call_next):
        if not request.url.path.startswith(device_paths):
            return await call_next(request)
        if request.method == "OPTIONS" and "access-control-request-method" in request.headers:
            return Response(status_code=204, headers=cors_headers)
        resp = await call_next(request)
        for k, v in cors_headers.items():
            resp.headers.setdefault(k, v)
        return resp

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if not request.url.path.startswith(("/player", "/venue/display/")):  # these may be shown in other signage systems
            resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return resp

    api_prefix = "/api/v1"
    for r in (auth, users, sites, pairing, players, device, media, content, schedules, deployments, ops, system, emergency,
              notifications, walls, conditions, expiring, ai, phone, trash_api, search_api, previews, qrlinks, cast_api, passkeys_api, venue_api, fleet_api, roadmap_api, extras_api):
        app.include_router(r.router, prefix=api_prefix)
    app.include_router(qrlinks.public)
    app.include_router(venue_api.features_router, prefix=api_prefix)
    app.include_router(venue_api.public)
    app.include_router(roadmap_api.public)
    app.include_router(extras_api.device, prefix=api_prefix)
    app.include_router(extras_api.public)

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok", "version": __version__}

    @app.websocket("/api/v1/ws")
    async def dashboard_ws(ws: WebSocket):
        from .db import SessionLocal
        from .deps import SESSION_COOKIE
        from .models import UserSession
        from .security import token_hash
        from sqlalchemy import select
        from datetime import datetime, timezone
        token = ws.cookies.get(SESSION_COOKIE) or ws.query_params.get("token", "")
        db = SessionLocal()
        try:
            sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token))) if token else None
            ok = bool(sess and sess.expires_at > datetime.now(timezone.utc))
        finally:
            db.close()
        if not ok:
            await ws.close(code=4401)
            return
        await ws.accept()
        hub.dashboards.add(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            hub.dashboards.discard(ws)

    # ----- static: player and dashboard --------------------------------
    fonts = s.player_path.parent / "fonts"
    if fonts.exists():  # bundled font library (tools/build_fonts.mjs), inside the player's offline scope
        app.mount("/player/fonts", StaticFiles(directory=fonts), name="fonts")
    if s.player_path.exists():
        app.mount("/player", StaticFiles(directory=s.player_path, html=True), name="player")
    web = s.web_path

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        if web.exists():
            candidate = (web / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(web.resolve())):
                return FileResponse(candidate)
            index = web / "index.html"
            if index.exists():
                return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return HTMLResponse(FALLBACK_HTML)

    return app
