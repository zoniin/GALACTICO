"""Following (PLAN P3-B, PR 6.8) and Real Madrid's matchday squad on the Match page (PR 6.2
section 2, P-D7): ``season/views/following.py`` and its copy, and the squad's part of
``season/views/match.py``.

Each test targets one way the page could mislead, leak, overspend or break:

- a reader's list on the server: a cookie, HTML that differs between two readers, a panel
  asked with ids out of order or past 30 of a kind (FL-2, FL-5);
- the default list not in the HTML, so a reader with no script sees nothing (FL-1);
- a shared list that changes something before "Follow all on this device" (FL-4);
- a cold view over its cap of three football-data.org requests (FL-6);
- an order the page does not print, a sentence that fails the copy guard (R3), a player's
  season line that is not his source's sum, appearances for another club's player (B1, R8),
  a "last result" read from a row dated after today (R9);
- a matchday squad shown where one of its checks fails, ordered other than by position and
  shirt, "Not named" open on arrival, or a word about injury, suspension or a player being out
  (MP-7); a squad read that spends a request of the Match page's cap.

football-data.org is ``season_v4``'s invented world behind ``httpx.MockTransport``; Wikipedia
is ``season_wiki``'s invented season article, squad list, infoboxes and revisions. Nothing
reads a recorded reply or the network.
"""

from __future__ import annotations

import asyncio
import html
import re
from dataclasses import replace
from datetime import UTC, date, datetime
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
from galactico.match_centre.season import derive
from galactico.match_centre.season.budget import DEFERRED_LINE, Budget
from galactico.match_centre.season.catalog import NO_NAMED, PASSED_GATES
from galactico.match_centre.season.football_data import FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.model import Appearance, Match, Side, TeamRef
from galactico.match_centre.season.revisions import Revisions
from galactico.match_centre.season.views import following as view
from galactico.match_centre.season.views import following_copy as copy
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata

ROOT = Path(__file__).resolve().parents[1]
BROWSER = {"accept": "text/html,application/xhtml+xml"}
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
"""Friday 27 November 2026, 19:00 in Madrid: the sample world's today."""
TODAY = date(2026, 11, 27)
PANEL = "/api/season/following/panel"
HOME_WIN = "100001-real-madrid-v-a-fc-2026-08-22"
AWAY_WIN = "100003-ribera-v-real-madrid-2026-08-29"
CL_AWAY = "200003-test-roma-v-real-madrid-2026-11-24"
CUP = "atletico-prueba-v-real-madrid-2026-10-28"
TIMED = "100008-real-madrid-v-norte-2026-11-28"
SAVED_PAUSED = "200004-test-porto-v-test-roma-2026-11-27"
SAVED_PREMIER = "300002-test-albion-v-test-city-2026-11-26"
SPLIT_BORN = "2000-06-16"
"""A birth date of his own for the invented Rúben Banda, on both sides, so that the Banda pair
(one birth date and one folded surname in ``season_v4``) joins and every check can pass."""
BANNED_WORDS = re.compile(r"\b(injur\w*|suspen\w*|out)\b", re.I)


# ------------------------------------------------------------------ invented sources


def squad_of(split: bool) -> tuple[v4.Player, ...]:
    return tuple(replace(p, born=SPLIT_BORN) if split and p.fd_id == 70014 else p
                 for p in v4.SQUAD)


HISTORY = wiki.sample_history()


