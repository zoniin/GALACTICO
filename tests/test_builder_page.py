"""The lineup builder's page (``builder/page.py``, PLAN L3-A; REC 8, PR 6.9, LB-1 to LB-9).

Each test targets one way the page could mislead a reader, break a rule or fail him:

- a first view that needs script (LB-1), or a board, answer or reason that is not the reply's
  (LB-2: each fact on the page equals the pick's own row for that player);
- a combined number per player, a rating word, or a word the copy guard refuses anywhere on
  the page, in any state (LB-3, R3), or About without its line verbatim (LB-5);
- a control that is not a GET the server wrote, or that writes a link in a spelling the server
  would send elsewhere (LB-4: one GET, canonical, no 308 hop);
- "Open on the lineup board" naming another XI than the board shows (LB-6);
- gold on anything but the selected plate (LB-7), a pitch label not in HTML (LB-8);
- a page without its lifetime, or a cold page spending more than two football-data.org
  requests (LB-9);
- a state (a refused link, no squad list, a conflict, an edited lineup, another club, a
  position's list, the ties) drawn without its sentence, or a fragment that differs from the
  page;
- a page script that orders, picks or writes a sentence (R10).

Every club, player and count is invented (``season_v4``, ``season_wiki``); nothing leaves the
process.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_builder_api import Wiki, app_for, offline, world

from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS
from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import page as builder_page
from galactico.match_centre.builder import page_copy as copy
from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder import sentences as say
from galactico.match_centre.season.catalog import H2H_PAST_SEASONS
from galactico.match_centre.studio import FORMATIONS, ROLE_NAMES

ROOT = Path(__file__).resolve().parent.parent
PATH = builder_page.PATH
PANEL = builder_page.PANEL
B = builder.PREFIX


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    offline(monkeypatch)


@pytest.fixture(scope="module")
def site():
    import pytest as _pytest

    patch = _pytest.MonkeyPatch()
    offline(patch)
    w = world()
    with TestClient(app_for(w)) as client:
        client.world = w
        yield client
    patch.undo()


def page(client: TestClient, path: str = PATH, *, status: int = 200) -> str:
    reply = client.get(path, follow_redirects=False)
    assert reply.status_code == status, (path, reply.status_code, reply.text[:400])
    return reply.text


def pick(client: TestClient, query: str = "") -> dict:
    reply = client.get(B + "/pick" + (f"?{query}" if query else ""), follow_redirects=False)
    assert reply.status_code == 200, reply.text
    return reply.json()


def soup(text: str) -> BeautifulSoup:
    return BeautifulSoup(text, "html.parser")


def main_of(text: str) -> str:
    return text[text.index("<main"):text.index("</main>") + len("</main>")]


def said(text: str) -> list[str]:
    """Every line a control reads out when it changes the page (``data-bd-said``)."""
    return [html.unescape(v) for v in re.findall(r'data-bd-said="([^"]*)"', text)]


# ------------------------------------------------------------------ LB-1: the first view


def test_the_first_view_is_in_the_html_with_script_off(site):
    text = page(site)
    doc = soup(text)
    reply = pick(site)
    assert doc.h1.get_text() == reply["question"] == "Which XI do your criteria pick against Norte?"
    # Re-pinned in Phase X (X-02): the answer's sentence, then the eleven the board draws.
    assert doc.select_one(".page-answer .bd-answer-text").get_text() == reply["answer"]
    assert doc.select_one(".page-answer .bd-answer-xi").get_text() == reply["names"]
    # The opponent bar: Real Madrid's next fixtures, the next one chosen, and another club.
    cards = doc.select(".bd-fixtures .bd-fixture")
    assert cards[0]["aria-current"] == "true" and "Norte" in cards[0].get_text()
    assert doc.select_one(".bd-another select[name=opponent]") is not None
    # The presets, the chosen one marked; "Adjust criteria" closed with its six lists.
    presets = doc.select(".bd-presets .bd-preset")
    assert [p.get_text(" ", strip=True) for p in presets][0] == "Season use"
    assert [p.get("aria-current") for p in presets].count("true") == 1
    assert len(doc.select("#bd-adjust .bd-family")) == len(c.FAMILIES)
    assert doc.select_one("#bd-adjust").get("open") is None
    # The board: eleven plates at the reply's coordinates, number and name in HTML (LB-8).
    plates = doc.select(".bd-slots .bd-slot")
    assert [p["data-slot"] for p in plates] == [x["slot"] for x in reply["xi"]]
    for plate, entry in zip(plates, reply["xi"], strict=True):
        assert plate.select_one(".ln-shirt b").get_text() == str(entry["player"]["number"])
        assert plate.select_one(".ln-plate span").get_text() == entry["player"]["short"]
        assert plate["style"] == f"--x:{entry['x']};--y:{entry['y']}"
        assert plate["href"] == f"#bd-why-{entry['slot']}"
    # The first position's reasons are shown; every position's are in the page (no script).
    whys = doc.select(".bd-whys .bd-why")
    assert [w["data-slot"] for w in whys] == [x["slot"] for x in reply["xi"]]
    assert [w.get("data-shown") is not None for w in whys] == [True] + [False] * 10
    assert whys[0].select_one(".bd-why-sentence").get_text() == reply["xi"][0]["why"]["sentence"]
    # The board, then the two steps and the reasons beside it (re-pinned in Phase X, X-02),
    # then the formations compared, the bench, availability and the disclosures.
    order = [text.index(marker) for marker in (
        'class="ln-board bd-board"', 'class="bd-control bd-opponents"',
        'class="bd-control bd-criteria"', 'class="bd-whys"', 'class="bd-formations"',
        'class="season-card bd-bench"', 'class="season-card bd-availability"',
        'id="bd-opponent"', 'id="bd-lists"', 'id="bd-ties"', 'id="bd-cannot"',
        'class="ui-disclosure page-about"')]
    assert order == sorted(order)


def _folds(text: str) -> dict[str, str]:
    """Each step's fold (V4-05): its id and its summary's words, as a reader hears them (the
    plate is hidden from assistive technology; "Close" is drawn only while it is open)."""
    found = {}
    for fold in soup(text).select(".bd-controls > details.bd-fold"):
        summary = fold.select_one(":scope > summary")
        words = (summary.select_one(".bd-fold-text").get_text()
                 + summary.select_one(".bd-fold-sep").get_text()
                 + summary.select_one(".bd-fold-change").get_text())
        found[fold["id"]] = words
    return found


def test_v4_05_each_step_folds_behind_a_summary_that_says_what_is_chosen(site):
    """V4-05: the opponent and the criteria each sit in a fold whose summary says what is
    chosen. Re-pinned in Phase X (X-02): on every width they come after the board, beside it
    from 1100 px above Why and under it below, closed in the HTML (a ``details`` opens without
    script, so a reader without it keeps every control)."""
    text = page(site)
    doc = soup(text)
    folds = doc.select(".bd-controls > details.bd-fold")
    assert [f["id"] for f in folds] == ["bd-fold-opponent", "bd-fold-criteria"]
    assert all(not f.has_attr("open") and f.has_attr("data-bd-fold") for f in folds)
    assert folds[0].select_one(":scope > .bd-control.bd-opponents") is not None
    assert folds[1].select_one(":scope > .bd-control.bd-criteria") is not None
    assert doc.select_one(".bd-controls").has_attr("data-bd-controls")
    assert _folds(text) == {"bd-fold-opponent": "Opponent: Norte, home · Change",
                            "bd-fold-criteria": "Criteria: Season use · Change"}
    plate = folds[0].select_one(":scope > summary .ui-club")
    assert plate is not None and plate["aria-hidden"] == "true" and plate.get_text() == "NOR"
    assert text.index('class="ln-board bd-board"') < text.index('id="bd-fold-opponent"')
    assert text.index('id="bd-fold-criteria"') < text.index('class="bd-whys"')
    # The summary follows the view: another fixture, another preset, criteria of the reader's.
    assert _folds(page(site, PATH + "?fixture=100009"))["bd-fold-opponent"] == (
        "Opponent: Norte, away · Change")
    hypothetical = page(site, PATH + "?opponent=90011-test-roma&venue=away")
    other = _folds(hypothetical)
    assert other["bd-fold-opponent"] == "Opponent: Test Roma, away · Change"
    # Another club: its note is also under the two summaries, for a phone with them closed.
    note = soup(hypothetical).select_one(".bd-controls > p.bd-fold-note")
    assert note is not None and note.get_text() == say.HYPOTHETICAL
    assert doc.select_one(".bd-controls > p.bd-fold-note") is None
    assert _folds(page(site, PATH + "?preset=goals"))["bd-fold-criteria"] == (
        "Criteria: Goals · Change")
    assert _folds(page(site, PATH + "?lists=W:pos,apps,last"))["bd-fold-criteria"] == (
        "Criteria: Season use, adjusted · Change")
    for words in [*_folds(text).values(), *other.values()]:
        assert scan_labels([words]) == [], words


def test_x02_the_answer_names_the_eleven_and_skip_to_the_xi_is_the_first_stop(site):
    """X-02 (Phase X; X0-builder-01 and -11): the answer names nobody and the XI was 29 Tab
    presses away. Now the answer's second line is the reply's ``names`` (every short name of
    the eleven on the board), and the page's first link in ``main`` is "Skip to the XI", to the
    board's list of plates (focusable, so the next Tab is the first plate). An edited lineup's
    answer keeps its own sentence only: its board says whose it is."""
    for query in ("", "?preset=goals", "?fixture=100009", "?formation=4-4-2",
                  "?opponent=90011-test-roma&venue=away"):
        reply = pick(site, query.lstrip("?"))
        doc = soup(page(site, PATH + query))
        answer = doc.select_one("main .page-answer")
        words = answer.get_text()
        assert answer.select_one(".bd-answer-xi").get_text() == reply["names"]
        for entry in reply["xi"]:
            assert entry["player"]["short"] in words, (query, entry["player"]["short"])
        assert scan_labels([words]) == [], words
        links = doc.select("main a[href]")
        assert links[0]["class"] == ["bd-skip"] and links[0].get_text() == copy.SKIP_XI
        assert links[0]["href"] == "#bd-xi"
        target = doc.select_one("#bd-xi")
        assert target.name == "ol" and target["tabindex"] == "-1"
        assert target.select_one(".bd-slot")["data-slot"] == reply["xi"][0]["slot"]
    edited = soup(page(site, PATH + "?formation=4-3-3&xi=1-2-3-4-5-6-8-14-7-19-11"))
    assert edited.select_one("main .page-answer .bd-answer-xi") is None
    assert edited.select_one("main a.bd-skip")["href"] == "#bd-xi"


def test_each_plate_is_marked_with_its_place_class_and_lock_and_gold_only_where_selected(site):
    reply = pick(site, "formation=4-2-3-1&lock=ST.19")
    doc = soup(page(site, PATH + "?formation=4-2-3-1&lock=ST.19"))
    plates = {p["data-slot"]: p for p in doc.select(".bd-slots .bd-slot")}
    for entry in reply["xi"]:
        plate = plates[entry["slot"]]
        assert plate["data-level"] == str(entry["level"])
        assert plate["data-class"] == entry["position_class"]
        mark = plate.select_one(".bd-level")
        if entry["level"] > 1:
            assert mark.get_text() == copy.level_mark(entry["level"])
        else:
            assert mark is None
        assert (plate.select_one(".bd-lock") is not None) == entry["locked"]
        assert (plate.get("data-locked") is not None) == entry["locked"]
    assert sum(1 for p in plates.values() if p.get("data-selected") is not None) == 1
    assert any(x["level"] > 1 for x in reply["xi"]), "the case has a plate off its first choice"
    assert any(x["locked"] for x in reply["xi"])


# ------------------------------------------------------------------ LB-2: the reasons


@pytest.mark.parametrize("query", ["", "preset=goals&formation=4-4-2", "preset=recent"])
def test_every_picks_reasons_are_the_replys_facts_with_their_source_and_date(site, query):
    reply = pick(site, query)
    doc = soup(page(site, PATH + (f"?{query}" if query else "")))
    names = dict(copy.SOURCE_NAMES)
    for entry in reply["xi"]:
        panel = doc.select_one(f"#bd-why-{entry['slot']}")
        assert panel.select_one("h3").get_text() == entry["player"]["name"]
        assert panel.select_one(".bd-why-sentence").get_text() == entry["why"]["sentence"]
        rows = panel.select(".bd-facts tbody tr")
        facts = entry["why"]["facts"]
        assert len(rows) == len(facts)
        for row, fact in zip(rows, facts, strict=True):
            assert fact["label"] in row.th.get_text()
            cell = row.select("td")[0].get_text(" ", strip=True)
            if fact["value"] is None and fact["criterion"] != "pos":
                assert cell.startswith("—")
                if fact["missing"]:
                    assert fact["missing"] in cell
            else:
                assert cell.startswith(fact["text"]), (cell, fact["text"])
            source = row.select_one(".bd-fact-source").get_text(" ", strip=True)
            assert source.startswith(names[fact["source"]])
            if fact["as_of"]:
                assert row.select_one(".bd-fact-date") is not None
        nexts = panel.select(".bd-next li")
        assert len(nexts) == len(entry["why"]["next"])
        for item, row in zip(entry["why"]["next"], nexts, strict=True):
            assert row.select_one(".bd-next-fact").get_text() == item["text"]
            assert str(item["player"]["number"]) in row.select_one(".bd-next-name").get_text()


def test_every_number_on_the_board_and_in_the_comparison_is_the_replys(site):
    reply = pick(site)
    doc = soup(page(site))
    figure = doc.select_one(".bd-figure").get_text(" ", strip=True)
    picked = next(x for x in reply["formation"]["comparison"] if x["picked"])
    assert figure.startswith(f"{picked['first_choices']} of {len(reply['xi'])} ")
    minis = doc.select(".bd-minis .bd-mini")
    assert len(minis) == len(reply["formation"]["comparison"])
    # V4-06: the boards print the levels up to the last any board fills; the reply keeps the
    # padded vector.
    depth = max(n + 1 for x in reply["formation"]["comparison"] if x["xi"]
                for n, count in enumerate(x["levels"]) if count)
    for mini, item in zip(minis, reply["formation"]["comparison"], strict=True):
        assert mini.select_one(".bd-mini-shape").get_text() == item["formation"]
        dots = mini.select(".bd-dot")
        assert [d.get_text() for d in dots] == [str(x["number"]) for x in item["xi"]]
        assert [d.get("data-hollow") is not None for d in dots] == [
            x["level"] > 1 for x in item["xi"]]
        if not item["xi"]:
            continue
        assert mini.select_one(".bd-mini-figure b").get_text() == str(item["first_choices"])
        assert mini.select_one(".bd-mini-levels").get_text() == "By level: " + " · ".join(
            str(n) for n in item["levels"][:depth])
        assert not any(item["levels"][depth:])
        values = [dd.get_text() for dd in mini.select(".bd-mini-facts dd")]
        sums = ["—" if s["value"] is None else str(s["value"]) for s in item["sums"].values()]
        assert values == [str(item["listed"]), *sums]
        assert (mini.get("data-picked") is not None) == item["picked"]


def test_the_bench_keeps_the_squad_lists_order_and_the_pick_never_reorders_it(site):
    for query in ("", "preset=goals", "formation=3-5-2&out=9"):
        reply = pick(site, query)
        doc = soup(page(site, PATH + (f"?{query}" if query else "")))
        numbers = [b["data-number"] for b in doc.select(".bd-bench .bd-reserve")]
        assert numbers == [str(b["number"]) for b in reply["bench"]]
        assert doc.select_one(".bd-bench .ui-order").get_text() == reply["bench_order"]


# ------------------------------------------------------------------ LB-3, LB-5: the words


STATES = [
    "", "?preset=goals", "?preset=rotation",
    "?lists=" + ";".join(f"{f}:pos,named_last,load-,apps" for f in c.FAMILIES),
    "?preset=competition&formation=3-5-2",
    "?fixture=100009", "?opponent=90011-test-roma&venue=away", "?out=9&lock=LW.7",
    "?formation=4-3-3&out=1,13", "?rule=listed", "?rule=most.apps", "?allow=line",
    "?lists=MF:pos,goals~1,apps", "?list=RCM", "?ties=all",
    "?formation=4-3-3&xi=1-2-3-4-5-6-8-14-7-19-11",
    "?lists=XX:zz", "?out=99", "?fixture=999999",
]


@pytest.mark.parametrize("asked", STATES)
def test_every_word_on_the_page_passes_the_copy_guard_in_every_state(site, asked):
    reply = site.get(PATH + asked, follow_redirects=True)
    assert reply.status_code in (200, 422), (asked, reply.status_code)
    text = main_of(reply.text)
    assert scan_labels(visible_text(text)) == [], asked
    assert scan_labels(said(text)) == [], asked
    # No per-player total, weight or score: not a word, not an attribute (LB-3).
    for word in ("score", "rating", "weight", "total", "rank"):
        assert not re.search(rf'data-[\w-]*{word}', text), (asked, word)
    lowered = visible_text(text).lower()
    assert "recommend" not in lowered and " best " not in lowered


def test_the_pages_own_lines_and_shapes_pass_the_copy_guard():
    shapes = [copy.level_words(n) for n in (1, 2, 3, 11, 21)]
    shapes += [copy.plate_words("Right-back", "Zaga", level, label, locked)
               for level in (1, 3, None) for label in (None, "Lists this position first")
               for locked in (False, True)]
    shapes += [copy.said_move("Appearances, all competitions", "midfielders", n, 3)
               for n in (1, 2, 3)]
    shapes += [copy.said_remove("Goals, all competitions", "strikers"),
               copy.said_add("Goals in the last 6 matches", "wide players"),
               copy.said_reverse("Age on match day", "goalkeepers", "Younger first"),
               copy.said_window("Appeared in the last 3 matches", "defenders"),
               copy.said_floor("At least 3 of 6", "midfielders"),
               copy.floor_option(3, 6), copy.floor_option(4, None),
               copy.edited_place("Banda", "Right centre-back", 3, "Muro"),
               copy.edited_place("Banda", "Right centre-back", None, None),
               copy.sources_line(["Wikipedia", "football-data.org"]),
               copy.family_slots(["LCM", "DM", "RCM"]), copy.mini_words("4-3-3", 10, 11),
               copy.mini_words("3-5-2", None, 11), copy.count_line(1, "player", "players"),
               copy.LIST_IN_XI.format(role="left wing"),
               copy.LIST_OUT.format(names="9 Delantero"), copy.SCOPE.format(season="2026/27"),
               copy.OPPONENT_FACTS.format(club="Norte"), copy.fold_opponent("Norte", "home"),
               copy.fold_opponent("Test Roma", "Tue 24 Nov"), copy.fold_opponent(None, None),
               copy.fold_criteria("Season use", False), copy.fold_criteria("Goals", True)]
    assert scan_labels(list(copy.LINES)) == []
    assert scan_labels(shapes) == []
    assert scan_labels(list(copy.SOURCE_NAMES.values())) == []
    # The furniture says no "start", "minute" or "injury" (REC 10.8: the cannot-know lines'
    # words alone).
    for line in [*copy.LINES, *shapes]:
        assert not re.search(r"\b(start|minute|injur)", line.lower()), line


def test_about_holds_the_lines_verbatim_and_every_definition(site):
    doc = soup(page(site))
    about = doc.select_one("details.page-about")
    paragraphs = [p.get_text() for p in about.select(".ui-disclosure-body > p")]
    # LB-5, verbatim: PR 6.9's line.
    line = ("This pick applies your criteria to the season’s recorded facts. It is not a "
            "prediction of the manager’s team, and there is no rating behind it.")
    assert line in paragraphs and line == say.ABOUT_PICK
    assert scan_labels([line]) == []
    for sentence in (say.NO_RATING, say.NOT_FORECAST, *say.AGREEMENT_SHOWN, c.TIE_KEY):
        assert sentence in paragraphs, sentence
    # The scope line comes first under E-14's heading, before any figure (V1-B2-09).
    head = next(h for h in about.select("h3") if "E-14" in h.get_text())
    assert head.find_next_sibling("p").get_text() == say.E14_SCOPE
    definitions = {dt.get_text(): dd.get_text(" ", strip=True)
                   for dt, dd in zip(about.select(".bd-definitions dt"),
                                     about.select(".bd-definitions dd"), strict=True)}
    for item in c.CATALOGUE.values():
        if item.id in ("caps", "league_career"):
            continue
        assert definitions[item.label].startswith(item.definition), item.id
    cannot = [li.get_text() for li in doc.select("#bd-cannot li:not(.bd-cannot-missing)")]
    assert cannot == list(say.CANNOT_KNOW)
    # Then who is on no list, once, muted (V1-A1-04): the reply's own Players lines.
    body = pick(site)
    players = [m["why"] for m in body["missing"] if m["what"] in ("Players", "Sources")]
    assert [li.get_text() for li in doc.select("#bd-cannot li.bd-cannot-missing")] == players


# ------------------------------------------------------------------ LB-4: every change a GET


def _changes(doc: BeautifulSoup) -> list[str]:
    return [a["href"] for a in doc.select("a[data-bd-go]")]


def test_every_control_is_a_link_or_a_get_form_the_server_wrote(site):
    doc = soup(page(site))
    for form in doc.select("main form"):
        assert form["method"] == "get" and form["action"].startswith(PATH), form
    for link in doc.select("main a[data-bd-go]"):
        assert link["href"].startswith(PATH), link["href"]
        assert link.get("data-bd-key"), link
    # No control of the page posts, and no script decides what a control does.
    assert 'method="post"' not in page(site).lower()


def test_every_link_that_changes_the_pick_is_canonical_so_one_get_answers_it(site):
    doc = soup(page(site, PATH + "?lists=MF:pos,last,apps"))
    hrefs = list(dict.fromkeys(_changes(doc)))
    adjust = [h for h in hrefs if "lists=" in h]
    assert len(adjust) > 20, "the chips write their own links"
    sample = [*hrefs[:12], *adjust[::3]]
    for href in dict.fromkeys(sample):
        reply = site.get(href, follow_redirects=False)
        assert reply.status_code == 200, (href, reply.status_code, reply.headers.get("location"))


def test_moving_a_criterion_writes_the_list_with_the_two_swapped_and_says_so(site):
    doc = soup(page(site, PATH + "?lists=MF:pos,goals,apps"))
    family = doc.select_one('section.bd-family[aria-labelledby="bd-family-MF"]')
    chips = family.select(".bd-chip")
    assert [ch.select_one(".bd-chip-label").get_text() for ch in chips] == [
        "Listed position", "Goals, all competitions", "Appearances, all competitions"]
    down = chips[1].select_one('a[aria-label^="Move"][aria-label$="down"]')
    up = chips[2].select_one('a[aria-label^="Move"][aria-label$="up"]')
    assert html.unescape(down["href"]) == html.unescape(up["href"])
    assert "lists=MF:pos,apps,goals" in html.unescape(down["href"])
    assert down["data-bd-said"] == copy.said_move("Goals, all competitions",
                                                  c.FAMILY_WORDS["MF"], 3, 3)
    # The first chip cannot move up and the last cannot move down: no link, nothing to send.
    assert chips[0].select('a[aria-label$=" up"]') == []
    assert chips[-1].select('a[aria-label$=" down"]') == []
    # The moved list's page shows the new order.
    moved = soup(page(site, html.unescape(down["href"])))
    labels = [ch.select_one(".bd-chip-label").get_text() for ch in moved.select(
        'section.bd-family[aria-labelledby="bd-family-MF"] .bd-chip')]
    assert labels == ["Listed position", "Appearances, all competitions",
                      "Goals, all competitions"]


def test_a_query_in_another_spelling_is_sent_to_the_canonical_page(site):
    for asked, canonical in (
            ("?preset=season", ""), ("?lock=LW.7&out=9&preset=goals",
                                                 "?preset=goals&lock=LW.7&out=9"),
            ("?out=9,7", "?out=7,9"), ("?ties=ALL&list=rcm", "?list=RCM&ties=all"),
            ("?opponent=90002-norte&venue=away", "?fixture=100009")):
        reply = site.get(PATH + asked, follow_redirects=False)
        assert reply.status_code == 308, asked
        assert reply.headers["location"] == PATH + canonical, asked
    assert site.get(PATH + "/", follow_redirects=False).status_code == 308


# ------------------------------------------------------------------ LB-6, LB-7, LB-9


def test_open_on_the_lineup_board_names_the_same_xi_and_formation(site):
    for query in ("", "formation=4-4-2", "preset=goals"):
        reply = pick(site, query)
        doc = soup(page(site, PATH + (f"?{query}" if query else "")))
        board = doc.select_one(".bd-board-link")["href"]
        assert board == reply["share"]["board"]
        numbers = {x["slot"]: x["player"]["number"] for x in reply["xi"]}
        formation = reply["formation"]["picked"]
        expected = "-".join(str(numbers[s["role"]]) for s in FORMATIONS[formation])
        assert html.unescape(board) == f"/lineup?formation={formation}&xi={expected}&season=2026-27"


def test_an_edited_lineup_opens_on_the_board_as_the_reader_set_it(site):
    reply = pick(site, "formation=4-3-3")
    numbers = [x["player"]["number"] for x in reply["xi"]]
    bench = next(b for b in reply["bench"] if b["group"] == "FW")
    edited = list(numbers)
    st = [x["slot"] for x in reply["xi"]].index("ST")
    edited[st] = bench["number"]
    text = page(site, PATH + "?formation=4-3-3&xi=" + "-".join(map(str, edited)))
    doc = soup(text)
    assert doc.select_one(".bd-status").get_text() == copy.EDITED
    note = doc.select_one(".bd-board-note p").get_text()
    assert note.startswith("This 4-3-3 keeps 10 of the 11 picks; ")
    plates = {p["data-slot"]: p for p in doc.select(".bd-slots .bd-slot")}
    assert plates["ST"]["data-number"] == str(bench["number"])
    assert plates["ST"].get("data-changed") is not None
    assert sum(1 for p in plates.values() if p.get("data-changed") is not None) == 1
    by_slot = dict(zip([x["slot"] for x in reply["xi"]], edited, strict=True))
    expected = "-".join(str(by_slot[s["role"]]) for s in FORMATIONS["4-3-3"])
    assert html.unescape(doc.select_one(".bd-board-link")["href"]) == (
        f"/lineup?formation=4-3-3&xi={expected}&season=2026-27")
    back = doc.select_one(".bd-back-pick")["href"]
    assert html.unescape(back) == PATH + "?formation=4-3-3"
    # Copy link shares the reader's lineup, and says so (V1-B2-14).
    shared = doc.select_one("a.page-copy")
    assert html.unescape(shared["data-bd-copy"]).endswith("&xi=" + "-".join(map(str, edited)))
    assert shared["data-bd-copied"] == copy.COPIED_EDITED


def test_gold_is_the_selected_plates_alone():
    sheet = re.sub(r"/\*.*?\*/", "", (ROOT / "web" / "season" / "builder.css").read_text(
        encoding="utf-8"), flags=re.S)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet):
        if "var(--selected" in body:
            for selector in selectors.split(","):
                assert "[data-selected]" in selector, selector.strip()


def test_the_page_has_the_builder_lifetime_and_a_refused_link_the_missing_one(site):
    # A view whose pick read all it needed is kept an hour (LB-9), even where the opponent's
    # card waits for a list the warm run reads (it says so, line by line).
    reply = site.get(PATH, follow_redirects=False)
    assert reply.headers["vercel-cdn-cache-control"].startswith(
        "s-maxage=3600, stale-while-revalidate=86400")
    refused = site.get(PATH + "?lists=XX:zz", follow_redirects=False)
    assert refused.status_code == 422
    assert refused.headers["vercel-cdn-cache-control"].startswith("s-maxage=300")


def test_a_cold_page_spends_at_most_two_football_data_requests_and_a_warm_one_none():
    import pytest as _pytest

    patch = _pytest.MonkeyPatch()
    offline(patch)
    try:
        w = world()
        with TestClient(app_for(w)) as client:
            # Each view, cold or not, spends at most two (the pick's reads, then what the
            # opponent's card needs within what is left); once held, a view spends none.
            for asked in ("", "?preset=goals", "?formation=4-4-2"):
                before = len(w.calls)
                assert client.get(PATH + asked).status_code == 200
                assert len(w.calls[before:]) <= builder.CAP, w.calls[before:]
            # The card spends a view's unspent request on one past season of the meetings
            # (V1-R-04, as Match does): within the cap, and only until those seasons are held.
            for _ in range(len(H2H_PAST_SEASONS) + 1):
                before = len(w.calls)
                assert client.get(PATH).status_code == 200
                spent = w.calls[before:]
                assert len(spent) <= 1 and all("season=" in call for call in spent), spent
                if not spent:
                    break
            before = len(w.calls)
            for asked in ("?list=GK", "?ties=all", "?preset=recent"):
                assert client.get(PATH + asked).status_code == 200
            assert client.get(PANEL + "?preset=goals").status_code == 200
            assert w.calls[before:] == []
    finally:
        patch.undo()


# ------------------------------------------------------------------ states


def test_a_refused_link_says_so_once_and_shows_the_default_pick_below(site):
    text = page(site, PATH + "?lists=XX:zz", status=422)
    doc = soup(text)
    callout = doc.select_one(".bd-refused")
    assert callout["role"] == "alert"
    sentence = callout.p.get_text()
    assert "XX" not in sentence and "zz" not in sentence
    assert copy.REFUSED_BELOW in callout.get_text()
    assert len(doc.select(".bd-slots .bd-slot")) == 11
    assert doc.h1.get_text() == pick(site)["question"]
    # A shirt number the squad does not list is refused the same way.
    out = soup(page(site, PATH + "?out=99", status=422))
    assert out.select_one(".bd-refused p").get_text() == say.REFUSALS["shirt"]


def test_without_wikipedias_squad_list_the_page_is_the_designed_503_and_never_kept():
    import pytest as _pytest

    patch = _pytest.MonkeyPatch()
    offline(patch)
    try:
        with TestClient(app_for(world(), mediawiki=Wiki(down=True))) as client:
            reply = client.get(PATH)
            assert reply.status_code == 503
            doc = soup(reply.text)
            assert doc.select_one(".page-answer").get_text() == say.SQUAD_UNAVAILABLE
            assert doc.select_one(".page-actions a")["href"] == PATH
            assert "vercel-cdn-cache-control" not in reply.headers
            assert scan_labels(visible_text(main_of(reply.text))) == []
            panel = client.get(PANEL)
            assert panel.status_code == 503 and panel.headers["x-robots-tag"] == "noindex"
    finally:
        patch.undo()


def test_a_conflict_draws_the_empty_position_with_its_sentence_and_repairs(site):
    reply = pick(site, "formation=4-3-3&out=1,13")
    doc = soup(page(site, PATH + "?formation=4-3-3&out=1,13"))
    assert doc.select(".bd-slots a.bd-slot") == []
    empty = doc.select(".bd-slots .bd-slot-open[data-empty]")
    assert [e["data-slot"] for e in empty] == reply["conflict"]["slots"] == ["GK"]
    assert len(doc.select(".bd-slots .bd-slot-open")) == 11
    note = doc.select_one(".bd-board-conflict")
    assert note.p.get_text() == reply["conflict"]["sentence"]
    repairs = note.select(".bd-repair")
    assert [r.get_text() for r in repairs] == [r["label"] for r in reply["conflict"]["repairs"]]
    for link, repair in zip(repairs, reply["conflict"]["repairs"], strict=True):
        assert html.unescape(link["href"]) == PATH + "?" + repair["query"]
    assert doc.select_one(".bd-whys") is None
    assert doc.select_one(".bd-status").get_text() == copy.CONFLICT_HEAD


def test_unavailable_and_locked_players_show_with_their_undo(site):
    reply = pick(site, "lock=LW.7&out=9")
    doc = soup(page(site, PATH + "?lock=LW.7&out=9"))
    out = doc.select(".bd-out-list li")
    assert [li.select_one(".bd-out-number").get_text() for li in out] == ["9"]
    undo = out[0].select_one("a")
    assert html.unescape(undo["href"]) == PATH + "?lock=LW.7"
    assert doc.select_one(".bd-changes").get_text() == reply["unavailable"]["sentence"]
    lw = doc.select_one("#bd-why-LW")
    unlock = lw.select_one('a[data-bd-key="unlock-LW"]')
    assert html.unescape(unlock["href"]) == PATH + "?out=9"
    bench = doc.select_one('.bd-reserve[data-number="9"]')
    assert bench.get("data-out") is not None


def test_a_shared_link_with_a_declaration_says_it_on_the_board(site):
    """Critic W3-04: a copied link with a player marked unavailable (or locked) opened on an
    answer that did not say so, and the line saying what the declaration moved ("With Ala
    marked unavailable, the formation rule picks 3-5-2 rather than 4-3-3.") sat in the
    availability panel under the board, at y = 2585 at 1440 and 3477 on a phone. The line is
    on the board, above the pitch, once; a link with no declaration has none."""
    for query in ("out=7", "lock=LW.7&out=9", "out=9"):
        reply = pick(site, query)
        sentence = reply["unavailable"]["sentence"]
        assert sentence and sentence.startswith("With "), (query, sentence)
        doc = soup(page(site, PATH + "?" + query))
        board = doc.select_one("section.bd-board")
        note = board.select_one(".bd-board-note.bd-board-declared")
        assert note is not None and note.get_text(" ", strip=True) == sentence, query
        assert str(board).index("bd-board-declared") < str(board).index(
            'class="ln-field bd-pitch"'), query
        assert [p.get_text() for p in doc.select(".bd-changes")] == [sentence], query
    assert "bd-board-declared" not in page(site, PATH)


def test_another_club_is_picked_on_todays_facts_and_says_so(site):
    doc = soup(page(site, PATH + "?opponent=90011-test-roma&venue=away"))
    assert doc.h1.get_text() == "Which XI do your criteria pick against Test Roma?"
    assert doc.select_one(".bd-note-hypothetical").get_text() == say.HYPOTHETICAL
    summary = doc.select_one(".bd-another > summary")
    assert summary["aria-current"] == "true" and "Test Roma" in summary.get_text()
    chosen = doc.select_one(".bd-another select[name=opponent] option[selected]")
    assert chosen["value"] == "90011-test-roma"
    assert doc.select_one('.bd-another input[name=venue][value=away]').has_attr("checked")


def test_a_positions_list_and_the_ties_are_the_routes_own_replies(site):
    listed = site.get(B + "/list?slot=RCM").json()
    doc = soup(page(site, PATH + "?list=RCM"))
    box = doc.select_one("details#bd-lists")
    assert box.has_attr("open")
    assert box.select_one(".bd-list-head").get_text() == listed["sentence"]
    levels = box.select(".bd-list > .bd-list-level")
    assert [lv["data-level"] for lv in levels] == [str(r["level"]) for r in listed["levels"]]
    for block, row in zip(levels, listed["levels"], strict=True):
        names = [li.select_one(".bd-list-name").get_text(" ", strip=True)
                 for li in block.select(".bd-list-players > li")]
        assert names == [f"{p['number']} {p['short']}" for p in row["players"]]
        facts = [li.select_one(".bd-list-facts").get_text()
                 for li in block.select(".bd-list-players > li")]
        assert facts == [p["facts_text"] for p in row["players"]]
        behind = block.select_one(".bd-list-behind")
        assert (behind.get_text() if behind else None) == row["sentence"]
    assert box.select_one(".ui-order").get_text() == listed["order"]
    # The fragment answers the same list, for the script.
    part = site.get(PANEL + "?part=list&list=RCM")
    assert part.status_code == 200 and part.headers["x-robots-tag"] == "noindex"
    assert soup(part.text).select_one(".bd-list-head").get_text() == listed["sentence"]
    ties = site.get(B + "/ties").json()
    doc = soup(page(site, PATH + "?ties=all"))
    members = [p.get_text() for p in doc.select("#bd-ties .bd-ties-members p")]
    assert members == [ties["every"], ties["some"]]
    part = site.get(PANEL + "?part=ties")
    assert [p.get_text() for p in soup(part.text).select(".bd-ties-members p")] == members


_ADJUST_BODY = re.compile(r'(<div class="ui-disclosure-body bd-adjust-body">)(.*?)'
                          r'(</div></details>)(?=</div></section>)', re.S)


def _adjust_of(text: str) -> tuple[str, str]:
    """The Adjust criteria disclosure's opening tag and its body."""
    start = text.index('<details class="ui-disclosure bd-adjust" id="bd-adjust"')
    found = _ADJUST_BODY.search(text, start)
    assert found
    return text[start:text.index(">", start) + 1], found.group(2)


def _with_adjust(part: str, inner: str) -> str:
    """The fragment with the first HTML's Adjust criteria body put back (C15)."""
    head, _ = _adjust_of(part)
    _, whole = _adjust_of(inner)
    empty = '<div class="ui-disclosure-body bd-adjust-body"></div>'
    return part.replace(head, re.sub(r' data-bd-lazy="[^"]+"', "", head), 1) \
        .replace(empty, empty[:-6] + whole + "</div>", 1)


def test_the_fragment_is_the_pages_main_for_the_same_address(site):
    """The script's swap is the page's ``<main>``, but for Adjust criteria's body, which the
    fragment leaves for the script to fetch when the reader opens it (C15)."""
    for query in ("", "?preset=goals&formation=3-5-2", "?out=9"):
        full = page(site, PATH + query)
        inner = full[full.index(">", full.index("<main")) + 1:full.index("</main>")]
        part = site.get(PANEL + query, follow_redirects=False)
        assert part.status_code == 200 and part.headers["x-robots-tag"] == "noindex"
        head, body = _adjust_of(part.text)
        assert body == ""
        _, whole = _adjust_of(inner)
        lazy = html.unescape(re.search(r'data-bd-lazy="([^"]+)"', head).group(1))
        assert lazy == PANEL + (query + "&" if query else "?") + "part=adjust"
        assert _with_adjust(part.text, inner) == inner
        # The body on demand: the first HTML's, byte for byte, with the fragment's lifetime.
        fetched = site.get(lazy, follow_redirects=False)
        assert fetched.status_code == 200 and fetched.text == whole
        assert "bd-families" in whole and fetched.headers["x-robots-tag"] == "noindex"
    moved = site.get(PANEL + "?out=9,7", follow_redirects=False)
    assert moved.status_code == 308 and moved.headers["location"] == PANEL + "?out=7,9"


def test_the_page_names_no_banned_key_in_its_data_attributes(site):
    doc = soup(page(site))
    names = {attr for tag in doc.find_all(True) for attr in tag.attrs if attr.startswith("data-")}
    for name in names:
        parts = re.split(r"[-_]", name[5:])
        assert not set(parts) & set(BANNED_KEY_PARTS), name


# ------------------------------------------------------------------ R10: the page's script


def test_the_pages_script_orders_nothing_picks_nothing_and_fetches_only_its_fragment():
    script = (ROOT / "web" / "season" / "builder.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/|(?<![:'\"])//[^\n]*", "", script, flags=re.S)
    assert ".sort(" not in code and "localeCompare" not in code
    assert code.count("window.fetch(") == 1
    assert "window.Kit.fragment(PANEL + page.search)" in code
    assert "window.fetch(fragment.href" in code
    # No sentence of its own: every string with a space is a selector or a timing, never a
    # football line (the server writes those as data-bd-said and in the fragment).
    strings = [s for s in re.findall(r"'([^'\n]{3,})'", code) if " " in s
               and not re.search(r"[(){}=;+]|\w\.\w", s)]
    assert scan_labels(strings) == []
    # Storage only in try/catch, under its own key; the browser never computes a pick.
    assert "'galactico.builder.saved'" in code and "try {" in code
    for word in ("level", "criteria", "assign"):
        assert f"function {word}" not in code


def test_the_template_loads_lineups_sheet_the_kit_and_the_pages_script():
    template = (ROOT / "web" / "season" / "builder.html").read_text(encoding="utf-8")
    head = template[:template.index("</head>")]
    assert head.index("season/season-components.css") < head.index("lineup.css") < head.index(
        "season/builder.css")
    assert head.index("season/kit.js") < head.index("season/builder.js")
    assert 'data-season-page="builder"' in template


def test_role_names_on_the_page_are_studios(site):
    doc = soup(page(site))
    for panel in doc.select(".bd-why"):
        role = panel.select_one(".bd-why-role").get_text()
        assert role.startswith(ROLE_NAMES[panel["data-slot"]])


def test_the_matchday_squad_fact_offers_one_button_and_is_never_applied_by_default():
    """L2 root step: on a held world (the warm run has read the named lists), availability
    states who the last matchday squad left out, with one button whose link marks them; the
    board keeps them until the reader presses it."""
    from dataclasses import replace

    import pytest as _pytest
    import season_v4 as v4

    patch = _pytest.MonkeyPatch()
    offline(patch)
    try:
        w = world()
        extremo = next(p for p in v4.SQUAD if p.name == "Rafa Extremo")
        w.named[extremo.fd_id] = []
        w.squads[v4.MADRID.id] = tuple(replace(p, born="2000-05-06") if p.name == "Ruben Banda"
                                       else p for p in w.squads[v4.MADRID.id])
        with TestClient(app_for(w, mediawiki=Wiki(born={"Ruben Banda": "2000-05-06"}))) as client:
            catalog = client.app.state.catalog
            client.portal.call(catalog.teams, "la-liga")
            madrid = client.portal.call(catalog.madrid).value
            for person in madrid.people:
                if person.fd_id is not None:
                    client.portal.call(catalog.named, person.ref.key)
            # Re-pinned at root step V3 (D01): Recent's registered lists, written out (the
            # offered Recent leads with a floor that already puts Extremo behind).
            registered = "preset=recent&lists=" + ";".join(
                f"{f}:pos,last,named,apps" for f in ("GK", "CB", "FB", "MF", "W", "ST"))
            reply = pick(client, registered)
            line = reply["unavailable"]["not_named_last"]
            assert line is not None and "Extremo" in line["sentence"]
            doc = soup(page(client, PATH + "?" + registered))
            fact = doc.select_one(".bd-availability .bd-not-named")
            assert fact.p.get_text() == line["sentence"]
            buttons = fact.select("a.bd-mark-them")
            assert [b.get_text() for b in buttons] == [line["action"]] == ["Mark them unavailable"]
            assert html.unescape(buttons[0]["href"]) == PATH + "?" + line["query"]
            # Never applied by default: he is on the board, and nobody is marked unavailable.
            plates = {p["data-number"] for p in doc.select(".bd-slots .bd-slot")}
            assert str(extremo.shirt) in plates
            assert doc.select(".bd-out-list li") == []
            # Pressed, the link marks them, and the board re-picks without him.
            marked = soup(page(client, html.unescape(buttons[0]["href"])))
            assert str(extremo.shirt) not in {p["data-number"]
                                              for p in marked.select(".bd-slots .bd-slot")}
            assert str(extremo.shirt) in [li.select_one(".bd-out-number").get_text()
                                          for li in marked.select(".bd-out-list li")]
            # The named facts are football-data.org's: the page credits it.
            assert "Football data provided by the Football-Data.org API" in page(
                client, PATH + "?" + registered)
    finally:
        patch.undo()


# ------------------------------------------------------------------ the replay (root step L4)


@pytest.fixture(scope="module")
def replayed():
    """The app with the replay on (root step L4, after E-14 ran), its La Liga clubs held so
    the squad joins football-data.org's (synthetic data only)."""
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        patch.setattr(builder, "REPLAY", True)
        with TestClient(app_for(world())) as found:
            found.portal.call(found.app.state.catalog.teams, "la-liga")
            yield found


def test_a_played_match_replays_the_pick_from_the_facts_before_it(replayed):
    past = replayed.get(B + "/options").json()["past"]
    assert past, "the synthetic season has played matches"
    item = past[0]
    text = page(replayed, f"{PATH}?match={item['key']}")
    doc = soup(text)
    reply = replayed.get(B + f"/replay?match={item['key']}").json()
    # REC 8.10's question and the replay's answer, from the server.
    assert doc.h1.get_text() == reply["question"]
    assert doc.h1.get_text().startswith("Which XI did these criteria pick before ")
    assert doc.select_one(".page-answer .bd-answer-text").get_text() == reply["answer"]
    # Each plate is the reply's pick, marked appeared, not, or not attributable.
    plates = doc.select(".bd-slots .bd-slot[data-number]")
    marks = {True: "yes", False: "no", None: "unknown"}
    assert [(p["data-slot"], int(p["data-number"]), p["data-appeared"]) for p in plates] == [
        (x["slot"], x["player"]["number"], marks[x["appeared"]]) for x in reply["xi"]]
    note = doc.select_one(".bd-replay-note")
    assert note is not None and reply["replay"]["sentence"] in note.get_text()
    # The picker names the replayed match; no fixture is the chosen one.
    current = doc.select('.bd-fixtures [aria-current="true"]')
    assert len(current) == 1 and "Past matches" in current[0].get_text()
    chosen = doc.select_one('.bd-past select[name=match] option[selected]')
    assert chosen is not None and chosen["value"] == item["key"]
    # Every change keeps the match first; a fixture leaves the replay.
    fixtures = {a["href"] for a in doc.select("a.bd-fixture")}
    assert fixtures and all("match=" not in href for href in fixtures)
    for link in doc.select("a[data-bd-go]"):
        if link["href"] in fixtures:
            continue
        assert link["href"].startswith(f"{PATH}?match={item['key']}"), link["href"]
    for form in doc.select("form[data-bd-form]"):
        names = [i["name"] for i in form.select("input[type=hidden]")]
        if form.get("data-bd-key") in ("another-club", "past-match"):
            assert "match" not in names
        else:
            assert names[:1] == ["match"], form
    # Nothing to swap in a replay, and no list or ties for it.
    assert doc.select("[data-bd-swap]") == [] and doc.select("[data-bd-reserve]") == []
    assert doc.select_one("#bd-lists") is None and doc.select_one("#bd-ties") is None
    assert scan_labels(visible_text(text)) == []
    assert scan_labels([n["aria-label"] for n in doc.select("[aria-label]")]) == []


def test_a_replay_link_has_one_form_and_a_refused_one_shows_the_default_pick(replayed):
    key = replayed.get(B + "/options").json()["past"][0]["key"]
    moved = replayed.get(f"{PATH}?preset=goals&match={key}", follow_redirects=False)
    assert moved.status_code == 308
    assert moved.headers["location"] == f"{PATH}?match={key}&preset=goals"
    for asked, refusal in ((f"?match={key}&fixture=100008", "match_both"),
                           ("?match=nowhere-v-nobody-2026-01-01", "match")):
        text = page(replayed, PATH + asked, status=422)
        doc = soup(text)
        assert builder.MORE_REFUSALS[refusal] in doc.select_one(".bd-refused").get_text()
        assert doc.h1.get_text() == "Which XI do your criteria pick against Norte?"
    # The fragment is the page's main for the same replay.
    whole = page(replayed, f"{PATH}?match={key}")
    part = replayed.get(f"{PANEL}?match={key}", follow_redirects=False)
    assert part.status_code == 200
    inner = main_of(whole)[main_of(whole).index(">") + 1:-len("</main>")]
    assert _with_adjust(part.text, inner) == inner


def test_without_the_flag_a_match_link_is_sent_to_the_next_fixture(site, monkeypatch):
    monkeypatch.setattr(builder, "REPLAY", False)
    moved = site.get(f"{PATH}?match=100001", follow_redirects=False)
    assert moved.status_code == 308 and moved.headers["location"] == PATH
    assert soup(page(site)).select_one(".bd-past") is None


def test_the_archive_figure_is_printed_with_the_archives_credit(site):
    """Licence (CC BY 4.0, V1-A2-01): E-14's part B figure is worked out on the public
    archive, so wherever it is printed the archive is credited."""
    text = page(site)
    doc = soup(text)
    assert "1.34 per match" in doc.select_one("details.page-about").get_text()
    footer = doc.select_one("footer.site-footer").get_text(" ", strip=True)
    assert "Pappalardo et al. / Wyscout" in footer
    body = pick(site)
    assert any("1.34 per match" in line for line in body["lines"]["agreement"])
    assert "pappalardo" in body["credits"]
    replay = site.get(builder.PREFIX + "/replay?match=100001", follow_redirects=False).json()
    assert "pappalardo" in replay["credits"]


def test_a_link_to_a_fixture_that_has_started_keeps_its_criteria_against_the_next(site):
    """V1-B2-07: a saved or shared link names a fixture; from kick-off on, the page opens the
    same criteria against the next fixture (200), says so first, links the replay, and its
    canonical address drops the fixture. ``/pick`` keeps its 422 (the API is unchanged)."""
    asked = (f"{PATH}?fixture=100003&preset=recent&lists=GK:pos,apps&rule=listed&lock=ST.9"
             "&out=2")
    reply = site.get(asked, follow_redirects=False)
    assert reply.status_code == 200, reply.text[:300]
    doc = soup(reply.text)
    moved = doc.select_one(".bd-moved")
    assert moved is not None and copy.STARTED in moved.get_text()
    replay = moved.select_one("a")
    assert replay is not None and replay["href"].startswith(PATH + "?match=100003&")
    canonical = doc.select_one('link[rel="canonical"]')["href"]
    assert "fixture=" not in canonical
    for pair in ("preset=recent", "lists=GK:pos,apps", "rule=listed", "lock=ST.9", "out=2"):
        assert pair in canonical, pair
        assert pair in replay["href"], pair
    assert doc.select_one(".bd-refused") is None
    assert said(reply.text)  # the pick is drawn
    api_reply = site.get(builder.PREFIX + "/pick?fixture=100003&preset=recent",
                         follow_redirects=False)
    assert api_reply.status_code == 422


def test_save_keeps_the_criteria_without_the_fixture_and_copy_link_is_a_link(site):
    doc = soup(page(site, PATH + "?preset=recent&out=2"))
    save = doc.select_one("[data-bd-save]")["data-bd-save"]
    assert "fixture=" not in save and "opponent=" not in save and "match=" not in save
    assert "preset=recent" in save and "out=2" in save
    copy_link = doc.select_one("a.page-copy[data-bd-copy]")
    assert copy_link is not None and copy_link["href"] == copy_link["data-bd-copy"]
    assert "fixture=" in copy_link["href"]


def test_a_repeated_shirt_number_is_said_with_its_true_reason_on_the_page():
    """R8 (V1-A1-04): a player the squad list gives a shirt number it also gives another is
    on no list; the reply says so in its own words, and the page prints it once."""
    from dataclasses import replace as changed

    import season_v4 as v4
    import season_wiki as wiki

    dup = [changed(p, shirt=5) if p.name == "Rui Banda" else p for p in v4.SQUAD]
    zaga = next(p for p in v4.SQUAD if p.shirt == 5)
    original = wiki.squad_html
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        patch.setattr(wiki, "squad_html", lambda players=None: original(dup))
        with TestClient(app_for(world())) as client:
            body = pick(client)
            text = page(client)
    lines = [m["why"] for m in body["missing"] if m["what"] == "Players"]
    banda = [line for line in lines if "Rui Banda" in line]
    assert banda == [f"On no position’s list: Rui Banda. Wikipedia’s squad list gives him "
                     f"shirt number 5, which it also gives {zaga.name.split()[-1]}."]
    assert not any("doesn’t list them with a shirt number" in line for line in lines)
    doc = soup(text)
    printed = [li.get_text() for li in doc.select("#bd-cannot li.bd-cannot-missing")]
    assert banda[0] in printed and printed.count(banda[0]) == 1
    assert scan_labels(printed) == []


SEASON_REGISTERED = "lists=" + ";".join(f"{f}:pos,apps,last"
                                         for f in ("GK", "CB", "FB", "MF", "W", "ST"))
"""Season use as E-14 registered it (listed position first), written out."""


def test_a_picked_player_with_no_appearance_gets_the_line_and_the_mark_link(site):
    """V1-R-06 (G23): criteria that lead with listed position (Season use as registered) may
    pick a squad player with no appearance this season; the board says so as a fact, with
    "Mark unavailable", and the pick is unchanged. Re-pinned at root step V3: the offered
    Season use now leads with a floor (D01), so the registered lists are written out."""
    body = pick(site, SEASON_REGISTERED)
    unused = body["unavailable"]["unused"]
    zero = [x for x in body["xi"] if any(f["criterion"] == "apps" and f["value"] == 0
                                         for f in x["why"]["facts"])]
    assert zero, "the invented squad's default pick has a player with no appearance"
    assert [u["player"]["number"] for u in unused] == [x["player"]["number"] for x in zero]
    for item, entry in zip(unused, zero, strict=True):
        assert item["sentence"] == say.unused_sentence(entry["player"]["short"], 5)
        assert f"out={entry['player']['number']}" in item["query"]
        assert scan_labels([item["sentence"]]) == []
    doc = soup(page(site, PATH + "?" + SEASON_REGISTERED))
    lines = [p.get_text() for p in doc.select(".bd-unused p")]
    assert lines == [u["sentence"] for u in unused]
    link = doc.select_one(".bd-unused a")
    assert link is not None and link.get_text(strip=True) == copy.MARK_UNAVAILABLE


def test_below_the_board_the_strip_follows_its_sentence_and_the_bench_is_one_row(site):
    """C25 (a Phase V decision): the formation sentence, the mini boards right under it, the
    rule's definition behind a disclosure; the bench one row of plates in squad order."""
    doc = soup(page(site))
    section = doc.select_one("section.bd-formations")
    order = [child.get("class", [None])[0] for child in section.find_all(recursive=False)]
    assert order.index("bd-formation-sentence") + 1 == order.index("bd-minis")
    assert section.select_one("details.bd-rule-why .bd-rule-sentence") is not None
    bench = doc.select_one("section.bd-bench")
    rows = bench.select("ul.bd-bench-row")
    assert len(rows) == 1 and bench.select(".ln-bench-title") == []
    numbers = [int(b["data-number"]) for b in rows[0].select("[data-number]")]
    assert numbers == [b["number"] for b in pick(site)["bench"]]


def test_every_formation_rule_option_carries_a_short_name_for_a_narrow_phone(site):
    """N-W06 (V2-B R2, root step V3): ``builder.js`` shows an option's ``data-bd-short`` as the
    closed label at 360 px or narrower; the option keeps its whole label."""
    doc = soup(page(site))
    options = doc.select('select[name="rule"] option')
    assert options
    shorts = {o["value"]: o.get("data-bd-short") for o in options}
    # Re-pinned in Phase W (D02): listed position reads every position an article lists.
    assert shorts["first"] == "First choices" and shorts["listed"] == "Listed positions"
    for value, short in shorts.items():
        assert short, value
        if value.startswith("most."):
            assert short.startswith("Most: ")
        assert len(short) < len(next(o for o in options if o["value"] == value).text)


def test_the_offered_season_use_puts_players_who_have_appeared_first(site):
    """D01 (root step V3, ADR-0038's Phase V note): Season use, the default, leads every list
    with "at least 1 appearance this season", then listed position, so where a squad player
    who has appeared is eligible, no player without an appearance is picked; Recent leads with
    "appeared in at least 1 of the last 6". The registered presets stay as E-14 froze them."""
    body = pick(site)
    assert body["unavailable"]["unused"] == []
    assert all(f["value"] != 0 for x in body["xi"] for f in x["why"]["facts"]
               if f["criterion"] == "apps")
    registered = pick(site, SEASON_REGISTERED)
    assert registered["unavailable"]["unused"], "the registered lists pick one with none"
    options = site.get(B + "/options").json()
    presets = {p["id"]: p for p in options["presets"]}
    assert {tuple(v) for v in presets["season"]["lists"].values()} == {
        ("apps~1", "pos", "apps", "last")}
    assert {tuple(v) for v in presets["recent"]["lists"].values()} == {
        ("last~1", "pos", "last", "named")}
    assert presets["season"]["note"].startswith("Players who have appeared this season first")
    doc = soup(page(site))
    about = doc.get_text(" ", strip=True)
    assert "the figures above are for the presets as registered" in about
