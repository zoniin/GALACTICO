"""The lineup builder's assignment oracle (PLAN 6.2, REC 3.2 and 6.3), and the solver against it.

The first part checks the oracle itself: its imports, hand instances whose answers are derived
in the comments beside them (not computed by the oracle), a plainer enumeration on seeded
instances, the generator's rules, and the non-vacuity counts PLAN's L1-B block asks for. The
second part runs ``galactico.match_centre.builder.assign.pick`` by its 6.2 contract on the same
3,000 seeded instances and asks for the oracle's placement and vector exactly, and, wherever no
XI exists, the oracle's empty slots and a minimal repair of the smallest size; it also checks
the properties of REC 6.3 through the solver. That part is skipped only while ``assign.py`` is
not written. The author of this file has not read the solver or its prototype: the names of the
reply's fields beyond 6.2's (``freeing``, ``short``, ``pool``, a declaration's ``kind``,
``slot`` and ``player``) were read from the running module's dataclass fields, and each is
checked only for what the oracle can verify. Data-free: every instance is drawn numbers.
"""

from __future__ import annotations

import ast
import itertools
import random
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

import builder_oracle as oracle
import pytest
from builder_oracle import (
    FEWER,
    GOAL_FILLED,
    GOAL_XI,
    MORE,
    Criterion,
    Declaration,
    OracleSlot,
)

ORACLE = Path(__file__).with_name("builder_oracle.py")
ROOT = Path(__file__).resolve().parents[1]
SOLVER = ROOT / "galactico" / "match_centre" / "builder" / "assign.py"
SEEDS = range(3000)
"""PLAN 6, L1-B: at least 3,000 seeded instances."""
FLOOR = 100
"""Each non-vacuity count must reach this many of the 3,000 seeded instances."""


def lock(slot: str, player: str) -> Declaration:
    return Declaration("lock", slot, player)


def out(player: str) -> Declaration:
    return Declaration("out", None, player)


@pytest.fixture(scope="module")
def seeded():
    """Every seeded instance with the oracle's answer, drawn once for the module."""
    rows = []
    for seed in SEEDS:
        inst = oracle.instance(seed)
        # GOAL_XI: the oracle's reading of what a repair must achieve (its docstring, and the
        # L1-B requests file).
        truth = oracle.solve(inst.slots, inst.levels, inst.shirts, inst.locks, inst.out, GOAL_XI)
        rows.append((inst, truth))
    return rows


# --------------------------------------------------------------------------- the file


def test_the_oracle_imports_three_modules_and_nothing_from_galactico() -> None:
    tree = ast.parse(ORACLE.read_text(encoding="utf-8"))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative import"
            roots.add(node.module.split(".")[0])
    # ``from __future__ import annotations`` is a compiler directive, not a dependency.
    assert roots - {"__future__"} == {"itertools", "random", "collections"}
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert not called & {"__import__", "exec", "eval", "compile", "open"}


def test_the_oracle_names_neither_the_solver_nor_its_prototype() -> None:
    # The AST check above keeps ``galactico`` out of the imports; this keeps the solver's and
    # the prototype's names out of the file, so nothing in it can reach either one.
    text = ORACLE.read_text(encoding="utf-8")
    assert "assign_proto" not in text and "assign.py" not in text and "builder.assign" not in text


def test_pytest_collects_nothing_from_the_oracle() -> None:
    assert not ORACLE.stem.startswith("test_") and not ORACLE.stem.endswith("_test")
    tree = ast.parse(ORACLE.read_text(encoding="utf-8"))
    names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef | ast.ClassDef)]
    assert not [name for name in names if name.lower().startswith("test")]


# --------------------------------------------------------------------------- step 1: levels


def test_more_second_choices_decide_when_first_choices_are_level() -> None:
    # X: a 1st, b 2nd. Y: a 1st, c 3rd. The three XIs:
    #   X=a, Y=c -> levels 1, 3 -> (1, 0, 1)
    #   X=b, Y=a -> levels 2, 1 -> (1, 1, 0)   <- one first choice each way; more seconds
    #   X=b, Y=c -> levels 2, 3 -> (0, 1, 1)
    # Shirt numbers favour a and c everywhere else, so step 2 never decides here.
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2))
    levels = {"X": {"a": 1, "b": 2}, "Y": {"a": 1, "c": 3}}
    truth = oracle.solve(slots, levels, {"a": 9, "b": 30, "c": 2})
    assert truth.placement == {"X": "b", "Y": "a"}
    assert truth.vector == (1, 1, 0)
    assert truth.tied == (frozenset({"a", "b"}),)


def test_first_choices_come_before_any_number_of_later_ones() -> None:
    # The XI X=a, Y=b, Z=e gives levels 1, 1, 4 -> (2, 0, 0, 1). The XI X=d, Y=a, Z=b gives
    # 2, 2, 1 -> (1, 2, 0, 0), whose levels add up to less (5 against 6). Lexicographic order
    # takes the two first choices: no sum of levels is formed or compared.
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2), OracleSlot("Z", 3))
    levels = {"X": {"a": 1, "d": 2}, "Y": {"b": 1, "a": 2}, "Z": {"e": 4, "b": 1}}
    truth = oracle.solve(slots, levels, {"a": 1, "b": 2, "d": 3, "e": 4})
    assert truth.placement == {"X": "a", "Y": "b", "Z": "e"}
    assert truth.vector == (2, 0, 0, 1)