def wikipedia(squad: tuple[v4.Player, ...]) -> httpx.MockTransport:
    """MediaWiki for the season article, its revisions and the squad's infoboxes (birth
    dates from ``squad``), and Wikidata answering nothing."""
    def player(title: str) -> v4.Player | None:
        return next((p for p in squad if p.wp_title and p.wp_title.replace("_", " ") == title),
                    None)

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if request.url.host == "www.wikidata.org":
            return httpx.Response(200, json=wiki.entities_claims({}))
        if params.get("action") == "parse":
            return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                             wiki.squad_html()))
        if params.get("prop") == "pageprops":
            return httpx.Response(200, json=wiki.pageprops_reply(
                dict.fromkeys(params["titles"].split("|"))))
        if params.get("rvprop") == "ids|timestamp":
            floor = params.get("rvend") or ""
            return httpx.Response(200, json=wiki.revision_list(
                [(r, t) for r, t, _ in HISTORY if t >= floor]))
        if params.get("rvprop") == "ids|timestamp|content":
            wanted = {int(x) for x in params["revids"].split("|")}
            return httpx.Response(200, json=wiki.revision_contents(
                [r for r in HISTORY if r[0] in wanted]))
        if params.get("rvprop") in ("timestamp|ids", "ids"):
            return httpx.Response(200, json=wiki.revision_stamp(1000020,
                                                                "2026-11-25T22:52:44Z"))
        if params.get("rvprop") == "content":
            found = {}
            for title in params["titles"].split("|"):
                who = player(title)
                found[title] = None if who is None else wiki.infobox(
                    name=who.wp_name, position="[[Forward (association football)|Forward]]",
                    born=tuple(int(x) for x in who.born.split("-")))
            return httpx.Response(200, json=wiki.articles_reply(found))
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def world_for(*, split: bool = False) -> v4.World:
    world = v4.sample_world()
    world.available = 1000
    if split:
        world.squads[v4.MADRID.id] = squad_of(True)
    return world


def app_for(world: v4.World | None, *, split: bool = False, revisions: bool = True):
    """The hosted app on ``world`` (``None``: no key), the invented Wikipedia, the free feeds
    answering empty, at the world's clock."""
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=lambda: NOW,
                                recheck=0, budget=Budget(per_minute=1000, reserve=0))
    app = create_centre("Test", football=football)
    transport = wikipedia(squad_of(split))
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


@pytest.fixture
def site():
    world = world_for()
    with TestClient(app_for(world)) as client:
        client.world = world
        yield client


@pytest.fixture
def split():
    """The world where the Banda pair joins: every check of the matchday squad can pass."""
    world = world_for(split=True)
    with TestClient(app_for(world, split=True)) as client:
        client.world = world
        yield client


def get(client: TestClient, path: str, *, warm: int = 3, status: int = 200) -> httpx.Response:
    """``path`` once the views before it have filled the caches (a cold view is partial by
    design, PLAN 3.6)."""
    for _ in range(warm):
        client.get(path, headers=BROWSER, follow_redirects=False)
    reply = client.get(path, headers=BROWSER, follow_redirects=False)
    assert reply.status_code == status, (path, reply.status_code, reply.text[:300])
    return reply


def main_of(page: str) -> str:
    return page[page.index('<main id="main"'):page.index("</main>")]


def answer_of(page: str) -> str:
    return html.unescape(re.search(r'<p class="page-answer">(.*?)</p>', page, re.S).group(1))


def clubs_of(markup: str) -> list[str]:
    return re.findall(r'<li class="fl-club" data-club="([^"]+)"', markup)


def players_of(markup: str) -> list[str]:
    return [html.unescape(n) for n in re.findall(
        r'class="fl-player-name"[^>]*>([^<]+)<', markup)]


def run(coroutine):
    return asyncio.run(coroutine)


def hold(client: TestClient) -> None:
    """What the warm run keeps (PLAN 3.4): Real Madrid's competitions' seasons and squads,
    then each Real Madrid player's list of matches he was named for."""
    catalog = client.app.state.catalog

    async def read() -> None:
        for slug in ("la-liga", "champions-league"):
            await catalog.season_matches(slug)
        await catalog.teams("la-liga")
        await catalog.scorers("la-liga")
        facts = (await catalog.madrid()).value
        for person in facts.people:
            if person.fd_id is not None:
                await catalog.named(person.ref.key)

    run(read())


def squad_inputs(client: TestClient, key: str):
    catalog = client.app.state.catalog

    async def read():
        facts = (await catalog.madrid()).value
        match = (await catalog.match(key)).value
        lists = await view.read_named(catalog, facts, match)
        return facts, match, lists

    return run(read())


def fd_calls(world: v4.World) -> list[str]:
    return [c for c in world.calls if c.startswith("/v4/")]


# ------------------------------------------------------------------ FL-1: the default list


