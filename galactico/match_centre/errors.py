"""A designed page for an address the app does not serve, for both apps.

A browser asking for a page the app does not answer gets the site's own page, with its header,
its footer and the ways on (``site_nav.not_found``), never the framework's JSON. A request for
an API path or a static file, or one that does not ask for HTML, keeps the JSON reply.

**Entity variants** (PR 5.2). A season page that cannot find its club, player, match or
competition raises ``season.http.Missing``, and a browser gets the page with that variant's
heading and sentence ("We can’t find this club in the sources this site reads."); a
competition the sources do not reach is "not covered". An address no route answers is the
generic page, even under an entity's namespace: only a view that looked the key up may say
the sources do not have it. Every reply under ``/api/`` gets ``{"detail": <the sentence>}``.

**One reply per address** (V2, N-G06 and N-G09). A season page's namespace (``/teams/``,
``/players/``, ``/matches/``, ``/competitions/``) answers its 404 in HTML to every client, so a
cache in front never keeps a JSON 404 for a browser; elsewhere the reply still depends on
``Accept`` and says so (``Vary: Accept``). Every reply under ``/api/season/``, a redirect or a
404 included, carries ``X-Robots-Tag: noindex`` (``ApiNoIndex``).
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .. import site_nav
from .season.http import NOINDEX, Missing

__all__ = ["PAGE_PATHS", "ApiNoIndex", "install", "missing_page"]

PAGE_PATHS = ("/teams/", "/players/", "/matches/", "/competitions/")
"""The season pages' namespaces: their 404 is the page, whatever the client asks for."""

_NOINDEXED = "/api/season/"


async def missing_page(request: Request, exc: StarletteHTTPException) -> Response:
    path = request.url.path
    if exc.status_code == 404 and not path.startswith(("/api/", "/static/")):
        if path.startswith(PAGE_PATHS) or "text/html" in request.headers.get("accept", ""):
            entity = exc.kind if isinstance(exc, Missing) else None
            headers = dict(exc.headers or {}) if isinstance(exc, Missing) else {}
            if not path.startswith(PAGE_PATHS):
                headers["Vary"] = "Accept"
            return HTMLResponse(site_nav.not_found(request, entity=entity), status_code=404,
                                headers=headers or None)
        reply = await http_exception_handler(request, exc)
        reply.headers["Vary"] = "Accept"
        return reply
    return await http_exception_handler(request, exc)


class ApiNoIndex:
    """ASGI middleware: ``X-Robots-Tag: noindex`` on every reply under ``/api/season/``,
    whatever its status (a 308, a 307 or a 404 the router wrote included; N-G09)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith(_NOINDEXED):
            await self.app(scope, receive, send)
            return

        async def send_noindex(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", ())
                           if k.lower() != b"x-robots-tag"]
                headers.append((b"x-robots-tag", NOINDEX.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_noindex)


def install(app: FastAPI) -> None:
    """Answer a missing page with the designed page, and keep crawlers off the season JSON."""
    app.add_exception_handler(StarletteHTTPException, missing_page)
    app.add_middleware(ApiNoIndex)
