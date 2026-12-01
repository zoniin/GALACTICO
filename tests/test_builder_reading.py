"""How listed position is read (Phase W decision D02): the registered reading and the product's.

On the real season, Season use benched a player with 19 appearances in 19 matches behind one
with 1, at left central midfield: under REC 2.3's registered reading class A is "the FIRST
listed position fits the slot", so a bare "Midfielder" listed first beat "Attacking
midfielder, Central midfielder", whose exact fit is listed second; "Winger" first beat
"Forward, Left winger" at left wing the same way. The product now reads every position an
article lists (``criteria.PRODUCT_READING``: class A where ANY listed position fits the slot
exactly); E-14's registered reading stays the default, so its pipeline and a rerun of part A
read exactly what was registered.

Each test targets one way that could go wrong:

- the two readings not being two named constants, or the registered one not the default
  (E-14's pipeline calls ``levels_for`` with no reading);
- a class under the product reading that is not the decision's (A anywhere listed, B a
  position next to it, C the line, D another line), or one under the registered reading that
  moved;
- the real case not reproduced: the regular at left central midfield and the precise wide
  player at left wing, under Season use as offered;
- a product path (``/pick``, ``/list``, ``/ties``, ``/check``) reading the registered one, or a
  served label, sentence or rule still saying "first" where the article's order no longer
  decides;
- E-14's pipeline reading anything but the registered reading.

Every player and club is invented; nothing here reads a recorded reply.
"""

from __future__ import annotations

import inspect

import httpx
import pytest
import test_builder_api as api
from fastapi.testclient import TestClient
from test_builder_api import app_for, offline, world

from galactico.domain.labels import scan_labels
from galactico.match_centre.builder import assign as a
from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder import sentences as say
from galactico.validation import builder_agreement as e14

B = builder.PREFIX


# ------------------------------------------------------------------ the two readings


def test_the_two_readings_are_named_and_the_registered_one_is_the_default():
    assert c.READINGS == ("first", "any")
    assert c.REGISTERED_READING == "first" and c.PRODUCT_READING == "any"
    for function in (c.position_class, a.lists, a.levels_for):
        default = inspect.signature(function).parameters["reading"].default
        assert default == c.REGISTERED_READING, function.__name__
    with pytest.raises(ValueError):
        c.position_class(("Winger",), "FW", "LW", reading="last")


READ = [
    # (positions, group, slot, registered, product)
    (("Midfielder",), "MF", "LCM", "A", "A"),
    (("Attacking midfielder", "Central midfielder"), "MF", "LCM", "B", "A"),
    (("Attacking midfielder", "Central midfielder"), "MF", "AM", "A", "A"),
    (("Winger",), "FW", "LW", "A", "A"),
    (("Forward", "Left winger"), "FW", "LW", "B", "A"),
    (("Forward", "Left winger"), "FW", "RW", "B", "B"),      # a side that contradicts
    (("Forward", "Left winger"), "FW", "ST", "A", "A"),
    (("Striker", "Left winger"), "FW", "LW", "B", "A"),
    (("Right-back", "Central midfielder"), "MF", "RCM", "B", "A"),
    (("Right-back", "Midfielder"), "DF", "LCM", "B", "A"),
    (("Defensive midfielder", "Centre-back"), "MF", "LCB", "B", "A"),
    (("Defensive midfielder", "Centre-back"), "MF", "LCM", "B", "B"),   # another depth
    (("Midfielder", "Left-back"), "MF", "LB", "B", "A"),
    (("Left-back", "Right-back"), "DF", "RB", "B", "A"),
    (("Left-back",), "DF", "RB", "B", "B"),
    (("Attacking midfielder", "Winger"), "MF", "LW", "B", "A"),
    (("Attacking midfielder",), "MF", "LAM", "B", "B"),       # a second home stays B
    (("Forward",), "FW", "RW", "B", "B"),
    (("Defender",), "DF", "RB", "B", "B"),
    (("Utility player", "Central midfielder"), "MF", "RCM", "B", "A"),   # unknown first
    (("Utility player",), "MF", "DM", "C", "C"),
    (("Centre-back",), "DF", "LB", "C", "C"),
    ((), "DF", "RCB", "C", "C"),
    ((), None, "RCB", None, None),
    (("Goalkeeper",), "GK", "CB", None, None),
]


