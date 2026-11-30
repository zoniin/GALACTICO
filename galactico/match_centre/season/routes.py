"""The season router: every season page's routes, on one app's catalogue (PLAN 3.7).

``season_router(catalog)`` is what ``match_centre.routes.make_router`` includes on both apps:

- the permanent redirects (``canon.router``): ``/matches``, ``/teams``, ``/players`` and the
  trailing slashes;
- each view module's ``router`` (``views.GROUPS``), with a dependency that binds the app's
  season context to the request (``views.Season``: the catalogue, whether the private feed is
  mounted, the entity pages the app serves);
- the lineup builder's API (``builder.routes.router``, ``/api/season/lineup/builder/*``, PLAN
  L2-A), with the same dependency and its own kept replies, one router per app;
- ``/api/season/warm``, the scheduled warm run (``warm.run``), which answers 404 unless
  ``SEASON_WARM_SECRET`` is set and the request carries it (``Authorization: Bearer <it>``, or
  ``X-Season-Warm-Secret``), and is never kept (``no-store``).

No route here matches an archive address (``/match``, ``/player``, ``/xi``, ``/squad``,
``/transfer`` and their APIs): the season pages take new namespaces (PLATFORM 5.1).
"""

from __future__ import annotations

import hmac
import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.routing import Match as RouteMatch

from ..builder import page as builder_page
from ..builder import routes as builder
from . import canon, http, warm
from .catalog import Catalog
from .markup import Links
from .views import GROUPS, Season, competitions, following, match, matches, player, search, team

__all__ = ["season_router", "links_of", "WARM_PATH", "WARM_SECRET", "WARM_HEADER",
           "SAMPLE_PATHS"]

WARM_PATH = "/api/season/warm"
WARM_SECRET = "SEASON_WARM_SECRET"
"""The environment variable that holds the warm route's secret; unset, the route is a 404."""
WARM_HEADER = "X-Season-Warm-Secret"

SAMPLE_PATHS: dict[str, str] = {
    "matches": "/matches/1-a-v-b-2026-01-01",
    "teams": "/teams/1-a",
    "players": "/players/1-a",
    "competitions": "/competitions/la-liga",
}
"""An address of each entity page, which an app serves exactly when it serves the page."""

_LINKS = "season_links"

_VIEWS = (matches, competitions, match, team, player, search, following)
if tuple(module.__name__.rsplit(".", 1)[1] for module in _VIEWS) != GROUPS:
    raise RuntimeError("the season router includes a view module views.GROUPS does not name")


def _answers(app: Any, path: str) -> bool:
    scope = {"type": "http", "method": "GET", "path": path, "root_path": "",
             "query_string": b"", "headers": []}
    return any(route.matches(scope)[0] == RouteMatch.FULL
               for route in getattr(app, "routes", ()))


def links_of(app: Any) -> Links:
    """The entity pages ``app`` answers, worked out once per set of routes (kept on
    ``app.state``, worked out again when a route is added or removed)."""
    routes = tuple(getattr(app, "routes", ()))
    stamp = tuple(id(route) for route in routes)
    state = getattr(app, "state", None)
    known = getattr(state, _LINKS, None) if state is not None else None
    if known is not None and known[0] == stamp:
        return known[1]
    found = Links(**{kind: _answers(app, path) for kind, path in SAMPLE_PATHS.items()})
    if state is not None:
        setattr(state, _LINKS, (stamp, found))
    return found


def _sample(path: str) -> str:
    """An address of ``path`` (an index path, or an entity namespace's ``<prefix>{key}``)."""
    for kind, sample in SAMPLE_PATHS.items():
        if path == f"/{kind}/{{key}}":
            return sample
    return path


def _binder(catalog: Catalog, private: bool) -> Callable[[Request], None]:
    def bind(request: Request) -> None:
        request.state.season = Season(catalog=catalog, private=private,
                                      links=links_of(request.app))

    return bind


def _authorised(request: Request, secret: str) -> bool:
    given = request.headers.get(WARM_HEADER, "")
    bearer = request.headers.get("authorization", "")
    if bearer[:7].lower() == "bearer ":
        given = given or bearer[7:].strip()
    return bool(given) and hmac.compare_digest(given.encode("utf-8"), secret.encode("utf-8"))


def season_router(catalog: Catalog, *, private: bool = False) -> APIRouter:
    """Every season route on ``catalog``; ``private`` where the private feed is mounted (then
    no reply carries a CDN lifetime)."""
    router = APIRouter()
    bound = [Depends(_binder(catalog, private))]
    for module in _VIEWS:
        router.include_router(module.router, dependencies=bound)
    # The lineup builder's API (PLAN L2-A): JSON only, under /api/season/lineup/builder/.
    router.include_router(builder.router(), dependencies=bound)
    router.include_router(builder_page.router, dependencies=bound)  # its page (PLAN L3-A)
    # The redirects, after the views: a slashed address is redirected only where a view
    # answers the address without the slash.
    views = APIRouter()
    for module in _VIEWS:
        views.include_router(module.router)
    router.include_router(canon.router(lambda path: _answers(views, _sample(path)),
                                       private=private))

    @router.get(WARM_PATH, include_in_schema=False)
    async def season_warm(request: Request) -> JSONResponse:
        # Not here at all without the secret, or with another: the same 404 as any unknown
        # address, so the route does not say it exists.
        secret = (os.environ.get(WARM_SECRET) or "").strip()
        if not secret or not _authorised(request, secret):
            raise HTTPException(404, headers=http.headers("never", api=True))
        result = await warm.run(datetime.now(UTC), catalog)
        return http.json(result.to_json(), "never")

    return router
