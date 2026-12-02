"""The Matches page (PLAN P1-A, PR 6.1): ``season/views/matches.py`` and its copy.

Each test targets one way the home page could mislead, leak, overspend or break an old link:

- a sentence with a number the reply does not carry (MH-2), a banned word (R3), or a "last
  time out" read from a match on or after the day it speaks of (R9);
- a list in an order the page does not print, or one that changes with the upstream order
  (MH-3, MH-4); a status word other than PR 4.4's, or a minute anywhere (MH-5);
- an in-play row without its "as of", a page that polls with nothing in play (MH-6, G-11);
- a crest, an image or a club colour (MH-7); a row that does not open its match (MH-8);
- a Following section that is not Real Madrid by default, or not the reader's list in the
  panel (MH-10); a cold view over its one football-data.org request (MH-11, PLAN 3.6);
- a keyless app that names a key or credits football-data.org (MH-12); a page with its data
  and without the attribution (MH-13);
- an old address that no longer opens (MH-14), the private board served by the hosted app,
  or not served byte for byte where the private feed is mounted (B9);
- a next match named from a schedule read in part (R8).

football-data.org is ``season_v4``'s invented world behind ``httpx.MockTransport``;
OpenFootball, OpenLigaDB and Wikipedia are invented rows and articles. Nothing reads a
recorded reply or the network; every number asserted comes from those builders.
"""

from __future__ import annotations

import ast
import asyncio
import html
import random
import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import season_v4 as v4
import season_wiki as wiki
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient

from galactico import site_nav
from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre import routes as centre_routes
from galactico.match_centre.api_football import ApiFootball
from galactico.match_centre.feed import Snapshot
from galactico.match_centre.kickoff import from_utc
from galactico.match_centre.openfootball import OpenFootball
from galactico.match_centre.openligadb import OpenLigaDB
from galactico.match_centre.public import create_centre
from galactico.match_centre.season import markup as ui
from galactico.match_centre.season.budget import DEFERRED_LINE, Budget
from galactico.match_centre.season.catalog import WIKI_DOWN, Catalog
from galactico.match_centre.season.football_data import FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.keys import MADRID_KEY
from galactico.match_centre.season.model import GoalEvent, Match, Side, SourceRef, TeamRef
from galactico.match_centre.season.views import matches
from galactico.match_centre.season.views import matches_copy as copy
from galactico.match_centre.season.wiki_season import MADRID_REF, MadridSeason
from galactico.match_centre.season.wikidata import Wikidata
from galactico.match_centre.studio import Studio, parse_roster

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""Friday 27 November 2026, 19:00 in Madrid: the sample world's today."""
TODAY = date(2026, 11, 27)
BROWSER = {"accept": "text/html,application/xhtml+xml"}
FD_ATTRIBUTION = "Football data provided by the Football-Data.org API"


def run(coroutine):
    return asyncio.run(coroutine)


# ------------------------------------------------------------------ invented sources


OF_NAMES = {86: "Real Madrid CF", 90001: "A FC", 90002: "Norte CF",
            90003: "Ribera Unión Deportiva"}


def of_rows(matches_: list[dict]) -> list[dict]:
    """The world's La Liga as OpenFootball writes it: local date and time, its own names,
    every result the world has (the keyless app's rows)."""
    rows = []
    for m in matches_:
        if m["homeTeam"]["id"] not in OF_NAMES or m["awayTeam"]["id"] not in OF_NAMES:
            continue
        local = from_utc(datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00")), "CET")
        row = {"round": f"Matchday {m['matchday']}", "date": local.date().isoformat(),
               "time": f"{local:%H:%M}", "team1": OF_NAMES[m["homeTeam"]["id"]],
               "team2": OF_NAMES[m["awayTeam"]["id"]]}
        if m["status"] == "FINISHED":
            row["score"] = {"ft": [m["score"]["fullTime"]["home"],
                                   m["score"]["fullTime"]["away"]]}
        rows.append(row)
    return rows


def ol_goal(goal_id, home, away, minute, name, *, own=False):
    return {"goalID": goal_id, "scoreTeam1": home, "scoreTeam2": away, "matchMinute": minute,
            "goalGetterID": goal_id + 100, "goalGetterName": name, "isPenalty": False,
            "isOwnGoal": own, "isOvertime": False}


OL_IDS = {"Real Madrid": 1, "Test Roma": 2, "Test Porto": 3, "Nord Kickers 1904": 4}


def ol_record(match_id, utc, home, away, matchday, result=None, goals=()):
    return {"matchID": match_id, "matchDateTimeUTC": utc,
            "group": {"groupName": f"{matchday}. Spieltag", "groupOrderID": matchday,
                      "groupID": matchday},
            "team1": {"teamId": OL_IDS[home], "teamName": home},
            "team2": {"teamId": OL_IDS[away], "teamName": away},
            "matchIsFinished": result is not None,
            "matchResults": ([{"resultTypeID": 2, "pointsTeam1": result[0],
                               "pointsTeam2": result[1]}] if result else []),
            "goals": list(goals)}


UCL = [
    ol_record(11, "2026-09-16T19:00:00Z", "Real Madrid", "Test Roma", 1, (2, 0), [
        ol_goal(1, 1, 0, 8, "K. Delantero"), ol_goal(2, 2, 0, 77, "N. Enlace")]),
    ol_record(13, "2026-11-24T20:00:00Z", "Test Roma", "Real Madrid", 2, (1, 3), [
        ol_goal(5, 1, 0, 20, "R. Uno"), ol_goal(6, 1, 1, 25, "K. Delantero"),
        ol_goal(7, 1, 2, 51, "N. Enlace"), ol_goal(8, 1, 3, 88, "R. Dos", own=True)]),
    ol_record(14, "2026-11-27T17:45:00Z", "Test Porto", "Test Roma", 2, None, [
        ol_goal(9, 0, 1, 30, "R. Uno")]),
]


def mediawiki(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    if request.url.host == "www.wikidata.org":
        return httpx.Response(200, json=wiki.entities_labels({}))
    if params.get("action") == "parse":
        return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                         wiki.squad_html()))
    if params.get("prop") == "pageprops":
        return httpx.Response(200, json=wiki.pageprops_reply({}))
    if params.get("rvprop") in ("timestamp|ids", "ids"):
        return httpx.Response(200, json=wiki.revision_stamp(1000020, "2026-11-25T22:52:44Z"))
    if params.get("rvprop") == "content":
        return httpx.Response(200, json=wiki.articles_reply({}))
    return httpx.Response(404)