@pytest.mark.parametrize(("positions", "group", "slot", "registered", "product"), READ)
def test_each_reading_gives_the_decisions_class(positions, group, slot, registered, product):
    assert c.position_class(positions, group, slot) == registered
    assert c.position_class(positions, group, slot, reading=c.REGISTERED_READING) == registered
    assert c.position_class(positions, group, slot, reading=c.PRODUCT_READING) == product


def test_other_lines_read_alike_under_both_readings():
    for reading in c.READINGS:
        assert c.position_class(("Centre-back",), "DF", "ST", "line", reading) == "D"
        assert c.position_class(("Goalkeeper",), "GK", "ST", "line", reading) is None
        assert c.position_class(("Winger",), None, "CB", "line", reading) == "D"
    assert c.position_class(("Winger", "Centre-back"), "FW", "CB", "line", "any") == "A"
    assert c.position_class(("Winger", "Centre-back"), "FW", "CB", "line", "first") == "B"


# ------------------------------------------------------------------ the real case, invented


def squad(*rows: tuple[str, str, tuple[str, ...], int]) -> dict[str, a.Facts]:
    """Players as (id, group, listed positions, appearances); each appeared in the last 6
    matches as often as his appearances allow, so ``last`` never parts them first."""
    return {pid: a.Facts(group, positions, {"apps": apps, "last@6": min(apps, 6)})
            for pid, group, positions, apps in rows}


SEASON = c.offered("season")


def test_the_regular_leads_left_central_midfield_under_season_use():
    facts = squad(("generic", "MF", ("Midfielder",), 1),
                  ("precise", "MF", ("Attacking midfielder", "Central midfielder"), 19))
    tokens = SEASON.lists["MF"]
    assert [t.text for t in tokens] == ["apps~1", "pos", "apps", "last"]
    product = a.lists(facts, tokens, "LCM", reading=c.PRODUCT_READING)
    registered = a.lists(facts, tokens, "LCM")
    assert product == {"precise": 1, "generic": 2}
    assert registered == {"generic": 1, "precise": 2}         # the case D02 fixed


@pytest.mark.parametrize(("winger", "forward", "first"), [(15, 17, "forward"),
                                                          (17, 15, "winger")])
def test_at_left_wing_appearances_decide_between_two_players_who_list_it(winger, forward,
                                                                         first):
    facts = squad(("winger", "FW", ("Winger",), winger),
                  ("forward", "FW", ("Forward", "Left winger"), forward))
    tokens = SEASON.lists["W"]
    product = a.lists(facts, tokens, "LW", reading=c.PRODUCT_READING)
    assert product[first] == 1 and len(set(product.values())) == 2
    assert a.lists(facts, tokens, "LW") == {"winger": 1, "forward": 2}


def test_the_pick_plays_the_regular_where_the_registered_reading_benched_him():
    """A 4-3-3 of invented players shaped like the real one: two generic "Midfielder"s with
    16 and 1 appearances, a precise "Attacking midfielder, Central midfielder" with 19 and a
    "Midfielder, Left-back" with 15; a "Winger" with 19, an "Attacking midfielder, Winger"
    with 17 and a "Forward, Left winger" with 15."""
    facts = squad(
        ("keeper", "GK", ("Goalkeeper",), 18), ("left", "DF", ("Left-back",), 19),
        ("cb1", "DF", ("Centre-back",), 16), ("cb2", "DF", ("Centre-back",), 15),
        ("right", "DF", ("Right-back",), 18), ("holder", "MF", ("Defensive midfielder",), 12),
        ("generic16", "MF", ("Midfielder",), 16), ("generic1", "MF", ("Midfielder",), 1),
        ("precise", "MF", ("Attacking midfielder", "Central midfielder"), 19),
        ("both", "MF", ("Midfielder", "Left-back"), 15),
        ("wide", "FW", ("Winger",), 19), ("ten", "MF", ("Attacking midfielder", "Winger"), 17),
        ("forward", "FW", ("Forward", "Left winger"), 15),
        ("nine", "FW", ("Forward",), 19))
    shirts = {pid: n for n, pid in enumerate(facts, start=1)}
    slots = a.formation_slots("4-3-3")

    def eleven(reading: str) -> dict[str, str]:
        levels = a.levels_for(facts, SEASON.lists, slots, reading=reading)
        found = a.pick(slots, levels, shirts)
        assert isinstance(found, a.Pick)
        return dict(found.placement)

    product, registered = eleven(c.PRODUCT_READING), eleven(c.REGISTERED_READING)
    assert "precise" in (product["LCM"], product["RCM"])
    assert {product["LCM"], product["RCM"]} == {"precise", "generic16"}
    assert "generic1" not in product.values()
    assert "precise" not in registered.values()                 # the bench D02 removed
    behind = a.lists(facts, SEASON.lists["MF"], "LCM")
    assert behind["generic1"] < behind["precise"]               # 1 appearance ahead of 19


