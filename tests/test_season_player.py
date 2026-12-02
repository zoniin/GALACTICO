"""Player (PLAN P3-A; PR 6.6, as PLAN 5 amends it): PP-1 to PP-8.

Each test targets one way the page could mislead a reader or break a rule:

- a first view that needs script, a tab that isn't an address (PP-1, G-12);
- an answer whose totals are not the Season table's rows, a sentence the copy guard refuses
  (PP-2, R3), a Copa del Rey said without its article;
- a shirt number on another club's player, or football-data.org's ``shirtNumber`` read at all
  (PP-3);
- a missing assist or penalty shown as 0, or without its legend (PP-4, R8);
- "played", "started", "minutes" or "bench" outside the Matches tab's subtitle (PP-5);
- a height or a birthplace from anything but the player's own Wikidata item (PP-6);
- an image of a player (PP-7);
- a view spending more football-data.org requests than its cap, a reply key the key guard
  refuses, a rating anywhere (PP-8, B5);
- an age worked out on the wrong day (R9: today is Madrid's), a goal or a match listed out of
  its printed order (R1), an address with two spellings, a page that fails without
  football-data.org (G-9), a page that says a player is in no squad while the squads are only
  still loading.

Every club, player, id and goal is invented (``season_v4``, ``season_wiki``): no recorded reply
and none of the design's example sentences (R7). Nothing leaves the process.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import replace
from datetime import UTC, date, datetime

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
from galactico.match_centre.season.budget import DEFERRED_LINE, Budget
from galactico.match_centre.season.catalog import PASSED_GATES
from galactico.match_centre.season.football_data import FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.markup import FD_ATTRIBUTION, NONE_RECORDED
from galactico.match_centre.season.model import Person, PersonRef, TeamRef
from galactico.match_centre.season.views import player as view
from galactico.match_centre.season.views import player_copy as copy
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata

BROWSER = {"accept": "text/html,application/xhtml+xml"}
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""The worlds' clock: Friday 27 November 2026, 19:00 in Madrid."""
KAI = "/players/70017-kai-delantero"
KEEPER = "/players/70001-inaki-portero"
STRIKER = "/players/71012-ciro-arco"
"""A FC's striker: three La Liga goals on football-data.org's list, no assist recorded."""
QIDS = {70017: "Q870017", 70016: "Q870016"}
"""The Wikidata items the squad's articles name (``pageprops``); only Kai's states a height
and a place of birth. Every other article names none."""
NAMED_WORDS = re.compile(r"\b(played|started|minutes|bench)\b", re.I)
INFOBOX_POSITIONS = {"GK": "[[Goalkeeper (association football)|Goalkeeper]]",
                     "DF": "[[Defender (association football)#Centre-back|Centre-back]]",
                     "MF": "[[Midfielder (association football)|Midfielder]]",
                     "FW": "[[Forward (association football)|Forward]]"}


# ------------------------------------------------------------------ the worlds


def _player(title: str) -> v4.Player | None:
    return next((p for p in v4.SQUAD if p.wp_title and p.wp_title.replace("_", " ") == title),
                None)


class Wiki:
    """MediaWiki and Wikidata for the season article, the squad's infoboxes and their items;
    every Wikidata request is kept, to show none looks a person up by a label."""

    def __init__(self, positions: dict[str, str] | None = None) -> None:
        self.wikidata: list[httpx.URL] = []
        self.positions = positions or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if request.url.host == "www.wikidata.org":
            self.wikidata.append(request.url)
            if params.get("props") == "claims":
                return httpx.Response(200, json=wiki.entities_claims({
                    q: {"P2048": [wiki.height("+183")], "P19": [wiki.birthplace("Q900001")]}
                    if q == QIDS[70017] else {} for q in params["ids"].split("|")}))
            return httpx.Response(200, json=wiki.entities_labels({"Q900001": "Villa Prueba"}))
        if params.get("action") == "parse":
            return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                             wiki.squad_html()))
        if params.get("prop") == "pageprops":
            titles = params["titles"].split("|")
            return httpx.Response(200, json=wiki.pageprops_reply({
                t: QIDS.get(p.fd_id) if (p := _player(t)) else None for t in titles}))
        if params.get("rvprop") in ("timestamp|ids", "ids"):
            return httpx.Response(200, json=wiki.revision_stamp(1000020,
                                                                "2026-11-25T22:52:44Z"))
        if params.get("rvprop") == "content":
            found = {}
            for title in params["titles"].split("|"):
                player = _player(title)
                found[title] = None if player is None else wiki.infobox(
                    name=player.wp_name, position=self.positions.get(
                        player.name, INFOBOX_POSITIONS[player.group or "FW"]),
                    born=tuple(int(x) for x in player.born.split("-")))
            return httpx.Response(200, json=wiki.articles_reply(found))
        return httpx.Response(404)


def app_for(world: v4.World | None, *, now: datetime = NOW, budget: int = 1000,
            mediawiki: Wiki | None = None):
    """The hosted app on ``world`` (``None``: no key), Wikipedia's invented season article and
    the squad's infoboxes and items, the free feeds answering empty, at ``now``."""
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=lambda: now,
                                recheck=0, budget=Budget(per_minute=budget, reserve=0))
    app = create_centre("Test", football=football)
    transport = httpx.MockTransport(mediawiki or Wiki())
    app.state.catalog.__init__(
        football=football, openfootball=app.state.catalog.openfootball,
        studio=app.state.catalog.studio,
        madrid=MadridSeason(transport=transport, clock=lambda: now),
        wikidata=Wikidata(transport=transport, clock=lambda: now),
        infoboxes=Infoboxes(transport=transport), revisions=None, gates=PASSED_GATES,
        clock=lambda: now)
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