def test_the_vector_runs_to_the_deepest_level_passed_out_players_included() -> None:
    # The oracle's reading of L: the deepest level of any list as passed. Here that level (5)
    # belongs to an out player, so the vector keeps its trailing zeros.
    slots = (OracleSlot("X", 1),)
    levels = {"X": {"a": 1, "z": 5}}
    truth = oracle.solve(slots, levels, {"a": 1, "z": 2}, out={"z"})
    assert truth.vector == (1, 0, 0, 0, 0)
    assert oracle.depth(levels) == 5 and oracle.depth({"X": {}}) == 0


# --------------------------------------------------------------------------- step 2: shirts


def test_the_lowest_shirt_held_by_one_xi_only_decides_between_level_xis() -> None:
    # Every XI gives both slots a first choice. Shirts: a 5, b 3, c 4, d 7.
    #   {b, c} 3, 4   {b, d} 3, 7   {a, c} 4, 5   {a, d} 5, 7
    # {b, c} against {b, d}: they differ on 4 and 7; 4 is the lowest, {b, c} holds it.
    # {b, d} against {a, c}: they differ on all four; 3 is the lowest, {b, d} holds it.
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2))
    levels = {"X": {"a": 1, "b": 1}, "Y": {"c": 1, "d": 1}}
    truth = oracle.solve(slots, levels, {"a": 5, "b": 3, "c": 4, "d": 7})
    assert truth.placement == {"X": "b", "Y": "c"}
    assert truth.tied == tuple(map(frozenset, (("b", "c"), ("b", "d"), ("a", "c"), ("a", "d"))))
    assert oracle.necessary(truth) == frozenset()
    assert oracle.possible(truth) == frozenset("abcd")


def test_shirts_never_overrule_levels() -> None:
    # X: a 1st (shirt 40), b 2nd (shirt 1). Y: c 1st only. Taking b would hold shirt 1 but
    # give X its second choice: (1, 1) loses to (2, 0).
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2))
    levels = {"X": {"a": 1, "b": 2}, "Y": {"c": 1}}
    truth = oracle.solve(slots, levels, {"a": 40, "b": 1, "c": 2})
    assert truth.placement == {"X": "a", "Y": "c"}
    assert truth.vector == (2, 0)


# --------------------------------------------------------------------------- step 3: placement


def test_placement_walks_the_slot_order_not_the_order_slots_are_passed_in() -> None:
    # Passed as X then Y, but Y comes first in the slot order. Both placements of a (10) and
    # b (4) give two first choices; at Y, the first slot, b has the lower shirt.
    slots = (OracleSlot("X", 2), OracleSlot("Y", 1))
    levels = {"X": {"a": 1, "b": 1}, "Y": {"a": 1, "b": 1}}
    truth = oracle.solve(slots, levels, {"a": 10, "b": 4})
    assert truth.placement == {"Y": "b", "X": "a"}
    assert truth.placements == 2
    assert oracle.placement_key(truth.placement, slots, {"a": 10, "b": 4}) == (4, 10)


def test_placement_takes_lower_shirts_only_among_placements_level_on_step_one() -> None:
    # Y (first in slot order): a 1st, b 2nd. X: b 1st, a 2nd. Shirts a 2, b 1.
    # Y=a, X=b -> (2, 0); Y=b, X=a -> (0, 2). Step 3 alone would put b (1) at Y; step 1 decides.
    slots = (OracleSlot("Y", 1), OracleSlot("X", 2))
    levels = {"Y": {"a": 1, "b": 2}, "X": {"b": 1, "a": 2}}
    truth = oracle.solve(slots, levels, {"a": 2, "b": 1})
    assert truth.placement == {"Y": "a", "X": "b"}
    assert truth.placements == 1


# --------------------------------------------------------------------------- locks and outs


def test_a_lock_holds_and_the_rest_is_picked_around_it() -> None:
    # Unlocked: X=a, Y=b -> (2, 0). With a locked at Y, X takes b at its second level -> (1, 1).
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2))
    levels = {"X": {"a": 1, "b": 2}, "Y": {"a": 1, "b": 1}}
    shirts = {"a": 1, "b": 2}
    assert oracle.solve(slots, levels, shirts).placement == {"X": "a", "Y": "b"}
    truth = oracle.solve(slots, levels, shirts, locks={"Y": "a"})
    assert truth.placement == {"X": "b", "Y": "a"}
    assert truth.vector == (1, 1)


def test_an_out_player_is_never_picked() -> None:
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2))
    levels = {"X": {"a": 1, "b": 2, "c": 3}, "Y": {"a": 1, "c": 1}}
    truth = oracle.solve(slots, levels, {"a": 1, "b": 2, "c": 3}, out={"a"})
    # Without a: X=b (2nd), Y=c (1st) -> (1, 1, 0); X=c (3rd), Y has no one left.
    assert truth.placement == {"X": "b", "Y": "c"}
    assert truth.vector == (1, 1, 0)


# --------------------------------------------------------------------------- conflicts


def test_a_lock_elsewhere_can_empty_a_slot_and_removing_it_mends_both_readings() -> None:
    # X's only player a is locked at Y: X has no candidate. Removing the lock leaves X=a, Y=b.
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2))
    levels = {"X": {"a": 1}, "Y": {"a": 1, "b": 2}}
    shirts = {"a": 1, "b": 2}
    truth = oracle.solve(slots, levels, shirts, locks={"Y": "a"})
    assert not truth.feasible and truth.placement is None and truth.vector is None
    assert truth.empty == frozenset({"X"})
    assert truth.repairs == (frozenset({lock("Y", "a")}),)
    assert oracle.repairs(slots, levels, shirts, {"Y": "a"}, goal=GOAL_FILLED) == truth.repairs