def test_with_no_stored_list_the_html_holds_real_madrids_card(site):
    """FL-1: the HTML (what a reader with script off sees) is the default list: Real
    Madrid's card, its next match, its last result and its place, and the answer about
    them (PR 6.8's first shape)."""
    page = get(site, "/following").text
    main = main_of(page)
    assert main.count("<h1") == 1 and "<h1>Following</h1>" in main
    assert answer_of(page) == ("You follow Real Madrid; they play Norte at home in La Liga "
                               "on Saturday 28 November.")
    assert clubs_of(main) == ["86-real-madrid"]
    card = main[main.index('class="fl-club"'):main.index("</li>", main.index('data-kind="last"'))]
    assert f'data-match="{TIMED}"' in card
    assert 'data-kind="next"' in card and 'data-kind="last"' in card
    assert f'data-match="{CL_AWAY}"' in card
    assert "1st in La Liga" in visible_text(card)
    # The board says which list it holds, so the script asks for no other while it matches.
    assert 'data-fl-query="teams=86"' in main
    # Everything a reader needs is in the HTML: the script only fetches a different list.
    assert 'data-following-panel="/api/season/following/panel"' in main
    assert '<details class="ui-disclosure fl-manage"' in main
    assert copy.ORDER_LINE in html.unescape(main) and copy.PRIVACY_LINE in html.unescape(main)


def test_the_page_answers_with_the_team_pages_lifetimes_and_no_cookie(site):
    """FL-5: no cookie, and the HTML is the same for every reader (two requests, diffed);
    the page takes the Team page's lifetime, the panel ``following_data``'s."""
    first = get(site, "/following")
    second = site.get("/following", headers=BROWSER)
    assert first.text == second.text
    for reply in (first, second):
        assert "set-cookie" not in reply.headers
        assert reply.headers["cache-control"] == "max-age=0"
        assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=900,")
    panel = get(site, f"{PANEL}?teams=86&players=70017")
    assert "set-cookie" not in panel.headers
    assert panel.headers["x-robots-tag"] == "noindex"
    assert panel.headers["vercel-cdn-cache-control"].startswith("s-maxage=120,")
    assert "<html" not in panel.text and panel.text.startswith('<div class="fl-board"')
    # Two readers asking for the same list get the same board.
    assert site.get(f"{PANEL}?teams=86&players=70017").text == panel.text
    # A list with a match in play is polled, on the in-play lifetime.
    live = get(site, f"{PANEL}?teams=90001")
    assert live.headers["vercel-cdn-cache-control"].startswith("s-maxage=60,")
    assert "data-live" in live.text and 'data-poll="/api/season/following/panel?teams=90001"' \
        in live.text


# ------------------------------------------------------------------ FL-2: a reader's list


def test_the_panel_reads_ids_in_one_order_and_30_of_a_kind_at_most():
    """FL-2: each kind's ids are read whole and positive, each once, in numeric order, 30 at
    most; a saved match is a season key or an old board id, never an id alone."""
    teams = ",".join(str(n) for n in [90021, 86, 86, 0, -4] + list(range(91000, 91040)))
    asked = view.parse_panel({"teams": teams, "players": "70017,abc,70001",
                              "matches": f"{HOME_WIN},123456,{AWAY_WIN},not a key"})
    assert len(asked.teams) == 30
    assert list(asked.teams) == sorted(asked.teams) and asked.teams[0] == 86
    assert asked.players == (70001, 70017)
    assert asked.matches == (HOME_WIN, AWAY_WIN)
    assert asked.custom and not asked.shared
    assert view.parse_panel({}).empty


def test_a_readers_list_comes_from_the_panel_in_the_printed_order(site):
    """FL-2 and the order line: Real Madrid first while followed, then clubs A to Z; players
    A to Z; saved matches by kick-off. The answer counts what the list holds."""
    hold(site)
    query = (f"teams=86,90001,90011,90021&players=70001,70011,70017,71012"
             f"&matches={SAVED_PAUSED},{SAVED_PREMIER}")
    board = get(site, f"{PANEL}?{query}").text
    assert clubs_of(board) == ["86-real-madrid", "90001-a-fc", "90021-test-albion",
                               "90011-test-roma"]
    assert players_of(board) == ["Ciro Arco", "Iñaki Portero", "Kai Delantero",
                                 "Nico Enlace"]
    saved = board[board.index('class="season-card fl-saved"'):]
    assert saved.index(SAVED_PREMIER) < saved.index(SAVED_PAUSED)
    said = html.unescape(re.search(r"<template data-fl-answer>(.*?)</template>", board).group(1))
    assert said.startswith("You follow 4 clubs, 4 players and 2 matches; in play now: ")
    assert copy.ORDER_LINE in html.unescape(board)
    assert f'data-fl-query="{html.escape(query)}"' in board


