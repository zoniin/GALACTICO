"""The lineup builder's criteria (``builder/criteria.py``, PLAN L1-A, 6.1; REC 2 and 3.5).

Each test targets one way the configuration could mislead or break a link:

- a served label, definition, note or refusal the copy guard refuses (R3), or a reply key or
  link token the key guard refuses (B5);
- a criterion that combines two facts, names a provider the registry does not hold, or has a
  window, a floor or a direction its definition does not give (REC 2.1, R1a);
- a preset that is not REC 3.5's table, starts a list with anything but listed position, or
  offers the withdrawn "Caps and league games" (B14, P-D12);
- a slot whose family, side, depth or squad group disagrees with ``studio.FORMATIONS``, or a
  listed position read into the wrong class (REC 2.3);
- two links that mean the same and normalise differently, a canonical form that is not stable,
  or a refusal that echoes what a link said (PLAN 6.1);
- the module importing what PLAN 3.1 forbids a hosted module.

Nothing here reads a recorded reply; every name is invented.
"""

from __future__ import annotations

import ast
import importlib.util
import random
from pathlib import Path

import pytest

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre import studio
from galactico.match_centre.builder import criteria as c
from galactico.match_centre.season.model import EVIDENCE
from galactico.providers import PROVIDERS

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "galactico" / "match_centre" / "builder"

REC_IDS = ("pos", "apps", "apps_comp", "last", "named", "named_last", "load", "rest", "goals",
           "goals_comp", "goals_last", "band_apps", "band_goals", "h2h_goals", "venue_apps",
           "yellow", "red", "clean_sheets", "assists", "caps", "league_career", "age")
"""REC 2.2's catalogue, every id (the floor is a token feature, ``~``)."""


def refusal(query: str, preset: str | None = None) -> str:
    found = c.normalise(query, preset)
    assert isinstance(found, c.Refusal), (query, found)
    assert scan_labels(found.sentence) == [], found.sentence
    return found.sentence


def canonical(query: str, preset: str | None = None) -> c.Criteria:
    found = c.normalise(query, preset)
    assert isinstance(found, c.Criteria), (query, found)
    return found


# --- The catalogue ------------------------------------------------------------------------

def test_the_catalogue_is_rec_2_2_in_its_order():
    assert tuple(c.CATALOGUE) == REC_IDS


def test_every_criterion_is_one_named_fact_with_a_source_direction_and_evidence():
    for criterion in c.CATALOGUE.values():
        assert criterion.label and criterion.definition.endswith("."), criterion.id
        assert set(criterion.sources) <= set(PROVIDERS), criterion.id
        assert criterion.evidence in EVIDENCE, criterion.id
        assert criterion.direction in ("more", "fewer", "yes", "class"), criterion.id
        assert set(criterion.families) <= set(c.FAMILIES) and criterion.families, criterion.id
        # One fact, never two combined: no ratio, per-90 or sum of different facts (R1a 1).
        for text in (criterion.label, criterion.definition):
            assert " per " not in text and "ratio" not in text and "rate" not in text.split()
    reversible = {cid for cid, criterion in c.CATALOGUE.items() if criterion.reversible}
    assert reversible == {"load", "rest", "age"}
    windowed = {cid for cid, criterion in c.CATALOGUE.items() if criterion.windows}
    assert windowed == {"last", "named", "goals_last"}
    assert all(c.CATALOGUE[cid].windows == (3, 6, 10) for cid in windowed)
    assert c.CATALOGUE["yellow"].direction == c.CATALOGUE["red"].direction == "fewer"
    assert c.CATALOGUE["named_last"].direction == "yes"
    assert c.CATALOGUE["load"].menu == "load-"     # REC 2.2: fewer first, reversible
    assert c.CATALOGUE["clean_sheets"].families == ("GK",)
    assert "GK" not in c.CATALOGUE["assists"].families
    assert c.CATALOGUE["named"].sources == ("football_data_org",)


