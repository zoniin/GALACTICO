"""The lineup builder's lists and exact assignment (``builder/assign.py``, PLAN L1-A, 6.2;
REC 3.1 to 3.4, 6.3, 10.4 and 10.6).

Each test targets one way a pick could mislead:

- an XI that is not the first in PLAN 6.2's declared order (levels, then shirts, then
  placement), checked against an exhaustive search written here and on hand-worked cases;
- a result that depends on the order the input was written in, an unavailable player picked, a
  lock not honoured, or a pick that moves when its own eleven are locked;
- raising a player in a list taking him out of every XI level with the pick (REC 6.3);
- a conflict that names more declarations than it needs, or that names none where a few
  would do (minimality is checked by removing each member, and the size by search);
- a list that is not lexicographic, reads a missing value as 0 (R8), removes a player below a
  floor, or breaks a tie the criteria leave standing (R1: ties stay ties);
- a reply-shaped result holding a float, a banned key or a refused word (R1a, B5, R3);
- a pick at full size slower than 250 ms.

Every player is invented; nothing here reads a recorded reply. The independent oracle
(``tests/builder_oracle.py``, L1-B) checks the same contract on its own.
"""

from __future__ import annotations

import itertools
import random
import time
from dataclasses import asdict, fields, is_dataclass

import pytest

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre import studio
from galactico.match_centre.builder import assign as a
from galactico.match_centre.builder import criteria as c


def slots_of(*ids: str) -> list[a.Slot]:
    return [a.Slot(sid, n) for n, sid in enumerate(ids)]


def placed(result) -> dict[str, str]:
    assert isinstance(result, a.Pick), result
    return dict(result.placement)


# --- An exhaustive search, written from PLAN 6.2's words -----------------------------------

def every_xi(slots, levels, shirts, locks, out):
    """Every XI the rules allow, each with its PLAN 6.2 key (bigger first)."""
    ordered = [s.id for s in sorted(slots, key=lambda s: s.order)]
    players = sorted({p for given in levels.values() for p in given})
    depth = max((n for given in levels.values() for n in given.values()), default=0)
    found = []
    for team in itertools.permutations([p for p in players if p not in out], len(ordered)):
        xi = dict(zip(ordered, team, strict=True))
        if any(xi[s] != p for s, p in locks.items()):
            continue
        if any(p in locks.values() and locks.get(s) != p for s, p in xi.items()):
            continue
        if any(xi[s] not in levels.get(s, {}) for s in ordered):
            continue
        vector = tuple(sum(1 for s in ordered if levels[s][xi[s]] == j)
                       for j in range(1, depth + 1))
        held = tuple(sorted(shirts[p] for p in team))
        key = (vector, tuple(-n for n in held), tuple(-shirts[xi[s]] for s in ordered))
        found.append((key, xi))
    return found


def searched(slots, levels, shirts, locks=None, out=frozenset()):
    """(placement, vector, the next three tied sets' placements, the tied sets) or None."""
    found = every_xi(slots, levels, shirts, locks or {}, out)
    if not found:
        return None
    key, xi = max(found, key=lambda item: item[0])
    tied: dict[frozenset, tuple] = {}
    for other_key, other in found:
        if other_key[0] == key[0]:
            members = frozenset(other.values())
            if members not in tied or other_key > tied[members][0]:
                tied[members] = (other_key, other)
    following = sorted(tied.values(), key=lambda item: item[0], reverse=True)[1:4]
    return xi, key[0], [other for _, other in following], list(tied)


def instance(rng: random.Random, most_slots: int = 4, most_players: int = 7):
    count = rng.randint(1, most_slots)
    slots = [a.Slot(f"s{k}", rng.randint(0, 50) * 10 + k) for k in range(count)]
    players = [f"p{k}" for k in range(rng.randint(count, most_players))]
    shirts = dict(zip(players, rng.sample(range(1, 40), len(players)), strict=True))
    levels = {}
    for slot in slots:
        deepest = rng.randint(1, 4)
        levels[slot.id] = {p: rng.randint(1, deepest) for p in players if rng.random() < 0.6}
    locks = {}
    if rng.random() < 0.3:
        sid = rng.choice(slots).id
        if levels[sid]:
            locks[sid] = rng.choice(sorted(levels[sid]))
    out = frozenset(p for p in players if rng.random() < 0.15 and p not in locks.values())
    return slots, levels, shirts, locks, out


# --- Hand-worked cases --------------------------------------------------------------------

def test_more_positions_with_their_first_choice_then_their_second_comes_first():
    """Giving a to X first would leave Y its third choice; the assignment gives Y its first
    and X its second, (1, 1, 0) ahead of (1, 0, 1)."""
    levels = {"X": {"a": 1, "b": 2}, "Y": {"a": 1, "c": 3}}
    result = a.pick(slots_of("X", "Y"), levels, {"a": 1, "b": 2, "c": 3})
    assert placed(result) == {"X": "b", "Y": "a"}
    assert result.vector == (1, 1, 0)