@pytest.fixture(autouse=True)
def invented(monkeypatch):
    """Every upstream is invented; a request that would leave the process fails the test."""
    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    state = SimpleNamespace(world=v4.sample_world())
    state.world.available = 1000

    async def of_season(self, code, year):
        if code == "es.1" and year == 2026:
            return Snapshot(of_rows(state.world.matches["PD"]), NOW.isoformat())
        return Snapshot([], NOW.isoformat())

    async def ol_season(self, shortcut, year):
        return Snapshot(UCL if (shortcut, year) == ("ucl", 2026) else [], NOW.isoformat())

    roster = parse_roster(wiki.squad_html())

    async def squad(self, day):
        return Snapshot([dict(row) for row in roster], NOW.isoformat())

    monkeypatch.setattr(OpenFootball, "season", of_season)
    monkeypatch.setattr(OpenLigaDB, "season", ol_season)
    monkeypatch.setattr(Studio, "squad", squad)
    return state


def catalog_for(world: v4.World | None, *, clock=lambda: NOW, wiki=None) -> Catalog:
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=clock,
                                recheck=0, budget=Budget(per_minute=1000, reserve=0))
    transport = httpx.MockTransport(wiki or mediawiki)
    return Catalog(football=football, openfootball=OpenFootball(),
                   madrid=MadridSeason(transport=transport, clock=clock),
                   wikidata=Wikidata(transport=transport, clock=clock),
                   infoboxes=Infoboxes(transport=transport), clock=clock)


def app_for(monkeypatch, world: v4.World | None, *, private=None, wiki=None) -> TestClient:
    """The hosted app (or the private centre) on the invented sources and the fixed clock
    (``wiki``: another MediaWiki handler, e.g. one that refuses)."""
    def season_catalog(public, studio, football):
        catalog = catalog_for(None, wiki=wiki)
        catalog.football = football
        catalog.openfootball = public
        catalog.openligadb = public.ligadb
        return catalog

    monkeypatch.setattr(centre_routes, "season_catalog", season_catalog)
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=lambda: NOW,
                                recheck=0, budget=Budget(per_minute=1000, reserve=0))
    return TestClient(create_centre("Stub", private=private, football=football))


def warm(client: TestClient, path: str = "/", times: int = 5) -> None:
    """A cold Matches view reads one more resource per view; five views read them all."""
    for _ in range(times):
        client.get(path, headers=BROWSER)


def main_of(page: str) -> str:
    return page[page.index('<main id="main"'):page.index("</main>")]


def numbers(text: str) -> list[str]:
    return [str(int(n)) for n in re.findall(r"\d+", text)]


