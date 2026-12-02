"""X-01: while a match is in play, every table and every sentence built on one counts finished
results only, and the page names the match in play (Phase X, X0-SYNTHESIS section 3).

football-data.org's current standings count a match in play at its running result (X0-real-01,
2 December 2026: Barça P15, 42 points, under "Results in play aren't in the table until full
time", and the Real Madrid hero "6 points behind Barça" where the finished results give 3).
The site's own promise (``IN_PLAY_LINE``, PR 6.4 CP-8) and the root's decision U3 are the
settled table: worked out from finished results while the source's table counts a result the
held results don't show finished, the source's own again at full time.

Each test targets one way the in-play state could mislead a reader:

- the catalogue's table, and the JSON, counting the match in play (acceptance 1);
- the Competition page saying the opposite of what its table shows (acceptance 1);
- the Real Madrid hero's gap counting the match in play (acceptance 1);
- the derived table kept once the match is finished in the day resource (acceptance 2);
- the competition card's in-play score and "as of" behind Matches' (acceptance 3, real-11);
- the minutes after full time, while the source's table hasn't the result yet;
- a cold view spending more requests than its cap; a line the copy guard refuses.

Every club, id and result is invented (``season_v4``): no recorded reply (R7).
"""

from __future__ import annotations

import asyncio
import html
import re
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import season_v4 as v4
import season_wiki as wiki
from fastapi.testclient import TestClient

from galactico.domain.labels import scan_labels
from galactico.match_centre.feed import Snapshot
from galactico.match_centre.openfootball import OpenFootball
from galactico.match_centre.openligadb import OpenLigaDB
from galactico.match_centre.public import create_centre
from galactico.match_centre.season import catalog as catalog_module
from galactico.match_centre.season.budget import Budget, RequestBudget
from galactico.match_centre.season.catalog import PASSED_GATES
from galactico.match_centre.season.derive import DERIVED_ORDER
from galactico.match_centre.season.football_data import TABLE_ORDER, FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.views import competitions as view
from galactico.match_centre.season.views import competitions_copy as copy
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata

BROWSER = {"accept": "text/html,application/xhtml+xml"}
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""Friday 27 November 2026, 19:00 in Madrid: Norte v A FC is in play."""
TODAY = date(2026, 11, 27)
IN_PLAY = 100105
NAMED = "Norte v A FC is in play: the table counts finished matches only until full time."


def live_world() -> v4.World:
    """The sample world with a La Liga of four clubs whose leader is in play tonight, and a
    football-data.org that counts the match in play in its table (``live_table``).

    Finished: A FC 6 points (2 played), Real Madrid 4, Ribera 1, Norte 0. In play: Norte 0–1
    A FC. The source's table: A FC 9 points from 3; the finished results: 6 from 2, so Real
    Madrid are 2 points behind A FC, not 5."""
    world = v4.sample_world()
    world.available = 1000
    world.live_table = True
    world.matches["PD"] = [
        v4.match(100101, "2026-11-07T19:00:00Z", v4.A_FC, v4.NORTE, status="FINISHED",
                 result=(2, 0), half_time=(1, 0), matchday=1),
        v4.match(100102, "2026-11-08T19:00:00Z", v4.MADRID, v4.RIBERA, status="FINISHED",
                 result=(1, 1), half_time=(0, 0), matchday=1),
        v4.match(100103, "2026-11-14T19:00:00Z", v4.RIBERA, v4.A_FC, status="FINISHED",
                 result=(0, 1), half_time=(0, 0), matchday=2),
        v4.match(100104, "2026-11-15T19:00:00Z", v4.NORTE, v4.MADRID, status="FINISHED",
                 result=(0, 2), half_time=(0, 1), matchday=2),
        v4.match(IN_PLAY, "2026-11-27T17:30:00Z", v4.NORTE, v4.A_FC, status="IN_PLAY",
                 result=(0, 1), half_time=(0, 1), matchday=3),
        v4.match(100106, "2026-11-28T20:00:00Z", v4.RIBERA, v4.MADRID, status="TIMED",
                 matchday=3),
    ]
    return world


def _set(world: v4.World, match_id: int, *, status: str, result: tuple[int, int]) -> None:
    for listed in world.matches.values():
        for m in listed:
            if m["id"] == match_id:
                m["status"] = status
                m["score"]["fullTime"] = {"home": result[0], "away": result[1]}
                if status == "FINISHED":
                    m["score"]["winner"] = ("DRAW" if result[0] == result[1] else
                                            "HOME_TEAM" if result[0] > result[1] else
                                            "AWAY_TEAM")
                m["lastUpdated"] = "2026-11-27T19:55:00Z"


def _wiki(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    if params.get("action") == "parse":
        return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                         wiki.squad_html()))
    if params.get("rvprop") in ("timestamp|ids", "ids"):
        return httpx.Response(200, json=wiki.revision_stamp(1000020, "2026-11-25T22:52:44Z"))
    return httpx.Response(404)


class Clock:
    """A wall clock a test moves on."""

    def __init__(self, at: datetime = NOW) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def move(self, **delta: float) -> None:
        self.at += timedelta(**delta)


def app_for(world: v4.World, clock: Clock):
    football = FootballData("test-only", transport=world.transport(), now=clock, recheck=0,
                            budget=Budget(per_minute=1000, reserve=0))
    app = create_centre("Test", football=football)
    app.state.catalog.__init__(
        football=football, openfootball=app.state.catalog.openfootball,
        studio=app.state.catalog.studio,
        madrid=MadridSeason(transport=httpx.MockTransport(_wiki), clock=clock),
        wikidata=Wikidata(transport=httpx.MockTransport(lambda r: httpx.Response(404)),
                          clock=clock),
        infoboxes=Infoboxes(transport=httpx.MockTransport(lambda r: httpx.Response(404))),
        gates=PASSED_GATES, clock=clock)
    return app


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    async def empty(self, *args) -> Snapshot:
        return Snapshot([], NOW.isoformat())

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    monkeypatch.setattr(OpenFootball, "season", empty)
    monkeypatch.setattr(OpenLigaDB, "season", empty)


@pytest.fixture
def live():
    world, clock = live_world(), Clock()
    with TestClient(app_for(world, clock)) as client:
        client.world, client.clock = world, clock
        yield client


def page(client: TestClient, path: str) -> str:
    reply = client.get(path, headers=BROWSER, follow_redirects=False)
    assert reply.status_code == 200, (path, reply.status_code, reply.text[:300])
    return html.unescape(reply.text)


def finished_only(world: v4.World) -> dict[int, dict]:
    """Each La Liga club's row from the FINISHED (and AWARDED) results alone, by its id."""
    rows = v4.table_rows(world.matches["PD"], world.clubs["PD"])
    return {r["team"]["id"]: r for r in rows}


def figures(row: dict) -> tuple:
    """A served row's figures, in the source's field names."""
    return (row["played"], row["won"], row["drawn"], row["lost"], row["goals_for"],
            row["goals_against"], row["points"])


def expected(row: dict) -> tuple:
    return (row["playedGames"], row["won"], row["draw"], row["lost"], row["goalsFor"],
            row["goalsAgainst"], row["points"])


# ------------------------------------------------------------------ acceptance 1


def test_the_world_counts_the_match_in_play_as_the_source_does():
    world = live_world()
    counted = {r["team"]["id"]: r for r in v4.table_rows(world.matches["PD"],
                                                          world.clubs["PD"],
                                                          counting=v4.LIVE_COUNTED)}
    assert counted[v4.A_FC.id]["playedGames"] == 3 and counted[v4.A_FC.id]["points"] == 9
    assert finished_only(world)[v4.A_FC.id]["points"] == 6


def test_the_catalogues_table_counts_finished_results_while_a_match_is_in_play():
    world, clock = live_world(), Clock()
    app = app_for(world, clock)
    catalog = app.state.catalog

    async def read():
        await catalog.day(TODAY)  # today's resource, its lifetime a minute while live
        return await catalog.table("la-liga")

    found = asyncio.run(read())
    table = found.value
    assert table.derived is True and table.order == DERIVED_ORDER
    want = finished_only(world)
    for row in table.rows:
        assert (row.played, row.won, row.drawn, row.lost, row.goals_for, row.goals_against,
                row.points) == expected(want[row.team.fd_id])
    assert NAMED in found.freshness.lines


