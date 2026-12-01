"""The lineup builder's words (``builder/sentences.py``, PLAN L2-A; REC 5, 10.8; R3, R8, LB-5).

The hosted function cannot import the copy guard, so these tests run every served string
through it. Each targets one way a sentence could mislead a reader or break a rule:

- a word the copy guard bans ("best", "recommended", "fit", "score", "should", "because" and
  the rest), in a fixed line, in any shape of any sentence function, or anywhere in a reply;
- a reply key the key guard refuses (B5);
- a number in a sentence that is not a value of the same reply (R8, REC 5.1);
- "start", "minute" or "injur" outside the lines that say no free source records them
  (REC 10.8);
- a player named otherwise than Wikipedia's squad list names him (ADR-0035, D3);
- About's line not verbatim (LB-5).

Every club, player and count is invented (``season_v4``, ``season_wiki``).
"""

from __future__ import annotations

import re
from datetime import date

import pytest
import season_v4 as v4
from fastapi.testclient import TestClient
from test_builder_api import app_for, offline, world

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import facts as f
from galactico.match_centre.builder import opponent as card
from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder import sentences as say
from galactico.match_centre.season import derive
from galactico.match_centre.season.model import PersonRef, ScorerLine, StandingRow, TeamRef
from galactico.match_centre.studio import FORMATIONS, short_name

TODAY = date(2026, 11, 27)
DAY = date(2026, 11, 28)
NORTE = TeamRef(key="90002-norte", fd_id=90002, name="Norte CF", short="Norte", plate="NOR")


def clean(text: str) -> None:
    assert scan_labels(text) == [], text


# ------------------------------------------------------------------ the fixed lines


def test_every_fixed_line_passes_the_copy_guard():
    for line in (*say.LINES, *card.LINES, *builder.LINES, *say.CLASS_WORDS.values(),
                 *say.VERSUS_NOUNS.values(), *c.CLASS_LABELS.values(),
                 *(text for pair in builder._CLASS_BEHIND.values() for text in pair)):
        clean(line)
    for item in c.CATALOGUE.values():
        clean(item.label)
        clean(item.definition)


def test_abouts_line_is_pr_6_9s_verbatim():
    assert say.ABOUT_PICK == ("This pick applies your criteria to the season’s recorded facts. "
                              "It is not a prediction of the manager’s team, and there is no "
                              "rating behind it.")
    assert say.NO_RATING.startswith("No rating: ")
    assert say.NOT_FORECAST.startswith("Not a forecast")


def test_no_word_says_recommend_or_score():
    for line in (*say.LINES, *card.LINES):
        assert not re.search(r"\brecommend|\bscores?\b", line, re.I), line


# ------------------------------------------------------------------ every shape of every function


