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

DOWN = [catalog.WIKI_DOWN, catalog.WIKI_MATCH, catalog.WIKI_STALE, catalog.REVISIONS_DOWN,
        DEFERRED_LINE, catalog.FD_FALLBACK, catalog.SCHEDULE_DOWN,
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


# ------------------------------------------------------------------ X-05(a)


def _refusing_app(world):
    """The hosted app on ``world`` with Wikipedia answering 429 to every request, as it did
    on the night of 2 December 2026 (X0-real-03), and the free feeds answering empty."""
    from datetime import UTC, datetime

    import httpx

    from galactico.match_centre.public import create_centre
    from galactico.match_centre.season.budget import Budget
    from galactico.match_centre.season.football_data import FootballData
    from galactico.match_centre.season.infobox import Infoboxes
    from galactico.match_centre.season.wiki_season import MadridSeason
    from galactico.match_centre.season.wikidata import Wikidata

    now = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
    refuse = httpx.MockTransport(lambda r: httpx.Response(429, headers={"Retry-After": "60"}))
    football = FootballData("test-only", transport=world.transport(), now=lambda: now,
                            recheck=0, budget=Budget(per_minute=1000, reserve=0))
    app = create_centre("Test", football=football)
    app.state.catalog.__init__(
        football=football, openfootball=app.state.catalog.openfootball,
        studio=app.state.catalog.studio,
        madrid=MadridSeason(transport=refuse, clock=lambda: now),
        wikidata=Wikidata(transport=refuse, clock=lambda: now),
        infoboxes=Infoboxes(transport=refuse), gates=catalog.PASSED_GATES, clock=lambda: now)
    return app


@pytest.fixture
def quiet_feeds(monkeypatch):
    import httpx

    from galactico.match_centre.feed import Snapshot
    from galactico.match_centre.openfootball import OpenFootball
    from galactico.match_centre.openligadb import OpenLigaDB

    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    async def empty(self, *args) -> Snapshot:
        return Snapshot([], "2026-11-27T18:00:00+00:00")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    monkeypatch.setattr(OpenFootball, "season", empty)
    monkeypatch.setattr(OpenLigaDB, "season", empty)


def test_a_real_madrid_match_never_reads_as_one_no_source_names_while_wikipedia_refuses(
        quiet_feeds):
    import asyncio
    import html

    import season_v4 as v4
    from fastapi.testclient import TestClient

    from galactico.domain.labels import scan_labels
    from galactico.match_centre.season import goals as goal_rules

    world = v4.sample_world()
    world.available = 1000
    app = _refusing_app(world)
    view = asyncio.run(app.state.catalog.goals("100001-real-madrid-v-a-fc-2026-08-22"))
    lines = [c.line for c in view.coverage]
    assert goal_rules.NO_SOURCE not in lines
    assert lines == [goal_rules.WIKI_UNREAD] and view.freshness.partial
    assert scan_labels([goal_rules.WIKI_UNREAD]) == []
    with TestClient(_refusing_app(v4.sample_world())) as client:
        for key in ("100001-real-madrid-v-a-fc-2026-08-22",
                    "100003-ribera-v-real-madrid-2026-08-29"):
            reply = client.get(f"/matches/{key}", headers={"accept": "text/html"})
            assert reply.status_code == 200
            text = html.unescape(reply.text)
            assert "aren’t in the free sources this site reads" not in text.replace(
                "Line-ups, cards, substitutions and match statistics aren’t in the free "
                "sources this site reads", "")
            assert "don’t name the scorers" not in text
            assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=30,")
            # A league match's page says what the article leaves out of it, not cup ties.
            assert catalog.WIKI_DOWN.rstrip(".") not in text
            assert catalog.WIKI_MATCH.rstrip(".") in text
            assert scan_labels([catalog.WIKI_MATCH]) == []


@pytest.mark.xfail(strict=True, reason="needs X1-B's views/match.py diff, requests/X1-A1.md R1")
def test_the_match_page_shows_the_line_in_place_of_the_timeline(quiet_feeds):
    import html
    import re

    import season_v4 as v4
    from fastapi.testclient import TestClient

    from galactico.match_centre.season import goals as goal_rules

    with TestClient(_refusing_app(v4.sample_world())) as client:
        text = html.unescape(client.get("/matches/100001-real-madrid-v-a-fc-2026-08-22",
                                        headers={"accept": "text/html"}).text)
        goals = text[text.index('id="mp-goals"'):]
        goals = goals[:goals.index("</section>")]
        assert "No goals in this match." not in goals
        assert goal_rules.WIKI_UNREAD in re.sub(r"<[^>]+>", "", goals)


def test_another_clubs_match_with_no_source_still_says_so(quiet_feeds):
    import asyncio

    import season_v4 as v4

    from galactico.match_centre.season import goals as goal_rules

    world = v4.sample_world()
    world.available = 1000
    app = _refusing_app(world)
    view = asyncio.run(app.state.catalog.goals("100002-norte-v-ribera-2026-08-22"))
    assert [c.line for c in view.coverage] == [goal_rules.NO_SOURCE]