def sample() -> v4.World:
    """The sample world, A FC's striker given a ``shirtNumber`` football-data.org would send
    (77) that no page may show (PP-3)."""
    world = v4.sample_world()
    world.available = 1000
    squad = world.squads[v4.A_FC.id]
    world.squads[v4.A_FC.id] = tuple(replace(p, shirt=77) if p.fd_id == 71012 else p
                                     for p in squad)
    striker = replace(squad[2], shirt=77)
    world.scorer_lines["PD"] = [v4.scorer(striker, v4.A_FC, 3) if line["player"]["id"] == 71012
                                else line for line in world.scorer_lines["PD"]]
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


def main_of(text: str) -> str:
    return text[text.index("<main"):text.index("</main>")]


def hero_of(text: str) -> str:
    return re.search(r'<section class="season-hero pl-hero ui-person-head".*?</section>', text,
                     re.S).group(0)


def panel_of(text: str, tab: str) -> str:
    start = text.index(f'id="pl-panel-{tab}"')
    end = text.find('<div class="ui-tabpanel', start)
    return text[start:end if end > 0 else text.index('<aside class="season-rail"', start)]


# ------------------------------------------------------------------ PP-1: the first view


def test_the_first_view_holds_the_head_the_answer_and_the_season_table(site):
    text = page(site, KAI)
    assert "<h1>Kai Delantero</h1>" in text
    hero = hero_of(text)
    # His number in display type (the squad list's), hidden from a screen reader, which reads
    # it beside his name; his club linked with its plate; his facts; Follow and Copy link.
    assert '<span class="pl-mark" data-kind="number" aria-hidden="true">9</span>' in hero
    assert '<span class="sr-only">, Shirt number 9</span>' in hero
    assert '<p class="season-eyebrow">Forward</p>' in hero
    assert re.search(r'<a class="ui-club-name" href="/teams/86-real-madrid">Real Madrid</a>',
                     hero)
    assert "<dt>Age</dt><dd>28 (28 February 1998)</dd>" in hero
    assert "<dt>Nationality</dt><dd>Germany</dd>" in hero
    assert 'data-follow="player" data-follow-id="70017"' in hero and "data-kit-copy" in hero
    # The Season panel is in the HTML; Matches and Goals load on their first opening, and
    # each tab is an ordinary address (G-12).
    assert re.search(r'id="pl-panel-season" aria-labelledby="pl-tab-season" data-loaded>',
                     text)
    for tab in ("matches", "goals"):
        assert re.search(rf'id="pl-panel-{tab}" aria-labelledby="pl-tab-{tab}" hidden></div>',
                         text)
        assert f'href="{KAI}?tab={tab}"' in text
        assert f'data-panel="/api/season/players/70017-kai-delantero/panel?tab={tab}"' in text
    season = panel_of(text, "season")
    assert '<table class="ui-table pl-table pl-table-main">' in season
    # The template's slots in ADR-0034's order: scope, H1, answer, the head, the tabs.
    order = [text.index(marker) for marker in ('class="page-scope"', "<h1>",
                                               'class="page-answer"', "ui-person-head",
                                               'role="tablist"', 'class="season-rail"',
                                               'class="page-freshness"', "page-about")]
    assert order == sorted(order)
    assert '<details class="ui-disclosure page-about">' in text  # closed on arrival
    # Another club's player has no Goals tab: its address goes to his Season.
    other = page(site, STRIKER)
    assert 'id="pl-tab-goals"' not in other and 'id="pl-tab-matches"' in other
    moved = site.get(f"{STRIKER}?tab=goals", headers=BROWSER, follow_redirects=False)
    assert moved.status_code == 308 and moved.headers["location"] == STRIKER


# ------------------------------------------------------------------ X-17: one header


def header_of(text: str) -> str:
    return re.search(r'<header class="page-header season-header[^"]*".*?</header>', text,
                     re.S).group(0)


@pytest.mark.parametrize("path, name", [(KAI, "Kai Delantero"), (STRIKER, "Ciro Arco")])
def test_his_card_is_the_page_header_and_names_him_once(site, path, name):
    # X-17 (craft-04): the person head is the page header; it carries the H1, straight after
    # it the server's answer (G-1), and no second display line repeats his name.
    text = page(site, path)
    main = main_of(text)
    header = header_of(text)
    opening = header[:header.index(">")]
    assert "season-hero" in opening and "ui-person-head" in opening
    assert re.findall(r"<h1[^>]*>(.*?)</h1>", main) == [name]
    assert re.search(rf'<h1>{re.escape(name)}</h1>\s*<p class="page-answer">', header)
    assert "season-hero-name" not in main and 'class="page-scope"' not in main
    # His mark, his position, his club, his facts, his actions and his figures, all in it.
    for part in ('class="pl-mark"', 'class="season-eyebrow"', 'class="pl-club"',
                 'class="ui-fact-list"', "data-follow=", "data-kit-copy"):
        assert part in header, part
    assert '<div class="season-primary"></div>' in main
    assert scan_labels(visible_text(header)) == []


def test_his_eyebrow_lists_every_position_his_article_lists_as_the_builder_reads_them():
    # X-17 (gap-03): the builder reads every listed position (ADR-0038, Phase W); the page
    # names them all, in the article's order, and the JSON gives the list.
    positions = {"Ali Carril": "[[Defender (association football)#Full-back|Left-back]], "
                               "Centre-back"}
    with TestClient(app_for(sample(), mediawiki=Wiki(positions))) as client:
        text = page(client, "/players/70007-ali-carril")
        assert '<p class="season-eyebrow">Left-back · Centre-back</p>' in header_of(text)
        player = data(client, "/api/season/players/70007-ali-carril")["player"]
        assert player["positions"] == ["Left-back", "Centre-back"]
        assert player["position"] == "Left-back"
        assert banned_key_paths(player, parts=BANNED_KEY_PARTS) == []
        # The builder's own reading of him: the same list, in the same order.
        facts = client.get("/api/season/lineup/builder/facts").json()
        carril = next(p for p in facts["players"] if p["name"] == "Ali Carril")
        assert carril["positions"] == player["positions"]
        listed = client.get("/api/season/lineup/builder/list?slot=LCB").json()
        row = next(p for level in listed["levels"] for p in level["players"]
                   if p["short"] == "Carril")
        pos = next(f for f in row["facts"] if f["criterion"] == "pos")
        assert pos["text"].endswith(": " + ", ".join(player["positions"]))
        # Another club's player has no article list: his squad group's word, alone.
        other = data(client, "/api/season/players/71012-ciro-arco")["player"]
        assert other["positions"] == [] and other["position"] == "Forward"
    assert scan_labels(["Left-back · Centre-back", view.ABOUT_HEAD]) == []
    assert "first listed position" not in view.ABOUT_HEAD


