"""Team and the Real Madrid club page (PLAN P2-B; PR 6.5): TM-1 to TM-11.

Each test targets one way the page could mislead a reader or break a rule:

- an answer whose place or next match is not the reply's (TM-2), a builder action shown where
  the app serves no builder, or pointing at the wrong club (TM-3);
- a squad grouped or aged wrongly, a missing position shown as one, another club's thin list
  shown as its squad (TM-4, D5's floor);
- a squad order the browser made, an order not printed, a tie split (TM-5, R1);
- a season figure the reply's rows don't give back, a goals-by-period chart drawn on too few
  minutes or without its coverage line (TM-6, R8);
- transfers on another club's page, a fee, no credit (TM-7);
- gold off the page's club, a club colour anywhere (TM-8, TM-9);
- a view spending more football-data.org requests than its cap (TM-10);
- an appearance grid whose cells are not the revision reader's, or ordered by a count (TM-11);
- an address with two spellings, a sentence the copy guard refuses (R3), a reply key the key
  guard refuses (B5), a page that fails without football-data.org (G-9), a "last five" that
  counts a result dated after today (R9).

Every club, player, id and result is invented (``season_v4``, ``season_wiki``): no recorded
reply and none of the design's example sentences (R7). Nothing leaves the process.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
import sys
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
from galactico.match_centre.season import revisions as rv
from galactico.match_centre.season.budget import Budget
from galactico.match_centre.season.catalog import NO_APPEARANCES, PASSED_GATES, SCHEDULE_ORDER
from galactico.match_centre.season.derive import LARGEST_ORDER
from galactico.match_centre.season.football_data import FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.model import (
    Match,
    PersonRef,
    SeasonLine,
    Side,
    SquadEntry,
    StandingRow,
    TeamRef,
)
from galactico.match_centre.season.revisions import Revisions
from galactico.match_centre.season.views import team as view
from galactico.match_centre.season.views import team_copy as copy
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata

ROOT = Path(__file__).resolve().parents[1]
BROWSER = {"accept": "text/html,application/xhtml+xml"}
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""The worlds' clock: Friday 27 November 2026, 19:00 in Madrid."""
TODAY = date(2026, 11, 27)
MADRID = "/teams/86-real-madrid"
LISTED = [p for p in v4.SQUAD if p.group is not None]
COLUMNS = ("la-liga", "copa-del-rey", "champions-league", "supercopa")
REGULARS = {"Inaki Portero", "Dario Lateral", "Hugo Central", "Tomas Muro", "Leon Zaga",
            "Rui Banda", "Pablo Medio", "Santi Pivote", "Nico Enlace", "Oscar Volante",
            "Vinicio Ala", "Kai Delantero", "Carlos Punta"}
"""``season_wiki.sample_article``'s thirteen who appear in each match; the first-choice keeper
sits out the cup tie and the second plays it."""
PLAYED = [("la-liga", "2026-08-22", "2026-08-22T19:00:00Z"),
          ("la-liga", "2026-08-29", "2026-08-29T19:30:00Z"),
          ("champions-league", "2026-09-16", "2026-09-16T19:00:00Z"),
          ("copa-del-rey", "2026-10-28", "2026-10-28T18:00:00Z"),
          ("champions-league", "2026-11-24", "2026-11-24T20:00:00Z")]
"""The sample article's finished Real Madrid matches: competition, Madrid day, kick-off."""


# ------------------------------------------------------------------ the revision history


def appeared_in(n: int) -> set[str]:
    """Who appeared in played match ``n`` (``PLAYED``), by football-data.org name."""
    if PLAYED[n][0] == "copa-del-rey":
        return (REGULARS - {"Inaki Portero"}) | {"Bruno Guante"}
    return set(REGULARS)


def history() -> list[tuple[int, str, str]]:
    """(revid, timestamp, wikitext): a revision before the season, then one three hours after
    each played match whose table counts it, its stamp the match's day."""
    counts = {p.name: dict.fromkeys(COLUMNS, 0) for p in LISTED}
    found = []

    def snap(revid: int, timestamp: str, stamp: str) -> None:
        rows = [wiki.efs_player2(p, [(counts[p.name][c], 0) for c in COLUMNS]) for p in LISTED]
        found.append((revid, timestamp, wiki.snapshot(rows, stamp)))

    snap(3000001, "2026-08-10T10:00:00Z", "2026-05-30")
    for n, (slug, day, kickoff) in enumerate(PLAYED):
        for name in appeared_in(n):
            counts[name][slug] += 1
        after = datetime.fromisoformat(kickoff.replace("Z", "+00:00")) + timedelta(hours=3)
        snap(3000002 + n, after.strftime("%Y-%m-%dT%H:%M:%SZ"), day)
    return found


HISTORY = history()


def _player(title: str) -> v4.Player | None:
    return next((p for p in v4.SQUAD if p.wp_title and p.wp_title.replace("_", " ") == title),
                None)


def mediawiki(request: httpx.Request) -> httpx.Response:
    """MediaWiki for the season article, its revisions and the squad's infoboxes."""
    params = request.url.params
    if request.url.host == "www.wikidata.org":
        return httpx.Response(200, json=wiki.entities_claims({}))
    if params.get("action") == "parse":
        return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                         wiki.squad_html()))
    if params.get("rvprop") == "timestamp|ids":
        return httpx.Response(200, json=wiki.revision_stamp(1000020, "2026-11-25T22:52:44Z"))
    if "revids" in params:
        wanted = {int(x) for x in params["revids"].split("|")}
        return httpx.Response(200, json=wiki.revision_contents(
            [r for r in HISTORY if r[0] in wanted]))
    if params.get("rvprop") == "ids|timestamp":
        return httpx.Response(200, json=wiki.revision_list([(r, t) for r, t, _ in HISTORY]))
    if params.get("rvprop") in ("timestamp|ids", "ids"):
        return httpx.Response(200, json=wiki.revision_stamp(1000020, "2026-11-25T22:52:44Z"))
    if params.get("prop") == "pageprops":
        return httpx.Response(200, json=wiki.pageprops_reply(
            dict.fromkeys(params["titles"].split("|"))))
    if params.get("rvprop") == "content":
        found = {}
        for title in params["titles"].split("|"):
            player = _player(title)
            found[title] = None if player is None else wiki.infobox(
                name=player.wp_name, position="[[Forward (association football)|Forward]]",
                born=tuple(int(x) for x in player.born.split("-")))
        return httpx.Response(200, json=wiki.articles_reply(found))
    return httpx.Response(404)