def test_no_slot_empty_and_still_no_xi_is_where_the_two_readings_part() -> None:
    # a is out; X and Y can each take only b, so no slot is empty but no XI exists. Making a
    # available mends it (GOAL_XI, the oracle's reading). Under the literal words ("every slot
    # non-empty") nothing needs removing, so that reading lists no repair.
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2))
    levels = {"X": {"a": 1, "b": 2}, "Y": {"a": 1, "b": 1}}
    shirts = {"a": 1, "b": 2}
    truth = oracle.solve(slots, levels, shirts, out={"a"})
    assert not truth.feasible
    assert truth.empty == frozenset()
    assert truth.repairs == (frozenset({out("a")}),)
    assert oracle.repairs(slots, levels, shirts, out={"a"}, goal=GOAL_FILLED) == ()


def test_fewer_eligible_players_than_slots_has_no_repair() -> None:
    # Three slots, two players in all: no declaration's removal can give an XI (6.2: "Conflict
    # with an empty declaration set").
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2), OracleSlot("Z", 3))
    levels = {s.id: {"a": 1, "b": 1} for s in slots}
    shirts = {"a": 1, "b": 2}
    for outs in (frozenset(), frozenset({"a"})):
        truth = oracle.solve(slots, levels, shirts, out=outs)
        assert not truth.feasible
        assert truth.repairs == ()
    assert oracle.solve(slots, {"X": {}, "Y": {"a": 1}, "Z": {"b": 1}}, shirts).empty == {"X"}


def test_every_minimal_repair_is_listed_smallest_first() -> None:
    # X: a, b. Y: a, c. Z: d. Out: a (shirt 7), b (3), c (5). X and Y are empty.
    # Under GOAL_XI a alone does not mend it (X and Y would share a), so every repair has two:
    #   {b, c} (X=b, Y=c), {a, b} (X=b, Y=a), {a, c} (X=a, Y=c).
    # Listed by size, then in the declared order (outs by shirt: b, c, a), as combinations
    # of that order: (b, c), (b, a), (c, a).
    # Under GOAL_FILLED a alone fills both slots, and {b, c} is minimal there too.
    slots = (OracleSlot("X", 1), OracleSlot("Y", 2), OracleSlot("Z", 3))
    levels = {"X": {"a": 1, "b": 1}, "Y": {"a": 1, "c": 1}, "Z": {"d": 1}}
    shirts = {"a": 7, "b": 3, "c": 5, "d": 9}
    outs = frozenset("abc")
    truth = oracle.solve(slots, levels, shirts, out=outs)
    assert truth.empty == frozenset({"X", "Y"})
    assert truth.repairs == (
        frozenset({out("b"), out("c")}),
        frozenset({out("b"), out("a")}),
        frozenset({out("c"), out("a")}),
    )
    assert oracle.repairs(slots, levels, shirts, out=outs, goal=GOAL_FILLED) == (
        frozenset({out("a")}),
        frozenset({out("b"), out("c")}),
    )


def test_declarations_list_locks_in_slot_order_then_outs_by_shirt() -> None:
    slots = (OracleSlot("Y", 2), OracleSlot("X", 1))
    locks, outs = {"Y": "a", "X": "b"}, {"c", "d"}
    rows = oracle.declarations(slots, locks, outs, {"a": 1, "b": 2, "c": 9, "d": 4})
    assert rows == (lock("X", "b"), lock("Y", "a"), out("d"), out("c"))
    kept_locks, kept_out = oracle.without(locks, outs, {lock("X", "b"), out("c")})
    assert kept_locks == {"Y": "a"} and kept_out == frozenset({"d"})


# --------------------------------------------------------------------------- lists (REC 3.1)


def test_a_list_compares_criteria_in_order_and_puts_missing_values_last_both_ways() -> None:
    # First fact, more first; second fact, fewer first.
    #   q (3, 1) and p (3, missing) are level on the first; on the second q's 1 is known and
    #   p's is missing, so q comes first although "fewer" would read a missing value as nothing.
    #   s (1, 2) comes after both on the first fact; r's first fact is missing, so r is last.
    values = {"p": (3, None), "q": (3, 1), "r": (None, 2), "s": (1, 2)}
    criteria = (Criterion(MORE, None), Criterion(FEWER, None))
    assert oracle.list_levels(values, criteria) == {"q": 1, "p": 2, "s": 3, "r": 4}


def test_a_floor_is_a_yes_or_no_criterion_placed_first_and_removes_no_one() -> None:
    # Without the floor: first fact more first -> p (3), s (2), then r and q (1) by the second
    # fact, more first: r (3), q (2).  ->  p 1, s 2, r 3, q 4.
    # With "at least 2" on the second fact: q (2) and r (3) reach it, p (0) does not, and s's
    # missing value does not. Reaching it comes first; then the same comparison.  ->  r, q, p, s.
    values = {"p": (3, 0), "q": (1, 2), "r": (1, 3), "s": (2, None)}
    plain = (Criterion(MORE, None), Criterion(MORE, None))
    gated = (Criterion(MORE, None), Criterion(MORE, 2))
    assert oracle.list_levels(values, plain) == {"p": 1, "s": 2, "r": 3, "q": 4}
    assert oracle.list_levels(values, gated) == {"r": 1, "q": 2, "p": 3, "s": 4}


def test_players_level_on_every_criterion_share_a_level_and_levels_have_no_gap() -> None:
    values = {"a": (1, 1), "b": (1, 1), "c": (0, 0), "d": (0, None)}
    criteria = (Criterion(MORE, None), Criterion(MORE, None))
    assert oracle.list_levels(values, criteria) == {"a": 1, "b": 1, "c": 2, "d": 3}


