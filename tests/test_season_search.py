"""Search (PLAN P3-A; PR 6.7): SR-1 to SR-8, and the header's search on every page.

Each test targets one way the page could mislead a reader or break a rule:

- a search that needs script (SR-1, G-12);
- results out of the declared order, or ranked by anything but the rule (SR-2, R1);
- a name found under one spelling and not another (SR-3);
- a search view that asks football-data.org anything (SR-4);
- a search address with two spellings (SR-5);
- an index line that claims full coverage while squads are still unread (SR-6);
- suggestions the browser filters or orders, or a count not read out (SR-7, R10);
- a sentence the copy guard refuses (R3), a reply key the key guard refuses (B5), a page that
  fails without football-data.org (G-9).

Every club, player and id is invented (``season_v4``, ``season_wiki``): no recorded reply
(R7). Nothing leaves the process.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

import httpx
import pytest
import season_v4 as v4
from fastapi.testclient import TestClient
from test_season_player import BROWSER, Wiki, app_for, no_network  # noqa: F401

from galactico import site_nav
from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.match_centre.season.catalog import Entry
from galactico.match_centre.season.model import SquadEntry, TeamRef
from galactico.match_centre.season.views import search as view
from galactico.match_centre.season.views import search_copy as copy
from galactico.match_centre.season.wiki_season import MADRID_REF

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def site():
    world = v4.sample_world()
    world.available = 1000
    with TestClient(app_for(world)) as client:
        client.world = world
        yield client


def warm(client: TestClient) -> None:
    """Fill the caches a reader's earlier views would have filled: every competition's clubs
    and squads (Search reads only what is held)."""
    for slug in ("la-liga", "champions-league", "premier-league"):
        for _ in range(3):
            client.get(f"/competitions/{slug}?tab=clubs", headers=BROWSER)
    for _ in range(2):
        client.get("/teams/86-real-madrid", headers=BROWSER)


def page(client: TestClient, path: str) -> str:
    reply = client.get(path, headers=BROWSER, follow_redirects=False)
    assert reply.status_code == 200, (path, reply.status_code, reply.text[:300])
    return reply.text


def answer_of(text: str) -> str:
    return html.unescape(re.search(r'<p class="page-answer">(.*?)</p>', text, re.S).group(1))


def rows(text: str, kind: str | None = None) -> list[str]:
    """The result rows' keys, in the page's order (of one group where ``kind`` is given)."""
    if kind is not None:
        group = re.search(rf'<section class="season-card search-group" data-kind="{kind}".*?'
                          r"</section>", text, re.S)
        text = group.group(0) if group else ""
    return re.findall(r'<li class="search-row(?: search-option)?" data-kind="\w+" '
                      r'data-key="([^"]+)"', text)


# ------------------------------------------------------------------ the matching rule (SR-2, 3)


def entry(kind: str, key: str, name: str, *, madrid: bool = False) -> Entry:
    return Entry(kind, key, name, None, madrid)


def index_of(*entries: Entry) -> view.Index:
    return view.Index(entries=list(entries))


def test_results_follow_the_declared_order():
    # SR-2: an exact match, then names that start with the search, then a later word's start;
    # Real Madrid's first within each class; then A to Z; nothing else (no figure, no
    # popularity) orders them.
    found = view.search(index_of(
        entry("player", "1-zeta-kai", "Zeta Kai"),                   # a later word
        entry("player", "2-kairo-campo", "Kairo Campo"),             # a start
        entry("player", "3-kai", "Kai"),                             # exact
        entry("player", "4-kai-prueba", "Kai Prueba", madrid=True),  # a start, Madrid's
        entry("club", "5-kai-fc", "Kai FC"),                         # a start
        entry("player", "6-ana-kaiser", "Ana Kaiser"),               # a later word
        entry("player", "7-ikai", "Ikai Lomo"),                      # inside a word: no
    ), "kai")
    assert [h.key for h in found] == ["3-kai", "4-kai-prueba", "5-kai-fc", "2-kairo-campo",
                                      "6-ana-kaiser", "1-zeta-kai"]
    assert [h.klass for h in found] == [0, 1, 1, 1, 2, 2]
    assert view.ordered(reversed(found)) == found
    assert copy.ORDER_LINE == ("Exact matches first, then names that start with your search, "
                               "then the rest; Real Madrid first within each; then A to Z.")


@pytest.mark.parametrize("q", ["vinicius", "VINÍCIUS", "vinícius", "Vinicius  ", "ala"])
def test_accents_case_and_punctuation_are_set_aside(q):
    # SR-3: one result set for every spelling; hyphens, apostrophes and full stops are spaces.
    index = index_of(entry("player", "70016-vinicio-ala", "Vinícius Ala", madrid=True),
                     entry("player", "8-o-neil", "Jo O’Neil-Ála"),
                     entry("club", "9-st-ala", "St. Ala FC"))
    found = [h.key for h in view.search(index, q)]
    if q.strip().casefold() == "ala":
        assert found == ["70016-vinicio-ala", "8-o-neil", "9-st-ala"]
    else:
        assert found == ["70016-vinicio-ala"]
    assert [h.key for h in view.search(index, "o neil")] == ["8-o-neil"]
    assert [h.key for h in view.search(index, "o'neil")] == ["8-o-neil"]
    assert [h.key for h in view.search(index, "st ala")] == ["9-st-ala"]
    assert view.search(index, "") == [] and view.search(index, " - ") == []


def test_a_club_is_found_by_its_short_name_too():
    ref = TeamRef("90003-ribera", 90003, "Ribera Unión Deportiva", "Ribera", "RIB")
    index = view.Index(entries=[entry("club", ref.key, ref.name)],
                       clubs={ref.key: (ref, "Spain")})
    assert [h.key for h in view.search(index, "ribera")] == [ref.key]
    assert view.search(index, "ribera")[0].klass == 0  # the whole of its short name
    assert [h.key for h in view.search(index, "union")] == [ref.key]


def test_a_madrid_player_shows_his_squad_number_and_another_his_position():
    madrid = SquadEntry(person=view.PersonRef("70017-kai-delantero", "Kai Delantero"),
                        group="FW", shirt=9, born=None, nationality=None)
    other = SquadEntry(person=view.PersonRef("71012-ciro-arco", "Ciro Arco"), group="FW",
                       shirt=77, born=None, nationality=None)
    afc = TeamRef("90001-a-fc", 90001, "A FC", "A FC", "AFC")
    index = view.Index(
        entries=[entry("player", "70017-kai-delantero", "Kai Delantero", madrid=True),
                 entry("player", "71012-ciro-arco", "Ciro Arco")],
        players={madrid.person.key: (madrid, MADRID_REF), other.person.key: (other, afc)})
    kai, ciro = view.search(index, "kai")[0], view.search(index, "ciro")[0]
    assert (kai.mark, kai.mark_said) == ("9", "Shirt number 9")
    assert (ciro.mark, ciro.mark_said) == ("FW", "Forward")  # never a shirt number (PP-3)
    assert [h.key for h in view.squad_order([ciro, kai])] == ["70017-kai-delantero",
                                                               "71012-ciro-arco"]


# ------------------------------------------------------------------ the page (SR-1, SR-6, SR-8)


def test_a_search_works_without_script(site):
    warm(site)
    text = page(site, "/search?q=real")
    # SR-1: a GET form to /search, its label hidden but present, the results in the HTML.
    form = re.search(r'<form class="ui-search search-form" role="search" action="/search" '
                     r'method="get".*?</form>', text, re.S).group(0)
    assert f'<label class="sr-only" for="search-q">{copy.LABEL}</label>' in form
    assert 'name="q" value="real"' in form
    assert rows(text) == ["86-real-madrid"]
    assert answer_of(text) == "1 club matches “real”."
    assert "<h1>Search</h1>" in text
    # No nav item is current on Search; the header has no second field on its own page.
    assert 'aria-current="page"' not in text[:text.index("<main")]
    assert 'class="site-search"' not in text


def test_the_page_groups_counts_and_shows_ten_a_group_then_all(site):
    warm(site)
    text = page(site, "/search?q=a")
    counts = {kind: len(rows(text, kind)) for kind in view.KINDS}
    said = answer_of(text)
    assert said == copy.answer("a", {k: len(rows(page(site, f"/search?q=a&type={k}"), k))
                                     for k in view.KINDS})
    strip = re.search(r'<nav class="search-types".*?</nav>', text, re.S).group(0)
    assert re.findall(r">(All|Clubs|Players|Leagues)<", strip) == list(copy.TYPE_NAMES.values())
    for kind, shown in counts.items():
        every = len(rows(page(site, f"/search?q=a&type={kind}"), kind))
        assert shown == min(every, view.GROUP_SHOWN), kind
        if every > view.GROUP_SHOWN:
            assert f'href="/search?q=a&amp;type={kind}">{copy.show_all(every)}</a>' in text
    # Each group in PR 6.7's order: clubs, players, leagues.
    found = [m.group(1) for m in re.finditer(r'search-group" data-kind="(\w+)"', text)]
    assert found == [k for k in view.KINDS if k in found]
    assert copy.ORDER_LINE in html.unescape(text)


def test_with_no_search_it_lists_every_competition_and_real_madrids_squad(site):
    warm(site)
    text = page(site, "/search")
    assert answer_of(text) == copy.EMPTY_ANSWER
    assert 'data-key="86-real-madrid"' in text
    chips = re.findall(r'<span class="search-chip-mark" aria-hidden="true">([^<]+)</span>',
                       text)
    numbers = [int(c) for c in chips if c.isdigit()]
    assert numbers == sorted(numbers) and len(numbers) >= 11
    assert chips[len(numbers):] == ["—"] * (len(chips) - len(numbers))
    assert html.unescape(copy.SQUAD_ORDER) in html.unescape(text)
    # A competition has no logo: a drawn table or cup, never an image.
    assert "<img" not in text[text.index("<main"):]
    assert 'data-kind="cup"' in text and 'data-kind="league"' in text


def test_the_index_line_says_how_many_competitions_are_still_loading(site):
    # SR-6: before any view has read the clubs, each competition's squads are still loading.
    cold = page(site, "/search?q=a")
    line = re.search(r'<p class="search-coverage">(.*?)</p>', cold).group(1)
    assert re.fullmatch(r"Search covers the clubs and squads of (\d+) competitions\. (\d+) "
                        r"are still loading\.", line)
    covered, loading = map(int, re.findall(r"\d+", line))
    assert loading > 0
    warm(site)
    after = page(site, "/search?q=a")
    line = re.search(r'<p class="search-coverage">(.*?)</p>', after).group(1)
    assert line.startswith(f"Search covers the clubs and squads of {covered} competitions.")
    assert int((re.findall(r"(\d+) (?:is|are) still loading", line) or ["0"])[0]) < loading


def test_no_search_view_asks_football_data_anything(site):
    # SR-4: the page and the suggestions read only what is held, cold or warm.
    before = len(site.world.calls)
    for path in ("/search", "/search?q=kai", "/search?q=a&type=player",
                 "/api/season/search/panel?q=ka"):
        assert site.get(path, headers=BROWSER).status_code == 200, path
    assert site.world.calls[before:] == []
    warm(site)
    before = len(site.world.calls)
    for path in ("/search?q=kai", "/api/season/search/panel?q=ri"):
        site.get(path, headers=BROWSER)
    assert site.world.calls[before:] == []
    assert view.CAP == 0


@pytest.mark.parametrize("asked, location", [
    ("/search?q=%20Real%20%20MADRID%20", "/search?q=real+madrid"),
    ("/search?q=VIN%C3%8DCIUS", "/search?q=vin%C3%ADcius"),
    ("/search?q=kai&type=all", "/search?q=kai"),
    ("/search?type=player&q=kai", "/search?q=kai&type=player"),
    ("/search?q=kai&type=team", "/search?q=kai&type=club"),
    ("/search?q=kai&utm=x", "/search?q=kai"),
    ("/search?q=", "/search"),
    ("/search/", "/search"),
    ("/teams", "/search?type=club"),
    ("/players?q=Kai", "/search?q=kai&type=player"),
    ("/api/season/search/panel?q=KAI", "/api/season/search/panel?q=kai"),
])
def test_a_search_address_has_one_spelling(site, asked, location):
    # SR-5.
    reply = site.get(asked, headers=BROWSER, follow_redirects=False)
    assert reply.status_code == 308, asked
    assert reply.headers["location"] == location


def test_a_search_with_no_result_says_so_and_offers_a_way_on(site):
    # Re-pinned in V2 (V1-A2-06): the absence claim only once every covered list is read.
    warm(site)
    text = page(site, "/search?q=zzzz")
    said = answer_of(text)
    assert said in ("No club, player or league called “zzzz” in the sources this site reads.",
                    ) or said.startswith("“zzzz” isn’t among the clubs and players read so far")
    assert f'<a class="ui-btn" href="/search">{copy.CLEAR}</a>' in text
    kind = page(site, "/search?q=serie&type=player")
    assert html.unescape(copy.none_of_kind("player", "serie")) in html.unescape(kind)


def test_every_sentence_and_the_page_pass_the_guards(site):
    warm(site)
    assert scan_labels(list(copy.LINES)) == []
    for q, counts in (("", {}), ("real", {"club": 1}), ("a", {"club": 2, "player": 12,
                                                             "competition": 1}),
                      ("kai", {"player": 1}), ("x", {})):
        assert scan_labels(copy.answer(q, counts)) == []
    for line in (copy.coverage_line(12, 3), copy.coverage_line(1, 1), copy.coverage_line(
            0, 0, keyless=True), copy.suggestion_count(8, 16), copy.suggestion_count(3, 3),
            copy.suggestion_count(0, 0), copy.none_of_kind("club", "x")):
        assert scan_labels(line) == []
    assert copy.suggestion_count(8, 16) == "8 of 16 results. Enter shows them all."
    assert copy.coverage_line(12, 1) == ("Search covers the clubs and squads of 12 "
                                         "competitions. 1 is still loading.")
    for path in ("/search", "/search?q=a", "/search?q=kai&type=player"):
        text = page(site, path)
        main = text[text.index("<main"):text.index("</main>")].replace(
            '<details class="ui-disclosure page-about">',
            '<details class="ui-disclosure page-about" open>')
        assert scan_labels(visible_text(main)) == [], path
        assert "style=" not in main and "<img" not in main
    assert copy.LABEL == site_nav.SEARCH_LABEL


# ------------------------------------------------------------------ the suggestions (SR-7)


def test_the_suggestions_are_the_servers_eight_in_order_with_their_count(site):
    warm(site)
    reply = site.get("/api/season/search/panel?q=bruno")
    assert reply.status_code == 200 and reply.headers["x-robots-tag"] == "noindex"
    # Kept an hour (PLATFORM 3.6) once every squad is held; briefly while some still load.
    loading = "still loading" in page(site, "/search?q=bruno")
    assert ("s-maxage=30," if loading else "s-maxage=3600") in reply.headers[
        "vercel-cdn-cache-control"]
    text = reply.text
    shown = rows(text)
    # The page's results in the declared order, all kinds together: the first eight are the
    # suggestions, in that order (the browser never orders them).
    every = [h.key for h in view.ordered(
        view.Hit(kind, key, "", 0, False) for kind in view.KINDS
        for key in rows(page(site, f"/search?q=bruno&type={kind}"), kind))]
    full = rows(page(site, "/search?q=bruno&type=club"), "club") + rows(
        page(site, "/search?q=bruno&type=player"), "player")
    assert len(full) > view.SUGGESTED and set(shown) <= set(every)
    assert len(shown) == view.SUGGESTED
    said = re.search(r'data-count="([^"]+)" data-found="(\d+)"', text)
    found = int(said.group(2))
    assert found == len(every)
    assert html.unescape(said.group(1)) == copy.suggestion_count(len(shown), found)
    assert f'href="/search?q=bruno">{copy.show_all(found)}</a>' in text
    # The suggestions are the full page's first eight (its own order, kinds mixed by class).
    whole = page(site, "/search?q=bruno&type=player")
    assert rows(whole, "player")[:3] == [k for k in shown if k in rows(whole, "player")][:3]
    # Each option is one link to its page; a search of one letter suggests nothing.
    assert text.count('class="search-row search-option"') == len(shown)
    assert rows(site.get("/api/season/search/panel?q=k").text) == []
    assert site.get("/api/season/search/panel").text == ""


def test_the_search_script_never_filters_sorts_or_writes_a_sentence():
    script = (ROOT / "web/season/search.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/|(?<![:'\"])//[^\n]*", "", script, flags=re.S)
    assert ".sort(" not in code and ".filter(" not in code
    assert "aria-live" in code and "'polite'" in code and "listbox" in code
    assert "ArrowDown" in code and "ArrowUp" in code and "Escape" in code
    # Every sentence it shows is the server's (data-count); its only address is the panel's.
    assert re.findall(r"'/api/season/[\w/]+'", code) == ["'/api/season/search/panel'"]
    assert "window.Kit" not in code  # it runs on pages without the season kit (the header)


# ------------------------------------------------------------------ the header (PR 3.2)


def test_the_header_search_is_on_every_other_page_of_the_app(site):
    for path in ("/", "/competitions", "/teams/86-real-madrid", "/players/70017-kai-delantero",
                 "/lineup", "/about"):
        text = site.get(path, headers=BROWSER).text
        header = text[:text.index("<main")]
        assert '<form class="site-search" role="search" action="/search" method="get"' in header
        assert '<a href="/search" class="site-search-link">' in header
        assert f'src="{site_nav.asset_url(site_nav.SEARCH_SCRIPT)}" defer' in header
        assert header.count(site_nav.SEARCH_LABEL) == 2, path


# ------------------------------------------------------------------ G-9: no key


def test_without_football_data_search_holds_real_madrid_and_its_squad():
    with TestClient(app_for(None)) as client:
        text = client.get("/search?q=kai", headers=BROWSER).text
        assert rows(text) == ["70017-kai-delantero"] or rows(text) == ["kai-delantero"]
        assert copy.KEYLESS_LINE in html.unescape(text)
        assert "Football data provided by the Football-Data.org API" not in text
        start = client.get("/search", headers=BROWSER).text
        assert 'data-key="86-real-madrid"' in start
        assert scan_labels(visible_text(start[start.index("<main"):])) == []


class _SquadRefused(Wiki):
    """Wikipedia's API turns the squad list's request away (as it did 21 of 29 times in
    D4-B's probe)."""

    def __call__(self, request):
        if request.url.params.get("action") == "parse":
            return httpx.Response(429)
        return super().__call__(request)


def test_without_the_squad_list_search_never_says_it_covers_the_squad():
    # P4 root step (R8): with no key and Wikipedia's squad list unread, the coverage line
    # says the list couldn't be read, never that Search covers Real Madrid's squad.
    assert copy.coverage_line(0, 0, keyless=True) == copy.KEYLESS_LINE
    assert copy.coverage_line(0, 0, keyless=True, squad=False) == copy.KEYLESS_UNREAD_LINE
    assert scan_labels(copy.KEYLESS_UNREAD_LINE) == []
    with TestClient(app_for(None, mediawiki=_SquadRefused())) as client:
        text = html.unescape(client.get("/search?q=kai", headers=BROWSER).text)
        assert copy.KEYLESS_UNREAD_LINE in text and copy.KEYLESS_LINE not in text


def test_no_absence_claim_while_lists_are_loading_or_for_a_kind_not_indexed():
    """V1-A2-06, V1-B1-24: a cold keyed search says what it has read so far, never "No club
    … in the sources"; the keyless app finds the free feeds' clubs and names its limit."""
    from galactico.match_centre.season.views import search_copy as words

    world = v4.sample_world()
    world.available = 1000
    with TestClient(app_for(world)) as keyed:
        reply = keyed.get("/search?q=norte", headers=BROWSER)
        text = html.unescape(reply.text)
        if "Norte" not in text.split("search-results")[-1]:
            assert "in the sources this site reads" not in text.split("page-answer")[1][:200]
            assert "isn’t among the clubs and players read so far" in text
            assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=30,")
    with TestClient(app_for(None)) as keyless:
        text = html.unescape(keyless.get("/search?q=zzqq", headers=BROWSER).text)
        assert words.KEYLESS_SCOPE in text
        assert "No club, player or league called" not in text
    assert scan_labels([words.not_read_yet("norte", 6), words.keyless_none("x")]) == []
