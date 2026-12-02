"""Leagues and Competition (PLAN P1-B; PR 6.3, 6.4): LG-1 to LG-6 and CP-1 to CP-11.

Each test targets one way these pages could mislead a reader or break a rule:

- a table out of the source's order, a tie split into two positions, an order line that is not
  the reply's, an in-play result moving a table (CP-2, CP-3, CP-8);
- a zone drawn where no rule is written, or without its words (CP-6, ``test_zones.py`` holds
  each rule);
- gold on a row the address does not select (CP-7);
- a missing count printed as 0, an assists list holding a player with none (CP-4, CP-5);
- a cup page showing a tie that is not Real Madrid's (CP-9);
- a view spending more football-data.org requests than its cap (CP-11, LG budget);
- a competition the sources can't reach listed, or a crest anywhere (LG-3, LG-5);
- an address with two spellings (PR 3.3), a sentence the copy guard refuses (R3), a reply key
  the key guard refuses (B5), a page that fails without football-data.org (G-9).

Every club, player, id and result is invented (``rich_world`` below and ``season_v4``): no
recorded reply and none of the design's example sentences (R7). Nothing leaves the process.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import season_v4 as v4
import season_wiki as wiki
from fastapi.testclient import TestClient

from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.feed import Snapshot
from galactico.match_centre.openfootball import OpenFootball
from galactico.match_centre.openligadb import OpenLigaDB
from galactico.match_centre.public import create_centre
from galactico.match_centre.season import zones
from galactico.match_centre.season.budget import Budget
from galactico.match_centre.season.catalog import PASSED_GATES, SCORERS_ORDER
from galactico.match_centre.season.derive import DERIVED_ORDER
from galactico.match_centre.season.football_data import TABLE_ORDER, FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.model import StandingRow, Table, TeamRef
from galactico.match_centre.season.views import competitions as view
from galactico.match_centre.season.views import competitions_copy as copy
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata

ROOT = Path(__file__).resolve().parents[1]
BROWSER = {"accept": "text/html,application/xhtml+xml"}
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""The worlds' clock: Friday 27 November 2026, 19:00 in Madrid."""
TODAY = date(2026, 11, 27)


# ------------------------------------------------------------------ a fuller invented season


@dataclass(frozen=True)
class Spec:
    """One invented league: its code, its clubs, its first matchday's Friday, the matchday in
    course and how many matchdays it lists."""

    code: str
    clubs: tuple[v4.Club, ...]
    start: date
    current: int
    rounds: int | None = None


def _club(club_id: int, name: str, tla: str, area: str, code: str) -> v4.Club:
    return v4.Club(club_id, f"{name} FC", name, tla, area, code, venue=f"Estadio {name}")


def _clubs(base: int, names: str, area: str, code: str) -> tuple[v4.Club, ...]:
    found = []
    for n, name in enumerate(names.split(", ")):
        tla = re.sub(r"[^A-Z]", "", name.upper())[:3]
        found.append(_club(base + n, name, tla, area, code))
    return tuple(found)


LIGA = (v4.MADRID, v4.A_FC, v4.NORTE, v4.RIBERA) + _clubs(
    91001, "Sierra, Puerto, Vallejo, Montaña, Rio Claro, Llano, Faro, Bahia, Torre, Cumbre, "
    "Arena, Olivo, Pinar, Brisa, Duna, Roca", "Spain", "ESP")
EUROPE = (v4.MADRID, v4.TEST_ROMA, v4.TEST_PORTO, v4.NORD) + _clubs(
    92001, "Alpenstadt, Baltica, Carpathia, Danubia, Elbtal, Fjordby, Gallia, Helvetia, "
    "Istria, Jutland, Karst, Lusitania, Moselle, Nordheim, Oderland, Pannonia, Quarnero, "
    "Rheinau, Savoia, Thracia, Ulster, Valdora, Wessex, Ystad, Zeeland, Adriatica, Bohemia, "
    "Corvinia, Dalmatia, Estland, Flandria, Gotland", "Europe", "EUR")
ENGLAND = (v4.TEST_ALBION, v4.TEST_CITY) + _clubs(
    93001, "Ashford, Brookvale, Calder, Dunmore, Eastbridge, Fenwick, Greywater, Harlow, "
    "Ironside, Kingsmere, Larkhill, Millbrook, Northgate, Oakfield, Pennant, Redcliffe, "
    "Stonebury, Thornbury", "England", "ENG")
GERMANY = (v4.NORD,) + _clubs(
    94001, "Auental, Bergheim, Celle Nord, Dorfmark, Eichwald, Felsberg, Grunau, Hafenstadt, "
    "Isarau, Kieferbach, Lindental, Moorland, Neuhafen, Ostwald, Querbach, Rabenau, Seetal",
    "Germany", "DEU")
ITALY = (v4.TEST_ROMA,) + _clubs(
    95001, "Ancona Vecchia, Borgo Alto, Capo Rosso, Dolomia, Etna Sud, Fiume Verde, "
    "Golfo Blu, Isola Nord, Lago Fondo, Monte Bianco Sud, Nebbia, Orvieto Nuova, Pianura, "
    "Riva Lunga, Sasso, Tevere Nord, Umbra, Valle Lunga, Zefiro", "Italy", "ITA")
LEAGUES = {
    "PD": Spec("PD", LIGA, date(2026, 8, 14), 16),
    "CL": Spec("CL", EUROPE, date(2026, 9, 15), 6, rounds=8),
    "PL": Spec("PL", ENGLAND, date(2026, 8, 21), 13),
    "BL1": Spec("BL1", GERMANY, date(2026, 8, 28), 12),
    "SA": Spec("SA", ITALY, date(2026, 8, 21), 13),
}
STRENGTH = {86: 17, 90001: 9, 90002: 7, 90003: 3, 91001: 18, 91002: 12, 90011: 13, 92001: 16,
            90021: 15, 93001: 14, 90013: 14, 94001: 12, 95001: 13}