# --------------------------------------------------------------------------- the enumeration


def _plain(inst):
    """The pick by a plainer route: every ordered choice of distinct players, kept when it obeys
    the declarations, and the least by one tuple key (negated vector, shirts, placement)."""
    seq = oracle.ordered(inst.slots)
    players = sorted(inst.shirts)
    length = oracle.depth(inst.levels)
    best = None
    count = 0
    for chosen in itertools.permutations(players, len(seq)):
        placement = dict(zip((s.id for s in seq), chosen, strict=True))
        if any(p in inst.out or p not in inst.levels[s] for s, p in placement.items()):
            continue
        if any(placement[s] != p for s, p in inst.locks.items()):
            continue
        count += 1
        vec = oracle.vector_of(placement, inst.levels, length)
        key = (
            tuple(-n for n in vec),
            oracle.shirt_key(chosen, inst.shirts),
            oracle.placement_key(placement, seq, inst.shirts),
        )
        if best is None or key < best[0]:
            best = (key, placement, vec)
    return count, (best[1], best[2]) if best else (None, None)


def test_the_listing_equals_a_plainer_enumeration_of_every_ordered_choice(seeded) -> None:
    for inst, truth in seeded[:600]:
        count, (placement, vec) = _plain(inst)
        listed = oracle.assignments(inst.slots, inst.levels, inst.locks, inst.out)
        assert count == len(listed), inst.seed
        assert len({tuple(sorted(a.items())) for a in listed}) == len(listed), inst.seed
        assert (truth.placement, truth.vector) == (placement, vec), inst.seed


# --------------------------------------------------------------------------- the generator


def test_the_generator_keeps_its_rules(seeded) -> None:
    shuffled = 0
    for inst, _ in seeded:
        ids = [s.id for s in inst.slots]
        orders = [s.order for s in inst.slots]
        assert 2 <= len(ids) <= 5 and len(set(ids)) == len(ids) and len(set(orders)) == len(ids)
        assert 2 <= len(inst.shirts) <= 8
        assert len(set(inst.shirts.values())) == len(inst.shirts), "shirt numbers are unique"
        assert set(inst.levels) == set(ids)
        for row in inst.levels.values():
            assert set(row) <= set(inst.shirts) and all(level >= 1 for level in row.values())
            if inst.seed % 3 == 0:
                assert all(level <= 4 for level in row.values())
            elif row:
                assert set(row.values()) == set(range(1, max(row.values()) + 1)), "dense"
        assert len(set(inst.locks.values())) == len(inst.locks)
        assert all(inst.locks[s] in inst.levels[s] for s in inst.locks), "locks are eligible"
        assert not set(inst.locks.values()) & inst.out, "a locked player is never out"
        shuffled += orders != sorted(orders)
    assert shuffled > len(seeded) // 2, "slots mostly arrive out of slot order"


def test_the_seeded_instances_are_not_vacuous(seeded) -> None:
    counts = _counts(seeded)
    for name in ("off first choice", "tie", "lock", "exclusion", "infeasible", "floor"):
        assert counts[name] >= FLOOR, (name, counts)
    for name in ("placement tie", "exclusion bites", "repair", "no repair", "several repairs"):
        assert counts[name] >= FLOOR, (name, counts)
    # The two readings of a repair's goal disagree often enough to matter (requests file).
    assert counts["readings differ"] >= FLOOR, counts


def _counts(seeded) -> Counter:
    counts: Counter = Counter()
    for inst, truth in seeded:
        listed = {p for row in inst.levels.values() for p in row}
        counts["lock"] += bool(inst.locks)
        counts["exclusion"] += bool(inst.out & listed)
        if not truth.feasible:
            counts["infeasible"] += 1
            counts["repair" if truth.repairs else "no repair"] += 1
            counts["several repairs"] += len(truth.repairs) > 1
            literal = oracle.repairs(
                inst.slots, inst.levels, inst.shirts, inst.locks, inst.out, GOAL_FILLED
            )
            counts["readings differ"] += literal != truth.repairs
            continue
        counts["off first choice"] += truth.vector[0] < len(inst.slots)
        counts["tie"] += len(truth.tied) > 1
        counts["placement tie"] += truth.placements > 1
        counts["floor"] += inst.floored
        if inst.out:
            free = oracle.solve(inst.slots, inst.levels, inst.shirts, inst.locks)
            counts["exclusion bites"] += bool(set(free.placement.values()) & inst.out)
    return counts


# --------------------------------------------------------------------------- properties (REC 6.3)


def _raise_one(inst, truth, rng: random.Random):
    """One player in some tied XI, moved up his list on one slot where he is not first."""
    if not truth.feasible:
        return None
    options = sorted(
        (s, p, level)
        for s, row in inst.levels.items()
        for p, level in row.items()
        if level > 1 and p in oracle.possible(truth) and p not in inst.out
    )
    if not options:
        return None
    slot_id, player, level = rng.choice(options)
    return slot_id, player, rng.randint(1, level - 1)


def test_raising_a_level_never_takes_a_player_out_of_every_tied_xi(seeded) -> None:
    # REC 6.3: XIs without him keep their vector; XIs with him there gain. Checked, not assumed.
    rng = random.Random(14)
    moved = kept = 0
    for inst, truth in seeded:
        raise_ = _raise_one(inst, truth, rng)
        if raise_ is None:
            continue
        slot_id, player, level = raise_
        after = oracle.solve(
            inst.slots, oracle.raised(inst.levels, slot_id, player, level), inst.shirts,
            inst.locks, inst.out,
        )
        assert player in oracle.possible(after), inst.seed
        moved += after.vector != truth.vector
        kept += after.vector == truth.vector and player not in oracle.necessary(truth)
    assert moved >= FLOOR and kept >= FLOOR, (moved, kept)


