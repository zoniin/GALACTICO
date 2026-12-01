"""The reader's own formation rules (``builder/rules.py`` and their wiring in ``routes.py``,
PLAN L5-A; REC 4.5, ADR-0038 4 and 7; R3, R8, R9).

A rule is the only route by which an opponent fact chooses a formation, and it is the reader's.
Each test targets one way it could mislead a reader or break a rule:

- a default rule: a preset, a menu, a default link or a constant in the server's code that
  carries a rule the reader did not write (REC 4.1);
- a link in two spellings (a missing 308), a rule the grammar should refuse taken as read, a
  refusal that echoes the link, a rule kept under a formation the reader chose;
- a rule judged on facts from the fixture's day or later (R9), or a missing fact read as 0
  (R8);
- a rule's fact that is not the opponent card's for the same fixture;
- a verdict the server's sentence does not state, or a number in it not in the reply (R8);
- a pick under the reader's rule not labelled HEURISTIC (ADR-0001), or an answer and an
  opponent line that still say nothing connects the record to a formation;
- a rule whose shape can't be taken (a lock it lacks) taken anyway, or the default rule not
  said where the reader's doesn't apply;
- a word the copy guard bans, or a key the key guard refuses, in any shape (R3, B5).

Every club, player and count is invented (``season_v4``, ``season_wiki``); nothing leaves the
process.
"""

from __future__ import annotations

import ast
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_builder_api import B, app_for, get, guarded, offline, world

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder import rules
from galactico.match_centre.builder.facts import Fixture, fixture_of
from galactico.match_centre.season import derive
from galactico.match_centre.season.model import Side, TeamRef

SHAPES = builder.MENU
TODAY = date(2026, 11, 27)
NORTE = TeamRef(key="90002-norte", fd_id=90002, name="Norte CF", short="Norte", plate="NOR")


def clean(text: str) -> None:
    assert scan_labels(text) == [], text


@pytest.fixture(scope="module")
def client():
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        with TestClient(app_for(world())) as found:
            found.portal.call(found.app.state.catalog.teams, "la-liga")
            yield found


@pytest.fixture(scope="module")
def reads(client):
    return client.portal.call(builder.read, client.app.state.catalog)


def pick(client, query: str = "") -> dict:
    reply = get(client, "/pick" + query)
    assert reply.status_code == 200, (query, reply.status_code, reply.text[:300])
    return guarded(reply)


# ------------------------------------------------------------------ the grammar


@pytest.mark.parametrize("text, canonical", [
    ("mine:conceded_venue.ge.10.4-3-3", "mine:conceded_venue.ge.10.4-3-3"),
    ("MINE: Conceded_Venue.GE.010.4-3-3 ", "mine:conceded_venue.ge.10.4-3-3"),
    ("mine:place.le.6.4-2-3-1,wins5.ge.3.4-4-2", "mine:place.le.6.4-2-3-1,wins5.ge.3.4-4-2"),
    ("mine:place.le.6.4-2-3-1,,points.le.10.3-5-2,",
     "mine:place.le.6.4-2-3-1,points.le.10.3-5-2"),
    ("mine:wins5.le.4.3-5-2", "mine:wins5.le.4.3-5-2"),
    ("mine:place.ge.2.4-4-2", "mine:place.ge.2.4-4-2"),
])
def test_a_rule_is_read_loosely_and_written_one_way(text, canonical):
    found = rules.parse(text, shapes=SHAPES)
    assert isinstance(found, rules.Rule), found
    assert found.text == canonical
    assert rules.parse(found.text, shapes=SHAPES) == found


@pytest.mark.parametrize("text, key", [
    ("first", "shape"),
    ("mine:", "empty"),
    ("mine:nonsense.ge.1.4-3-3", "fact"),
    ("mine:place.gt.3.4-3-3", "shape"),
    ("mine:place.le.x.4-3-3", "shape"),
    ("mine:place.le.3", "shape"),
    ("mine:place.le.0.4-3-3", "value"),
    ("mine:place.le.41.4-3-3", "value"),
    ("mine:wins5.ge.6.4-3-3", "value"),
    ("mine:points.ge.151.4-3-3", "value"),
    ("mine:place.le.3.5-4-1", "formation"),
    ("mine:place.ge.1.4-3-3", "always"),
    ("mine:scored.ge.0.4-3-3", "always"),
    ("mine:defeats5.le.5.4-3-3", "always"),
    ("mine:place.le.3.4-3-3,place.le.3.4-4-2", "twice"),
    ("mine:place.le.3.4-3-3,points.ge.3.4-4-2,scored.ge.3.3-5-2,wins5.ge.3.4-2-3-1", "many"),
])
def test_a_rule_the_grammar_refuses_has_one_plain_sentence(text, key):
    found = rules.parse(text, shapes=SHAPES)
    assert isinstance(found, c.Refusal)
    assert found.sentence == rules.REFUSALS[key]