def test_b14_withdraws_caps_and_league_games_with_one_line():
    """D4-B probe 6 failed the gate: the preset and both of its criteria are withdrawn with one
    served line, never shown half-filled; ``h2h_goals`` passed and is offered."""
    withdrawn = {cid for cid, criterion in c.CATALOGUE.items() if criterion.withdrawn}
    assert withdrawn == {"caps", "league_career"}
    assert c.PRESETS["experience"].label == "Caps and league games"     # P-D12's label
    assert c.PRESETS["experience"].withdrawn == c.WITHDRAWN_EXPERIENCE
    assert c.CATALOGUE["caps"].withdrawn == c.WITHDRAWN_EXPERIENCE
    assert refusal("MF:pos,caps") == c.WITHDRAWN_EXPERIENCE
    assert refusal("", "experience") == c.WITHDRAWN_EXPERIENCE
    assert c.CATALOGUE["h2h_goals"].withdrawn is None
    assert isinstance(c.normalise("ST:pos,h2h_goals"), c.Criteria)


# --- Presets (REC 3.5) --------------------------------------------------------------------

REC_3_5 = {
    "season": {f: "pos,apps,last" for f in c.FAMILIES},
    "recent": {f: "pos,last,named,apps" for f in c.FAMILIES},
    "goals": {"GK": "pos,apps,last", "CB": "pos,apps,last", "FB": "pos,apps,last",
              "MF": "pos,goals,apps", "W": "pos,goals,goals_last,apps",
              "ST": "pos,goals,goals_last,apps"},
    "experience": {f: "pos,caps,league_career,apps" for f in c.FAMILIES},
    "rotation": {f: "pos,named_last,load-,apps" for f in c.FAMILIES},
    "competition": {"GK": "pos,apps_comp,apps", "CB": "pos,apps_comp,apps",
                    "FB": "pos,apps_comp,apps", "MF": "pos,apps_comp,goals_comp,apps",
                    "W": "pos,apps_comp,goals_comp,apps", "ST": "pos,apps_comp,goals_comp,apps"},
    "band": {"GK": "pos,band_apps,apps", "CB": "pos,band_apps,apps", "FB": "pos,band_apps,apps",
             "MF": "pos,band_apps,band_goals,apps", "W": "pos,band_goals,band_apps,apps",
             "ST": "pos,band_goals,band_apps,apps"},
}


def test_the_presets_are_rec_3_5_in_menu_order():
    assert tuple(c.PRESETS) == tuple(REC_3_5)
    assert c.DEFAULT_PRESET == "season"
    assert [p.label for p in c.PRESETS.values()] == [
        "Season use", "Recent appearances", "Goals", "Caps and league games", "Rotation",
        "This competition", "Against this part of the table"]
    for pid, lists in REC_3_5.items():
        preset = c.PRESETS[pid]
        assert tuple(preset.lists) == c.FAMILIES
        for family, text in lists.items():
            tokens = preset.lists[family]
            assert ",".join(t.text for t in tokens) == text, (pid, family)
            assert tokens[0].id == "pos"                     # REC 2.4, PRESET_RULE
            assert len(tokens) <= c.MAX_TOKENS


NOTE_WORDS = {"pos": "listed position", "apps": "appearances in all competitions",
              "last": "the last 6 matches", "named": "matchday squads",
              "apps_comp": "appearances in this fixture", "band_apps": "appearances",
              "goals": "goals", "caps": "caps", "named_last": "matchday squad"}


def test_each_presets_note_says_its_order_from_listed_position():
    """R1a, V1-R-05: each offered preset's note says its lists' order. A registered list starts
    with listed position, so its note names listed position first and its second criterion
    after it; an amended preset (D01, root step V3) names its floor, then listed position."""
    for pid in c.PRESETS:
        preset = c.offered(pid)
        if c.preset_withdrawn(pid) or preset.withdrawn:
            continue
        note = preset.note.lower()
        assert "come first" not in note and "comes first" not in note, pid
        skip = 0
        if pid in c.PRODUCT_AMENDED:
            assert {tokens[0].floor for tokens in preset.lists.values()} == {1}, pid
            assert note.startswith("players who"), pid
            assert note.index("first") < note.index("listed position"), pid
            skip = 1
        else:
            assert note.startswith(("listed position", "after listed position")), pid
        assert {tokens[skip].id for tokens in preset.lists.values()} == {"pos"}, pid
        second = {tokens[skip + 1].id for tokens in preset.lists.values()}
        words = [NOTE_WORDS[s] for s in second if s in NOTE_WORDS]
        assert words and all(w in note for w in words), (pid, words)
        first = note.index("listed position")
        assert all(note.index(w, first) > first for w in words if w != "listed position"), pid