def test_every_shape_of_every_sentence_function_passes_the_copy_guard():
    shapes: list[str] = []
    for venue in ("home", "away", "neutral"):
        for day in (DAY, None):
            for adjusted in (False, True):
                for chosen, ruled in ((False, False), (True, False), (False, True)):
                    for first in (0, 1, 7, 11):
                        shapes.append(say.answer(
                            opponent="Norte", venue=venue, day=day, today=TODAY,
                            competition="La Liga", preset="Season use", adjusted=adjusted,
                            formation="4-3-3", chosen=chosen, first=first, ruled=ruled))
            shapes.append(say.answer(opponent="Norte", venue=venue, day=DAY, today=TODAY,
                                     competition="La Liga", preset="Goals", adjusted=False,
                                     formation="4-3-3", chosen=False, first=0,
                                     conflict="Goalkeeper has no player left on its list."))
            shapes.append(say.fixture_label(DAY, TODAY, "Norte", venue, "La Liga", day is None))
    shapes.append(say.question("Norte"))
    shapes.append(say.opponent_note("Norte"))
    for rule in ("first", "listed", "keep", "most.apps"):
        shapes += [say.rule_label(rule, "Appearances, all competitions"),
                   say.rule_short(rule, "Appearances, all competitions"),
                   say.rule_sentence(rule, "Appearances, all competitions")]
        for chosen in (False, True):
            for tie in (False, True):
                for parted in ((), (("4-2-3-1", 2, 1, 2),),
                               (("4-2-3-1", 2, 0, 1), ("4-4-2", 2, 0, 1), ("3-5-2", 3, 0, 1)),
                               (("4-4-2", 5, 0, 2),)):
                    shapes.append(say.formation_sentence(
                        rule="first" if rule == "keep" else rule, picked="4-3-3", value=10,
                        chosen=chosen, others=[("4-2-3-1", 9), ("4-4-2", None)], tie=tie,
                        tied=("4-2-3-1",) if tie else (),
                        parted=parted if rule == "first" else (),
                        criterion_label="Goals, all competitions"))
    shapes.append(say.lock_absent("4-2-3-1", ["RCM", "LW"]))
    shapes += [say.formation_unpicked("4-3-3", locked=locked) for locked in (False, True)]
    for item in c.CATALOGUE.values():
        if item.id in ("pos", "caps", "league_career"):
            continue
        for floor in (None, 2):
            if floor and item.floor is None:
                continue
            for unresolved in (0, 2):
                for n in (0, 1, 5):
                    clause = say.phrase(item.id, value=True if item.id == "named_last" else n,
                                        out_of=6, window=6, unresolved=unresolved,
                                        floor=floor, split=(("La Liga", 3), ("Copa del Rey", 1)),
                                        extra="Norte", age=(24, 1))
                    shapes.append(clause)
                    shapes.append(say.fact_text(item.id, value=n, out_of=6, window=6,
                                                unresolved=unresolved, age=(24, 1)))
        shapes.append(say.versus_noun(item.id, window=6))
        shapes.append(say.versus_noun(item.id, window=6, floor=3))
        if item.floor is not None:
            # Root step V3: a floor whose fact a later criterion counts says only that it is
            # met (Season use's apps~1, then apps).
            shapes += [say.floor_clause(item.id, value=n, floor=1, window=6) for n in (0, 4)]
    for position in "ABCD":
        shapes.append(say.phrase("pos", value=None, position=position))
    shapes.append(say.phrase("named_last", value=False))
    shapes.append(say.fact_text("apps", value=None, missing="x"))
    shapes += [say.place_sentence(level=1), say.place_sentence(level=2, shared=["Medio"]),
               say.place_sentence(level=3, ahead=[say.ahead_clause("Ala", 1, role="RW"),
                                                  say.ahead_clause("Kai", 2, out=True),
                                                  say.ahead_clause("Uno", 1, locked="LW")]),
               say.place_sentence(level=1, shared=["Central", "Muro", "Zaga", "Banda"]),
               say.place_sentence(level=4, ahead=[say.ahead_clause(n, 1, role="CB")
                                                  for n in ("A", "B", "C", "D", "E")])]
    shapes += [say.versus_position(other="Medio", theirs=letter) for letter in "ABCD"]
    shapes += [say.phrase(name, value=4, window=5, asked=6, out_of=5)
               for name in ("last", "named", "goals_last")]
    shapes += [say.versus_sentence(other="Medio", noun=None),
               say.versus_sentence(other="Medio", noun="appearances in all competitions",
                                   mine="17", theirs="15")]
    # V4-01: a floor decides as a yes or no, so its shape names where the other player stands
    # ("who is below your floor of 1 on …", "whose count for your floor of 1 on … is not
    # known"), never "meets it to below it".
    for item in c.CATALOGUE.values():
        if item.floor is None or item.id in ("caps", "league_career"):
            continue
        noun = say.versus_noun(item.id, window=6, floor=1)
        for theirs in (False, None):
            shapes.append(say.versus_sentence(other="Medio", noun=noun, floor=1,
                                              theirs_meets=theirs))
    shapes.append(say.pick_sentence(short="Ala", role="LW", clauses=["17 appearances"],
                                    place="First on this position’s list",
                                    versus="ahead of Medio on goals: 3 to 1",
                                    missing=["Assists recorded"]))
    shapes.append(say.pick_sentence(short="Ala", role="LW", clauses=[], place="First",
                                    versus=None))
    shapes += [say.changes_sentence(declared="With Kai marked unavailable", moves=[]),
               say.changes_sentence(declared="With Kai marked unavailable",
                                    moves=[("Punta", "ST", 2)]),
               say.changes_sentence(declared="With Kai locked at right wing",
                                    moves=[("Punta", "ST", 1), ("Kai", "RW", 1)]),
               say.moved_sentence(declared="With Kai marked unavailable", shape="3-5-2",
                                  before="4-3-3")]
    shapes.append(say.not_named_sentence(["Medio", "Zaga"]))
    for empty, short in (((), ("LB", "RB")), (("GK",), ()), (("LB", "RB"), ())):
        for undo in ((), ("make Portero available",)):
            for lines in (False, True):
                shapes.append(say.conflict_sentence(
                    empty=empty, declared=["Portero and Guante are marked unavailable"],
                    short=short, pool=["Zaga"], undo=undo, other_lines=lines))
    shapes += [say.ties_sentence(0), say.ties_sentence(1), say.ties_sentence(2),
               say.ties_sentence(3, more=True)]
    shapes += [say.check_sentence(formation="4-3-3", kept=11, ins=[], outs=[], moved=[]),
               say.check_sentence(formation="4-3-3", kept=9, ins=[("Medio", "DM", 2),
                                                               ("Uno", "LW", None)],
                                  outs=["Pivote", "Ala"], moved=[("Zaga", "LB")]),
               say.check_sentence(formation="4-3-3", kept=11, ins=[], outs=[],
                                  moved=[("Zaga", "LB")])]
    for stamp in (None, DAY):
        for fd in (False, True):
            shapes.append(say.freshness_sentence(through="Real Madrid v Norte",
                                                 through_day=DAY, today=TODAY, stamp=stamp,
                                                 fd=fd))
    shapes.append(say.freshness_sentence(through=None, through_day=None, today=TODAY,
                                         stamp=None, fd=False))
    shapes += [say.left_out_line(["Oleh Nuevo"]), say.off_line("Assists", say.OFF["fd"])]
    from datetime import date as _date

    from galactico.match_centre.builder.facts import LeftOut
    shapes += say.left_out_lines([
        LeftOut("Oleh Nuevo", "not_listed"), LeftOut("Uno Dos", "not_listed"),
        LeftOut("Tres", "no_shirt"), LeftOut("Rui Banda", "shared_shirt", shirt=5, other="Zaga"),
        LeftOut("Kemal Olcu", "joined", day="2026-09-01"),
        LeftOut("Viejo Muro", "left", day="2026-09-01")], _date(2026, 11, 27))
    shapes += [say.SQUAD_TODAY, say.E14_SCOPE, say.ROTATION_NO_FAULT, say.SQUAD_EMPTY,
               say.SCHEDULE_DOWN, say.unused_sentence("Extremo", 5),
               say.unused_sentence("Extremo", 1), say.unused_sentence("Extremo", 6, last=6)]
    row = StandingRow(position=3, shared=True, team=NORTE, played=3, won=1, drawn=1, lost=1,
                      goals_for=4, goals_against=3, goal_difference=1, points=4, form=())
    shapes.append(card.table_sentence("Norte", row, "La Liga"))
    for split in ("home", "away"):
        for played in (0, 3):
            record = derive.Record("x", split, "la-liga", played, 1, 1, played - 2 if played
                                   else 0, 4, 3, 1, 0, (), None)
            shapes.append(card.record_sentence(split, record, "La Liga"))
    form = derive.form("90002-norte", [], DAY)
    shapes.append(card.form_sentence("Norte", form, DAY, TODAY))
    line = ScorerLine(PersonRef("71021-ciro-brisa", "Ciro Brisa"), NORTE, "la-liga", 3, 1, 1,
                      9, False)
    shapes += [card.scorers_sentence("Norte", [line], "La Liga"),
               card.scorers_sentence("Norte", [], "La Liga"), card.NO_MINUTES("Norte",
                                                                             "La Liga")]
    for shape in shapes:
        assert isinstance(shape, str) and shape, shape
        clean(shape)