def app_for(world: v4.World | None, *, revisions: bool = True, budget: int = 1000):
    """The hosted app on ``world`` (``None``: no key), Wikipedia's invented season article and
    its revisions, the free feeds answering empty, at the worlds' clock."""
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=lambda: NOW,
                                recheck=0, budget=Budget(per_minute=budget, reserve=0))
    app = create_centre("Test", football=football)
    transport = httpx.MockTransport(mediawiki)
    app.state.catalog.__init__(
        football=football, openfootball=app.state.catalog.openfootball,
        studio=app.state.catalog.studio,
        madrid=MadridSeason(transport=transport, clock=lambda: NOW),
        wikidata=Wikidata(transport=transport, clock=lambda: NOW),
        infoboxes=Infoboxes(transport=transport),
        revisions=Revisions(transport=transport, clock=lambda: NOW) if revisions else None,
        gates=PASSED_GATES, clock=lambda: NOW)
    return app


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    async def empty(self, *args):
        return Snapshot([], NOW.isoformat())

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    monkeypatch.setattr(OpenFootball, "season", empty)
    monkeypatch.setattr(OpenLigaDB, "season", empty)


def thirteen(club: v4.Club) -> tuple[v4.Player, ...]:
    """A full invented squad for another club: every coarse position, a null and a "null"."""
    positions = ["Goalkeeper", "Goalkeeper", "Defence", "Defence", "Defence", "Midfield",
                 "Midfield", "Midfield", "Offence", "Offence", "Offence", None, "null"]
    names = ["Zeno", "Abel", "Mauro", "Bento", "Ciro", "Dino", "Eloy", "Fabio", "Gael",
             "Hilo", "Ivo", "Jano", "Koa"]
    return tuple(v4.Player(fd_id=880000 + n, name=f"{name} Campo", born=f"199{n % 10}-0{n % 9 + 1}"
                           f"-1{n % 9}", nationality="Spain", position=pos, shirt=None,
                           group=None, wp_title=None, wp_name=None)
                 for n, (name, pos) in enumerate(zip(names, positions, strict=True)))


def sample() -> v4.World:
    world = v4.sample_world()
    world.available = 1000
    world.squads[v4.A_FC.id] = thirteen(v4.A_FC)
    return world


@pytest.fixture
def site():
    world = sample()
    with TestClient(app_for(world)) as client:
        client.world = world
        yield client


def page(client: TestClient, path: str, *, warm: int = 3) -> str:
    """The page at ``path`` once the views before it have filled the caches (a cold view is
    partial by design, PLAN 3.6)."""
    for _ in range(warm):
        client.get(path, headers=BROWSER, follow_redirects=False)
    reply = client.get(path, headers=BROWSER, follow_redirects=False)
    assert reply.status_code == 200, (path, reply.status_code, reply.text[:300])
    return reply.text


def data(client: TestClient, path: str, *, warm: int = 3) -> dict:
    for _ in range(warm):
        client.get(path)
    reply = client.get(path)
    assert reply.status_code == 200, (path, reply.status_code, reply.text[:300])
    assert reply.headers["x-robots-tag"] == "noindex"
    return reply.json()


def answer_of(text: str) -> str:
    return html.unescape(re.search(r'<p class="page-answer">(.*?)</p>', text, re.S).group(1))


def panel_of(text: str, tab: str) -> str:
    found = re.search(rf'<div class="ui-tabpanel tm-panel" role="tabpanel" id="tm-panel-{tab}"'
                      r'[^>]*>(.*?)</div><div class="ui-tabpanel|<div class="ui-tabpanel tm-panel"'
                      rf' role="tabpanel" id="tm-panel-{tab}"[^>]*>(.*?)</div></div>', text, re.S)
    assert found, tab
    return found.group(1) or found.group(2)


# ------------------------------------------------------------------ TM-1 and TM-2: the first view


def test_the_first_view_holds_the_hero_the_answer_and_the_overview(site):
    text = page(site, MADRID)
    assert re.search(r"<h1>Real Madrid</h1>", text)
    # The hero: the plate (hidden, the name in text beside it), the leagues, the club's facts.
    hero = re.search(r'<section class="season-hero season-hero-team tm-hero".*?</section>', text,
                     re.S).group(0)
    assert '<span class="ui-club ui-club-96 ui-club-hero" aria-hidden="true">RMA</span>' in hero
    assert "Spain · La Liga · Champions League" in hero
    assert "Coach Mateo Banquillo · Estadio Invento · Founded 1900" in hero
    assert 'data-follow="team" data-follow-id="86" aria-pressed="true"' in hero
    # The Overview's panel is in the HTML; the others load on first opening.
    assert re.search(r'id="tm-panel-overview" aria-labelledby="tm-tab-overview" data-loaded>',
                     text)
    for tab in ("matches", "squad", "season", "transfers"):
        assert re.search(rf'id="tm-panel-{tab}" aria-labelledby="tm-tab-{tab}" hidden></div>',
                         text)
        assert f'data-panel="/api/season/teams/86-real-madrid/panel?tab={tab}"' in text
    # The overview's sections, in PR 6.5's order.
    order = [text.index(marker) for marker in ('class="season-card tm-next"',
                                               'class="season-card tm-form"',
                                               'class="season-card tm-snippet"',
                                               'class="season-card tm-goals"',
                                               'class="season-card tm-club"')]
    assert order[:2] == sorted(order[:2]) and order[3] > order[1]
    assert scan_labels(visible_text(text)) == []


def header_of(text: str) -> str:
    return re.search(r'<header class="page-header season-header[^"]*".*?</header>', text,
                     re.S).group(0)


@pytest.mark.parametrize("path, name", [(MADRID, "Real Madrid"), ("/teams/90002-norte", "Norte"),
                                        ("/teams/90001-a-fc", "A FC")])
def test_the_clubs_broadcast_card_is_the_page_header_and_names_it_once(site, path, name):
    # X-17 (craft-04): one header. The broadcast card is the page header: it carries the H1,
    # straight after it the server's answer (G-1), and no second line repeats the name.
    text = page(site, path)
    main = text[text.index("<main"):text.index("</main>")]
    header = header_of(text)
    opening = header[:header.index(">")]
    assert "season-hero" in opening and "tm-hero" in opening
    assert re.findall(r"<h1[^>]*>(.*?)</h1>", main) == [name]
    assert re.search(rf'<h1>{re.escape(name)}</h1>\s*<p class="page-answer">', header)
    assert "season-hero-name" not in main
    # The scope line said the country and the season the card's leagues line and the header's
    # season chip already say: it is not drawn twice.
    assert 'class="page-scope"' not in main
    # The card holds the plate (its club named for the page transition), the leagues line,
    # the club's facts, its actions and its places; nothing of it is left under the header.
    for part in ('class="ui-club ui-club-96 ui-club-hero"', 'class="season-eyebrow"',
                 'class="season-hero-facts"', "data-follow=", "data-kit-copy"):
        assert part in header, part
    assert re.search(r'data-club="[^"]+"><span class="ui-club ui-club-96', header)
    assert '<div class="season-primary"></div>' in main
    assert scan_labels(visible_text(header)) == []