def _pairs(clubs: tuple[v4.Club, ...], rounds: int) -> list[list[tuple[v4.Club, v4.Club]]]:
    """A double round robin by the circle method (each club once a matchday), home and away
    alternating; the second half mirrors the first."""
    ids = list(clubs)
    half = []
    for r in range(len(ids) - 1):
        day = []
        for n in range(len(ids) // 2):
            a, b = ids[n], ids[-1 - n]
            day.append((a, b) if (r + n) % 2 == 0 else (b, a))
        half.append(day)
        ids = [ids[0], ids[-1], *ids[1:-1]]
    every = half + [[(b, a) for a, b in day] for day in half]
    return every[:rounds]


def _result(home: v4.Club, away: v4.Club, md: int) -> tuple[int, int]:
    seed = int(hashlib.sha256(f"{home.id}-{away.id}-{md}".encode()).hexdigest()[:8], 16)
    edge = STRENGTH.get(home.id, 8) - STRENGTH.get(away.id, 8) + 2
    home_goals = max(0, (seed % 4) + (1 if edge > 4 else 0) - (1 if edge < -6 else 0))
    away_goals = max(0, ((seed >> 4) % 3) + (1 if edge < -3 else 0) - (1 if edge > 8 else 0))
    return home_goals, away_goals


_TIMES = ("T19:00:00Z", "T13:00:00Z", "T15:15:00Z", "T17:30:00Z", "T20:00:00Z", "T13:00:00Z",
          "T15:15:00Z", "T17:30:00Z", "T20:00:00Z", "T19:00:00Z")
"""Kick-offs across a matchday's weekend (UTC): Friday, then Saturday, then Sunday, Monday."""


def _kickoff(spec: Spec, md: int, n: int) -> str:
    gap = 14 if spec.code == "CL" else 7
    start = spec.start + timedelta(days=gap * (md - 1))
    day = start + timedelta(days=0 if n == 0 else 1 if n < 5 else 2 if n < 9 else 3)
    if spec.code == "CL":
        day = start + timedelta(days=0 if n < 9 else 1)
        return f"{day.isoformat()}T{'17:45' if n % 9 < 2 else '20:00'}:00Z"
    return day.isoformat() + _TIMES[n % len(_TIMES)]


def _league_matches(spec: Spec) -> list[dict]:
    rounds = spec.rounds or 2 * (len(spec.clubs) - 1)
    found = []
    stage = "LEAGUE_STAGE" if spec.code == "CL" else "REGULAR_SEASON"
    for md, day in enumerate(_pairs(spec.clubs, rounds), start=1):
        for n, (home, away) in enumerate(day):
            utc = _kickoff(spec, md, n)
            when = datetime.fromisoformat(utc.replace("Z", "+00:00"))
            match_id = 400000 + 1000 * list(LEAGUES).index(spec.code) * 10 + md * 40 + n
            common = dict(code=spec.code, matchday=md, stage=stage, current_matchday=spec.current)
            if when + timedelta(hours=2) <= NOW:
                result = _result(home, away, md)
                found.append(v4.match(match_id, utc, home, away, status="FINISHED",
                                      result=result, half_time=(result[0] // 2, result[1] // 2),
                                      **common))
            elif when <= NOW:
                found.append(v4.match(match_id, utc, home, away, status="IN_PLAY",
                                      result=(1, 0), half_time=(1, 0), **common))
            else:
                found.append(v4.match(match_id, utc, home, away, status="TIMED", **common))
    return found


def _tournament(code: str, groups: dict[str, tuple[v4.Club, ...]], semis: list[tuple],
                final: tuple, first: date) -> list[dict]:
    found, n = [], 0
    for letter, clubs in groups.items():
        for md, day in enumerate(_pairs(clubs, 3), start=1):
            for home, away in day:
                n += 1
                utc = (first + timedelta(days=4 * (md - 1))).isoformat() + "T19:00:00Z"
                result = _result(home, away, md)
                found.append(v4.match(500000 + 100 * len(code) + n, utc, home, away,
                                      code=code, status="FINISHED", result=result,
                                      half_time=(0, 0), matchday=md, stage="GROUP_STAGE",
                                      group=f"GROUP_{letter}"))
    for home, away, utc, result in [*semis, final]:
        n += 1
        stage = "FINAL" if (home, away, utc, result) == final else "SEMI_FINALS"
        status = "FINISHED" if result else "TIMED"
        found.append(v4.match(500000 + 100 * len(code) + n, utc, home, away, code=code,
                              status=status, result=result, half_time=(0, 0) if result else None,
                              matchday=None, stage=stage))
    return found


WORLD_CUP = {"A": (v4.TESTLAND,) + _clubs(96001, "Arcadia, Borealia, Cimbria", "World", "INT"),
             "B": _clubs(96011, "Daria, Eldora, Florin, Galdia", "World", "INT")}
LIBERTADORES = {"A": _clubs(97001, "Andina, Bravo Sur, Cerro Azul, Delta", "South America",
                            "SAM"),
                "B": _clubs(97011, "Estero, Frontera, Guarani Sur, Huerta", "South America",
                            "SAM")}


class RichWorld(v4.World):
    """``season_v4.World`` with a fuller season: twenty clubs in La Liga, thirty-six in the
    Champions League's league phase, five leagues, two finished or finishing tournaments with
    group tables, and the current matchdays football-data.org would state."""

    matchdays: dict[str, int] = {}

    def body(self, path: str, query: dict[str, str]):
        for prefix, kind in self.fail.items():  # ``fail`` wins here too, as in ``v4.World``
            if path.startswith(prefix):
                return v4.error(kind)
        parts = [p for p in path.split("/") if p]
        if parts == ["competitions"]:
            return 200, v4.competitions(winners=self.winners, matchdays=self.matchdays)
        if (len(parts) == 3 and parts[1] in ("WC", "CLI") and parts[2] == "standings"
                and parts[1] in self.matches):
            code = parts[1]
            tables = []
            groups = WORLD_CUP if code == "WC" else LIBERTADORES
            for letter, clubs in groups.items():
                rows = v4.table_rows([m for m in self.matches[code]
                                      if m["group"] == f"GROUP_{letter}"], clubs)
                tables.append({"stage": "GROUP_STAGE", "type": "TOTAL",
                               "group": f"GROUP_{letter}", "table": rows})
            meta = v4.COMPETITION_META[code]
            return 200, {"filters": {"season": "2026"},
                         "area": v4.area(meta["area"][1], meta["area"][2], meta["area"][0]),
                         "competition": v4.competition_ref(code),
                         "season": v4.season_ref(code, current_matchday=None),
                         "standings": tables}
        return super().body(path, query)


def _players(club: v4.Club, n: int = 3) -> tuple[v4.Player, ...]:
    family = club.short.split()[0]
    return tuple(v4.Player(fd_id=800000 + (club.id % 100000) * 10 + k,
                           name=f"{first} {family}{'ez' if k == 2 else ''}",
                           born=f"199{k + 2}-0{k + 1}-1{k}", nationality=club.area,
                           position=("Goalkeeper", "Defence", "Offence")[k], shirt=None,
                           group=None, wp_title=None, wp_name=None)
                 for k, first in enumerate(("Alvaro", "Bruno", "Ciro")[:n]))


def rich_world() -> RichWorld:
    """The fuller invented season (module docstring): every number in it is code."""
    world = RichWorld()
    world.available = 1000
    for code, spec in LEAGUES.items():
        world.matches[code] = _league_matches(spec)
        world.clubs[code] = list(spec.clubs)
    pd = world.matches["PD"]
    # Matchday 16 is this weekend: one match in play on Friday evening, Real Madrid at home
    # on Saturday night, the rest to come.
    sixteen = [m for m in pd if m["matchday"] == 16]
    playing = next(m for m in sixteen if 86 not in (m["homeTeam"]["id"], m["awayTeam"]["id"]))
    playing.update(utcDate="2026-11-27T17:30:00Z", status="IN_PLAY")
    playing["score"].update(fullTime={"home": 1, "away": 0}, halfTime={"home": 1, "away": 0})
    for m in sixteen:
        if 86 in (m["homeTeam"]["id"], m["awayTeam"]["id"]):
            m["utcDate"] = "2026-11-28T20:00:00Z"
            if m["awayTeam"]["id"] == 86:
                m["homeTeam"], m["awayTeam"] = m["awayTeam"], m["homeTeam"]
    # A Madrid match of matchday 20 brought forward to Wednesday 2 December (a rescheduled
    # match stays under its matchday, with its own date), and one postponed in matchday 12.
    for m in pd:
        if m["matchday"] == 20 and 86 in (m["homeTeam"]["id"], m["awayTeam"]["id"]):
            m["utcDate"] = "2026-12-02T20:00:00Z"
        if m["matchday"] == 12 and m["id"] % 40 == 3:
            m["status"], m["score"]["fullTime"] = "POSTPONED", {"home": None, "away": None}
            m["score"]["winner"] = None
    world.matches["WC"] = _tournament(
        "WC", WORLD_CUP,
        [(v4.TESTLAND, WORLD_CUP["B"][0], "2026-07-14T19:00:00Z", (2, 0)),
         (WORLD_CUP["B"][1], WORLD_CUP["A"][1], "2026-07-15T19:00:00Z", (1, 1))],
        (v4.TESTLAND, WORLD_CUP["B"][1], "2026-07-19T19:00:00Z", (2, 1)), date(2026, 6, 11))
    world.matches["CLI"] = _tournament(
        "CLI", LIBERTADORES,
        [(LIBERTADORES["A"][0], LIBERTADORES["B"][1], "2026-10-21T23:30:00Z", (2, 1)),
         (LIBERTADORES["B"][0], LIBERTADORES["A"][2], "2026-10-22T23:30:00Z", (0, 1))],
        (LIBERTADORES["A"][0], LIBERTADORES["A"][2], "2026-11-28T20:00:00Z", None),
        date(2026, 4, 1))
    world.clubs["WC"] = [c for g in WORLD_CUP.values() for c in g]
    world.clubs["CLI"] = [c for g in LIBERTADORES.values() for c in g]
    world.winners = {"WC": v4.TESTLAND}
    world.matchdays = {"PD": 16, "CL": 6, "PL": 13, "BL1": 12, "SA": 13}
    squads = {c.id: _players(c) for code in LEAGUES for c in world.clubs[code]}
    squads[86] = v4.SQUAD
    world.squads = squads
    by_name = {p.name: p for p in v4.SQUAD}
    lines = [v4.scorer(by_name["Kai Delantero"], v4.MADRID, 11, assists=4, penalties=2),
             v4.scorer(by_name["Vinicio Ala"], v4.MADRID, 7, assists=6),
             v4.scorer(by_name["Carlos Punta"], v4.MADRID, 4, assists=None, penalties=None)]
    for n, club in enumerate(LIGA[1:]):
        striker = squads[club.id][2]
        goals = max(1, 12 - n // 2 - (n % 3))
        lines.append(v4.scorer(striker, club, goals, assists=(n % 5) or None,
                               penalties=(n % 4) or None))
        if n % 3 == 0:
            lines.append(v4.scorer(squads[club.id][1], club, max(1, goals // 3),
                                   assists=n % 2 or None))
    world.scorer_lines["PD"] = lines
    world.scorer_lines["CL"] = [v4.scorer(by_name["Kai Delantero"], v4.MADRID, 6, assists=2),
                                v4.scorer(squads[92001][2], EUROPE[4], 5),
                                v4.scorer(squads[90011][2], v4.TEST_ROMA, 5, assists=1)]
    world.scorer_lines["PL"] = [v4.scorer(squads[c.id][2], c, 13 - n, assists=n % 4 or None)
                                for n, c in enumerate(ENGLAND[:10])]
    played = [m["id"] for m in pd if m["status"] == "FINISHED"
              and 86 in (m["homeTeam"]["id"], m["awayTeam"]["id"])]
    world.named = {p.fd_id: played for p in v4.SQUAD}
    return world


# ------------------------------------------------------------------ the apps


def _wiki(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    if params.get("action") == "parse":
        return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                         wiki.squad_html()))
    if params.get("rvprop") in ("timestamp|ids", "ids"):
        return httpx.Response(200, json=wiki.revision_stamp(1000020, "2026-11-25T22:52:44Z"))
    return httpx.Response(404)


def _no_free_feeds(monkeypatch) -> None:
    async def of_season(self, code: str, year: int) -> Snapshot:
        return Snapshot([], NOW.isoformat())

    async def ol_season(self, shortcut: str, year: int) -> Snapshot:
        return Snapshot([], NOW.isoformat())

    monkeypatch.setattr(OpenFootball, "season", of_season)
    monkeypatch.setattr(OpenLigaDB, "season", ol_season)


def app_for(world: v4.World | None, *, budget: int = 1000, now: datetime = NOW):
    """The hosted app on ``world`` (``None``: no key), Wikipedia's invented season article,
    the free feeds answering empty, at the worlds' clock (``now``)."""
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=lambda: now,
                                recheck=0, budget=Budget(per_minute=budget, reserve=0))
    app = create_centre("Test", football=football)
    transport = httpx.MockTransport(_wiki)
    app.state.catalog.__init__(
        football=football, openfootball=app.state.catalog.openfootball,
        studio=app.state.catalog.studio,
        madrid=MadridSeason(transport=transport, clock=lambda: now),
        wikidata=Wikidata(transport=httpx.MockTransport(lambda r: httpx.Response(404)),
                          clock=lambda: now),
        infoboxes=Infoboxes(transport=httpx.MockTransport(lambda r: httpx.Response(404))),
        gates=PASSED_GATES, clock=lambda: now)
    return app


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    _no_free_feeds(monkeypatch)


@pytest.fixture
def rich():
    world = rich_world()
    with TestClient(app_for(world)) as client:
        client.world = world
        yield client


def page(client: TestClient, path: str) -> str:
    reply = client.get(path, headers=BROWSER, follow_redirects=False)
    assert reply.status_code == 200, (path, reply.status_code, reply.text[:300])
    return reply.text


def answer_of(text: str) -> str:
    return html.unescape(re.search(r'<p class="page-answer">(.*?)</p>', text, re.S).group(1))


def rows_of(text: str) -> list[tuple[str, str]]:
    """(club key, Pos cell text without its hidden words) of every table row, in order."""
    found = []
    for key, pos in re.findall(r'<tr data-club="([^"]+)"[^>]*><td data-col="pos">([^<]*)',
                               text):
        found.append((key, pos))
    return found


# ------------------------------------------------------------------ Leagues (LG-1 to LG-6)


def test_leagues_lists_madrids_competitions_first_then_the_fixed_order_by_area(rich):
    text = page(rich, "/competitions")
    page(rich, "/competitions")  # warm: each view reads what the last left
    text = page(rich, "/competitions")
    names = re.findall(r'class="cp-league-name">([^<]+)<', text)
    madrid = re.findall(r'<li class="season-card cp-mcard"[^>]*><div class="season-card-head">'
                        r'<h3><a href="/competitions/([a-z-]+)">', text)
    assert madrid == ["la-liga", "champions-league", "copa-del-rey", "supercopa"]
    # LG-1: the fixed order (PR 2.1), grouped by area in it, printed.
    assert names[:5] == ["Premier League", "Championship", "Bundesliga", "Serie A", "Ligue 1"]
    assert '<p class="ui-order">Real Madrid’s competitions first, then a fixed order by country.' \
        in text
    areas = re.findall(r'<h3 class="cp-area-name" id="cp-area-\d+">([^<]+)</h3>', text)
    assert areas[:4] == ["England", "Germany", "Italy", "France"]
    # LG-4: the two cups say they hold Real Madrid's ties only.
    for cup in ("Copa del Rey", "Supercopa de España"):
        card = text[text.index(f">{cup}</a>"):]
        assert "Real Madrid’s ties only" in card[:400]


def test_the_leagues_answer_gives_madrids_places_as_the_standings_reply_has_them(rich):
    for _ in range(3):
        text = page(rich, "/competitions")
    said = answer_of(text)
    data = rich.get("/api/season/competitions").json()
    liga = rich.get("/api/season/competitions/la-liga").json()["tables"][0]["rows"]
    europe = rich.get("/api/season/competitions/champions-league").json()["tables"][0]["rows"]
    pos = next(r for r in liga if r["team"]["fd_id"] == 86)
    cl = next(r for r in europe if r["team"]["fd_id"] == 86)
    # LG-2: the answer's places are the standings' places.
    assert said.startswith(f"Real Madrid are {copy.ordinal(pos['position'])} in La Liga and "
                           f"{copy.ordinal(cl['position'])} of {len(europe)} in the Champions "
                           "League league phase; next, ")
    assert said.endswith("in La Liga on Saturday 28 November.")
    assert data["answer"] == said and scan_labels([said]) == []
    madrid = {c["slug"]: c for c in data["madrid"]}
    assert madrid["la-liga"]["madrid"]["position"] == pos["position"]
    assert madrid["la-liga"]["madrid"]["points"] == pos["points"]
    assert madrid["la-liga"]["line"] == "Matchday 16 of 38"
    # X-04: the current matchday is worked out from the season's dates wherever they are
    # read: the league phase's matchday 6 was played on 24 and 25 November, so the matchday
    # in course on the 27th is the next one to be played (football-data.org says 6).
    assert madrid["champions-league"]["line"] == "League phase · Matchday 7 of 8"


def test_leagues_makes_at_most_two_requests_cold_and_says_what_is_still_loading():
    world = rich_world()
    with TestClient(app_for(world)) as client:
        text = page(client, "/competitions")
        assert len(world.calls) <= view.LEAGUES_CAP
        assert "Part of this page is still loading. Reload in a minute to see the rest." in \
            html.unescape(text)
        reply = client.get("/competitions", headers=BROWSER)
        assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=30")
        # Each later view adds at most two, until every row is read; then none.
        for _ in range(12):
            before = len(world.calls)
            page(client, "/competitions")
            assert len(world.calls) - before <= view.LEAGUES_CAP
        before = len(world.calls)
        warm = page(client, "/competitions")
        assert len(world.calls) == before, "a warm view makes no request"
        assert "still loading" not in warm


def test_a_competition_the_key_cannot_reach_is_not_listed_and_its_address_is_not_covered():
    # football-data.org lists the Eredivisie, but this world refuses its resources (403): once
    # its table is asked for, it leaves Leagues. A 403 for a competition the site lists is an
    # outage held briefly (V1-A2-15, V2): its address says football-data.org can't be read
    # right now, served degraded, never "not covered" for a day. A competition behind a gate
    # not passed (the Europa League) stays "not covered".
    world = rich_world()
    with TestClient(app_for(world)) as client:
        for _ in range(12):
            text = page(client, "/competitions")
        assert ">Eredivisie<" not in text and ">Serie A<" in text
        refused = client.get("/competitions/eredivisie", headers=BROWSER)
        assert "Competition not covered" not in html.unescape(refused.text)
        assert "football-data.org can’t be read right now" in html.unescape(refused.text)
        assert refused.headers["vercel-cdn-cache-control"].startswith("s-maxage=30,")
        missing = client.get("/competitions/europa-league", headers=BROWSER)
        assert missing.status_code == 404
        assert "<h1>Competition not covered</h1>" in html.unescape(missing.text)
        unknown = client.get("/competitions/nowhere-league", headers=BROWSER)
        assert unknown.status_code == 404
        assert "<h1>Competition not found</h1>" in html.unescape(unknown.text)
        assert client.get("/api/season/competitions/nowhere-league").json() == {
            "detail": "We can’t find this competition in the sources this site reads."}


def test_no_crest_emblem_or_flag_reaches_a_page_or_a_reply(rich):
    for path in ("/competitions", "/competitions/la-liga", "/competitions/la-liga?tab=goals",
                 "/competitions/la-liga?tab=clubs", "/competitions/world-cup",
                 "/api/season/competitions", "/api/season/competitions/la-liga?tab=clubs"):
        text = rich.get(path, headers=BROWSER).text
        assert "<img" not in text and "crests." not in text and "example.invalid" not in text
        assert "clubColors" not in text and "emblem" not in text


# ------------------------------------------------------------------ Competition: Table


def test_the_first_view_holds_the_header_the_answer_and_the_table(rich):
    text = page(rich, "/competitions/la-liga")
    # CP-1: the scope line, the H1, the answer and the Table tab's panel are in the HTML.
    assert '<p class="page-scope">Spain · 2026/27 · Matchday 16 of 38</p>' in text
    assert "<h1>La Liga</h1>" in text
    assert 'id="cp-panel-table" aria-labelledby="cp-tab-table" data-loaded>' in text
    assert len(rows_of(text)) == 20
    assert 'aria-selected="true" data-panel="/api/season/competitions/la-liga/panel?tab=table"' \
        in text
    for tab in ("matches", "goals", "clubs"):
        assert f'id="cp-panel-{tab}" aria-labelledby="cp-tab-{tab}" hidden></div>' in text


def test_all_matches_is_the_sources_order_row_for_row_with_its_order_line(rich):
    text = page(rich, "/competitions/la-liga")
    data = rich.get("/api/season/competitions/la-liga").json()
    table = data["tables"][0]
    # CP-2 and CP-3: the source's positions in its order; the order line is the reply's.
    assert [(r["team"]["key"], str(r["position"])) for r in table["rows"]] == rows_of(text)
    assert table["order"] == TABLE_ORDER
    assert f'<p class="ui-order">{TABLE_ORDER}</p>' in text
    raw = v4.table_rows(rich.world.matches["PD"], LIGA)
    assert [r["team"]["id"] for r in raw] == [r["team"]["fd_id"] for r in table["rows"]]


def test_the_answer_recomputes_from_the_table(rich):
    data = rich.get("/api/season/competitions/la-liga").json()
    rows = data["tables"][0]["rows"]
    first, second = rows[0], rows[1]
    said = data["answer"]
    assert said.startswith(f"{first['team']['short']} lead La Liga with {first['points']} "
                           f"points from {first['played']} matches, "
                           f"{first['points'] - second['points']} ahead of ")
    assert scan_labels([said, data["scope"]]) == []


def test_home_away_and_a_date_follow_the_declared_order_and_print_it(rich):
    for asked in ("view=home", "view=away", "after=2026-10-31"):
        text = page(rich, f"/competitions/la-liga?{asked}")
        data = rich.get(f"/api/season/competitions/la-liga?{asked}").json()
        table = data["tables"][0]
        assert table["order"] == DERIVED_ORDER
        assert f'<p class="ui-order">{DERIVED_ORDER}</p>' in text
        keys = [(r["points"], r["goal_difference"], r["goals_for"]) for r in table["rows"]]
        assert keys == sorted(keys, reverse=True)
        assert [(r["team"]["key"], ("=" if r["shared"] else "") + str(r["position"]))
                for r in table["rows"]] == rows_of(text)
        # No zone on a home or away table; a date's table keeps the rule's zones.
        assert ('data-zone=' in text) == asked.startswith("after")


def test_a_three_way_tie_shares_one_position_and_the_next_club_skips_past_it():
    from galactico.match_centre.season import derive
    from galactico.match_centre.season.football_data import normalise_matches
    from galactico.match_centre.season.model import Match, from_json

    def club(n: int) -> v4.Club:
        return v4.Club(n, f"Club {n}", f"Club {n}", f"C{n:02}")

    def match(n: int, home: int, away: int, result: tuple[int, int], day: str) -> dict:
        return v4.match(n, f"{day}T18:00:00Z", club(home), club(away), status="FINISHED",
                        result=result)

    raw = [match(1, 1, 4, (1, 0), "2026-09-01"), match(2, 2, 5, (1, 0), "2026-09-01"),
           match(3, 3, 6, (1, 0), "2026-09-01"), match(4, 4, 5, (2, 2), "2026-09-08")]
    matches = [from_json(Match, m) for m in normalise_matches(
        v4.day(raw, "2026-09-01", "2026-09-08"), NOW.isoformat())]
    table = derive.table(matches, view="home")
    positions = [pos for _, pos in rows_of(view.table_markup(table, links=view.ui.NO_LINKS))]
    # Clubs 1, 2 and 3 each won 1–0 at home: "=1" three times, by name; the next is 4th.
    assert positions[:4] == ["=1", "=1", "=1", "4"]
    assert [r.team.fd_id for r in table.rows[:3]] == [1, 2, 3]


def test_no_in_play_result_moves_a_table(rich):
    data = rich.get("/api/season/competitions/la-liga?view=home").json()
    live = [m for m in rich.world.matches["PD"] if m["status"] == "IN_PLAY"]
    assert live, "the world has a match in play"
    home = live[0]["homeTeam"]["id"]
    row = next(r for r in data["tables"][0]["rows"] if r["team"]["fd_id"] == home)
    finished = [m for m in rich.world.matches["PD"] if m["status"] == "FINISHED"
                and m["homeTeam"]["id"] == home]
    assert row["played"] == len(finished)
    text = html.unescape(page(rich, "/competitions/la-liga"))
    # X-01: the line names the match in play (the source's table here doesn't count it);
    # never "aren't in the table" beside a table that might.
    named = (f"{live[0]['homeTeam']['shortName']} v {live[0]['awayTeam']['shortName']} is in "
             "play: the table counts finished matches only until full time.")
    assert text.count(named) == 1 and copy.IN_PLAY_LINE not in text


def test_zones_are_drawn_from_the_rule_with_words_in_the_row_and_the_legend(rich):
    text = page(rich, "/competitions/la-liga")
    zoned = re.findall(r'<tr data-club="[^"]+"[^>]*data-zone="([a-z-]+)"><td data-col="pos">'
                       r'(\d+)<span class="sr-only">([^<]+)</span>', text)
    # CP-6: places 18 to 20, each with its words, and the legend.
    assert [(z, int(p)) for z, p, _ in zoned] == [("relegation", 18), ("relegation", 19),
                                                  ("relegation", 20)]
    assert all(words == ", a relegation place" for _, _, words in zoned)
    assert '<ul class="ui-standings-legend"><li data-zone="relegation">Places 18–20: ' \
           'relegation</li></ul>' in text
    europe = page(rich, "/competitions/champions-league")
    # Eight rows and the legend's item; sixteen and the legend's.
    assert europe.count('data-zone="advance"') == 9 and europe.count('data-zone="playoff"') == 17
    assert "Places 1–8: round of 16" in europe and "Places 9–24: knockout play-off round" in europe
    # A competition with no rule draws none and says so in About.
    england = page(rich, "/competitions/premier-league")
    assert 'data-zone="relegation"' in england
    eredivisie = rich.get("/api/season/competitions/eredivisie", headers=BROWSER)
    assert "data-zone" not in eredivisie.text


def test_club_selects_its_row_in_gold_and_nothing_else_is(rich):
    plain = page(rich, "/competitions/la-liga")
    assert "data-selected" not in plain
    chosen = page(rich, "/competitions/la-liga?club=86")
    # CP-7: one selected row, Real Madrid's.
    assert chosen.count("data-selected") == 1
    assert re.search(r'<tr data-club="86-real-madrid" data-highlight data-selected '
                     r'aria-current="true"', chosen)
    other = page(rich, "/competitions/la-liga?club=91001")
    assert re.search(r'<tr data-club="91001-sierra"[^>]*data-selected', other)


def test_the_form_column_is_derived_and_says_its_results_in_words(rich):
    text = page(rich, "/competitions/la-liga")
    data = rich.get("/api/season/competitions/la-liga").json()["tables"][0]
    letters = data["form"]["86-real-madrid"]
    assert 1 <= len(letters) <= 5
    from galactico.match_centre.season.derive import form
    from galactico.match_centre.season.football_data import normalise_matches
    from galactico.match_centre.season.model import Match, from_json

    matches = [from_json(Match, m) for m in normalise_matches(
        v4.season_matches("PD", rich.world.matches["PD"]), NOW.isoformat())]
    madrid = next(m.home for m in matches if m.home.fd_id == 86)
    assert list(form(madrid, matches, TODAY + timedelta(days=1)).outcomes) == letters
    words = {"W": "won", "D": "drew", "L": "lost"}
    assert (f"Last {len(letters)} results, oldest first: "
            + ", ".join(words[o] for o in letters)) in text


# ------------------------------------------------------------------ Matches tab


def test_the_matches_tab_opens_on_the_current_matchday_grouped_by_day(rich):
    text = page(rich, "/competitions/la-liga?tab=matches")
    assert re.search(r'<a class="cp-md" href="/competitions/la-liga\?tab=matches&amp;'
                     r'matchday=16" aria-current="page" data-current>', text)
    days = [d.strip() for d in re.findall(
        r'class="season-card cp-day"><div class="season-card-head"><h3>([^<]+)<', text)]
    assert days[0] == "Friday 27 November" and len(days) >= 3
    data = rich.get("/api/season/competitions/la-liga?tab=matches").json()
    assert data["matchday"] == 16 and data["order"] == copy.MATCHES_ORDER
    kicks = [m["kickoff_utc"] for d in data["days"] for m in d["matches"]]
    assert kicks == sorted(kicks)


def test_a_rescheduled_match_stays_under_its_matchday_with_its_date(rich):
    data = rich.get("/api/season/competitions/la-liga?tab=matches&matchday=20").json()
    moved = [d for d in data["days"] if d["moved"]]
    assert [d["day"] for d in moved] == ["2026-12-02"]
    text = page(rich, "/competitions/la-liga?tab=matches&matchday=20")
    assert "Played apart from the rest of matchday 20’s dates." in html.unescape(text)


def test_the_champions_league_strip_runs_the_league_phase(rich):
    text = page(rich, "/competitions/champions-league?tab=matches")
    numbers = re.findall(r'<span class="sr-only">Matchday </span>(\d+)</a>', text)
    assert numbers == [str(n) for n in range(1, 9)]
    assert "League phase" in text


# ------------------------------------------------------------------ Goals tab


def test_most_goals_is_by_goals_then_name_with_shared_positions_and_dashes(rich):
    text = page(rich, "/competitions/la-liga?tab=goals")
    data = rich.get("/api/season/competitions/la-liga?tab=goals").json()
    lines = data["lines"]
    assert data["order"] == SCORERS_ORDER == "By goals, then name."
    goals = [line["goals"] for line in lines]
    assert goals == sorted(goals, reverse=True)
    # CP-4: a null penalty or assist is "—", with the legend; never 0.
    row = re.search(r"Carlos Punta.*?</tr>", text, re.S).group(0)
    assert '<td data-col="assists">—</td>' in row and '<td data-col="penalties">—</td>' in row
    assert "— none recorded by the source" in text
    # The count lines (B2) and no Apps column (B1).
    assert f"The source lists {len(lines)} players with at least one goal." in html.unescape(text)
    assert ">Apps<" not in text
    # Ties stay ties.
    shown = re.findall(r'<tr(?: data-highlight)?><td data-col="pos">([^<]+)</td>', text)
    counts = {g: goals.count(g) for g in goals}
    for pos, g in zip(shown, goals, strict=False):
        assert pos.startswith("=") == (counts[g] > 1)
    # 25 first, the rest behind one disclosure.
    assert f"Players 26 to {len(lines)}" in text


def test_assists_among_scorers_drops_the_null_rows_and_says_why(rich):
    text = page(rich, "/competitions/la-liga?tab=goals&list=assists")
    data = rich.get("/api/season/competitions/la-liga?tab=goals&list=assists").json()
    assert data["order"] == "By assists, then name."
    assert all(line["assists"] is not None for line in data["lines"])
    assists = [line["assists"] for line in data["lines"]]
    assert assists == sorted(assists, reverse=True)
    assert "Carlos Punta" not in text
    # CP-5: the line, printed above the list.
    said = html.unescape(text)
    line = ("The source records assists only for players who have scored, so a player with "
            "assists and no goal isn’t listed.")
    assert said.index(line) < said.index('class="ui-table cp-leaders"')


# ------------------------------------------------------------------ Clubs tab and the cup


def test_clubs_are_a_to_z_with_ground_and_coach(rich):
    text = page(rich, "/competitions/la-liga?tab=clubs")
    # Re-pinned in wave P2 (PLAN P2-B, ADR-0037): the Team page is served, so each club's
    # name is a link to it.
    names = re.findall(r'<h3 class="cp-club-name"><(?:a|span) class="ui-club-name"'
                       r'(?: href="/teams/[^"]+")?>([^<]+)<', text)
    assert names == sorted(names, key=lambda n: n.casefold()) and len(names) == 20
    assert "<dt>Ground</dt><dd>Estadio Invento</dd>" in text
    assert "<dt>Coach</dt><dd>Mateo Banquillo</dd>" in text
    assert '<p class="ui-order">A to Z by name.</p>' in text


def test_the_cup_page_holds_real_madrids_ties_only_and_says_so(rich):
    text = page(rich, "/competitions/copa-del-rey")
    said = html.unescape(text)
    # CP-9: every tie is Real Madrid's; the scope line says so, About says why, once (X-18).
    assert '<p class="page-scope">Spain · 2026/27 · Real Madrid’s ties only</p>' in said
    assert said.count("This site reads only Real Madrid’s ties.") == 1
    rows = re.findall(r'<li class="ui-match-row"[^>]*data-home="([^"]+)" data-away="([^"]+)"',
                      text)
    assert rows and all("real-madrid" in h or "real-madrid" in a for h, a in rows)
    assert 'role="tablist"' not in text
    assert answer_of(text).startswith("Real Madrid’s last Copa del Rey tie: won ")
    # Any other tab is the one tab.
    moved = rich.get("/competitions/copa-del-rey?tab=table", follow_redirects=False)
    assert moved.status_code == 308 and moved.headers["location"] == "/competitions/copa-del-rey"


def test_a_finished_tournament_says_its_final_and_shows_every_group(rich):
    text = page(rich, "/competitions/world-cup")
    said = answer_of(text)
    assert said == ("Testland won the 2026 World Cup final against Eldora, 2–1, on Sunday 19 "
                    "July.")
    assert "Group A" in text and "Group B" in text
    assert '<p class="page-scope">World · 2026 · Finished</p>' in text


def test_a_tournament_football_data_names_a_winner_of_says_so_from_the_season_alone():
    """PR 6.4: the finished-tournament sentence from FD's season winner (P1 root step,
    requests/P1-B.md R2); Leagues' row says "Finished" from it, whatever matches are held."""
    world = rich_world()
    with TestClient(app_for(world)) as client:
        page(client, "/competitions")  # reads the competitions list, which names the winner
        text = page(client, "/competitions/world-cup")
        listed = client.get("/api/season/competitions").json()
    assert answer_of(text) == "Testland won the 2026 World Cup."
    assert '<p class="page-scope">World · 2026 · Finished</p>' in text
    assert scan_labels([answer_of(text)]) == []
    shown = json.dumps(listed, ensure_ascii=False)
    assert "Testland won" in shown


# ------------------------------------------------------------------ budget (CP-11)


def test_a_cold_view_makes_at_most_two_requests_and_a_lazy_tab_one_more():
    world = rich_world()
    with TestClient(app_for(world)) as client:
        page(client, "/competitions/la-liga")
        assert len(world.calls) <= view.COMPETITION_CAP
        before = len(world.calls)
        client.get("/api/season/competitions/la-liga/panel?tab=goals")
        assert len(world.calls) - before <= view.LAZY_CAP
        # A match is in play: the page reads today's resource where it has a request to
        # spare (X-01, real-11), within its cap; once held (its minute not passed), a warm
        # view makes none.
        before = len(world.calls)
        client.get("/api/season/competitions/la-liga/panel?tab=matches")
        assert len(world.calls) - before <= view.COMPETITION_CAP
        assert any(c.startswith("/v4/matches?") for c in world.calls[before:])
        before = len(world.calls)
        client.get("/api/season/competitions/la-liga/panel?tab=matches")
        client.get("/competitions/la-liga")
        assert len(world.calls) == before, "a warm view makes no request"
    world = rich_world()
    with TestClient(app_for(world)) as client:
        page(client, "/competitions/la-liga?tab=clubs")
        assert len(world.calls) <= view.COMPETITION_CAP + view.LAZY_CAP


# ------------------------------------------------------------------ addresses


@pytest.mark.parametrize(("asked", "location"), [
    ("/competitions/la-liga?tab=table", "/competitions/la-liga"),
    ("/competitions/la-liga?view=all", "/competitions/la-liga"),
    ("/competitions/la-liga?tab=TABLE&view=Home", "/competitions/la-liga?view=home"),
    ("/competitions/la-liga?club=86&view=away", "/competitions/la-liga?view=away&club=86"),
    ("/competitions/la-liga?tab=matches&club=86", "/competitions/la-liga?tab=matches"),
    ("/competitions/la-liga?tab=goals&list=goals", "/competitions/la-liga?tab=goals"),
    ("/competitions/la-liga?tab=goals&matchday=3", "/competitions/la-liga?tab=goals"),
    ("/competitions/la-liga?tab=matches&matchday=x", "/competitions/la-liga?tab=matches"),
    ("/competitions/la-liga?after=2031-01-01", "/competitions/la-liga"),
    ("/competitions/la-liga?utm=x", "/competitions/la-liga"),
    ("/competitions/La_Liga?tab=goals", "/competitions/la-liga?tab=goals"),
    ("/competitions/la-liga/", "/competitions/la-liga"),
    ("/competitions/", "/competitions"),
    ("/competitions?x=1", "/competitions"),
])
def test_every_view_has_one_address(rich, asked, location):
    reply = rich.get(asked, follow_redirects=False)
    assert reply.status_code == 308, asked
    assert reply.headers["location"] == location


def test_each_tab_link_works_without_script_and_names_its_panel(rich):
    text = page(rich, "/competitions/la-liga?tab=goals")
    for tab in ("table", "matches", "clubs"):
        href = re.search(rf'id="cp-tab-{tab}" href="([^"]+)"', text).group(1)
        assert page(rich, html.unescape(href))
        panel = re.search(rf'id="cp-tab-{tab}"[^>]*data-panel="([^"]+)"', text).group(1)
        reply = rich.get(html.unescape(panel))
        assert reply.status_code == 200 and reply.headers["x-robots-tag"] == "noindex"
        assert "<html" not in reply.text


# ------------------------------------------------------------------ copy, keys, no key


def test_every_sentence_shape_passes_the_copy_guard():
    from galactico.match_centre.season.competitions import BY_SLUG

    def row(n: int, pts: int, played: int = 13, *, shared=False, key=None) -> StandingRow:
        ref = TeamRef(key=key or f"{n}-club-{n}", fd_id=86 if key == "86-real-madrid" else n,
                      name=f"Club {n}", short="Real Madrid" if key else f"Club {n}",
                      plate="RMA" if key else "CLB")
        return StandingRow(position=n, shared=shared, team=ref, played=played, won=0, drawn=0,
                           lost=0, goals_for=0, goals_against=0, goal_difference=0,
                           points=pts, form=())

    madrid = row(2, 33, key="86-real-madrid").team
    shapes = []
    for rows in ([row(1, 36), row(2, 33, key="86-real-madrid"), row(3, 30)],
                 [row(1, 36, key="86-real-madrid"), row(2, 33)],
                 [row(1, 33), row(2, 33, key="86-real-madrid")],
                 [row(1, 36), row(2, 30), row(5, 25, key="86-real-madrid")],
                 [row(1, 0, 0), row(2, 0, 0)]):
        table = Table(competition="la-liga", view="all", after=None, rows=tuple(rows),
                      order=TABLE_ORDER, derived=False, sources=())
        for config in (BY_SLUG["la-liga"], BY_SLUG["champions-league"],
                       BY_SLUG["premier-league"]):
            for finished in (False, True):
                shapes.append(copy.league_answer(table, config, source=True, madrid=madrid,
                                                 finished=finished))
                shapes.append(copy.league_answer(replace(table, derived=True), config,
                                                 source=False, finished=finished))
    shapes += [copy.not_started(BY_SLUG["eredivisie"], "2026/27", date(2026, 8, 7), TODAY),
               copy.not_started(BY_SLUG["eredivisie"], "2026/27", date(2026, 12, 4), TODAY),
               copy.not_started(BY_SLUG["eredivisie"], "2026/27", None, TODAY),
               copy.no_tie(BY_SLUG["copa-del-rey"]), copy.no_tie(BY_SLUG["supercopa"]),
               copy.leader_line([row(1, 36), row(2, 30)]),
               copy.leader_line([row(1, 36), row(2, 36), row(3, 36), row(4, 36)]),
               copy.moved_line(20), copy.matchday_line(14, 38),
               copy.matchday_line(6, 8, "LEAGUE_STAGE"), copy.matchday_line(None, None, "LAST_16")]
    shapes += [*copy.LINES, *view.LINES, *zones.LINES]
    for found in zones.RULES.values():
        shapes += zones.about_lines(found) + [z.label for z in found.zones]
    shapes = [s for s in shapes if s]
    assert len(shapes) > 60 and scan_labels(shapes) == []


def test_every_page_with_every_disclosure_open_passes_the_copy_guard(rich):
    for path in ("/competitions", "/competitions/la-liga", "/competitions/la-liga?view=home",
                 "/competitions/la-liga?tab=matches", "/competitions/la-liga?tab=goals",
                 "/competitions/la-liga?tab=goals&list=assists",
                 "/competitions/la-liga?tab=clubs", "/competitions/champions-league",
                 "/competitions/copa-del-rey", "/competitions/supercopa",
                 "/competitions/world-cup", "/competitions/copa-libertadores"):
        text = rich.get(path, headers=BROWSER).text
        assert scan_labels(visible_text(text)) == [], path


def test_every_reply_passes_the_key_guard(rich):
    for path in ("/api/season/competitions", "/api/season/competitions/la-liga",
                 "/api/season/competitions/la-liga?tab=matches",
                 "/api/season/competitions/la-liga?tab=goals",
                 "/api/season/competitions/la-liga?tab=goals&list=assists",
                 "/api/season/competitions/la-liga?tab=clubs",
                 "/api/season/competitions/copa-del-rey", "/api/season/competitions/world-cup"):
        reply = rich.get(path)
        assert reply.status_code == 200 and reply.headers["x-robots-tag"] == "noindex", path
        assert banned_key_paths(reply.json(), parts=BANNED_KEY_PARTS) == [], path
        assert "private" not in reply.headers["cache-control"]


def test_without_a_key_every_route_answers_and_lists_only_what_the_free_feeds_cover():
    with TestClient(app_for(None)) as client:
        text = page(client, "/competitions")
        names = re.findall(r'class="cp-league-name">([^<]+)<', text)
        assert set(names) <= {"Premier League", "Bundesliga", "Serie A", "Ligue 1"}
        for slug in ("la-liga", "champions-league", "copa-del-rey"):
            reply = client.get(f"/competitions/{slug}", headers=BROWSER)
            assert reply.status_code == 200, slug
            said = " ".join(visible_text(reply.text)).lower()
            assert "token" not in said and " key" not in said and "quota" not in said
        assert client.get("/competitions/eredivisie", headers=BROWSER).status_code == 404


# ------------------------------------------------------------------ the old Table page


def test_the_old_table_page_is_unchanged_but_for_one_link_to_la_liga():
    shipped = (ROOT / "web" / "leagues.html").read_text(encoding="utf-8")
    link = ('\n        <a class="ui-btn" href="/competitions/la-liga">Open La Liga</a>')
    assert shipped.count(link) == 1
    before = shipped.replace(link, "")
    assert hashlib.sha256(before.encode()).hexdigest() == LEAGUES_BEFORE
    assert shipped.index(link) > shipped.index('<div class="page-actions">')


LEAGUES_BEFORE = "f88cb1a403fba37551af3702e25ad83ca99a3b46d2ae3f4e05cd3adaf8efe305"
"""The SHA-256 of ``web/leagues.html`` as P0's commit left it (R13: byte-identical but the
link)."""


def test_the_payload_is_json_and_page_shaped(rich):
    body = rich.get("/api/season/competitions/la-liga?tab=goals").json()
    assert set(body) >= {"competition", "scope", "answer", "tab", "lines", "freshness",
                         "credits"}
    json.dumps(body)


def test_the_catalogue_serves_every_group_and_table_still_the_first():
    import asyncio

    from galactico.match_centre.season.catalog import GROUP_TABLES

    catalog = app_for(rich_world()).state.catalog

    async def read():
        return await catalog.tables("world-cup"), await catalog.table("world-cup")

    every, first = asyncio.run(read())
    assert [t.group for t in every.value] == ["Group A", "Group B"]
    assert first.value == every.value[0] and GROUP_TABLES in first.freshness.lines
    assert GROUP_TABLES not in every.freshness.lines


def test_with_wikipedia_down_the_cups_say_so_and_never_that_there_is_no_tie(monkeypatch):
    def down(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    monkeypatch.setattr(__import__(__name__), "_wiki", down)
    with TestClient(app_for(rich_world())) as client:
        cup = html.unescape(page(client, "/competitions/copa-del-rey"))
        assert copy.WIKI_UNREAD in cup
        assert "Wikipedia can’t be reached right now. Try again in a few minutes." in cup
        assert "lists no Real Madrid" not in cup
        for _ in range(10):
            leagues = html.unescape(page(client, "/competitions"))
        card = leagues[leagues.index(">Copa del Rey</a>"):]
        assert copy.WIKI_UNREAD in card[:600] and "lists no Real Madrid" not in leagues


def test_a_scorers_list_at_its_limit_says_it_stops_there():
    # B2: football-data.org's list as long as the limit asked (500) may leave players out.
    from galactico.match_centre.season.football_data import SCORERS_LIMIT

    world = rich_world()
    club = LIGA[5]
    world.scorer_lines["PD"] = [
        v4.scorer(v4.Player(fd_id=990000 + n, name=f"Invented Scorer {n:03}", born="1999-01-01",
                            nationality="Spain", position="Offence", shirt=None, group=None,
                            wp_title=None, wp_name=None), club, 1 + (n % 3))
        for n in range(SCORERS_LIMIT)]
    with TestClient(app_for(world)) as client:
        text = html.unescape(page(client, "/competitions/la-liga?tab=goals"))
        assert f"The source lists {SCORERS_LIMIT} players with at least one goal." in text
        assert (f"The source’s list stops at {SCORERS_LIMIT} players, so a player with fewer "
                "goals may be missing.") in text
        assert f"Players 26 to {SCORERS_LIMIT}" in text


def test_a_season_with_no_result_is_said_as_the_sources_hold_it():
    from galactico.match_centre.season.competitions import BY_SLUG

    league = BY_SLUG["eredivisie"]
    assert copy.not_started(league, "2026/27", date(2026, 12, 4), TODAY) == (
        "The 2026/27 Eredivisie starts on Friday 4 December 2026.")
    # A first kick-off already past with no result (a lagging free file) is not "starts on".
    assert copy.not_started(league, "2026/27", date(2026, 8, 7), TODAY) == (
        "The sources this site reads hold no result of the 2026/27 Eredivisie yet.")
    assert copy.not_started(league, "2026/27", None, TODAY) == (
        "The sources this site reads list no match of the 2026/27 Eredivisie yet.")


def test_a_match_left_unplayed_in_a_lagging_file_is_never_the_next_one():
    from galactico.match_centre.season.football_data import normalise_matches
    from galactico.match_centre.season.model import Match, from_json

    raw = [v4.match(1, "2026-11-01T20:00:00Z", v4.A_FC, v4.MADRID, status="TIMED"),
           v4.match(2, "2026-11-28T20:00:00Z", v4.MADRID, v4.NORTE, status="TIMED")]
    matches = [from_json(Match, m) for m in normalise_matches(
        v4.day(raw, "2026-11-01", "2026-11-28"), NOW.isoformat())]
    assert view._upcoming(matches, TODAY).fd_id == 2
    assert view._upcoming(matches).fd_id == 1  # without a day, the first by kick-off


def test_a_finished_tournament_whose_standings_are_gone_answers_its_finished_state():
    """V1-R-07: a tournament shaped like the Copa Libertadores after its final: its matches
    answer, its standings 404. The page answers 200 in its finished state (winner, final),
    never "not covered", and Leagues links it only to a page that answers."""
    world = rich_world()
    world.matches["CLI"] = _tournament(
        "CLI", LIBERTADORES,
        [(LIBERTADORES["A"][0], LIBERTADORES["B"][1], "2026-10-21T23:30:00Z", (2, 1)),
         (LIBERTADORES["B"][0], LIBERTADORES["A"][2], "2026-10-22T23:30:00Z", (0, 1))],
        (LIBERTADORES["A"][0], LIBERTADORES["A"][2], "2026-11-21T20:00:00Z", (1, 0)),
        date(2026, 4, 1))
    world.winners = {**world.winners, "CLI": LIBERTADORES["A"][0]}
    # Both finished tournaments' standings are refused, and the refusal is really served (the
    # RichWorld test note of Phase V's last step: RichWorld used to serve WC and CLI group
    # tables whatever ``fail`` said, so this test never saw the 404 it names).
    world.fail["/competitions/CLI/standings"] = "not_found"
    world.fail["/competitions/WC/standings"] = "not_found"
    served: dict[str, int] = {}
    reply_of = world.reply

    def recorded(request: httpx.Request) -> httpx.Response:
        answer = reply_of(request)
        served[request.url.path] = answer.status_code
        return answer

    world.reply = recorded  # world.transport() hands this to the MockTransport
    with TestClient(app_for(world)) as client:
        for _ in range(12):
            leagues = page(client, "/competitions")
        for path, winner in (("/competitions/copa-libertadores", LIBERTADORES["A"][0]),
                             ("/competitions/world-cup", v4.TESTLAND)):
            reply = client.get(path, headers=BROWSER)
            assert reply.status_code == 200, (path, reply.text[:300])
            text = html.unescape(reply.text)
            assert "Finished" in text and winner.short in text, path
            assert "Competition not covered" not in text, path
        if ">Copa Libertadores<" in leagues:
            assert client.get("/api/season/competitions/copa-libertadores").status_code == 200
    assert served.get("/v4/competitions/CLI/standings") == 404, served
    assert served.get("/v4/competitions/WC/standings") == 404, served


def test_a_competition_with_no_table_keeps_no_table_notes_in_about():
    """V4-08: where the Table tab says the competition has no table in the sources read (the
    Copa Libertadores after its final, its standings gone), About prints no note on a table
    (Home and Away, Form, zones, Real Madrid's row); La Liga's About keeps them."""
    world = rich_world()
    # As the stub app has it: only the last two rounds are listed, between the two finalists,
    # so no table is read or worked out.
    first, second = LIBERTADORES["A"][0], LIBERTADORES["A"][2]
    world.matches["CLI"] = _tournament(
        "CLI", {}, [(first, second, "2026-10-21T23:30:00Z", (2, 1))],
        (second, first, "2026-11-21T20:00:00Z", (1, 0)), date(2026, 4, 1))
    world.clubs["CLI"] = [first, second]
    world.fail["/competitions/CLI/standings"] = "not_found"
    notes = (view.ABOUT_DERIVED, view.ABOUT_FORM, view.ABOUT_MADRID_ROW, zones.NO_RULE)
    with TestClient(app_for(world)) as client:
        for _ in range(12):
            page(client, "/competitions")
        for _ in range(3):
            cup = page(client, "/competitions/copa-libertadores")
        league = page(client, "/competitions/la-liga")
    assert view.NO_TABLE in cup
    assert not [line for line in notes if line in cup]
    assert view.ABOUT_MATCHES in cup
    assert view.NO_TABLE not in league
    assert view.ABOUT_FORM in league and view.ABOUT_MADRID_ROW in league


# ------------------------------------------------------------------ the matchday (X-04)


WEDNESDAY = datetime(2026, 12, 2, 21, 16, tzinfo=UTC)
"""Wednesday 2 December 2026, 22:16 in Madrid."""


def brought_forward_world() -> RichWorld:
    """La Liga shaped as on 2 December 2026 (X0-real-02): matchday 14 played from Friday 27 to
    Monday 30 November, matchday 15 to come from 4 to 7 December, and two matchday-23 matches
    brought forward to 2 December (one finished, one in play) while its other eight are on 7
    February. football-data.org's current matchday reads 23."""
    world = rich_world()
    clubs = {club.id: club for club in LIGA}
    by_md: dict[int, list[dict]] = {}
    for m in world.matches["PD"]:
        by_md.setdefault(m["matchday"], []).append(m)
    rebuilt = []
    for md, listed in sorted(by_md.items()):
        for n, m in enumerate(sorted(listed, key=lambda m: m["id"])):
            home, away = clubs[m["homeTeam"]["id"]], clubs[m["awayTeam"]["id"]]
            common = dict(matchday=md, current_matchday=23)
            if md == 23 and n < 2:
                utc = "2026-12-02T18:00:00Z" if n == 0 else "2026-12-02T20:30:00Z"
                status, result = ("FINISHED", _result(home, away, md)) if n == 0 else (
                    "IN_PLAY", (1, 0))
            elif md == 23:
                utc, status, result = "2027-02-07T15:00:00Z", "TIMED", None
            else:
                day = date(2026, 11, 27) + timedelta(days=7 * (md - 14) + n % 4)
                utc = f"{day.isoformat()}T19:00:00Z"
                status, result = (("FINISHED", _result(home, away, md)) if md <= 14
                                  else ("TIMED", None))
            rebuilt.append(v4.match(m["id"], utc, home, away, status=status, result=result,
                                    half_time=(0, 0) if result else None, **common))
    world.matches["PD"] = rebuilt
    world.matchdays = {**world.matchdays, "PD": 23}
    return world


def test_a_match_brought_forward_does_not_move_the_matchday_on():
    world = brought_forward_world()
    with TestClient(app_for(world, now=WEDNESDAY)) as client:
        for _ in range(4):  # Leagues first: football-data.org's competitions list is held
            page(client, "/competitions")
        text = html.unescape(page(client, "/competitions/la-liga"))
        assert '<p class="page-scope">Spain · 2026/27 · Matchday 15 of 38</p>' in text
        data = client.get("/api/season/competitions/la-liga").json()
        assert data["competition"]["current_matchday"] == 15
        assert data["scope"] == "Spain · 2026/27 · Matchday 15 of 38"
        # The matchday card (the rail) and the Matches tab open on matchday 15.
        assert re.search(r'<div class="season-card-head"><h2>Matchday 15 <span '
                         r'class="season-card-meta">10 matches</span>', text)
        assert client.get("/api/season/competitions/la-liga?tab=matches").json()[
            "matchday"] == 15
        for _ in range(4):
            leagues = client.get("/api/season/competitions").json()
        liga = next(c for c in leagues["madrid"] if c["slug"] == "la-liga")
        assert liga["line"] == "Matchday 15 of 38" and liga["current_matchday"] == 15
        assert "Matchday 23" not in html.unescape(page(client, "/competitions"))


def test_a_matchday_mostly_unplayed_gives_the_position_chart_no_point():
    from galactico.match_centre.season import derive
    from galactico.match_centre.season.football_data import normalise_matches
    from galactico.match_centre.season.model import Match, from_json

    world = brought_forward_world()
    matches = [from_json(Match, m) for m in normalise_matches(
        v4.season_matches("PD", world.matches["PD"]), WEDNESDAY.isoformat())]
    points = derive.positions_by_matchday("la-liga", matches)
    assert [p.matchday for p in points] == list(range(1, 15))
    with TestClient(app_for(world, now=WEDNESDAY)) as client:
        for _ in range(3):
            text = html.unescape(page(client, "/teams/86-real-madrid?tab=season"))
        assert "After matchday 14:" in text and "After matchday 23" not in text


def test_the_matchday_rule_is_said_in_about():
    for line in (view.ABOUT_MATCHDAYS, view.ABOUT_MATCHDAY_RULE):
        assert scan_labels([line]) == []
    assert "brought forward" in view.ABOUT_MATCHDAY_RULE


# ------------------------------------------------------------------ the cups' lines (X-18)


def test_the_cup_pages_say_once_that_this_site_reads_only_real_madrids_ties(rich):
    # X0-gap-06, X0-real-15: the 2026-27 Copa del Rey article holds every tie so far, so "Only
    # Real Madrid's ties are in the free sources" was false; and it was said twice.
    for path in ("/competitions/copa-del-rey", "/competitions/supercopa"):
        text = html.unescape(page(rich, path))
        said = re.sub(r"<[^>]+>", " ", text)
        assert "are in the free sources" not in said
        assert "no free source carries" not in said
        assert said.count(copy.TIES_ONLY_LINE) == 1, path
        assert copy.TIES_ONLY_LINE == "This site reads only Real Madrid’s ties."
        scope = re.search(r'<p class="page-scope">(.*?)</p>', text).group(1)
        assert scope.endswith(copy.TIES_ONLY) and copy.TIES_ONLY_LINE not in scope
        goals = json.loads(rich.get(f"/api/season/competitions{path[13:]}").text)
        listed = any(tie["goals"] for tie in goals.get("ties", []))
        # The goals line shows only where the page lists a goal (X0-real-15).
        assert (view.ABOUT_CUP_GOALS in said) == listed, path
        assert "goals and assists" not in said
    leagues = html.unescape(page(rich, "/competitions"))
    assert "no free source carries" not in re.sub(r"<[^>]+>", " ", leagues)
    assert scan_labels([copy.TIES_ONLY_LINE, view.ABOUT_CUP, view.ABOUT_CUP_GOALS,
                        view.ABOUT_NOT_REACHED]) == []