def test_a_lock_on_every_picked_player_picks_the_same_xi(seeded) -> None:
    for inst, truth in seeded[:1000]:
        if truth.feasible:
            again = oracle.solve(inst.slots, inst.levels, inst.shirts, truth.placement, inst.out)
            assert (again.placement, again.vector) == (truth.placement, truth.vector), inst.seed


# =========================================================================== the solver


def _assign():
    if not SOLVER.exists():
        pytest.skip("galactico/match_centre/builder/assign.py is not written yet (wave L1-A)")
    from galactico.match_centre.builder import assign

    return assign


def _call(assign, inst, levels=None, locks=None, reverse=False):
    """``assign.pick`` on an oracle instance, by 6.2's signature. ``reverse`` passes the slots
    and every mapping in the opposite order, which must change nothing."""
    levels = inst.levels if levels is None else levels
    locks = inst.locks if locks is None else locks
    slots = [assign.Slot(id=s.id, order=s.order) for s in inst.slots]
    flip = (lambda items: list(reversed(list(items)))) if reverse else list
    return assign.pick(
        slots=flip(slots),
        levels={s: dict(flip(levels[s].items())) for s in flip(levels)},
        shirts=dict(flip(inst.shirts.items())),
        locks=dict(flip(locks.items())),
        out=frozenset(inst.out),
    )


def _alternative(item) -> dict[str, str]:
    if isinstance(item, Mapping):
        return dict(item)
    return dict(item.placement)


def _declaration(item, inst) -> Declaration:
    """One of the solver's declarations, read as a lock or an out by what it names: its
    ``kind``, and the slot and player ids among its fields (read at run time)."""
    kind = getattr(item, "kind", None)
    player = getattr(item, "player", None)
    slot = getattr(item, "slot", None)
    if kind == "lock" and inst.locks.get(slot) == player:
        return Declaration("lock", slot, player)
    if kind == "out" and player in inst.out and slot is None:
        return Declaration("out", None, player)
    raise AssertionError(f"not one of the reader's declarations: {item!r}")


def _repair_check(listed, truth_sets, what: str) -> str | None:
    """A declaration set the solver gives against every minimal repair the oracle lists: none
    when none exists; otherwise a minimal one (putting back any member undoes it) of the
    smallest size, which the oracle's list holds exactly."""
    if not truth_sets:
        return None if not listed else f"{what}: none exists, got {sorted(listed)}"
    if not listed:
        return f"{what}: {[sorted(t) for t in truth_sets]} exist, got none"
    if listed not in truth_sets:
        return f"{what}: {sorted(listed)} is not minimal ({[sorted(t) for t in truth_sets]})"
    if len(listed) != len(truth_sets[0]):
        return f"{what}: {sorted(listed)} is not of the smallest size {len(truth_sets[0])}"
    return None


def _conflict_check(conflict, inst, truth) -> str | None:
    """6.2's Conflict: ``slots`` (the slot ids left with no eligible player after locks and
    outs) and ``declarations`` (a minimal set whose removal "makes every slot non-empty", the
    literal words, GOAL_FILLED). The solver also gives ``freeing``, a set whose removal leaves
    an XI (GOAL_XI, the oracle's reading of the paragraph: requests R1), and ``short`` and
    ``pool``, slots that between them can take fewer players than they number. Each is checked
    against the oracle where the solver gives it."""
    empty = frozenset(conflict.slots)
    if empty != truth.empty:
        return f"empty: {sorted(empty)} != {sorted(truth.empty)}"
    literal = oracle.repairs(
        inst.slots, inst.levels, inst.shirts, inst.locks, inst.out, GOAL_FILLED
    )
    named = frozenset(_declaration(d, inst) for d in conflict.declarations)
    if len(named) != len(conflict.declarations):
        return f"declarations: repeated in {conflict.declarations!r}"
    reason = _repair_check(named, literal, "declarations")
    if reason:
        return reason
    # Root step L1 added ``freeing``, ``short`` and ``pool`` to 6.2's contract (ROOT-DECISIONS,
    # "Wave L1 root step"), so they are required here, no longer checked only where present.
    freeing = frozenset(_declaration(d, inst) for d in conflict.freeing)
    reason = _repair_check(freeing, truth.repairs, "freeing")
    if reason:
        return reason
    short, pool = frozenset(conflict.short), frozenset(conflict.pool)
    if not short or not oracle.starved(inst.slots, inst.levels, inst.locks, inst.out, short):
        return f"short: {sorted(short)} can take {len(pool)} players, not fewer than they number"
    if pool != oracle.pool_of(inst.slots, inst.levels, inst.locks, inst.out, short):
        return f"pool: {sorted(pool)} is not every candidate of {sorted(short)}"
    if any(
        oracle.starved(inst.slots, inst.levels, inst.locks, inst.out, frozenset(fewer))
        for size in range(1, len(short))
        for fewer in itertools.combinations(sorted(short), size)
    ):
        return f"short: {sorted(short)} holds a smaller set of slots that is short too"
    return None