# ------------------------------------------------------------------ the product paths


@pytest.fixture
def spied(monkeypatch):
    """Every reading a class is worked out under, through ``criteria`` and ``assign``."""
    seen: list[str] = []
    original = c.position_class

    def spy(positions, group, role, allow="listed", reading=c.REGISTERED_READING):
        seen.append(reading)
        return original(positions, group, role, allow, reading)

    monkeypatch.setattr(c, "position_class", spy)
    monkeypatch.setattr(a, "position_class", spy)
    return seen


@pytest.fixture
def site(monkeypatch):
    offline(monkeypatch)
    # Volante (#14, 5 appearances) lists right-back first and central midfield second: the
    # registered reading reads him B at central midfield, the product's A.
    monkeypatch.setitem(api.POSITIONS, "Oscar Volante", "Right-back, Central midfielder")
    w = world()
    with TestClient(app_for(w)) as client:
        yield client


def body(client, path):
    reply = client.get(B + path, follow_redirects=False)
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_every_product_path_reads_the_product_reading(site, spied):
    for path in ("/pick", "/pick?rule=listed", "/list?slot=RCM",
                 "/ties", "/check?xi=1-2-3-4-5-6-8-14-7-9-19", "/pick?allow=line"):
        spied.clear()
        body(site, path)
        assert spied and set(spied) == {c.PRODUCT_READING}, path


def test_a_player_whose_exact_fit_is_listed_second_reads_lists_this_position(site):
    pick = body(site, "/pick?formation=4-3-3")
    entry = next(x for x in pick["xi"] if x["player"]["short"] == "Volante")
    assert entry["slot"] in ("LCM", "RCM")
    assert (entry["position_class"], entry["class_label"]) == ("A", "Lists this position")
    pos = next(row for row in entry["why"]["facts"] if row["criterion"] == "pos")
    assert pos["text"] == "Lists this position: Right-back, Central midfielder"
    assert "his Wikipedia article lists this position;" in entry["why"]["sentence"]
    listing = body(site, f"/list?slot={entry['slot']}")
    row = next(p for level in listing["levels"] for p in level["players"]
               if p["short"] == "Volante")
    assert (row["class"], row["class_label"]) == ("A", "Lists this position")
    check = body(site, "/check?xi=1-2-3-4-5-6-8-14-7-9-19")
    assert next(r for r in check["slots"] if r["slot"] == "RCM")["position_class"] == "A"


def test_no_served_class_word_says_first_where_the_order_no_longer_decides(site):
    labels = dict(c.CLASS_LABELS)
    assert labels == {"A": "Lists this position", "B": "Lists a position next to it",
                      "C": "Same line", "D": "Another line"}
    words = [*labels.values(), *say.CLASS_WORDS.values(),
             *(say.phrase("pos", value=None, position=x) for x in "ABCD"),
             *(builder.behind_sentence(above=names, noun=None, position=x)
               for x in "ABCD" for names in (["Medio"], ["Medio", "Pivote"])),
             c.direction_words(c.parse_token("pos")), say.rule_label("listed"),
             say.rule_short("listed"), say.rule_sentence("listed"),
             say.formation_sentence(rule="listed", picked="4-3-3", value=9, chosen=False,
                                    others=[("4-2-3-1", 8)]),
             say.formation_sentence(rule="listed", picked="4-3-3", value=9, chosen=True,
                                    others=[])]
    for text in words:
        assert "first" not in text.lower(), text
    assert scan_labels(words) == []
    for path in ("/pick", "/pick?rule=listed", "/list?slot=LW", "/ties", "/options",
                 "/facts"):
        for text in strings(body(site, path)):
            assert "lists this position first" not in text.lower(), (path, text)
            assert "not first" not in text.lower(), (path, text)
            assert "article lists first" not in text.lower(), (path, text)