def test_a_form_clause_is_appended_and_its_fields_checked():
    first = rules.clause_of("place", "le", "6", "4-2-3-1", shapes=SHAPES)
    second = rules.clause_of("CONCEDED_VENUE", " ge ", "10", "4-3-3", shapes=SHAPES)
    rule = rules.append(None, first)
    rule = rules.append(rule, second)
    assert rule.text == "mine:place.le.6.4-2-3-1,conceded_venue.ge.10.4-3-3"
    assert rules.without(rule, 0).text == "mine:conceded_venue.ge.10.4-3-3"
    assert rules.without(rules.without(rule, 0), 0) is None
    assert rules.append(rule, first).sentence == rules.REFUSALS["twice"]
    assert rules.clause_of("", "le", "6", "4-3-3", shapes=SHAPES).sentence == (
        rules.REFUSALS["empty"])
    assert rules.clause_of("place", "le", "six", "4-3-3", shapes=SHAPES).sentence == (
        rules.REFUSALS["value"])


@pytest.mark.parametrize("asked, canonical", [
    ("?rule=MINE:Place.LE.06.4-4-2", "?rule=mine:place.le.6.4-4-2"),
    ("?rule=mine&rule_fact=points&rule_op=le&rule_value=50&rule_shape=4-4-2",
     "?rule=mine:points.le.50.4-4-2"),
    ("?rule=mine:place.le.3.4-4-2&rule_fact=wins5&rule_op=ge&rule_value=3&rule_shape=3-5-2",
     "?rule=mine:place.le.3.4-4-2,wins5.ge.3.3-5-2"),
    ("?rule=listed&rule_fact=scored&rule_op=ge&rule_value=3&rule_shape=3-5-2",
     "?rule=mine:scored.ge.3.3-5-2"),
    ("?formation=4-4-2&rule=mine:place.le.3.3-5-2", "?formation=4-4-2"),
    ("?rule=mine:place.le.3.4-4-2&preset=goals", "?preset=goals&rule=mine:place.le.3.4-4-2"),
])
def test_a_rule_in_another_form_is_sent_to_its_canonical_link(client, asked, canonical):
    reply = get(client, "/pick" + asked)
    assert reply.status_code == 308, reply.text[:200]
    assert reply.headers["location"] == B + "/pick" + canonical
    assert get(client, "/pick" + canonical).status_code == 200


@pytest.mark.parametrize("asked, key", [
    ("?rule=mine", "empty"),
    ("?rule=mine:place.le.0.4-4-2", "value"),
    ("?rule=mine:secret_fact.ge.1.4-4-2", "fact"),
    ("?rule=mine&rule_fact=place&rule_op=le&rule_shape=4-4-2", "empty"),
    ("?rule=mine&rule_fact=place&rule_op=le&rule_value=3&rule_shape=9-9-9", "formation"),
])
def test_a_rule_the_api_refuses_is_a_422_that_never_echoes_the_link(client, asked, key):
    reply = get(client, "/pick" + asked)
    assert reply.status_code == 422, reply.text[:200]
    detail = guarded(reply)["detail"]
    assert detail == rules.REFUSALS[key]
    assert "secret_fact" not in detail and "9-9-9" not in detail


# ------------------------------------------------------------------ no default rule


def test_no_rule_ships_by_default(client):
    options = get(client, "/options").json()
    assert [r["id"] for r in options["rules"]] == ["first", "listed", "most", "keep"]
    menu = options["mine"]
    assert set(menu) == {"prefix", "max", "facts", "ops", "shapes", "fields", "evidence",
                         "label", "line", "fallback", "order"}
    assert not re.search(r"mine:[a-z_0-9]+\.", repr(options))
    assert builder.Query().rule == "first"
    assert builder.parse_query({}, today=TODAY).rule == "first"
    for preset in c.PRESETS.values():
        assert not re.search(r"\bmine\b", repr(preset))
    body = pick(client)
    assert body["formation"]["mine"] is None
    assert body["formation"]["evidence"] == body["status"]["evidence"] == "OPTIMIZED"
    assert body["formation"]["opponent_note"].startswith("Nothing on this page connects")
    assert "rule=mine" not in body["share"]["path"]