# ------------------------------------------------------------------ PP-2: the answer


def _sums(rows: list[dict], name: str) -> int | None:
    values = [r[name] for r in rows]
    return None if any(v is None for v in values) else sum(values)


def test_a_madrid_answer_is_the_sum_of_the_season_rows_the_reply_holds(site):
    text = page(site, KAI)
    reply = data(site, "/api/season" + KAI)
    rows = reply["season"]["rows"]
    assert [r["competition"] for r in rows] == ["la-liga", "champions-league", "copa-del-rey",
                                                "supercopa"]
    assert reply["season"]["order"] == copy.SEASON_ORDER
    apps, goals = _sums(rows, "appearances"), _sums(rows, "goals")
    assert reply["season"]["all"]["appearances"] == apps
    assert reply["season"]["all"]["goals"] == goals
    split = [f"{r['goals']} in {name}" for r, name in zip(
        rows, ("La Liga", "the Champions League", "the Copa del Rey"), strict=False)
        if r["goals"]]
    expected = (f"Kai Delantero has scored {goals} goals in {apps} appearances this season: "
                f"{', '.join(split[:-1])} and {split[-1]}.")
    assert reply["answer"] == answer_of(text) == expected
    # The card's figures are the table's last row (the same sums).
    figures = {f["field"]: f["value"] for f in reply["figures"]}
    assert figures == {"appearances": apps, "goals": goals}
    hero = hero_of(text)
    assert f'<span class="pl-tile-num">{apps}</span><span class="pl-tile-label">Appearances' \
        in hero
    # The table's "All" row prints the same sums.
    foot = re.search(r"<tfoot>.*?</tfoot>", panel_of(text, "season"), re.S).group(0)
    assert f'<td data-col="appearances">{apps}</td><td data-col="goals">{goals}</td>' in foot
    assert scan_labels(reply["answer"]) == []


def test_a_keepers_answer_counts_his_clean_sheets_from_the_rows(site):
    reply = data(site, "/api/season" + KEEPER)
    rows = reply["season"]["rows"]
    apps, sheets = _sums(rows, "appearances"), _sums(rows, "clean_sheets")
    word = "clean sheet" if sheets == 1 else "clean sheets"
    assert reply["answer"] == (f"Iñaki Portero has made {apps} appearances this season, with "
                               f"{sheets} {word}.")
    assert {f["field"] for f in reply["figures"]} == {"appearances", "goals", "clean_sheets"}
    text = page(site, KEEPER)
    assert '<p class="season-eyebrow">Goalkeeper</p>' in text
    # No card for him in Wikipedia's disciplinary table: his clean sheets alone, and one line
    # for the cards, never a column of dashes. A booked team-mate's card table has them.
    assert "<h2>Clean sheets</h2>" in text and 'data-col="yellow"' not in text
    assert html.unescape(copy.NO_CARDS) in html.unescape(text)
    zaga = page(site, "/players/70006-leon-zaga")
    assert "<h2>Cards</h2>" in zaga
    liga = re.search(r'<table class="ui-table pl-table pl-table-cards">.*?'
                     r'<tr data-competition="la-liga">(.*?)</tr>', zaga, re.S).group(1)
    assert ('<td data-col="yellow">1</td><td data-col="second_yellow">0</td>'
            '<td data-col="red">1</td>') in liga


def test_another_clubs_answer_gives_his_listed_goals_and_no_appearance_count(site):
    reply = data(site, "/api/season" + STRIKER)
    rows = reply["season"]["rows"]
    assert rows == [{"competition": "la-liga", "goals": 3, "assists": None, "penalties": None}]
    assert reply["answer"] == "Ciro Arco has 3 La Liga goals for A FC this season."
    assert "appearance" not in reply["answer"] and "appearances" not in json.dumps(rows)
    # A squad player on no list: his position and the lists read, never a 0.
    other = data(site, "/api/season/players/71011-bruno-arco")
    assert other["answer"] == ("Bruno Arco is in A FC’s squad as a defender; no La Liga goal "
                               "is listed for him this season.")
    assert other["season"]["rows"] == []
    roma = data(site, "/api/season/players/71042-ciro-duna")
    assert roma["answer"] == "Ciro Duna has 1 Champions League goal for Test Roma this season."


