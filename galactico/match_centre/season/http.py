"""The season replies' HTTP lifetimes, by state (PLATFORM 3.6, PLAN 3.6, B16).

Every season reply carries the lifetime of its state: how long the CDN keeps it
(``Vercel-CDN-Cache-Control``) and how long a browser does (``Cache-Control``). A page in
play is kept for seconds, a finished match for a day, and a reply served partial under the
request budget for half a minute with no stale-while-revalidate, so a crowd on a stale page
does not turn every view into a function run. Every public cacheable reply adds
``stale-if-error=86400``: a later 503 is never shown while the last good reply is a day old or
less. Three rules hold whatever the state:

- **No reply is ``private``.** The HTML is the same for every reader (anything per reader is
  the browser's, from ``localStorage``), so no lifetime here names it.
- **A 503 carries no lifetime** (``lifetime`` refuses one), so the CDN never keeps an outage.
- **Nothing is kept where the private feed is mounted**: its replies carry ``no-store`` and no
  CDN header (``local.py`` writes ``no-store`` on every reply of the private centre too).

Every reply under ``/api/season/`` also carries ``X-Robots-Tag: noindex`` (B16): its JSON and
fragments are page-shaped, for the pages, and not for search engines.

The states a view picks from its data are worked out here too (``day_state``,
``match_state``, ``listing_state``), from the reply's own statuses and kick-offs and the
clock, so a view never writes a lifetime of its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.exceptions import HTTPException

from ... import site_nav
from .model import Match, View

__all__ = [
    "Missing", "State", "LIFETIMES", "STALE_IF_ERROR", "NOINDEX", "NO_STORE", "SOON",
    "FINISHED_AFTER", "MATCH_LENGTH", "lifetime", "headers", "apply", "html", "json", "day_state",
    "match_state", "listing_state", "settled", "DEGRADED_LINES", "degrade_on",
]

State = Literal[
    "today_live", "today_soon", "today",
    "match_live", "match_soon", "match_scheduled", "match_recent", "match_finished",
    "competition_live", "competition", "team_live", "team",
    "player", "search", "following_page", "following_data", "builder",
    "live_fragment", "missing", "degraded", "never",
]

STALE_IF_ERROR = "stale-if-error=86400"
NOINDEX = "noindex"
NO_STORE = "no-store"

LIFETIMES: Mapping[str, tuple[str, str]] = {
    # The Matches page, HTML and JSON: a listed match in play; a kick-off within 2 h; else.
    "today_live": ("s-maxage=20, stale-while-revalidate=40", "max-age=0"),
    "today_soon": ("s-maxage=120, stale-while-revalidate=600", "max-age=0"),
    "today": ("s-maxage=600, stale-while-revalidate=3600", "max-age=0"),
    # A match: in play; to start within 2 h; scheduled; finished less than 3 h ago; finished.
    "match_live": ("s-maxage=20, stale-while-revalidate=40", "max-age=0"),
    "match_soon": ("s-maxage=120, stale-while-revalidate=3600", "max-age=0"),
    "match_scheduled": ("s-maxage=600, stale-while-revalidate=3600", "max-age=0"),
    "match_recent": ("s-maxage=600, stale-while-revalidate=3600", "max-age=0"),
    "match_finished": ("s-maxage=86400, stale-while-revalidate=604800", "max-age=300"),
    # A competition or a team: a match in play in it; else.
    "competition_live": ("s-maxage=60, stale-while-revalidate=120", "max-age=0"),
    "competition": ("s-maxage=900, stale-while-revalidate=3600", "max-age=0"),
    "team_live": ("s-maxage=60, stale-while-revalidate=120", "max-age=0"),
    "team": ("s-maxage=900, stale-while-revalidate=3600", "max-age=0"),
    "player": ("s-maxage=3600, stale-while-revalidate=86400", "max-age=300"),
    "search": ("s-maxage=3600, stale-while-revalidate=86400", "max-age=300"),
    # The Following page (the default list in the HTML), and its data GET (ids sorted, 30 at
    # most), which the browser asks for when the reader's list differs.
    "following_page": ("s-maxage=86400", "max-age=0"),
    "following_data": ("s-maxage=120, stale-while-revalidate=600", "max-age=0"),
    "builder": ("s-maxage=3600, stale-while-revalidate=86400", "max-age=0"),
    "live_fragment": ("s-maxage=15, stale-while-revalidate=30", "no-cache"),
    "missing": ("s-maxage=300", "max-age=60"),
    "degraded": ("s-maxage=30", "max-age=0"),
}
"""State -> (the CDN's lifetime before ``stale-if-error``, the browser's)."""

SOON = timedelta(hours=2)
"""A kick-off this close shortens a page's lifetime (PLATFORM 3.6: "within 2 h")."""
MATCH_LENGTH = timedelta(hours=2)
"""A declared rule: a match's finish is taken to be its kick-off plus two hours (the free feeds
state no finish time). Extra time and a shoot-out end later; the rule errs short."""
FINISHED_AFTER = timedelta(hours=3)
"""A finished match keeps the long lifetime once this long after its finish."""