def flat(value) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(flat(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(flat(v) for v in value)) if value else set()
    return set(numbers(str(value))) if value is not None else set()


def set_match(world: v4.World, code: str, match_id: int, **changes) -> None:
    listed = world.matches[code]
    for n, m in enumerate(listed):
        if m["id"] == match_id:
            home = next(c for c in [*v4.__dict__.values()] if isinstance(c, v4.Club)
                        and c.id == m["homeTeam"]["id"])
            away = next(c for c in [*v4.__dict__.values()] if isinstance(c, v4.Club)
                        and c.id == m["awayTeam"]["id"])
            args = dict(code=code, status=m["status"], matchday=m["matchday"],
                        stage=m["stage"])
            args.update(changes)
            utc = args.pop("utc", m["utcDate"])
            listed[n] = v4.match(match_id, utc, home, away, **args)
            return
    raise KeyError(match_id)


# ------------------------------------------------------------------ MH-1, MH-3: the page


def test_the_first_view_is_whole_in_the_html_with_sections_in_order(monkeypatch, invented):
    """MH-1 and MH-3: no browser request is needed to see the day, and the sections run date
    strip, filter strip, In play now, Following, the groups, the order line, freshness,
    About (closed)."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        reply = client.get("/", headers=BROWSER)
    assert reply.status_code == 200
    page = main_of(reply.text)
    assert page.count("<h1>") == 1 and "<h1>Matches</h1>" in page
    marks = ['<p class="page-answer">', 'class="mh-dates"', 'class="ui-tablist mh-tabs"',
             'class="mh-live"', 'id="mh-following"', 'data-competition="la-liga"',
             'data-competition="champions-league"', 'data-competition="premier-league"',
             f'<p class="ui-order">{html.escape(copy.ORDER, quote=True)}</p>',
             'class="page-freshness"', '<details class="ui-disclosure page-about">']
    at = [page.index(mark) for mark in marks]
    assert at == sorted(at), [m for m, a in zip(marks, at, strict=True)]
    assert "<details class=\"ui-disclosure page-about\" open" not in page
    # Every match of the day is a row in the HTML: three listed, the in-play two as cards too.
    rows = re.findall(r'<li class="ui-match-row" data-match="([^"]+)"', page)
    assert sorted(set(rows)) == sorted({"100007-ribera-v-a-fc-2026-11-27",
                                        "200004-test-porto-v-test-roma-2026-11-27",
                                        "300003-test-city-v-test-albion-2026-11-27"})
    assert page.count('class="ui-match-card"') == 2


def test_in_play_now_is_absent_when_nothing_is_in_play_and_nothing_polls(monkeypatch,
                                                                           invented):
    """MH-3, MH-6, G-11: a past day holds nothing in play, so no strip and no ``data-live``."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        page = main_of(client.get("/?day=2026-11-24", headers=BROWSER).text)
    assert 'class="mh-live"' not in page and "data-live" not in page
    assert "In play (" not in page


def test_a_row_in_play_says_as_of_and_the_list_polls_its_own_fragment(monkeypatch, invented):
    """MH-6: "as of" the snapshot's time (19:00 in Madrid), the list marked live with the
    fragment's address and the results the page showed."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        page = main_of(client.get("/", headers=BROWSER).text)
    assert 'as of <time datetime="2026-11-27T18:00:00Z" data-local="time">19:00</time>' in page
    board = re.search(r'<div class="mh-board" id="mh-board"([^>]*)>', page)[1]
    assert "data-live" in board and 'data-poll-ms="60000"' in board
    poll = html.unescape(re.search(r'data-poll-from="([^"]+)"', board)[1])
    assert poll.startswith("/api/season/day/live?day=2026-11-27")
    assert "100007-ribera-v-a-fc-2026-11-27~1-0" in poll


# ------------------------------------------------------------------ MH-2: the answer


@pytest.mark.parametrize("day", ["", "?day=2026-11-24", "?day=2026-11-28", "?day=2026-12-01",
                                 "?day=2026-08-22"])
def test_the_answer_comes_first_its_numbers_are_the_replys_and_its_words_are_clean(
        monkeypatch, invented, day):
    with app_for(monkeypatch, invented.world) as client:
        warm(client, "/" + day)
        page = client.get("/" + day, headers=BROWSER).text
        data = client.get("/api/season/day" + day).json()
    main = main_of(page)
    h1 = main.index("<h1>Matches</h1>")
    assert main[h1:].split("</h1>", 1)[1].lstrip().startswith('<p class="page-answer">')
    shown = html.unescape(re.search(r'<p class="page-answer">(.*?)</p>', main, re.S)[1])
    assert shown == data["answer"] and shown
    assert scan_labels([shown]) == []
    assert set(numbers(shown)) <= flat(data["answer_fields"]), (shown, data["answer_fields"])


def test_each_answer_shape_says_what_the_world_holds(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        said = {day: client.get(f"/api/season/day?day={day}").json()["answer"]
                for day in ("2026-11-27", "2026-11-24", "2026-11-28", "2026-12-01",
                            "2026-08-22", "2026-11-01")}
    assert said["2026-11-27"] == ("No Real Madrid match on Friday 27 November; they play Norte "
                                  "at home in La Liga on Saturday 28 November at 21:00 Madrid "
                                  "time.")
    assert said["2026-11-24"] == ("On Tuesday 24 November, Real Madrid beat Test Roma 3–1 "
                                  "away in the Champions League; Kai Delantero and Nico Enlace "
                                  "scored, with an own goal.")
    assert said["2026-11-28"] == ("Real Madrid play Norte at home in La Liga on Saturday 28 "
                                  "November at 21:00 Madrid time; last time out they beat Test "
                                  "Roma 3–1 in the Champions League.")
    assert said["2026-12-01"] == ("No Real Madrid match on Tuesday 1 December; they play Norte "
                                  "away in La Liga on Sunday 6 December, the kick-off time to "
                                  "be confirmed.")
    assert said["2026-08-22"].startswith("On Saturday 22 August, Real Madrid beat A FC 3–1 at "
                                         "home in La Liga")
    # Their next match after a past day is one they played: said as played.
    assert said["2026-11-01"] == ("Real Madrid’s La Liga match at A FC on Sunday 1 November is "
                                  "postponed, as the source reports; next, on Tuesday 24 "
                                  "November, they beat Test Roma 3–1 away in the Champions "
                                  "League.")


def test_last_time_out_reads_only_days_before_the_day(monkeypatch, invented):
    """R9 poison: a Madrid result dated after the day, a heavy defeat, changes nothing."""
    invented.world.matches["CL"].append(v4.match(
        200099, "2026-11-30T20:00:00Z", v4.NORD, v4.MADRID, code="CL", status="FINISHED",
        result=(5, 0), half_time=(3, 0), matchday=3, stage="LEAGUE_STAGE"))
    with app_for(monkeypatch, invented.world) as client:
        warm(client, "/?day=2026-11-28")
        data = client.get("/api/season/day?day=2026-11-28").json()
    assert "last time out they beat Test Roma 3–1" in data["answer"]
    assert data["answer_fields"]["last"]["match"].startswith("200003-")


def test_a_schedule_read_in_part_names_no_next_match(monkeypatch, invented):
    """R8: with Real Madrid's season deferred by the budget, the answer names no next match
    (it would name the wrong one) and the rail holds none; the page says it is partial."""
    with app_for(monkeypatch, invented.world) as client:
        reply = client.get("/", headers=BROWSER)
        data = client.get("/api/season/day").json()
    page = main_of(reply.text)
    assert data["answer"] == "No Real Madrid match on Friday 27 November."
    assert "Real Madrid next" not in page
    assert html.escape(DEFERRED_LINE.rstrip("."), quote=True) in page
    assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=30,")


def wikipedia_refuses(request: httpx.Request) -> httpx.Response:
    """Wikipedia answering 429 to every request, as it did from this sandbox on 1 December
    (V4-04); Wikidata still answers."""
    if request.url.host == "en.wikipedia.org":
        return httpx.Response(429, headers={"Retry-After": "35"}, text="Too many requests.")
    return mediawiki(request)


def test_while_wikipedia_refuses_matches_names_the_next_league_match_and_keeps_the_card(
        monkeypatch, invented):
    """V4-04: with Wikipedia refusing, only Real Madrid's two cups (whose ties only Wikipedia
    lists) are unread. The answer still names their next La Liga or Champions League match,
    in words that say that is all it looked at (R8: a cup tie could come first), the rail
    keeps "Real Madrid next", and the freshness line says the cup ties are left out. Nothing
    is said about their last result, which a cup tie could also be."""
    with app_for(monkeypatch, invented.world, wiki=wikipedia_refuses) as client:
        warm(client)
        reply = client.get("/", headers=BROWSER)
        data = client.get("/api/season/day").json()
    assert reply.status_code == 200
    page = main_of(reply.text)
    assert data["answer"] == (
        "No Real Madrid match on Friday 27 November; next in La Liga or the Champions League, "
        "they play Norte at home in La Liga on Saturday 28 November at 21:00 Madrid time.")
    assert data["answer_fields"]["next"]["day"] == "2026-11-28"
    assert data["answer_fields"]["next"]["scope"] == ["la-liga", "champions-league"]
    assert "last" not in data["answer_fields"]
    assert html.escape(data["answer"], quote=False) in html.unescape(page) or (
        data["answer"] in html.unescape(page))
    assert copy.RAIL_NEXT in page and 'class="season-section mh-rail-next"' in page
    assert data["rail"]["match"] is not None
    freshness = re.search(r'<p class="page-freshness"[^>]*>(.*?)</p>', page, re.S).group(1)
    assert WIKI_DOWN.rstrip(".") in html.unescape(freshness)
    assert html.unescape(freshness).count(WIKI_DOWN.rstrip(".")) == 1
    assert not scan_labels([data["answer"]])
    # The same day with Wikipedia answering: the whole schedule, so no scope words.
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        whole = client.get("/api/season/day").json()
    assert whole["answer"] == (
        "No Real Madrid match on Friday 27 November; they play Norte at home in La Liga on "
        "Saturday 28 November at 21:00 Madrid time.")
    assert "scope" not in whole["answer_fields"]["next"]


def test_the_next_match_is_named_from_part_of_the_schedule_only_where_just_the_cups_are_unread():
    """V4-04's limit (R8): the scope is the competitions read, and only where the sole seasons
    unread are the Madrid-only cups and no season read is partial; a league season unread, or
    one read in part, names no next match, as before."""
    whole = SimpleNamespace(freshness=SimpleNamespace(partial=False))
    partial = SimpleNamespace(freshness=SimpleNamespace(partial=True))

    def reads(read, unread, seasons=None):
        return matches.Reads(day=None, seasons=seasons or [whole] * len(read),
                             whole=not unread, read=list(read), unread=list(unread))

    assert reads(["la-liga", "champions-league"], ["copa-del-rey", "supercopa"]).scope == (
        "la-liga", "champions-league")
    assert reads(["la-liga"], ["copa-del-rey", "supercopa"]).scope == ("la-liga",)
    assert reads(["la-liga", "champions-league", "copa-del-rey", "supercopa"], []).scope is None
    assert reads(["champions-league", "copa-del-rey", "supercopa"], ["la-liga"]).scope is None
    assert reads(["la-liga", "champions-league"], ["copa-del-rey"],
                 seasons=[whole, partial]).scope is None
    assert reads([], ["copa-del-rey", "supercopa"]).scope is None
    assert copy.scope_words(("la-liga", "champions-league")) == (
        "La Liga or the Champions League")
    assert copy.scope_words(("la-liga",)) == "La Liga"


# ------------------------------------------------------------------ copy shapes (R3)


def team(key: str, name: str, plate: str, fd_id: int | None = None) -> TeamRef:
    return TeamRef(key=key, fd_id=fd_id, name=name, short=name, plate=plate)


NORTE = team("90002-norte", "Norte", "NOR", 90002)
SRC = (SourceRef("football_data_org", "2026-11-27T18:00:00Z", None, None, None),)


def game(status: str, *, home=MADRID_REF, away=NORTE, result=(None, None),
         kickoff="2026-11-27T20:00:00Z", competition="la-liga", duration="REGULAR",
         winner=None, key="1-real-madrid-v-norte-2026-11-27") -> Match:
    return Match(key=key, fd_id=1, legacy_keys=(), competition=competition, season="2026/27",
                 stage="REGULAR_SEASON", matchday=4, group=None, kickoff_utc=kickoff,
                 kickoff_confirmed=True, status=status, home=home, away=away,
                 result=Side(*result), half_time=Side(None, None), duration=duration,
                 winner=winner, referee=None, ground=None, attendance=None, report_url=None,
                 source_updated=None, sources=SRC)


def goal(side: str, scorer: str, *, own: bool = False) -> GoalEvent:
    return GoalEvent(match="1-real-madrid-v-norte-2026-11-27", side=side, minute=None,
                     added=None, scorer=scorer, scorer_key=None, penalty=False,
                     own_goal=own, running=None, sources=SRC)


def say(on_day, *, events=None, next_=None, last=None, day=TODAY, asof="20:41"):
    return copy.answer(day, TODAY, on_day=on_day, events=events, next_=next_, last=last,
                       asof=asof, is_madrid=lambda t: t.key == MADRID_KEY,
                       day_of=lambda m: date.fromisoformat(m.key[-10:]),
                       clock_of=lambda m: ui.madrid_clock(m.kickoff_utc))


SHAPES = {
    "in play": (say(game("IN_PLAY", result=(1, 0))),
                "Real Madrid are playing Norte at home in La Liga: 1–0, as of 20:41 Madrid "
                "time."),
    "paused away": (say(game("PAUSED", home=NORTE, away=MADRID_REF, result=(1, 2))),
                    "Real Madrid are playing Norte away in La Liga: 2–1, paused as of 20:41 "
                    "Madrid time."),
    "won, named": (say(game("FINISHED", result=(2, 0)), events=[
        goal("home", "Kai Delantero"), goal("home", "Kai Delantero")]),
        "Real Madrid beat Norte 2–0 at home in La Liga today; Kai Delantero (2) scored."),
    "won, an own goal": (say(game("FINISHED", result=(2, 1)), events=[
        goal("home", "Nico Enlace"), goal("away", "Bruno Brisa"),
        goal("home", "Ciro Brisa", own=True)]),
        "Real Madrid beat Norte 2–1 at home in La Liga today; Nico Enlace scored, with an own "
        "goal."),
    "drew away, not all named": (say(game("FINISHED", home=NORTE, away=MADRID_REF,
                                          result=(1, 1)), events=[goal("away", "")]),
                                 "Real Madrid drew 1–1 at Norte in La Liga today."),
    "lost at home": (say(game("FINISHED", result=(0, 1)), events=[]),
                     "Real Madrid lost 0–1 to Norte at home in La Liga today."),
    "on penalties": (say(game("FINISHED", competition="copa-del-rey", result=(1, 1),
                              duration="PENALTY_SHOOTOUT", winner="HOME_TEAM")),
                     "Real Madrid drew 1–1 with Norte at home in the Copa del Rey today and "
                     "won on penalties."),
    "awarded": (say(game("AWARDED", result=(0, 3), home=NORTE, away=MADRID_REF)),
                "Real Madrid’s La Liga match with Norte today was awarded to Real Madrid, "
                "3–0, as the source reports."),
    "to play": (say(game("TIMED"), last=game("FINISHED", home=NORTE, away=MADRID_REF,
                                             result=(1, 3), competition="champions-league",
                                             key="2-norte-v-real-madrid-2026-11-24")),
                "Real Madrid play Norte at home in La Liga today at 21:00 Madrid time; last "
                "time out they beat Norte 3–1 in the Champions League."),
    "time to come": (say(game("SCHEDULED")),
                     "Real Madrid play Norte at home in La Liga today, the kick-off time to be "
                     "confirmed."),
    "suspended": (say(game("SUSPENDED")),
                  "Real Madrid’s La Liga match at home to Norte today is suspended, as the "
                  "source reports."),
    "none, next": (say(None, next_=game("TIMED", key="3-real-madrid-v-norte-2026-12-02",
                                        kickoff="2026-12-02T20:00:00Z")),
                   "No Real Madrid match on Friday 27 November; they play Norte at home in La "
                   "Liga on Wednesday 2 December at 21:00 Madrid time."),
    "none, next played": (say(None, day=date(2026, 11, 20), next_=game(
        "FINISHED", result=(2, 0), key="4-real-madrid-v-norte-2026-11-22")),
        "No Real Madrid match on Friday 20 November; next, on Sunday 22 November, they beat "
        "Norte 2–0 at home in La Liga."),
    "none": (say(None), "No Real Madrid match on Friday 27 November."),
}


@pytest.mark.parametrize("shape", list(SHAPES))
def test_every_answer_shape_reads_as_written_and_passes_the_copy_guard(shape):
    answer, expected = SHAPES[shape]
    assert answer.sentence == expected
    assert scan_labels([answer.sentence]) == []
    assert set(numbers(answer.sentence)) <= flat(answer.fields), answer.fields


def test_every_label_and_line_of_the_page_passes_the_copy_guard():
    lines = [value for name, value in vars(copy).items()
             if name.isupper() and isinstance(value, str)]
    lines += list(copy.MADRID_ONLY.values())
    lines += [copy.empty_day(TODAY), copy.next_matches(TODAY), copy.future_season(TODAY),
              copy.past_season(TODAY), copy.filter_empty("in-play"),
              copy.filter_empty("competition", "premier-league"), copy.in_play_tab(3),
              copy.count_line(1), copy.count_line(9),
              copy.announce_result(game("IN_PLAY", result=(1, 0))),
              copy.announce_goal(game("IN_PLAY", result=(1, 0)), "Kai Delantero", "Real Madrid"),
              *copy.sources_line(("football_data_org", "openfootball", "openligadb",
                                  "wikipedia"))]
    assert len(lines) > 25 and scan_labels(lines) == []
    for line in lines:
        assert "minute" not in line.lower(), line


@pytest.mark.parametrize(("stage", "matchday", "group", "label"), [
    ("REGULAR_SEASON", 14, None, "Matchday 14"),
    ("LEAGUE_STAGE", 6, None, "League phase · Matchday 6"),
    ("GROUP_STAGE", 2, "Group A", "Group A · Matchday 2"),
    ("LAST_16", None, None, "Round of 16"),
    ("First round", None, None, "First round"),
    ("SOME_NEW_ROUND", None, None, "Some new round"),
    (None, None, None, None),
])
def test_a_round_is_written_as_a_reader_reads_it(stage, matchday, group, label):
    from dataclasses import replace
    match = replace(game("TIMED"), stage=stage, matchday=matchday, group=group)
    assert copy.round_label(match) == label


# ------------------------------------------------------------------ MH-4, MH-5: orders, words


def test_rows_keep_their_order_whatever_order_the_source_sends(monkeypatch, invented):
    """MH-4: groups in the fixed order, rows by kick-off then home club; a shuffled source
    gives the same page."""
    for code in ("PL",):
        invented.world.matches[code].append(v4.match(
            300009, "2026-11-27T12:30:00Z", v4.TEST_ALBION, v4.TEST_CITY, code=code,
            status="TIMED", matchday=14))
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        first = main_of(client.get("/", headers=BROWSER).text)
    for listed in invented.world.matches.values():
        random.Random(7).shuffle(listed)
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        again = main_of(client.get("/", headers=BROWSER).text)
    assert first == again
    groups = re.findall(r'data-competition="([a-z-]+)"[^>]*><h2', first)
    assert groups == ["la-liga", "champions-league", "premier-league"]
    pl = first[first.index('data-competition="premier-league"'):]
    keys = re.findall(r'<li class="ui-match-row" data-match="([^"]+)"', pl)
    # Same kick-off: home club A to Z ("Test Albion" before "Test City").
    assert keys == ["300009-test-albion-v-test-city-2026-11-27",
                    "300003-test-city-v-test-albion-2026-11-27"]


def test_no_minute_and_no_crest_anywhere(monkeypatch, invented):
    """MH-5 and MH-7: no match minute in the HTML or the JSON, no crest, no image; every
    plate is hidden from assistive technology with the club's name beside it."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        page = client.get("/", headers=BROWSER).text
        data = client.get("/api/season/day").text
        live = client.get("/api/season/day/live?day=2026-11-27").text
    for text in (main_of(page), data, live):
        assert not re.search(r"\d+'", text) and "minute" not in text.lower()
        assert "crests.football-data.org" not in text and "<img" not in text
        assert "clubColors" not in text and "assets.example.invalid" not in text
    for plate in re.findall(r'<span class="ui-club ui-club-[^"]*"[^>]*>', page):
        assert 'aria-hidden="true"' in plate
    assert "Ribera" in visible_text(page) and "Test Porto" in visible_text(page)