def test_the_page_shows_the_finished_table_and_names_the_match_in_play(live):
    text = page(live, "/competitions/la-liga")
    data = live.get("/api/season/competitions/la-liga").json()
    table = data["tables"][0]
    assert table["derived"] is True and table["order"] == DERIVED_ORDER
    want = finished_only(live.world)
    finished = {club.id: sum(1 for m in live.world.matches["PD"]
                             if m["status"] == "FINISHED"
                             and club.id in (m["homeTeam"]["id"], m["awayTeam"]["id"]))
                for club in live.world.clubs["PD"]}
    for row in table["rows"]:
        assert figures(row) == expected(want[row["team"]["fd_id"]])
        assert row["played"] == finished[row["team"]["fd_id"]]
    # The line names the match, once, under the table's head; never the opposite claim.
    assert text.count(NAMED) == 1
    assert copy.IN_PLAY_LINE not in text
    assert f'<p class="ui-order">{DERIVED_ORDER}</p>' in text
    assert data["note"] == NAMED
    assert scan_labels([NAMED, view.ABOUT_SETTLED]) == []
    assert view.ABOUT_SETTLED in text  # About states the rule


def test_the_real_madrid_hero_gives_the_gap_from_finished_results(live):
    page(live, "/competitions/la-liga")
    data = live.get("/api/season/teams/86-real-madrid").json()
    assert "2nd in La Liga, 2 points behind A FC" in data["answer"]
    assert "5 points" not in data["answer"]
    leagues = live.get("/api/season/competitions").json()
    liga = next(c for c in leagues["madrid"] if c["slug"] == "la-liga")
    assert liga["madrid"]["points"] == 4 and liga["madrid"]["position"] == 2


# ------------------------------------------------------------------ acceptance 2


def test_once_the_match_is_finished_the_sources_table_is_served_again():
    world, clock = live_world(), Clock()
    _set(world, IN_PLAY, status="FINISHED", result=(0, 2))
    with TestClient(app_for(world, clock)) as client:
        page(client, "/")  # the day resource holds the match FINISHED
        text = page(client, "/competitions/la-liga")
        data = client.get("/api/season/competitions/la-liga").json()
        table = data["tables"][0]
        assert table["derived"] is False and table["order"] == TABLE_ORDER
        counted = {r["team"]["id"]: r for r in v4.table_rows(world.matches["PD"],
                                                              world.clubs["PD"])}
        for row in table["rows"]:
            assert figures(row) == expected(counted[row["team"]["fd_id"]])
        assert data["note"] is None
        assert 'class="cp-note"' not in text
        assert "in play: the table counts" not in text and "has finished:" not in text
        assert copy.IN_PLAY_LINE not in text


def test_just_after_full_time_a_table_without_the_result_is_worked_out_here(live):
    # The source's table was read while the match was in play, at 0–1; it finishes 0–2. Until
    # the standings are read again (ten minutes after the finish), the table is worked out
    # from the finished results, and the page says why.
    page(live, "/competitions/la-liga")
    _set(live.world, IN_PLAY, status="FINISHED", result=(0, 2))
    live.clock.move(minutes=2)
    page(live, "/")  # Matches reads the day: the finish is seen
    text = page(live, "/competitions/la-liga")
    table = live.get("/api/season/competitions/la-liga").json()["tables"][0]
    assert table["derived"] is True
    a_fc = next(r for r in table["rows"] if r["team"]["fd_id"] == v4.A_FC.id)
    assert (a_fc["played"], a_fc["goals_for"], a_fc["points"]) == (3, 5, 9)
    line = ("Norte v A FC has finished: until the source’s table has its result, this table "
            "is worked out here from finished results.")
    assert text.count(line) == 1 and scan_labels([line]) == []
    live.clock.move(minutes=11)  # the standings are read again ten minutes after a finish
    data = live.get("/api/season/competitions/la-liga").json()
    assert data["tables"][0]["derived"] is False and data["note"] is None
    a_fc = next(r for r in data["tables"][0]["rows"] if r["team"]["fd_id"] == v4.A_FC.id)
    assert (a_fc["played"], a_fc["goals_for"], a_fc["points"]) == (3, 5, 9)


def test_a_table_the_source_has_not_counted_the_match_in_says_so_by_name():
    # A source table that doesn't count the match in play is the settled table already: it
    # is served, and the page names the match in play all the same.
    world, clock = live_world(), Clock()
    world.live_table = False
    with TestClient(app_for(world, clock)) as client:
        text = page(client, "/competitions/la-liga")
        table = client.get("/api/season/competitions/la-liga").json()["tables"][0]
        assert table["derived"] is False
        assert text.count(NAMED) == 1 and copy.IN_PLAY_LINE not in text