def test_a_preset_lists_are_the_canonical_form_of_themselves():
    for pid in c.PRESETS:
        if c.preset_withdrawn(pid):
            continue
        preset = c.offered(pid)
        query = ";".join(f"{f}:{','.join(t.text for t in preset.lists[f])}" for f in c.FAMILIES)
        found = canonical(query, pid)
        assert found.query == "" and found.lists == dict(preset.lists), pid


# --- Families and slots (REC 2.3) ---------------------------------------------------------

def test_every_formation_slot_has_a_family_side_depth_and_studio_group():
    for formation, slots in studio.FORMATIONS.items():
        families = c.formation_families(formation)
        assert list(families) == [slot["role"] for slot in slots]
        for slot in slots:
            place = c.PLACES[slot["role"]]
            assert place.group == slot["group"], (formation, slot["role"])
            assert place.name == studio.ROLE_NAMES[slot["role"]]
            assert (place.depth is not None) == (place.family == "MF")
    assert set(c.SLOT_FAMILY) == set(studio.ROLE_NAMES)
    assert {c.SLOT_FAMILY[r] for r in ("LCB", "CB", "RCB")} == {"CB"}
    assert {c.SLOT_FAMILY[r] for r in ("LB", "RB", "LWB", "RWB")} == {"FB"}
    assert {c.SLOT_FAMILY[r] for r in ("DM", "LDM", "RDM", "LCM", "RCM", "AM")} == {"MF"}
    assert {c.SLOT_FAMILY[r] for r in ("LW", "RW", "LM", "RM", "LAM", "RAM")} == {"W"}
    assert {c.SLOT_FAMILY[r] for r in ("ST", "LS", "RS")} == {"ST"}
    assert (c.SLOT_SIDE["LCB"], c.SLOT_SIDE["CB"], c.SLOT_SIDE["RAM"]) == ("L", "C", "R")
    assert (c.SLOT_DEPTH["LDM"], c.SLOT_DEPTH["RCM"], c.SLOT_DEPTH["AM"]) == (
        "deep", "central", "advanced")
    with pytest.raises(ValueError):
        c.family_of("SW")


# --- Classes (REC 2.3) --------------------------------------------------------------------

@pytest.mark.parametrize(("positions", "group", "role", "expected"), [
    (("Left-back",), "DF", "LB", "A"),
    (("Left-back",), "DF", "RB", "B"),                 # first listed, the other side
    (("Left-back",), "DF", "LWB", "A"),                # a full-back is FB at wing-back too
    (("Full-back",), "DF", "RB", "A"),                 # an unknown side never contradicts
    (("Left wing-back",), "DF", "LWB", "A"),
    (("Centre-back",), "DF", "LCB", "A"),              # a central side never contradicts
    (("Centre-back",), "DF", "RCB", "A"),
    (("Centre-back",), "DF", "LB", "C"),               # same line, no listed position matches
    (("Defender",), "DF", "CB", "A"),
    (("Defender",), "DF", "RB", "B"),                  # "Defender": FB as class B
    (("Defensive midfielder",), "MF", "DM", "A"),
    (("Defensive midfielder",), "MF", "LCM", "B"),     # another midfield depth
    (("Central midfielder",), "MF", "RCM", "A"),
    (("Midfielder",), "MF", "LCM", "A"),
    (("Attacking midfielder",), "MF", "AM", "A"),
    (("Attacking midfielder",), "MF", "LAM", "B"),     # W at LAM and RAM as class B
    (("Attacking midfielder",), "MF", "LW", None),     # not at a winger's slot, other line
    (("Playmaker",), "MF", "RAM", "B"),
    (("Winger",), "FW", "LW", "A"),
    (("Right winger",), "FW", "LW", "B"),
    (("Right winger",), "FW", "RM", "A"),
    (("Forward",), "FW", "ST", "A"),
    (("Forward",), "FW", "RW", "B"),                   # "Forward": W as class B
    (("Second striker",), "FW", "AM", "B"),            # MF advanced as class B
    (("Second striker",), "FW", "LCM", None),
    (("Striker", "Left winger"), "FW", "LW", "B"),     # a later listed position
    (("Centre-forward",), "FW", "LS", "A"),
    (("Goalkeeper",), "GK", "GK", "A"),
    (("Utility player",), "MF", "DM", "C"),            # unknown: class C in his own line
    ((), "DF", "RCB", "C"),
    ((), None, "RCB", None),
    (("Goalkeeper",), "GK", "CB", None),
    (("Centre-back",), "DF", "GK", None),
])
def test_a_listed_position_reads_into_rec_2_3s_class(positions, group, role, expected):
    assert c.position_class(positions, group, role) == expected


