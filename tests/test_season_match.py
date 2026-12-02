"""The Match page (PLAN P2-A, PR 6.2): ``season/views/match.py`` and its copy.

Each test targets one way a match page could mislead, leak, overspend or break a link:

- a sentence with a number the reply does not carry, a banned word (R3), or a position, a
  form or a meeting read from a day on or after the match's (R9, MP-2, MP-9);
- a status word other than PR 4.4's, a minute in a status, "Half-time" for a pause (MP-3);
- a timeline that shows an unnamed goal, a count line where every goal is named or none where
  one is not, a mark missing (MP-4); an empty "Goals" heading for a competition no free source
  names scorers for (MP-5); a Line-ups or Stats tab, or the not-in-sources line twice (MP-6);
- a fact line with nothing in it, the home club's ground passed off as the match's (MP-8);
- gold on the two clubs' rows (MP-10); a cold view over its cap (MP-12); a legacy key that no
  longer opens (MP-13);
- "Appeared for Real Madrid" out of the squad list's order, shown for a match the revision
  table does not settle, or saying "started", "minutes" or "bench" outside its label;
- a reply key in the banned set (B5), a crest, an image or a club colour.

football-data.org is ``season_v4``'s invented world behind ``httpx.MockTransport``;
OpenFootball, OpenLigaDB and Wikipedia are invented rows and articles. Nothing reads a
recorded reply or the network; every number asserted comes from those builders.
"""

from __future__ import annotations

import asyncio
import html
import re
from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace

import httpx
import pytest
import season_v4 as v4
import season_wiki as wiki
from fastapi.testclient import TestClient

from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre import routes as centre_routes
from galactico.match_centre.feed import Snapshot
from galactico.match_centre.kickoff import from_utc
from galactico.match_centre.openfootball import OpenFootball
from galactico.match_centre.openligadb import OpenLigaDB
from galactico.match_centre.public import create_centre
from galactico.match_centre.season import derive
from galactico.match_centre.season.budget import Budget
from galactico.match_centre.season.catalog import Catalog
from galactico.match_centre.season.football_data import FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.model import (
    Appearance,
    GoalEvent,
    Match,
    Side,
    SourceRef,
    StandingRow,
    TeamRef,
)
from galactico.match_centre.season.revisions import PENDING, Grid, MatchCheck
from galactico.match_centre.season.views import match as view
from galactico.match_centre.season.views import match_copy as copy
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata
from galactico.match_centre.studio import Studio, parse_roster

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""Friday 27 November 2026, 19:00 in Madrid: the sample world's today."""
BROWSER = {"accept": "text/html,application/xhtml+xml"}
FD_ATTRIBUTION = "Football data provided by the Football-Data.org API"

HOME_WIN = "100001-real-madrid-v-a-fc-2026-08-22"
AWAY_WIN = "100003-ribera-v-real-madrid-2026-08-29"
CL_AWAY = "200003-test-roma-v-real-madrid-2026-11-24"
CL_PART = "200002-test-porto-v-nord-kickers-2026-09-16"
PREMIER = "300002-test-albion-v-test-city-2026-11-26"
IN_PLAY = "100007-ribera-v-a-fc-2026-11-27"
PAUSED = "200004-test-porto-v-test-roma-2026-11-27"
TIMED = "100008-real-madrid-v-norte-2026-11-28"
SCHEDULED = "100009-norte-v-real-madrid-2026-12-06"
AWARDED = "100005-norte-v-a-fc-2026-10-04"
POSTPONED = "100006-a-fc-v-real-madrid-2026-11-01"
CUP = "atletico-prueba-v-real-madrid-2026-10-28"


# ------------------------------------------------------------------ invented sources


OF_NAMES = {86: "Real Madrid CF", 90001: "A FC", 90002: "Norte CF",
            90003: "Ribera Unión Deportiva"}


def of_rows(matches: list[dict]) -> list[dict]:
    rows = []
    for m in matches:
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
        ol_goal(3, 1, 0, 10, "P. Uno", pen=True), ol_goal(4, 1, 1, 80, "")]),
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


class FakeRevisions:
    """The revision reader's grid, given (``revisions.py`` is tested on its own): ``who``
    appeared in each finished match of the article, every match attributable unless named in
    ``unsettled``. Players are named by their squad-list name; the grid lists them in the
    order given (a test gives them out of the squad's order)."""

    def __init__(self, who: list[str], unsettled: frozenset[str] = frozenset()) -> None:
        self.who = who
        self.unsettled = unsettled

    async def grid(self, title, matches, *, since, upcoming=None, refs=None):
        refs = refs or {}
        by_name = {ref.name: ref for ref in refs.values()}
        rows, checks = [], []
        for n, match in enumerate(m for m in matches if m.status == "FINISHED"):
            revid = 2000000 + n
            source = (SourceRef("wikipedia", NOW.isoformat(), "2026-11-25T22:10:00Z", revid,
                                f"https://en.wikipedia.org/wiki/Special:PermanentLink/{revid}"),)
            settled = match.key not in self.unsettled
            for name in self.who:
                rows.append(Appearance(person=by_name[name], match=match.key,
                                       state="appeared" if settled else "not_attributable",
                                       sources=source))
            # A player outside the list who did not appear, to be left out.
            rows.append(Appearance(person=by_name["Ferrito"], match=match.key,
                                   state="did_not_appear", sources=source))
            checks.append(MatchCheck(match.key, match.competition, match.key[-10:],
                                     len(self.who) if settled else 0, settled, None, revid,
                                     None if settled else "Not settled by the table."))
        return Grid(appearances=tuple(rows), checks=tuple(checks), unattributed=(),
                    first={}), []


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


def app_for(monkeypatch, world: v4.World | None, *, revisions=None) -> TestClient:
    """The hosted app on the invented sources and the fixed clock."""
    transport = httpx.MockTransport(mediawiki)

    def season_catalog(public, studio, football):
        return Catalog(football=football, openfootball=public, studio=studio,
                       madrid=MadridSeason(transport=transport, clock=lambda: NOW),
                       wikidata=Wikidata(transport=transport, clock=lambda: NOW),
                       infoboxes=Infoboxes(transport=transport), revisions=revisions,
                       clock=lambda: NOW)

    monkeypatch.setattr(centre_routes, "season_catalog", season_catalog)
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=lambda: NOW,
                                recheck=0, budget=Budget(per_minute=1000, reserve=0))
    return TestClient(create_centre("Stub", football=football))