def test_the_answer_gives_each_league_place_and_the_earliest_fixture_to_come(site):
    text = page(site, MADRID)
    reply = data(site, "/api/season/teams/86-real-madrid")
    said = answer_of(text)
    assert said == reply["answer"]
    # Positions and points are the standings' (TM-2).
    tables = {slug: data(site, f"/api/season/competitions/{slug}")
              for slug in ("la-liga", "champions-league")}
    for place in reply["places"]:
        rows = tables[place["competition"]]["tables"][0]["rows"]
        own = next(r for r in rows if r["team"]["key"] == "86-real-madrid")
        assert (place["position"], place["points"]) == (own["position"], own["points"])
    assert [p["competition"] for p in reply["places"]] == ["la-liga", "champions-league"]
    liga = tables["la-liga"]["tables"][0]["rows"]
    second = liga[1]
    gap = liga[0]["points"] - second["points"]
    assert said.startswith(f"Real Madrid are 1st in La Liga, {gap} points ahead of "
                           f"{second['team']['short']}, and 1st in the Champions League league "
                           "phase, ")
    # The next match is the earliest kick-off to come in the club's schedule (TM-2).
    schedule = data(site, "/api/season/teams/86-real-madrid?tab=matches")
    every = [m for month in schedule["panel"]["months"] for m in month["matches"]]
    to_come = [m for m in every if m["status"] in ("TIMED", "SCHEDULED")
               and m["kickoff_utc"] >= NOW.isoformat().replace("+00:00", "Z")]
    first = min(to_come, key=lambda m: m["kickoff_utc"])
    assert reply["next"]["key"] == first["key"]
    assert said.endswith(f"they play {first['away']['short']} at home on Saturday 28 November.")
    assert scan_labels(said) == []


def test_another_clubs_answer_has_its_points_from_its_matches(site):
    text = page(site, "/teams/90001-a-fc")
    said = answer_of(text)
    rows = data(site, "/api/season/competitions/la-liga")["tables"][0]["rows"]
    own = next(r for r in rows if r["team"]["key"] == "90001-a-fc")
    assert said.startswith(f"A FC are {copy.ordinal(own['position'])} in La Liga with "
                           f"{own['points']} points from {own['played']} matches; ")
    # A FC's match in play now (Ribera v A FC) is said so, with no minute and no result.
    assert said.endswith("their match against Ribera is in play.")
    assert re.search(r"<h1>A FC</h1>", text)


@pytest.mark.parametrize("args, expected", [
    ({"madrid": True, "places": "behind"}, "Real Madrid are 3rd in La Liga, 4 points behind "
     "Uno FC; they play Dos FC away on Wednesday 2 December."),
    ({"madrid": True, "places": "level"}, "Real Madrid are 2nd in La Liga, level on points "
     "with Uno FC; no further fixture is listed."),
    ({"madrid": False, "places": "behind"}, "Real Madrid are 3rd in La Liga with 20 points from "
     "12 matches; they play Dos FC away on Wednesday 2 December."),
    ({"madrid": True, "places": None}, "Real Madrid play Dos FC away on Wednesday 2 December."),
])
def test_every_answer_shape_passes_the_copy_guard(args, expected):
    def ref(key, name):
        return TeamRef(key=key, fd_id=None, name=name, short=name, plate=name[:3].upper())

    madrid = TeamRef(key="86-real-madrid", fd_id=86, name="Real Madrid", short="Real Madrid",
                     plate="RMA")
    one, two = ref("uno-fc", "Uno FC"), ref("dos-fc", "Dos FC")

    def row(team, position, points, played=12):
        return StandingRow(position=position, shared=False, team=team, played=played, won=0,
                           drawn=0, lost=0, goals_for=0, goals_against=0, goal_difference=0,
                           points=points, form=())

    level = args["places"] == "level"
    rows = ([row(one, 1, 24), row(madrid, 2, 24)] if level
            else [row(one, 1, 24), row(two, 2, 22), row(madrid, 3, 20)])
    own = next(r for r in rows if r.team.key == madrid.key)
    from galactico.match_centre.season.competitions import BY_SLUG
    places = [(BY_SLUG["la-liga"], own, rows)] if args["places"] else []
    upcoming = None if level else Match(
        key="1-dos-fc-v-real-madrid-2026-12-02", fd_id=1, legacy_keys=(), competition="la-liga",
        season="2026/27", stage=None, matchday=16, group=None,
        kickoff_utc="2026-12-02T20:00:00Z", kickoff_confirmed=True, status="TIMED", home=two,
        away=madrid, result=Side(None, None), half_time=Side(None, None), duration=None,
        winner=None, referee=None, ground=None, attendance=None, report_url=None,
        source_updated=None, sources=())
    said = copy.answer(madrid, places, upcoming, None, TODAY, day=date(2026, 12, 2) if upcoming
                       else None, madrid=args["madrid"], same=lambda a, b: a.key == b.key)
    assert said == expected
    assert scan_labels(said) == []


# ------------------------------------------------------------------ TM-3: the builder's action


def test_the_builder_action_shows_only_where_the_app_serves_the_builder(site, monkeypatch):
    # Re-pinned at wave L3. The app serves the builder (L3-A), so the page is first read as
    # an app without it. The action names a fixture as the builder does (L3-B): the coming
    # match's football-data.org id, the builder's canonical link, never a 308 and never
    # another club's hypothetical fixture where the next match is a cup tie.
    from galactico import site_nav

    served = site_nav.served_paths
    with monkeypatch.context() as patch:
        patch.setattr(site_nav, "served_paths",
                      lambda app: served(app) - {"/lineup/builder"})
        assert "Build an XI" not in page(site, MADRID)
        assert "Build Real Madrid’s XI" not in page(site, "/teams/90001-a-fc")
    text = page(site, MADRID)
    action = re.search(r'<a class="ui-btn ui-btn-primary tm-builder" href="([^"]+)">.*?'
                       r"Build an XI against ([^<]+)</a>", text, re.S)
    assert action and html.unescape(action.group(1)) == "/lineup/builder?fixture=100008"
    assert action.group(2) == "Norte"
    other = page(site, "/teams/90002-norte")
    found = re.search(r'class="ui-btn ui-btn-primary tm-builder" href="([^"]+)">.*?'
                      r"(Build Real Madrid’s XI against [^<]+)</a>", other, re.S)
    assert found and found.group(2) == "Build Real Madrid’s XI against Norte"
    # Norte's next meeting with Real Madrid is that fixture.
    assert html.unescape(found.group(1)) == "/lineup/builder?fixture=100008"
    # A club Real Madrid meet with no meeting to come: the builder's "another club".
    a_fc = re.search(r'class="ui-btn ui-btn-primary tm-builder" href="([^"]+)">',
                     page(site, "/teams/90001-a-fc"))
    assert a_fc and html.unescape(a_fc.group(1)) == "/lineup/builder?opponent=90001-a-fc"
    # Each answers the builder's pick at once: no 308, no refusal.
    for href in (action.group(1), found.group(1), a_fc.group(1)):
        reply = site.get(html.unescape(href).replace(
            "/lineup/builder", "/api/season/lineup/builder/pick"), follow_redirects=False)
        assert reply.status_code == 200, (href, reply.status_code)
    # A club Real Madrid don't meet in La Liga or the Champions League gets none.
    assert "Build Real Madrid’s XI" not in page(site, "/teams/90021-test-albion")


# ------------------------------------------------------------------ TM-4: the squad


