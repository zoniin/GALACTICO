"""The lineup builder page's own formation rules (PLAN L5-B; REC 4.5, ADR-0038 4 and 7).

The reader may write rules that pick the formation from one fact of the opponent's record
(``builder/rules.py``, L5-A, evaluates them). The page draws the editor and the rules in force.
Each test targets one way the page could mislead a reader or break a rule:

- a rule the reader did not write, shown or filled in for him (REC 4.1: none ships by default);
- an editor that needs script, sends anything but a GET the server reads, or lands on a link
  in a spelling the server would send elsewhere (one 308, then canonical links only);
- a fact's value, a rule's verdict or a fixture's shape on the page that is not the reply's
  (R8, R10: the page prints the server's words and orders nothing);
- a rule that chose the formation without its Heuristic label (ADR-0001);
- a Move up, Remove or fixture link that is not the reply's own rule in the order written;
- a word the copy guard refuses, in any state of the editor (R3);
- a script that orders, evaluates or submits the editor on its own (R10).

Every club, player and count is invented (``season_v4``, ``season_wiki``); nothing leaves the
process.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_builder_api import app_for, offline, world

from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.builder import page as builder_page
from galactico.match_centre.builder import page_copy as copy
from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder import rules as own

ROOT = Path(__file__).resolve().parent.parent
PATH = builder_page.PATH
PANEL = builder_page.PANEL
B = builder.PREFIX

APPLIES = "mine:conceded.ge.4.4-2-3-1"
"""Norte, the next opponent, have conceded 5 goals in 3 La Liga matches: this applies."""
NOT = "mine:place.le.2.3-5-2"
"""Norte are 3rd: not within the first 2, so this does not apply."""
UNREAD = "mine:wins5.ge.3.4-4-2"
"""Only 3 of Norte's results are in the sources: the last five can't be read."""
SEVERAL = "mine:place.le.2.3-5-2,conceded.ge.4.4-2-3-1,wins5.ge.3.4-4-2"
"""Three rules: the first doesn't apply, the second does, the third is not tried."""
BLOCKED = "mine:scored.ge.1.3-5-2&lock=LW.7"
"""The rule applies, but the shape it names has no left wing, where a player is locked."""
STATES = ["", f"rule={APPLIES}", f"rule={NOT}", f"rule={UNREAD}", f"rule={SEVERAL}",
          f"rule={BLOCKED}", f"fixture=100009&rule={APPLIES}", "preset=goals&formation=4-4-2",
          f"match=200003&rule={APPLIES}"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    offline(monkeypatch)


@pytest.fixture(scope="module")
def site():
    patch = pytest.MonkeyPatch()
    offline(patch)
    w = world()
    with TestClient(app_for(w)) as client:
        client.world = w
        # A cold view is partial by design (PLAN 3.6); the views before it fill the catalogue.
        for _ in range(3):
            client.get(PATH)
        yield client
    patch.undo()


def page(client: TestClient, query: str = "", *, status: int = 200) -> str:
    path = PATH + (f"?{query}" if query else "")
    reply = client.get(path, follow_redirects=False)
    assert reply.status_code == status, (path, reply.status_code, reply.text[:300])
    return reply.text


def pick(client: TestClient, query: str = "") -> dict:
    reply = client.get(B + "/pick" + (f"?{query}" if query else ""), follow_redirects=False)
    assert reply.status_code == 200, reply.text[:300]
    return reply.json()


def soup(text: str) -> BeautifulSoup:
    return BeautifulSoup(text, "html.parser")


def card(text: str):
    found = soup(text).select_one("section.bd-mine")
    assert found is not None, "no rule card on the page"
    return found


def query_of(href: str) -> str:
    return urlsplit(href).query


# ------------------------------------------------------------------ none ships by default


def test_no_rule_is_written_for_the_reader_and_the_editor_starts_empty(site):
    text = page(site)
    mine = card(text)
    assert mine["data-state"] == "none"
    assert pick(site)["formation"]["mine"] is None
    # No rule is in force, so there is no verdict, no rule row and no fixture run.
    assert mine.select(".bd-mine-verdict, .bd-mine-clause, .bd-mine-run") == []
    # The number is the reader's to write: no value, no suggestion.
    number = mine.select_one('input[name="rule_value"]')
    assert number is not None and not number.has_attr("value")
    assert number.has_attr("required")
    # The formation rule's menu offers the menu's rules only; nothing names a rule of his.
    options = [o["value"] for o in soup(text).select('.bd-rule-form select[name="rule"] option')]
    assert not any(v.startswith(own.PREFIX) or v == "mine" for v in options)
    # The board's status is the default rule's, not labelled as the reader's.
    status = soup(text).select_one(".bd-status")
    assert not status.has_attr("data-evidence")


def test_the_editor_is_a_get_form_of_the_apis_four_fields_with_the_views_own_inputs(site):
    query = "preset=goals&formation=4-4-2&lock=GK.1&out=11"
    text = page(site, query)
    form = card(text).select_one("form.bd-mine-form")
    assert form["method"] == "get" and form["action"] == PATH
    names = [f["name"] for f in form.select("select, input:not([type=hidden])")]
    assert names == [own.FIELDS[k] for k in ("fact", "op", "value", "shape")]
    hidden = [(i["name"], i["value"]) for i in form.select("input[type=hidden]")]
    # The view's own inputs ride along, except the formation and the rule: a rule picks the
    # formation, so a chosen one would drop it.
    expected = [p for p in parse_qsl(query) if p[0] not in ("formation", "rule")]
    assert hidden == expected
    # Its menus are /options' "mine", in their order.
    menu = site.get(B + "/options").json()["mine"]
    facts = form.select('select[name="rule_fact"] option')
    assert [o["value"] for o in facts] == [f["id"] for f in menu["facts"]]
    assert [o.get_text() for o in facts] == [f["phrase"] for f in menu["facts"]]
    for option, fact in zip(facts, menu["facts"], strict=True):
        assert option["data-bd-min"] == str(fact["least"])
        assert option["data-bd-max"] == str(fact["most"])
    shapes = [o["value"] for o in form.select('select[name="rule_shape"] option')]
    assert shapes == menu["shapes"] == list(builder.MENU)
    # Each kind of fact's comparisons in their own group, the words the server wrote.
    groups = form.select('select[name="rule_op"] optgroup')
    words = {g["data-bd-facts"]: [(o["value"], o.get_text()) for o in g.select("option")]
             for g in groups}
    for fact in menu["facts"]:
        group = next(k for k in words if fact["id"] in k.split())
        assert words[group] == [(o["id"], o["label"]) for o in fact["ops"]]


def test_each_fact_carries_the_replys_reading_for_this_opponent(site):
    reply = pick(site)
    readings = {r["fact"]: r for r in reply["formation"]["readings"]}
    form = card(page(site)).select_one("form.bd-mine-form")
    for option in form.select('select[name="rule_fact"] option'):
        reading = readings[option["value"]]
        if reading["text"]:
            assert option["data-bd-now"] == copy.mine_now(reading["text"])
            assert option["data-bd-now"].startswith("Now: Norte ")
        else:
            assert option["data-bd-now"] == reading["why"]
    # The first fact's line is in the HTML, so it reads with script off.
    shown = form.select_one("[data-bd-mine-now]")
    first = form.select_one('select[name="rule_fact"] option[selected]')
    assert shown.get_text() == first["data-bd-now"]


def test_sending_the_form_is_one_308_to_the_canonical_rule_and_its_page_shows_it(site):
    fields = {"rule_fact": "conceded", "rule_op": "ge", "rule_value": "4",
              "rule_shape": "4-2-3-1"}
    asked = "&".join(f"{k}={v}" for k, v in fields.items())
    reply = site.get(f"{PATH}?preset=goals&{asked}", follow_redirects=False)
    assert reply.status_code == 308
    target = reply.headers["location"]
    assert query_of(target) == f"preset=goals&rule={APPLIES}"
    # The canonical link is answered, not sent on again.
    text = page(site, query_of(target))
    assert card(text)["data-state"] == "applies"
    # The panel (the script's swap) follows the same 308.
    panel = site.get(f"{PANEL}?preset=goals&{asked}", follow_redirects=False)
    assert panel.status_code == 308
    assert query_of(panel.headers["location"]) == f"preset=goals&rule={APPLIES}"
    # With rules written, the form carries them, so a second rule goes on the end.
    form = card(text).select_one("form.bd-mine-form")
    hidden = dict((i["name"], i["value"]) for i in form.select("input[type=hidden]"))
    assert hidden["rule"] == APPLIES
    more = site.get(f"{PATH}?preset=goals&rule={APPLIES}&rule_fact=place&rule_op=le"
                    "&rule_value=2&rule_shape=3-5-2", follow_redirects=False)
    assert more.status_code == 308
    assert query_of(more.headers["location"]) == (
        f"preset=goals&rule={APPLIES},place.le.2.3-5-2")


def test_a_rule_the_server_refuses_says_so_once_above_the_default_pick(site):
    text = page(site, "rule_fact=place&rule_op=le&rule_value=&rule_shape=3-5-2", status=422)
    refused = soup(text).select(".bd-refused")
    assert len(refused) == 1
    assert own.REFUSALS["empty"] in refused[0].get_text()
    assert card(text)["data-state"] == "none"
    assert len(soup(text).select(".bd-slots .bd-slot")) == 11
    # A condition that holds for every opponent is no condition.
    text = page(site, "rule=mine:wins5.le.5.4-4-2", status=422)
    assert own.REFUSALS["always"] in soup(text).select_one(".bd-refused").get_text()


# ------------------------------------------------------------------ the rules in force


@pytest.mark.parametrize("rule", [APPLIES, NOT, UNREAD, SEVERAL, BLOCKED])
def test_the_rules_in_force_are_the_replys_in_written_order_with_each_verdict(site, rule):
    reply = pick(site, f"rule={rule}")
    formation = reply["formation"]
    mine = formation["mine"]
    found = card(page(site, f"rule={rule}"))
    assert found["data-state"] == ("applies" if mine["picked"] else "not")
    # The verdict is the server's formation line, word for word.
    verdict = re.sub(r"\s+", " ", found.select_one(".bd-mine-verdict").get_text()).strip()
    assert verdict == re.sub(r"\s+", " ", formation["sentence"]).strip()
    rows = found.select(".bd-mine-clause")
    assert [r.select_one(".bd-mine-clause-words").get_text() for r in rows] == [
        k["words"] for k in mine["clauses"]]
    for row, clause in zip(rows, mine["clauses"], strict=True):
        expected = ("untried" if not clause["tried"] else
                    {True: "applies", False: "not", None: "unread"}[clause["applies"]])
        if expected == "applies" and not mine["picked"]:
            expected = "blocked"
        assert row["data-check"] == expected
        if len(rows) > 1:
            assert row.select_one(".bd-mine-check").get_text(strip=True) == copy.MINE_CHECKS[
                expected]
        else:
            # One rule: the verdict above says it; the row doesn't repeat it (C21).
            assert row.select_one(".bd-mine-check") is None
    # Heuristic, as ADR-0001 draws it, on the card; the board's status where the rule chose.
    badge = found.select_one('.ui-badge[data-evidence="HEURISTIC"]')
    assert badge is not None and badge.get_text(strip=True) == copy.HEURISTIC
    status = soup(page(site, f"rule={rule}")).select_one(".bd-status")
    assert status["data-evidence"] == "HEURISTIC"
    assert status.get_text() == formation["rule_label"]
    assert found.select_one(".bd-mine-note").get_text() == mine["line"]


def test_move_up_and_remove_are_the_rule_in_another_order_or_without_one_and_canonical(site):
    text = page(site, f"rule={SEVERAL}")
    mine = pick(site, f"rule={SEVERAL}")["formation"]["mine"]
    rows = card(text).select(".bd-mine-clause")
    texts = [f'{k["fact"]}.{k["op"]}.{k["value"]}.{k["shape"]}' for k in mine["clauses"]]
    for n, row in enumerate(rows):
        links = {a["aria-label"]: a["href"] for a in row.select("a.bd-tool")}
        remove = links[copy.mine_remove(n + 1, True)]
        assert dict(parse_qsl(query_of(remove)))["rule"] == mine["clauses"][n]["without"]
        if n == 0:
            assert copy.mine_move(1) not in links
            continue
        order = list(texts)
        order[n - 1], order[n] = order[n], order[n - 1]
        moved = links[copy.mine_move(n + 1)]
        assert dict(parse_qsl(query_of(moved)))["rule"] == own.PREFIX + ",".join(order)
        for href in (remove, moved):
            assert site.get(href, follow_redirects=False).status_code == 200, href
    # The last rule removed: the link drops "rule", and the default rule decides again.
    one = card(page(site, f"preset=goals&rule={APPLIES}"))
    remove = one.select_one(f'a.bd-tool[aria-label="{copy.mine_remove(1, False)}"]')["href"]
    assert remove == f"{PATH}?preset=goals"
    remove_all = one.select_one("a.bd-mine-remove")["href"]
    assert remove_all == f"{PATH}?preset=goals"
    assert card(page(site, "preset=goals"))["data-state"] == "none"
    # Three rules at most: no form to add a fourth, and the line says why.
    full = card(text)
    assert full.select("form.bd-mine-form") == []
    assert full.select_one(".bd-mine-full").get_text() == copy.MINE_FULL


def test_the_rules_against_the_next_fixtures_are_the_replys_each_a_link_with_the_same_rule(site):
    mine = pick(site, f"preset=goals&rule={SEVERAL}")["formation"]["mine"]
    runs = card(page(site, f"preset=goals&rule={SEVERAL}")).select(".bd-mine-run")
    assert len(runs) == len(mine["ahead"]) and runs
    menus = site.get(B + "/options").json()
    order = [f["key"] for f in menus["fixtures"]]
    for run, item in zip(runs, mine["ahead"], strict=True):
        shape = run.select_one(".bd-mine-run-shape").get_text()
        assert shape == (item["shape"] or copy.MINE_RUN_NO)
        assert run["data-applies"] == ("blocked" if item.get("blocked") else
                                       "yes" if item["shape"] else "no")
        assert run["aria-label"] == item["sentence"]
        if item["applied"] is not None:
            assert run.select_one(".bd-mine-run-tag").get_text() == copy.mine_clause_tag(
                item["applied"] + 1)
        if run.name == "a":
            pairs = dict(parse_qsl(query_of(run["href"])))
            assert pairs["rule"] == SEVERAL and pairs["preset"] == "goals"
            first = order.index(item["fixture"]) == 0
            assert pairs.get("fixture") == (None if first else item["fixture"])
            assert site.get(run["href"], follow_redirects=False).status_code == 200
            assert run.select_one(".bd-mine-run-here") is None
        else:
            # The fixture shown: marked, in words as well as by its outline, and not a link.
            assert run["aria-current"] == "true"
            assert item["fixture"] == order[0]
            assert run.select_one(".bd-mine-run-here").get_text() == copy.MINE_RUN_HERE
    assert [r.select_one(".bd-mine-run-club").get_text().split(" · ")[0] for r in runs] == [
        item["opponent"] for item in mine["ahead"]]


def test_a_shape_the_rule_names_that_cant_be_taken_is_drawn_faint_with_the_servers_line(site):
    mine = pick(site, f"rule={BLOCKED}")["formation"]["mine"]
    assert mine["picked"] is False and mine["named"] == "3-5-2"
    text = page(site, f"rule={BLOCKED}")
    found = card(text)
    assert found["data-state"] == "not"
    assert found.select_one(".bd-mine-clause")["data-check"] == "blocked"
    blocked = [item for item in mine["ahead"] if item.get("blocked")]
    assert blocked, "the stub's locked left wing blocks 3-5-2 at every fixture"
    runs = {r["aria-label"]: r for r in found.select(".bd-mine-run")}
    for item in blocked:
        run = runs[item["sentence"]]
        assert run["data-applies"] == "blocked"
        assert run.select_one(".bd-mine-run-why").get_text() == item["blocked"]
    # The board is the default rule's shape, and the strip's tag on 3-5-2 is dashed.
    assert soup(text).select_one(".bd-shape-name").get_text().endswith(
        pick(site, f"rule={BLOCKED}")["formation"]["picked"])
    tag = next(m.select_one(".bd-mini-tag") for m in soup(text).select(".bd-mini")
               if m.select_one(".bd-mini-shape").get_text() == "3-5-2")
    assert tag.has_attr("data-mine") and tag.get_text() == copy.MINE_TAG


def test_the_strip_tags_the_shape_the_rule_names_and_the_answer_says_it_is_his(site):
    reply = pick(site, f"rule={APPLIES}")
    named = [x["formation"] for x in reply["formation"]["comparison"] if x["rule_names"]]
    text = page(site, f"rule={APPLIES}")
    tags = {m.select_one(".bd-mini-shape").get_text(): m.select_one(".bd-mini-tag")
            for m in soup(text).select(".bd-mini")}
    assert [k for k, t in tags.items() if t is not None and t.get_text() == copy.MINE_TAG] == (
        named)
    assert soup(text).select_one(".page-answer .bd-answer-text").get_text() == reply["answer"]
    # The rule select shows the reader's rule as chosen, its value the link's own rule.
    chosen = soup(text).select_one('.bd-rule-form select[name="rule"] option[selected]')
    assert chosen["value"] == APPLIES and chosen.get_text() == reply["formation"]["rule_label"]


def test_a_replay_keeps_the_match_first_in_the_editor_and_shows_the_rule(site):
    text = page(site, f"match=200003&rule={APPLIES}")
    found = card(text)
    form = found.select_one("form.bd-mine-form")
    hidden = [(i["name"], i["value"]) for i in form.select("input[type=hidden]")]
    assert hidden[0] == ("match", "200003")
    assert ("rule", APPLIES) in hidden
    reply = site.get(f"{PATH}?match=200003&rule_fact=place&rule_op=le&rule_value=4"
                     "&rule_shape=3-5-2", follow_redirects=False)
    assert reply.status_code == 308
    assert query_of(reply.headers["location"]) == "match=200003&rule=mine:place.le.4.3-5-2"


def test_the_fragment_draws_the_same_rule_card_as_the_page(site):
    text = page(site, f"rule={SEVERAL}")
    panel = site.get(f"{PANEL}?rule={SEVERAL}", follow_redirects=False)
    assert panel.status_code == 200
    assert str(card(panel.text)) == str(card(text))


# ------------------------------------------------------------------ words and keys


@pytest.mark.parametrize("asked", STATES)
def test_every_word_of_the_rule_card_passes_the_copy_guard(site, asked):
    text = page(site, asked)
    found = card(text)
    words = visible_text(str(found))
    assert scan_labels(words) == [], (asked, scan_labels(words))
    for node in found.select("[aria-label], [title], [data-bd-now], [data-bd-said], "
                             "[placeholder], optgroup[label]"):
        for attr in ("aria-label", "title", "data-bd-now", "data-bd-said", "placeholder",
                     "label"):
            if node.has_attr(attr):
                assert scan_labels(node[attr]) == [], (attr, node[attr])


def test_the_rule_cards_own_lines_and_shapes_pass_the_copy_guard():
    lines = [copy.MINE_HEAD, copy.MINE_LEDE, copy.MINE_IS, copy.MINE_PICK, copy.MINE_GO,
             copy.MINE_ADD, copy.MINE_ADD_GO, copy.MINE_FULL, copy.MINE_FACT, copy.MINE_OP,
             copy.MINE_VALUE, copy.MINE_SHAPE, copy.MINE_OPS_OTHER, copy.MINE_YOURS,
             *copy.MINE_CHECKS.values(), copy.MINE_SAID_REMOVED, copy.MINE_RUNS,
             copy.MINE_RUN_NO, copy.MINE_RUN_HERE, copy.MINE_HEADS, copy.MINE_TAG,
             copy.MINE_ORDER, copy.HEURISTIC]
    assert set(lines) <= set(copy.LINES)
    shapes = [copy.mine_if("Norte"), copy.mine_now("Norte are 3rd in La Liga."),
              copy.mine_now("Norte are 3rd in La Liga.", replay=True),
              copy.mine_said_removed("Most positions with the first player on their list"),
              *(copy.mine_move(n) for n in (2, 3)), *(copy.mine_said_moved(n) for n in (1, 2)),
              *(copy.mine_remove(n, s) for n in (1, 2, 3) for s in (True, False)),
              copy.mine_remove_all(1), copy.mine_remove_all(3), copy.mine_clause_tag(2)]
    for text in [*lines, *shapes]:
        assert scan_labels(text) == [], (text, scan_labels(text))
    # "Now:" never doubles a full stop the reply's sentence already has.
    assert copy.mine_now("Norte are 3rd in La Liga.") == "Now: Norte are 3rd in La Liga."


def test_the_cards_data_attributes_name_no_banned_key(site):
    text = page(site, f"rule={SEVERAL}")
    attrs = {}
    for node in card(text).find_all(True):
        for name in node.attrs:
            if name.startswith("data-"):
                attrs[name[5:].replace("-", "_")] = True
    assert banned_key_paths(attrs, parts=BANNED_KEY_PARTS) == []


# ------------------------------------------------------------------ the script


def test_the_script_never_sends_the_rule_form_on_a_change_nor_orders_or_evaluates_anything():
    script = (ROOT / "web" / "season" / "builder.js").read_text(encoding="utf-8")
    assert ".sort(" not in script
    # A change in the rule form shows the fact's own line and bounds, and returns: the rule
    # goes to the server only with its button.
    handler = script[script.index("main.addEventListener('change'"):]
    handler = handler[:handler.index("});") + 3]
    mine = handler.index(".bd-mine-form")
    assert "mineFact(form)" in handler[mine:handler.index("return;", mine)]
    assert handler.index("return;", mine) < handler.index("send(form)")
    body = script[script.index("function mineFact"):script.index("// ---", script.index(
        "function mineFact"))]
    # It reads the server's attributes; it never compares a value with the threshold.
    assert "data-bd-now" in body and ".bd-mine-value input" in body
    assert not re.search(r"\.value\s*[<>]=?|parseInt|Number\(", body)


def test_several_rules_say_heuristic_in_the_plural_and_buttons_follow_their_rule(site):
    """C20: the heuristic line is plural with several rules; C19: each rule's Move up and
    Remove are keyed by the rule's own clause, so focus follows the rule that moved."""
    from galactico.match_centre.builder import rules as own

    rule = "mine:place.le.2.3-5-2,place.ge.3.4-2-3-1"
    text = page(site, f"rule={rule}")
    found = card(text)
    assert own.HEURISTIC_LINES in found.get_text() and own.HEURISTIC_LINE not in (
        found.get_text())
    keys = [a.get("data-bd-key") for a in found.select(".bd-mine-tools a")]
    assert "rule-place-ge-3-4-2-3-1-up" in keys
    assert "rule-place-le-2-3-5-2-remove" in keys and "rule-place-ge-3-4-2-3-1-remove" in keys
    assert not any(k and k.startswith("mine-1") for k in keys)
    assert scan_labels([own.HEURISTIC_LINES]) == []


def test_a_replay_leaves_the_rules_runs_against_coming_fixtures_out_and_says_so(site):
    """C18: in a replay the rule card's runs against the coming fixtures would leave the
    replay: left out, with one line saying why."""
    from galactico.match_centre.builder import page_copy as words

    reply = site.get("/lineup/builder?match=100001&rule=mine:place.le.3.4-2-3-1",
                     follow_redirects=True)
    assert reply.status_code == 200
    found = card(reply.text)
    assert found.select(".bd-mine-run") == []
    assert words.MINE_RUNS_REPLAY in html.unescape(found.get_text())


def test_in_a_replay_the_rule_card_reads_the_fact_before_the_match():
    """Root step V3 (N-G24): the rule card's fact line in a replay says "Before the match",
    never "Now"."""
    assert copy.mine_now("Norte are 3rd in La Liga.", replay=True) == (
        "Before the match: Norte are 3rd in La Liga.")