def test_among_xis_level_on_levels_the_lower_shirt_numbers_are_held():
    levels = {s: {"a": 1, "b": 1, "c": 1} for s in ("X", "Y")}
    shirts = {"a": 7, "b": 3, "c": 5}
    result = a.pick(slots_of("X", "Y"), levels, shirts)
    assert placed(result) == {"X": "b", "Y": "c"}       # holds 3 and 5
    # The next sets level with it, in the same order: {3, 7} then {5, 7}.
    assert [alt.placement for alt in result.alternatives()] == [
        {"X": "b", "Y": "a"}, {"X": "c", "Y": "a"}]
    assert result.alternatives(1) == result.alternatives()[:1]
    assert result.alternatives(0) == ()
    assert result.membership() == a.Membership(every=(), some=("b", "c", "a"))


def test_the_same_eleven_take_the_slots_from_the_back_left_to_right():
    """Two centre-backs level on every criterion: the lower shirt number takes the left-hand
    place (REC 5.2), whatever order the slots are written in."""
    levels = {"LCB": {"m": 1, "n": 1}, "RCB": {"m": 1, "n": 1}}
    shirts = {"m": 22, "n": 4}
    for written in ([a.Slot("LCB", 1), a.Slot("RCB", 2)], [a.Slot("RCB", 2), a.Slot("LCB", 1)]):
        assert placed(a.pick(written, levels, shirts)) == {"LCB": "n", "RCB": "m"}
    assert placed(a.pick([a.Slot("LCB", 2), a.Slot("RCB", 1)], levels, shirts)) == {
        "RCB": "n", "LCB": "m"}


def test_the_placement_keeps_every_slot_at_its_level_before_it_follows_shirts():
    levels = {"X": {"a": 2, "b": 1}, "Y": {"a": 1, "b": 1}}
    result = a.pick(slots_of("X", "Y"), levels, {"a": 1, "b": 2})
    assert placed(result) == {"X": "b", "Y": "a"} and result.vector == (2, 0)


def test_the_vector_runs_to_the_deepest_level_given():
    levels = {"X": {"a": 1, "b": 5}}
    result = a.pick(slots_of("X"), levels, {"a": 1, "b": 2})
    assert result.vector == (1, 0, 0, 0, 0)
    assert a.pick([], {}, {}).vector == ()


def test_the_xi_comes_back_in_slot_order():
    levels = {"Y": {"a": 1}, "X": {"b": 1}}
    result = a.pick([a.Slot("Y", 5), a.Slot("X", 1)], levels, {"a": 1, "b": 2})
    assert list(result.placement) == ["X", "Y"]


# --- Against the exhaustive search --------------------------------------------------------

def test_the_pick_equals_an_exhaustive_search_on_seeded_instances():
    rng = random.Random(20261129)
    counts = dict.fromkeys(("checked", "off first choice", "tie", "lock", "exclusion bites",
                            "infeasible", "placement tie"), 0)
    for _ in range(1500):
        slots, levels, shirts, locks, out = instance(rng)
        result = a.pick(slots, levels, shirts, locks, out)
        truth = searched(slots, levels, shirts, locks, out)
        counts["checked"] += 1
        if truth is None:
            assert isinstance(result, a.Conflict)
            counts["infeasible"] += 1
            continue
        xi, vector, following, tied = truth
        assert (placed(result), result.vector) == (xi, vector)
        assert [alt.placement for alt in result.alternatives(3)] == following
        every = frozenset.intersection(*tied)
        membership = result.membership()
        assert set(membership.every) == every
        assert set(membership.some) == frozenset.union(*tied) - every
        counts["off first choice"] += vector[0] < len(slots)
        counts["tie"] += len(tied) > 1
        counts["lock"] += bool(locks)
        free = searched(slots, levels, shirts, locks)
        counts["exclusion bites"] += bool(free and set(free[0].values()) & out)
        same = [k for k, other in every_xi(slots, levels, shirts, locks, out)
                if k[:2] == (vector, tuple(-shirts[p] for p in sorted(xi.values(),
                                                                         key=shirts.get)))]
        counts["placement tie"] += len(same) > 1
    for what, at_least in (("off first choice", 300), ("tie", 200), ("lock", 200),
                           ("exclusion bites", 50), ("infeasible", 100),
                           ("placement tie", 50)):
        assert counts[what] >= at_least, (what, counts)