def test_other_lines_add_class_d_for_outfield_players_only():
    assert c.position_class(("Centre-back",), "DF", "ST", "line") == "D"
    assert c.position_class(("Winger",), "FW", "LB", "line") == "D"
    assert c.position_class(("Left-back",), "DF", "LB", "line") == "A"
    assert c.position_class(("Goalkeeper",), "GK", "ST", "line") is None
    assert c.position_class(("Centre-back",), "DF", "GK", "line") is None
    assert c.position_class(("Winger",), None, "CB", "line") == "D"
    assert c.position_class(("Goalkeeper",), None, "CB", "line") is None
    with pytest.raises(ValueError):
        c.position_class(("Winger",), "FW", "LW", "any")


def test_the_vocabulary_reads_spelling_variants_alike():
    for text in ("Centre-back", "centre back", "Center-back", "CENTRE-BACK"):
        assert c.listed(text) == c.listed("Centre-back") != None  # noqa: E711
    assert c.listed("Left Wing-Back").wing and c.listed("Left Wing-Back").side == "L"
    assert c.listed("Box-to-box").depth == "central"
    assert c.listed("Inverted libero") is None and c.listed("") is None


# --- Tokens and the grammar (PLAN 6.1) ----------------------------------------------------

def test_a_token_reads_its_fact_by_key_and_writes_its_canonical_text():
    last = c.parse_token("last")
    assert (last.window, last.key, last.text) == (6, "last@6", "last")
    assert c.parse_token("last@6") == last
    three = c.parse_token("LAST@3~2")
    assert (three.key, three.text, three.direction) == ("last@3", "last@3~2", "yes")
    assert c.parse_token("load-").direction == "fewer" and c.parse_token("load").direction == "more"
    assert c.parse_token("yellow").direction == "fewer"
    assert c.parse_token("apps").key == "apps" and c.parse_token("apps").window is None


def test_token_labels_write_the_window_and_the_floor():
    assert c.token_label(c.parse_token("last@10")) == "Appeared in the last 10 matches"
    assert c.token_label(c.parse_token("last~3")) == "Appeared in at least 3 of the last 6 matches"
    assert c.token_label(c.parse_token("apps~1")) == "At least 1 appearance, all competitions"
    assert c.token_label(c.parse_token("rest~4")) == "At least 4 days since his last appearance"
    assert c.token_label(c.parse_token("named@3")) == "Named in the last 3 matchday squads"
    assert c.CATALOGUE["last"].label == "Appeared in the last N matches"
    assert c.direction_words(c.parse_token("age-")) == "Younger first"
    assert c.direction_words(c.parse_token("age")) == "Older first"
    assert c.direction_words(c.parse_token("rest-")) == "Fewer days first"
    assert c.direction_words(c.parse_token("apps~5")) == "Those who meet it first"
    # Re-pinned in Phase W (D02): the product reads every listed position, in any order.
    assert c.direction_words(c.parse_token("pos")) == (
        "Lists this position, then one next to it, then the same line")


def test_the_canonical_form_orders_families_drops_defaults_and_the_preset():
    # Re-pinned at root step V3 (D01): Season use as offered leads with its floor, apps~1.
    found = canonical(" st : Goals , APPS ; GK:apps ; mf:apps~1,pos,apps,last@6 ; "
                      "W:last@3,apps~2 ")
    assert found.query == "GK:apps;W:last@3,apps~2;ST:goals,apps"   # MF is the preset's
    assert found.preset == "season" and tuple(found.lists) == c.FAMILIES
    assert found.lists["CB"] == c.offered("season").lists["CB"]
    assert found.lists["MF"] == c.offered("season").lists["MF"]
    assert canonical("MF:pos,apps,last").query == "MF:pos,apps,last"   # the registered list
    assert canonical(found.query).query == found.query
    assert canonical("", "goals").query == "" and canonical(None).query == ""
    assert canonical("W:pos,goals,goals_last,apps", "goals").query == ""
    assert canonical("W:pos,goals,goals_last,apps").query == "W:pos,goals,goals_last,apps"
    assert canonical("GK:apps;", " Goals ").preset == "goals"
    # Root step L4: E-14's consequence (2) withdrew Rotation; its link is refused with the line.
    assert refusal("GK:apps;", " Rotation ") == c.E14_WITHDRAWN["rotation"]