def test_a_players_season_line_is_his_sources_sum(site):
    """R8 and B1: a Real Madrid player's line adds up Wikipedia's season table, every
    competition; another club's player has his goals from the scorers list and no
    appearances."""
    hold(site)
    board = get(site, f"{PANEL}?players=70017,71012").text
    facts = run(site.app.state.catalog.madrid()).value
    kai = [line for line in facts.article.lines if line.person.key == "70017-kai-delantero"]
    apps, goals = sum(x.appearances for x in kai), sum(x.goals for x in kai)
    rows = re.findall(r'<li class="fl-player">(.*?)</li>', board)
    lines = {players_of(r)[0]: visible_text(r) for r in rows}
    assert f"{goals} goals in {apps} appearances, all competitions" in lines["Kai Delantero"]
    striker = lines["Ciro Arco"]
    assert "3 La Liga goals" in striker and "appearance" not in striker
    assert "Number 9" in lines["Kai Delantero"]


def test_a_list_with_nothing_followed_says_so_and_offers_a_way_in(site):
    """PR 6.8's empty state: one line, a search form, "Follow Real Madrid" (script only), and
    no suggested club."""
    board = get(site, f"{PANEL}?teams=").text
    said = html.unescape(re.search(r"<template data-fl-answer>(.*?)</template>", board).group(1))
    assert said == copy.NOTHING
    assert copy.EMPTY in html.unescape(board)
    assert '<form class="fl-search" action="/search" method="get" role="search">' in board
    assert "data-fl-follow-madrid hidden" in board
    assert 'class="fl-club"' not in board


def test_a_list_without_real_madrid_shows_no_card_of_theirs(site):
    """FL-3 (server side): unfollowed, Real Madrid are nowhere in the board."""
    board = get(site, f"{PANEL}?teams=90001").text
    assert clubs_of(board) == ["90001-a-fc"]
    said = html.unescape(re.search(r"<template data-fl-answer>(.*?)</template>", board).group(1))
    assert said.startswith("You follow A FC; ")


# ------------------------------------------------------------------ FL-4: a shared list


def test_a_shared_list_is_read_only_and_canonical(site):
    """FL-4: ``/following?team=…&player=…`` is spelled one way (308 otherwise), headed "A
    shared list", carries no follow star and no Manage, and its one action, "Follow all on
    this device", needs the script."""
    moved = site.get("/following?player=70017&team=90001,86,86", follow_redirects=False)
    assert moved.status_code == 308
    assert moved.headers["location"] == "/following?team=86,90001&player=70017"
    assert site.get("/following?team=abc", follow_redirects=False).headers["location"] == \
        "/following"
    page = get(site, "/following?team=86,90001&player=70017").text
    main = main_of(page)
    assert "<h1>A shared list</h1>" in main
    assert answer_of(page).startswith("This list holds 2 clubs and 1 player")
    assert "data-follow=" not in main
    assert 'class="ui-disclosure fl-manage"' not in main
    assert ('data-fl-follow-all data-teams="86,90001" data-players="70017" hidden' in main)
    assert copy.SHARED_LINE in html.unescape(main)
    assert re.search(r'<link rel="canonical" href="[^"]*/following\?team=86,90001&amp;'
                     r'player=70017">', page)
    assert view.share_path(view.Asked(teams=(90001, 86), players=(71012, 70017))) == \
        "/following?team=86,90001&player=70017,71012"


# ------------------------------------------------------------------ FL-6: the cap