def test_a_floor_moves_players_through_the_levels_the_solver_reads():
    """A floor reaches the solver only through the levels; check it changes a pick here."""
    facts = {
        "g1": a.Facts("GK", ("Goalkeeper",), {"apps": 12, "last@6": 1}),
        "g2": a.Facts("GK", ("Goalkeeper",), {"apps": 9, "last@6": 4}),
    }
    shirts = {"g1": 1, "g2": 13}
    slots = slots_of("GK")
    plain = a.levels_for(facts, {"GK": c.PRESETS["season"].lists["GK"]}, slots)
    floored = a.levels_for(facts, {"GK": c.normalise("GK:pos,last~3,apps").lists["GK"]}, slots)
    assert placed(a.pick(slots, plain, shirts)) == {"GK": "g1"}
    assert placed(a.pick(slots, floored, shirts)) == {"GK": "g2"}


# --- Properties (REC 6.3, 10.6) -----------------------------------------------------------

def test_the_pick_does_not_depend_on_the_order_the_input_is_written_in():
    rng = random.Random(7)
    for _ in range(300):
        slots, levels, shirts, locks, out = instance(rng, 5, 8)
        first = a.pick(slots, levels, shirts, locks, out)
        names = {p: f"q{rng.randrange(10**6)}-{p}" for p in shirts}
        shuffled = list(slots)
        rng.shuffle(shuffled)

        def mix(mapping):
            items = list(mapping.items())
            rng.shuffle(items)
            return dict(items)

        again = a.pick(shuffled,
                       mix({s: mix({names[p]: n for p, n in given.items()})
                            for s, given in levels.items()}),
                       mix({names[p]: n for p, n in shirts.items()}),
                       mix({s: names[p] for s, p in locks.items()}),
                       frozenset(names[p] for p in out))
        back = {v: k for k, v in names.items()}
        if isinstance(first, a.Conflict):
            assert isinstance(again, a.Conflict) and again.slots == first.slots
            continue
        assert {s: back[p] for s, p in again.placement.items()} == first.placement
        assert again.vector == first.vector
        assert [{s: back[p] for s, p in x.placement.items()} for x in again.alternatives()] == [
            x.placement for x in first.alternatives()]


def test_locks_hold_unavailable_players_stay_out_and_locking_the_pick_returns_it():
    rng = random.Random(11)
    locked_seen = 0
    for _ in range(600):
        slots, levels, shirts, locks, out = instance(rng, 5, 8)
        result = a.pick(slots, levels, shirts, locks, out)
        if isinstance(result, a.Conflict):
            continue
        assert all(result.placement[s] == p for s, p in locks.items())
        assert not set(result.placement.values()) & out
        locked_seen += bool(locks)
        again = a.pick(slots, levels, shirts, dict(result.placement), out)
        assert (again.placement, again.vector) == (result.placement, result.vector)
        assert again.alternatives() == ()
        assert set(again.membership().every) == set(result.placement.values())
    assert locked_seen >= 80


def test_raising_a_player_in_one_list_never_takes_him_out_of_every_tied_xi():
    """REC 6.3: XIs without him keep their levels, XIs with him there gain."""
    rng = random.Random(13)
    raised = moved = 0
    for _ in range(800):
        slots, levels, shirts, locks, out = instance(rng, 4, 7)
        result = a.pick(slots, levels, shirts, locks, out)
        if isinstance(result, a.Conflict):
            continue
        tied = result.membership()
        for player in tied.every + tied.some:
            where = [s for s in levels if levels[s].get(player, 1) > 1]
            if not where:
                continue
            sid = rng.choice(sorted(where))
            better = {s: dict(given) for s, given in levels.items()}
            better[sid][player] -= 1
            after = a.pick(slots, better, shirts, locks, out)
            assert isinstance(after, a.Pick)
            now = after.membership()
            assert player in now.every + now.some, (slots, levels, sid, player)
            raised += 1
            moved += after.vector != result.vector
    assert raised >= 300 and moved >= 50


def kept(locks, out, removed):
    """The locks and unavailable players left once ``removed`` declarations are dropped."""
    return ({s: p for s, p in locks.items() if a.Declaration("lock", p, s) not in removed},
            frozenset(p for p in out if a.Declaration("out", p) not in removed))


def eligible_now(slots, levels, locks, out) -> dict[str, set[str]]:
    """Each slot's eligible players after the locks and the unavailable players (6.2)."""
    taken = set(locks.values())
    return {s.id: ({locks[s.id]} - set(out) if s.id in locks else
                   {p for p in levels[s.id] if p not in out and p not in taken})
            for s in slots}


def fewest(declared, works) -> int | None:
    for size in range(len(declared) + 1):
        if any(works(set(chosen)) for chosen in itertools.combinations(declared, size)):
            return size
    return None