def strings(node):
    """Every string a reply holds, keys aside."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from strings(item)


def test_the_criterion_the_presets_and_about_say_the_list_is_read_in_any_order():
    definition = c.CATALOGUE["pos"].definition
    assert "in any order" in definition and "first" not in definition
    assert "in any order" in c.PRESET_RULE
    assert "every position" in c.AMENDED_LINE and "not only the first" in c.AMENDED_LINE
    assert c.AMENDED_LINE.endswith("the figures above are for the presets as registered.")
    assert c.AMENDED_LINE in say.AGREEMENT_SHOWN
    assert scan_labels([definition, c.PRESET_RULE, c.AMENDED_LINE]) == []


class NoArticles(api.Wiki):
    """Wikipedia answers the season article but asks this site to wait for the players'
    articles (their infoboxes hold the listed positions), as it did on 1 December."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.params.get("rvprop") == "content":
            self.requests += 1
            return httpx.Response(429, headers={"retry-after": "30"})
        return super().__call__(request)


def test_with_the_players_articles_unread_the_reply_says_no_position_is_known(monkeypatch):
    """Found on the real-data walk (1 December): while Wikipedia refused the players'
    articles, no squad player had a listed position, every list went by the squad group, and
    the pick put a left-back at right centre-back with no line saying why; it was served for
    the builder's hour. The reply now says listed positions can't be read, and is partial: half
    a minute at the CDN and never kept."""
    offline(monkeypatch)
    with TestClient(app_for(world(), mediawiki=NoArticles())) as client:
        reply = client.get(B + "/pick", follow_redirects=False)
        assert reply.status_code == 200, reply.text
        found = reply.json()
        assert {x["position_class"] for x in found["xi"]} == {"C"}
        assert found["freshness"]["partial"] is True
        assert say.LISTED_UNREAD in found["freshness"]["lines"]
        assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=30")
        listing = client.get(B + "/list?slot=LCM").json()
        assert listing["levels"] and all(p["class"] == "C" for level in listing["levels"]
                                         for p in level["players"])
    assert scan_labels([say.LISTED_UNREAD]) == []
    offline(monkeypatch)
    with TestClient(app_for(world())) as client:
        found = client.get(B + "/pick").json()
        assert say.LISTED_UNREAD not in found["freshness"]["lines"]
        assert found["freshness"]["partial"] is False


def test_the_board_itself_says_why_every_list_goes_by_the_squad_group(monkeypatch):
    """Root step W2's real-data walk: with the players' articles refused, the line that says
    no listed position is known sat only in the freshness line at the page's foot, so the first
    screen showed a board of ringed plates (a full-back at centre-back) with no reason. The
    board says it, above the pitch; a whole read has no such note."""
    from bs4 import BeautifulSoup
    offline(monkeypatch)
    with TestClient(app_for(world(), mediawiki=NoArticles())) as client:
        html = client.get("/lineup/builder").text
    board = BeautifulSoup(html, "html.parser").select_one("section.bd-board")
    note = board.select_one(".bd-board-note.bd-board-unread")
    assert note is not None and note.get_text(" ", strip=True) == say.LISTED_UNREAD
    assert str(board).index("bd-board-unread") < str(board).index('class="ln-field bd-pitch"')
    offline(monkeypatch)
    with TestClient(app_for(world())) as client:
        html = client.get("/lineup/builder").text
    assert "bd-board-unread" not in html


def test_the_catalogue_marks_real_madrids_view_partial_while_the_players_articles_are_refused(
        monkeypatch):
    """Root step W2, the root cause of the case above: ``Infoboxes.read`` dropped a refused
    batch silently, so ``Catalog.madrid()``'s view (the Real Madrid page's and the builder's)
    said nothing and was kept as if whole. A refused batch now makes the view partial, with the
    "still loading" line; a whole read stays whole."""
    import asyncio

    from galactico.match_centre.season.budget import DEFERRED_LINE
    offline(monkeypatch)
    view = asyncio.run(app_for(world(), mediawiki=NoArticles()).state.catalog.madrid())
    assert view.value.people and not any(p.positions for p in view.value.people)
    assert view.freshness.partial is True
    assert DEFERRED_LINE in view.freshness.lines
    offline(monkeypatch)
    view = asyncio.run(app_for(world()).state.catalog.madrid())
    assert any(p.positions for p in view.value.people)
    assert view.freshness.partial is False