@pytest.mark.parametrize("call, expected", [
    (lambda: copy.madrid_answer("Uno Prueba", [copy.Row("la-liga", 3, 2),
                                               copy.Row("champions-league", 2, 1),
                                               copy.Row("copa-del-rey", 1, 1)], "FW"),
     "Uno Prueba has scored 4 goals in 6 appearances this season: 2 in La Liga, 1 in the "
     "Champions League and 1 in the Copa del Rey."),
    (lambda: copy.madrid_answer("Uno Prueba", [copy.Row("la-liga", 3, 2),
                                               copy.Row("copa-del-rey", 1, 0)], "FW"),
     "Uno Prueba has scored 2 goals in 4 appearances this season, both in La Liga."),
    (lambda: copy.madrid_answer("Dos Prueba", [copy.Row("la-liga", 4, 0),
                                               copy.Row("copa-del-rey", 1, 0)], "DF"),
     "Dos Prueba has made 5 appearances this season, 4 in La Liga and 1 in the Copa del Rey, "
     "without a goal."),
    (lambda: copy.madrid_answer("Tres Prueba", [copy.Row("la-liga", 3, 0, 0)], "GK"),
     "Tres Prueba has made 3 appearances this season, with no clean sheet."),
    (lambda: copy.madrid_answer("Tres Prueba", [copy.Row("la-liga", 1, 0, 1)], "GK"),
     "Tres Prueba has made 1 appearance this season, with 1 clean sheet."),
    (lambda: copy.madrid_answer("Cuatro Prueba", [copy.Row("la-liga", 0, 0)], "MF"),
     "Cuatro Prueba is in Real Madrid’s squad and has made no appearance this season."),
    (lambda: copy.madrid_answer("Cinco Prueba", [], "MF"),
     "Cinco Prueba is in Real Madrid’s squad; Wikipedia’s season table doesn’t list him yet."),
    (lambda: copy.madrid_answer("Seis Prueba", [copy.Row("la-liga", None, 1)], "FW"),
     "Seis Prueba is in Real Madrid’s squad; part of Wikipedia’s season table can’t be read "
     "for him."),
    (lambda: copy.other_answer("Siete Campo", "Uno FC", [copy.Listed("la-liga", 5, 2)],
                               group="FW", read=["la-liga"]),
     "Siete Campo has 5 La Liga goals for Uno FC this season, with 2 assists."),
    (lambda: copy.other_answer("Siete Campo", "Uno FC",
                               [copy.Listed("la-liga", 1, None),
                                copy.Listed("champions-league", 2, 1)],
                               group="FW", read=["la-liga", "champions-league"]),
     "Siete Campo has 1 La Liga goal and 2 Champions League goals for Uno FC this season."),
    (lambda: copy.other_answer("Ocho Campo", "Dos Kickers", [], group="MF",
                               read=["bundesliga", "champions-league"]),
     "Ocho Campo is in Dos Kickers’ squad as a midfielder; no Bundesliga or Champions League "
     "goal is listed for him this season."),
    (lambda: copy.other_answer("Nueve Campo", "Uno FC", [], group=None, read=[]),
     "Nueve Campo is in Uno FC’s squad."),
    (lambda: copy.no_squad_answer("Diez Campo"), "Diez Campo isn’t in a squad this site reads "
     "now."),
    (lambda: copy.loading_answer("Once Campo"), "Once Campo’s club and season are still "
     "loading."),
    (lambda: copy.goals_line(3, 4), "Wikipedia’s season table lists 4 goals for him; its match "
     "reports name him for 3."),
    (lambda: copy.named_line(1, ["la-liga", "copa-del-rey"]),
     "Named for 1 match in La Liga and the Copa del Rey."),
])
def test_every_answer_shape_passes_the_copy_guard(call, expected):
    said = call()
    assert said == expected
    assert scan_labels(said) == []
    # Every number in it is one the arguments hold or their sum (R8): none is invented.
    assert not NAMED_WORDS.search(said)


def test_every_fixed_line_passes_the_copy_guard():
    assert scan_labels(list(view.LINES)) == []
    for line in view.LINES:
        if line != copy.NAMED_SUBTITLE:
            assert not NAMED_WORDS.search(line), line
    assert copy.goals_line(4, 4) is None and copy.goals_line(4, None) is None


def test_the_answer_waits_while_his_club_or_his_season_is_still_loading():
    person = Person(ref=PersonRef("70990-uno-campo", "Uno Campo"), fd_id=70990, wp_title=None,
                    qid=None, born=None, nationality=None, group="FW", positions=(),
                    shirt=None, height_cm=None, birthplace=None, sources=())
    loading = view.Facts(person=person, now=NOW, today=NOW.date(), squads_unheld=2)
    assert view._answer(loading) == copy.loading_answer("Uno Campo")
    gone = view.Facts(person=person, now=NOW, today=NOW.date(), squads_unheld=0)
    assert view._answer(gone) == copy.no_squad_answer("Uno Campo")
    club = view.Team.__new__(view.Team)  # a club whose lists aren't read yet
    object.__setattr__(club, "ref", TeamRef("90990-uno-fc", 90990, "Uno FC", "Uno FC", "UFC"))
    unread = view.Facts(person=person, now=NOW, today=NOW.date(), club=club,
                        lists_wanted=["la-liga"])
    assert view._answer(unread) == copy.loading_answer("Uno Campo")
    madrid = view.Facts(person=person, now=NOW, today=NOW.date(), club=club, madrid=True)
    assert view._answer(madrid) == copy.loading_answer("Uno Campo")


# ------------------------------------------------------------------ PP-3: shirt numbers


def test_no_shirt_number_shows_for_another_clubs_player(site):
    text = page(site, STRIKER)
    hero = hero_of(text)
    assert '<span class="pl-mark" data-kind="position" aria-hidden="true">FW</span>' in hero
    assert '<span class="sr-only">, Forward</span>' in hero
    reply = data(site, "/api/season" + STRIKER)
    assert reply["player"]["shirt"] is None
    # football-data.org sends 77 for him (and 99 for a person record): neither is read.
    assert "77" not in visible_text(main_of(text)) and "77" not in json.dumps(reply)
    assert "shirtNumber" not in json.dumps(reply)
    # A Real Madrid player's number is the squad list's (9), never football-data.org's (99).
    kai = data(site, "/api/season" + KAI)
    assert kai["player"]["shirt"] == 9 and '": 99' not in json.dumps(kai)


# ------------------------------------------------------------------ PP-4: dashes