def warm(client: TestClient, path: str, times: int = 4) -> None:
    """A cold Match view reads up to two resources; a few views read them all."""
    for _ in range(times):
        client.get(path, headers=BROWSER)


def get(client: TestClient, key: str, query: str = "") -> str:
    path = f"/matches/{key}" + (f"?{query}" if query else "")
    warm(client, path)
    reply = client.get(path, headers=BROWSER)
    assert reply.status_code == 200, (path, reply.status_code)
    return reply.text


def main_of(page: str) -> str:
    return page[page.index('<main id="main"'):page.index("</main>")]


def answer_of(page: str) -> str:
    return html.unescape(re.search(r'<p class="page-answer">(.*?)</p>', page).group(1))


def section(page: str, ident: str) -> str:
    start = page.index(f'id="{ident}"')
    return page[start:page.index("</section>", start)]


def strip_tags(markup: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


# ------------------------------------------------------------------ MP-1: the first view


def test_the_first_view_is_whole_in_the_html(monkeypatch, invented):
    """MP-1: the header, the answer and Summary are in the HTML, with one H1 naming the
    match, the result card before the tabs, and About closed and last."""
    with app_for(monkeypatch, invented.world) as client:
        page = main_of(get(client, HOME_WIN))
    assert page.count("<h1") == 1 and "<h1>Real Madrid v A FC</h1>" in page
    assert answer_of(page).startswith("Real Madrid beat A FC 3–1 at home in La Liga")
    assert page.index('class="season-hero ui-scoreline"') < page.index('class="ui-tablist mp-tabs"')
    summary = page[page.index('id="mp-panel-summary"'):]
    assert 'data-loaded' in summary[:200] and 'id="mp-goals"' in summary
    for tab in ("table", "form", "h2h"):
        assert f'id="mp-panel-{tab}" aria-labelledby="mp-tab-{tab}" hidden' in page, tab
    assert '<details class="ui-disclosure page-about">' in page
    assert page.index('class="season-freshness"') < page.index('class="ui-disclosure page-about"')
    # Every tab is an address of its own without script (G-12).
    assert f'href="/matches/{HOME_WIN}?tab=form"' in page
    assert f'href="/matches/{HOME_WIN}?tab=h2h"' in page


def test_a_tab_asked_for_is_in_the_html_and_its_panel_answers_alone(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        page = main_of(get(client, HOME_WIN, "tab=form"))
        panel = client.get(f"/api/season/matches/{HOME_WIN}/panel?tab=form")
    assert 'id="mp-panel-form" aria-labelledby="mp-tab-form" data-loaded' in page
    assert 'id="mp-panel-summary" aria-labelledby="mp-tab-summary" hidden' in page
    assert panel.status_code == 200 and panel.headers["x-robots-tag"] == "noindex"
    assert 'class="mp-forms"' in panel.text and "<html" not in panel.text


# ------------------------------------------------------------------ MP-2: the answer


def test_the_answer_states_only_the_replys_numbers(monkeypatch, invented):
    """MP-2: the result, the half-time result and the scorers' counts are the reply's."""
    with app_for(monkeypatch, invented.world) as client:
        warm(client, f"/matches/{HOME_WIN}")
        body = client.get(f"/api/season/matches/{HOME_WIN}").json()
    fields = body["answer_fields"]
    assert fields["result"] == {"home": 3, "away": 1}
    assert fields["result"] == {k: body["match"]["result"][k] for k in ("home", "away")}
    assert fields["scorers"] == [{"name": "Kai Delantero", "goals": 2},
                                 {"name": "Vinício Ala", "goals": 1}]
    named = [e["scorer"] for e in body["goals"]["events"] if e["side"] == "home"]
    assert sum(s["goals"] for s in fields["scorers"]) == len(named) == 3
    assert body["answer"] == ("Real Madrid beat A FC 3–1 at home in La Liga; Kai Delantero "
                              "scored twice, Vinício Ala one.")
    assert scan_labels(body["answer"]) == []


def test_a_madrid_win_after_trailing_and_an_own_goal_are_said_so(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        roma = answer_of(get(client, CL_AWAY))
        ribera = answer_of(get(client, AWAY_WIN))
    assert roma == ("Real Madrid beat Test Roma 3–1 away in the Champions League; Kai "
                    "Delantero and Nico Enlace scored, plus an own goal.")
    assert ribera == ("Real Madrid beat Ribera 2–1 away in La Liga; Kai Delantero and "
                      "Carlos Puntá scored.")


def test_positions_before_kick_off_ignore_a_later_result(monkeypatch, invented):
    """MP-2 and R9: the timed sentence's positions come from the table before the match's
    day; a result on that day or after changes nothing."""
    with app_for(monkeypatch, invented.world) as client:
        before = answer_of(get(client, TIMED))
        fields = client.get(f"/api/season/matches/{TIMED}").json()["answer_fields"]
    assert before.startswith("Real Madrid host Norte in La Liga on Saturday 28 November at "
                             "21:00 Madrid time; Real Madrid are ")
    expected = derive.table(asyncio.run(_season_rows()), view="after", before=date(2026, 11, 28),
                            competition="la-liga")
    madrid = next(r for r in expected.rows if r.team.fd_id == 86)
    assert fields["positions"][0] == {"club": "86-real-madrid", "position": madrid.position,
                                      "shared": madrid.shared}
    poisoned = v4.sample_world()
    poisoned.available = 1000
    # A Norte win on the match's own day (earlier), and one the week after: neither counts.
    poisoned.matches["PD"] += [
        v4.match(100101, "2026-11-28T13:00:00Z", v4.NORTE, v4.RIBERA, status="FINISHED",
                 result=(5, 0), half_time=(2, 0), matchday=4),
        v4.match(100102, "2026-12-03T19:00:00Z", v4.NORTE, v4.A_FC, status="FINISHED",
                 result=(4, 0), half_time=(1, 0), matchday=6)]
    invented.world = poisoned
    with app_for(monkeypatch, poisoned) as client:
        after = answer_of(get(client, TIMED))
    assert after == before


async def _season_rows() -> list[Match]:
    """The world's La Liga as the client normalises it (a test recomputes from these)."""
    world = v4.sample_world()
    world.available = 1000
    client = FootballData("test-only", transport=world.transport(), now=lambda: NOW,
                          recheck=0, budget=Budget(per_minute=1000, reserve=0))
    return await client.season_matches("PD", 2026)


# ------------------------------------------------------------------ every sentence shape


def _team(key: str, name: str, plate: str, fd_id: int | None) -> TeamRef:
    return TeamRef(key=key, fd_id=fd_id, name=name, short=name, plate=plate)


MADRID = _team("86-real-madrid", "Real Madrid", "RMA", 86)
SUR = _team("91001-sur", "Sur", "SUR", 91001)
ESTE = _team("91002-este", "Este", "EST", 91002)


def _match(home: TeamRef, away: TeamRef, status: str, result=(None, None), half=(None, None),
           *, duration="REGULAR", winner=None, competition="la-liga") -> Match:
    return Match(key=f"9-{home.key}-v-{away.key}-2026-12-02", fd_id=9, legacy_keys=(),
                 competition=competition, season="2026/27", stage="REGULAR_SEASON",
                 matchday=15, group=None, kickoff_utc="2026-12-02T20:00:00Z",
                 kickoff_confirmed=status == "TIMED", status=status, home=home, away=away,
                 result=Side(*result), half_time=Side(*half), duration=duration,
                 winner=winner, referee=None, ground=None, attendance=None, report_url=None,
                 source_updated=None, sources=())


def _goal(match: Match, side: str, minute: int, scorer: str, *, own=False) -> GoalEvent:
    return GoalEvent(match=match.key, side=side, minute=minute, added=None, scorer=scorer,
                     scorer_key=None, penalty=False, own_goal=own, running=None, sources=())


def _row(team: TeamRef, position: int, shared=False) -> StandingRow:
    return StandingRow(position=position, shared=shared, team=team, played=14, won=8,
                       drawn=3, lost=3, goals_for=20, goals_against=12, goal_difference=8,
                       points=27, form=())


def _say(match, *, madrid=None, events=None, positions=None, asof="20:41"):
    return copy.answer(match, day=date(2026, 12, 2), clock="21:00", asof=asof,
                       madrid=madrid, events=events, positions=positions).sentence


def test_every_sentence_shape_passes_the_copy_guard():
    """R3 and PR 6.2's shapes: each sentence the page can write, through ``scan_labels``."""
    won = _match(SUR, ESTE, "FINISHED", (2, 0), (0, 0))
    away = _match(SUR, ESTE, "FINISHED", (0, 2), (1, 0))
    drew = _match(SUR, ESTE, "FINISHED", (2, 2), (1, 0))
    comeback = _match(MADRID, SUR, "FINISHED", (5, 1), (0, 1),
                      competition="champions-league")
    hat = [_goal(comeback, "home", m, n) for m, n in ((52, "Uno Tres"), (61, "Uno Tres"),
                                                      (66, "Dos"), (78, "Uno Tres"),
                                                      (84, "Cuatro"))]
    shootout = _match(MADRID, ESTE, "FINISHED", (1, 1), (0, 1), duration="PENALTY_SHOOTOUT",
                      winner="HOME_TEAM", competition="supercopa")
    sentences = {
        "won": _say(won),
        "away": _say(away),
        "drew": _say(drew),
        "comeback": _say(comeback, madrid="home", events=hat),
        "lost": _say(_match(SUR, MADRID, "FINISHED", (2, 1), (0, 1)), madrid="away"),
        "pens": _say(shootout, madrid="home"),
        "extra": _say(_match(SUR, ESTE, "FINISHED", (2, 1), (1, 1), duration="EXTRA_TIME",
                             competition="champions-league")),
        "timed": _say(_match(SUR, MADRID, "TIMED"), madrid="away",
                      positions=[(MADRID.key, _row(MADRID, 2)), (SUR.key, _row(SUR, 7, True))]),
        "scheduled": _say(_match(MADRID, SUR, "SCHEDULED")),
        "in_play": _say(_match(MADRID, SUR, "IN_PLAY", (1, 0))),
        "paused": _say(_match(MADRID, SUR, "PAUSED", (1, 0))),
        "postponed": _say(_match(MADRID, SUR, "POSTPONED")),
        "cancelled": _say(_match(MADRID, SUR, "CANCELLED")),
        "awarded": _say(_match(SUR, ESTE, "AWARDED", (0, 3), winner="AWAY_TEAM")),
        "own": _say(won, events=[_goal(won, "home", 10, "Defensa Este", own=True),
                                 _goal(won, "home", 20, "Sur Nueve")]),
    }
    assert sentences["won"] == "Sur beat Este 2–0 at home in La Liga."
    assert sentences["away"] == "Este won 2–0 at Sur in La Liga after trailing 1–0 at half-time."
    assert sentences["drew"] == "Sur and Este drew 2–2 in La Liga."
    assert sentences["comeback"] == (
        "Real Madrid beat Sur 5–1 at home in the Champions League after trailing 1–0 at "
        "half-time; Uno Tres scored three, Dos and Cuatro one each.")
    assert sentences["lost"] == ("Real Madrid lost 1–2 at Sur in La Liga after leading 1–0 at "
                                 "half-time.")
    assert sentences["pens"] == ("Real Madrid beat Este on penalties in the Supercopa de "
                                 "España after a 1–1 draw.")
    assert sentences["extra"] == ("Sur beat Este 2–1 at home in the Champions League after "
                                  "extra time.")
    assert sentences["timed"] == ("Sur host Real Madrid in La Liga on Wednesday 2 December at "
                                  "21:00 Madrid time; Real Madrid are 2nd and Sur joint 7th.")
    assert sentences["scheduled"] == ("Real Madrid host Sur in La Liga on Wednesday 2 December; "
                                      "the kick-off time isn’t confirmed yet.")
    assert sentences["in_play"] == "In play: Real Madrid 1–0 Sur, as of 20:41 Madrid time."
    assert sentences["paused"] == "Paused: Real Madrid 1–0 Sur, as of 20:41 Madrid time."
    assert sentences["postponed"] == ("Real Madrid v Sur in La Liga is postponed, as the "
                                      "source reports.")
    assert sentences["awarded"] == ("Sur v Este in La Liga was awarded to Este, as the source "
                                    "reports.")
    assert sentences["own"] == ("Sur beat Este 2–0 at home in La Liga; Sur Nueve scored, plus "
                                "an own goal.")
    for name, sentence in sentences.items():
        assert scan_labels(sentence) == [], (name, sentence)
        assert "Half-time" not in sentence or name not in ("paused", "in_play"), name
    extra = [copy.movement([("Real Madrid", 3, 1, False), ("Sur", 4, 5, True)]),
             copy.movement([("Sur", 2, 2, False)]), copy.form_caption(4, 5),
             copy.form_caption(1, 5), copy.form_caption(0, 5), copy.form_caption(5, 5),
             copy.h2h_summary(1, "Sur", "Este", 1, 0, 0), copy.h2h_summary(5, "Sur", "Este",
                                                                           2, 1, 2),
             copy.no_goal_source("premier-league"), copy.appeared_label("2026-11-25T22:10:00Z"),
             copy.announce_goal(won, "Sur Nueve", "Sur"), copy.announce_result(won),
             *copy.LINES, *copy.sources_lines(("football_data_org", "openfootball", "openligadb",
                                               "wikipedia"), goals=("openligadb",))]
    assert scan_labels(extra) == []
    assert extra[0] == ("After this result, Real Madrid moved up 2 places to 1st and Sur moved "
                        "down 1 place to joint 5th.")
    assert extra[2] == "4 of 5: only four earlier results are in the sources this season."


# ------------------------------------------------------------------ MP-3: status


def test_in_play_and_paused_say_as_of_and_never_a_minute_or_half_time(monkeypatch, invented):
    """MP-3: "In play · as of", "Paused · as of", the delay line once; no minute in the
    status, and a pause never reads "Half-time" (P-D4)."""
    with app_for(monkeypatch, invented.world) as client:
        live = get(client, IN_PLAY)
        paused = get(client, PAUSED)
    for page, word in ((live, "In play"), (paused, "Paused")):
        head = section(page, "mp-head")
        status = re.search(r'<span class="ui-status"[^>]*data-header>(.*?)</span></span>',
                           head).group(0)
        text = strip_tags(status)
        assert word in text and "as of" in text, text
        assert not re.search(r"\d+\s*[’']", text), text
        assert "Half-time" not in strip_tags(head) and "half-time" not in strip_tags(head)
        assert strip_tags(main_of(page)).count(copy.DELAY_NOTE) == 1
        assert 'data-live' in head and "/api/season/matches/" in head
    assert 'data-poll-ms="60000"' in section(live, "mp-head")


def test_a_finished_match_is_not_polled_and_says_full_time(monkeypatch, invented):
    """G-11: only a view in play is marked live."""
    with app_for(monkeypatch, invented.world) as client:
        page = get(client, HOME_WIN)
        timed = get(client, TIMED)
    head = section(page, "mp-head")
    assert "data-live" not in main_of(page) and "data-poll" not in main_of(page)
    assert "Full time" in strip_tags(head) and "Half-time 1–0" in strip_tags(head)
    assert "data-live" not in main_of(timed)
    assert 'data-relative' in section(timed, "mp-head")


def test_the_live_fragment_ends_the_poll_and_announces_a_change_once(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        warm(client, f"/matches/{PAUSED}")
        same = client.get(f"/api/season/matches/{PAUSED}/live?part=head&seen=0-1")
        moved = client.get(f"/api/season/matches/{PAUSED}/live?part=head&seen=0-0")
        goals = client.get(f"/api/season/matches/{PAUSED}/live?part=goals")
        done = client.get(f"/api/season/matches/{HOME_WIN}/live?part=head&seen=2-1")
    assert same.status_code == 200 and same.text.startswith('<section class="season-hero')
    assert "data-live" in same.text
    assert '<p class="sr-only" data-announce></p>' in same.text
    assert "Goal reported: R. Uno for Test Roma. Test Porto 0–1 Test Roma." in html.unescape(
        moved.text)
    assert goals.text.startswith('<section class="mp-section mp-goals"')
    assert "data-live" in goals.text
    # Over: the fragment comes back without data-live, so the kit stops asking; the change
    # it saw is read out once, with the scorer the goal feed names.
    assert "data-live" not in done.text
    assert "Goal reported: Vinício Ala for Real Madrid. Real Madrid 3–1 A FC." in html.unescape(
        done.text)
    for reply in (same, moved, goals, done):
        assert reply.headers["x-robots-tag"] == "noindex"


# ------------------------------------------------------------------ MP-4, MP-5: goals


def test_the_timeline_lists_named_goals_in_minute_order_with_their_marks(monkeypatch, invented):
    """MP-4: minute order, the half-time divider with its result, pen. and o.g. marks, the
    running result after each goal, and no count line where every goal is named."""
    with app_for(monkeypatch, invented.world) as client:
        home = section(get(client, HOME_WIN), "mp-goals")
        roma = section(get(client, CL_AWAY), "mp-goals")
    minutes = re.findall(r'class="ui-timeline-minute">([^<]+)<', home)
    assert minutes == ["12’", "55’", "70’", "90+2’"]
    assert home.index("12’") < home.index('data-kind="half-time"') < home.index("55’")
    assert "Half-time" in strip_tags(home) and "1–0" in strip_tags(home)
    first = home[home.index('<li class="ui-timeline-goal"'):home.index("</li>")]
    assert "data-penalty" in first and ">pen.<" in first
    assert re.findall(r'goal: </span>(\d+–\d+)', home) == ["1–0", "2–0", "2–1", "3–1"]
    assert "ui-timeline-coverage" not in home
    own = roma[roma.index("R. Dos") - 600:roma.index("R. Dos") + 200]
    assert "data-own-goal" in own and ">o.g.<" in own


def test_the_count_line_appears_exactly_when_a_goal_is_unnamed(monkeypatch, invented):
    """MP-4: one of two goals named: the named one is listed, the line says so."""
    with app_for(monkeypatch, invented.world) as client:
        part = section(get(client, CL_PART), "mp-goals")
    assert re.findall(r'class="ui-timeline-scorer">([^<]+)<', part) == ["P. Uno"]
    assert "The source names the scorers of 1 of 2 goals." in strip_tags(part)


def test_a_competition_with_no_goal_source_shows_one_line_and_no_goals_heading(monkeypatch,
                                                                              invented):
    """MP-5: the Premier League's scorers are in no free source this site reads."""
    with app_for(monkeypatch, invented.world) as client:
        page = main_of(get(client, PREMIER))
    assert "ui-timeline" not in page.replace("ui-timeline-", "")
    assert ">Goals<" not in page
    assert "Goal scorers for the Premier League aren’t in the free sources this site reads." in \
        html.unescape(page)


# ------------------------------------------------------------------ MP-6: tabs and lacks


def test_no_lineups_or_stats_tab_and_the_lacks_line_once(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        page = main_of(get(client, HOME_WIN))
        cup = main_of(get(client, CUP))
    tabs = re.findall(r'role="tab" id="mp-tab-[a-z0-9]+"[^>]*>([^<]+)</a>', page)
    assert tabs == ["Summary", "Table", "Form", "Head-to-head"]
    for word in ("Line-ups", "Stats", "Cards", "Substitutions"):
        assert word not in tabs
    assert visible_text(page).count(copy.LACKS) == 1
    # A cup has no Table tab (PR 6.2).
    assert re.findall(r'role="tab" id="mp-tab-[a-z0-9]+"[^>]*>([^<]+)</a>', cup) == [
        "Summary", "Form", "Head-to-head"]


# ------------------------------------------------------------------ MP-8: facts


def test_each_fact_line_shows_only_where_its_field_is_stated(monkeypatch, invented):
    """MP-8: the box's ground, attendance, referee and report on Real Madrid's match; the
    home club's ground, labelled so, only for a league match with no ground of its own."""
    with app_for(monkeypatch, invented.world) as client:
        madrid = section(get(client, HOME_WIN), "mp-facts")
        warm(client, "/api/season/competitions/la-liga?tab=clubs")
        client.get("/api/season/competitions/la-liga?tab=clubs")
        norte = section(get(client, "100002-norte-v-ribera-2026-08-22"), "mp-facts")
        roma = get(client, PAUSED)
    labels = re.findall(r"<dt>([^<]+)</dt>", madrid)
    assert labels == ["Kick-off", "Competition", "Ground", "Referee", "Attendance",
                      "Match report"]
    assert "Estadio Invento" in madrid and "70,123" in madrid
    assert "Iván Silbato (Spain)" in madrid and 'rel="noopener nofollow"' in madrid
    assert [html.unescape(t) for t in re.findall(r"<dt>([^<]+)</dt>", norte)] == [
        "Kick-off", "Competition", "Home club’s ground", "Referee"]
    assert "Estadio del Norte" in norte and "<dt>Ground</dt>" not in norte
    # A Champions League match never takes a club's ground as the match's.
    facts = section(roma, "mp-facts")
    assert "ground" not in html.unescape(facts).lower()
    assert "Attendance" not in facts and "Referee" not in facts


# ------------------------------------------------------------------ the Table tab, MP-10


def test_the_table_tab_has_three_tables_and_says_who_moved(monkeypatch, invented):
    """PLAN P2-A: "Before kick-off · After full time · Now"; the after table is the before
    table with this result added (a test recomputes it), and the movement line follows."""
    with app_for(monkeypatch, invented.world) as client:
        page = get(client, AWAY_WIN, "tab=table")
        body = client.get(f"/api/season/matches/{AWAY_WIN}?tab=table").json()
    table = section(page, "mp-table")
    assert re.findall(r'class="mp-seg-item"[^>]*>([^<]+)<', table) == [
        "Before kick-off", "After full time", "Now"]
    assert 'id="mp-seg-now" href="/matches/' in table and 'aria-selected="true">Now' in table
    rows = asyncio.run(_season_rows())
    day = date(2026, 8, 29)
    before = derive.table(rows, view="after", before=day, competition="la-liga")
    this = next(m for m in rows if m.key == AWAY_WIN)
    kept = [m if m.key == AWAY_WIN or derive.day_of(m) < day else replace(m, status="SCHEDULED")
            for m in rows]
    after = derive.table(kept, view="after", after=day, competition="la-liga")
    assert this.result == Side(1, 2)

    def place(table, fd_id):
        return next(r.position for r in table.rows if r.team.fd_id == fd_id)

    assert [r["position"] for r in body["tables"]["after"]["rows"]] == [r.position
                                                                         for r in after.rows]
    moved = place(before, 86) - place(after, 86)
    assert body["tables"]["movement"].startswith("After this result, Real Madrid ")
    if moved > 0:
        assert f"moved up {moved}" in body["tables"]["movement"]
    # MP-10: both clubs bold on a filled row; nothing gold.
    assert "data-selected" not in main_of(page)
    for club in ("86-real-madrid", "90003-ribera"):
        assert re.search(rf'<tr(?: data-gap)? data-club="{club}" data-highlight', table), club
    assert "aria-current" not in table


def test_the_before_kick_off_table_ignores_the_days_own_and_later_results(monkeypatch,
                                                                         invented):
    """R9: a result later the same day, or after, never reaches "Before kick-off"."""
    with app_for(monkeypatch, invented.world) as client:
        get(client, TIMED, "tab=table")
        first = client.get(f"/api/season/matches/{TIMED}?tab=table").json()["tables"]["before"]
    poisoned = v4.sample_world()
    poisoned.available = 1000
    poisoned.matches["PD"].append(v4.match(100101, "2026-11-28T13:00:00Z", v4.NORTE, v4.RIBERA,
                                           status="FINISHED", result=(5, 0),
                                           half_time=(2, 0), matchday=4))
    invented.world = poisoned
    with app_for(monkeypatch, poisoned) as client:
        get(client, TIMED, "tab=table")
        second = client.get(f"/api/season/matches/{TIMED}?tab=table").json()["tables"]["before"]
    assert second["rows"] == first["rows"]
    assert first["after"] == "2026-11-27"


# ------------------------------------------------------------------ the Form tab


def test_form_is_newest_first_before_kick_off_with_the_true_count(monkeypatch, invented):
    """R8-3 and R9: the count is what the rows hold before the day, never padded."""
    with app_for(monkeypatch, invented.world) as client:
        get(client, TIMED, "tab=form")
        body = client.get(f"/api/season/matches/{TIMED}?tab=form").json()
        page = get(client, TIMED, "tab=form")
    madrid, norte = body["form"]["clubs"]
    assert madrid["club"]["key"] == "86-real-madrid" and madrid["count"] == 5
    keys = [r["match"] for r in madrid["results"]]
    assert keys[0] == CL_AWAY, "newest first"
    days = [k[-10:] for k in keys]
    assert days == sorted(days, reverse=True) and all(d < "2026-11-28" for d in days)
    assert norte["count"] == 3 and norte["caption"] == (
        "3 of 5: only three earlier results are in the sources this season.")
    assert "From La Liga, the Champions League and the Copa del Rey." in html.unescape(page)
    assert scan_labels([madrid["caption"], norte["caption"]]) == []


# ------------------------------------------------------------------ MP-9: head-to-head


def test_head_to_head_prints_its_span_and_counts_only_earlier_meetings(monkeypatch, invented):
    """MP-9: built from the match lists (no ``/head2head`` call), the span line printed, and
    a meeting on or after the match's day never counted."""
    world = invented.world
    world.past[("PD", 2025)] = [
        v4.match(500001, "2025-10-19T19:00:00Z", v4.MADRID, v4.NORTE, status="FINISHED",
                 result=(2, 1), half_time=(0, 1), matchday=9),
        v4.match(500002, "2026-03-08T19:00:00Z", v4.NORTE, v4.MADRID, status="FINISHED",
                 result=(1, 1), half_time=(1, 0), matchday=27)]
    with app_for(monkeypatch, world) as client:
        page = get(client, TIMED, "tab=h2h")
        body = client.get(f"/api/season/matches/{TIMED}?tab=h2h").json()
    h2h = body["h2h"]
    assert h2h["meetings"] == 2 and (h2h["wins"], h2h["draws"], h2h["losses"]) == (1, 1, 0)
    assert all(m["key"][-10:] < "2026-11-28" for m in h2h["matches"])
    assert h2h["span"].startswith("Meetings in La Liga since ")
    panel = html.unescape(section(page, "mp-h2h"))
    assert h2h["span"] in panel
    assert "2 meetings before this match: Real Madrid won 1, Norte won 0, 1 drawn." in panel
    # The bar's parts are the counts, in the meetings' own units.
    assert re.findall(r'data-side="(\w+)" x="[\d.]+" y="0" width="([\d.]+)"', panel) == [
        ("home", "0.976"), ("draw", "1.000")]
    assert not any("head2head" in call for call in world.calls)
    assert "aggregates" not in str(body)


# ------------------------------------------------------------------ appeared for Real Madrid


SQUAD_ORDER = ["Iñaki Portero", "Dário Lateral", "Hugo Central", "Nico Enlace",
               "Kai Delantero"]


def test_appeared_lists_the_grids_players_in_the_squad_lists_order(monkeypatch, invented):
    """PLAN P2-A: the revision table's appearances for this match, in squad-list order
    (position, then shirt number), with the label and its revision; nothing else says
    "started", "minutes" or "bench"."""
    grid = FakeRevisions(["Kai Delantero", "Iñaki Portero", "Nico Enlace", "Hugo Central",
                          "Dário Lateral"])
    with app_for(monkeypatch, invented.world, revisions=grid) as client:
        page = get(client, HOME_WIN)
        body = client.get(f"/api/season/matches/{HOME_WIN}").json()
    part = section(page, "mp-appeared")
    names = [html.unescape(n) for n in re.findall(r'class="mp-player-name"[^>]*>([^<]+)<', part)]
    assert names == SQUAD_ORDER
    assert [p["person"]["name"] for p in body["appeared"]["players"]] == SQUAD_ORDER
    assert [p["shirt"] for p in body["appeared"]["players"]] == [1, 2, 3, 10, 9]
    label = copy.appeared_label("2026-11-25T22:10:00Z")
    said = re.sub(r"\s+", " ", strip_tags(part))
    assert said.count("revision of 25 November 2026") == 1
    assert body["appeared"]["label"] == label
    text = html.unescape(strip_tags(part)).replace(copy.APPEARED_HEAD, "")
    for word in ("started", "starting", "minutes", "bench"):
        assert word not in text.lower(), word
    assert copy.APPEARED_ORDER in text and "5 players" in text
    assert "Special:PermanentLink/2000000" in part


def test_appeared_waits_where_the_table_does_not_settle_the_match(monkeypatch, invented):
    grid = FakeRevisions(["Kai Delantero"], unsettled=frozenset({
        "real-madrid-v-a-fc-2026-08-22"}))
    with app_for(monkeypatch, invented.world, revisions=grid) as client:
        part = section(get(client, HOME_WIN), "mp-appeared")
        other = main_of(get(client, PREMIER))
    assert "mp-player" not in part
    assert "Not settled by the table." in strip_tags(part)
    assert PENDING not in html.unescape(part)
    assert "mp-appeared" not in other, "only on Real Madrid's matches"


def test_no_appeared_section_without_a_revision_reader(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        page = main_of(get(client, HOME_WIN))
    assert "mp-appeared" not in page


# ------------------------------------------------------------------ MP-12: the budget


def test_a_cold_view_stays_within_its_cap(monkeypatch, invented):
    """MP-12: at most two football-data.org requests cold, and one more for the
    head-to-head."""
    world = invented.world
    with app_for(monkeypatch, world) as client:
        reply = client.get(f"/matches/{HOME_WIN}", headers=BROWSER)
        assert reply.status_code == 200
        assert len(world.calls) <= view.CAP, world.calls
        world.calls.clear()
    with app_for(monkeypatch, world) as client:
        client.get(f"/matches/{TIMED}?tab=h2h", headers=BROWSER)
        assert len(world.calls) <= view.CAP + view.H2H_CAP, world.calls
        world.calls.clear()
        warm(client, f"/matches/{TIMED}?tab=h2h", times=6)
        world.calls.clear()
        client.get(f"/matches/{TIMED}", headers=BROWSER)
        assert world.calls == [], "a warm view makes no request"


def test_a_partial_view_says_so_and_takes_the_degraded_lifetime(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        reply = client.get(f"/matches/{TIMED}", headers=BROWSER)
        warm(client, f"/matches/{HOME_WIN}", times=6)
        whole = client.get(f"/matches/{HOME_WIN}", headers=BROWSER)
    assert "Part of this page is still loading" in html.unescape(reply.text)
    assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=30")
    assert "Part of this page is still loading" not in html.unescape(whole.text)
    assert whole.headers["vercel-cdn-cache-control"].startswith("s-maxage=86400")


# ------------------------------------------------------------------ MP-13 and addresses


def test_unknown_and_misspelled_keys(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        missing = client.get("/matches/999999-x-v-y-2026-11-20", headers=BROWSER)
        api = client.get("/api/season/matches/999999-x-v-y-2026-11-20")
        spelled = client.get(f"/matches/{HOME_WIN.upper()}", headers=BROWSER,
                             follow_redirects=False)
        stale = client.get("/matches/100001-old-name-v-a-fc-2026-08-22?tab=form",
                           headers=BROWSER, follow_redirects=False)
        query = client.get(f"/matches/{HOME_WIN}?tab=summary&x=1", headers=BROWSER,
                           follow_redirects=False)
        cup_table = client.get(f"/matches/{CUP}?tab=table", headers=BROWSER,
                               follow_redirects=False)
    assert missing.status_code == 404
    assert "We can’t find this match in the sources this site reads." in html.unescape(
        missing.text)
    assert api.status_code == 404 and api.json() == {
        "detail": "We can’t find this match in the sources this site reads."}
    assert spelled.status_code == 308 and spelled.headers["location"] == f"/matches/{HOME_WIN}"
    assert stale.status_code == 308
    assert stale.headers["location"] == f"/matches/{HOME_WIN}?tab=form"
    assert query.status_code == 308 and query.headers["location"] == f"/matches/{HOME_WIN}"
    assert cup_table.status_code == 308 and cup_table.headers["location"] == f"/matches/{CUP}"


def test_a_legacy_board_key_reaches_the_match(monkeypatch, invented):
    """MP-13: an OpenFootball board id goes to the numeric key once the crosswalk joins it,
    and so does ``/?match=`` on the Matches page."""
    with app_for(monkeypatch, None) as client:
        warm(client, "/?day=2026-08-22")
        listed = client.get("/api/season/day?day=2026-08-22").json()
    row = next(m for g in listed["groups"] for m in g["matches"]
               if m["home"]["name"].startswith("Real Madrid"))
    old = row["legacy_keys"][0]
    assert old.startswith("es.1-2026-")
    with app_for(monkeypatch, invented.world) as client:
        moved = client.get(f"/matches/{old}", headers=BROWSER, follow_redirects=False)
        front = client.get(f"/?match={old}", headers=BROWSER, follow_redirects=False)
    assert moved.status_code == 308 and moved.headers["location"] == f"/matches/{HOME_WIN}"
    assert front.status_code == 308 and front.headers["location"] == f"/matches/{HOME_WIN}"


# ------------------------------------------------------------------ B5, R3, licence


@pytest.mark.parametrize("key", [HOME_WIN, CL_AWAY, PREMIER, IN_PLAY, TIMED, SCHEDULED,
                                 AWARDED, POSTPONED, CUP])
def test_every_reply_passes_the_key_guard_the_copy_guard_and_the_licence(monkeypatch, invented,
                                                                         key):
    grid = FakeRevisions(["Kai Delantero", "Nico Enlace"])
    with app_for(monkeypatch, invented.world, revisions=grid) as client:
        page = get(client, key)
        for tab in ("table", "form", "h2h"):
            client.get(f"/matches/{key}?tab={tab}", headers=BROWSER)
        body = client.get(f"/api/season/matches/{key}?tab=h2h")
        panels = [client.get(f"/api/season/matches/{key}/panel?tab={tab}").text
                  for tab in ("summary", "table", "form", "h2h")]
    assert body.status_code == 200 and body.headers["x-robots-tag"] == "noindex"
    assert banned_key_paths(body.json(), parts=BANNED_KEY_PARTS) == []
    assert scan_labels(body.json(), keys=False) == []
    shown = main_of(page)
    assert scan_labels(visible_text(shown)) == [], key
    for markup in (shown, *panels):
        assert scan_labels(strip_tags(markup)) == []
        assert "<img" not in markup and "crests." not in markup and "clubColors" not in markup
        assert "data-selected" not in markup and "style=" not in markup
    assert FD_ATTRIBUTION in page or key == CUP
    assert page.count(FD_ATTRIBUTION) <= 1


def test_a_cup_tie_from_wikipedia_credits_only_wikipedia(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        page = get(client, CUP)
    assert answer_of(page) == ("Real Madrid beat Atlético Prueba 4–0 away in the Copa del "
                               "Rey; Kai Delantero scored three, plus an own goal.")
    footer = page[page.index('<footer class="site-footer"'):]
    # The tie is Wikipedia's; Real Madrid's form beside it reads their league results too, so
    # football-data.org is credited for those (PR 5.1 item 7).
    assert "Wikipedia" in footer and footer.count(FD_ATTRIBUTION) == 1
    # A cup opponent known only from the article has no club page: plain text.
    assert '<span class="ui-club-name">Atlético Prueba</span>' in page


def test_the_keyless_app_serves_the_free_feeds_match(monkeypatch, invented):
    """G-9: with no key every route answers from the free feeds; no word names a key."""
    with app_for(monkeypatch, None) as client:
        warm(client, "/")
        listed = client.get("/api/season/day?day=2026-08-22").json()
        key = next(m["key"] for g in listed["groups"] for m in g["matches"]
                   if m["home"]["name"].startswith("Real Madrid"))
        page = get(client, key)
    text = visible_text(main_of(page)).lower()
    assert "real madrid beat a fc 3–1 at home in la liga" in text
    for word in ("key", "token", "quota", "plan "):
        assert word not in text, word
    assert FD_ATTRIBUTION not in page


def test_the_match_view_reads_only_what_plan_3_1_allows():
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "galactico/match_centre/season/views"
    for name in ("match.py", "match_copy.py"):
        tree = ast.parse((root / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                assert not (node.module or "").startswith(("galactico.domain", "galactico.api",
                                                           "galactico.optimization")), name
            if isinstance(node, ast.Import):
                assert all(not a.name.startswith("galactico") for a in node.names), name


def test_a_postponed_match_has_no_goals_heading_and_leads_with_form(monkeypatch, invented):
    with app_for(monkeypatch, invented.world) as client:
        page = main_of(get(client, POSTPONED))
    summary = page[page.index('id="mp-panel-summary"'):page.index('id="mp-panel-table"')]
    assert ">Goals<" not in summary and "ui-timeline" not in summary
    assert summary.index("Form before kick-off") < summary.index("Match facts")
    assert copy.BEFORE_KICKOFF not in html.unescape(summary)
    assert "Postponed, as the source reports" in html.unescape(section(page, "mp-head"))


def test_the_full_table_link_is_the_competitions_own_address(monkeypatch, invented):
    """N-G02 (V1-A1-07): the server writes no link with the default ``tab=table``, which
    the competition's page would only 308 away."""
    with app_for(monkeypatch, invented.world) as client:
        for key in (HOME_WIN, AWAY_WIN):
            text = client.get(f"/matches/{key}?tab=table", headers=BROWSER).text
            assert copy.FULL_TABLE in text
            assert not re.search(r'href="/competitions/[^"]*tab=table', text), key


def test_a_revision_is_dated_by_madrids_day_as_the_footer_dates_it():
    """Root step V3 (N-G04): a revision made at 23:00 UTC on 24 November is Madrid's 25
    November, the day the footer's "last edited" prints; summer time moves the edge to 22:00."""
    assert copy.revision_day("2026-11-24T23:00:00Z") == "25 November 2026"
    assert copy.revision_day("2026-11-24T22:59:00Z") == "24 November 2026"
    assert copy.revision_day("2026-07-01T22:01:00Z") == "2 July 2026"
    assert copy.appeared_label("2026-11-24T23:30:00Z").endswith("revision of 25 November 2026)")


# ------------------------------------------------------------------ X-03: into the builder


def actions_of(page: str) -> str:
    start = page.index('<div class="page-actions">')
    return page[start:page.index("</div>", start)]


def builder_hrefs(markup: str) -> list[str]:
    return [html.unescape(h) for h in re.findall(r'href="(/lineup/builder[^"]*)"', markup)]


def test_real_madrids_match_pages_lead_into_the_lineup_builder(monkeypatch, invented):
    """X-03 (Phase X, PR 5.1, gap-01, craft-01): a Real Madrid match to come carries one
    primary action, "Build an XI against <opponent>", the builder's own fixture link, before
    Follow; a played one the builder's Past matches lists carries the replay; any other match
    carries none. Every linked address answers 200 with no 308 and no refusal."""
    with app_for(monkeypatch, invented.world) as client:
        pages = {key: get(client, key) for key in (TIMED, SCHEDULED, CL_AWAY, HOME_WIN, CUP,
                                                   IN_PLAY, PAUSED, PREMIER, CL_PART)}
        coming = actions_of(pages[TIMED])
        assert coming.count("ui-btn-primary") == 1
        assert builder_hrefs(coming) == ["/lineup/builder?fixture=100008"]
        assert coming.index("/lineup/builder") < coming.index("data-follow")
        assert "Build an XI against Norte" in strip_tags(coming)
        away = actions_of(pages[SCHEDULED])
        assert builder_hrefs(away) == ["/lineup/builder?fixture=100009"]
        assert "Build an XI against Norte" in strip_tags(away)
        for key, token in ((CL_AWAY, "200003"), (HOME_WIN, "100001"), (CUP, CUP)):
            played = actions_of(pages[key])
            assert builder_hrefs(played) == [f"/lineup/builder?match={token}"], key
            assert copy.BUILDER_REPLAY in html.unescape(strip_tags(played))
            assert "ui-btn-primary" not in played, key
        for key in (IN_PLAY, PAUSED, PREMIER, CL_PART):
            assert builder_hrefs(actions_of(pages[key])) == [], key
        data = client.get(f"/api/season/matches/{TIMED}").json()
        assert data["builder"] == {"label": "Build an XI against Norte",
                                   "href": "/lineup/builder?fixture=100008"}
        assert client.get(f"/api/season/matches/{PREMIER}").json()["builder"] is None
        linked = [h for key in (TIMED, SCHEDULED, CL_AWAY, HOME_WIN, CUP)
                  for h in builder_hrefs(actions_of(pages[key]))]
        for href in linked:
            warm(client, href)
            reply = client.get(href, headers=BROWSER, follow_redirects=False)
            assert reply.status_code == 200, (href, reply.status_code)
            text = html.unescape(reply.text)
            assert "This link names" not in text, href
    for line in (copy.builder_action("Norte"), copy.BUILDER_REPLAY):
        assert scan_labels(line) == [], line


def test_no_builder_action_where_the_app_does_not_serve_the_builder():
    """A view composed for an app without the builder (``BuilderLinks()``) links nothing."""
    match = _match(_team("86-real-madrid", "Real Madrid", "RMA", 86),
                   _team("90002-norte", "Norte", "NOR", 90002), "TIMED")
    assert view.builder_action(match, today=date(2026, 11, 27),
                               served=view.BuilderLinks()) is None
    every = view.BuilderLinks(fixture=True, replay=True)
    assert view.builder_action(match, today=date(2026, 11, 27), served=every) == (
        "Build an XI against Norte", f"/lineup/builder?fixture={match.fd_id}", True)
    played = replace(match, status="FINISHED", result=Side(2, 0))
    after = date(2026, 12, 3)
    assert view.builder_action(played, today=after,
                               served=view.BuilderLinks(fixture=True)) is None
    assert view.builder_action(played, today=after, served=every) == (
        copy.BUILDER_REPLAY, f"/lineup/builder?match={match.fd_id}", False)
    # The builder lists a played match from the day after it (``routes.past_matches``), and a
    # match to come from its own day; another club's match, or a cup it doesn't read, never.
    assert view.builder_action(played, today=date(2026, 12, 2), served=every) is None
    other = replace(match, home=SUR, away=ESTE)
    assert view.builder_action(other, today=date(2026, 11, 27), served=every) is None
    elsewhere = replace(match, competition="premier-league")
    assert view.builder_action(elsewhere, today=date(2026, 11, 27), served=every) is None


# ------------------------------------------------------------------ X-05(b): a partial H2H


def test_a_head_to_head_read_in_part_says_so_and_names_the_seasons_unread(monkeypatch,
                                                                         invented):
    """X-05(b) (real-04): while some past seasons aren't read yet, the count is "in the
    seasons read" and the panel names the seasons unread (the builder's opponent card's
    rule); once every season is read, the plain count and no such line."""
    world = invented.world
    world.past[("PD", 2025)] = [
        v4.match(500001, "2025-10-19T19:00:00Z", v4.MADRID, v4.NORTE, status="FINISHED",
                 result=(2, 1), half_time=(0, 1), matchday=9)]
    world.past[("PD", 2024)] = [
        v4.match(500003, "2024-10-19T19:00:00Z", v4.NORTE, v4.MADRID, status="FINISHED",
                 result=(0, 3), half_time=(0, 1), matchday=9)]
    path = f"/matches/{TIMED}?tab=h2h"
    with app_for(monkeypatch, world) as client:
        first = client.get(path, headers=BROWSER).text
        for _ in range(4):
            client.get(path, headers=BROWSER)
        last = client.get(path, headers=BROWSER).text
        body = client.get(f"/api/season/matches/{TIMED}?tab=h2h").json()
    panel = " ".join(html.unescape(strip_tags(section(first, "mp-h2h"))).split())
    assert "1 meeting before this match in the seasons read, which Real Madrid won." in panel
    assert "Meetings in La Liga in 2023/24 and 2024/25 aren’t read yet." in panel
    whole = " ".join(html.unescape(strip_tags(section(last, "mp-h2h"))).split())
    assert "2 meetings before this match: Real Madrid won 2, Norte won 0, 0 drawn." in whole
    assert "aren’t read yet" not in whole and "seasons read" not in whole
    assert body["h2h_unread"] == []
    lines = [copy.h2h_summary(1, "Real Madrid", "Norte", 1, 0, 0, read=False),
             copy.h2h_summary(3, "Real Madrid", "Norte", 1, 1, 1, read=False)]
    assert lines[1] == ("3 meetings before this match in the seasons read: Real Madrid won 1, "
                        "Norte won 1, 1 drawn.")
    assert scan_labels(lines) == []