def test_another_clubs_squad_is_grouped_as_declared_and_aged_at_madrids_date(site):
    text = page(site, "/teams/90001-a-fc?tab=squad")
    squad = panel_of(text, "squad")
    groups = re.findall(r'<h3 id="tm-squad-[a-z]+">([^<]+) <span class="season-card-meta">'
                        r"(\d+)</span>", squad)
    assert groups == [("Goalkeepers", "2"), ("Defenders", "3"), ("Midfielders", "3"),
                      ("Forwards", "3"), ("Position not listed", "2")]
    # Null and the string "null" are both "Position not listed", marked "—".
    unlisted = squad[squad.index("Position not listed"):]
    assert "Jano Campo" in unlisted and "Koa Campo" in unlisted
    # Within a group, by name; each age the whole years from the date of birth to today.
    keepers = squad[:squad.index("Defenders")]
    assert keepers.index("Abel Campo") < keepers.index("Zeno Campo")
    for player in thirteen(v4.A_FC):
        born = date.fromisoformat(player.born)
        years = TODAY.year - born.year - ((TODAY.month, TODAY.day) < (born.month, born.day))
        assert view.age(player.born, TODAY) == years
        row = re.search(rf"{player.name}</(?:a|span)><span class=\"ui-squad-meta\"><span "
                        r'aria-hidden="true">(\d+) · Spain</span>', squad)
        assert row and int(row.group(1)) == years, player.name
    assert '<p class="ui-order">By position, then name.</p>' in squad
    assert '<span class="tm-coach-label">Coach</span>' in squad


def test_a_squad_under_eleven_players_is_one_line_never_shown_as_the_clubs_squad(site):
    squad = panel_of(page(site, "/teams/90002-norte?tab=squad"), "squad")
    assert copy.NO_SQUAD_LISTED in squad
    assert "ui-squad-row" not in squad


def test_madrids_squad_follows_wikipedias_list_with_its_numbers_and_season_counts(site):
    squad = panel_of(page(site, f"{MADRID}?tab=squad"), "squad")
    marks = re.findall(r'<span class="ui-squad-mark" aria-hidden="true">([^<]+)</span>', squad)
    # Wikipedia's groups, then shirt numbers; football-data.org's two players the list does
    # not hold are under "Position not listed" with no number.
    listed = [str(p.shirt) for g in ("GK", "DF", "MF", "FW")
              for p in sorted((p for p in LISTED if p.group == g), key=lambda p: p.shirt)]
    assert marks == listed + ["—", "—"]
    # Appearances and goals: Wikipedia's season table, every competition added up.
    kai = re.search(r'data-person="70017-kai-delantero".*?data-col="apps">(\d+)</span><span '
                    r'class="ui-squad-num" data-col="goals">(\d+)</span>', squad, re.S)
    assert kai.groups() == ("5", "8")   # (2, 1, 2, 0) appearances; (3, 3, 2, 0) goals
    assert squad.count('<details class="ui-squad-more">') == len(LISTED)


def test_squad_totals_are_missing_where_a_competition_is(site):
    person = PersonRef("p", "P")
    totals = view.season_totals([
        SeasonLine(person, "la-liga", 3, 1, None, None, None, None, ()),
        SeasonLine(person, "copa-del-rey", None, 0, None, None, None, None, ())])
    assert totals["p"]["apps"] is None and totals["p"]["goals"] == 1


# ------------------------------------------------------------------ TM-5: the orders


def test_madrids_squad_orders_are_the_servers_each_printed_ties_shared(site):
    for order, line in (("goals", copy.GOALS_ORDER), ("apps", copy.APPS_ORDER),
                        ("name", copy.NAME_ORDER)):
        squad = panel_of(page(site, f"{MADRID}?tab=squad&order={order}"), "squad")
        assert f'<p class="ui-order">{html.escape(line, quote=True)}</p>' in squad
        assert re.search(rf'href="/teams/86-real-madrid\?tab=squad&amp;order={order}" '
                         r'data-team-panel="[^"]+" aria-current="true"', squad)
        names = re.findall(r'class="ui-squad-name"[^>]*>([^<]+)<', squad)
        if order == "name":
            from galactico.match_centre.season.keys import fold
            assert names == sorted(names, key=fold)
            continue
        places = re.findall(r'<span class="ui-squad-pos">([^<]+)</span>', squad)
        values = [int(v) if v != "—" else None for v in re.findall(
            rf'data-col="{"apps" if order == "apps" else "goals"}">([^<]+)<', squad)]
        known = [v for v in values if v is not None]
        assert known == sorted(known, reverse=True)
        # Equal counts share a place ("=1"); the next place counts those above it.
        for place, value in zip(places, values, strict=True):
            if value is None:
                assert place == "—"
                continue
            above = sum(1 for v in known if v > value)
            shared = known.count(value) > 1
            assert place == (f"={above + 1}" if shared else str(above + 1))
    # The panel the order control asks for is the same server fragment.
    reply = site.get("/api/season/teams/86-real-madrid/panel?tab=squad&order=goals")
    assert reply.status_code == 200 and reply.headers["x-robots-tag"] == "noindex"
    assert html.escape(copy.GOALS_ORDER, quote=True) in reply.text


def test_the_page_script_sorts_nothing_and_writes_no_sentence():
    script = (ROOT / "web/season/team.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", script, flags=re.S)
    assert ".sort(" not in code and "innerHTML" not in code
    assert "Kit.swap" in code and "replaceState" in code


# ------------------------------------------------------------------ TM-6: the season


def _recount(matches: list[dict], slug: str | None) -> dict:
    rows = [m for m in matches if m["status"] in ("FINISHED", "AWARDED")
            and (slug is None or m["competition"] == slug)
            and m["result"]["home"] is not None]
    found = {"played": 0, "won": 0, "drawn": 0, "lost": 0, "goals_for": 0, "goals_against": 0,
             "clean_sheets": 0, "without_a_goal": 0}
    for m in rows:
        home = m["home"]["key"] == "86-real-madrid" or m["home"]["short"] == "Real Madrid"
        mine, theirs = ((m["result"]["home"], m["result"]["away"]) if home
                        else (m["result"]["away"], m["result"]["home"]))
        found["played"] += 1
        found["won"] += mine > theirs
        found["drawn"] += mine == theirs
        found["lost"] += mine < theirs
        found["goals_for"] += mine
        found["goals_against"] += theirs
        found["clean_sheets"] += theirs == 0
        found["without_a_goal"] += mine == 0
    return found


def test_the_season_figures_are_recomputed_from_the_rows_in_the_reply(site):
    reply = data(site, "/api/season/teams/86-real-madrid?tab=season")
    season = reply["panel"]
    matches = season["matches"]
    for record in season["records"]:
        assert {k: record[k] for k in _recount(matches, None)} == _recount(
            matches, record["competition"])
        played = record["played"]
        assert record["goals_for_per_match"] == f"{record['goals_for'] / played:.1f}"
    assert {k: season["all"][k] for k in _recount(matches, None)} == _recount(matches, None)
    assert season["source"] == copy.WORKED_OUT
    assert season["largest"]["order"] == LARGEST_ORDER
    # Home and away add up to the whole.
    for name in ("played", "won", "goals_for", "clean_sheets"):
        assert season["split"]["home"][name] + season["split"]["away"][name] == season["all"][
            name]