def test_a_missing_assist_or_penalty_is_a_dash_with_its_legend(site):
    text = page(site, KAI)
    season = panel_of(text, "season")
    # La Liga's list records 1 assist and 1 penalty; the Champions League's records none, and
    # the cup competitions have no list: "—", never 0, with the legend.
    liga = re.search(r'<tr data-competition="la-liga">.*?</tr>', season, re.S).group(0)
    assert '<td data-col="assists">1</td><td data-col="penalties">1</td>' in liga
    for slug in ("champions-league", "copa-del-rey", "supercopa"):
        row = re.search(rf'<tr data-competition="{slug}">.*?</tr>', season, re.S).group(0)
        assert '<td data-col="assists">—</td><td data-col="penalties">—</td>' in row, slug
    foot = re.search(r"<tfoot>.*?</tfoot>", season, re.S).group(0)
    assert '<td data-col="assists">—</td>' in foot  # a sum of a missing part is missing
    assert NONE_RECORDED in html.unescape(season)
    reply = data(site, "/api/season" + KAI)
    cl = next(r for r in reply["season"]["rows"] if r["competition"] == "champions-league")
    assert cl["assists"] is None and cl["penalties"] is None


# ------------------------------------------------------------------ PP-5: the Matches tab


def test_the_matches_tab_lists_his_named_matches_newest_first_under_its_subtitle(site):
    text = page(site, f"{KAI}?tab=matches")
    panel = html.unescape(panel_of(text, "matches"))
    assert f'<p class="pl-subtitle">{copy.NAMED_SUBTITLE}</p>' in panel
    reply = data(site, f"/api/season{KAI}?tab=matches")
    shown = reply["panel"]["matches"]
    keys = [m["match"]["key"] for m in shown]
    kickoffs = [m["match"]["kickoff_utc"] for m in shown]
    assert kickoffs == sorted(kickoffs, reverse=True) and len(keys) == 4
    assert reply["panel"]["order"] == copy.NAMED_ORDER and copy.NAMED_ORDER in panel
    # His goals in each, as Wikipedia's match reports name them (never an own goal).
    article = {m["match"]["key"]: m["goals"] for m in shown}
    assert sorted(article.values()) == [1, 1, 1, 2]
    for key, goals in article.items():
        assert f'data-goals="{goals}">Scored {goals}</span>' in panel, key
    # The rows are his club's matches with its result letter, each a link to its match.
    for key in keys:
        assert f'href="/matches/{key}"' in panel
    assert panel.count('class="ui-outcome" data-outcome="W"') == 4
    # PP-5: the four words appear on the page only inside the subtitle.
    words = NAMED_WORDS.findall(visible_text(main_of(text)))
    assert sorted(w.casefold() for w in words) == ["bench", "started"]


def test_no_tab_says_played_started_minutes_or_bench_outside_the_subtitle(site):
    for path in (KAI, f"{KAI}?tab=goals", KEEPER, STRIKER, f"{STRIKER}?tab=matches"):
        text = page(site, path)
        main = main_of(text).replace(copy.NAMED_SUBTITLE, "").replace(
            html.escape(copy.NAMED_SUBTITLE, quote=False), "")
        opened = main.replace('<details class="ui-disclosure page-about">',
                              '<details class="ui-disclosure page-about" open>')
        assert not NAMED_WORDS.search(visible_text(opened)), path
        assert scan_labels(visible_text(opened)) == [], path


def test_another_clubs_matches_tab_reads_his_list_once_on_first_opening(site):
    page(site, STRIKER)
    before = len(site.world.calls)
    reply = site.get("/api/season/players/71012-ciro-arco/panel?tab=matches")
    assert reply.status_code == 200
    asked = site.world.calls[before:]
    assert [c for c in asked if "/persons/71012/matches" in c] and len(asked) <= (
        view.CAP + view.MATCHES_EXTRA)
    assert html.unescape(copy.NAMED_SUBTITLE) in html.unescape(reply.text)
    # The world names him for none: said for the list's own scope (V1-B1-06), never "no
    # match of this season", and the scope is said under the subtitle.
    assert copy.NO_NAMED_SCOPED in html.unescape(reply.text)
    assert copy.NO_NAMED not in html.unescape(reply.text)
    assert copy.NAMED_SCOPE in html.unescape(reply.text)


def test_a_champions_league_club_from_another_league_says_its_league_is_not_listed(site):
    """V1-B1-06: a Champions League club's player whose league is not La Liga: the list holds
    his Champions League matches only, and the tab says his league's are not in it."""
    page(site, "/players/71042-ciro-duna")
    reply = site.get("/api/season/players/71042-ciro-duna/panel?tab=matches")
    assert reply.status_code == 200
    text = html.unescape(reply.text)
    assert copy.LEAGUE_NOT_LISTED in text and copy.NO_NAMED not in text
    assert 'data-goals="unknown"' not in text          # C08: no Goals column of dashes
    assert scan_labels([copy.NAMED_SCOPE, copy.NO_NAMED_SCOPED, copy.LEAGUE_NOT_LISTED]) == []


def test_a_club_outside_la_liga_and_the_champions_league_is_said_so_with_no_request(site):
    # football-data.org's list of the matches a player was named for covers La Liga and the
    # Champions League only: for a Premier League club's player it would be empty and say
    # nothing true, so the tab says what the list covers, and asks nothing.
    path = "/players/71072-ciro-glaciar"
    page(site, path)
    before = len(site.world.calls)
    text = page(site, f"{path}?tab=matches", warm=0)
    assert not [c for c in site.world.calls[before:] if "/persons/" in c]
    panel = html.unescape(panel_of(text, "matches"))
    assert copy.NAMED_OUTSIDE in panel and copy.NO_NAMED not in panel
    assert scan_labels(copy.NAMED_OUTSIDE) == []


# ------------------------------------------------------------------ PP-6: Wikidata