def _disagreement(assign, inst, truth, result) -> str | None:
    """Why ``result`` is not the oracle's answer, or ``None``."""
    if truth.feasible:
        if not isinstance(result, assign.Pick):
            return f"kind: expected a Pick, got {result!r}"
        if dict(result.placement) != truth.placement:
            return f"placement: {dict(result.placement)} != {truth.placement}"
        if tuple(result.vector) != truth.vector:
            return f"vector: {tuple(result.vector)} != {truth.vector}"
        return None
    if not isinstance(result, assign.Conflict):
        return f"kind: expected a Conflict, got {result!r}"
    return _conflict_check(result, inst, truth)


def _report(failures: list[tuple[int, str]]) -> str:
    kinds = Counter(reason.split(":")[0] for _, reason in failures)
    shown = "\n".join(f"seed {seed}: {reason}" for seed, reason in failures[:8])
    return f"{len(failures)} disagreements {dict(kinds)}\n{shown}"


def test_the_solver_equals_the_oracle_on_every_seeded_instance(seeded) -> None:
    assign = _assign()
    failures = []
    for inst, truth in seeded:
        try:
            result = _call(assign, inst)
        except Exception as error:  # noqa: BLE001 - a raise is a disagreement to report
            failures.append((inst.seed, f"raised: {error!r}"))
            continue
        reason = _disagreement(assign, inst, truth, result)
        if reason:
            failures.append((inst.seed, reason))
    assert not failures, _report(failures)
    # The comparison was made on every kind of instance PLAN's L1-B block names.
    counts = _counts(seeded)
    for name in ("off first choice", "tie", "lock", "exclusion", "infeasible", "floor"):
        assert counts[name] >= FLOOR, (name, counts)


def test_the_solver_ignores_the_order_its_inputs_arrive_in(seeded) -> None:
    assign = _assign()
    failures = []
    for inst, truth in seeded[:1500]:
        result = _call(assign, inst, reverse=True)
        reason = _disagreement(assign, inst, truth, result)
        if reason:
            failures.append((inst.seed, reason))
    assert not failures, _report(failures)


def test_the_solver_gives_as_many_distinct_tied_alternatives_as_exist_up_to_k(seeded) -> None:
    assign = _assign()
    failures = []
    shown = 0
    for inst, truth in seeded:
        if not truth.feasible:
            continue
        result = _call(assign, inst)
        for k in (3, 1):
            alternatives = [_alternative(a) for a in result.alternatives(k=k)]
            expected = min(k, len(truth.tied) - 1)
            groups = [frozenset(truth.placement.values())]
            for alt in alternatives:
                if alt not in truth.optimal:  # obeys the declarations and is level on step 1
                    failures.append((inst.seed, f"alternatives: {alt} is not level on step 1"))
                elif frozenset(alt.values()) in groups:
                    failures.append((inst.seed, f"alternatives: {alt} repeats a set of players"))
                groups.append(frozenset(alt.values()))
            if len(alternatives) != expected:
                got = len(alternatives)
                failures.append((inst.seed, f"alternatives: k={k} gave {got}, {expected} exist"))
            shown += k == 3 and expected > 1
    assert not failures, _report(failures)
    assert shown >= FLOOR, shown


def test_the_solver_keeps_its_pick_when_every_picked_player_is_locked(seeded) -> None:
    assign = _assign()
    failures = []
    for inst, truth in seeded:
        if truth.feasible:
            result = _call(assign, inst, locks=truth.placement)
            reason = _disagreement(assign, inst, truth, result)
            if reason:
                failures.append((inst.seed, reason))
    assert not failures, _report(failures)


def test_raising_a_level_keeps_him_in_some_tied_xi_through_the_solver(seeded) -> None:
    # The solver equals the oracle on the raised problem, and the solver itself shows him in a
    # tied XI: locked in some slot of his, it reaches the unlocked pick's vector.
    assign = _assign()
    rng = random.Random(14)
    failures = []
    probed = 0
    for inst, truth in seeded:
        raise_ = _raise_one(inst, truth, rng)
        if raise_ is None:
            continue
        slot_id, player, level = raise_
        levels = oracle.raised(inst.levels, slot_id, player, level)
        after = oracle.solve(inst.slots, levels, inst.shirts, inst.locks, inst.out)
        result = _call(assign, inst, levels=levels)
        reason = _disagreement(assign, inst._replace(levels=levels), after, result)
        if reason:
            failures.append((inst.seed, f"after raising, {reason}"))
            continue
        if player in inst.locks.values():
            continue
        probed += 1
        reached = False
        for s, row in levels.items():
            if player in row and s not in inst.locks:
                held = _call(assign, inst, levels=levels, locks={**inst.locks, s: player})
                reached = reached or (
                    isinstance(held, assign.Pick) and tuple(held.vector) == tuple(result.vector)
                )
        if not reached:
            failures.append((inst.seed, f"tied: {player} raised on {slot_id} is in no tied XI"))
    assert not failures, _report(failures)
    assert probed >= FLOOR, probed


def test_the_solvers_membership_is_the_oracles_necessary_and_possible_players(seeded) -> None:
    # Root step L1 (REC 3.4): ``Pick.membership()`` against the oracle's full list of tied XIs,
    # on every feasible seeded instance: "in every XI that ties" is ``necessary`` and "in some"
    # is ``possible`` less it. L3-B's ``/ties`` serves these two lists.
    assign = _assign()
    failures = []
    checked = some = 0
    for inst, truth in seeded:
        if not truth.feasible:
            continue
        found = _call(assign, inst).membership()
        every, others = set(found.every), set(found.some)
        if every != set(oracle.necessary(truth)) or every | others != set(oracle.possible(truth)):
            failures.append((inst.seed, f"membership: {sorted(every)} and {sorted(others)}"))
        elif every & others:
            failures.append((inst.seed, f"membership: {sorted(every & others)} in both"))
        checked += 1
        some += bool(others)
    assert not failures, _report(failures)
    assert checked >= 1000 and some >= FLOOR, (checked, some)


