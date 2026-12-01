"""E-14's pipeline (``galactico.validation.builder_agreement``) and runner, on synthetic data only.

Claim: on invented seasons with known answers the pipeline gives the protocol's figures: the
builder's own picks (``builder.assign.pick`` over ``builder.criteria``' presets), each fact by
the catalogue's definition as of the day before (R9, poisoned here), the random draw exactly
(against listing every XI), the fixed verdict vocabulary by an exact sign test, consequence (2),
part B's information matching (substitution minutes and cards are never read, listed position
is the squad group), and the split of what may be committed from what stays local. The runner
refuses every unregistered or changed protocol, never stores a football-data.org reply, and
retries Wikipedia politely.

Non-claim: no real season is read here, and no agreement figure on real data is computed (R5).
Every club, player and match below is invented (R7).
"""

from __future__ import annotations

import asyncio
import functools
import importlib.util
import json
import random
from dataclasses import replace
from datetime import date, timedelta
from fractions import Fraction
from itertools import permutations
from math import comb
from pathlib import Path

import httpx
import pytest

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.builder.assign import Conflict, formation_slots, levels_for, pick
from galactico.match_centre.builder.criteria import PRESETS
from galactico.match_centre.season import derive
from galactico.match_centre.season.model import (
    Appearance,
    GoalEvent,
    Match,
    Named,
    Person,
    PersonRef,
    Side,
    SourceRef,
    SquadEntry,
    TeamRef,
)
from galactico.match_centre.season.revisions import MatchCheck, Unattributed
from galactico.match_centre.studio import FORMATIONS, propose
from galactico.validation import builder_agreement as E

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = load("run_builder_agreement", ROOT / "experiments" / "run_builder_agreement.py")

DAY0 = date(2031, 8, 16)


def game(n: int, **fields) -> E.Game:
    base = dict(key=f"m{n:02d}", day=DAY0 + timedelta(days=7 * (n - 1)), competition="la-liga",
                venue="home", opponent="club-x")
    return E.Game(**{**base, **fields})


def season(games, squad=None, **fields) -> E.Season:
    return E.Season(label="2031/32", squad=tuple(squad or E.synthetic_squad()),
                    games=tuple(games), sources={k: "synthetic" for k in E.FACT_KINDS},
                    **fields)


def walk(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)
    else:
        yield node


# ------------------------------------------------------------------ the acceptance run


def test_every_known_answer_case_passes():
    stamp = E.acceptance()
    failed = [(c["case"], c["expected"], c["found"]) for c in stamp["cases"] if not c["passed"]]
    assert failed == []
    assert stamp["passed"] is True and len(stamp["cases"]) >= 12


def test_the_runner_prints_the_stamp_and_exits_zero(capsys):
    assert runner.main(["acceptance"]) == 0
    stamp = json.loads(capsys.readouterr().out)
    assert stamp["passed"] is True
    assert set(stamp["source_hashes"]) == set(runner.SOURCES)


# ------------------------------------------------------------------ the frozen rules


def test_the_frozen_presets_are_the_builders_in_menu_order():
    frozen = E.frozen_presets()
    assert list(frozen) == list(PRESETS)
    assert frozen["season"]["lists"]["GK"] == ["pos", "apps", "last"]
    assert frozen["rotation"]["lists"]["ST"] == ["pos", "named_last", "load-", "apps"]
    assert frozen["experience"]["withdrawn"] and "experience" not in E.offered_presets()


def test_every_fact_an_offered_preset_reads_is_defined():
    s = E.synthetic_season(1)
    facts = E.facts_before(s, 8)
    keys = {token.key for pid in E.offered_presets() for tokens in PRESETS[pid].lists.values()
            for token in tokens if token.id != "pos"}
    assert keys == set(E.fact_keys())
    assert all(set(f.values) == keys for f in facts.values())


def test_the_frozen_config_is_json_and_holds_no_float():
    config = E.frozen_config()
    assert json.loads(json.dumps(config)) == config
    assert not any(isinstance(v, float) for v in walk(config))
    assert config["menu"] == list(FORMATIONS) == ["4-3-3", "4-2-3-1", "4-4-2", "3-5-2"]
    assert config["slots"]["4-3-3"] == [s.id for s in formation_slots("4-3-3")]
    assert config["alpha"] == "1/20" and config["min_untied"] == 10
    assert banned_key_paths(config, parts=BANNED_KEY_PARTS) == []


# ------------------------------------------------------------------ facts (REC 2.2, R9)


def handmade() -> E.Season:
    p = E.synthetic_squad()
    a, b = "A-ST", "B-ST"
    games = [
        game(1, appeared=frozenset({a}), named=frozenset({a, b}), goals={a: 2},
             band="places_1_6"),
        game(2, competition="champions-league", appeared=frozenset({a, b}),
             named=frozenset({a, b}), goals={b: 1}, band="champions_league"),
        game(3, appeared=frozenset({b}), unknown=frozenset({a}), extra={a: 2}, named=None,
             goals=None, band="places_7_below"),
        game(4, appeared=frozenset({a}), named=frozenset({a}), goals={a: 1},
             band="places_1_6"),
        game(5, appeared=frozenset({a, b}), named=frozenset({a, b}), goals={},
             band="places_7_below"),
        game(6, day=DAY0 + timedelta(days=7 * 4 + 3), appeared=frozenset({b}),
             named=frozenset({b}), goals={b: 1}, band="places_1_6"),
        game(7, day=DAY0 + timedelta(days=7 * 6), band="places_1_6"),
    ]
    return season(games, squad=p, before={a: {"la-liga": 1}})


def test_each_fact_is_the_catalogue_definition_by_hand():
    s = handmade()
    k = 6                                            # the 7th match, on day 42
    f = E.facts_before(s, k)
    a, b = f["A-ST"].values, f["B-ST"].values
    # apps: attributed + units not attributed + the count before the first match.
    assert (a["apps"], b["apps"]) == (1 + 1 + 2 + 1 + 1 + 0 + 1, 0 + 1 + 1 + 0 + 1 + 1)
    assert (a["apps_comp"], b["apps_comp"]) == (1 + 1 + 2 + 1 + 1, 0 + 1 + 0 + 1 + 1)
    assert (a["last@6"], b["last@6"]) == (4, 4)
    assert (a["named@6"], b["named@6"]) == (4, 4)       # of the five squads known (not match 3)
    assert (a["named_last"], b["named_last"]) == (False, True)
    # 14 days before day 42: days 28 to 41, matches 5 (day 28) and 6 (day 31).
    assert (a["load"], b["load"]) == (1, 2)
    assert (a["goals"], b["goals"]) == (3, 2)                # match 3's goals not known
    assert (a["goals_comp"], b["goals_comp"]) == (3, 1)
    assert (a["goals_last@6"], b["goals_last@6"]) == (3, 2)
    assert (a["band_apps"], b["band_apps"]) == (2, 1)        # matches 1, 4 and 6
    assert (a["band_goals"], b["band_goals"]) == (3, 1)