def test_a_conflict_names_the_fewest_declarations_and_each_one_is_needed():
    rng = random.Random(17)
    checked = with_declarations = without_empty = 0
    for _ in range(3000):
        slots, levels, shirts, locks, out = instance(rng, 4, 6)
        out = frozenset(p for p in shirts if rng.random() < 0.35)
        locks = {s: p for s, p in locks.items() if rng.random() < 0.9}
        result = a.pick(slots, levels, shirts, locks, out)
        if isinstance(result, a.Pick):
            continue
        checked += 1
        declared = ([a.Declaration("lock", p, s) for s, p in locks.items()]
                    + [a.Declaration("out", p) for p in out])
        now = eligible_now(slots, levels, locks, out)
        assert result.slots == tuple(s.id for s in sorted(slots, key=lambda s: s.order)
                                     if not now[s.id])

        def every_slot_has_one(removed, slots=slots, levels=levels, locks=locks, out=out):
            return all(eligible_now(slots, levels, *kept(locks, out, removed)).values())

        def an_xi_exists(removed, slots=slots, levels=levels, shirts=shirts, locks=locks,
                         out=out):
            return bool(every_xi(slots, levels, shirts, *kept(locks, out, removed)))

        for named, works, needs_empty in ((result.declarations, every_slot_has_one, True),
                                          (result.freeing, an_xi_exists, False)):
            size = fewest(declared, works) if (result.slots or not needs_empty) else 0
            if size is None:
                assert named == ()
                continue
            assert len(named) == size and works(set(named))
            for member in named:
                assert not works(set(named) - {member})
        # The smallest set of slots with fewer eligible players between them than slots.
        def short(chosen, now=now):
            return len(set().union(*(now[sid] for sid in chosen))) < len(chosen)

        ids = [s.id for s in slots]
        assert short(result.short)
        assert result.pool == tuple(sorted(set().union(*(now[sid] for sid in result.short)),
                                           key=shirts.get))
        assert not any(short(fewer) for size in range(1, len(result.short))
                       for fewer in itertools.combinations(ids, size))
        with_declarations += bool(result.declarations)
        without_empty += not result.slots
    assert checked >= 500 and with_declarations >= 200 and without_empty >= 50


def test_a_conflict_with_disjoint_lists_is_found_at_once():
    """Eleven slots, each with three eligible players of its own, all unavailable: eleven
    declarations are needed, and finding them takes no search through the 3^11 ways."""
    slots = [a.Slot(f"s{k}", k) for k in range(11)]
    levels = {f"s{k}": {f"p{3 * k + j}": 1 for j in range(3)} for k in range(11)}
    shirts = {f"p{n}": n + 1 for n in range(33)}
    started = time.perf_counter()
    result = a.pick(slots, levels, shirts, {}, frozenset(shirts))
    assert time.perf_counter() - started < 1.0
    assert len(result.slots) == len(result.declarations) == len(result.freeing) == 11
    assert len(result.short) == 1 and result.pool == ()


def overlapping_conflict(seed: int):
    """A full-size conflict built to be hard for a search: thirty players, each slot open to
    twelve of them, every player unavailable and most slots locked (root step L1 found one
    such link that took 24 s before the set cover)."""
    rng = random.Random(seed)
    slots = a.formation_slots("4-3-3")
    players = [f"p{n}" for n in range(30)]
    shirts = {p: n + 1 for n, p in enumerate(players)}
    levels = {s.id: {p: rng.randint(1, 8) for p in rng.sample(players, 12)} for s in slots}
    locks: dict[str, str] = {}
    for s in rng.sample(slots, rng.randint(6, 11)):
        free = [p for p in sorted(levels[s.id]) if p not in locks.values()]
        if free:
            locks[s.id] = rng.choice(free)
    return slots, levels, shirts, locks, frozenset(players)


def test_an_overlapping_full_size_conflict_is_found_at_once_and_each_member_is_needed():
    slowest = 0.0
    for seed in range(40):
        slots, levels, shirts, locks, out = overlapping_conflict(seed)
        started = time.perf_counter()
        result = a.pick(slots, levels, shirts, locks, out)
        slowest = max(slowest, time.perf_counter() - started)
        assert isinstance(result, a.Conflict) and len(result.slots) == 11

        def now(removed, slots=slots, levels=levels, locks=locks, out=out):
            return eligible_now(slots, levels, *kept(locks, out, removed))

        named = set(result.declarations)
        assert named and all(now(named).values())
        assert not any(all(now(named - {d}).values()) for d in named)
        freeing = set(result.freeing)
        assert every_xi_exists(slots, levels, *kept(locks, out, freeing))
        assert not any(every_xi_exists(slots, levels, *kept(locks, out, freeing - {d}))
                       for d in freeing)
    assert slowest < 0.25, slowest


