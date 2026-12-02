"""The stub hosted app for the season pages' browser tests (PLATFORM 7.2, PLAN P0-A).

The hosted app exactly as it ships (``public.create_centre``), with every upstream replaced by
invented data, so a browser test sees the server-rendered season pages without the network:

- football-data.org is ``tests/season_v4.py``'s ``sample_world`` behind ``httpx.MockTransport``
  (``FootballData("test-only", ...)``), with a budget no test exhausts;
- OpenFootball's and OpenLigaDB's season reads are rows built from the same world;
- Wikipedia and Wikidata (the season article, its revisions, the infoboxes, Wikidata's
  claims) are ``tests/season_wiki.py``'s builders behind one ``MockTransport``; the revision
  history (``sample_history``) counts the article's five played matches one revision each, so
  "Appeared for Real Madrid" and "Who appeared in each match" read on invented data; the
  Lineup page's squad list is the same article's;
- the catalogue's and the client's wall clock stands at Friday 27 November 2026, 18:00 UTC
  (19:00 in Madrid), the sample world's today: a La Liga match in play, a Champions League
  match paused, Real Madrid at home to Norte the next evening; the standings count the match
  in play and the paused one at their running results, as football-data.org's do (X-01);
- any other request that would leave the process is refused (``httpx.ConnectError``);
- the sample world is made fuller here (Phase V, the rich stub: "the rich world" below): every
  competition Leagues lists has matches, every club a squad of twelve, Real Madrid's next
  fixtures go past Norte, and Real Madrid's players' matchday-squad lists are read as the app
  starts (``hold``), as the warm run keeps them in production.

``GALACTICO_STUB_MODE=keyless`` builds it with no football-data.org client: the free feeds
only, as the hosted app runs with no key (B10's screenshots come from this mode or the
default one, never from a recorded reply). ``GALACTICO_STUB_WIKI=refuse`` has Wikipedia answer
429 to every request (Wikidata still answers), to see a page while Wikipedia refuses;
``GALACTICO_STUB_WIKI=history`` refuses only the season article's revision history (the
builder's Recent appearances and replays in that state, critic W3-01 and W3-02).

Never shipped: it lives under ``e2e/``, imports the test builders and is not in ``vercel.json``.

**Addresses only the stub serves** (all under ``/__``, which no app route uses):

- ``/__stub/health``: 200 once the app is up (Playwright's ``webServer.url``);
- ``/__skeleton/<page key>``: each season page's template (``site_nav.PAGES``, ``season/…``)
  through the shell with its slots empty; ``/__skeleton/`` lists them. Never at the page's
  own address (since wave P4): an address no view answers yet (the lineup builder's, until
  L3) gets what the hosted app ships, its designed 404;
- ``/__gallery``: every shared component of ``season.markup`` drawn from the stub's catalogue
  and framed as the pages frame them (cards, the rail, the hero), in light and dark (the review
  page for the component sheet).

Run it with ``python e2e/season_stub_app.py`` (port ``GALACTICO_STUB_PORT``, default 8112) or
``python -m uvicorn e2e.season_stub_app:app --port <port>`` from the repository root.
"""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import season_v4 as v4  # noqa: E402
import season_wiki as wiki  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse  # noqa: E402