def test_height_and_birthplace_come_only_from_the_players_own_wikidata_item():
    world = sample()
    mediawiki = Wiki()
    with TestClient(app_for(world, mediawiki=mediawiki)) as client:
        kai = hero_of(page(client, KAI))
        assert "<dt>Height</dt><dd>183 cm</dd>" in kai
        assert "<dt>Born in</dt><dd>Villa Prueba</dd>" in kai
        reply = data(client, "/api/season" + KAI)
        assert reply["player"]["qid"] == QIDS[70017]
        assert (reply["player"]["height_cm"], reply["player"]["birthplace"]) == (
            183, "Villa Prueba")
        # His team-mate's item states neither; another's article names no item: no line.
        for path in ("/players/70016-vinicio-ala", "/players/70011-nico-enlace", STRIKER):
            hero = hero_of(page(client, path))
            assert "<dt>Height</dt>" not in hero and "<dt>Born in</dt>" not in hero, path
        # Every Wikidata request names its items by id (wbgetentities): none by a label.
        assert mediawiki.wikidata
        for url in mediawiki.wikidata:
            assert url.params.get("action") == "wbgetentities" and url.params.get("ids"), url
            assert "search" not in str(url)


# ------------------------------------------------------------------ PP-7, PP-8


def test_no_image_of_a_player_and_no_rating_anywhere(site):
    for path in (KAI, f"{KAI}?tab=goals", f"{KAI}?tab=matches", KEEPER, STRIKER):
        text = page(site, path)
        main = main_of(text)
        assert "<img" not in main and "commons" not in main.casefold(), path
        assert "crests." not in text and "style=" not in main, path
        tab = re.search(r"tab=(\w+)", path)
        reply = data(site, "/api/season" + path.split("?")[0]
                     + (f"?tab={tab.group(1)}" if tab else ""))
        assert banned_key_paths(reply, parts=BANNED_KEY_PARTS) == [], path
        assert scan_labels(reply, keys=False) == [], path
        assert "rating" not in json.dumps(reply).casefold(), path
        assert "commons" not in json.dumps(reply).casefold(), path


def test_a_cold_view_stays_within_its_cap_and_a_warm_one_makes_none():
    world = sample()
    with TestClient(app_for(world)) as client:
        reply = client.get(KAI, headers=BROWSER)
        assert reply.status_code == 200
        assert len(world.calls) <= view.CAP
        for _ in range(4):
            client.get(KAI, headers=BROWSER)
        before = len(world.calls)
        reply = client.get(KAI, headers=BROWSER)
        assert len(world.calls) == before
        assert "s-maxage=3600" in reply.headers["vercel-cdn-cache-control"]
        assert "private" not in reply.headers["cache-control"]
        panel = client.get("/api/season/players/70017-kai-delantero/panel?tab=goals")
        assert panel.status_code == 200 and panel.headers["x-robots-tag"] == "noindex"
        assert len(world.calls) == before
        # Another club's player: his squad and his lists within the cap, cold.
        start = len(world.calls)
        client.get(STRIKER, headers=BROWSER)
        assert len(world.calls) - start <= view.CAP


def test_a_player_not_found_within_the_budget_is_still_loading_never_missing():
    # football-data.org answers one request a minute here: the squad that holds him can't be
    # read, so the page says it is loading, kept briefly, never a 404 and never "in no squad".
    world = sample()
    with TestClient(app_for(world, budget=1)) as client:
        reply = client.get(STRIKER, headers=BROWSER)
        assert reply.status_code == 200
        assert "s-maxage=30" in reply.headers["vercel-cdn-cache-control"]
        said = answer_of(reply.text)
        assert said in (view.NOT_LOADED, copy.loading_answer("Ciro Arco"))
        assert "isn’t in a squad" not in html.unescape(reply.text)
        assert DEFERRED_LINE in html.unescape(reply.text)


# ------------------------------------------------------------------ the Goals tab


def test_the_goals_tab_lists_his_goals_by_match_newest_first(site):
    text = page(site, f"{KAI}?tab=goals")
    panel = html.unescape(panel_of(text, "goals"))
    reply = data(site, f"/api/season{KAI}?tab=goals")
    matches = reply["panel"]["matches"]
    days = [m["match"][-10:] for m in matches]
    assert days == sorted(days, reverse=True)
    minutes = [[g["minute"] for g in m["goals"]] for m in matches]
    assert all(row == sorted(row) for row in minutes)
    listed = sum(len(row) for row in minutes)
    table = reply["season"]["all"]["goals"]
    assert reply["panel"]["count"] == listed and reply["panel"]["season_table"] == table
    # Every goal is his, none an own goal, each penalty marked.
    goals = [g for m in matches for g in m["goals"]]
    assert all(g["scorer_key"] == "70017-kai-delantero" and not g["own_goal"] for g in goals)
    assert panel.count('<span class="pl-pen">pen.</span>') == sum(g["penalty"] for g in goals)
    assert f"{listed} goals in Wikipedia’s match reports." in panel
    # Each match card carries Real Madrid's result letter and links its match.
    assert panel.count('class="ui-outcome" data-outcome="W"') == len(matches)
    assert copy.GOALS_ORDER in panel
    # Another club's player has no Goals panel.
    assert site.get("/api/season/players/71012-ciro-arco/panel?tab=goals").status_code == 404


# ------------------------------------------------------------------ addresses


@pytest.mark.parametrize("asked, location", [
    ("/players/70017", KAI),
    ("/players/70017-KAI-delantero", KAI),
    (f"{KAI}?tab=season", KAI),
    (f"{KAI}?tab=MATCHES", f"{KAI}?tab=matches"),
    (f"{KAI}?tab=nope", KAI),
    (f"{KAI}?tab=goals&x=1", f"{KAI}?tab=goals"),
    (f"{KAI}/", KAI),
])
def test_a_player_address_has_one_spelling(site, asked, location):
    page(site, KAI)
    reply = site.get(asked, headers=BROWSER, follow_redirects=False)
    assert reply.status_code == 308, asked
    assert reply.headers["location"] == location