def _constants(path: Path) -> list[str]:
    """Every string constant in a module that is not a docstring."""
    tree = ast.parse(path.read_text())
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(
                    getattr(body[0], "value", None), ast.Constant):
                docs.add(id(body[0].value))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and (
                id(node) not in docs):
            found.append(node.value)
    return found


def test_no_server_module_holds_a_written_rule():
    """A rule in code would be a default the reader did not write: no string constant of the
    builder's server modules is a rule (``<fact>.<op>.<value>.<shape>``)."""
    folder = Path(builder.__file__).parent
    pattern = re.compile(r"[a-z_0-9]+\.(ge|le)\.\d+\.\d(-\d){2,3}")
    for name in ("rules.py", "routes.py", "criteria.py", "sentences.py", "facts.py",
                 "opponent.py", "assign.py", "page.py", "page_copy.py"):
        for text in _constants(folder / name):
            assert not pattern.search(text), (name, text)


def test_no_page_script_or_template_holds_a_written_rule():
    """Root step L5: nor does any file the browser loads for the builder or the lineup board
    (a rule in a script, a template or a stored default would be one the reader did not write);
    the only ``mine:`` the builder's script knows is none at all, since the server writes every
    link."""
    root = Path(builder.__file__).resolve().parents[3]
    pattern = re.compile(r"mine:|[a-z_0-9]+\.(ge|le)\.\d+\.\d(-\d){2,3}")
    for name in ("web/season/builder.js", "web/season/builder.html", "web/season/kit.js",
                 "web/studio.js", "web/studio.html", "web/studio-formation.js"):
        text = (root / name).read_text()
        assert not pattern.search(text), name


# ------------------------------------------------------------------ evaluating


def reading(fact: str, value: int | None, played: int | None = 6) -> rules.Reading:
    return rules.Reading(fact, value, played, 20 if fact == "place" else None,
                         False if fact == "place" else None,
                         None if value is None else f"Norte have {value}",
                         "No result is counted yet." if value is None else None)


def readings(**values) -> dict[str, rules.Reading]:
    return {fact: reading(fact, values.get(fact)) for fact in rules.FACTS}


def test_a_threshold_is_inclusive_either_way():
    for op, value, holds in (("ge", 10, True), ("ge", 11, False), ("le", 10, True),
                             ("le", 9, False)):
        rule = rules.parse(f"mine:conceded.{op}.{value}.4-4-2", shapes=SHAPES)
        outcome = rules.evaluate(rule, readings(conceded=10))
        assert outcome.checks[0].applies is holds
        assert outcome.shape == ("4-4-2" if holds else None)


def test_rules_are_tried_in_order_and_a_missing_fact_is_never_read_as_zero():
    rule = rules.parse("mine:wins5.le.4.3-5-2,place.le.6.4-2-3-1,conceded.ge.1.4-4-2",
                       shapes=SHAPES)
    outcome = rules.evaluate(rule, readings(place=4, conceded=3))       # wins5 missing
    assert [check.applies for check in outcome.checks] == [None, True, None]
    assert [check.tried for check in outcome.checks] == [True, True, False]
    assert outcome.applied == 1 and outcome.shape == "4-2-3-1"
    sentences = [rules.check_sentence(ch, n, several=True)
                 for n, ch in enumerate(outcome.checks)]
    assert sentences[0] == "Your first rule can’t be read: no result is counted yet."
    assert sentences[1].startswith("Your second rule applies: Norte have 4, within the first 6")
    assert sentences[2] == "Your third rule isn’t tried: an earlier one applies."
    none = rules.evaluate(rules.parse("mine:wins5.le.4.3-5-2", shapes=SHAPES), readings())
    assert none.applied is None and none.checks[0].applies is None


def test_a_place_reads_as_a_place_in_the_table():
    rule = rules.parse("mine:place.le.6.4-2-3-1,place.ge.10.3-5-2", shapes=SHAPES)
    for place, applied in ((6, 0), (7, None), (10, 1), (12, 1)):
        outcome = rules.evaluate(rule, readings(place=place))
        assert outcome.applied == applied, place