from galactico import site_nav  # noqa: E402
from galactico.match_centre import routes as centre_routes  # noqa: E402
from galactico.match_centre.feed import Snapshot  # noqa: E402
from galactico.match_centre.kickoff import from_utc  # noqa: E402
from galactico.match_centre.openfootball import OpenFootball  # noqa: E402
from galactico.match_centre.openligadb import OpenLigaDB  # noqa: E402
from galactico.match_centre.public import create_centre  # noqa: E402
from galactico.match_centre.season import derive  # noqa: E402
from galactico.match_centre.season import markup as ui  # noqa: E402
from galactico.match_centre.season.budget import Budget  # noqa: E402
from galactico.match_centre.season.catalog import PASSED_GATES, Catalog  # noqa: E402
from galactico.match_centre.season.competitions import BY_SLUG  # noqa: E402
from galactico.match_centre.season.football_data import FootballData  # noqa: E402
from galactico.match_centre.season.infobox import Infoboxes  # noqa: E402
from galactico.match_centre.season.keys import MADRID_KEY  # noqa: E402
from galactico.match_centre.season.revisions import Revisions  # noqa: E402
from galactico.match_centre.season.routes import links_of  # noqa: E402
from galactico.match_centre.season.wiki_season import MadridSeason  # noqa: E402
from galactico.match_centre.season.wikidata import Wikidata  # noqa: E402
from galactico.match_centre.studio import Studio, parse_roster  # noqa: E402

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""The stub's wall clock: the sample world's today, 19:00 in Madrid."""
TODAY = date(2026, 11, 27)
MODE = (os.environ.get("GALACTICO_STUB_MODE") or "keyed").strip().lower()
WIKI_MODE = (os.environ.get("GALACTICO_STUB_WIKI") or "answer").strip().lower()


def clock() -> datetime:
    return NOW


# ------------------------------------------------------------------ nothing leaves the process


async def _refused(self, request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"the stub app makes no request: {request.url.host}")


httpx.AsyncHTTPTransport.handle_async_request = _refused  # type: ignore[method-assign]
httpx.HTTPTransport.handle_request = lambda self, request: (_ for _ in ()).throw(  # type: ignore
    httpx.ConnectError(f"the stub app makes no request: {request.url.host}"))


# ------------------------------------------------------------------ the rich world (Phase V)

# Phase V decisions (C02, C24; P3-B R2): the stub's world is the sample world made fuller in
# this process only, so tests and captures show what a reader meets with real data, and
# ``tests/season_v4`` stays as the unit tests use it:
#
# - Rúben Banda (70014) has a birth date of his own here, so the invented Banda pair joins and
#   Real Madrid's matchday squad can be shown (P-D7's checks); in ``season_v4`` the pair stays
#   a crosswalk test case (two players with one birth date and one folded surname);
# - every other club lists a squad of twelve, over the floor of eleven (D5: a squad under 11 is
#   "no squad listed");
# - every competition the Leagues page lists answers with a few invented matches: three clubs
#   a league, a cup's last rounds, the World Cup's final (no table where the source gives a
#   tournament none);
# - Real Madrid's next fixtures go past Norte: Test Porto in the Champions League, then
#   Ribera and A FC in La Liga;
# - Real Madrid's players' matchday-squad lists are read when the app starts, as the warm run
#   keeps them in production (``hold`` below).

RUBEN_BANDA = 70014
BANDA_BORN = "2000-06-16"
v4.SQUAD = tuple(replace(p, born=BANDA_BORN) if p.fd_id == RUBEN_BANDA else p
                 for p in v4.SQUAD)

FIRST_NAMES = ("Elias", "Fabian", "Gonzalo", "Ismael", "Julian", "Lorenzo", "Mateus", "Nuno",
               "Quentin", "Adrian", "Benito", "Cesar")
"""First names no Real Madrid player of the invented squad has, for the clubs' fuller squads
(the last three only for a club the sample world gives no players)."""
SQUAD_PLAN = ("Goalkeeper", "Defence", "Defence", "Defence", "Midfield", "Midfield",
              "Midfield", "Offence", "Offence", "Goalkeeper", "Defence", "Offence")


def _fuller(club: v4.Club, family: str, n: int, have: tuple[v4.Player, ...]) -> tuple:
    """``have`` and more invented players of ``club``, twelve in all, over the floor of 11.
    Their ids (72000 + 20n + k) and birth dates (in the 1980s) are no other player's."""
    wanted = 12 - len(have)
    more = tuple(
        v4.Player(fd_id=72000 + 20 * n + k, name=f"{first} {family}",
                  born=f"{1980 + n % 10}-{1 + k:02d}-{10 + n % 18:02d}",
                  nationality=club.area, position=position, shirt=None, group=None,
                  wp_title=None, wp_name=None)
        for k, (first, position) in enumerate(list(zip(FIRST_NAMES, SQUAD_PLAN,
                                                       strict=True))[:wanted]))
    return tuple(have) + more


LEAGUE_CLUBS = {
    "BL1": (v4.Club(90101, "SV Westfalen Test", "Westfalen", "WFT", "Germany", "DEU"),
            v4.Club(90102, "FC Süd Probe", "Süd Probe", "SPB", "Germany", "DEU"),
            v4.Club(90103, "Ostsee Versuch 09", "Ostsee", "OVE", "Germany", "DEU")),
    "SA": (v4.Club(90111, "Prova Calcio", "Prova", "PRV", "Italy", "ITA"),
           v4.Club(90112, "Test Milano", "Test Milano", "TMI", "Italy", "ITA"),
           v4.Club(90113, "Saggio Torino", "Saggio", "SAG", "Italy", "ITA")),
    "FL1": (v4.Club(90121, "Essai FC", "Essai", "ESS", "France", "FRA"),
            v4.Club(90122, "Olympique Test", "Olympique Test", "OLT", "France", "FRA"),
            v4.Club(90123, "Stade Brouillon", "Brouillon", "BRO", "France", "FRA")),
    "DED": (v4.Club(90131, "Proef FC", "Proef", "PRF", "Netherlands", "NLD"),
            v4.Club(90132, "Test Rotterdam", "Test Rotterdam", "TRD", "Netherlands", "NLD"),
            v4.Club(90133, "Oefen Utrecht", "Oefen", "OEF", "Netherlands", "NLD")),
    "PPL": (v4.Club(90141, "Teste Lisboa", "Teste Lisboa", "TLI", "Portugal", "POR"),
            v4.Club(90142, "Sporting Ensaio", "Ensaio", "SEN", "Portugal", "POR"),
            v4.Club(90143, "Rascunho FC", "Rascunho", "RAS", "Portugal", "POR")),
    "ELC": (v4.Club(90151, "Test Rovers FC", "Test Rovers", "TRV", "England", "ENG"),
            v4.Club(90152, "Test United", "Test United", "TUN", "England", "ENG"),
            v4.Club(90153, "Draft Town FC", "Draft Town", "DRT", "England", "ENG")),
    "BSA": (v4.Club(90161, "Teste Rio", "Teste Rio", "TRI", "Brazil", "BRA"),
            v4.Club(90162, "Ensaio Paulista", "Paulista", "EPA", "Brazil", "BRA"),
            v4.Club(90163, "Prova Recife", "Recife", "PRE", "Brazil", "BRA")),
}
"""Three invented clubs a league for the competitions the sample world leaves empty."""
FAMILIES = {"BL1": ("Bergmann", "Krause", "Lindner"), "SA": ("Ferri", "Galli", "Lombardi"),
            "FL1": ("Arnaud", "Bastien", "Caron"), "DED": ("Dekker", "Evers", "Franken"),
            "PPL": ("Gaspar", "Henriques", "Inacio"), "ELC": ("Jarvis", "Kemp", "Lowe"),
            "BSA": ("Moraes", "Nunes", "Otero")}