def every_xi_exists(slots, levels, locks, out) -> bool:
    """Whether some XI fills every slot (a plain augmenting-path matching, for the test)."""
    holder: dict[str, str] = {}
    now = eligible_now(slots, levels, locks, out)

    def place(sid, seen):
        for p in sorted(now[sid]):
            if p not in seen:
                seen.add(p)
                if p not in holder or place(holder[p], seen):
                    holder[p] = sid
                    return True
        return False

    return all(place(s.id, set()) for s in slots)


def test_among_as_few_repairs_locks_are_kept_then_the_lower_shirt_is_named():
    slots = slots_of("LB", "RB")
    levels = {"LB": {"a": 1, "b": 1, "c": 1}, "RB": {"a": 1, "b": 1, "c": 1}}
    shirts = {"a": 3, "b": 12, "c": 20}
    # a locked at LB and unavailable, b and c unavailable: RB is empty. Making b or c
    # available, or a, mends it in one; the lowest shirt among them is named.
    result = a.pick(slots, levels, shirts, {"LB": "a"}, frozenset({"a", "b", "c"}))
    assert result.slots == ("LB", "RB")
    # LB needs a back (one), RB one more of b or c: two, the lock kept, b before c.
    assert result.declarations == (a.Declaration("out", "a"), a.Declaration("out", "b"))
    assert result.freeing == (a.Declaration("out", "a"), a.Declaration("out", "b"))
    # p is locked at S1 and q, the only other S2 player, unavailable: S2 is empty. Unlocking
    # p (r takes S1) or making q available each mend it alone; the lock is kept, although a
    # lock comes before every unavailable player in declared order.
    slots = slots_of("S1", "S2")
    levels = {"S1": {"p": 1, "r": 1}, "S2": {"p": 1, "q": 1}}
    result = a.pick(slots, levels, {"p": 4, "q": 30, "r": 8}, {"S1": "p"}, frozenset({"q"}))
    assert result.slots == ("S2",)
    assert result.declarations == result.freeing == (a.Declaration("out", "q"),)


def test_a_conflict_with_no_empty_slot_names_the_slots_that_are_short():
    """Four defenders' slots, three defenders available: no slot is empty, the four slots
    share three players, and making one more available is the repair."""
    slots = slots_of("LB", "LCB", "RCB", "RB")
    defenders = ["d1", "d2", "d3", "d4", "d5"]
    levels = {s.id: dict.fromkeys(defenders, 1) for s in slots}
    shirts = {p: n for n, p in enumerate(defenders, start=2)}
    result = a.pick(slots, levels, shirts, {}, frozenset({"d1", "d2"}))
    assert isinstance(result, a.Conflict)
    assert result.slots == () and result.declarations == ()
    assert result.short == ("LB", "LCB", "RCB", "RB") and result.pool == ("d3", "d4", "d5")
    assert result.freeing == (a.Declaration("out", "d1"),)


def test_a_locked_unavailable_player_empties_his_slot():
    slots = slots_of("GK")
    result = a.pick(slots, {"GK": {"g1": 1, "g2": 2}}, {"g1": 1, "g2": 13}, {"GK": "g1"},
                    frozenset({"g1"}))
    assert result.slots == ("GK",)
    assert result.declarations in ((a.Declaration("out", "g1"),),
                                   (a.Declaration("lock", "g1", "GK"),))
    assert result.declarations == (a.Declaration("out", "g1"),)     # keeping the lock


# --- Malformed calls ----------------------------------------------------------------------

@pytest.mark.parametrize(("call", "words"), [
    (dict(slots=[a.Slot("X", 1), a.Slot("X", 2)], levels={}, shirts={}), "own id"),
    (dict(slots=[a.Slot("X", 1), a.Slot("Y", 1)], levels={}, shirts={}), "own order"),
    (dict(slots=slots_of("X"), levels={"Z": {"a": 1}}, shirts={"a": 1}), "not in the formation"),
    (dict(slots=slots_of("X"), levels={"X": {"a": 0}}, shirts={"a": 1}), ">= 1"),
    (dict(slots=slots_of("X"), levels={"X": {"a": True}}, shirts={"a": 1}), ">= 1"),
    (dict(slots=slots_of("X"), levels={"X": {"a": 1}}, shirts={}), "no shirt"),
    (dict(slots=slots_of("X"), levels={"X": {"a": 1, "b": 1}}, shirts={"a": 4, "b": 4}),
     "unique"),
    (dict(slots=slots_of("X"), levels={"X": {"a": 1}}, shirts={"a": 1}, locks={"Y": "a"}),
     "not a slot"),
    (dict(slots=slots_of("X", "Y"), levels={"X": {"a": 1}, "Y": {"b": 1}},
          shirts={"a": 1, "b": 2}, locks={"Y": "a"}), "not eligible"),
    (dict(slots=slots_of("X", "Y"), levels={"X": {"a": 1}, "Y": {"a": 1}},
          shirts={"a": 1}, locks={"X": "a", "Y": "a"}), "two slots"),
])
def test_a_malformed_call_raises(call, words):
    with pytest.raises(ValueError, match=words.replace(">", ".")):
        a.pick(**call)


