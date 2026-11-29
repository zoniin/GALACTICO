"""A designed page for an address the app does not serve, for both apps.

A browser asking for a page the app does not answer gets the site's own page, with its header,
its footer and the ways on (``site_nav.not_found``), never the framework's JSON. A request for
an API path or a static file, or one that does not ask for HTML, keeps the JSON reply.

**Entity variants** (PR 5.2). A season page that cannot find its club, player, match or
competition raises ``season.http.Missing``, and a browser gets the page with that variant's
heading and sentence ("We can’t find this club in the sources this site reads."); a
competition the sources do not reach is "not covered". An address no route answers is the
generic page, even under an entity's namespace: only a view that looked the key up may say
the sources do not have it. Any other client, and every reply under ``/api/``, gets
``{"detail": <the sentence>}``.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import site_nav
from .season.http import Missing

__all__ = ["install", "missing_page"]


async def missing_page(request: Request, exc: StarletteHTTPException) -> Response:
    path = request.url.path
    if (exc.status_code == 404 and not path.startswith(("/api/", "/static/"))
            and "text/html" in request.headers.get("accept", "")):
        entity = exc.kind if isinstance(exc, Missing) else None
        return HTMLResponse(site_nav.not_found(request, entity=entity), status_code=404,
                            headers=exc.headers if isinstance(exc, Missing) else None)
    return await http_exception_handler(request, exc)


def install(app: FastAPI) -> None:
    """Answer a browser's request for a missing page with the designed page."""
    app.add_exception_handler(StarletteHTTPException, missing_page)