_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_UPCOMING = frozenset({"TIMED", "SCHEDULED"})


def lifetime(state: str, *, status: int = 200, private: bool = False) -> dict[str, str]:
    """The cache headers of a reply in ``state`` with HTTP status ``status``.

    ``never`` (the warm run) and a private feed's replies are ``no-store`` with no CDN header;
    a 5xx reply carries none at all, so the CDN serves the last good reply (``stale-if-error``)
    and never keeps the outage."""
    if status >= 500:
        return {}
    if private or state == "never":
        return {"Cache-Control": NO_STORE}
    if state not in LIFETIMES:
        raise ValueError(f"{state!r} is not a reply state; states are {sorted(LIFETIMES)}")
    cdn, browser = LIFETIMES[state]
    return {"Cache-Control": browser, "Vercel-CDN-Cache-Control": f"{cdn}, {STALE_IF_ERROR}"}


def headers(state: str, *, api: bool = False, status: int = 200,
            private: bool = False) -> dict[str, str]:
    """``lifetime`` plus ``X-Robots-Tag: noindex`` for a reply under ``/api/season/`` (``api``,
    B16), whatever its status."""
    found = lifetime(state, status=status, private=private)
    if api:
        found["X-Robots-Tag"] = NOINDEX
    return found


def apply(response: Response, state: str, *, api: bool = False,
          private: bool = False) -> Response:
    """``response`` with the headers of ``state`` set (and none of another state left)."""
    for name in ("Cache-Control", "Vercel-CDN-Cache-Control", "CDN-Cache-Control"):
        if name in response.headers:
            del response.headers[name]
    for name, value in headers(state, api=api, status=response.status_code,
                               private=private).items():
        response.headers[name] = value
    return response


def html(markup: str, state: str, *, status: int = 200, api: bool = False,
         private: bool = False) -> HTMLResponse:
    """A page or a fragment (``api``: under ``/api/season/``) with its state's headers; a
    reply that prints a source-down or still-loading line is ``degraded`` (V1-A2-05)."""
    state = _state_of(markup, state, status)
    return HTMLResponse(markup, status_code=status,
                        headers=headers(state, api=api, status=status, private=private))


def json(payload: object, state: str, *, status: int = 200,
         private: bool = False) -> JSONResponse:
    """A ``/api/season/*`` JSON reply with its state's headers and ``noindex``; degraded as
    ``html`` is."""
    response = JSONResponse(payload, status_code=status)
    state = _state_of(bytes(response.body).decode("utf-8", "replace"), state, status)
    for name, value in headers(state, api=True, status=status, private=private).items():
        response.headers[name] = value
    return response


# ------------------------------------------------------------------ the designed 404