"""A family name for each new club's invented players, one a club."""
LEAGUE_DAYS = ("2026-09-19T15:00:00Z", "2026-10-17T15:00:00Z", "2026-11-14T15:00:00Z",
               "2026-12-12T15:00:00Z")
"""Three played matchdays away from the stub's date strip, and one to come in December."""
SUR = v4.Club(90171, "Prueba Sur", "Prueba Sur", "PSU", "Argentina", "ARG")
PROBELAND = v4.Club(90181, "Probeland", "Probeland", "PRB", "Probeland", "PRB", venue=None)


def _league(code: str, first_id: int) -> list[dict]:
    a, b, c = LEAGUE_CLUBS[code]
    played = ((a, b, (2, 1), (1, 0)), (b, c, (0, 0), (0, 0)), (c, a, (1, 3), (0, 1)))
    rows = [v4.match(first_id + i, LEAGUE_DAYS[i], home, away, code=code, status="FINISHED",
                     result=result, half_time=half, matchday=i + 1, current_matchday=3)
            for i, (home, away, result, half) in enumerate(played)]
    rows.append(v4.match(first_id + 3, LEAGUE_DAYS[3], b, a, code=code, status="TIMED",
                         matchday=4, current_matchday=3))
    return rows


def enrich(world: v4.World) -> None:
    """The sample world made fuller for the stub (the list above), in place."""
    for n, (club_id, players) in enumerate(sorted(world.squads.items()), start=1):
        if club_id == v4.MADRID.id or len(players) >= 11:
            continue
        club = next(c for listed in world.clubs.values() for c in listed if c.id == club_id)
        family = players[0].last if players else club.short
        world.squads[club_id] = _fuller(club, family, n, players)
    for i, (code, clubs) in enumerate(LEAGUE_CLUBS.items()):
        world.matches[code] = _league(code, 400001 + 10 * i)
        world.clubs[code] = list(clubs)
        for k, club in enumerate(clubs):
            world.squads[club.id] = _fuller(club, FAMILIES[code][k], 20 + 3 * i + k, ())
    # The Copa Libertadores (finished on 21 November) and the World Cup (finished in July):
    # their last rounds, a winner each, and no table (a tournament's standings are none here).
    teste_rio = LEAGUE_CLUBS["BSA"][0]
    world.matches["CLI"] = [
        v4.match(500001, "2026-10-28T23:30:00Z", SUR, teste_rio, code="CLI", status="FINISHED",
                 result=(1, 1), half_time=(0, 1), matchday=None, stage="SEMI_FINALS"),
        v4.match(500002, "2026-11-21T20:00:00Z", teste_rio, SUR, code="CLI", status="FINISHED",
                 result=(2, 0), half_time=(1, 0), matchday=None, stage="FINAL"),
    ]
    world.clubs["CLI"] = [SUR, teste_rio]
    world.squads[SUR.id] = _fuller(SUR, "Pampa", 45, ())
    world.matches["WC"] = [
        v4.match(500101, "2026-07-14T19:00:00Z", v4.TESTLAND, PROBELAND, code="WC",
                 status="FINISHED", result=(2, 1), half_time=(1, 1), matchday=None,
                 stage="SEMI_FINALS"),
        v4.match(500102, "2026-07-19T19:00:00Z", v4.TESTLAND, PROBELAND, code="WC",
                 status="FINISHED", result=(1, 0), half_time=(0, 0), matchday=None,
                 stage="FINAL"),
    ]
    world.clubs["WC"] = [v4.TESTLAND, PROBELAND]
    world.winners["CLI"] = teste_rio
    # Real Madrid's next fixtures past Norte (C24): the Champions League's third matchday at
    # home to Test Porto, then Ribera at home and A FC away in La Liga.
    world.matches["CL"].append(
        v4.match(200006, "2026-12-09T20:00:00Z", v4.MADRID, v4.TEST_PORTO, code="CL",
                 status="TIMED", matchday=3, stage="LEAGUE_STAGE"))
    world.matches["PD"].extend([
        v4.match(100010, "2026-12-13T20:00:00Z", v4.MADRID, v4.RIBERA, status="TIMED",
                 matchday=6),
        v4.match(100011, "2026-12-20T17:30:00Z", v4.A_FC, v4.MADRID, status="TIMED",
                 matchday=7),
    ])