def test_facts_the_source_cannot_state_are_missing_never_zero():
    s = handmade()
    unknown = replace(s.games[4], unknown=frozenset({"A-ST"}))          # day 28, in the window
    s2 = replace(s, games=s.games[:4] + (unknown,) + s.games[5:])
    assert E.facts_before(s2, 6)["A-ST"].values["load"] is None
    assert E.facts_before(s2, 6)["B-ST"].values["load"] == 2
    unrowed = replace(s, rowed=frozenset(p.id for p in s.squad) - {"B-ST"},
                      unjoined=frozenset({"A-ST"}))
    a, b = (E.facts_before(unrowed, 6)[p].values for p in ("A-ST", "B-ST"))
    assert a["named@6"] is None and a["named_last"] is None and a["apps"] is not None
    for key in ("apps", "apps_comp", "last@6", "load", "band_apps", "goals", "goals_comp"):
        assert b[key] is None, key
    assert b["named@6"] == 4 and b["goals_last@6"] == 2   # boxes and squads still say
    none_known = replace(s, games=tuple(replace(g, named=None) for g in s.games))
    assert E.facts_before(none_known, 6)["A-ST"].values["named@6"] is None


def test_a_fixture_with_no_band_leaves_the_band_facts_missing():
    s = handmade()
    s = replace(s, games=s.games[:-1] + (replace(s.games[-1], band=None),))
    values = E.facts_before(s, 6)["A-ST"].values
    assert values["band_apps"] is None and values["band_goals"] is None
    assert values["apps"] is not None


def test_the_load_window_holds_the_14_days_before_and_not_the_15th():
    games = [game(1, day=DAY0, appeared=frozenset({"A-GK"})),
             game(2, day=DAY0 + timedelta(days=1), appeared=frozenset({"A-GK"})),
             game(3, day=DAY0 + timedelta(days=15))]
    s = season(games)
    assert E.facts_before(s, 2)["A-GK"].values["load"] == 1


def test_r9_no_match_on_or_after_the_day_changes_a_fact_or_a_pick():
    """ADR-0014's poisoning: every match from the decision's day on is rewritten, and no fact,
    pick or baseline of the decision moves."""
    for seed in range(2):
        s = E.synthetic_season(seed)
        everyone = frozenset(p.id for p in s.squad)
        for k in E.decisions(s):
            later = tuple(replace(g, appeared=everyone, named=frozenset(), started=everyone,
                                  goals={p: 7 for p in everyone}, extra={p: 3 for p in everyone},
                                  band="places_1_6", attributable=True, unknown=frozenset())
                          for g in s.games[k:])
            poisoned = replace(s, games=s.games[:k] + (replace(later[0], band=s.games[k].band),)
                               + later[1:])
            assert E.facts_before(poisoned, k) == E.facts_before(s, k)
            for pid in E.offered_presets():
                for formation, arm in E.ARMS:
                    assert (E.builder_choice(poisoned, k, pid, formation, arm)
                            == E.builder_choice(s, k, pid, formation, arm))
            assert E.lineup_xi(poisoned, k) == E.lineup_xi(s, k)
            assert E.frequent_xi(poisoned, k) == E.frequent_xi(s, k)


def test_a_player_first_named_later_is_not_a_candidate_before():
    squad = list(E.synthetic_squad())
    squad[0] = replace(squad[0], known_from=DAY0 + timedelta(days=7 * 7))
    s = season([game(n) for n in range(1, 11)], squad=squad)
    assert squad[0].id not in {p.id for p in E.candidates(s, 7)}
    assert squad[0].id in {p.id for p in E.candidates(s, 8)}
    assert squad[0].id not in E.facts_before(s, 7)


def test_the_record_refuses_what_it_cannot_hold():
    with pytest.raises(ValueError, match="day order"):
        season([game(2), game(1)])
    with pytest.raises(ValueError, match="unique"):
        season([game(1)], squad=[E.Player("a", 1, "GK"), E.Player("b", 1, "DF")])
    with pytest.raises(ValueError, match="venue"):
        game(1, venue="neutral")
    with pytest.raises(ValueError, match="band"):
        game(1, band="top half")
    with pytest.raises(ValueError, match="group"):
        E.Player("a", 1, "MD")


# ------------------------------------------------------------------ the picks are the builder's


def test_a_pick_is_the_products_own_assignment():
    for seed in range(4):
        s = E.synthetic_season(seed)
        for k in E.decisions(s)[:4]:
            facts = E.facts_before(s, k)
            shirts = {p.id: p.shirt for p in E.candidates(s, k)}
            for pid in E.offered_presets():
                slots = formation_slots("4-3-3")
                found = pick(slots, levels_for(facts, PRESETS[pid].lists, slots), shirts)
                choice = E.builder_choice(s, k, pid, "4-3-3", "none")
                assert not isinstance(found, Conflict)
                assert choice.players == frozenset(found.placement.values())
                assert choice.formation == "4-3-3"


def test_the_formation_rule_takes_the_most_first_choices_then_the_earlier_shape():
    for seed in range(4):
        s = E.synthetic_season(seed)
        for k in E.decisions(s)[:3]:
            facts = E.facts_before(s, k)
            shirts = {p.id: p.shirt for p in E.candidates(s, k)}
            for pid in E.offered_presets():
                vectors = {}
                for shape in FORMATIONS:
                    slots = formation_slots(shape)
                    found = pick(slots, levels_for(facts, PRESETS[pid].lists, slots), shirts)
                    if not isinstance(found, Conflict):
                        vectors[shape] = found.vector
                length = max(map(len, vectors.values()))
                padded = {shape: v + (0,) * (length - len(v)) for shape, v in vectors.items()}
                top = max(padded.values())
                expected = next(shape for shape in FORMATIONS if padded.get(shape) == top)
                assert E.builder_choice(s, k, pid, E.FORMATION_RULE, "none").formation == \
                    expected


def test_level_shapes_go_to_the_earlier_one_in_the_menu():
    # One player for every slot of every shape at level 1: every shape gives 11 first
    # choices, so the rule keeps 4-3-3, the first.
    s = E.synthetic_split()
    choice = E.builder_choice(s, 6, "season", E.FORMATION_RULE, "none")
    assert choice.formation == "4-3-3"