def test_a_cold_view_makes_three_requests_at_most(site):
    """FL-6: a cold view of a long list spends three football-data.org requests at most and
    says it is partial; the views after it fill the rest."""
    query = "teams=86,90001,90002,90003,90011,90021&players=70017"
    cold = site.get(f"{PANEL}?{query}")
    assert cold.status_code == 200
    assert len(fd_calls(site.world)) <= view.CAP
    assert "data-partial" in cold.text
    assert DEFERRED_LINE.rstrip(".") in html.unescape(cold.text)
    assert copy.unread_clubs(2) in html.unescape(cold.text)
    for _ in range(8):
        before = len(fd_calls(site.world))
        site.get(f"{PANEL}?{query}")
        assert len(fd_calls(site.world)) - before <= view.CAP
    assert len(clubs_of(site.get(f"{PANEL}?{query}").text)) == 6


def test_the_default_page_cold_makes_three_requests_at_most(site):
    reply = site.get("/following", headers=BROWSER)
    assert reply.status_code == 200
    assert len(fd_calls(site.world)) <= view.CAP


# ------------------------------------------------------------------ R9: no result from later


def test_a_row_dated_after_today_is_not_a_last_result():
    """R9 poisoning: a finished row dated tomorrow changes neither the card's last result
    nor its form."""
    madrid = TeamRef("86-real-madrid", 86, "Real Madrid CF", "Real Madrid", "RMA")
    norte = TeamRef("90002-norte", 90002, "Norte CF", "Norte", "NOR")

    def played(key: str, kickoff: str, home: int, away: int) -> Match:
        return Match(key=key, fd_id=None, legacy_keys=(), competition="la-liga",
                     season="2026/27", stage=None, matchday=1, group=None,
                     kickoff_utc=kickoff, kickoff_confirmed=True, status="FINISHED",
                     home=madrid, away=norte, result=Side(home, away),
                     half_time=Side(None, None), duration="REGULAR", winner=None,
                     referee=None, ground=None, attendance=None, report_url=None,
                     source_updated=None, sources=())

    earlier = played("1-real-madrid-v-norte-2026-11-20", "2026-11-20T20:00:00Z", 2, 0)
    poison = played("2-real-madrid-v-norte-2026-11-28", "2026-11-28T20:00:00Z", 0, 5)
    card = view.ClubCard(ref=madrid, matches=[earlier], read=True)
    poisoned = view.ClubCard(ref=madrid, matches=[earlier, poison], read=True)
    assert card.last(TODAY) is earlier and poisoned.last(TODAY) is earlier
    before = derive.form(madrid, [earlier], date(2026, 11, 28))
    after = derive.form(madrid, [earlier, poison], date(2026, 11, 28))
    assert before.outcomes == after.outcomes == ("W",)


# ------------------------------------------------------------------ R3: the copy