def test_an_unknown_player_is_the_designed_not_found(site):
    reply = site.get("/players/79999-nobody-here", headers=BROWSER)
    assert reply.status_code == 404
    text = html.unescape(reply.text)
    assert "We can’t find this player in the sources this site reads." in text
    assert site.get("/api/season/players/79999-nobody-here").status_code == 404


# ------------------------------------------------------------------ the rail, R9, G-9


def test_the_rail_holds_the_next_match_and_his_position_in_the_squad_by_shirt_number(site):
    text = page(site, KAI)
    rail = text[text.index('<aside class="season-rail"'):text.index("</aside>")]
    # The earliest match to come: Norte at home on the 28th (whichever source keys it).
    assert "<h2>Next match</h2>" in rail
    assert re.search(r'data-match="(\d+-)?real-madrid-v-norte-2026-11-28"', rail)
    numbers = [int(n) for n in re.findall(r'<span class="pl-mate-mark" aria-hidden="true">'
                                          r"(\d+)</span>", rail)]
    assert numbers == sorted(numbers) and 9 not in numbers and numbers
    assert copy.SQUAD_ORDER_MADRID in html.unescape(rail)
    assert 'href="/teams/86-real-madrid?tab=squad"' in rail


def test_his_age_is_worked_out_on_todays_date_in_madrid():
    # 23:30 UTC on the 27th is 00:30 on the 28th in Madrid: a player born on 28 November has
    # had his birthday there, though not yet by the UTC date.
    late = datetime(2026, 11, 27, 23, 30, tzinfo=UTC)
    world = sample()
    squad = world.squads[v4.A_FC.id]
    world.squads[v4.A_FC.id] = tuple(replace(p, born="1998-11-28") if p.fd_id == 71012 else p
                                     for p in squad)
    with TestClient(app_for(world, now=late)) as client:
        hero = hero_of(page(client, STRIKER))
        assert "<dt>Age</dt><dd>28 (28 November 1998)</dd>" in hero
        reply = data(client, "/api/season" + STRIKER)
        assert reply["player"]["age"] == 28 and reply["player"]["born"] == "1998-11-28"
        assert date(2026, 11, 27) < date(2026, 11, 28)


def test_without_football_data_a_madrid_player_reads_from_wikipedia_alone():
    with TestClient(app_for(None)) as client:
        reply = client.get("/players/kai-delantero", headers=BROWSER)
        assert reply.status_code == 200
        text = reply.text
        assert "<h1>Kai Delantero</h1>" in text
        said = answer_of(text)
        assert said.startswith("Kai Delantero has scored 8 goals in 5 appearances this season")
        assert FD_ATTRIBUTION not in text
        assert html.unescape(view.ABOUT_NO_FD) in html.unescape(text)
        assert scan_labels(visible_text(main_of(text))) == []
        # Another club's player isn't in the sources this app reads.
        # A football-data.org key with the source off can't be read right now (V1-R-20, V2).
    assert client.get(STRIKER, headers=BROWSER).status_code == 503


def test_football_datas_credit_is_in_the_footer_where_its_data_shows(site):
    text = page(site, KAI)
    footer = text[text.rindex("</main>"):]
    assert FD_ATTRIBUTION in footer and text.count(FD_ATTRIBUTION) == 1
    reply = data(site, "/api/season" + KAI)
    assert "football_data_org" in reply["credits"] and "wikipedia" in reply["credits"]


def test_a_scorers_list_not_read_is_not_said_to_record_none():
    """R8 (V1-R-09): the Champions League scorers list not read (it fails here), so Real
    Madrid's keeper's assists there are "not read yet", not "none recorded"; La Liga's list is
    read without him, which is "none recorded"."""
    world = sample()
    world.fail["/competitions/CL/scorers"] = "throttled"
    with TestClient(app_for(world)) as client:
        reply = data(client, "/api/season/players/70001-inaki-portero")
        text = html.unescape(page(client, KEEPER))
    found = next(v for k, v in _walk(reply) if k == "lists_unread")
    assert "champions-league" in found and "la-liga" not in found
    assert copy.lists_unread(["Champions League"]) in text
    assert NONE_RECORDED in text      # La Liga's list read, he is not on it
    assert scan_labels([copy.lists_unread(["Champions League", "La Liga"])]) == []


def _walk(node, key=None):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k, v
            yield from _walk(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v, key)


def test_each_bar_is_scaled_to_the_most_in_its_column_and_says_so():
    """C07: appearances and goals each on their own scale, said in words."""
    rows = [{"competition": "la-liga", "appearances": 2, "goals": 1},
            {"competition": "copa-del-rey", "appearances": 1, "goals": 0}]
    drawn = view._bars(rows)
    apps = re.findall(r'class="pl-bar-apps"[^>]*width="([\d.]+)%"', drawn)
    goals = re.findall(r'class="pl-bar-goals"[^>]*width="([\d.]+)%"', drawn)
    assert apps == ["100.0", "50.0"] and goals == ["100.0"]
    assert copy.BARS_SCALE in drawn and scan_labels([copy.BARS_SCALE]) == []


@pytest.mark.parametrize("kind", ["throttled", "unavailable"])
def test_football_data_failing_cold_falls_back_to_the_free_sources(kind):
    """PLAN 3.5, V1-A2-03: football-data.org answers 429 (or 5xx) on every path, nothing
    held: the front door, Real Madrid's page and a Real Madrid player's page answer 200 from
    the free sources and Wikipedia, say so, and are served degraded."""
    world = sample()
    if kind == "unavailable":
        v4.ERRORS.setdefault("unavailable", (503, "Service unavailable."))
    world.fail["/"] = kind
    with TestClient(app_for(world)) as client:
        for path in ("/", "/teams/86-real-madrid", KEEPER):
            reply = client.get(path, headers=BROWSER, follow_redirects=False)
            if reply.status_code == 307:
                # The key's form follows the source's state: a hop no one keeps (V1-A2-02).
                assert reply.headers["cache-control"] == "no-store"
                assert "vercel-cdn-cache-control" not in reply.headers
                reply = client.get(reply.headers["location"], headers=BROWSER,
                                   follow_redirects=False)
            assert reply.status_code == 200, (path, reply.status_code, reply.text[:200])
            assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=30,"), path
            assert "stale-while-revalidate" not in reply.headers["vercel-cdn-cache-control"]
        text = html.unescape(client.get("/teams/86-real-madrid", headers=BROWSER).text)
        assert "football-data.org can’t be reached right now" in text
        keeper = html.unescape(client.get(KEEPER, headers=BROWSER, follow_redirects=True).text)
        assert "Inaki Portero" in keeper or "Iñaki Portero" in keeper