def test_arm_two_marks_the_previous_squads_absentees_unavailable():
    s = E.synthetic_split(12)
    choice = E.builder_choice(s, 7, "season", "4-3-3", "not_named_previous")
    assert choice.players == frozenset(f"B-{slot}" for slot, _, _ in E.SYNTHETIC_SLOTS)
    unknown = replace(s, games=s.games[:6] + (replace(s.games[6], named=None),) + s.games[7:])
    assert E.builder_choice(unknown, 7, "season", "4-3-3", "not_named_previous").reason == \
        "not_known"


def test_a_pool_too_small_is_no_xi_not_an_error():
    squad = [p for p in E.synthetic_squad() if not p.id.endswith("GK")]
    s = season([game(n) for n in range(1, 8)], squad=squad)
    choice = E.builder_choice(s, 6, "season", "4-3-3", "none")
    assert choice.players is None and choice.reason == "no_xi"
    report = E.run_part_a(s)
    row = next(r for r in report["arms"][0]["rows"] if r["row"] == "season")
    assert row["no_xi"] == 1 and row["appeared"]["values"] == [None]


# ------------------------------------------------------------------ the baselines


def test_lineup_baseline_is_studio_propose_on_appearances_before_the_day():
    s = E.synthetic_season(2)
    for k in E.decisions(s)[:5]:
        facts = E.facts_before(s, k)
        players = [{"id": p.id, "name": p.id, "short": p.id, "number": p.shirt,
                    "group": p.group, "apps": facts[p.id].values["apps"]}
                   for p in E.candidates(s, k)]
        assert E.lineup_xi(s, k) == frozenset(propose(players, "4-3-3")[0])


def test_frequent_baseline_takes_the_eleven_most_seen_lower_shirt_first():
    games = [game(n, appeared=frozenset(p.id for p in E.synthetic_squad()
                                        if p.shirt <= 5 or (n % 2 and p.shirt <= 12)))
             for n in range(1, 8)]
    s = season(games)
    # Shirts 1-5 appeared in all six earlier, 6-12 in three; the cut falls among 6-12.
    found = E.frequent_xi(s, 6)
    assert found == frozenset(p.id for p in E.synthetic_squad() if p.shirt <= 11)


def test_previous_starters_are_the_last_matchs():
    s = E.synthetic_settled(10)
    assert E.previous_starters(s, 7) == s.games[6].started


# ------------------------------------------------------------------ the random draw


def test_the_random_draw_equals_listing_every_xi():
    rng = random.Random(1414)
    checked = empty = 0
    for _ in range(1500):
        slots = [f"s{i}" for i in range(rng.randint(1, 5))]
        people = [f"p{i}" for i in range(rng.randint(1, 8))]
        pools = {slot: {p for p in people if rng.random() < rng.choice((0.3, 0.6, 0.9))}
                 for slot in slots}
        seen = {p for p in people if rng.random() < 0.5}
        exact, listed = E.random_draw(slots, pools, seen), E.brute_draw(slots, pools, seen)
        assert exact == listed
        assert exact is None or isinstance(exact, Fraction)
        checked += exact is not None
        empty += exact is None
    assert checked >= 500 and empty >= 100            # both kinds were met


def test_the_random_draw_does_not_depend_on_any_order():
    slots = ["a", "b", "c"]
    pools = {"a": {"x", "y"}, "b": {"y", "z", "w"}, "c": {"x", "w"}}
    seen = {"y", "w"}
    first = E.random_draw(slots, pools, seen)
    for order in permutations(slots):
        assert E.random_draw(list(order), pools, seen) == first


def test_the_random_draw_on_two_alike_teams_is_half_the_eleven():
    s = E.synthetic_split()
    choice = E.builder_choice(s, 6, "season", "4-3-3", "none")
    slots = [slot.id for slot in formation_slots("4-3-3")]
    assert E.random_draw(slots, choice.pools, s.games[6].appeared) == Fraction(11, 2)
    assert E.random_draw(slots, choice.pools, frozenset()) == 0
    everyone = frozenset(p.id for p in s.squad)
    assert E.random_draw(slots, choice.pools, everyone) == 11


def test_the_random_draw_with_disjoint_pools_is_each_pools_share():
    slots = ["g", "d1", "d2"]
    pools = {"g": {"k1", "k2"}, "d1": {"a", "b", "c"}, "d2": {"a", "b", "c"}}
    assert E.random_draw(slots, pools, {"k1", "a"}) == Fraction(1, 2) + Fraction(2, 3)


# ------------------------------------------------------------------ the verdict vocabulary


def test_the_sign_test_is_exact():
    for n in range(1, 16):
        for more in range(n + 1):
            diffs = [1] * more + [-1] * (n - more) + [0] * 3
            untied, m, less, p = E.sign_test(diffs)
            tail = sum(comb(n, i) for i in range(min(more, n - more) + 1))
            assert (untied, m, less) == (n, more, n - more)
            assert p == min(Fraction(1), Fraction(2 * tail, 2 ** n))
    assert E.sign_test([0, 0]) == (0, 0, 0, Fraction(1))


@pytest.mark.parametrize(("diffs", "word"), [
    ([1] * 9, "INCONCLUSIVE"),                         # 9 untied, all one way
    ([1] * 9 + [-1], "AGREES_MORE"),                   # p = 11/512
    ([-1] * 9 + [1] + [0] * 4, "AGREES_LESS"),
    ([1] * 8 + [-1] * 2, "NO_DIFFERENCE"),             # p = 7/64
    ([2, 3, 1, 1, 5, 1, 1, 1, 1, 1, -4], "AGREES_MORE"),
    ([0] * 20, "INCONCLUSIVE"),
])
def test_the_verdict_words_are_fixed(diffs, word):
    found = E.verdict(diffs)
    assert found["verdict"] == word
    assert found["verdict"] in E.VERDICTS


def test_the_verdict_holds_its_p_exactly():
    assert E.verdict([1] * 9 + [-1])["p"] == "11/512"
    assert E.verdict([1] * 8 + [-1] * 2)["p"] == "7/64"


# ------------------------------------------------------------------ the reports


@functools.cache
def _report_a() -> str:
    return json.dumps(E.run_part_a(E.synthetic_season(7)))


def report_a() -> dict:
    return json.loads(_report_a())


def test_part_a_rows_are_presets_in_menu_order_then_the_baselines():
    report = report_a()
    assert [(a["formation"], a["unavailable"]) for a in report["arms"]] == list(E.ARMS)
    primary = report["arms"][0]["rows"]
    assert [r["row"] for r in primary] == [*PRESETS, "season_apps", "frequent_6"]
    assert next(r for r in primary if r["row"] == "experience")["withdrawn"]
    for arm in report["arms"][1:]:
        assert [r["row"] for r in arm["rows"]] == list(PRESETS)
    assert [d["k"] for d in report["decisions"]] == list(range(7, 19))