def test_every_sentence_shape_passes_the_copy_guard():
    """R3: every fixed line and every sentence shape the module writes."""
    madrid = TeamRef("86-real-madrid", 86, "Real Madrid CF", "Real Madrid", "RMA")
    norte = TeamRef("90002-norte", 90002, "Norte CF", "Norte", "NOR")
    match = Match(key=TIMED, fd_id=100008, legacy_keys=(), competition="la-liga",
                  season="2026/27", stage=None, matchday=4, group=None,
                  kickoff_utc="2026-11-28T20:00:00Z", kickoff_confirmed=True, status="TIMED",
                  home=madrid, away=norte, result=Side(None, None), half_time=Side(None, None),
                  duration=None, winner=None, referee=None, ground=None, attendance=None,
                  report_url=None, source_updated=None, sources=())
    live = replace(match, status="IN_PLAY", result=Side(1, 0))
    same = lambda a, b: a.key == b.key  # noqa: E731
    shapes = [
        copy.answer([madrid], club_count=1, players=0, matches=0, today=TODAY, same=same,
                    next_up=(madrid, match), live=None),
        copy.answer([madrid], club_count=3, players=2, matches=1, today=TODAY, same=same,
                    next_up=(madrid, match), live=None),
        copy.answer([madrid], club_count=1, players=0, matches=0, today=TODAY, same=same,
                    next_up=None, live=(live, "20:41")),
        copy.answer([madrid], club_count=1, players=0, matches=0, today=TODAY, same=same,
                    next_up=None, live=None),
        copy.answer([], club_count=0, players=0, matches=2, today=TODAY, same=same,
                    next_up=(None, match), live=None),
        copy.answer([madrid], club_count=2, players=1, matches=0, today=TODAY, same=same,
                    next_up=(madrid, match), live=None, shared=True),
        copy.answer([], club_count=0, players=0, matches=0, today=TODAY, same=same,
                    next_up=None, live=None),
        copy.madrid_season(4, 3), copy.madrid_season(4, 0), copy.madrid_season(0, 0),
        copy.scorer_season("la-liga", 3), copy.scorer_season("la-liga", None),
        copy.unread_clubs(1), copy.unread_clubs(2), copy.unknown_clubs(1),
        copy.unread_players(2), copy.unread_matches(1), copy.unjoined_line(["Rui Banda"]),
        copy.unjoined_line(["Rui Banda", "Rúben Banda"]), copy.check_failed(4),
        copy.named_count(20), copy.not_named_label(3), copy.scored(1), copy.scored(2),
        *copy.places_words([]),
    ]
    assert shapes[0] == ("You follow Real Madrid; they play Norte at home in La Liga on "
                         "Saturday 28 November.")
    assert shapes[1] == ("You follow 3 clubs, 2 players and 1 match; next up, Real Madrid "
                         "play Norte at home on Saturday 28 November.")
    for line in [*view.LINES, *shapes]:
        assert scan_labels(line) == [], line
    for line in (copy.SQUAD_TITLE, copy.SQUAD_SUBTITLE, copy.NOT_NAMED, copy.SQUAD_WITHHELD,
                 copy.SQUAD_UNCONFIRMED, copy.SQUAD_ORDER, *copy.CHECKS.values()):
        assert not BANNED_WORDS.search(line), line


def test_the_pages_visible_text_passes_the_copy_guard(site, split):
    hold(site)
    hold(split)
    texts = [
        visible_text(main_of(get(site, "/following").text)),
        visible_text(get(site, f"{PANEL}?teams=86,90001,90021&players=70017,71012"
                               f"&matches={SAVED_PREMIER}").text),
        visible_text(get(site, f"{PANEL}?teams=").text),
        visible_text(main_of(get(site, "/following?team=86,90001&player=70017").text)),
        visible_text(main_of(get(split, f"/matches/{HOME_WIN}").text)),
        visible_text(main_of(get(site, f"/matches/{HOME_WIN}").text)),
    ]
    for text in texts:
        assert scan_labels(text) == [], text[:200]


def test_the_script_never_sorts_or_touches_storage_itself():
    """R10: following.js inserts the server's board; the kit keeps the list, in try/catch."""
    code = (ROOT / "web" / "season" / "following.js").read_text(encoding="utf-8")
    assert ".sort(" not in code and "innerHTML" not in code
    assert "localStorage" not in code and "document.cookie" not in code
    kit = (ROOT / "web" / "season" / "kit.js").read_text(encoding="utf-8")
    store = kit[kit.index("function store(key, value)"):]
    store = store[:store.index("\n  }\n") + 4]
    assert "try {" in store and "catch (error)" in store
    assert kit.count("window.localStorage") == store.count("window.localStorage")
    assert ".sort(" not in kit


# ------------------------------------------------------------------ the matchday squad


def squad_section(page: str) -> str:
    start = page.index('id="mp-squad"')
    return page[start:page.index("</section>", start)]


def withheld_line(page: str) -> str:
    """C01: a withheld squad is one muted line in Summary, no card."""
    found = re.search(r'<p class="mp-caption mp-squad-withheld">([^<]*)</p>', page)
    assert found, "no withheld line"
    return html.unescape(found.group(1))


def about_text(page: str) -> str:
    start = page.index('class="ui-disclosure page-about"')
    return html.unescape(page[start:page.index("</details>", start)])


