"""Outage and still-loading lines are never cached with full lifetimes (V1-A2-05, V2 G11).

A reply that prints a line saying a source is down, still loading or shown from a held copy
is served ``degraded`` (half a minute at the CDN, no stale-while-revalidate), whatever state
its view chose; the steady states (a list read only by the warm run, the opponent card's own
unread lists) keep their lifetimes. No network: the replies are built in process.
"""

from __future__ import annotations

import json

import pytest

from galactico.match_centre.builder import opponent as card
from galactico.match_centre.builder import routes as builder  # noqa: F401 (registers its lines)
from galactico.match_centre.builder import sentences as say
from galactico.match_centre.season import catalog, http
from galactico.match_centre.season.budget import DEFERRED_LINE

DOWN = [catalog.WIKI_DOWN, catalog.WIKI_STALE, catalog.REVISIONS_DOWN, DEFERRED_LINE,
        catalog.FD_FALLBACK, catalog.SCHEDULE_DOWN,
        "No league schedules could be loaded for this season.", "Feed unavailable.",
        say.OFF["scorers_unread"], "football-data.org didn’t answer just now."]
STATES = ["match_finished", "team", "competition", "today", "player", "search", "builder"]


@pytest.mark.parametrize("line", DOWN)
@pytest.mark.parametrize("state", STATES)
def test_each_outage_line_serves_the_reply_degraded(line, state):
    shown = line.rstrip(".")          # a freshness line drops its full stop
    for reply in (http.html(f"<p>{shown}</p>", state),
                  http.json({"freshness": {"lines": [line]}}, state)):
        cdn = reply.headers["vercel-cdn-cache-control"]
        assert cdn.startswith("s-maxage=30,") and "stale-while-revalidate" not in cdn, (
            line, state, cdn)


@pytest.mark.parametrize("line", [card.NO_SCORERS, card.NO_COACH,
                                  say.OFF["named_unread"]])
def test_a_steady_state_line_keeps_the_views_lifetime(line):
    reply = http.html(f"<p>{line}</p>", "builder")
    assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=3600,")


def test_a_404_and_a_503_keep_their_own_headers():
    missing = http.html(f"<p>{catalog.WIKI_DOWN}</p>", "missing", status=404)
    assert missing.headers["vercel-cdn-cache-control"].startswith("s-maxage=300,")
    down = http.json({"detail": catalog.WIKI_DOWN}, "degraded", status=503)
    assert "vercel-cdn-cache-control" not in down.headers
    assert json.loads(down.body)["detail"] == catalog.WIKI_DOWN