# --- Lists (REC 3.1, 10.4) ----------------------------------------------------------------

def mids(**values) -> dict[str, a.Facts]:
    return {pid: a.Facts("MF", ("Central midfielder",), facts) for pid, facts in values.items()}


def tokens(text: str) -> tuple[c.Token, ...]:
    return c.normalise(f"MF:{text}").lists["MF"]


def test_a_list_compares_on_the_first_criterion_then_the_next_where_level():
    facts = mids(m1={"apps": 10, "last@6": 2}, m2={"apps": 10, "last@6": 5},
                 m3={"apps": 12, "last@6": 0}, m4={"apps": 8, "last@6": 6})
    assert a.lists(facts, tokens("apps,last"), "LCM") == {"m1": 3, "m2": 2, "m3": 1, "m4": 4}
    assert a.lists(facts, tokens("last,apps"), "LCM") == {"m1": 3, "m2": 2, "m3": 4, "m4": 1}


def test_directions_reverse_only_where_declared():
    facts = mids(m1={"load": 3, "yellow": 4}, m2={"load": 1, "yellow": 0})
    assert a.lists(facts, tokens("load"), "LCM") == {"m1": 1, "m2": 2}
    assert a.lists(facts, tokens("load-"), "LCM") == {"m1": 2, "m2": 1}
    assert a.lists(facts, tokens("yellow"), "LCM") == {"m1": 2, "m2": 1}   # fewer first


def test_a_missing_value_comes_last_in_either_direction_and_is_never_zero():
    facts = mids(m1={"load": 0}, m2={}, m3={"load": 2}, m4={"load": None})
    assert a.lists(facts, tokens("load"), "LCM") == {"m1": 2, "m2": 3, "m3": 1, "m4": 3}
    assert a.lists(facts, tokens("load-"), "LCM") == {"m1": 1, "m2": 3, "m3": 2, "m4": 3}


def test_a_floor_puts_players_below_it_after_and_removes_nobody():
    facts = mids(m1={"last@6": 2, "apps": 15}, m2={"last@6": 4, "apps": 9},
                 m3={"last@6": 3, "apps": 11}, m4={"apps": 20})
    found = a.lists(facts, tokens("last~3,apps"), "LCM")
    assert found == {"m3": 1, "m2": 2, "m1": 3, "m4": 4}
    assert set(found) == set(facts)


def test_levels_are_dense_and_ties_stay_ties():
    facts = mids(m1={"apps": 5}, m2={"apps": 5}, m3={"apps": 3}, m4={"apps": 1})
    levels = a.lists(facts, tokens("apps"), "LCM")
    assert levels == {"m1": 1, "m2": 1, "m3": 2, "m4": 3}
    shirts = {"m1": 14, "m2": 6, "m3": 8, "m4": 2}
    assert a.by_level(levels, shirts) == ((1, ("m2", "m1")), (2, ("m3",)), (3, ("m4",)))


def test_a_yes_or_no_fact_puts_yes_first():
    facts = mids(m1={"named_last": False}, m2={"named_last": True}, m3={})
    assert a.lists(facts, tokens("named_last"), "LCM") == {"m1": 2, "m2": 1, "m3": 3}


def test_listed_position_orders_classes_and_eligibility_follows_them():
    facts = {
        "a1": a.Facts("MF", ("Central midfielder",)),
        "b1": a.Facts("MF", ("Defensive midfielder", "Central midfielder")),
        "c1": a.Facts("MF", ("Utility player",)),
        "d1": a.Facts("DF", ("Centre-back",)),
        "k1": a.Facts("GK", ("Goalkeeper",)),
    }
    pos = tokens("pos")
    assert a.lists(facts, pos, "LCM") == {"a1": 1, "b1": 2, "c1": 3}
    assert a.lists(facts, pos, "LCM", allow="line") == {"a1": 1, "b1": 2, "c1": 3, "d1": 4}
    assert a.lists(facts, pos, "LCM", out={"a1"}) == {"b1": 1, "c1": 2}


def test_a_float_is_refused_as_a_fact_value():
    with pytest.raises(TypeError):
        a.lists(mids(m1={"apps": 1.5}), tokens("apps"), "LCM")