# --------------------------------------------------------------------------- listed position
#
# Phase W decision D02 (builder W1-A). The oracle's ``listed_class`` is written from the
# decision's text and REC 2.3's; these tests check it on cases worked out by hand, then hold
# ``criteria.position_class`` to it under both readings, and ``assign.lists`` and
# ``assign.pick`` to the oracle's lists and XI built from its classes.

_MID_C = oracle.Meaning("MF", "C", "central", ())
_MID_A = oracle.Meaning("MF", "C", "advanced", (("W", ("LAM", "RAM")),))
_WINGER = oracle.Meaning("W", None, None, ())
_LEFT_WINGER = oracle.Meaning("W", "L", None, ())
_FORWARD = oracle.Meaning("ST", None, None, (("W", None),))
_RIGHT_BACK = oracle.Meaning("FB", "R", None, ())


@pytest.mark.parametrize(("meanings", "group", "slot", "first", "any_"), [
    # "Midfielder" at left central midfield: the family, the depth, a central side: A both.
    ((_MID_C,), "MF", "LCM", "A", "A"),
    # "Attacking midfielder, Central midfielder": the first is another depth (B registered);
    # the second fits exactly, and the product reads it (A).
    ((_MID_A, _MID_C), "MF", "LCM", "B", "A"),
    # "Forward, Left winger" at left wing: the first is a second home only (B registered);
    # the second fits (A product). At right wing the side contradicts: B under both.
    ((_FORWARD, _LEFT_WINGER), "FW", "LW", "B", "A"),
    ((_FORWARD, _LEFT_WINGER), "FW", "RW", "B", "B"),
    # "Winger" names no side, so it never contradicts: A at either wing.
    ((_WINGER,), "FW", "RW", "A", "A"),
    # An unknown first string, then "Central midfielder": B registered (a later one), A product.
    ((None, _MID_C), "MF", "RCM", "B", "A"),
    # "Attacking midfielder" at left attacking midfield (a wide slot): a second home, B both.
    ((_MID_A,), "MF", "LAM", "B", "B"),
    # "Right-back" at left-back: the family on the other side, B both.
    ((_RIGHT_BACK,), "DF", "LB", "B", "B"),
    # Nothing listed in the family, his group the slot's: C; another group: not on the list.
    ((_RIGHT_BACK,), "MF", "LCM", "C", "C"),
    ((_RIGHT_BACK,), "DF", "LCM", None, None),
])
def test_the_oracle_reads_each_case_as_the_decision_words_it(meanings, group, slot, first,
                                                            any_) -> None:
    assert oracle.listed_class(meanings, group, slot, oracle.READ_FIRST) == first
    assert oracle.listed_class(meanings, group, slot, oracle.READ_ANY) == any_


def test_other_lines_put_an_outfield_player_anywhere_outfield_and_no_one_else() -> None:
    # Hand-worked: a right-back at striker is D with other lines allowed, never in goal; a
    # goalkeeper never leaves it; a player with no group and nothing known is not D.
    assert oracle.listed_class((_RIGHT_BACK,), "DF", "ST", oracle.READ_ANY, True) == "D"
    assert oracle.listed_class((_RIGHT_BACK,), "DF", "GK", oracle.READ_ANY, True) is None
    keeper = oracle.Meaning("GK", "C", None, ())
    assert oracle.listed_class((keeper,), "GK", "CB", oracle.READ_ANY, True) is None
    assert oracle.listed_class((keeper,), None, "CB", oracle.READ_FIRST, True) is None
    assert oracle.listed_class((None,), None, "CB", oracle.READ_ANY, True) is None
    assert oracle.listed_class((_RIGHT_BACK,), None, "ST", oracle.READ_FIRST, True) == "D"


def _criteria():
    if not SOLVER.exists():
        pytest.skip("galactico/match_centre/builder/criteria.py is not written yet")
    from galactico.match_centre.builder import criteria

    return criteria


def _meaning(criteria, text: str):
    """A position string's meaning from the declared vocabulary (configuration), handed to
    the oracle in its own form; ``None`` for a string the vocabulary does not know."""
    found = criteria.listed(text)
    if found is None:
        return None
    homes = tuple((family, None if slots is None else tuple(sorted(slots)))
                  for family, slots in found.also)
    return oracle.Meaning(found.family, found.side, found.depth, homes)


def _strings(criteria) -> list[str]:
    """One string for each distinct meaning in the vocabulary, plus one it does not know."""
    by_meaning: dict = {}
    for words in criteria._TABLE:
        for word in words[0]:
            by_meaning.setdefault(_meaning(criteria, word), word)
    return [*by_meaning.values(), "Utility player"]


def test_the_oracles_slot_table_is_the_builders() -> None:
    criteria = _criteria()
    assert set(oracle.PLACES) == set(criteria.PLACES)
    for slot_id, place in criteria.PLACES.items():
        mine = oracle.PLACES[slot_id]
        assert (mine.family, mine.side, mine.depth, mine.group) == (
            place.family, place.side, place.depth, place.group), slot_id