# ------------------------------------------------------------------ every reply


PATHS = ("/options", "/pick", "/pick?preset=recent", "/pick?preset=goals&formation=4-2-3-1",
         "/pick?lists=" + ";".join(f"{f}:pos,named_last,load-,apps" for f in
                                   ("GK", "CB", "FB", "MF", "W", "ST")),
         "/pick?preset=competition&formation=3-5-2",
         "/pick?preset=band&formation=4-4-2", "/pick?rule=listed", "/pick?rule=most.goals",
         "/pick?lists=MF:pos,last@3~2,goals;ST:pos,goals_last@10,apps",
         "/pick?lists=GK:pos,age-,clean_sheets;CB:pos,rest,yellow;W:pos,venue_apps,assists",
         "/pick?lists=ST:pos,h2h_goals,band_goals", "/pick?out=9,7&lock=LW.11",
         "/pick?formation=4-3-3&out=1,13", "/pick?formation=4-3-3&out=2,3,4,5,12,22",
         "/pick?opponent=90001-a-fc", "/pick?opponent=90011-test-roma&venue=away",
         "/pick?allow=line&out=2,3,12", "/check?xi=1-2-3-4-5-6-8-10-7-9-11",
         "/check?xi=13-2-3-4-5-6-8-10-7-9-11", "/opponent",
         "/opponent?opponent=90011-test-roma")