def test_levels_for_keeps_an_unavailable_player_where_a_conflict_can_name_him():
    facts = {"g1": a.Facts("GK", ("Goalkeeper",), {"apps": 12}),
             "g2": a.Facts("GK", ("Goalkeeper",), {"apps": 3})}
    lists = {"GK": tokens("pos,apps")}
    slots = slots_of("GK")
    levels = a.levels_for(facts, lists, slots, out={"g1"})
    assert levels == {"GK": {"g2": 1, "g1": 1}}            # g2 first of the available
    result = a.pick(slots, levels, {"g1": 1, "g2": 13}, {}, frozenset({"g1"}))
    assert placed(result) == {"GK": "g2"} and result.vector == (1,)
    gone = a.pick(slots, levels, {"g1": 1, "g2": 13}, {}, frozenset({"g1", "g2"}))
    assert gone.slots == ("GK",)
    assert gone.declarations == (a.Declaration("out", "g1"),)


# --- Formations ---------------------------------------------------------------------------

def test_a_formations_slots_run_line_by_line_from_the_back_each_left_to_right():
    """Root step L1: the slot order reads the board's lines (a 3-5-2's back three left to
    right, a 4-3-3's front three left to right), not the raw depth of each drawn slot."""
    for formation, drawn in studio.FORMATIONS.items():
        slots = a.formation_slots(formation)
        assert sorted(s.id for s in slots) == sorted(d["role"] for d in drawn)
        assert [s.order for s in slots] == list(range(11))
        at = {d["role"]: d for d in drawn}
        lines = a.formation_lines(formation)
        assert [sid for line in lines for sid in line] == [s.id for s in slots]
        depth = [[at[sid]["y"] for sid in line] for line in lines]
        # The grouping is unambiguous: every line is narrower than the span, every gap wider.
        assert all(max(ys) - min(ys) <= 8 < a.LINE_SPAN for ys in depth)
        assert all(min(back) - max(front) >= 14 > a.LINE_SPAN
                   for back, front in itertools.pairwise(depth))
        for line in lines:
            xs = [at[sid]["x"] for sid in line]
            assert xs == sorted(xs)
    assert {f: [s.id for s in a.formation_slots(f)] for f in studio.FORMATIONS} == {
        "4-3-3": ["GK", "LB", "LCB", "RCB", "RB", "LCM", "DM", "RCM", "LW", "ST", "RW"],
        "4-2-3-1": ["GK", "LB", "LCB", "RCB", "RB", "LDM", "RDM", "LAM", "AM", "RAM", "ST"],
        "4-4-2": ["GK", "LB", "LCB", "RCB", "RB", "LM", "LCM", "RCM", "RM", "LS", "RS"],
        "3-5-2": ["GK", "LCB", "CB", "RCB", "LWB", "DM", "RWB", "LCM", "RCM", "LS", "RS"],
    }


SQUAD = (
    # id, shirt, group, listed positions, apps, last@6
    ("k1", 1, "GK", ("Goalkeeper",), 14, 5), ("k2", 13, "GK", ("Goalkeeper",), 4, 1),
    ("d1", 2, "DF", ("Right-back",), 12, 4), ("d2", 3, "DF", ("Centre-back",), 15, 6),
    ("d3", 4, "DF", ("Centre-back",), 15, 6), ("d4", 5, "DF", ("Centre-back",), 9, 2),
    ("d5", 12, "DF", ("Left-back",), 13, 5), ("d6", 20, "DF", ("Left-back", "Left winger"), 6, 1),
    ("d7", 22, "DF", ("Defender",), 3, 0),
    ("m1", 6, "MF", ("Defensive midfielder",), 14, 6), ("m2", 8, "MF", ("Central midfielder",),
                                                         16, 6),
    ("m3", 10, "MF", ("Attacking midfielder", "Central midfielder"), 13, 4),
    ("m4", 15, "MF", ("Central midfielder", "Defensive midfielder"), 15, 5),
    ("m5", 18, "MF", ("Midfielder",), 5, 2),
    ("f1", 7, "FW", ("Left winger",), 16, 6), ("f2", 9, "FW", ("Striker",), 17, 6),
    ("f3", 11, "FW", ("Right winger", "Forward"), 11, 3), ("f4", 21, "FW", ("Forward",), 8, 4),
    ("f5", 19, "FW", ("Winger",), 10, 5),
)
"""An invented squad of nineteen: ids, shirts and counts are made up for these tests."""


def squad_facts():
    facts = {pid: a.Facts(group, positions, {"apps": apps, "last@6": last})
             for pid, _, group, positions, apps, last in SQUAD}
    shirts = {pid: shirt for pid, shirt, *_ in SQUAD}
    return facts, shirts