TOURNAMENTS = ("CLI", "WC")
"""Competitions whose standings the stub answers 404, as the source does for a tournament."""
MATCHDAYS = {**{code: 3 for code in LEAGUE_CLUBS}, "CLI": None, "WC": None}


def _answer(world: v4.World):
    """The world's own handler, with the stub's two departures: a tournament has no standings
    (404), and each league's current matchday is its own (the competitions list)."""
    plain = world.body

    def body(path: str, query: dict[str, str]):
        parts = [p for p in path.split("/") if p]
        if len(parts) == 3 and parts[0] == "competitions" and parts[1] in TOURNAMENTS \
                and parts[2] == "standings":
            return v4.error("not_found")
        if parts == ["competitions"]:
            return 200, v4.competitions(winners=world.winners, matchdays={
                code: day for code, day in MATCHDAYS.items() if day is not None})
        return plain(path, query)

    return body


# ------------------------------------------------------------------ the free feeds, invented

WORLD = v4.sample_world()
WORLD.available = 1000
# football-data.org's current standings count a match in play at its running result (X0-real-01):
# the stub's do too, so its La Liga and Champions League pages show the settled table the site
# serves while Ribera v A FC is in play and Test Porto v Test Roma is paused (X-01).
WORLD.live_table = True
enrich(WORLD)
WORLD.body = _answer(WORLD)  # type: ignore[method-assign]

OF_NAMES = {86: "Real Madrid CF", 90001: "A FC", 90002: "Norte CF",
            90003: "Ribera Unión Deportiva"}
"""OpenFootball's own names for the invented La Liga clubs."""
OF_THROUGH = "2026-09-20"
"""The free file's results stop here, as a volunteer file lags."""


def of_rows(matches: list[dict]) -> list[dict]:
    rows = []
    for m in matches:
        if m["homeTeam"]["id"] not in OF_NAMES or m["awayTeam"]["id"] not in OF_NAMES:
            continue
        local = from_utc(datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00")), "CET")
        row = {"round": f"Matchday {m['matchday']}", "date": local.date().isoformat(),
               "time": f"{local:%H:%M}", "team1": OF_NAMES[m["homeTeam"]["id"]],
               "team2": OF_NAMES[m["awayTeam"]["id"]]}
        full = m["score"]["fullTime"]
        if m["status"] == "FINISHED" and row["date"] <= OF_THROUGH:
            row["score"] = {"ft": [full["home"], full["away"]]}
        rows.append(row)
    return rows


OL_IDS = {"Real Madrid": 1, "Test Roma": 2, "Test Porto": 3, "Nord Kickers 1904": 4}


def ol_goal(goal_id, home, away, minute, name, *, own=False, pen=False):
    return {"goalID": goal_id, "scoreTeam1": home, "scoreTeam2": away, "matchMinute": minute,
            "goalGetterID": goal_id + 100, "goalGetterName": name, "isPenalty": pen,
            "isOwnGoal": own, "isOvertime": False}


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
    ol_record(12, "2026-09-16T19:00:00Z", "Test Porto", "Nord Kickers 1904", 1, (1, 1), [
        ol_goal(3, 1, 0, 10, "P. Uno"), ol_goal(4, 1, 1, 80, "")]),
    ol_record(13, "2026-11-24T20:00:00Z", "Test Roma", "Real Madrid", 2, (1, 3), [
        ol_goal(5, 1, 0, 20, "R. Uno"), ol_goal(6, 1, 1, 25, "K. Delantero"),
        ol_goal(7, 1, 2, 51, "N. Enlace"), ol_goal(8, 1, 3, 88, "R. Dos", own=True)]),
    ol_record(14, "2026-11-27T17:45:00Z", "Test Porto", "Test Roma", 2, None, [
        ol_goal(9, 0, 1, 30, "R. Uno")]),
]
"""OpenLigaDB's invented Champions League: the world's matches, with goals."""


async def of_season(self, code: str, year: int) -> Snapshot:
    if code == "es.1" and year == 2026:
        return Snapshot(of_rows(WORLD.matches["PD"]), NOW.isoformat())
    return Snapshot([], NOW.isoformat())


async def ol_season(self, shortcut: str, year: int) -> Snapshot:
    return Snapshot(UCL if (shortcut, year) == ("ucl", 2026) else [], NOW.isoformat())