@pytest.fixture(scope="module")
def replies():
    found = {}
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        w = world()
        with TestClient(app_for(w)) as client:
            client.portal.call(client.app.state.catalog.teams, "la-liga")
            for path in PATHS:
                reply = client.get(builder.PREFIX + path)
                assert reply.status_code == 200, (path, reply.status_code, reply.text)
                found[path] = reply.json()
        with TestClient(app_for(None)) as client:
            for path in ("/pick", "/pick?preset=recent", "/options"):
                found[f"keyless {path}"] = client.get(builder.PREFIX + path).json()
    return found


def test_every_reply_passes_the_copy_guard_and_the_key_guard(replies):
    for path, reply in replies.items():
        assert scan_labels(reply, keys=False) == [], path
        assert banned_key_paths(reply, parts=BANNED_KEY_PARTS) == [], path


def strings(node):
    if isinstance(node, dict):
        for key, item in node.items():
            # The lines on what no source records; the catalogue's definitions (REC 2.2:
            # an appearance is "starting or as a substitute"), which are not sentences of a
            # pick; and E-14's registered About lines (root step L4), whose bound and archive
            # lines say appearing counts substitutes and that no free source says who started.
            if key in ("cannot_know", "definition", "agreement"):
                continue
            yield from strings(item)
    elif isinstance(node, list):
        for item in node:
            yield from strings(item)
    elif isinstance(node, str):
        yield node


def test_starts_minutes_and_injuries_are_named_only_where_no_source_records_them(replies):
    banned = re.compile(r"\b(start|starts|started|starting|minute|minutes|injur\w*)\b", re.I)
    for path, reply in replies.items():
        for text in strings(reply):
            assert not banned.search(text), (path, text)
        if "lines" in reply:
            assert reply["lines"]["cannot_know"] == list(say.CANNOT_KNOW)


def test_players_are_named_as_the_squad_list_names_them(replies):
    names = {p.shirt: p.wp_name for p in v4.SQUAD if p.shirt is not None}
    for path, reply in replies.items():
        for entry in reply.get("xi", []):
            player = entry["player"]
            assert player["name"] == names[player["number"]], (path, player)
            assert player["short"] == short_name(player["name"])
            assert entry["why"]["sentence"].startswith(f"{player['short']} at ")


NUMBER = re.compile(r"(?<![\w.])(\d+)(?![\w.])")


def numbers(text: str) -> set[int]:
    return {int(n) for n in NUMBER.findall(text.replace("–", " "))}


def values(node) -> set[int]:
    found: set[int] = set()
    if isinstance(node, dict):
        for item in node.values():
            found |= values(item)
    elif isinstance(node, list):
        for item in node:
            found |= values(item)
    elif isinstance(node, bool):
        pass
    elif isinstance(node, int):
        found.add(node)
    return found