class Missing(HTTPException):
    """An entity page's designed 404 (PR 5.2): ``kind`` is ``club``, ``player``, ``match``,
    ``competition`` or ``not_covered`` (a competition the sources this site reads do not
    reach). A browser gets the site's page with the variant's heading and sentence
    (``errors.missing_page``, ``site_nav.not_found``); any other client, and every reply under
    ``/api/``, gets ``{"detail": <the sentence>}``, ``noindex`` where ``api``. Either carries
    the designed 404's lifetime (none where the private feed is mounted, ``private``)."""

    def __init__(self, kind: str, *, api: bool = False, private: bool = False) -> None:
        if kind not in site_nav.ENTITY_MISSING:
            raise ValueError(f"{kind!r} is not an entity 404; kinds are "
                             f"{sorted(site_nav.ENTITY_MISSING)}")
        super().__init__(404, detail=site_nav.ENTITY_MISSING[kind][1],
                         headers=headers("missing", api=api, status=404, private=private))
        self.kind = kind


# ------------------------------------------------------------------ states from the data


def _instant(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value.astimezone(UTC) if value.tzinfo is not None else None


def _soon(match: Match, now: datetime) -> bool:
    kickoff = _instant(match.kickoff_utc)
    return (match.status in _UPCOMING and kickoff is not None
            and now <= kickoff <= now + SOON)


def settled(view: View, state: str) -> str:
    """``state``, or ``degraded`` where the view was served partial under the budget."""
    return "degraded" if view.freshness.partial else state


DEGRADED_LINES: set[str] = set()
"""The lines that say a source is down, still loading or shown from a held copy (V1-A2-05):
a reply that prints any of them is served ``degraded`` (half a minute at the CDN, no
stale-while-revalidate), whatever the view chose, so "right now" and "in a minute" stay true.
Each module that writes such a line registers it (``degrade_on``); a steady state, such as a
list that is read only by the warm run, is not one of them."""
_KEEP = frozenset({"missing", "degraded", "never", "live_fragment"})


def degrade_on(*lines: str) -> None:
    """Register lines whose presence in a reply serves it ``degraded``."""
    # A page's freshness line drops a sentence's full stop: the line is looked for without it.
    DEGRADED_LINES.update(line.rstrip(".") for line in lines if line)


def _state_of(body: str, state: str, status: int) -> str:
    """``degraded`` where a 200 reply prints a registered line (``DEGRADED_LINES``)."""
    if status != 200 or state in _KEEP:
        return state
    return "degraded" if any(line in body for line in DEGRADED_LINES) else state


def day_state(matches: Iterable[Match], now: datetime) -> str:
    """The Matches page's state: a listed match in play; a kick-off within two hours; else."""
    listed = list(matches)
    if any(m.status in _LIVE for m in listed):
        return "today_live"
    if any(_soon(m, now) for m in listed):
        return "today_soon"
    return "today"


def match_state(match: Match, now: datetime) -> str:
    """A match page's state (PLATFORM 3.6): in play; to start within two hours; finished more
    than three hours ago (``MATCH_LENGTH`` after its kick-off, then ``FINISHED_AFTER``);
    finished more recently; otherwise scheduled (postponed, cancelled and the rest too)."""
    if match.status in _LIVE:
        return "match_live"
    if _soon(match, now):
        return "match_soon"
    if match.status in ("FINISHED", "AWARDED"):
        kickoff = _instant(match.kickoff_utc)
        if kickoff is None or now >= kickoff + MATCH_LENGTH + FINISHED_AFTER:
            return "match_finished"
        return "match_recent"
    return "match_scheduled"


def listing_state(kind: Literal["competition", "team"], matches: Iterable[Match]) -> str:
    """A competition's or a team's state: ``<kind>_live`` while one of its matches is in play."""
    if kind not in ("competition", "team"):
        raise ValueError(f"{kind!r} is not a listing kind")
    return f"{kind}_live" if any(m.status in _LIVE for m in matches) else kind