@pytest.mark.parametrize(("status", "words"), [
    ("TIMED", "Kick-off"), ("SCHEDULED", "TBC"), ("IN_PLAY", "In play"), ("PAUSED", "Paused"),
    ("FINISHED", "FT"), ("POSTPONED", "Postponed"), ("SUSPENDED", "Suspended"),
    ("CANCELLED", "Cancelled"), ("AWARDED", "Awarded"),
])
def test_a_row_says_its_status_in_pr_4_4s_words(status, words):
    result = (1, 0) if status in ("IN_PLAY", "PAUSED", "FINISHED", "AWARDED") else (None, None)
    row = ui.match_row(game(status, result=result), checked="2026-11-27T18:00:00Z")
    assert words in row
    if status in ("IN_PLAY", "PAUSED"):
        assert "as of" in row and "ui-status-dot" in row
    else:
        assert "as of" not in row


# ------------------------------------------------------------------ MH-8: links


def test_every_row_opens_its_match_and_clubs_outside_rows_open_their_pages(invented):
    """MH-8, as P0-A R6 reads it: a match row is one link, to its match; a club name outside
    a row (the rail's table) links its page; a cup opponent with no page stays text."""
    catalog = catalog_for(invented.world)
    for _ in range(5):
        reads = run(matches.read(catalog, TODAY))
    composed = matches.compose(reads, matches.Asked(day=TODAY), now=NOW, links=ui.EVERY_LINK)
    board = matches.board(composed)
    for key in re.findall(r'<li class="ui-match-row" data-match="([^"]+)"', board):
        assert f'<a class="ui-match-row-link" href="/matches/{key}">' in board
    rail = matches.slots(composed)["rail"]
    assert '<a class="ui-club-name" href="/teams/86-real-madrid">' in rail
    assert 'href="/matches/100008-real-madrid-v-norte-2026-11-28"' in rail
    # The Copa del Rey's lower-division opponent, known only from the season article.
    copa = run(matches.read(catalog, date(2026, 10, 28)))
    cup = matches.compose(copa, matches.Asked(day=date(2026, 10, 28)), now=NOW,
                          links=ui.EVERY_LINK)
    assert [g.slug for g in cup.groups] == ["copa-del-rey"]
    assert cup.groups[0].note == "Only Real Madrid’s ties are in the free sources."
    assert ui.club_name(cup.groups[0].matches[0].home, ui.EVERY_LINK,
                        competition="copa-del-rey").startswith("<span")