CONSTANT = {f.LOAD_DAYS, f.BAND_SPLIT, f.BAND_SPLIT + 1, 2023, 24, 1}
"""Numbers a sentence carries from its criterion's own definition: the 14 days before
kick-off, places 1–6 and 7 and below, "since 2023/24"."""


def test_every_number_in_a_picks_sentences_is_a_value_of_the_same_reply(replies):
    for path, reply in replies.items():
        if "xi" not in reply or not reply["xi"]:
            continue
        for entry in reply["xi"]:
            why = entry["why"]
            known = values(why["facts"]) | values(why["versus"] or {}) | {entry["level"]}
            known |= values([row.get("split") for row in why["facts"]])
            for row in why["facts"]:
                if row["criterion"] == "age" and row["value"] is not None:
                    years, days = (int(n) for n in re.findall(r"\d+", row["text"]))
                    known |= {years, days}
            levels = {n["level"] for n in why["next"]} | {
                int(p) for p in re.findall(r"\d+", why["place"])}
            known |= levels | CONSTANT
            extra = numbers(why["sentence"]) - known
            assert not extra, (path, entry["slot"], extra, why["sentence"])
        day = date.fromisoformat(reply["fixture"]["day"])
        figures = values(reply["formation"]["comparison"]) | {11, day.day}
        assert not numbers(reply["answer"]) - figures - {4, 3, 2, 5, 1}, reply["answer"]
        shapes = {int(n) for shape in builder.MENU for n in shape.split("-")}
        assert not numbers(reply["formation"]["sentence"]) - figures - shapes, (
            reply["formation"]["sentence"])


def test_the_formation_menu_is_studios_and_every_slot_has_its_words():
    assert tuple(FORMATIONS) == builder.MENU
    for shape in builder.MENU:
        for slot in FORMATIONS[shape]:
            clean(say.role_words(slot["role"]))


def test_the_answer_quotes_the_preset_it_names():
    """N-G23 (V1-B2-15): the answer quotes the preset, so a name such as "This competition"
    reads as a name: "the criteria of “This competition” pick…"."""
    for adjusted, words in ((False, "the criteria of “This competition” pick"),
                            (True, "the criteria of “This competition”, as you adjusted them, "
                                   "pick")):
        text = say.answer(opponent="Norte", venue="home", day=DAY, today=TODAY,
                          competition="La Liga", preset="This competition", adjusted=adjusted,
                          formation="4-3-3", chosen=False, first=11)
        assert words in text, text
        replayed = builder.replay_answer(label="Real Madrid v Norte", day=DAY, today=TODAY,
                                         preset="This competition", adjusted=adjusted,
                                         formation="4-3-3", first=11)
        assert words.replace(" pick", "") in replayed, replayed


def test_the_answer_names_the_year_of_a_fixture_in_another_calendar_year():
    """N-G29 (V1-R-19): a fixture in another calendar year than today carries its year."""
    later = date(TODAY.year + 1, 1, 3)
    text = say.answer(opponent="Norte", venue="away", day=later, today=TODAY,
                      competition="La Liga", preset="Season use", adjusted=False,
                      formation="4-3-3", chosen=False, first=11)
    assert f"{later.day} Jan {later.year}," in text, text
    assert text.count(str(later.year)) == 1
    same = say.answer(opponent="Norte", venue="away", day=DAY, today=TODAY,
                      competition="La Liga", preset="Season use", adjusted=False,
                      formation="4-3-3", chosen=False, first=11)
    assert str(DAY.year) not in same


def test_a_floor_that_decides_reads_as_a_yes_or_no():
    """V4-01: a floor is a yes or no, so where it decides the Why names where the next player
    stands on it, as ``behind_sentence`` does for the list; "meets it to below it" was the
    count form fed a yes or no, on the builder's first view since D01."""
    noun = say.versus_noun("apps", floor=1)
    assert say.versus_sentence(other="Extremo", noun=noun, floor=1, theirs_meets=False) == (
        "ahead of Extremo, who is below your floor of 1 on appearances in all competitions")
    assert say.versus_sentence(other="Extremo", noun=noun, floor=1, theirs_meets=None) == (
        "ahead of Extremo, whose count for your floor of 1 on appearances in all "
        "competitions is not known")
    with pytest.raises(ValueError):
        say.versus_sentence(other="Extremo", noun=noun, floor=1, theirs_meets=True)
    # The count form is unchanged where no floor decides.
    assert say.versus_sentence(other="Medio", noun="goals in all competitions", mine="3",
                               theirs="1") == "ahead of Medio on goals in all competitions: 3 to 1"


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)