# ------------------------------------------------------------------ the facts


def _fixture(reads, n: int = 0) -> Fixture:
    match = builder.upcoming(reads)[n]
    return fixture_of(match, key=builder._token(match))


def test_a_rules_facts_are_the_opponent_cards(client, reads):
    card = get(client, "/opponent").json()
    found = pick(client)["formation"]["readings"]
    by = {r["fact"]: r for r in found}
    assert [r["fact"] for r in found] == list(rules.FACTS)
    table = card["table"]
    assert (by["place"]["value"], by["place"]["shared"]) == (table["position"],
                                                             table["shared"])
    assert by["points"]["value"] == table["points"]
    assert by["scored"]["value"] == table["goals_for"]
    assert by["conceded"]["value"] == table["goals_against"]
    assert by["scored"]["played"] == table["played"]
    venue = card["venue_record"]
    assert by["scored_venue"]["value"] == venue["goals_for"]
    assert by["conceded_venue"]["value"] == venue["goals_against"]
    assert by["conceded_venue"]["played"] == venue["played"]
    form = card["form"]
    if form["count"] == 5:
        assert by["wins5"]["value"] == form["outcomes"].count("W")
        assert by["defeats5"]["value"] == form["outcomes"].count("L")
    else:
        assert by["wins5"]["value"] is None and by["wins5"]["why"]
    for item in found:
        assert (item["value"] is None) == (item["text"] is None) == (item["why"] is not None)


def test_a_missing_fact_says_why_and_is_never_zero(reads):
    fixture = _fixture(reads)
    neutral = rules.read(replace(fixture, venue="neutral"), league=reads.league,
                         europe=reads.europe, today=reads.today)
    assert neutral["conceded_venue"].value is None
    assert "neutral ground" in neutral["conceded_venue"].why
    early = rules.read(replace(fixture, day=date(2026, 8, 1)), league=reads.league,
                       europe=reads.europe, today=reads.today)
    for fact in rules.FACTS:
        assert early[fact].value is None and early[fact].why, fact
    for n, item in ((0, early["place"]), (1, early["wins5"])):
        check = rules.Check(rules.Clause(item.fact, "ge", 2, "4-4-2"), item, None, True)
        text = rules.check_sentence(check, n, several=False)
        assert text.startswith("Your rule can’t be read: ") and text.endswith(item.why[1:])
    named = rules.Reading("place", None, None, None, None, None, "Norte have no result yet.")
    check = rules.Check(rules.Clause("place", "le", 2, "4-4-2"), named, None, True)
    assert rules.check_sentence(check, 0, several=False) == (
        "Your rule can’t be read: Norte have no result yet.")      # a club's name kept
    cup = rules.read(replace(fixture, competition="copa-del-rey"), league=reads.league,
                     europe=reads.europe, today=reads.today)
    assert cup["place"].value is None and "works out no table" in cup["place"].why


def _poisoned(reads, fixture: Fixture, day: date):
    """A finished La Liga match of the opponent's on ``day``, 9-0 against it, away."""
    model = next(m for m in reads.league if derive.counted(m)
                 and fixture.opponent.key in (m.home.key, m.away.key))
    other = model.home if model.away.key == fixture.opponent.key else model.away
    return replace(model, key=f"{model.key}-poison-{day.isoformat()}", fd_id=None,
                   kickoff_utc=f"{day.isoformat()}T12:00:00Z", home=other,
                   away=fixture.opponent, result=Side(9, 0), legacy_keys=())


def test_a_rule_reads_nothing_from_the_fixtures_day_or_later(reads):
    """R9: a result on the fixture's day or after changes no fact; the day before does."""
    fixture = _fixture(reads)
    base = rules.read(fixture, league=reads.league, europe=reads.europe, today=reads.today)
    for day in (fixture.day, date(2026, 12, 20)):
        league = [*reads.league, _poisoned(reads, fixture, day)]
        assert rules.read(fixture, league=league, europe=reads.europe,
                          today=reads.today) == base, day
    day = date.fromordinal(fixture.day.toordinal() - 1)
    league = [*reads.league, _poisoned(reads, fixture, day)]
    moved = rules.read(fixture, league=league, europe=reads.europe, today=reads.today)
    assert moved["conceded"].value == base["conceded"].value + 9