OpenFootball.season = of_season  # type: ignore[method-assign]
OpenLigaDB.season = ol_season  # type: ignore[method-assign]


# ------------------------------------------------------------------ Wikipedia and Wikidata


def _player(title: str) -> v4.Player | None:
    return next((p for p in v4.SQUAD if p.wp_title and p.wp_title.replace("_", " ") == title),
                None)


def _fd(title: str) -> int:
    player = _player(title)
    return player.fd_id if player else 0


POSITIONS = {"GK": "[[Goalkeeper (association football)|Goalkeeper]]",
             "DF": "[[Defender (association football)#Centre-back|Centre-back]]",
             "MF": "[[Midfielder (association football)|Midfielder]]",
             "FW": "[[Forward (association football)|Forward]]"}
"""The infobox's first position per squad-list group, for a player ``PLAYER_POSITIONS`` does
not name (P3-A R5; the Player page's eyebrow is the infobox's first position, PR 6.6)."""

_FB = "[[Defender (association football)#Full-back|{}]]"
_MF = "[[Midfielder (association football)#{}|{}]]"
PLAYER_POSITIONS = {
    "Inaki Portero": POSITIONS["GK"], "Bruno Guante": POSITIONS["GK"],
    "Dario Lateral": _FB.format("Left-back"), "Hugo Central": POSITIONS["DF"],
    "Tomas Muro": POSITIONS["DF"], "Leon Zaga": _FB.format("Right-back"),
    "Ali Carril": f"{_FB.format('Left-back')}, Centre-back", "Rui Banda": POSITIONS["DF"],
    "Pablo Medio": _MF.format("Central midfielder", "Central midfielder"),
    "Santi Pivote": _MF.format("Defensive midfielder", "Defensive midfielder"),
    "Nico Enlace": _MF.format("Attacking midfielder", "Attacking midfielder"),
    "Oscar Volante": _MF.format("Central midfielder", "Central midfielder"),
    "Kemal Olcu": POSITIONS["MF"],
    "Ruben Banda": _MF.format("Defensive midfielder", "Defensive midfielder"),
    "Joan Interior": _MF.format("Central midfielder", "Central midfielder"),
    "Vinicio Ala": "[[Winger (association football)|Left winger]]",
    "Kai Delantero": "[[Forward (association football)#Centre-forward|Striker]]",
    "Rafa Extremo": "[[Winger (association football)|Right winger]]",
    "Carlos Punta": POSITIONS["FW"], "Ferrito": POSITIONS["FW"],
}
"""The invented squad's infobox positions with sides and depths (root step L2, L2-A R8), as
``tests/test_builder_api.POSITIONS`` gives them, so the lineup builder's lists differ by slot
on the stub: full-backs and wingers listed first where they play, a defensive and an attacking
midfielder, two forwards with no side and one midfielder with no depth."""


def _infobox(title: str) -> str | None:
    player = _player(title)
    if player is None:
        return None
    born = tuple(int(n) for n in player.born.split("-"))
    position = PLAYER_POSITIONS.get(player.name, POSITIONS[player.group or "FW"])
    return wiki.infobox(name=player.wp_name, position=position, born=born)


def mediawiki(request: httpx.Request) -> httpx.Response:
    """MediaWiki and Wikidata, answered from ``season_wiki``'s builders (with
    ``GALACTICO_STUB_WIKI=refuse``, Wikipedia answers 429 to everything, as it did from the
    sandbox on 1 December: V4-04's state, for a capture)."""
    params = request.url.params
    if WIKI_MODE == "refuse" and request.url.host == "en.wikipedia.org":
        return httpx.Response(429, headers={"Retry-After": "35"}, text="Too many requests.")
    if WIKI_MODE == "history" and params.get("rvprop") == "ids|timestamp":
        return httpx.Response(429, headers={"Retry-After": "35"}, text="Too many requests.")
    if request.url.host == "www.wikidata.org":
        if params.get("props") == "claims":
            ids = params["ids"].split("|")
            return httpx.Response(200, json=wiki.entities_claims({
                q: {"P2048": [wiki.height("+183")], "P19": [wiki.birthplace("Q900001")]}
                if q == "Q870017" else {} for q in ids}))
        return httpx.Response(200, json=wiki.entities_labels({"Q900001": "Villa Prueba"}))
    if params.get("action") == "parse":
        return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                         wiki.squad_html()))
    if params.get("prop") == "pageprops":
        titles = params["titles"].split("|")
        return httpx.Response(200, json=wiki.pageprops_reply({
            t: f"Q8{_fd(t) % 100000:05}" if _fd(t) else None for t in titles}))
    # The revision reader's two queries (revisions.py): the list, then the revisions' content
    # by id. Each ``rvprop`` is matched exactly: the article's own stamp query is
    # ``timestamp|ids`` and the infoboxes' ``content``.
    if params.get("rvprop") == "ids|timestamp":
        floor = params.get("rvend") or ""
        return httpx.Response(200, json=wiki.revision_list(
            [(r, t) for r, t, _ in HISTORY if t >= floor]))
    if params.get("rvprop") == "ids|timestamp|content":
        wanted = {int(x) for x in params["revids"].split("|")}
        return httpx.Response(200, json=wiki.revision_contents(
            [r for r in HISTORY if r[0] in wanted]))
    if params.get("rvprop") in ("timestamp|ids", "ids"):
        return httpx.Response(200, json=wiki.revision_stamp(1000020, "2026-11-25T22:52:44Z"))
    if params.get("rvprop") == "content":
        titles = params["titles"].split("|")
        return httpx.Response(200, json=wiki.articles_reply({t: _infobox(t) for t in titles}))
    return httpx.Response(404)