def test_a_match_the_source_does_not_attribute_is_left_out_of_every_row():
    report = report_a()
    s = E.synthetic_season(7)
    out = [i for i, k in enumerate(E.decisions(s)) if not E.counted(s.games[k])]
    assert out and report["not_attributable"] == len(out)
    for arm in report["arms"]:
        for row in arm["rows"]:
            if "appeared" in row:
                assert all(row["appeared"]["values"][i] is None for i in out)


def test_no_row_counts_more_than_the_candidates_who_appeared():
    report = report_a()
    s = E.synthetic_season(7)
    for i, (row, k) in enumerate(zip(report["decisions"], E.decisions(s), strict=True)):
        ids = {p.id for p in E.candidates(s, k)}
        if row["counted"]:
            assert row["candidates_appeared"] == len(ids & s.games[k].appeared)
        else:
            assert row["candidates_appeared"] is None
        for arm in report["arms"]:
            for line in arm["rows"]:
                value = line.get("appeared", {}).get("values", [None] * 99)[i]
                assert value is None or value <= min(11, row["candidates_appeared"])


def test_means_are_exact_and_paired_with_the_draw_over_the_same_matches():
    report = report_a()
    for row in report["arms"][0]["rows"]:
        if "appeared" not in row:
            continue
        values = [v for v in row["appeared"]["values"] if v is not None]
        assert Fraction(row["appeared"]["exact"]) == Fraction(sum(values), len(values))
        assert row["appeared"]["matches"] == len(values)
        if row["kind"] == "preset":
            draws = row["appeared"]["random_draw"]["values"]
            assert [d is None for d in draws] == [v is None for v in row["appeared"]["values"]]
            kept = [Fraction(d) for d in draws if d is not None]
            assert Fraction(row["appeared"]["random_draw"]["exact"]) == sum(kept) / len(kept)


def test_no_report_holds_a_float_or_a_banned_key():
    for report in (report_a(), E.run_part_b(E.synthetic_settled(16))):
        assert not any(isinstance(v, float) for v in walk(report))
        assert banned_key_paths(report, parts=BANNED_KEY_PARTS) == []
        labels = [v for v in walk(report) if isinstance(v, str)]
        assert scan_labels(labels) == []


def test_consequence_two_is_read_only_on_the_arms_with_no_one_unavailable():
    report = E.run_part_a(E.synthetic_split())
    assert {(w["formation"], w["unavailable"]) for w in report["withdrawn"]} <= {
        (E.FORMATION, "none"), (E.FORMATION_RULE, "none")}
    assert {w["row"] for w in report["withdrawn"]} >= {"season", "goals"}
    settled = E.run_part_a(E.synthetic_settled(14))
    assert [w["row"] for w in settled["withdrawn"]] == ["rotation", "rotation"]


def test_part_b_has_both_windows_and_a_verdict_per_preset():
    s = replace(E.synthetic_settled(18), games=tuple(
        replace(g, day=date(2018, 1, 6) + timedelta(days=7 * n))
        for n, g in enumerate(E.synthetic_settled(18).games)))
    report = E.run_part_b(s, handed={"prior_minutes": {g.key: g.started for g in s.games}})
    windows = {w["window"]: w for w in report["windows"]}
    assert set(windows) == {"from_7th", "since_2018_03_01"}
    assert len(windows["from_7th"]["decisions"]) == 12
    assert all(date.fromisoformat(d["day"]) >= E.E06_WINDOW
               for d in windows["since_2018_03_01"]["decisions"])
    assert len(windows["since_2018_03_01"]["decisions"]) < 12
    rows = [r["row"] for r in windows["from_7th"]["rows"]]
    assert rows == [*PRESETS, *E.BASELINES]
    assert [v["row"] for v in windows["from_7th"]["verdicts"]] == list(E.offered_presets())
    prior = next(r for r in windows["from_7th"]["rows"] if r["row"] == "prior_minutes")
    assert prior["started"]["values"] == [11] * 12


def test_a_baseline_the_protocol_does_not_name_cannot_be_handed_in():
    with pytest.raises(ValueError, match="no baseline"):
        E.run_part_b(E.synthetic_settled(10), handed={"xg_model": {}})


def test_the_report_is_deterministic():
    s = E.synthetic_season(9, matches=10)
    assert E.digest(E.run_part_a(s)) == E.digest(E.run_part_a(s))
    assert E.digest(E.run_part_a(s)) != E.digest(E.run_part_a(E.synthetic_season(10,
                                                                               matches=10)))


# ------------------------------------------------------------------ what may be committed


def test_rows_that_read_football_data_stay_local():
    s = replace(E.synthetic_season(7), sources={
        "appearances": "wikipedia", "goals": "wikipedia", "named": "football_data_org",
        "bands": "football_data_org", "started": "wikipedia"})
    report = E.run_part_a(s)
    public, local = E.split_for_commit(report)
    assert local == json.loads(json.dumps(report))
    primary = {r["row"]: r for r in public["arms"][0]["rows"]}
    for name in ("recent", "rotation", "band"):              # named, named_last, band_*
        assert primary[name] == {"row": name, "label": PRESETS[name].label, "kind": "preset",
                                 "held_locally": E.HELD_LOCALLY}
    for name in ("season", "goals", "competition", "season_apps", "frequent_6"):
        assert "appeared" in primary[name] and "named" not in primary[name]
    for arm in public["arms"][1::2]:                          # arm 2 reads named lists
        assert all("held_locally" in r for r in arm["rows"] if "withdrawn" not in r)
    kept = {(r["row"], a["formation"], a["unavailable"]) for a in public["arms"]
            for r in a["rows"] if "appeared" in r}
    assert all((w["row"], w["formation"], w["unavailable"]) in kept
               for w in public["withdrawn"])
    text = json.dumps(public)
    assert "football_data_org" not in json.dumps([r.get("reads") for a in public["arms"]
                                                  for r in a["rows"]])
    assert "named" in json.dumps(local) and text.count('"named":') == 1   # only "sources"


def test_the_archive_report_is_committed_whole():
    report = E.run_part_b(E.season_from_archive(
        E.archive_records(E.synthetic_settled(14)), E.archive_groups(E.synthetic_settled(14)),
        team=9001))
    public, local = E.split_for_commit(report)
    assert public == local


WIKIPEDIA_ONLY = {"appearances": "wikipedia", "goals": "wikipedia", "named": "football_data_org",
                  "bands": "football_data_org", "started": "wikipedia"}