def test_each_coming_fixture_is_judged_on_the_facts_before_its_own_day(client, reads):
    body = pick(client, "?rule=mine:conceded.ge.1.3-5-2")
    ahead = body["formation"]["mine"]["ahead"]
    coming = builder.upcoming(reads)[:builder.FIXTURES]
    assert [a["fixture"] for a in ahead] == [builder._token(m) for m in coming]
    rule = rules.parse("mine:conceded.ge.1.3-5-2", shapes=SHAPES)
    for item, match in zip(ahead, coming, strict=True):
        fixture = fixture_of(match, key=builder._token(match))
        outcome = rules.evaluate(rule, rules.read(fixture, league=reads.league,
                                                  europe=reads.europe, today=reads.today))
        assert item["shape"] == outcome.shape
        assert item["sentence"].startswith(item["label"] + ": ")


def test_a_replay_judges_the_rule_on_the_facts_before_the_match(client):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(builder, "REPLAY", True)
        with TestClient(app_for(world())) as replayed:
            past = get(replayed, "/options").json()["past"]
            item = past[-1]
            reply = get(replayed, f"/replay?match={item['key']}&rule=mine:scored.ge.1.3-5-2")
            assert reply.status_code == 200, reply.text[:300]
            body = guarded(reply)
    readings_then = {r["fact"]: r for r in body["formation"]["readings"]}
    readings_now = {r["fact"]: r for r in pick(client)["formation"]["readings"]}
    played_then = readings_then["scored"]["played"] or 0
    assert played_then < (readings_now["scored"]["played"] or 0)
    assert body["formation"]["mine"]["rule"] == "mine:scored.ge.1.3-5-2"


# ------------------------------------------------------------------ the pick under a rule


def test_a_rule_that_applies_picks_its_shape_and_says_so(client):
    default = pick(client)
    by = {r["fact"]: r for r in default["formation"]["readings"]}
    value = by["conceded"]["value"]
    other = next(s for s in SHAPES if s != default["formation"]["picked"])
    body = pick(client, f"?rule=mine:conceded.ge.{value}.{other}")
    formation = body["formation"]
    assert formation["picked"] == other and formation["mine"]["picked"] is True
    assert formation["mine"]["applied"] == 0 and formation["mine"]["named"] == other
    assert formation["evidence"] == body["status"]["evidence"] == rules.EVIDENCE
    assert formation["rule_label"] == rules.LABEL
    clause = formation["mine"]["clauses"][0]
    assert clause["applies"] is True
    assert clause["sentence"] == (f"Your rule applies: {by['conceded']['text'][:-1]}, at least "
                                  f"the {value} your rule names, so it picks {other}.")
    assert formation["sentence"].startswith(clause["sentence"] + " Its XI gives ")
    # Re-pinned in wave V2 (N-G23): the answer quotes the preset.
    assert body["answer"].startswith("Against Norte at home on Sat 28 Nov, the criteria of "
                                     f"“Season use” pick this XI in the {other} your rule "
                                     "names.")
    assert formation["opponent_note"] == rules.opponent_note("Norte")
    assert [c_["rule_names"] for c_ in formation["comparison"]] == [s == other for s in SHAPES]
    assert formation["mine"]["line"] == rules.HEURISTIC_LINE
    assert formation["rule_sentence"] == rules.rule_sentence(
        rules.parse(f"mine:conceded.ge.{value}.{other}", shapes=SHAPES))
    assert body["share"]["path"].endswith(f"rule=mine:conceded.ge.{value}.{other}")


def test_a_rule_that_does_not_apply_leaves_the_default_rule_and_says_so(client):
    default = pick(client)
    by = {r["fact"]: r for r in default["formation"]["readings"]}
    value = by["conceded"]["value"] + 1
    other = next(s for s in SHAPES if s != default["formation"]["picked"])
    body = pick(client, f"?rule=mine:conceded.ge.{value}.{other}")
    formation = body["formation"]
    assert formation["picked"] == default["formation"]["picked"]
    assert formation["mine"]["applied"] is None and formation["mine"]["picked"] is False
    assert formation["sentence"] == (
        f"Your rule doesn’t apply: {by['conceded']['text'][:-1]}, fewer than the {value} "
        f"your rule names. Without it, {default['formation']['sentence']}")
    assert body["status"]["evidence"] == rules.EVIDENCE        # the rule was still the reader's
    assert formation["opponent_note"] == rules.opponent_note("Norte", applied=False)
    assert body["answer"] == default["answer"]
    assert [x["player"]["id"] for x in body["xi"]] == [x["player"]["id"] for x in default["xi"]]