def test_the_season_preset_picks_an_xi_for_every_formation_of_the_menu():
    facts, shirts = squad_facts()
    lists = c.PRESETS["season"].lists
    for formation in studio.FORMATIONS:
        slots = a.formation_slots(formation)
        result = a.pick(slots, a.levels_for(facts, lists, slots), shirts)
        assert isinstance(result, a.Pick), formation
        assert result.placement["GK"] == "k1"
        assert len(set(result.placement.values())) == 11
    slots = a.formation_slots("4-3-3")
    xi = a.pick(slots, a.levels_for(facts, lists, slots), shirts)
    assert xi.placement["LB"] == "d5" and xi.placement["RB"] == "d1"
    assert (xi.placement["LCB"], xi.placement["RCB"]) == ("d2", "d3")   # level: lower shirt left
    assert xi.placement["DM"] == "m1" and xi.placement["ST"] == "f2"
    # m2 is first on both central midfield lists, so one of them takes its second (m4); the
    # same eleven put the lower shirt number at left central midfield.
    assert (xi.placement["LCM"], xi.placement["RCM"]) == ("m2", "m4")
    assert xi.vector[:2] == (10, 1)


def test_the_rotation_preset_reads_the_floor_and_fewer_recent_appearances():
    facts, shirts = squad_facts()
    for pid in facts:
        values = dict(facts[pid].values, named_last=pid != "k1",
                      load={"k1": 3, "k2": 0}.get(pid, 2))
        facts[pid] = a.Facts(facts[pid].group, facts[pid].positions, values)
    slots = a.formation_slots("4-3-3")
    xi = a.pick(slots, a.levels_for(facts, c.PRESETS["rotation"].lists, slots), shirts)
    assert xi.placement["GK"] == "k2"


# --- Guards -------------------------------------------------------------------------------

def as_json(value):
    """A result as a reply would carry it: dataclasses to dicts by field, tuples to lists."""
    if is_dataclass(value):
        return {f.name: as_json(getattr(value, f.name)) for f in fields(value)
                if not f.name.startswith("_")}
    if isinstance(value, dict):
        return {k: as_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [as_json(v) for v in value]
    return value


def no_float(value) -> bool:
    if isinstance(value, float):
        return False
    if isinstance(value, dict):
        return all(no_float(v) for v in value.values())
    if isinstance(value, list):
        return all(no_float(v) for v in value)
    return True


def test_results_hold_no_float_no_banned_key_and_no_refused_word():
    rng = random.Random(23)
    shapes = []
    for _ in range(200):
        slots, levels, shirts, locks, out = instance(rng)
        result = a.pick(slots, levels, shirts, locks, out)
        if isinstance(result, a.Pick):
            shapes.append({"pick": as_json(result),
                           "alternatives": as_json(result.alternatives()),
                           "membership": as_json(result.membership())})
        else:
            shapes.append({"conflict": as_json(result)})
    assert any("conflict" in shape for shape in shapes)
    assert any("pick" in shape for shape in shapes)
    assert no_float(shapes)
    assert banned_key_paths(shapes, parts=BANNED_KEY_PARTS) == []
    assert scan_labels([a.OBJECTIVE, a.SHIRT_RULE, a.PLACEMENT_RULE, a.ALTERNATIVES_RULE]) == []
    for per_player in (n for shape in shapes for n in shape.get("pick", {}).get("vector", [])):
        assert isinstance(per_player, int)


def test_no_number_per_player_leaves_the_solver():
    """R1a 6: a pick carries slots and player ids, and one vector per XI (counts of slots by
    level); the encoding the solver works in is never on a result."""
    facts, shirts = squad_facts()
    slots = a.formation_slots("4-2-3-1")
    result = a.pick(slots, a.levels_for(facts, c.PRESETS["season"].lists, slots), shirts)
    shape = as_json(result)
    assert set(shape) == {"placement", "vector"}
    assert all(isinstance(v, str) for v in shape["placement"].values())
    assert sum(shape["vector"]) == 11
    # The solve is not a field, so the plain dataclass tools give the same two keys.
    assert [f.name for f in fields(result)] == ["placement", "vector"]
    assert set(asdict(result)) == {"placement", "vector"}
    assert asdict(result) == {"placement": dict(result.placement),
                              "vector": tuple(result.vector)}


# --- Performance --------------------------------------------------------------------------

def test_a_full_size_pick_takes_under_250_ms():
    """PLAN L1-A: 11 slots x 30 players x 8 levels in under 250 ms, the ties included."""
    rng = random.Random(29)
    slots = a.formation_slots("4-3-3")
    players = [f"p{n}" for n in range(30)]
    shirts = {p: n + 1 for n, p in enumerate(players)}
    slowest = 0.0
    for density in (0.35, 0.6, 1.0):
        levels = {s.id: {p: rng.randint(1, 8) for p in players if rng.random() < density}
                  for s in slots}
        started = time.perf_counter()
        result = a.pick(slots, levels, shirts)
        assert isinstance(result, a.Pick)
        result.alternatives(3)
        slowest = max(slowest, time.perf_counter() - started)
        started = time.perf_counter()
        result.membership()
        slowest = max(slowest, time.perf_counter() - started)
    assert slowest < 0.25, slowest