def test_every_sentence_that_names_a_class_reads_the_product_reading(replies):
    """Phase W decision D02: listed position reads every position an article lists, so no
    reply names a class by "first" or "not first"; every Why that holds listed position says
    the product's words for the class the board shows, and every label is the served one."""
    first = re.compile(r"\blists? (this|a) position\b[^.;]*\bfirst\b|\bnot first\b", re.I)
    named = 0
    for path, reply in replies.items():
        for text in _strings(reply):
            assert not first.search(text), (path, text)
        for entry in reply.get("xi") or ():
            cls = entry.get("position_class")
            if not cls or "class_label" not in entry:
                continue
            assert entry["class_label"] == c.CLASS_LABELS[cls], (path, entry["slot"])
            why = entry.get("why") or {}
            if any(row["criterion"] == "pos" for row in why.get("facts", ())):
                assert say.phrase("pos", value=None, position=cls) in why["sentence"]
                named += 1
    assert named >= 100


def test_the_formation_line_says_what_parts_each_shape_level_on_first_choices():
    """V4-06's sentence (N-G20): the shapes as level on first choices are named, with the
    level that parts each from the picked shape (theirs to the pick's), grouped where both
    agree; level on every count keeps today's words, naming the pick where another sentence
    stands between."""
    head = ("4-3-3 gives the most positions the first player on their list: 9 of 11 "
            "(4-2-3-1: 9, 4-4-2: 9, 3-5-2: 9).")

    def line(parted=(), tied=()):
        return say.formation_sentence(
            rule="first", picked="4-3-3", value=9, chosen=False,
            others=[("4-2-3-1", 9), ("4-4-2", 9), ("3-5-2", 9)], tie=bool(tied),
            tied=tied, parted=parted)

    assert line(tied=("4-4-2", "3-5-2")) == (
        head + " Level with 4-4-2 and 3-5-2 on every count, it comes earlier in the menu.")
    assert line(parted=(("4-2-3-1", 2, 1, 2),), tied=("4-4-2", "3-5-2")) == (
        head + " 4-2-3-1 has as many first choices, and fewer second choices: 1 to 2. "
        "Level with 4-4-2 and 3-5-2 on every count, 4-3-3 comes earlier in the menu.")
    assert line(parted=(("4-2-3-1", 3, 0, 1), ("4-4-2", 3, 0, 1), ("3-5-2", 2, 1, 2))) == (
        head + " 4-2-3-1 and 4-4-2 have as many first and second choices, and fewer third "
        "choices: 0 to 1. 3-5-2 has as many first choices, and fewer second choices: 1 to 2.")
    assert line(parted=(("4-2-3-1", 4, 0, 1),)).endswith(
        " 4-2-3-1 has as many first, second and third choices, and fewer fourth choices: "
        "0 to 1.")
    assert line(parted=(("4-2-3-1", 6, 0, 1),)).endswith(
        " 4-2-3-1 has as many choices at each level from the first to the fifth, and fewer "
        "sixth choices: 0 to 1.")
    with pytest.raises(ValueError):
        line(parted=(("4-2-3-1", 2, 2, 1),))      # the picked shape is never behind
    for text in (line(parted=(("4-2-3-1", 2, 1, 2),)), line(tied=("4-4-2",))):
        clean(text)


def test_an_off_line_holds_one_colon():
    """V4-07: ``off_line`` puts its reason after a colon ("… is off for this pick: …"), so no
    reason carries a colon of its own ("aren’t read yet: this site reads them…" read as two
    colons in one sentence on the real builder)."""
    for why in say.OFF.values():
        assert say.off_line("Named in the last 6 matchday squads", why).count(":") == 1, why