def test_goals_by_period_are_drawn_with_their_coverage_line_and_withheld_under_80(site):
    text = page(site, f"{MADRID}?tab=season")
    season = panel_of(text, "season")
    reply = data(site, "/api/season/teams/86-real-madrid?tab=season")["panel"]["periods"]
    coverage = reply["coverage"]
    assert coverage["known"] * 5 >= coverage["of"] * 4
    assert 'class="ui-chart-bars"' in season
    assert f'<p class="tm-coverage">{coverage["line"]}</p>' in season
    labels = re.findall(r'<span class="ui-bars-label" aria-hidden="true">([^<]+)</span>', season)
    assert labels == ["0–15", "16–30", "31–45+", "46–60", "61–75", "76–90+"]
    assert sum(p["goals_for"] for p in reply["periods"]) + reply["extra_time_for"] <= sum(
        int(x) for x in re.findall(r"Minutes known for (\d+) of", coverage["line"]))
    # Another club whose goal minutes this view does not read: not drawn, and the line says
    # why, with the coverage line still printed.
    other = panel_of(page(site, "/teams/90001-a-fc?tab=season"), "season")
    assert "ui-chart-bars" not in other
    assert "The chart isn’t drawn" in other and 'class="tm-coverage">Minutes known for 0 of' \
        in other


def test_the_position_chart_is_the_derived_table_after_each_matchday(site):
    season = panel_of(page(site, f"{MADRID}?tab=season"), "season")
    reply = data(site, "/api/season/teams/86-real-madrid?tab=season")["panel"]["positions"]
    liga = next(p for p in reply if p["competition"] == "la-liga")
    pins = re.findall(r'<span class="ui-chart-pin">(After matchday \d+: [^<]+)</span>', season)
    expected = [copy.chart_point(p["matchday"], p["position"], p["shared"])
                for p in liga["points"]]
    assert pins[:len(expected)] == expected
    # The latest matchday's line is pinned at first.
    assert re.search(r'<li class="ui-chart-col" data-pinned[^>]*><span class="ui-chart-pin">'
                     + re.escape(expected[-1]), season)


# ------------------------------------------------------------------ TM-7: transfers


def test_transfers_are_real_madrids_only_with_no_fee_and_the_wikipedia_credit(site):
    text = page(site, f"{MADRID}?tab=transfers")
    moves = panel_of(text, "transfers")
    assert [h for h in re.findall(r"<h2>([^<]+) <span", moves)] == ["In", "Out",
                                                                   "Contract renewals"]
    # No fee column (R8): each table's columns, as declared.
    heads = re.findall(r"<thead><tr>(.*?)</tr></thead>", moves)
    assert [re.findall(r'<th scope="col">([^<]+)</th>', h) for h in heads] == [
        ["Date", "Player", "From", "Type"], ["Date", "Player", "To", "Type"], ["Date", "Player"]]
    assert "€" not in moves and "£" not in moves
    assert "as edited on Wednesday 25 November" in html.unescape(moves)
    # Newest first within a table.
    days = re.findall(r'<span class="tm-date">([^<]+)</span>', moves.split("<h2>Out")[0])
    parsed = [datetime.strptime(d, "%d %b %Y") for d in days]
    assert parsed == sorted(parsed, reverse=True)
    # No Transfers tab for another club, and its address goes to the Overview.
    other = page(site, "/teams/90001-a-fc")
    assert 'id="tm-tab-transfers"' not in other
    reply = site.get("/teams/90001-a-fc?tab=transfers", follow_redirects=False)
    assert reply.status_code == 308 and reply.headers["location"] == "/teams/90001-a-fc"


# ------------------------------------------------------------------ TM-8, TM-9: gold, colours


def test_the_pages_club_is_the_one_gold_row_and_no_club_colour_reaches_the_page(site):
    for path, key in ((MADRID, "86-real-madrid"), ("/teams/90001-a-fc", "90001-a-fc")):
        text = page(site, path)
        selected = re.findall(r'<tr data-club="([^"]+)"[^>]*data-selected', text)
        assert selected and set(selected) == {key}
        assert text.count("data-selected") == len(selected)
        json_text = json.dumps(data(site, "/api/season" + path))
        for colour in ("White / Gold", "White / Navy", "clubColors", "crests."):
            assert colour not in text and colour not in json_text
        assert "<img" not in text and "style=" not in text.split("<main", 1)[1].split(
            "</main>")[0]
    sheet = re.sub(r"/\*.*?\*/", "", (ROOT / "web/season/team.css").read_text(
        encoding="utf-8"), flags=re.S)
    assert "--selected" not in sheet and "gold" not in sheet.casefold()


# ------------------------------------------------------------------ TM-10: budget and headers


def test_a_cold_view_stays_within_two_requests_and_a_warm_one_makes_none():
    world = sample()
    with TestClient(app_for(world)) as client:
        reply = client.get(MADRID, headers=BROWSER)
        assert reply.status_code == 200
        assert len(world.calls) <= view.CAP
        assert "s-maxage=30" in reply.headers["vercel-cdn-cache-control"]  # degraded: partial
        for _ in range(4):
            client.get(MADRID, headers=BROWSER)
        before = len(world.calls)
        reply = client.get(MADRID, headers=BROWSER)
        assert len(world.calls) == before
        assert "s-maxage=900" in reply.headers["vercel-cdn-cache-control"]
        assert "private" not in reply.headers["cache-control"]
        # A tab's panel is a fragment under /api/season/: noindex, never private.
        panel = client.get("/api/season/teams/86-real-madrid/panel?tab=season")
        assert panel.headers["x-robots-tag"] == "noindex" and len(world.calls) == before
    # Another club: the same cap, cold.
    world = sample()
    with TestClient(app_for(world)) as client:
        client.get("/teams/90001-a-fc", headers=BROWSER)
        assert len(world.calls) <= view.CAP


# ------------------------------------------------------------------ TM-11: who appeared