def test_the_about_lines_pass_the_copy_guard_and_name_the_bound():
    public, _ = E.split_for_commit(E.run_part_a(replace(E.synthetic_season(7),
                                                        sources=WIKIPEDIA_ONLY)))
    settled = E.synthetic_settled(16, listed=False)
    part_b, _ = E.split_for_commit(E.run_part_b(E.season_from_archive(
        E.archive_records(settled), E.archive_groups(settled), team=9001)))
    lines = E.about_lines(public, part_b)
    assert scan_labels(lines) == []
    assert lines[:3] == [E.ABOUT_DEFINITION, E.ABOUT_BOUND, E.ABOUT_DENIAL]
    assert any("Season use:" in line for line in lines)
    assert lines[-1].startswith("In a replay of 2017/18")
    for template in (E.ABOUT_ROW, E.ABOUT_UNCOUNTED, E.ABOUT_WITHDRAWN, E.ABOUT_ARCHIVE,
                     E.ABOUT_NOT_RUN):
        assert scan_labels(template) == []
    assert "not a prediction" in E.ABOUT_DENIAL
    alone = E.about_lines(None, part_b)
    assert alone == [E.ABOUT_ARCHIVE.format(gap="0.00"), E.ABOUT_DENIAL]
    assert E.about_lines(None, None) == []


# ------------------------------------------------------------------ part B's information matching


def test_the_archive_record_keeps_only_the_matched_facts():
    settled = E.synthetic_settled(10)
    records = E.archive_records(settled, team=9001)
    s = E.season_from_archive(records, E.archive_groups(settled), team=9001)
    assert all(p.positions == () for p in s.squad)
    assert {p.group for p in s.squad} == {"GK", "DF", "MF", "FW"}
    ids = {p.id: str(100 + n) for n, p in enumerate(settled.squad)}
    for mine, theirs in zip(s.games, settled.games, strict=True):
        assert mine.started == frozenset(ids[p] for p in theirs.started)
        assert mine.appeared == frozenset(ids[p] for p in theirs.appeared)
        assert mine.named == frozenset(ids[p] for p in theirs.named)
        assert mine.goals == {ids[p]: g for p, g in theirs.goals.items() if g}
        assert mine.competition == "la-liga" and mine.venue == theirs.venue
    assert set(s.sources.values()) == {"pappalardo"}
    assert not any(field in E.Game.__dataclass_fields__ for field in ("minutes", "cards"))


def test_minutes_cards_and_unplayed_matches_never_reach_the_record():
    settled = E.synthetic_settled(10)
    records = E.archive_records(settled, team=9001)
    base = E.season_from_archive(records, E.archive_groups(settled), team=9001)
    moved = json.loads(json.dumps(records))
    for record in moved:
        for side in record["teamsData"].values():
            formation = side["formation"]
            for entry in formation["lineup"] + formation["bench"]:
                entry.update(yellowCards="2", redCards="1", ownGoals="1")
            if isinstance(formation["substitutions"], list):
                for sub in formation["substitutions"]:
                    sub["minute"] = 89
    unplayed = dict(moved[0], wyId=1, dateutc="2031-12-31 19:00:00", status="Postponed")
    assert E.season_from_archive([*moved, unplayed], E.archive_groups(settled),
                                 team=9001) == base


def test_a_player_is_a_candidate_only_after_his_first_matchday_squad():
    settled = E.synthetic_settled(10)
    records = E.archive_records(settled, team=9001)
    late = 100 + len(settled.squad)
    records[5]["teamsData"]["9001"]["formation"]["bench"].append(
        {"playerId": late, "goals": "0"})
    s = E.season_from_archive(records, {**E.archive_groups(settled), late: "FW"}, team=9001)
    newcomer = next(p for p in s.squad if p.id == str(late))
    assert newcomer.known_from == s.games[5].day
    assert str(late) not in {p.id for p in E.candidates(s, 5)}
    assert str(late) in {p.id for p in E.candidates(s, 6)}


def test_unreadable_goals_leave_the_matchs_goals_unknown():
    settled = E.synthetic_settled(8)
    records = E.archive_records(settled, team=9001)
    records[2]["teamsData"]["9001"]["formation"]["lineup"][0]["goals"] = "null"
    s = E.season_from_archive(records, E.archive_groups(settled), team=9001)
    assert s.games[2].goals is None and s.games[1].goals is not None
    # An unused substitute's entry is never read.
    records = E.archive_records(settled, team=9001)
    formation = records[3]["teamsData"]["9001"]["formation"]
    on = {sub["playerIn"] for sub in formation["substitutions"]}
    unused = next(e for e in formation["bench"] if e["playerId"] not in on)
    unused["goals"] = "null"
    assert E.season_from_archive(records, E.archive_groups(settled), team=9001).games[3].goals \
        is not None


def match(n: int, home: str, away: str, result, *, day: date, competition="la-liga") -> Match:
    teams = {name: TeamRef(key=name, fd_id=None, name=name, short=name, plate=name[:3].upper())
             for name in (home, away)}
    if "real-madrid" in teams:
        teams["real-madrid"] = TeamRef(key="86-real-madrid", fd_id=86, name="Real Madrid",
                                       short="Real Madrid", plate="RMA")
    return Match(key=f"{n}-{home}-v-{away}-{day.isoformat()}", fd_id=n, legacy_keys=(),
                 competition=competition, season="2031/32", stage=None, matchday=None,
                 group=None, kickoff_utc=f"{day.isoformat()}T18:00:00Z", kickoff_confirmed=True,
                 status="FINISHED", home=teams[home], away=teams[away], result=Side(*result),
                 half_time=Side(None, None), duration="REGULAR", winner=None, referee=None,
                 ground=None, attendance=None, report_url=None, source_updated=None,
                 sources=())