HISTORY = wiki.sample_history()
"""The season article's statistics table through its revisions (invented)."""
WIKI = httpx.MockTransport(mediawiki)
ROSTER = parse_roster(wiki.squad_html())


async def stub_squad(self, day: date) -> Snapshot:
    return Snapshot([dict(row) for row in ROSTER], NOW.isoformat())


async def stub_positions(self, slugs: list[str]) -> dict[str, str]:
    return {}


async def stub_activity(self, slug: str) -> dict | None:
    return None


Studio.squad = stub_squad  # type: ignore[method-assign]
Studio.positions = stub_positions  # type: ignore[method-assign]
Studio.activity = stub_activity  # type: ignore[method-assign]


def stub_catalog(public: OpenFootball, studio: Studio, football: FootballData | None) -> Catalog:
    """The app's catalogue as ``routes.season_catalog`` builds it, on the stub's readers and
    clock, with the revision reader on the invented history (P2 root step: P2-A R2, P2-B R2)."""
    return Catalog(football=football, openfootball=public, studio=studio,
                   madrid=MadridSeason(transport=WIKI, clock=clock),
                   wikidata=Wikidata(transport=WIKI, clock=clock),
                   infoboxes=Infoboxes(transport=WIKI),
                   revisions=Revisions(transport=WIKI, clock=clock), gates=PASSED_GATES,
                   clock=clock)


centre_routes.season_catalog = stub_catalog


def football() -> FootballData | None:
    if MODE == "keyless":
        return None
    return FootballData("test-only", transport=WORLD.transport(), now=clock, recheck=0,
                        budget=Budget(per_minute=1000, reserve=0))


# ------------------------------------------------------------------ the app


def build() -> FastAPI:
    app = create_centre("Stub", football=football())
    _stub_routes(app)
    return app


SKELETONS = {key: spec for key, spec in site_nav.PAGES.items()
             if spec.file.startswith("season/")}
"""The season pages' templates the stub serves through the shell."""


def _skeleton(request: Request, key: str) -> HTMLResponse:
    if not (site_nav.WEB / SKELETONS[key].file).exists():
        return HTMLResponse(f"<p>web/{SKELETONS[key].file} is not written yet.</p>", 404)
    return HTMLResponse(site_nav.page(request, key))


GALLERY = site_nav.Page("gallery", "", "/__gallery", None, "current", "Components",
                        description="The season pages’ shared components, on invented data.")


def _stub_routes(app: FastAPI) -> None:
    @app.get("/__stub/health", include_in_schema=False)
    def health() -> JSONResponse:
        return JSONResponse({"mode": MODE, "today": TODAY.isoformat()})

    @app.get("/__skeleton/", include_in_schema=False)
    def skeletons() -> HTMLResponse:
        items = "".join(f'<li><a href="/__skeleton/{key}">{key}</a> ({spec.file})</li>'
                        for key, spec in SKELETONS.items())
        return HTMLResponse(f"<!doctype html><title>Skeletons</title><ul>{items}</ul>")

    @app.get("/__skeleton/{key}", include_in_schema=False)
    def skeleton(request: Request, key: str) -> HTMLResponse:
        if key not in SKELETONS:
            return HTMLResponse("<p>No such season page.</p>", 404)
        return _skeleton(request, key)

    @app.get("/__gallery", include_in_schema=False)
    async def gallery(request: Request) -> HTMLResponse:
        return HTMLResponse(await _gallery(request))

    # No skeleton at a page's own address (wave P4, ADR-0037): every index page but the
    # lineup builder is answered by its view, and the builder's address is served only once its
    # wave (L3) builds it, so the stub draws the navigation the hosted app ships (Lineup opens
    # the board, and no page offers the builder's action). Each template stays at
    # /__skeleton/<page>.


# ------------------------------------------------------------------ the component gallery

_GALLERY_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<!--shell:head-->
{sheets}
<style>
/* The gallery's own layout (never shipped): rows of samples, spaced by the tokens. */
.season-gallery-row {{ display: flex; flex-wrap: wrap; align-items: center;
  gap: var(--space-3); }}