def test_a_shape_the_rule_names_but_cannot_take_is_left_with_its_reason(client):
    # 3-5-2 has no left wing: with a player locked there, the rule's shape can't be taken.
    body = pick(client, "?rule=mine:scored.ge.1.3-5-2&lock=LW.7")
    formation = body["formation"]
    assert formation["mine"]["named"] == "3-5-2" and formation["mine"]["picked"] is False
    assert formation["picked"] != "3-5-2"
    assert "so it names 3-5-2; 3-5-2 has no left wing, where you locked a player." in (
        formation["sentence"])
    assert " Without it, " in formation["sentence"]
    assert any(item["shape"] == "3-5-2" for item in formation["mine"]["ahead"])
    for item in formation["mine"]["ahead"]:
        if item["shape"] == "3-5-2":          # no fixture can take it: the lock is everywhere
            assert item["blocked"] == "3-5-2 has no left wing, where you locked a player."
            assert item["sentence"].endswith(", but " + item["blocked"])


def test_where_no_shape_has_an_xi_the_board_shows_the_rules_with_its_conflict(client):
    # Both goalkeepers unavailable: no shape on the menu has an XI.
    body = pick(client, "?rule=mine:scored.ge.1.3-5-2&out=1,13")
    formation = body["formation"]
    assert formation["picked"] == "3-5-2" and body["conflict"] is not None
    assert formation["mine"]["picked"] is False and formation["mine"]["named"] == "3-5-2"
    assert formation["sentence"].endswith(
        "so it names 3-5-2; 3-5-2 has no XI with what you declared. "
        + rules.unpicked_named("3-5-2"))
    absent = pick(client, "?rule=mine:scored.ge.1.3-5-2&lock=LW.7&out=1,13")["formation"]
    assert absent["picked"] != "3-5-2"
    assert "Without it, No" not in absent["sentence"]
    assert absent["sentence"].endswith(". No formation on the menu has an XI with what you "
                                       f"declared, so this shows {absent['picked']}, the first "
                                       "in the menu with every position you locked.")


def test_a_formation_the_reader_chose_drops_the_rule(client):
    reply = get(client, "/pick?formation=4-4-2&rule=mine:scored.ge.1.3-5-2")
    assert reply.status_code == 308
    assert reply.headers["location"] == B + "/pick?formation=4-4-2"
    query = builder.parse_query({"formation": "4-4-2", "rule": "mine:scored.ge.1.3-5-2"},
                                today=TODAY)
    assert query.rule == "keep"


def test_every_route_that_picks_reads_the_rule_alike(client):
    body = pick(client, "?rule=mine:scored.ge.1.3-5-2")
    assert body["formation"]["picked"] == "3-5-2"
    xi = "-".join(str(x["player"]["number"]) for x in body["xi"])
    check = get(client, f"/check?rule=mine:scored.ge.1.3-5-2&xi={xi}")
    assert check.status_code == 200 and check.json()["formation"] == "3-5-2"
    assert check.json()["kept"] == 11
    ties = get(client, "/ties?rule=mine:scored.ge.1.3-5-2")
    assert ties.status_code == 200 and ties.json()["formation"] == "3-5-2"
    listed = get(client, "/list?rule=mine:scored.ge.1.3-5-2&slot=LWB")
    assert listed.status_code == 200, listed.text[:200]


def test_a_rule_costs_no_football_data_request():
    w = world()
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        with TestClient(app_for(w)) as client:
            assert get(client, "/pick").status_code == 200
            before = len(w.calls)
            assert get(client, "/pick?rule=mine:conceded.ge.1.3-5-2").status_code == 200
            assert get(client, "/pick?rule=mine:place.le.3.4-4-2,wins5.ge.1.3-5-2"
                       ).status_code == 200
            assert w.calls[before:] == []


# ------------------------------------------------------------------ words and keys


QUERIES = ("?rule=mine:conceded.ge.1.3-5-2", "?rule=mine:conceded.ge.99.3-5-2",
           "?rule=mine:place.le.3.4-4-2,wins5.ge.1.3-5-2,points.ge.1.4-2-3-1",
           "?rule=mine:wins5.ge.1.3-5-2,place.ge.2.4-4-2",
           "?rule=mine:scored.ge.1.3-5-2&lock=LW.7", "?rule=mine:place.le.1.4-4-2",
           "?opponent=90011-test-roma&rule=mine:scored_venue.le.4.4-4-2")