# ------------------------------------------------------------------ acceptance 3 (real-11)


def _live_cell(text: str, match_id: int) -> tuple[str, str]:
    """(the result, the "as of" instant) of the in-play row of match ``match_id``."""
    found = re.search(rf'<li class="ui-match-row" data-match="{match_id}-[^"]+".*?</li>', text,
                      re.S)
    assert found, f"no row for {match_id}"
    row = found.group(0)
    asof = re.search(r'ui-status-asof">as of <time[^>]*datetime="([^"]+)"', row)
    goals = re.findall(r'class="ui-match-row-goals"[^>]*>(\d+)<', row)
    assert asof and len(goals) == 2, row
    return "-".join(goals), asof.group(1)


def test_the_competition_card_is_as_fresh_as_matches_within_one_request_cycle(live):
    page(live, "/")
    page(live, "/competitions/la-liga")
    _set(live.world, IN_PLAY, status="IN_PLAY", result=(0, 2))
    live.clock.move(seconds=90)  # past the day resource's minute
    card = page(live, "/competitions/la-liga")
    matches = page(live, "/")
    assert _live_cell(card, IN_PLAY) == _live_cell(matches, IN_PLAY)
    assert _live_cell(card, IN_PLAY)[1].startswith("2026-11-27T18:01:30")


# ------------------------------------------------------------------ caps and copy


def test_a_cold_competition_view_keeps_its_cap_while_a_match_is_in_play():
    world, clock = live_world(), Clock()
    with TestClient(app_for(world, clock)) as client:
        page(client, "/competitions/la-liga")
        assert len(world.calls) <= view.COMPETITION_CAP
        clock.move(seconds=90)
        before = len(world.calls)
        page(client, "/competitions/la-liga")
        assert len(world.calls) - before <= view.COMPETITION_CAP
        assert any(c.startswith("/v4/matches?") for c in world.calls[before:])


def test_the_refresh_makes_no_request_a_view_has_no_room_for():
    world, clock = live_world(), Clock()
    app = app_for(world, clock)
    catalog = app.state.catalog

    async def read():
        with RequestBudget(0):
            await catalog.refresh_today()
            return RequestBudget.current().partial

    assert asyncio.run(read()) is False
    assert world.calls == []


def test_every_in_play_line_shape_passes_the_copy_guard():
    world = live_world()
    from galactico.match_centre.season.football_data import normalise_matches
    from galactico.match_centre.season.model import Match, from_json

    matches = [from_json(Match, m) for m in normalise_matches(
        v4.season_matches("PD", world.matches["PD"]), NOW.isoformat())]
    lines = []
    for n in range(1, 6):
        lines.append(catalog_module.in_play_line(matches[:n]))
        lines.append(catalog_module.settling_line(matches[:n]))
        lines.append(copy.counted_live_line(matches[:n]))
        lines.append(copy.in_play_short(matches[:n]))
    lines += [view.ON_A_DATE, view.ABOUT_MATCHDAYS, view.ABOUT_MATCHDAY_RULE]
    assert all(lines) and scan_labels(lines) == []


def test_on_a_phone_the_note_is_its_short_form_and_the_sentence_is_kept(live):
    text = live.get("/competitions/la-liga", headers=BROWSER).text
    note = re.search(r'<p class="cp-note" data-tone="live" data-short>(.*?)</p>', text)
    assert note, "the note carries its short form"
    long = re.search(r'<span class="cp-note-long">(.*?)</span>', note.group(1)).group(1)
    short = re.search(r'<span class="cp-note-short" aria-hidden="true">(.*?)</span>',
                      note.group(1)).group(1)
    assert html.unescape(long) == NAMED
    assert html.unescape(short) == "In play: Norte v A FC, not counted yet"
    # A table on a date stops before today: no in-play note on it. The page's answer is
    # still the latest table's, so its freshness line keeps the line, once.
    dated = page(live, "/competitions/la-liga?after=2026-11-10")
    assert 'class="cp-note"' not in dated and "not counted yet" not in dated
    assert dated.count(NAMED.rstrip(".")) == 1