.season-gallery-stack {{ display: grid; gap: var(--space-3); }}
.season-gallery-stack > * {{ margin: 0; }}
</style>
</head>
<body>
<!--shell:header-->
<main id="main" class="page-main season-page season-gallery">
<header class="page-header season-header">
<p class="page-scope">Every competition this site reads · Friday 27 November 2026</p>
<h1>Components</h1>
<p class="page-answer">The season pages’ shared components, drawn by the server from the stub’s
invented season, as the pages will compose them.</p>
</header>
<div class="season-layout season-layout-rail">
<div class="season-primary">{primary}</div>
<aside class="season-rail" aria-label="Beside the page">{rail}</aside>
</div>
{freshness}
</main>
<!--shell:footer-->
{scripts}
</body>
</html>
"""


def _section(title: str, body: str, *, more: str = "") -> str:
    slug = ui.e(title.lower().replace(" ", "-"))
    return (f'<section class="season-section" aria-labelledby="g-{slug}">'
            f'<div class="season-section-head"><h2 id="g-{slug}">{ui.e(title)}</h2>{more}</div>'
            f"{body}</section>")


def _card(title: str | None, body: str, *, meta: str = "", link: tuple[str, str] | None = None,
          foot: str = "") -> str:
    """A ``season-card`` as the pages frame a list: its head (title, a count, a way on), its
    rows to its edges, its foot."""
    head = ""
    if title is not None:
        way = (f'<a href="{ui.e(link[0])}">{ui.e(link[1])}</a>' if link else "")
        # The count sits with the title (the head's two ends are the title and the way on).
        count = f' <span class="season-card-meta">{ui.e(meta)}</span>' if meta else ""
        head = (f'<div class="season-card-head"><h3>{ui.e(title)}{count}</h3>'
                f"{way}</div>")
    tail = f'<div class="season-card-foot">{foot}</div>' if foot else ""
    return f'<section class="season-card">{head}{body}{tail}</section>'


def _count(n: int, word: str) -> str:
    return f"{n} {word if n == 1 else word + 'es' if word.endswith('ch') else word + 's'}"


async def _gallery(request: Request) -> str:
    catalog: Catalog = request.app.state.catalog
    links = links_of(request.app)
    day = await catalog.day(TODAY)
    groups: dict[str, list] = {}
    for match in day.value:
        groups.setdefault(match.competition, []).append(match)
    checked = day.freshness.checked
    table_link = ("/match-centre/leagues", "Table")
    rows = "".join(
        _card(BY_SLUG[slug].name,
              ui.match_list(listed, checked=checked, followed=(MADRID_KEY,), links=links,
                            label=f"{BY_SLUG[slug].name} matches"),
              meta=_count(len(listed), "match"), link=table_link)
        for slug, listed in groups.items())
    live = [m for m in day.value if m.status in ("IN_PLAY", "PAUSED")]
    cards = ('<ul class="ui-match-strip ui-strip">'
             + "".join(f"<li>{ui.match_card(m, checked=checked, links=links)}</li>"
                       for m in live) + "</ul>")
    season = await catalog.season_matches("la-liga")
    every = {m.status: m for m in season.value}
    cl = await catalog.season_matches("champions-league")
    pl = await catalog.season_matches("premier-league")
    for match in [*cl.value, *pl.value]:
        every.setdefault(match.status, match)
    shown = [every[s] for s in ("TIMED", "SCHEDULED", "IN_PLAY", "PAUSED", "FINISHED",
                                "POSTPONED", "SUSPENDED", "CANCELLED", "AWARDED") if s in every]
    statuses = _card("A row in each state",
                     ui.match_list(shown, checked=checked, followed=(MADRID_KEY,), links=links,
                                   label="A match in each state"),
                     meta=_count(len(shown), "match"))
    headers = _card("The match header’s words", '<div class="season-card-body '
                    'season-gallery-stack">' + "".join(
                        f"<p>{ui.status(m, checked, header=True)}</p>"
                        for m in [every[s] for s in ("TIMED", "SCHEDULED", "IN_PLAY", "PAUSED",
                                                     "FINISHED", "POSTPONED", "CANCELLED")
                                  if s in every]) + "</div>")
    table = await catalog.table("la-liga")
    full = _card("La Liga", ui.standings(
        table.value, highlight=(MADRID_KEY,), links=links,
        zones={1: "advance", 4: "relegation"},
        legend=(("advance", "Champions League places"), ("relegation", "Relegation")),
        caption="La Liga table"), link=table_link)
    cl_table = await catalog.table("champions-league")
    snippet = _card("Champions League", ui.standings(
        cl_table.value, mode="snippet", highlight=(MADRID_KEY,),
        selected=cl_table.value.rows[-1].team.key if cl_table.value.rows else None,
        links=links, caption="Champions League table"), link=table_link)
    form = derive.form(MADRID_KEY, [*season.value, *cl.value], NOW)
    upcoming = [m for m in season.value if m.status == "TIMED"
                and (m.home.key == MADRID_KEY or m.away.key == MADRID_KEY)]
    madrid = next((m.home if m.home.key == MADRID_KEY else m.away) for m in season.value
                  if MADRID_KEY in (m.home.key, m.away.key))
    nxt = ui.next_match(upcoming[0], team=madrid, links=links) if upcoming else ""
    scorers = await catalog.scorers("la-liga")  # in catalog.SCORERS_ORDER
    leaders = _card("Most goals in La Liga", ui.leader_list(
        scorers.value, links=links, highlight=(MADRID_KEY,), limit=3,
        show_all="/__gallery#g-most-goals"),
        meta=_count(scorers.value[0].listed, "player") if scorers.value else "")
    team = await catalog.team(MADRID_KEY)
    club = team.value
    facts = ui.fact_list([("Ground", club.ground), ("Founded", club.founded),
                          ("Coach", club.coach.name if club.coach else None),
                          ("Area", club.area)], label="Club facts")
    plates = "".join(ui.club_plate(madrid, size) for size in ui.PLATE_SIZES)
    line = " · ".join(str(part) for part in (
        f"Coach {club.coach.name}" if club.coach else None, club.ground,
        f"Founded {club.founded}" if club.founded else None) if part)
    hero = ('<div class="season-hero season-hero-team">'
            + ui.club_plate(madrid, 96, hero=True)
            + '<p class="season-eyebrow">Spain · La Liga · Champions League</p>'
            + f'<p class="season-hero-name">{ui.e(madrid.short)}</p>'
            + f'<p class="season-hero-facts">{ui.e(line)}</p>'
            + '<div class="season-hero-actions">'
            + ui.follow_button("team", 86, "Real Madrid", pressed=True) + "</div></div>")
    follows = (ui.follow_button("team", 90001, "A FC")
               + ui.follow_button("match", "x", "Real Madrid v Norte", icon=True))
    form_card = _card("Real Madrid’s form", '<div class="season-card-body">'
                      + ui.form_strip(form) + "</div>")
    states = ('<div class="season-gallery-stack">'
              + ui.empty("No matches in the competitions this site reads on Tuesday "
                         "1 December.", href="/__gallery",
                         action="Next matches: Wednesday 2 December")
              + ui.unavailable("football-data.org") + "</div>")
    primary = "".join([
        _section("In play now", cards),
        _section("Match rows", rows),
        _section("Every status", statuses + headers),
        _section("Standings", full),
        _section("Most goals", leaders),
        _section("Form", form_card),
        _section("Plates", f'<div class="season-gallery-row">{plates}</div>{hero}'),
        _section("Facts", _card("Club facts", '<div class="season-card-body">' + facts
                                + "</div>")),
        _section("Follow", f'<div class="season-gallery-row">{follows}</div>'),
        _section("States", states),
    ])
    rail = _section("Next match", nxt) + _section("Table snippet", snippet)
    # football-data.org's credit is the footer's, as on every page (site_nav.footer_markup,
    # from the sources the reply used), never a second time in the body.
    freshness = ('<div class="season-freshness">' + ui.freshness_line(day.freshness) + "</div>"
                 + ui.about(["Results are reported by the source.", table.value.order,
                             "Line-ups, minutes and ratings are not in the free sources."]))
    sheets = "".join(f'<link rel="stylesheet" href="{site_nav.asset_url(name)}">'
                     for name in ("season/season-components.css",)
                     if (site_nav.WEB / name).exists())
    scripts = "".join(f'<script src="{site_nav.asset_url(name)}"></script>'
                      for name in ("season/kit.js",) if (site_nav.WEB / name).exists())
    markup = _GALLERY_PAGE.format(sheets=sheets, primary=primary, rail=rail,
                                  freshness=freshness, scripts=scripts)
    spec = replace(GALLERY, sources=tuple(credit for credit in day.credits
                                          if credit in site_nav.SOURCES))
    return site_nav.render(markup, spec, site_nav.served_paths(request.app), today=TODAY,
                           versioned=True)


async def hold(catalog: Catalog) -> None:
    """What the warm run keeps in production, read once as the app starts: La Liga's and the
    Champions League's seasons, La Liga's clubs, Real Madrid's facts and each of his players'
    matchday-squad lists (``Catalog.named``), so the Match page's squad sheet, the builder's
    named criteria and Following read on the stub as they do with real data (C02)."""
    if catalog.football is None:
        return
    for slug in ("la-liga", "champions-league"):
        await catalog.season_matches(slug)
    await catalog.teams("la-liga")
    if WIKI_MODE == "refuse":  # Wikipedia refuses: nothing of Real Madrid's article to hold
        return
    facts = (await catalog.madrid()).value
    for person in facts.people:
        if person.fd_id is not None:
            await catalog.named(person.ref.key)


app = build()
asyncio.run(hold(app.state.catalog))


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("GALACTICO_STUB_PORT", "8112"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning",
                timeout_keep_alive=3600)