def test_every_listed_class_equals_the_oracles_under_both_readings() -> None:
    criteria = _criteria()
    assert (criteria.REGISTERED_READING, criteria.PRODUCT_READING) == (
        oracle.READ_FIRST, oracle.READ_ANY)
    strings = _strings(criteria)
    lists = [()] + [(s,) for s in strings] + list(itertools.permutations(strings, 2))
    rng = random.Random(14)
    lists += [tuple(rng.sample(strings, 3)) for _ in range(400)]
    failures = []
    parted = Counter()
    for positions in lists:
        meanings = tuple(_meaning(criteria, text) for text in positions)
        for slot_id in criteria.PLACES:
            for group in ("GK", "DF", "MF", "FW", None):
                for allow in criteria.ALLOW:
                    found = {}
                    for reading in criteria.READINGS:
                        mine = criteria.position_class(positions, group, slot_id, allow, reading)
                        truth = oracle.listed_class(meanings, group, slot_id, reading,
                                                    allow == "line")
                        if mine != truth:
                            failures.append((positions, group, slot_id, allow, reading, mine,
                                             truth))
                        found[reading] = truth
                    if found["first"] != found["any"]:
                        parted[(found["first"], found["any"])] += 1
    assert not failures, failures[:8]
    # Not vacuous: the readings part on many lists, and only ever by B becoming A.
    assert set(parted) == {("B", "A")} and parted[("B", "A")] >= 1000, parted


def _drawn_squad(criteria, rng: random.Random, n_players: int):
    strings = _strings(criteria)
    squad = {}
    for k in range(n_players):
        group = rng.choice(("GK", "DF", "MF", "MF", "FW", "FW", None))
        positions = tuple(rng.sample(strings, rng.randint(0, 3)))
        values = {"apps": None if rng.random() < 0.1 else rng.randint(0, 6),
                  "last@6": None if rng.random() < 0.1 else rng.randint(0, 3),
                  "named@6": None if rng.random() < 0.1 else rng.randint(0, 3)}
        squad[f"p{k:02d}"] = (group, positions, values)
    return squad


def _oracle_levels(criteria, squad, tokens, slot_id, allow, reading):
    """A slot's list from the oracle's classes, each token one criterion of REC 3.1: listed
    position as its class (A first), a floor as a yes or no (yes first, a missing value
    last), a count in its direction."""
    rows, columns = {}, []
    for token in tokens:
        if token.id == "pos":
            columns.append(Criterion(FEWER, None))
        elif token.floor is not None:
            columns.append(Criterion(MORE, None))
        else:
            columns.append(Criterion(FEWER if token.direction == "fewer" else MORE, None))
    for pid, (group, positions, values) in squad.items():
        meanings = tuple(_meaning(criteria, text) for text in positions)
        cls = oracle.listed_class(meanings, group, slot_id, reading, allow == "line")
        if cls is None:
            continue
        row = []
        for token in tokens:
            if token.id == "pos":
                row.append("ABCD".index(cls))
                continue
            value = values.get(token.key)
            if token.floor is not None:
                row.append(None if value is None else int(value >= token.floor))
            else:
                row.append(value)
        rows[pid] = tuple(row)
    return oracle.list_levels(rows, columns) if rows else {}


def test_lists_and_picks_equal_the_oracles_under_both_readings() -> None:
    criteria = _criteria()
    assign = _assign()
    lists = {
        "season": criteria.offered("season").lists["MF"],
        "recent": criteria.offered("recent").lists["MF"],
        "registered": criteria.PRESETS["season"].lists["MF"],
    }
    pool = ("GK", "LB", "LCB", "RCB", "RB", "DM", "LCM", "RCM", "AM", "LW", "ST", "RW", "LAM",
            "LWB")
    failures = []
    counts = Counter()
    for seed in range(600):
        rng = random.Random(seed)
        squad = _drawn_squad(criteria, rng, rng.randint(4, 7))
        facts = {pid: assign.Facts(group, positions, values)
                 for pid, (group, positions, values) in squad.items()}
        shirts = dict(zip(squad, rng.sample(range(1, 40), len(squad)), strict=True))
        chosen = rng.sample(pool, rng.randint(2, 4))
        slots = [assign.Slot(slot_id, order) for order, slot_id in enumerate(chosen)]
        name = rng.choice(sorted(lists))
        tokens = lists[name]
        allow = rng.choice(criteria.ALLOW)
        picked = {}
        for reading in criteria.READINGS:
            mine = {s.id: assign.lists(facts, tokens, s.id, allow, reading=reading)
                    for s in slots}
            truth = {s.id: _oracle_levels(criteria, squad, tokens, s.id, allow, reading)
                     for s in slots}
            if mine != truth:
                failures.append((seed, reading, "levels", mine, truth))
                continue
            by_levels = assign.levels_for(facts, {f: tokens for f in criteria.FAMILIES},
                                          slots, allow, reading=reading)
            if by_levels != mine:
                failures.append((seed, reading, "levels_for", by_levels, mine))
            expected = oracle.solve([OracleSlot(s.id, s.order) for s in slots], truth, shirts,
                                    {}, frozenset(), GOAL_XI)
            result = assign.pick(slots, mine, shirts)
            if expected.feasible:
                if not isinstance(result, assign.Pick) or (
                        dict(result.placement), tuple(result.vector)) != (
                        expected.placement, expected.vector):
                    failures.append((seed, reading, "pick", result, expected.placement))
                picked[reading] = expected.placement
            elif not isinstance(result, assign.Conflict):
                failures.append((seed, reading, "conflict", result))
        if len(picked) == 2:
            counts["feasible"] += 1
            counts["picks part"] += picked["first"] != picked["any"]
        counts[f"preset {name}"] += 1
    assert not failures, failures[:4]
    # Not vacuous: most instances have an XI, and on many the two readings pick differently.
    assert counts["feasible"] >= 300 and counts["picks part"] >= 50, counts
    assert all(counts[f"preset {name}"] >= 150 for name in lists), counts