def test_the_archive_table_rule_is_the_season_derive_rule():
    rng = random.Random(6)
    clubs = [f"club-{i}" for i in range(10)]
    matches, rows = [], []
    for n in range(60):
        home, away = rng.sample(clubs, 2)
        day = DAY0 + timedelta(days=n // 3)
        result = (rng.randint(0, 3), rng.randint(0, 3))
        matches.append(match(n + 1, home, away, result, day=day))
        rows.append((day, home, away, *result))
    for day in (DAY0 + timedelta(days=d) for d in (3, 8, 15, 21)):
        derived = derive.table(matches, view="all", before=day, competition="la-liga")
        mine = E.table_places(rows, day)
        assert {r.team.key: r.position for r in derived.rows} == mine
    assert E.table_places(rows, DAY0) == {}               # before any result, no place
    assert E.band_of_place(6) == "places_1_6" and E.band_of_place(7) == "places_7_below"
    assert E.band_of_place(None) is None


# ------------------------------------------------------------------ part A's record


REF = SourceRef("wikipedia", "2031-10-01T00:00:00Z", "2031-09-01T12:00:00Z", 1, None)


def people():
    entries, persons = [], []
    for n, (slot, group, position) in enumerate(E.SYNTHETIC_SLOTS, start=1):
        ref = PersonRef(key=f"{900 + n}-player-{slot.lower()}", name=f"Player {slot}")
        entries.append(SquadEntry(person=ref, group=group, shirt=n, born=None,
                                  nationality=None))
        persons.append(Person(ref=ref, fd_id=900 + n, wp_title=f"Player {slot}", qid=None,
                              born=None, nationality=None, group=group, positions=(position,),
                              shirt=n, height_cm=None, birthplace=None, sources=()))
    return entries, persons


def test_the_catalogue_record_reads_the_grid_the_lists_and_the_boxes():
    entries, persons = people()
    keys = [e.person.key for e in entries]
    day = DAY0
    m1 = match(1, "real-madrid", "club-a", (2, 0), day=day)
    m2 = match(2, "club-b", "real-madrid", (1, 1), day=day + timedelta(days=4),
               competition="champions-league")
    m3 = match(3, "real-madrid", "club-c", (1, 0), day=day + timedelta(days=8))
    m4 = match(4, "real-madrid", "club-d", (0, 0), day=day + timedelta(days=12))  # not checked
    appearances = [Appearance(PersonRef(k, k), m.key, "appeared", (REF,))
                   for m in (m1, m2, m3) for k in keys]
    appearances[3] = replace(appearances[3], state="not_attributable")
    checks = [MatchCheck(m.key, m.competition, m.key[-10:], 11, m is not m3, None, None, None)
              for m in (m1, m2, m3)]
    unattributed = [Unattributed(PersonRef(keys[3], keys[3]), "la-liga", 2, (m1.key,))]
    scorer = keys[9]
    goals = [GoalEvent(m1.key, "home", 10, None, "Player ST", scorer, False, False, None, ()),
             GoalEvent(m1.key, "home", 20, None, "Other", None, False, True, None, ()),
             GoalEvent(m2.key, "away", 30, None, "Player ST", scorer, False, False, None, ())]
    named = {m1.key: None, m2.key: frozenset(keys)}              # m1's squad withheld
    persons[10] = replace(persons[10], fd_id=None)               # no id joins him
    s = E.season_from_catalog(
        squad=entries, people=persons, matches=[m3, m1, m2, m4], appearances=appearances,
        checks=checks, unattributed=unattributed,
        first={"Player LB": {"la-liga": 1, "champions-league": 0}}, goals=goals, named=named,
        bands={m1.key: "places_1_6", m3.key: None}, label="2031/32",
        sources={"appearances": "wikipedia", "goals": "wikipedia",
                 "named": "football_data_org", "bands": "football_data_org"})
    assert [g.key for g in s.games] == [m1.key, m2.key, m3.key]
    g1, g2, g3 = s.games
    assert g1.unknown == frozenset({keys[3]}) and keys[3] not in g1.appeared
    assert g1.extra == {keys[3]: 2} and g1.attributable is True
    assert g3.attributable is False and not E.counted(g3)
    assert g1.named is None and g2.named == frozenset(keys) and g3.named is None
    assert s.unjoined == frozenset({keys[10]}) and s.rowed == frozenset(keys)
    assert g3.unknown == frozenset(keys)              # its check failed: no one is settled
    assert g1.goals == {scorer: 1} and g2.goals == {scorer: 1}
    assert g3.goals is None                           # 1 goal, none in the box
    assert (g1.band, g2.band, g3.band) == ("places_1_6", "champions_league", None)
    assert (g1.venue, g2.venue) == ("home", "away") and g2.opponent == "club-b"
    assert g1.saved == REF.revised
    assert s.before == {keys[1]: {"la-liga": 1, "champions-league": 0}}
    assert [p.positions for p in s.squad][:2] == [("Goalkeeper",), ("Left-back",)]


class FakeView:
    def __init__(self, value, credits=("wikipedia",), missing=()):
        self.value, self.credits, self.missing = value, credits, missing


class FakeCatalog:
    """A stand-in with the catalogue's methods, on invented model objects."""

    def __init__(self):
        entries, persons = people()
        self.entries = entries
        day = DAY0
        self.matches = [match(1, "real-madrid", "club-a", (1, 0), day=day),
                        match(2, "club-b", "real-madrid", (0, 2), day=day + timedelta(days=7)),
                        match(3, "club-a", "club-b", (3, 0), day=day + timedelta(days=1))]
        madrid = [m for m in self.matches if "real-madrid" in m.key]
        keys = [e.person.key for e in entries]
        appearances = tuple(Appearance(PersonRef(k, k), m.key, "appeared", (REF,))
                            for m in madrid for k in keys)
        checks = tuple(MatchCheck(m.key, m.competition, m.key[-10:], 11, True, None, None,
                                  None) for m in madrid)

        class Article:
            matches = tuple(madrid)
            goals = ()
            season = "2031/32"

        class Grid:
            pass

        Grid.appearances, Grid.checks, Grid.unattributed, Grid.first = (
            appearances, checks, (), {})

        class Facts:
            article = Article
            squad = tuple(entries)
            people = tuple(persons)
            grid = Grid

        self.facts = Facts
        self.asked: list[str] = []

    async def teams(self, slug):
        self.asked.append(f"teams:{slug}")
        return FakeView([])

    async def madrid(self):
        return FakeView(self.facts)

    async def named(self, key):
        self.asked.append(key)
        return FakeView([Named(PersonRef(key, key), m.key, ()) for m in self.matches[:2]])

    async def season_matches(self, slug):
        return FakeView(list(self.matches), credits=("football_data_org",))


def test_part_a_gathers_through_the_catalogue_and_the_derived_table():
    fake = FakeCatalog()
    everyone = frozenset(e.person.key for e in fake.entries)

    async def squads(catalog, facts):
        assert catalog is fake and facts is fake.facts
        return {fake.matches[0].key: everyone, fake.matches[1].key: None}

    s = asyncio.run(runner.gather_part_a(fake, squads=squads))
    # FD's La Liga clubs first (Real Madrid's squad held, so the players join), then every
    # list is held (root step L4: without the first, no player joined and none was read).
    assert fake.asked == ["teams:la-liga", *[e.person.key for e in fake.entries]]
    assert [g.key for g in s.games] == [m.key for m in fake.matches[:2]]
    assert s.games[0].named == everyone and s.games[1].named is None
    # Before match 1 no result counts, so its opponent is in neither part; before match 2
    # club-b has lost its one match and is 3rd of 3: places 1 to 6, from the derived table.
    assert s.games[0].band is None and s.games[1].band == "places_1_6"
    assert s.sources["named"] == "football_data_org" and s.sources["bands"] == \
        "football_data_org"


def test_part_a_joins_the_grid_to_boxes_the_schedule_re_keyed():
    """Root step L4: with the schedule held, ``Catalog.madrid`` re-keys each box to the
    schedule's match (its own key kept in ``legacy_keys``) while the revision grid keeps the
    box's key; the record joins them, so no game is lost and each keeps who appeared."""
    fake = FakeCatalog()
    plain = asyncio.run(runner.gather_part_a(FakeCatalog(), squads=lambda c, f: _none(f)))
    fake.facts.article.matches = tuple(
        replace(m, key=f"fd-{m.key}", legacy_keys=(m.key,))
        for m in fake.facts.article.matches)
    s = asyncio.run(runner.gather_part_a(fake, squads=lambda c, f: _none(f)))
    assert [g.key for g in s.games] == [f"fd-{g.key}" for g in plain.games]
    assert [g.appeared for g in s.games] == [g.appeared for g in plain.games]
    assert all(g.appeared for g in s.games)


async def _none(facts):
    return {m.key: None for m in facts.article.matches}


# ------------------------------------------------------------------ the runner's refusals


def test_execute_refuses_without_a_registered_protocol(capsys, tmp_path):
    assert runner.main(["execute", "--part", "a", "--results", str(tmp_path / "r.json"),
                        "--local-out", str(tmp_path / "local")]) == 2
    assert "refused" in capsys.readouterr().err
    assert runner.refusal("0" * 40) == "the protocol commit is not a commit"
    assert runner.refusal("abc") == "--protocol-commit must be a full lower-case commit sha"


def test_a_registered_protocol_in_a_scratch_repository_passes_and_then_bites(tmp_path):
    import subprocess

    folder = tmp_path / "experiments" / "preregistered" / "E-14-builder-agreement"
    folder.mkdir(parents=True)
    (folder / "preregistration.md").write_text("# E-14\n", encoding="utf-8")
    (folder / "config.json").write_text(json.dumps({"frozen": E.frozen_config()}),
                                        encoding="utf-8")

    def git(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True,
                              text=True).stdout.strip()

    git("init", "-q")
    git("-c", "user.email=e14@example.invalid", "-c", "user.name=E14", "add", ".")
    git("-c", "user.email=e14@example.invalid", "-c", "user.name=E14", "commit", "-qm", "p")
    sha = git("rev-parse", "HEAD")
    assert runner.refusal(sha, root=tmp_path, directory=folder) is None
    (folder / "preregistration.md").write_text("# E-14, edited\n", encoding="utf-8")
    assert runner.refusal(sha, root=tmp_path, directory=folder) == \
        "preregistration.md differs from the registered file"


def test_the_runner_prints_the_config_to_register(capsys):
    assert runner.main(["config"]) == 0
    config = json.loads(capsys.readouterr().out)
    assert runner.config_refusal(config) is None
    assert config["registered_as"].endswith("E-14-builder-agreement/config.json")
    assert banned_key_paths(config, parts=BANNED_KEY_PARTS) == []
    assert not any(isinstance(v, float) for v in walk(config))


def test_the_config_must_freeze_what_the_pipeline_runs():
    config = {"frozen": E.frozen_config()}
    assert runner.config_refusal(config) is None
    changed = json.loads(json.dumps(config))
    changed["frozen"]["presets"]["season"]["lists"]["GK"] = ["pos", "last", "apps"]
    assert runner.config_refusal(changed) == "the config's frozen presets is not the pipeline's"
    changed = json.loads(json.dumps(config))
    changed["frozen"]["alpha"] = "1/10"
    assert runner.config_refusal(changed) == "the config's frozen alpha is not the pipeline's"
    assert runner.config_refusal({}) == "the config has no frozen block"


def test_the_local_results_must_be_outside_the_repository(tmp_path):
    assert runner.outside(tmp_path)
    assert not runner.outside(ROOT / "data" / "local")
    assert not runner.outside(ROOT)


def test_e06s_harness_must_give_its_published_means_again():
    assert runner.harness_refusal(E.E06_PUBLISHED, {"requirement_overlap": 6.0,
                                                    "minutes_overlap": 6.8333}) is None
    assert "minutes_overlap" in runner.harness_refusal(
        E.E06_PUBLISHED, {"requirement_overlap": 6.0, "minutes_overlap": 6.75})


def test_results_split_and_pass_the_guards():
    report = E.run_part_a(replace(E.synthetic_season(3), sources={
        "appearances": "wikipedia", "goals": "wikipedia", "named": "football_data_org",
        "bands": "football_data_org"}))
    public, local = runner.results("A", report, protocol_commit="f" * 40)
    assert runner.guards(public) == []
    assert public["digest"] == E.digest(public["report"])
    assert local["report"] == json.loads(json.dumps(report))
    assert public["about"][:3] == [E.ABOUT_DEFINITION, E.ABOUT_BOUND, E.ABOUT_DENIAL]


# ------------------------------------------------------------------ the polite transport


class Script(httpx.AsyncBaseTransport):
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    async def handle_async_request(self, request):
        self.seen.append(str(request.url))
        status, headers = self.replies.pop(0)
        return httpx.Response(status, headers=headers, json={"ok": status}, request=request)


def ask(transport, url):
    async def go():
        async with httpx.AsyncClient(transport=transport) as client:
            return await client.get(url)
    return asyncio.run(go())


WIKI = ("https://en.wikipedia.org/w/api.php?action=query&prop=revisions&revids=11|12"
        "&rvprop=content|ids&format=json&maxlag=5")


def test_a_429_waits_and_retries_then_gives_up(tmp_path):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    inner = Script([(429, {"retry-after": "5"}), (503, {}), (200, {})])
    reply = ask(runner.Patient(inner, sleep=sleep, clock=lambda: 0.0, spacing=0), WIKI)
    assert reply.status_code == 200 and len(inner.seen) == 3
    assert waits == [5.0, runner.WAIT * 2]
    inner = Script([(429, {})] * 3)
    reply = ask(runner.Patient(inner, sleep=sleep, clock=lambda: 0.0, spacing=0, retries=2),
                WIKI)
    assert reply.status_code == 429 and len(inner.seen) == 3


def test_requests_are_spaced(tmp_path):
    waits, now = [], [100.0]

    async def sleep(seconds):
        waits.append(seconds)

    transport = runner.Patient(Script([(200, {})] * 2), sleep=sleep, clock=lambda: now[0],
                               spacing=8.0)

    async def go():
        async with httpx.AsyncClient(transport=transport) as client:
            await client.get("https://api.football-data.org/v4/persons/1/matches")
            now[0] += 3.0
            await client.get("https://api.football-data.org/v4/persons/2/matches")
    asyncio.run(go())
    assert waits == [5.0]


def test_only_wikipedia_revision_contents_are_kept_on_disk(tmp_path):
    inner = Script([(200, {}), (200, {}), (200, {})])
    transport = runner.Patient(inner, cache=tmp_path, spacing=0)
    assert ask(transport, WIKI).json() == {"ok": 200}
    assert ask(transport, WIKI).json() == {"ok": 200}
    assert len(inner.seen) == 1 and len(list(tmp_path.iterdir())) == 1
    ask(transport, "https://api.football-data.org/v4/persons/1/matches?limit=50")
    ask(transport, "https://en.wikipedia.org/w/api.php?action=query&list=search")
    assert len(list(tmp_path.iterdir())) == 1          # no FD reply, no other query, is kept
    assert not runner.Patient.kept(httpx.Request(
        "GET", "https://api.football-data.org/v4/persons/1?prop=revisions&revids=1"
        "&rvprop=content"))


def test_a_deferred_read_waits_and_is_asked_again():
    """Root step L4: football-data.org's client defers a read past its minute budget rather
    than waiting; the runner waits and asks again, a few times, then gives up."""
    from galactico.match_centre.season.budget import Deferred

    waits, asked = [], []

    async def sleep(seconds):
        waits.append(seconds)

    async def call():
        asked.append(1)
        if len(asked) < 3:
            raise Deferred("minute", retry_after=45.0 if len(asked) == 2 else 0.0)
        return "read"

    assert asyncio.run(runner.patiently(call, sleep=sleep)) == "read"
    # The client's own wait is kept where it is the longer one.
    assert waits == [runner.WAITS[0], max(runner.WAITS[1], 45.0)] and len(asked) == 3

    async def never():
        raise Deferred("minute")

    with pytest.raises(Deferred):
        asyncio.run(runner.patiently(never, waits=(1.0,), sleep=sleep))


def test_the_runners_reads_go_through_the_environments_proxy(monkeypatch):
    """E-14 section 8 (root step L4): a bare ``httpx.AsyncHTTPTransport`` ignores
    ``HTTPS_PROXY``, so the key the proxy injects never reached football-data.org. The
    runner's network goes through the proxy where one is set, and straight out where none is."""
    import httpcore

    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    assert isinstance(runner.outbound()._pool, httpcore.AsyncHTTPProxy)
    monkeypatch.delenv("HTTPS_PROXY")
    monkeypatch.delenv("https_proxy", raising=False)
    assert isinstance(runner.outbound()._pool, httpcore.AsyncConnectionPool)
    assert not isinstance(runner.outbound()._pool, httpcore.AsyncHTTPProxy)


def test_the_builder_prints_e14s_committed_about_lines_in_the_pipelines_words():
    """ADR-0039, root step L4: E-14 has run once, so every pick's ``lines.agreement`` says
    what the check is, then the About lines its committed results give (``about_lines`` over
    the committable reports, consequence (1)), then the withdrawal consequence (2) made. The
    product keeps its own copy (it never imports ``galactico.validation``); this test ties
    every line to the committed results files and the pipeline's sentence shapes, so a change
    to either fails here. Replaces root step L2's not-run test."""
    from galactico.match_centre.builder import criteria as c
    from galactico.match_centre.builder import sentences as say

    folder = ROOT / "experiments" / "preregistered" / "E-14-builder-agreement"
    part_a = json.loads((folder / "results.part_a.json").read_text(encoding="utf-8"))
    part_b = json.loads((folder / "results.part_b.json").read_text(encoding="utf-8"))
    for results in (part_a, part_b):
        assert results["digest"] == E.digest(results["report"])
        assert results["protocol_commit"] == "5732636298acc69143a12300ffa079a02a94b013"
    lines = E.about_lines(part_a["report"], part_b["report"])
    assert part_a["about"] == E.about_lines(part_a["report"])
    assert part_b["about"] == E.about_lines(None, part_b["report"])
    withdrawn = [E.ABOUT_WITHDRAWN.format(label=PRESETS[pid].label)
                 for pid in c.E14_WITHDRAWN]
    assert [c.E14_WITHDRAWN[pid] for pid in c.E14_WITHDRAWN] == withdrawn == [
        E.ABOUT_WITHDRAWN.format(label="Rotation")]
    intro, *rest = say.AGREEMENT
    assert rest == [*lines, *withdrawn]
    assert intro.startswith("A registered check compares")
    # What the page prints: the scope line first (a Phase V decision, V1-B2-09), the
    # registered lines, then the product's own line on Rotation (V1-B2-13).
    # Root step V3 (D01): the product's amendment line closes the block.
    assert (say.E14_SCOPE, *say.AGREEMENT, say.ROTATION_NO_FAULT,
            c.AMENDED_LINE) == say.AGREEMENT_SHOWN
    assert scan_labels([c.AMENDED_LINE]) == []
    assert "real 2026/27 season" in say.E14_SCOPE and not any(
        ch.isdigit() for ch in say.E14_SCOPE.replace("2026/27", "").replace("E-14", ""))
    assert scan_labels([say.E14_SCOPE, say.ROTATION_NO_FAULT]) == []
    assert E.ABOUT_DENIAL in say.AGREEMENT and E.ABOUT_BOUND in say.AGREEMENT
    for line in say.AGREEMENT:
        assert scan_labels([line]) == [], line
    # The committed reports hold no football-data.org row's figures (ADR-0036, R7).
    assert part_a["report"]["sources"]["appearances"] == "wikipedia"
    for arm in part_a["report"]["arms"]:
        for row in arm["rows"]:
            assert "held_locally" in row or set(row.get("reads", ())) <= E.COMMITTABLE, row
    assert all("N_k" not in json.dumps(arm) for arm in part_a["report"]["arms"])


def test_e14s_withdrawal_hides_the_preset_and_keeps_the_registered_presets():
    """Consequence (2), fixed in advance: a preset whose picks appeared no more often than its
    random draw in the arms with no one unavailable is withdrawn. The product refuses it and
    shows it unavailable with its line; the registered presets (the protocol's frozen config)
    are unchanged, so the pipeline's synthetic cases still run it."""
    from galactico.match_centre.builder import criteria as c

    registered = json.loads((ROOT / "experiments" / "preregistered" / "E-14-builder-agreement"
                             / "config.json").read_text(encoding="utf-8"))
    assert registered["frozen"] == E.frozen_config()
    assert "rotation" in E.offered_presets() and PRESETS["rotation"].withdrawn is None
    refused = c.normalise("", "rotation")
    assert isinstance(refused, c.Refusal) and refused.sentence == c.E14_WITHDRAWN["rotation"]
    assert c.preset_withdrawn("rotation") == c.E14_WITHDRAWN["rotation"]
    assert c.preset_withdrawn("season") is None
    assert c.preset_withdrawn("experience") == PRESETS["experience"].withdrawn