def test_a_hop_between_a_football_data_key_and_a_slug_is_never_kept(site):
    """V1-A2-02: the key's form follows whether football-data.org answers, so the hop between
    a slug and an FD key is a 307 nothing keeps (no max-age, no CDN lifetime); a spelling fix
    of the same key stays a 308."""
    page(site, KEEPER)
    hop = site.get("/players/inaki-portero", headers=BROWSER, follow_redirects=False)
    assert hop.status_code == 307 and hop.headers["location"] == KEEPER
    assert hop.headers["cache-control"] == "no-store"
    assert "vercel-cdn-cache-control" not in hop.headers and "max-age" not in str(hop.headers)
    spelled = site.get("/players/70001-Inaki-Portero", headers=BROWSER, follow_redirects=False)
    assert spelled.status_code == 308
    with TestClient(app_for(None)) as keyless:
        back = keyless.get(KEEPER, headers=BROWSER, follow_redirects=False)
        assert back.status_code in (307, 503)
        if back.status_code == 307:
            assert back.headers["cache-control"] == "no-store"


# ------------------------------------------------------------------ X-06: Goals rows


def _x06_match(key: str, fd_id: int | None, home: TeamRef, away: TeamRef, *, matchday: int,
               kickoff: str, competition: str = "la-liga"):
    from galactico.match_centre.season.model import Match, Side
    return Match(key=key, fd_id=fd_id, legacy_keys=(), competition=competition,
                 season="2026/27", stage="REGULAR_SEASON", matchday=matchday, group=None,
                 kickoff_utc=kickoff, kickoff_confirmed=True, status="FINISHED", home=home,
                 away=away, result=Side(3, 1), half_time=Side(1, 0), duration="REGULAR",
                 winner="HOME_TEAM", referee=None, ground=None, attendance=None,
                 report_url=None, source_updated=None, sources=())


def test_a_goals_row_takes_the_match_from_football_data_where_joined():
    """X-06 (real-06): a Goals row of a box the crosswalk joined to football-data.org's match
    (same key) takes the competition, the matchday, the opponent's name and plate from that
    match; Wikipedia's box gives only his goals and their minutes. An unjoined box keeps
    Wikipedia's words."""
    from types import SimpleNamespace

    from galactico.match_centre.season import markup as ui
    from galactico.match_centre.season.model import GoalEvent
    madrid = TeamRef(key="86-real-madrid", fd_id=86, name="Real Madrid CF", short="Real Madrid",
                     plate="RMA")
    wp_inter = TeamRef(key="inter-milan", fd_id=None, name="Inter Milan", short="Inter Milan",
                       plate="IM")
    fd_inter = TeamRef(key="108-inter", fd_id=108, name="FC Internazionale Milano",
                       short="Inter", plate="INT")
    wp_cup = TeamRef(key="atletico-prueba", fd_id=None, name="Atlético Prueba",
                     short="Atlético Prueba", plate="AP")
    key = "551234-real-madrid-v-inter-2026-11-24"
    box = _x06_match(key, 551234, madrid, wp_inter, matchday=15,
                     kickoff="2026-11-24T20:00:00Z")
    fd = _x06_match(key, 551234, madrid, fd_inter, matchday=23,
                    kickoff="2026-11-24T20:00:00Z")
    cup = _x06_match("atletico-prueba-v-real-madrid-2026-10-28", None, wp_cup, madrid,
                     matchday=None, kickoff="2026-10-28T19:00:00Z", competition="copa-del-rey")
    kai = PersonRef(key="70017-kai-delantero", name="Kai Delantero")

    def goal(match, side, minute):
        return GoalEvent(match=match.key, side=side, minute=minute, added=None,
                         scorer=kai.name, scorer_key=kai.key, penalty=False, own_goal=False,
                         running=None, sources=())

    person = Person(ref=kai, fd_id=70017, wp_title=None, qid=None, born=None, nationality=None,
                    group="FW", positions=(), shirt=9, height_cm=None, birthplace=None,
                    sources=())
    facts = view.Facts(person=person, now=NOW, today=date(2026, 11, 27), fd=True)
    facts.madrid = True
    facts.club = SimpleNamespace(ref=madrid)
    facts.mine = SimpleNamespace(article=SimpleNamespace(
        goals=(goal(box, "home", 12), goal(box, "home", 70), goal(cup, "away", 30)),
        matches=(box, cup), lines=()))
    facts.goal_matches = {box.key: box, cup.key: cup}
    facts.schedule = {box.key: fd, cup.key: cup}
    markup, payload = view._goals_panel(facts, ui.EVERY_LINK)
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())
    joined = markup[markup.index(f'data-match="{key}"'):]
    joined = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", joined[:joined.index("</ul>")]))
                      .split())
    assert "La Liga · Matchday 23" in joined and "INT v Inter" in joined
    assert "Matchday 15" not in text and "Inter Milan" not in text and ">IM<" not in markup
    assert "12’" in joined and "70’" in joined
    # The unjoined cup tie keeps the article's words.
    assert "Copa del Rey" in text and "AP v Atlético Prueba" in text
    assert [m["match"] for m in payload["matches"]] == [key, cup.key]