def _shapes_and_days(text: str) -> str:
    text = re.sub(r"\b\d-\d-\d(?:-\d)?\b", " ", text)
    return re.sub(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} [A-Z][a-z]{2}(?: \d{4})?", " ",
                  text)


def test_every_reply_under_a_rule_passes_both_guards_and_states_its_numbers(client):
    for query in QUERIES:
        reply = get(client, "/pick" + query)
        if reply.status_code == 308:
            reply = get(client, reply.headers["location"][len(B):])
        assert reply.status_code == 200, (query, reply.text[:300])
        body = reply.json()
        assert banned_key_paths(body, parts=BANNED_KEY_PARTS) == []
        assert scan_labels(body["formation"], keys=False) == [], query
        clean(body["answer"])
        for clause in body["formation"]["mine"]["clauses"]:
            known = {clause["value"]} | {clause["reading"][k] for k in
                                         ("value", "played", "clubs")}
            for number in re.findall(r"\d+", _shapes_and_days(clause["sentence"])):
                assert int(number) in known, (query, number, clause["sentence"])
        for item in body["formation"]["readings"]:
            known = {item["value"], item["played"], item["clubs"]}
            for number in re.findall(r"\d+", _shapes_and_days(item["text"] or item["why"])):
                assert int(number) in known, (number, item)


def test_every_shape_of_every_rule_sentence_passes_the_copy_guard():
    for line in rules.LINES:
        clean(line)
    texts = []
    fixture = Fixture("100008", None, NORTE, "home", "la-liga", date(2026, 11, 28), None)
    for fact, item in rules.FACTS.items():
        for op in rules.OPS:
            for value in sorted({1, 2, 3, item.least + 1, item.most}):
                if not item.least <= value <= item.most:
                    continue
                clause = rules.clause_of(fact, op, value, "4-3-3", shapes=SHAPES)
                if isinstance(clause, c.Refusal):
                    continue
                texts.append(rules.clause_words(clause))
                rule = rules.Rule((clause,))
                texts += [rules.rule_sentence(rule), rules.rule_label(rule)]
                for known in (value - 1, value, value + 1, None):
                    r = reading(fact, known)
                    outcome = rules.evaluate(rule, {f: (r if f == fact else reading(f, 1))
                                                    for f in rules.FACTS})
                    for several in (False, True):
                        for blocked in (None, rules.blocked_words("4-3-3"),
                                        rules.blocked_words("3-5-2", absent=("LW", "RW"))):
                            texts.append(rules.check_sentence(outcome.checks[0], 0,
                                                              several=several,
                                                              blocked=blocked))
                        texts.append(rules.formation_sentence(
                            outcome, picked=outcome.applied is not None, blocked=None,
                            fallback="4-2-3-1 gives the most positions the first player."))
                    texts.append(rules.ahead_sentence(outcome, "Sat 28 Nov · Norte (H)"))
                    texts.append(rules.ahead_sentence(outcome, "Sat 28 Nov · Norte (H)",
                                                      rules.blocked_words("4-3-3")))
    several = rules.parse("mine:place.le.6.4-2-3-1,wins5.ge.3.4-4-2,conceded.le.4.3-5-2",
                          shapes=SHAPES)
    texts += [rules.rule_sentence(several), rules.rule_label(several),
              rules.opponent_note("Norte"), rules.opponent_note("Norte", applied=False),
              rules.unpicked_named("3-5-2"),
              rules.ruled_tail("4-3-3", 9, 11, [("4-2-3-1", 10), ("3-5-2", None)]),
              rules.ruled_tail("4-3-3", 11, 11, [])]
    for venue in ("home", "away", "neutral"):
        for competition in ("la-liga", "champions-league", "copa-del-rey"):
            found = rules.read(replace(fixture, venue=venue, competition=competition),
                               league=[], europe=[], today=TODAY)
            texts += [r.why or r.text for r in found.values()]
    for text in texts:
        clean(text)
    assert scan_labels(rules.menu(SHAPES), keys=False) == []
    assert banned_key_paths(rules.menu(SHAPES), parts=BANNED_KEY_PARTS) == []