def test_the_matchday_squad_shows_where_every_check_holds(split):
    """PR 6.2 section 2 and MP-7: by position, then shirt number; the subtitle; "Not named"
    closed on arrival; the count is the list's; no word about injury, suspension or a
    player being out."""
    hold(split)
    page = get(split, f"/matches/{HOME_WIN}").text
    section = squad_section(page)
    facts, match, lists = squad_inputs(split, HOME_WIN)
    named = sorted(p.ref.name for p in facts.people
                   if p.fd_id in lists and match.fd_id in lists[p.fd_id].matches)
    assert re.findall(r'data-group="([A-Za-z]+)"', section) == ["GK", "DF", "MF", "FW"]
    for block in re.findall(r'<div class="mp-squad-group".*?</ul></div>', section):
        shirts = [int(n) for n in re.findall(r'<span class="mp-shirt" aria-hidden="true">'
                                             r"(\d+)</span>", block)]
        assert shirts == sorted(shirts)
    listed = re.findall(r'class="mp-player-name"[^>]*>([^<]+)<',
                        section[:section.index('class="ui-disclosure mp-not-named"')])
    assert sorted(html.unescape(n) for n in listed) == named and len(named) == 20
    assert copy.named_count(20) in section
    assert html.escape(copy.SQUAD_SUBTITLE, quote=False) in section or \
        copy.SQUAD_SUBTITLE in html.unescape(section)
    assert '<details class="ui-disclosure mp-not-named"><summary>Not named (2)</summary>' in \
        section
    assert not BANNED_WORDS.search(visible_text(section))
    # Summary's order: the goals, then the squad; who appeared is ticked inside the sheet,
    # so the separate "Appeared for Real Madrid" list is not repeated (C01).
    assert page.index('id="mp-goals"') < page.index('id="mp-squad"')
    assert 'id="mp-appeared"' not in page
    ticked = re.findall(r'<li class="mp-player" data-appeared="true">.*?</li>', section)
    assert ticked and all('<span class="ms-tick" aria-hidden="true"></span>' in row
                          and '<span class="sr-only">, appeared</span>' in row
                          for row in ticked)
    not_named = section[section.index('class="ui-disclosure mp-not-named"'):]
    assert 'data-appeared' not in not_named
    assert "mp-squad-ticked" in section and "revision of" in section
    # Each Real Madrid scorer carries his goals: Kai Delantero two, Vinício Ala one.
    assert section.count('class="mp-squad-goals"') == 2
    assert "scored twice" in section and "scored once" in section


def test_the_squad_json_is_the_pages_and_its_keys_are_safe(split):
    hold(split)
    get(split, f"/api/season/matches/{HOME_WIN}")
    body = split.get(f"/api/season/matches/{HOME_WIN}").json()
    squad = body["matchday_squad"]
    assert squad["shown"] is True and squad["line"] is None
    assert [c["held"] for c in squad["checks"]] == [True] * 5
    assert len(squad["named"]) == 20 and len(squad["not_named"]) == 2
    assert {g["player"]: g["goals"] for g in squad["goals"]} == {70017: 2, 70016: 1}
    assert banned_key_paths(body, parts=BANNED_KEY_PARTS) == []


def test_the_squad_is_withheld_where_a_check_fails_on_the_sources(site):
    """D4-B: withheld wherever a failure pattern is found. In ``season_v4``'s world the two
    Bandas share a birth date and a surname, so neither joins; Rui Banda appeared, so check 4
    fails, and the page says so in one line, with no player listed."""
    hold(site)
    page = get(site, f"/matches/{HOME_WIN}").text
    # C01: no card, one muted line; the check that wasn't met is in About.
    assert 'id="mp-squad"' not in page
    assert withheld_line(page) == copy.SQUAD_UNCONFIRMED
    assert copy.check_failed(4) in about_text(page)
    summary = page[:page.index('class="ui-disclosure page-about"')]
    assert copy.check_failed(4) not in html.unescape(summary)
    assert "mp-not-named" not in page


def test_the_squad_needs_every_list_held_and_spends_no_request(split):
    """Check 1, and the Match page's cap: with no list held the squad is withheld (check 1),
    and the page never asks football-data.org for a player's list."""
    get(split, f"/matches/{HOME_WIN}")
    assert not any("/persons/" in c for c in split.world.calls)
    page = get(split, f"/matches/{HOME_WIN}").text
    assert withheld_line(page) == copy.SQUAD_UNCONFIRMED
    assert copy.check_failed(1) in about_text(page)