def test_the_appearance_grid_is_the_revision_readers_rows_in_squad_order(site):
    text = page(site, f"{MADRID}?tab=squad")
    grid = re.search(r'<table class="ui-season-grid">.*?</table>', text, re.S).group(0)
    # Matches by date: the five played, in kick-off order.
    days = re.findall(r'<span class="ui-grid-day" aria-hidden="true">([^<]+)</span>', grid)
    assert days == ["22 Aug", "29 Aug", "16 Sep", "28 Oct", "24 Nov"]
    # Players in the squad list's order (position, then shirt number), never by a count.
    shirts = re.findall(r'<span class="ui-grid-shirt" aria-hidden="true">(\d*)</span>', grid)
    expected = [str(p.shirt) for g in ("GK", "DF", "MF", "FW")
                for p in sorted((p for p in LISTED if p.group == g), key=lambda p: p.shirt)]
    assert shirts == expected
    # Each cell recomputed from the invented history: appeared where the count rose by one.
    by_shirt = {str(p.shirt): p for p in LISTED}
    rows = re.findall(r"<tr><th scope=\"row\">.*?</tr>", grid, re.S)
    assert len(rows) == len(LISTED)
    for shirt, row in zip(shirts, rows, strict=True):
        states = re.findall(r'<td data-state="([a-z_]+)">', row)
        player = by_shirt[shirt]
        assert states == ["appeared" if player.name in appeared_in(n) else "did_not_appear"
                          for n in range(len(PLAYED))], player.name
        words = re.findall(r'<span class="sr-only">([^<]+)</span></td>', row)
        assert words == [copy.MARKS[s] for s in states]
    # And they are the catalogue's (revisions.py) rows, as served.
    reply = data(site, "/api/season/teams/86-real-madrid?tab=squad")["panel"]["grid"]
    assert reply["order"] == copy.GRID_ORDER and reply["mismatches"] == []
    assert [row["cells"] for row in reply["rows"]] == [
        ["appeared" if by_shirt[s].name in appeared_in(n) else "did_not_appear"
         for n in range(len(PLAYED))] for s in shirts]
    assert f'<p class="ui-order">{copy.GRID_ORDER}</p>' in text
    assert "revisions 3000002 to 3000006" in text or "revisions 3000001 to 3000006" in text
    for state, words in copy.MARKS.items():
        assert f'<li data-state="{state}">' in text and words in text


def test_without_the_revision_reader_the_grid_is_one_line():
    world = sample()
    with TestClient(app_for(world, revisions=False)) as client:
        squad = panel_of(page(client, f"{MADRID}?tab=squad"), "squad")
    assert NO_APPEARANCES in squad and "ui-season-grid\"" not in squad


def test_the_grid_reads_the_revision_rules_appearance_states_only():
    # A pending match (no revision yet names it) is "Not attributable" in every cell.
    fixtures = [rv.Fixture("m1", "la-liga", "2026-08-22", "2026-08-22T19:00:00Z", "A v B")]
    snaps = [rv.snapshot_of(r, t, w) for r, t, w in HISTORY[:1]]
    grid = rv.attribute(rv.pair(fixtures, snaps), snaps, checked=NOW.isoformat())
    assert {a.state for a in grid.appearances} == {"not_attributable"}
    assert grid.checks[0].line == rv.PENDING


# ------------------------------------------------------------------ addresses and states


def test_every_spelling_of_an_address_goes_to_its_one_canonical_form(site):
    page(site, MADRID)
    for asked, location in (
        ("/teams/86", MADRID),
        ("/teams/86-Real-Madrid", MADRID),
        ("/teams/86-real-madrid?tab=overview", MADRID),
        ("/teams/86-real-madrid?tab=SQUAD&order=goals", f"{MADRID}?tab=squad&order=goals"),
        ("/teams/86-real-madrid?tab=squad&order=position", f"{MADRID}?tab=squad"),
        ("/teams/86-real-madrid?order=goals", MADRID),
        ("/teams/86-real-madrid?tab=matches&comp=la-liga&x=1",
         f"{MADRID}?tab=matches&comp=la-liga"),
        ("/teams/86-real-madrid?tab=season&comp=la-liga", f"{MADRID}?tab=season"),
        ("/teams/90001-a-fc?tab=squad&order=goals", "/teams/90001-a-fc?tab=squad"),
        ("/teams/90001-wrong-slug", "/teams/90001-a-fc"),
    ):
        reply = site.get(asked, headers=BROWSER, follow_redirects=False)
        assert reply.status_code == 308, asked
        assert reply.headers["location"] == location, asked


def test_the_matches_tab_filters_by_competition_in_kick_off_order(site):
    text = page(site, f"{MADRID}?tab=matches&comp=champions-league")
    matches = panel_of(text, "matches")
    assert f'<p class="ui-order">{SCHEDULE_ORDER}</p>' in matches
    keys = re.findall(r'<li class="ui-match-row" data-match="([^"]+)"', matches)
    assert keys and all("test-roma" in k for k in keys)
    every = panel_of(page(site, f"{MADRID}?tab=matches"), "matches")
    keys = re.findall(r'<li class="ui-match-row" data-match="([^"]+)"', every)
    days = [k[-10:] for k in keys]
    assert days == sorted(days)
    # Results carry their letter, with its words.
    assert '<span class="ui-outcome" data-outcome="W"><span aria-hidden="true">W</span>' \
        '<span class="sr-only">Won, </span></span>' in every
    # The cup ties come from Wikipedia: the Copa del Rey and the Supercopa are in the filter.
    assert ">Copa del Rey</a>" in every and ">Supercopa de España</a>" in every


def test_an_unknown_club_is_the_designed_404_without_a_key():
    with TestClient(app_for(None)) as client:
        reply = client.get("/teams/99999-nowhere", headers=BROWSER)
        assert reply.status_code == 404
        assert "We can’t find this club in the sources this site reads." in reply.text
        api = client.get("/api/season/teams/99999-nowhere")
        assert api.status_code == 404 and api.headers["x-robots-tag"] == "noindex"


def test_real_madrids_page_answers_without_football_data(site):
    with TestClient(app_for(None)) as client:
        text = page(client, MADRID)
        assert "<h1>Real Madrid</h1>" in text
        squad = panel_of(page(client, f"{MADRID}?tab=squad"), "squad")
        assert squad.count('class="ui-squad-row"') == len(LISTED)
        for tab in ("matches", "season", "transfers"):
            body = page(client, f"{MADRID}?tab={tab}")
            assert scan_labels(visible_text(body)) == [], tab
            for words in ("key", "token", "quota"):
                assert f" {words} " not in visible_text(body).casefold(), (tab, words)


def test_the_last_five_never_counts_a_result_dated_after_today(site):
    # R9: a result the source reports for a day after today (a planted row) is not one of the
    # last five, whatever its status says.
    world = sample()
    world.matches["PD"].append(v4.match(100099, "2026-11-29T20:00:00Z", v4.MADRID, v4.RIBERA,
                                        status="FINISHED", result=(9, 0), half_time=(5, 0),
                                        matchday=4))
    with TestClient(app_for(world)) as client:
        reply = data(client, "/api/season/teams/86-real-madrid")
    results = reply["panel"]["form"]["results"]
    assert results and all(not key.startswith("100099") for key in results)


# ------------------------------------------------------------------ the guards


PATHS = [MADRID, f"{MADRID}?tab=matches", f"{MADRID}?tab=squad",
         f"{MADRID}?tab=squad&order=apps", f"{MADRID}?tab=season", f"{MADRID}?tab=transfers",
         "/teams/90001-a-fc", "/teams/90001-a-fc?tab=squad", "/teams/90001-a-fc?tab=season",
         "/teams/90002-norte?tab=squad"]


def test_every_page_and_reply_passes_the_copy_guard_and_the_key_guard(site):
    assert scan_labels(list(view.LINES)) == []
    for path in PATHS:
        text = page(site, path)
        assert scan_labels(visible_text(text)) == [], path
        reply = data(site, "/api/season" + path)
        assert banned_key_paths(reply, parts=BANNED_KEY_PARTS) == [], path
        assert scan_labels(reply, keys=False) == [], path
    for tab in ("overview", "matches", "squad", "season", "transfers"):
        panel = site.get(f"/api/season/teams/86-real-madrid/panel?tab={tab}")
        assert panel.status_code == 200
        assert scan_labels(visible_text(panel.text)) == [], tab