class NoHistory(api.Wiki):
    """Wikipedia answers the article and the infoboxes but asks this site to wait for the
    season article's revision history (as on 1 December, root step W2's real-data walk)."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.params.get("rvprop") == "ids|timestamp":
            self.requests += 1
            return httpx.Response(429, headers={"retry-after": "30"})
        return super().__call__(request)


def test_a_criterion_off_while_the_revision_history_is_refused_says_it_cant_be_read_now(
        monkeypatch):
    """Root step W2's real-data walk: with Wikipedia refusing the revision history, "Appeared
    in the last 6 matches" was off "…, which isn't read here" (as if this site never read it).
    It says the history can't be read right now; with no history to read, the old words."""
    offline(monkeypatch)
    with TestClient(app_for(world(), mediawiki=NoHistory())) as client:
        body = client.get(B + "/pick?preset=recent").json()
        off = body["criteria"]["off"]
        assert any(say.OFF["revisions_down"] in line for line in off), off
        assert not any(say.OFF["revisions"] in line for line in off), off
    assert scan_labels([say.OFF["revisions_down"]]) == []


def test_a_phone_s_closed_criteria_fold_says_how_many_criteria_are_off(monkeypatch):
    """Root step W2's real-data walk: with the revision history refused, Recent appearances
    had three of its criteria off and its lists went by listed position and shirt number; on
    a phone the off lines sit inside the closed criteria fold, under the board, so the fold's
    summary says how many are off ("Criteria: Recent appearances, 2 off")."""
    from bs4 import BeautifulSoup

    from galactico.match_centre.builder import page_copy as copy
    offline(monkeypatch)
    with TestClient(app_for(world(), mediawiki=NoHistory())) as client:
        off = client.get(B + "/pick?preset=recent").json()["criteria"]["off"]
        html = client.get("/lineup/builder?preset=recent").text
        whole = client.get("/lineup/builder").text
    assert len(off) >= 2
    value = BeautifulSoup(html, "html.parser").select_one("#bd-fold-criteria .bd-fold-value")
    assert value.get_text() == f"Recent appearances, {len(off)} off"
    assert copy.fold_criteria("Recent appearances", False, off=len(off)) == (
        f"Criteria: Recent appearances, {len(off)} off")
    assert scan_labels([value.get_text()]) == []
    offline(monkeypatch)
    with TestClient(app_for(world())) as client:
        html = client.get("/lineup/builder").text
    value = BeautifulSoup(html, "html.parser").select_one("#bd-fold-criteria .bd-fold-value")
    assert value.get_text() == "Season use"
    assert whole  # the Season use page with the history refused answered too


# ------------------------------------------------------------------ E-14 keeps its reading


def test_e14s_pipeline_reads_the_registered_reading(monkeypatch, spied):
    """``builder_agreement._solve`` (part A's and part B's pick) calls ``levels_for`` with no
    reading: every class it reads is the registered one, and on a squad where the readings
    part, its levels are the registered reading's."""
    facts = squad(("generic", "MF", ("Midfielder",), 1),
                  ("precise", "MF", ("Attacking midfielder", "Central midfielder"), 19),
                  ("holder", "MF", ("Defensive midfielder",), 12),
                  ("other", "MF", ("Central midfielder",), 10),
                  *((f"gk{n}", "GK", ("Goalkeeper",), 5) for n in range(1)),
                  *((f"df{n}", "DF", ("Centre-back",), 5) for n in range(4)),
                  *((f"fw{n}", "FW", ("Forward",), 5) for n in range(3)))
    shirts = {pid: n for n, pid in enumerate(facts, start=1)}
    solved = e14._solve(facts, shirts, "season", "4-3-3", frozenset())
    assert solved is not None
    assert spied and set(spied) == {c.REGISTERED_READING}
    slots = a.formation_slots("4-3-3")
    lists = c.PRESETS["season"].lists
    registered = a.pick(slots, a.levels_for(facts, lists, slots), shirts)
    product = a.pick(slots, a.levels_for(facts, lists, slots, reading=c.PRODUCT_READING),
                     shirts)
    assert dict(solved[0].placement) == dict(registered.placement)
    assert dict(registered.placement) != dict(product.placement)       # not vacuous
    assert "generic" in registered.placement.values()
    assert "precise" in product.placement.values()