def test_each_check_withholds_the_squad_alone(split):
    """Each of the five checks, failed on its own, withholds the squad and names itself."""
    hold(split)
    facts, match, lists = squad_inputs(split, HOME_WIN)
    keys = {match.key}
    appeared = [a for a in facts.appearances if a.match in keys]
    whole = view.matchday_squad(match, facts, lists, appeared=appeared)
    assert whole.shown and whole.failed is None
    ids = {p.ref.name: p.fd_id for p in facts.people}

    def without(names, mid=match.fd_id) -> dict:
        found = dict(lists)
        for name in names:
            old = found[ids[name]]
            found[ids[name]] = replace(old, matches=old.matches - {mid})
        return found

    # 1: a list read before kick-off and three hours, or cut at the source's limit.
    early = dict(lists)
    first = next(iter(early))
    early[first] = replace(early[first], checked="2026-08-22T20:00:00+00:00")
    assert view.matchday_squad(match, facts, early, appeared=appeared).failed == 1
    cut = dict(lists)
    cut[first] = replace(cut[first], count=50)
    assert view.matchday_squad(match, facts, cut, appeared=appeared).failed == 1
    # 2: fewer than 11 named (the scorers kept).
    names = [p.ref.name for p in facts.people if p.fd_id is not None
             and p.ref.name not in ("Kai Delantero", "Vinício Ala")]
    assert view.matchday_squad(match, facts, without(names[:12]),
                               appeared=()).failed == 2
    # 3: a Real Madrid scorer not named.
    assert view.matchday_squad(match, facts, without(["Kai Delantero"]),
                               appeared=()).failed in (3,)
    # 4: named for fewer matches than he appeared in.
    short = dict(lists)
    keeper = ids["Iñaki Portero"]
    short[keeper] = replace(short[keeper], matches=frozenset({match.fd_id}))
    assert view.matchday_squad(match, facts, short, appeared=appeared).failed == 4
    # 5: Wikipedia's revisions record a player appearing whom the list does not name.
    extremo = next(p for p in facts.people if p.ref.name == "Rafa Extremo")
    ghost = Appearance(person=extremo.ref, match=match.key, state="appeared", sources=())
    found = view.matchday_squad(match, facts, without(["Rafa Extremo"]),
                                appeared=[*appeared, ghost])
    assert found.failed == 5 and not found.shown and found.named == ()


def test_the_squad_is_for_real_madrids_league_and_champions_league_matches(site):
    """Not worked out for a cup tie (football-data.org lists no matchday squad there) nor for
    another club's match; without football-data.org, one line says so."""
    hold(site)
    cup = get(site, f"/matches/{CUP}").text
    assert 'id="mp-squad"' not in cup
    assert copy.SQUAD_NOT_COVERED in html.unescape(cup)
    other = get(site, "/matches/100002-norte-v-ribera-2026-08-22").text
    assert 'id="mp-squad"' not in other
    with TestClient(app_for(None)) as keyless:
        found = keyless.get(f"/matches/{AWAY_WIN}", headers=BROWSER)
        if found.status_code == 200 and 'id="mp-squad"' in found.text:
            assert NO_NAMED in html.unescape(squad_section(found.text))


def test_a_player_no_source_joins_is_never_called_not_named(split):
    """R8: a squad-list player football-data.org's squad does not join is neither named nor
    "not named": the line says it isn't known."""
    hold(split)
    facts, match, lists = squad_inputs(split, HOME_WIN)
    people = list(facts.people)
    who = next(i for i, p in enumerate(people) if p.ref.name == "Joan Interior")
    people[who] = replace(people[who], fd_id=None)
    lines = [line for line in facts.article.lines]
    altered = replace(facts, people=tuple(people), article=replace(facts.article,
                                                                    lines=tuple(lines)))
    found = view.matchday_squad(match, altered, lists, appeared=())
    assert found.shown
    assert [p.ref.name for p in found.unjoined] == ["Joan Interior"]
    assert all(p.ref.name != "Joan Interior" for p in (*found.named, *found.not_named))
    assert "whether he was named isn’t known" in copy.unjoined_line(["Joan Interior"])