def test_the_canonical_form_is_stable_under_any_spelling_of_the_same_lists():
    rng = random.Random(20261129)
    offered = [cid for cid, criterion in c.CATALOGUE.items() if not criterion.withdrawn]
    for _ in range(600):
        parts, written = {}, []
        for family in rng.sample(c.FAMILIES, rng.randint(0, len(c.FAMILIES))):
            chosen = rng.sample(offered, rng.randint(1, c.MAX_TOKENS))
            tokens = []
            for cid in chosen:
                criterion = c.CATALOGUE[cid]
                text = cid
                if criterion.reversible and rng.random() < 0.4:
                    text += "-"
                if criterion.windows and rng.random() < 0.6:
                    text += f"@{rng.choice(criterion.windows)}"
                if criterion.floor and not text.endswith("-") and rng.random() < 0.3:
                    text += f"~{rng.randint(1, 3)}"
                tokens.append(text.upper() if rng.random() < 0.2 else text)
            parts[family] = tokens
            written.append(f" {family.lower()}: " + " , ".join(tokens))
        rng.shuffle(written)
        preset = rng.choice([p for p in c.PRESETS if not c.preset_withdrawn(p)])
        found = canonical(";".join(written), preset)
        again = canonical(found.query, preset)
        assert again == found
        for family, tokens in parts.items():
            assert [t.text for t in found.lists[family]] == [
                c.parse_token(text).text for text in tokens]
        order = [part.split(":")[0] for part in found.query.split(";") if part]
        assert order == [f for f in c.FAMILIES if f in order]


@pytest.mark.parametrize(("query", "preset", "words"), [
    ("GK", None, c.BAD_SHAPE),
    ("GK:apps,,last", None, c.BAD_SHAPE),
    ("GK:apps last", None, c.BAD_SHAPE),
    ("GK:last~3@6", None, c.BAD_SHAPE),
    ("GK:" + "apps," * 300 + "apps", None, c.BAD_SHAPE),
    ("XX:apps", None, c.UNKNOWN_FAMILY),
    ("GK:apps;gk:last", None, "list the goalkeeper twice"),
    ("CB:", None, "give centre-backs no criterion"),
    ("ST:pos,apps,last,goals,goals_last", None, "more than 4"),
    ("ST:xg", None, "does not offer for strikers"),
    ("MF:yellow-", None, "“Yellow cards, all competitions” has one direction"),
    ("MF:apps@6", None, "“Appearances, all competitions” takes no number of matches"),
    ("MF:last@5", None, "counts the last 3, 6 or 10 matches"),
    ("MF:named_last~1", None, "takes no floor"),
    ("MF:apps~0", None, c.BAD_FLOOR),
    ("MF:apps~100", None, c.BAD_FLOOR),
    ("MF:last@3~4", None, "A floor on the last 3 matches can be at most 3."),
    ("MF:load-~1", None, c.FLOOR_DIRECTION),
    ("MF:apps,APPS", None, "list “Appearances, all competitions” twice for midfielders"),
    ("MF:load,load-", None, "twice for midfielders"),
    ("", "favourites", c.UNKNOWN_PRESET),
])
def test_a_link_the_grammar_cannot_read_is_one_plain_sentence(query, preset, words):
    assert words in refusal(query, preset)


def test_a_refusal_never_echoes_what_the_link_said():
    for word in ("best", "rating", "recommended", "should", "xg"):
        sentence = refusal(f"ST:pos,{word}")
        assert word not in sentence.lower()


def test_a_floor_and_its_count_are_two_criteria_and_both_may_be_listed():
    found = canonical("MF:pos,last~3,last,apps")
    assert [t.text for t in found.lists["MF"]] == ["pos", "last~3", "last", "apps"]
    assert canonical("MF:last@3,last@10").lists["MF"][1].key == "last@10"