def test_the_view_imports_only_what_the_hosted_modules_may():
    source = Path(view.__file__).read_text(encoding="utf-8")
    for banned in ("galactico.domain", "galactico.api", "galactico.optimization", "ortools"):
        assert banned not in source


def test_age_and_the_squads_orders_are_pure_rules():
    assert view.age("2000-11-28", TODAY) == 25 and view.age("2000-11-27", TODAY) == 26
    assert view.age(None, TODAY) is None and view.age("not a day", TODAY) is None
    entries = [SquadEntry(PersonRef(k, n), g, s, None, None) for k, n, g, s in (
        ("a", "Ana", "DF", 4), ("b", "Bea", "GK", 13), ("c", "Cid", "GK", 1),
        ("d", "Dan", None, None), ("e", "Eva", "DF", None))]
    groups = view.squad_groups(entries, madrid=True)
    assert [(g, [x.person.key for x in members]) for g, members in groups] == [
        ("GK", ["c", "b"]), ("DF", ["a", "e"]), (None, ["d"])]
    totals = {"a": {"apps": 3, "goals": 1}, "b": {"apps": 3, "goals": 0},
              "c": {"apps": 5, "goals": 0}, "d": {"apps": None, "goals": None}}
    ordered = view.ordered_squad(entries, totals, "apps")
    assert [(pos, x.person.key) for pos, x in ordered] == [
        ("1", "c"), ("=2", "b"), ("=2", "a"), ("—", "e"), ("—", "d")]
    assert asyncio.iscoroutinefunction(view.compose)


# ------------------------------------------------------------------ the revision list (D4-B R7)


class Paged:
    """MediaWiki's revision list over ``HISTORY`` in pages of two, turning page ``refuse``
    away once with a 429, as the API does to a busy client."""

    def __init__(self, refuse: int | None = None):
        self.refuse = refuse
        self.lists: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        if "revids" in params:
            wanted = {int(x) for x in params["revids"].split("|")}
            return httpx.Response(200, json=wiki.revision_contents(
                [r for r in HISTORY if r[0] in wanted]))
        self.lists.append(params)
        listed = sorted(((r, t) for r, t, _ in HISTORY if t >= params["rvend"]), reverse=True)
        start = int(params.get("rvcontinue", "0"))
        if self.refuse is not None and start == self.refuse:
            self.refuse = None
            return httpx.Response(429, text=wiki.RATE_LIMITED)
        more = str(start + 2) if start + 2 < len(listed) else None
        return httpx.Response(200, json=wiki.revision_list(listed[start:start + 2], more=more))


def _played_matches() -> list[Match]:
    madrid = TeamRef("86-real-madrid", 86, "Real Madrid", "Real Madrid", "RMA")
    other = TeamRef("x-fc", None, "X FC", "X FC", "XFC")
    return [Match(key=f"real-madrid-v-x-fc-{day}", fd_id=None, legacy_keys=(), competition=slug,
                  season="2026/27", stage=None, matchday=None, group=None, kickoff_utc=kickoff,
                  kickoff_confirmed=True, status="FINISHED", home=madrid, away=other,
                  result=Side(1, 0), half_time=Side(0, 0), duration=None, winner="HOME_TEAM",
                  referee=None, ground=None, attendance=None, report_url=None,
                  source_updated=None, sources=()) for slug, day, kickoff in PLAYED]


def test_a_refused_page_of_the_revision_list_is_taken_up_where_it_stopped():
    upstream = Paged(refuse=4)
    service = Revisions(transport=httpx.MockTransport(upstream), clock=lambda: NOW)
    matches = _played_matches()
    from galactico.match_centre.feed import FeedError
    with pytest.raises(FeedError):
        asyncio.run(service.grid(wiki.TITLE, matches, since="2026-07-01T00:00:00Z"))
    assert [p.get("rvcontinue") for p in upstream.lists] == [None, "2", "4"]
    # The next try (the cache's back-off over) asks for the refused page only, not the first
    # pages again, and reads the season whole.
    upstream.lists.clear()
    service.cache = type(service.cache)(8)
    grid, _ = asyncio.run(service.grid(wiki.TITLE, matches, since="2026-07-01T00:00:00Z"))
    assert [p.get("rvcontinue") for p in upstream.lists] == ["4"]
    assert len(grid.checks) == len(PLAYED) and all(c.attributable for c in grid.checks)


def test_the_revision_list_reaches_back_only_a_week_before_the_first_kick_off():
    upstream = Paged()
    service = Revisions(transport=httpx.MockTransport(upstream), clock=lambda: NOW)
    asyncio.run(service.grid(wiki.TITLE, _played_matches(), since="2026-07-01T00:00:00Z"))
    first = datetime.fromisoformat(PLAYED[0][2].replace("Z", "+00:00")) - rv.SINCE_MARGIN
    assert upstream.lists[0]["rvend"] == first.strftime("%Y-%m-%dT%H:%M:%SZ")
    # Before any match is played, the season's first day bounds it, as before.
    upstream = Paged()
    service = Revisions(transport=httpx.MockTransport(upstream), clock=lambda: NOW)
    asyncio.run(service.grid(wiki.TITLE, [], since="2026-07-01T00:00:00Z"))
    assert upstream.lists[0]["rvend"] == "2026-07-01T00:00:00Z"


def test_real_madrids_squad_tab_says_the_squad_list_was_unread_never_that_none_is_listed():
    # P4 root step (R8): where Wikipedia's API turns the squad list's request away, the season
    # article's other facts come through index.php?action=raw, and the Squad tab says the list
    # couldn't be read, never "The source lists no squad for this club."
    # Re-pinned in wave V2 (N-G07): a reply api.php gave but that can't be used still falls
    # back to the raw wikitext; a 429 is Wikipedia asking this site to wait, and is not asked
    # again another way, and the tab still never says the club lists no squad.
    asked: list[str] = []

    def refused(status):
        def answer(request: httpx.Request) -> httpx.Response:
            asked.append(request.url.params.get("action") or "")
            if request.url.params.get("action") == "parse":
                return (httpx.Response(200, json={"parse": {}}) if status == 200
                        else httpx.Response(status))
            if request.url.params.get("action") == "raw":
                return httpx.Response(200, text=wiki.sample_article())
            return mediawiki(request)
        return answer

    for status in (200, 429):
        asked.clear()
        app = app_for(None, revisions=False)
        transport = httpx.MockTransport(refused(status))
        app.state.catalog.madrid_season = MadridSeason(transport=transport, clock=lambda: NOW)
        with TestClient(app) as client:
            text = html.unescape(client.get("/teams/86-real-madrid?tab=squad",
                                            headers={"accept": "text/html"}).text)
        if status == 200:
            assert "The squad list couldn’t be read just now; the squad is left out." in text
            assert "raw" in asked
        else:
            assert "raw" not in asked
        assert copy.NO_SQUAD_LISTED not in text


