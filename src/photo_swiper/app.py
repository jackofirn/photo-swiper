"""The web app: pages, a small JSON API, and who may use them."""
from __future__ import annotations

import hmac
import json
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from .library import Library
from .sources.base import SourceError
from .sources.google import MAX_IMAGE, SCRIPT_VERSION, Bridge

HERE = Path(__file__).parent
COOKIE = "photo_swiper_key"
LOCAL = {"127.0.0.1", "localhost", "::1"}
EDGES = {"full": 1600, "small": 400}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Swipe(BaseModel):
    id: int
    v: str = Field(max_length=300)
    decision: Literal["keep", "remove"]


class Reviewed(BaseModel):
    id: int
    v: str = Field(max_length=300)


class Move(BaseModel):
    confirmed: Literal[True]
    photos: list[Reviewed] = Field(min_length=1, max_length=500)


class Restore(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


async def _body(request: Request, limit: int) -> bytes:
    got = bytearray()
    async for part in request.stream():
        got += part
        if len(got) > limit:
            raise HTTPException(413, "Too large.")
    return bytes(got)


def create_app(library: Library, *, key: str | None = None, port: int = 8765, bridge: Bridge | None = None,
               scan: bool = True) -> FastAPI:
    """`key`: required from every visitor when set (used when other devices can reach the app). Without one, only
    this computer's own names are answered."""

    def start_scan() -> None:
        if not library.scanning:
            library.scanning = True         # already now, so the page doesn't take an unread library for an empty one
            threading.Thread(target=library.scan, daemon=True).start()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if scan and bridge is None:
            start_scan()
        yield
        library.close()

    app = FastAPI(title="Photo Swiper", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")

    def refused(request: Request) -> Response | None:
        path, host = request.url.path, request.url.hostname or ""
        if path.startswith("/bridge/"):         # the userscript: this computer only, with its own key
            if bridge is None or not request.client or request.client.host not in LOCAL or host not in LOCAL:
                return PlainTextResponse("Not found", 404)
            if request.method == "POST":
                ok = bridge.authorized(request.headers.get("authorization"))
                return None if ok else PlainTextResponse("Wrong pairing key", 401)
        if key is None:
            # another website can point its own name at 127.0.0.1 (DNS rebinding); its name gives it away
            if host not in LOCAL:
                return PlainTextResponse("Open this app as http://127.0.0.1", 403)
        elif not hmac.compare_digest(request.cookies.get(COOKIE, "").encode(), key.encode()):
            if path == "/" and hmac.compare_digest(request.query_params.get("key", "").encode(), key.encode()):
                answer = RedirectResponse("/", 303)
                answer.set_cookie(COOKIE, key, httponly=True, samesite="strict", max_age=30 * 86400)
                return answer
            return PlainTextResponse("Open the full link shown in the terminal where Photo Swiper is running. "
                                     "It ends in ?key=...", 401)
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
                return PlainTextResponse("That request came from another website.", 403)
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return PlainTextResponse("JSON only", 415)
        return None

    @app.middleware("http")
    async def guard(request: Request, call_next):
        response = refused(request) or await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(SourceError)
    async def source_error(_: Request, e: SourceError):
        return JSONResponse({"detail": str(e)}, 409)

    # ---- pages ----------------------------------------------------------------------------
    def page(request: Request, name: str, **more):
        return templates.TemplateResponse(request, f"{name}.html", {
            "page": name, "label": library.source.label, "trash_label": library.source.trash_label,
            "google": bridge is not None, **more})

    @app.get("/")
    def swipe_page(request: Request):
        return page(request, "swipe")

    @app.get("/review")
    def review_page(request: Request):
        return page(request, "review")

    @app.get("/removed")
    def removed_page(request: Request):
        return page(request, "removed")

    # ---- the API --------------------------------------------------------------------------
    @app.get("/api/status")
    def status():
        return {**library.status(), "bridge": bridge.state() if bridge else None}

    @app.get("/api/deck")
    def deck(have: str = ""):
        try:
            ids = [int(i) for i in have.split(",") if i][:200]
        except ValueError:
            raise HTTPException(422, "have: numbers only") from None
        return {"photos": library.deck(ids), **library.status()}

    @app.get("/api/queue")
    def queue():
        return {"photos": library.queue(), "counts": library.counts()}

    @app.get("/api/removed")
    def removed():
        return {"photos": library.trashed(), "counts": library.counts()}

    @app.get("/photo/{id}")
    def photo(id: int, v: str, size: Literal["full", "small"] = "full"):
        body, kind = library.image(id, v, EDGES[size])
        # v changes with the picture, so the browser may keep it
        return Response(body, media_type=kind, headers={"Cache-Control": "private, max-age=86400, immutable"})

    @app.post("/api/swipe")
    def swipe(s: Swipe):
        library.swipe(s.id, s.v, s.decision)
        return {"counts": library.counts()}

    @app.post("/api/undo")
    def undo():
        return {"photo": library.undo(), "counts": library.counts()}

    @app.post("/api/move")
    def move(m: Move):
        return {**library.move((p.id, p.v) for p in m.photos), "counts": library.counts()}

    @app.post("/api/restore")
    def restore(r: Restore):
        return {**library.restore(r.ids), "counts": library.counts()}

    @app.post("/api/scan")
    def scan_again():
        start_scan()
        return {}

    # ---- the experimental Google Photos bridge ------------------------------------------------
    if bridge is not None:
        scanned = threading.Event()

        @app.get("/google")
        def google_page(request: Request):
            return page(request, "google")

        @app.get("/bridge/photo-swiper.user.js")
        def script(request: Request):
            if request.headers.get("sec-fetch-site") == "cross-site":      # it holds the pairing key
                raise HTTPException(403)
            return Response(bridge.script(port), media_type="text/javascript",
                            headers={"Cross-Origin-Resource-Policy": "same-origin", "X-Bridge": SCRIPT_VERSION})

        @app.post("/bridge/poll")
        async def poll(request: Request):
            try:
                account = json.loads(await _body(request, 10_000)).get("account")
            except (ValueError, AttributeError):
                raise HTTPException(422) from None
            job = await run_in_threadpool(bridge.poll, str(account or "")[:200])
            if account and not scanned.is_set():
                scanned.set()
                start_scan()
            return {"job": job}

        @app.post("/bridge/done/{id}")
        async def done(id: str, request: Request):
            body = await _body(request, MAX_IMAGE)
            if request.headers.get("content-type", "").startswith("application/octet-stream"):
                return {"ok": bridge.finish(id, body)}
            try:
                answer = json.loads(body)
            except ValueError:
                raise HTTPException(422) from None
            return {"ok": bridge.finish(id, answer if isinstance(answer, dict) else {"error": "Bad answer."})}

    return app