# --- Guards -------------------------------------------------------------------------------

def served_strings() -> list[str]:
    """Every string the criteria serve, in every shape a token can take."""
    found = [c.PRESET_RULE, c.ORDER_RULE, c.MISSING_RULE, c.TIE_KEY, c.MENU_ORDER,
             c.OTHER_LINES, c.WITHDRAWN_EXPERIENCE, c.BAD_SHAPE, c.UNKNOWN_FAMILY,
             c.UNKNOWN_PRESET, c.BAD_FLOOR, c.FLOOR_DIRECTION]
    found += list(c.FAMILY_LABELS.values()) + list(c.FAMILY_WORDS.values())
    found += list(c.CLASS_LABELS.values())
    for criterion in c.CATALOGUE.values():
        found += [criterion.label, criterion.definition, criterion.out_of or ""]
        if criterion.withdrawn:
            found.append(criterion.withdrawn)
        for window in criterion.windows or (None,):
            for fewer in (False, True) if criterion.reversible else (False,):
                token = c.Token(criterion.id, fewer, window)
                found += [c.token_label(token), c.direction_words(token)]
            if criterion.floor:
                for floor in (1, 2, window or 7):
                    token = c.Token(criterion.id, False, window, floor)
                    found += [c.token_label(token), c.direction_words(token)]
    for preset in c.PRESETS.values():
        found += [preset.label, preset.note]
    return [text for text in found if text]


def test_every_served_string_passes_the_copy_guard():
    strings = served_strings()
    assert len(strings) > 150
    assert scan_labels(strings) == []


def options_shaped() -> dict:
    """The catalogue as L2-A's ``/options`` will serve it (REC 9.1), keys and all."""
    return {
        "presets": [{"id": p.id, "label": p.label, "note": p.note, "withdrawn": p.withdrawn,
                     "lists": {f: [t.text for t in p.lists[f]] for f in c.FAMILIES}}
                    for p in c.PRESETS.values()],
        "criteria": [{"id": cr.id, "label": cr.label, "definition": cr.definition,
                      "source": list(cr.sources), "out_of": cr.out_of,
                      "direction": cr.direction, "reversible": cr.reversible,
                      "windows": list(cr.windows), "families": list(cr.families),
                      "evidence": cr.evidence, "menu": cr.menu, "available": not cr.withdrawn}
                     for cr in c.CATALOGUE.values()],
        "families": dict(c.SLOT_FAMILY),
        "classes": dict(c.CLASS_LABELS),
        "by_id": {cid: {"floor": bool(cr.floor)} for cid, cr in c.CATALOGUE.items()},
        "keys": {c.Token(cid, window=w).key: True for cid, cr in c.CATALOGUE.items()
                 for w in (cr.windows or (None,))},
    }


def test_every_id_and_key_passes_the_key_guard():
    assert banned_key_paths(options_shaped(), parts=BANNED_KEY_PARTS) == []
    assert scan_labels(options_shaped()) == []


def test_no_id_path_or_string_says_recommend():
    """B4: no path, key or string contains "recommend"."""
    text = (BUILDER / "criteria.py").read_text(encoding="utf-8").lower()
    assert "recommend" not in text.replace("recommender.md", "")


ALLOWED = {"__future__", "re", "collections.abc", "dataclasses", "itertools"}


@pytest.mark.parametrize("name", ["__init__.py", "criteria.py", "assign.py"])
def test_the_module_imports_only_what_plan_3_1_allows(name):
    tree = ast.parse((BUILDER / name).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name in ALLOWED, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                assert node.module in ALLOWED, node.module
            elif node.level == 1:
                assert node.module in {"criteria"}, node.module
            else:
                assert node.level == 2 and node.module == "studio", node.module


def test_the_licence_guard_passes_the_new_files():
    spec = importlib.util.spec_from_file_location("check_licensing",
                                                  ROOT / "scripts" / "check_licensing.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    files = [BUILDER / name for name in ("__init__.py", "criteria.py", "assign.py")]
    files += [Path(__file__).resolve(), ROOT / "tests" / "test_builder_assign.py"]
    assert guard.check(files) == []