def test_a_tie_across_the_leaders_cut_is_kept_or_counted():
    """R1 (V1-R-03): "=3" three times then a cut by name is a cut tie. A tie across the fifth
    place adds its lines while that adds at most three; past that, the rest are counted."""
    from galactico.match_centre.season.views.team import LEADERS_SHOWN, leaders_cut

    assert LEADERS_SHOWN == 5
    assert leaders_cut([20, 7, 4, 4, 4, 4, 2]) == (6, 0)          # Diomande's case: 4-way =3
    assert leaders_cut([9, 8, 7, 6, 5, 4]) == (5, 0)               # no tie at the cut
    assert leaders_cut([5, 4, 3, 3, 3, 3, 3, 3]) == (8, 0)         # three more lines at most
    assert leaders_cut([5, 4, 3, 3, 3, 3, 3, 3, 3, 1]) == (5, 4)   # four past it: counted
    assert leaders_cut([3, 2]) == (2, 0) and leaders_cut([]) == (0, 0)
    assert copy.tied_rest(4, 3) == "and 4 others on 3 goals"
    assert scan_labels([copy.tied_rest(4, 3), copy.tied_rest(1, 1)]) == []


def test_on_a_cold_read_the_record_counts_the_matches_the_chart_counts():
    """R8 (V1-A1-05): the Season tab's first view, before the Champions League's season is
    held, counts in its record the same matches its goals chart counts (the season article's
    boxes no held row joins, each once)."""
    world = sample()
    with TestClient(app_for(world)) as client:
        reply = client.get("/api/season/teams/86-real-madrid?tab=season")
        assert reply.status_code == 200
        panel = reply.json()["panel"]
    every = panel["all"]
    periods = panel["periods"]
    if periods.get("periods") is None:
        pytest.skip("goal times not known for enough goals in this world")
    scored = sum(p["goals_for"] for p in periods["periods"]) + periods["extra_time_for"]
    conceded = sum(p["goals_against"] for p in periods["periods"]) + periods[
        "extra_time_against"]
    assert periods["coverage"]["known"] == periods["coverage"]["of"]
    assert (scored, conceded) == (every["goals_for"], every["goals_against"])


def test_a_page_crediting_wikipedia_links_the_article_and_its_edit_date(site):
    """CC BY-SA (PLAN 1.5 #6, V1-A2-07): the footer's Wikipedia credit links the season
    article (its revision's permanent link) and gives the Madrid day of its last edit; the
    Real Madrid page's JSON carries the article's source."""
    for path in (MADRID, f"{MADRID}?tab=squad", "/players/70017-kai-delantero"):
        text = page(site, path)
        footer = text[text.index('<footer class="site-footer"'):]
        assert re.search(r'href="https://en\.wikipedia\.org/wiki/[^"]+"', footer), path
        assert "Special:PermanentLink/" in footer or "Real_Madrid_CF_season" in footer
        assert re.search(r"last edited \d{1,2} [A-Z][a-z]{2} 20\d\d", footer), path
        assert "(tables sourced from FBref)" in footer
    reply = data(site, "/api/season/teams/86-real-madrid")
    assert reply["article"]["url"].startswith("https://en.wikipedia.org/wiki/")
    assert reply["article"]["provider"] == "wikipedia" and reply["article"]["revision"]


# ------------------------------------------------------------------ X-05(b): partial blocks


def _text(markup: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def _card_of(markup: str, cls: str) -> str:
    start = markup.index(f'class="season-card {cls}"')
    return markup[start:markup.index("</section>", start)]


def test_a_scorers_list_still_loading_says_so_never_that_no_goal_is_listed():
    """X-05(b) (real-04): on a cold view another club's league scorers list is deferred; the
    block says that competition's scorers are still loading, never "No goal is listed", and
    once read it lists them. The reply says the same."""
    world = sample()
    with TestClient(app_for(world)) as client:
        cold = client.get("/teams/90001-a-fc", headers=BROWSER).text
        warm = page(client, "/teams/90001-a-fc")
    goals = _text(_card_of(cold, "tm-goals"))
    assert copy.NO_GOALS_LISTED not in _text(cold)
    assert f"La Liga: {copy.SCORERS_LOADING}" in " ".join(goals.split())
    assert copy.NO_GOALS_LISTED not in _text(warm) and copy.SCORERS_LOADING not in _text(warm)
    assert 'class="ui-leader-list' in _card_of(warm, "tm-goals")
    world = sample()
    with TestClient(app_for(world)) as client:
        reply = client.get("/api/season/teams/90001-a-fc").json()
    lists = reply["panel"]["goals"]["lists"]
    assert lists == [{"competition": "la-liga", "lines": [], "loading": True,
                      "line": copy.SCORERS_LOADING}]
    assert scan_labels([copy.SCORERS_LOADING]) == []


def test_the_last_results_card_says_its_true_count_and_names_what_is_unread():
    """X-05(b) (craft-10, real-04): the card's heading is the true count ("Last three
    results"), its caption counts in words throughout, and a competition whose results are
    not read yet is named, so a list read from part of the season says so."""
    world = sample()
    with TestClient(app_for(world)) as client:
        other = page(client, "/teams/90001-a-fc")
    card = _card_of(other, "tm-form")
    assert ">Last three results<" in card
    assert ("Won one, drew one and lost one of the last three results in the sources this "
            "site reads.") in _text(card)
    assert copy.form_title(5) == "Last five results" and copy.form_title(1) == "Last result"
    assert copy.form_title(0) == "Last results"
    # Real Madrid's first view, cold: the Champions League's season isn't read yet.
    world = sample()
    with TestClient(app_for(world)) as client:
        cold = client.get(MADRID, headers=BROWSER).text
        warm = page(client, MADRID)
    said = " ".join(_text(_card_of(cold, "tm-form")).split())
    assert copy.form_unread(["Champions League"]) in said
    assert copy.form_unread(["Champions League"]) == (
        "Champions League results aren’t read yet, so this list may leave some out.")
    assert "aren’t read yet" not in _text(_card_of(warm, "tm-form"))
    lines = [copy.form_unread(names) for names in (["Champions League"],
                                                    ["Copa del Rey", "Supercopa"])]
    assert scan_labels([*lines, *(copy.form_title(n) for n in range(6))]) == []


def test_the_last_results_card_names_the_cups_while_wikipedia_refuses(monkeypatch):
    """X-05(b) (craft-10): with the season article refused, Real Madrid's cup ties are unread;
    the card names them rather than passing four league results off as the last five."""
    def refusing(request: httpx.Request) -> httpx.Response:
        if request.url.host.endswith("wikipedia.org"):
            return httpx.Response(429, headers={"retry-after": "60"})
        return mediawiki(request)

    monkeypatch.setattr(sys.modules[__name__], "mediawiki", refusing)
    world = sample()
    with TestClient(app_for(world)) as client:
        text = page(client, MADRID)
    said = " ".join(_text(_card_of(text, "tm-form")).split())
    assert "Copa del Rey" in said and "aren’t read yet" in said