def test_links_only_to_pages_the_app_serves(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        page = main_of(client.get("/", headers=BROWSER).text)
        served = site_nav.served_paths(client.app)
    # Re-pinned in wave P2 (PLAN P2-A, ADR-0037): the match page is served, so each row opens
    # its match; every match link is the address of a match the day lists.
    for href in re.findall(r'href="(/[^"#?]*)', page):
        assert href in served or href.startswith(("/competitions/", "/teams/",
                                                  "/matches/")), href
    assert re.search(r'class="ui-match-row-link" href="/matches/\d+-[a-z0-9-]+"', page)


# ------------------------------------------------------------------ MH-10: following


def test_following_holds_real_madrid_by_default_and_the_panel_holds_a_readers_list(
        monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        warm(client, "/?day=2026-11-28")
        page = main_of(client.get("/?day=2026-11-28", headers=BROWSER).text)
        panel = client.get("/api/season/day/panel?day=2026-11-27&teams=90003")
        none = client.get("/api/season/day/panel?day=2026-11-27&teams=")
        madrid = client.get("/api/season/day/panel?day=2026-11-27&teams=86")
    section = page[page.index('id="mh-following"'):page.index('data-competition="la-liga"')]
    assert 'data-match="100008-real-madrid-v-norte-2026-11-28"' in section
    assert 'data-following-panel="/api/season/day/panel?day=2026-11-28"' in section
    assert panel.status_code == 200 and panel.headers["x-robots-tag"] == "noindex"
    assert 'data-match="100007-ribera-v-a-fc-2026-11-27"' in panel.text
    assert copy.FOLLOWING_NOTHING in html.unescape(none.text)
    assert copy.FOLLOWING_DEFAULT_EMPTY in html.unescape(madrid.text)


def test_the_following_filter_and_a_competition_filter_show_only_theirs(monkeypatch,
                                                                         invented):
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        following = main_of(client.get("/?filter=following", headers=BROWSER).text)
        laliga = main_of(client.get("/?comp=la-liga", headers=BROWSER).text)
        nothing = main_of(client.get("/?comp=serie-a", headers=BROWSER).text)
        live = main_of(client.get("/?filter=in-play", headers=BROWSER).text)
    assert 'id="mh-following"' in following and "data-competition=" not in following
    assert 'data-competition="la-liga"' in laliga and 'id="mh-following"' not in laliga
    assert 'data-competition="champions-league"' not in laliga
    assert html.escape(copy.filter_empty("competition", "serie-a")) in nothing
    assert re.findall(r'data-competition="([a-z-]+)"[^>]*><h2', live) == [
        "la-liga", "champions-league"]
    assert 'aria-current="page">In play (2)' in live.replace(
        '<span class="ui-status-dot" aria-hidden="true"></span>', "")


# ------------------------------------------------------------------ MH-11: budget, lifetimes


def test_a_cold_view_makes_one_request_and_a_warm_one_none(invented):
    """MH-11 and PLAN 3.6: one football-data.org request cold, for today or any day; each
    view after reads at most one more of what the page shows, and a view with everything
    held makes none."""
    for day in (TODAY, date(2026, 11, 24)):
        world = v4.sample_world()
        world.available = 1000
        catalog = catalog_for(world)
        spent = []
        for _ in range(6):
            before = len(world.calls)
            run(matches.read(catalog, day))
            spent.append(len(world.calls) - before)
        assert spent[0] == 1 and all(n <= 1 for n in spent), spent
        assert spent[-1] == 0 and spent[-2] == 0, spent
        reads = run(matches.read(catalog, day))
        assert not reads.partial and reads.whole


def test_the_lifetime_follows_the_days_state(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        cold = client.get("/", headers=BROWSER)
        warm(client)
        live = client.get("/", headers=BROWSER)
        past = client.get("/?day=2026-11-24", headers=BROWSER)
        fragment = client.get("/api/season/day/live?day=2026-11-27")
    assert cold.headers["vercel-cdn-cache-control"] == "s-maxage=30, stale-if-error=86400"
    assert live.headers["vercel-cdn-cache-control"].startswith("s-maxage=20,")
    assert past.headers["vercel-cdn-cache-control"].startswith("s-maxage=600,")
    assert fragment.headers["vercel-cdn-cache-control"].startswith("s-maxage=15,")
    for reply in (cold, live, past, fragment):
        assert "private" not in reply.headers["cache-control"]
        assert reply.headers["vercel-cdn-cache-control"].endswith("stale-if-error=86400")


# ------------------------------------------------------------------ MH-12, MH-13: credits


def test_without_a_key_the_same_sections_over_the_free_feeds(monkeypatch, invented):
    """MH-12: no key, the six free competitions and Real Madrid's cups; credited to
    OpenFootball, OpenLigaDB and Wikipedia, never football-data.org; no word of a key."""
    with app_for(monkeypatch, None) as client:
        warm(client)
        reply = client.get("/", headers=BROWSER)
        data = client.get("/api/season/day").json()
    page = reply.text
    assert reply.status_code == 200
    footer = page[page.index('<footer class="site-footer"'):]
    assert "OpenFootball" in footer and "OpenLigaDB" in footer
    assert "football-data.org" not in footer and FD_ATTRIBUTION not in page
    assert "football_data_org" not in data["credits"]
    words = visible_text(page).lower()
    for word in (" key", "token", "quota", "plan "):
        assert word not in words, word
    main = main_of(page)
    assert 'class="mh-dates"' in main and 'class="ui-tablist mh-tabs"' in main
    assert 'data-competition="champions-league"' in main


def test_with_its_data_the_footer_carries_football_data_orgs_words(monkeypatch, invented):
    """MH-13: verbatim, once, in the footer."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        page = client.get("/", headers=BROWSER).text
    footer = page[page.index('<footer class="site-footer"'):]
    assert footer.count(FD_ATTRIBUTION) == 1 and page.count(FD_ATTRIBUTION) == 1


# ------------------------------------------------------------------ MH-14, B9: old addresses


def test_old_addresses_still_open(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        day = client.get("/?day=2026-11-21", headers=BROWSER, follow_redirects=False)
        saved = client.get("/match-centre?filter=saved", follow_redirects=False)
        today = client.get("/?day=2026-11-27", follow_redirects=False)
        loose = client.get("/?comp=La-Liga&utm_source=x", follow_redirects=False)
        board = client.get("/?match=es.1-2026-0123456789abcdef", headers=BROWSER)
        hosted = client.get("/?source=api_football", follow_redirects=False)
    assert day.status_code == 200 and "Saturday 21 November" in day.text
    assert (saved.status_code, saved.headers["location"]) == (
        308, "/match-centre?filter=following")
    assert (today.status_code, today.headers["location"]) == (308, "/")
    assert (loose.status_code, loose.headers["location"]) == (308, "/?comp=la-liga")
    # No match page yet (P2-A): the old board opens and reads ?match= itself.
    assert board.status_code == 200 and "match-centre.js" in board.text
    # The hosted app never serves the private board.
    assert (hosted.status_code, hosted.headers["location"]) == (308, "/")


def test_a_board_id_joined_to_a_match_goes_to_its_page_once_served(invented):
    """MH-14 under P-D2: the 308 to the numeric key, where the app serves match pages."""
    from galactico.match_centre.season.views import Season

    catalog = catalog_for(invented.world)
    app = FastAPI()
    context = Season(catalog=catalog, private=False, links=ui.EVERY_LINK)

    async def board(request):
        return HTMLResponse("the old board")

    @app.get("/")
    async def home(request: Request):
        return await matches.front(request, context, old_board=board)

    rows = run(catalog.season_matches("la-liga")).value
    legacy = None
    for match in rows:
        found = run(catalog.match(match.key))
        if found.value.legacy_keys:
            legacy = found.value
            break
    with TestClient(app) as client:
        unknown = client.get("/?match=es.1-2026-ffffffffffffffff", follow_redirects=False)
        assert unknown.text == "the old board"
        if legacy is not None:
            moved = client.get(f"/?match={legacy.legacy_keys[0]}", follow_redirects=False)
            assert (moved.status_code, moved.headers["location"]) == (
                308, f"/matches/{legacy.key}")


def test_the_private_feed_keeps_its_board_byte_for_byte(monkeypatch, invented):
    """B9: with the private feed mounted, ``?source=api_football`` serves the old board as
    the shell renders it, unchanged; the Matches page carries no lifetime there."""
    with app_for(monkeypatch, invented.world, private=ApiFootball("test-only")) as client:
        reply = client.get("/?source=api_football", headers=BROWSER)
        page = client.get("/", headers=BROWSER)
        request = SimpleNamespace(app=client.app,
                                  url="http://testserver/?source=api_football")
        expected = site_nav.page(request, "board")
    assert reply.status_code == 200 and reply.text == expected
    assert "match-centre.js" in reply.text
    assert page.headers["cache-control"] == "no-store"
    assert "vercel-cdn-cache-control" not in page.headers


# ------------------------------------------------------------------ states


def test_an_empty_day_says_so_and_offers_the_next_day_with_matches(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        warm(client, "/?day=2026-12-01")
        page = main_of(client.get("/?day=2026-12-01", headers=BROWSER).text)
    assert html.escape(copy.empty_day(date(2026, 12, 1)), quote=True) in page
    assert '<a class="ui-btn" href="/?day=2026-12-06">Next matches: Sunday 6 December</a>' \
        in page


def test_a_season_no_feed_holds_is_a_404_with_h10s_words(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        later = client.get("/?day=2027-08-01", headers=BROWSER)
        api = client.get("/api/season/day?day=2027-08-01")
    assert later.status_code == 404
    assert "The free feeds have no fixtures for 2027/28 yet." in html.unescape(later.text)
    assert api.status_code == 404 and api.headers["x-robots-tag"] == "noindex"


def test_a_result_that_changed_is_read_out_once_politely(monkeypatch, invented):
    """The live line (PLAN 1.3): "Result now …" for football-data.org alone; "Goal reported:
    …" where the goal feed names the scorer of the newest goal; nothing where nothing
    changed."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        same = client.get("/api/season/day/live?day=2026-11-27&seen="
                          "100007-ribera-v-a-fc-2026-11-27~1-0").text
        changed = client.get("/api/season/day/live?day=2026-11-27&seen="
                             "100007-ribera-v-a-fc-2026-11-27~0-0").text
        named = client.get("/api/season/day/live?day=2026-11-27&seen="
                           "200004-test-porto-v-test-roma-2026-11-27~0-0").text
    assert '<p class="sr-only" data-announce></p>' in same
    assert "data-announce>Result now Ribera 1–0 A FC.</p>" in changed
    assert "data-announce>Goal reported: R. Uno for Test Roma. Test Porto 0–1 Test Roma.</p>" \
        in named
    assert changed.startswith('<div class="mh-board" id="mh-board" data-live')


# ------------------------------------------------------------------ R3, B5 over what is served


def test_every_served_word_and_key_passes_the_guards(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        replies = [client.get(path, headers=BROWSER) for path in (
            "/", "/?day=2026-11-24", "/?day=2026-11-28", "/?filter=following",
            "/?filter=in-play", "/?comp=premier-league", "/?day=2026-12-01")]
        apis = [client.get(path) for path in (
            "/api/season/day", "/api/season/day?day=2026-11-24",
            "/api/season/day/panel?day=2026-11-27&teams=90003",
            "/api/season/day/live?day=2026-11-27&seen=100007-ribera-v-a-fc-2026-11-27~0-0")]
    for reply in replies:
        page = reply.text
        # Every disclosure's words count: visible_text reads the closed About too.
        assert scan_labels([visible_text(page)]) == [], reply.url
        names = re.findall(r'(?:aria-label|title)="([^"]+)"', page)
        assert scan_labels(names) == []
    for reply in apis:
        assert reply.status_code == 200 and reply.headers["x-robots-tag"] == "noindex"
        if reply.headers["content-type"].startswith("application/json"):
            assert banned_key_paths(reply.json(), parts=BANNED_KEY_PARTS) == []
            assert scan_labels(reply.json()) == []
        else:
            assert scan_labels([visible_text(reply.text)]) == []


def test_the_view_imports_only_what_a_hosted_module_may():
    """PLAN 3.1: the standard library, FastAPI, the season modules, the shell and the
    match centre's readers; never the domain, the API, the optimiser or OR-Tools."""
    for name in ("matches.py", "matches_copy.py"):
        tree = ast.parse((ROOT / "galactico" / "match_centre" / "season" / "views" / name)
                         .read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = ("." * node.level) + (node.module or "")
                parts = (node.module or "").split(".")
                assert not set(parts) & {"domain", "api", "optimization", "ortools"}, (
                    name, module)
                if node.level == 0:
                    assert module.split(".")[0] in ("__future__", "collections", "dataclasses",
                                                    "datetime", "re", "urllib", "fastapi",
                                                    "typing"), (name, module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] in ("re",), (name, alias.name)


def test_the_page_script_sorts_nothing_and_says_nothing_about_football():
    script = (ROOT / "web" / "season" / "matches.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/|(?<![:'\"])//[^\n]*", "", script, flags=re.S)
    assert ".sort(" not in code and "innerHTML" not in code
    strings = re.findall(r"'([^'\n]{3,})'", code)
    assert scan_labels(strings) == []
    assert "window.Kit.swap(" in code and "fetch(" not in code


def test_today_is_the_catalogues_day_not_the_machines(invented):
    """The page's today follows the catalogue's clock (the day its rows were read for)."""
    later = NOW + timedelta(days=1)
    catalog = catalog_for(invented.world, clock=lambda: later)
    assert matches._now(catalog) == later


def test_a_followed_club_that_does_not_play_on_the_day_gets_its_next_match_and_a_link(
        monkeypatch, invented):
    """Task 5 (V1-B1-05, V1-R-17): following Norte, on a day Norte don't play, the
    Following group says when they play next and links that day (``a.mh-next-followed``),
    from what is held alone."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client, "/?day=2026-11-28")
        warm(client, "/teams/90002-norte")
        panel = client.get("/api/season/day/panel?day=2026-11-27&teams=90002")
    text = html.unescape(panel.text)
    assert panel.status_code == 200
    assert copy.FOLLOWING_EMPTY in text
    links = re.findall(r'<a class="ui-btn mh-next-followed" href="([^"]+)">', text)
    assert links, text[-600:]
    assert links[0].startswith("/?day=") and "filter=following" in links[0]
    assert re.search(r"Norte play next on \w+day \d+ \w+: .+ v .+\.", text)
    assert scan_labels(re.findall(r"<p>([^<]+)</p>", text)) == []


ALTO = v4.Club(77, "Alto Club de Fútbol", "Alto", "ALT", venue="Campo Alto")
BAJO = v4.Club(78, "Bajo CF", "Bajo", "BAJ", venue="Campo Bajo")
CERRO = v4.Club(81, "Cerro FC", "Cerro", "CER", venue="Campo Cerro")


def _low_ids(world: v4.World, *, meet: bool) -> None:
    """V4-02: three invented La Liga clubs whose football-data.org ids are below Real
    Madrid's 86, as several real La Liga clubs' ids are. None plays on Friday
    27 November; each one's next match comes after Real Madrid's (Saturday 28 November), and
    Bajo's comes before Alto's. With ``meet``, Bajo and Cerro play each other next."""
    world.clubs["PD"] = [*world.clubs["PD"], ALTO, BAJO, CERRO]
    world.matches["PD"] = [
        *world.matches["PD"],
        v4.match(100101, "2026-12-06T20:00:00Z", ALTO, v4.RIBERA, matchday=5),
        v4.match(100102, "2026-12-02T20:30:00Z", BAJO, CERRO if meet else v4.A_FC, matchday=5),
        *([] if meet else [v4.match(100103, "2026-12-03T19:00:00Z", CERRO, v4.RIBERA,
                                    matchday=5)]),
    ]


def _next_lines(client: TestClient, teams: str) -> tuple[list[str], str]:
    warm(client, "/?day=2026-11-28")
    for key in ("86-real-madrid", "90002-norte", "77-alto", "78-bajo", "81-cerro"):
        warm(client, f"/teams/{key}", times=2)
    panel = client.get(f"/api/season/day/panel?day=2026-11-27&teams={teams}")
    assert panel.status_code == 200
    text = html.unescape(panel.text)
    return re.findall(r'class="(?:ui-empty )?mh-next"><p>([^<]+)</p>', text), text


def test_the_followed_clubs_next_matches_put_real_madrid_first_then_kick_off(
        monkeypatch, invented):
    """V4-02: following Real Madrid and three clubs whose ids are below 86, the Following
    group's next matches come Real Madrid first, then by kick-off, capped after ordering, so
    Real Madrid is always named while followed; the order is printed. The address's ascending
    id order is the cache key's only (``_ids``), never what the reader is shown."""
    _low_ids(invented.world, meet=False)
    with app_for(monkeypatch, invented.world) as client:
        lines, text = _next_lines(client, "86,81,78,77")
    assert matches._ids(["86,81,78,77"]) == (77, 78, 81, 86)
    assert lines == [
        "Real Madrid play next on Saturday 28 November: Real Madrid v Norte, 21:00 Madrid time.",
        "Bajo play next on Wednesday 2 December: Bajo v A FC, 21:30 Madrid time.",
        "Cerro play next on Thursday 3 December: Cerro v Ribera, 20:00 Madrid time.",
        copy.followed_more(1),
    ], lines
    assert copy.FOLLOWED_ORDER in text
    assert scan_labels([*lines, copy.FOLLOWED_ORDER]) == []


def test_two_followed_clubs_that_meet_next_share_one_line(monkeypatch, invented):
    """N-04 (V4): Real Madrid and Norte meet next, as do Bajo and Cerro: each match is said
    once, with both clubs named (Real Madrid first), and no club falls into "And N more"."""
    _low_ids(invented.world, meet=True)
    with app_for(monkeypatch, invented.world) as client:
        lines, text = _next_lines(client, "81,78,90002,86")
    assert lines == [
        "Real Madrid and Norte play each other next on Saturday 28 November: Real Madrid v "
        "Norte, 21:00 Madrid time.",
        "Bajo and Cerro play each other next on Wednesday 2 December: Bajo v Cerro, 21:30 "
        "Madrid time.",
    ], lines
    assert "more on Following" not in text
    assert scan_labels(lines) == []


# ------------------------------------------------------------------ X-03: into the builder


def test_real_madrids_next_match_card_leads_into_the_builder(monkeypatch, invented):
    """X-03 (PR 7.1, 6.5: the next-match card "for Madrid … also links to the builder"): the
    rail's card carries the builder's own fixture link, which answers 200 with no 308; with
    Real Madrid in play the card is the match card and carries none; an app without the
    builder links none."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        page = client.get("/", headers=BROWSER).text
        start = page.index('class="season-section mh-rail-next"')
        rail = page[start:page.index("</section>", start)]
        hrefs = [html.unescape(h) for h in re.findall(r'href="(/lineup/builder[^"]*)"', rail)]
        assert hrefs == ["/lineup/builder?fixture=100008"]
        assert copy.builder_action("Norte") in html.unescape(rail)
        warm(client, hrefs[0])
        reply = client.get(hrefs[0], headers=BROWSER, follow_redirects=False)
        assert reply.status_code == 200
        assert "This link names" not in html.unescape(reply.text)
    assert scan_labels(copy.builder_action("Norte")) == []
    catalog = catalog_for(invented.world)
    for _ in range(5):
        reads = run(matches.read(catalog, TODAY))
    composed = matches.compose(reads, matches.Asked(day=TODAY), now=NOW, links=ui.EVERY_LINK)
    assert "/lineup/builder" not in matches.slots(composed)["rail"]
    assert "/lineup/builder?fixture=100008" in matches.slots(
        composed, builder=matches.BuilderLinks(fixture=True))["rail"]
    live = replace(composed, rail_live=True)
    assert "/lineup/builder" not in matches.slots(
        live, builder=matches.BuilderLinks(fixture=True))["rail"]


# ------------------------------------------------------------------ X-07: a phone's first screen


def test_the_first_frame_is_the_scripted_layout_and_an_empty_following_is_one_line(
        monkeypatch, invented):
    """X-07 (perf-01, craft-02, craft-16): Copy link is in the HTML as drawn (not shown later
    by the script), its words its name; an empty Following is one line (its heading kept for
    a screen reader, Edit in it); the answer is first in About, whole (a phone draws it in two
    lines); a group's count is its number and its word, the word kept for a screen reader
    where a phone draws the number alone; another year's day keeps its scope line."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client)
        page = client.get("/", headers=BROWSER).text
        panel = client.get("/api/season/day/panel?day=2026-11-27&teams=").text
        old_year = client.get("/?day=2025-11-28", headers=BROWSER).text
    actions = page[page.index('<div class="page-actions">'):]
    actions = actions[:actions.index("</div>")]
    assert "data-kit-copy" in actions and " hidden" not in actions
    assert '<span class="page-copy-text">Copy link</span>' in actions
    main = main_of(page)
    line = main[main.index('<div class="mh-following-line">'):]
    line = line[:line.index("</div>")]
    assert '<h2 class="sr-only" id="mh-following-title">Following</h2>' in line
    assert copy.FOLLOWING_DEFAULT_EMPTY in html.unescape(line)
    assert 'class="mh-section-link" href="/following">Edit</a>' in line
    assert "mh-following-line" in panel and copy.FOLLOWING_NOTHING in html.unescape(panel)
    about = main[main.index('<details class="ui-disclosure page-about">'):]
    first = re.search(r'<div class="ui-disclosure-body"><p>(.*?)</p>', about).group(1)
    answer = re.search(r'<p class="page-answer">(.*?)</p>', main).group(1)
    assert first == answer
    assert re.search(r'<span class="mh-group-count">1<span class="mh-group-count-word"> match'
                     r'</span><span class="sr-only mh-group-count-sr"> match</span></span>', main)
    assert '<p class="page-scope" data-year>' in old_year
    assert '<p class="page-scope">Today · ' in page
    assert scan_labels([visible_text(line), copy.count_word(1), copy.count_word(3)]) == []
