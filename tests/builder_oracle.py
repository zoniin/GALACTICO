"""Brute-force oracle for the lineup builder's assignment (PLAN 6.2, REC 3.2): listing only.

Claim: on a declared problem small enough to list (at most five slots and eight players), the
XI that PLAN section 6.2 defines, found by enumerating every injective assignment of eligible
players to slots and comparing them in the contract's declared order: (1) the most slots given
the first player of their list, then the most given the second, and so on; (2) among XIs equal
on (1), the set of players that holds the lowest shirt number held by exactly one of the two;
(3) among placements of those players equal on (1), the lower shirt number at the first slot,
in the formation's slot order, where two placements differ. Where no XI exists, the slots left
with no eligible player after the reader's locks and outs, and every minimal set of those
declarations whose removal leaves an XI, smallest first. It also lists every XI equal on (1),
so that the players in all of them and in some of them can be read off (REC 3.4). Each
definition is written from the text of PLAN 6.2 and REC 3.1 to 3.4, not from the code it
checks, by an author who builds neither the solver nor its prototype and has read neither.

Listed position (Phase W decision D02, added by builder W1-A from the decision's text and REC
2.3's, not from the code it checks): :func:`listed_class` gives a player's class at a slot
under either reading of his article's list, the registered one (class A where the FIRST listed
position fits the slot exactly, REC 2.3 as E-14 froze it) and the product's (class A where ANY
listed position fits it exactly). What each position string means (its family, side, depth and
second homes) is the declared vocabulary's, a reviewed table of configuration; the tests hand
the oracle each string's meaning as a :class:`Meaning`, so the oracle checks the reading and
its own slot table (:data:`PLACES`, from REC 2.3's families and Lineup's squad groups), not the
dictionary.

Non-claim: a test instrument, not a tool. It answers nothing at the size of a real formation,
shows nothing to a reader, and its seeded instances are drawn numbers, not football facts. It
imports ``itertools``, ``random`` and ``collections`` and nothing from ``galactico``; slots are
read by attribute (``id``, ``order``), so the solver's ``Slot`` and :class:`OracleSlot` are
interchangeable inputs. It forms no encoding of the step-1 vector: vectors and shirt keys are
compared as tuples. pytest does not collect it (no ``test_`` name).

Representation. ``levels`` maps a slot id to ``{player id: level}`` with levels from 1 (first
on the list); a player missing from a slot's row is not eligible there. ``shirts`` maps a player
id to his shirt number (unique). ``locks`` maps a slot id to the player locked there (eligible
there, never out), and ``out`` is the set of players marked unavailable. A placement is a
``dict`` from slot id to player id. A declaration is a :class:`Declaration`: a lock names its
slot and player, an out its player.

Readings of PLAN 6.2 where its text leaves a choice (each named again where it is used, and
sent to the root in the L1-B requests file):

- **The vector's length.** ``(n1, ..., nL)`` runs to L, the deepest level in ``levels`` as
  passed (out players included), so trailing zeros are kept. :func:`depth`.
- **What a repair must achieve.** 6.2 says the declaration set's removal "makes every slot
  non-empty", and then that a case with no such set is one with "fewer eligible players than
  slots". Every slot can be non-empty with no XI possible (two slots whose only player is the
  same man), and fewer eligible players than slots is exactly a case that no removal mends
  only if the set must leave an XI. :func:`repairs` therefore computes both: the literal words,
  every slot non-empty (:data:`GOAL_FILLED`), and the reading the paragraph's own example
  needs, at least one XI (:data:`GOAL_XI`, the default). The tests check a solver's declaration
  set against the first and a set it gives for the second against the second, and count the
  instances where the two readings disagree. :func:`starved` checks the slots a solver names
  as unable, between them, to take as many players as they number.
- **Smallest first.** Every minimal repair is listed, by size, then by the declared order of
  :func:`declarations`. A solver that gives one set must give one of the first size.
- **Alternatives.** "Up to k" is read as as many as exist, up to k: every alternative is an XI
  equal on step 1 whose players differ from the shown XI's and from every other alternative's.
"""

from __future__ import annotations

import itertools
import random
from collections import namedtuple
from collections.abc import Iterable, Mapping, Sequence

__all__ = [
    "FAMILY_SLOTS",
    "PLACES",
    "READ_ANY",
    "READ_FIRST",
    "Meaning",
    "Place",
    "exact_fit",
    "listed_class",
    "FEWER",
    "GOAL_FILLED",
    "GOAL_XI",
    "MORE",
    "SLOT_POOL",
    "Criterion",
    "Declaration",
    "Instance",
    "OracleSlot",
    "Truth",
    "assignments",
    "candidates",
    "declarations",
    "depth",
    "empty_slots",
    "has_xi",
    "instance",
    "list_levels",
    "necessary",
    "ordered",
    "placement_key",
    "pool_of",
    "possible",
    "raised",
    "repairs",
    "shirt_key",
    "solve",
    "starved",
    "vector_of",
    "without",
]


class OracleSlot(namedtuple("OracleSlot", "id order")):
    """A formation slot: its id ("LCB") and its place in the slot order (back to front, left to
    right). Only the order is read for step 3; the sequence slots are passed in is not."""

    __slots__ = ()


class Declaration(namedtuple("Declaration", "kind slot player")):
    """One of the reader's declarations: ``("lock", slot id, player id)`` or ``("out", None,
    player id)``."""

    __slots__ = ()


class Criterion(namedtuple("Criterion", "direction floor")):
    """One criterion of a synthetic list (REC 3.1): ``direction`` is :data:`MORE` or :data:`FEWER`,
    and ``floor`` is an integer the value must reach, or ``None``."""

    __slots__ = ()


class Truth(
    namedtuple("Truth", "placement vector optimal tied placements empty repairs")
):
    """What the oracle finds for one problem.

    ``placement`` and ``vector`` are the XI 6.2 picks (``None`` when no XI exists). ``optimal``
    is every placement equal to it on step 1, in the declared order (steps 2 then 3). ``tied``
    is every distinct set of players among them, in step 2's order, the picked XI's first.
    ``placements`` counts the placements of the picked players equal on step 1 (more than one
    means step 3 decided). ``empty`` is the slots with no candidate after locks and outs, and
    ``repairs`` every minimal repair under the goal asked for, smallest first (both empty when
    an XI exists).
    """

    __slots__ = ()

    @property
    def feasible(self) -> bool:
        return self.placement is not None


MORE = "more"
"""A criterion read with the larger value first."""
FEWER = "fewer"
"""A criterion read with the smaller value first (the grammar's "-")."""

GOAL_XI = "an XI exists"
"""A repair's removal must leave at least one XI (the oracle's reading of 6.2)."""
GOAL_FILLED = "every slot non-empty"
"""A repair's removal must leave every slot at least one candidate (6.2's literal words)."""

SLOT_POOL = ("GK", "LB", "LCB", "CB", "RCB", "RB", "DM", "LCM", "RCM", "AM", "LW", "ST", "RW")
"""Slot ids the generator draws from, so that instances read like a formation's."""


# --------------------------------------------------------------------------- the problem


def ordered(slots: Iterable) -> tuple:
    """The slots in the formation's slot order (``order`` ascending). Orders must be distinct:
    6.2 walks slots in one declared order, so two slots sharing a place leave step 3 undefined."""
    seq = tuple(sorted(slots, key=lambda slot: slot.order))
    if len({slot.order for slot in seq}) != len(seq) or len({slot.id for slot in seq}) != len(seq):
        raise ValueError("slot ids and slot orders must be distinct")
    return seq


def depth(levels: Mapping[str, Mapping[str, int]]) -> int:
    """L in ``(n1, ..., nL)``: the deepest level of any list as passed, out players included
    (the oracle's reading; 0 when every list is empty)."""
    return max((level for row in levels.values() for level in row.values()), default=0)


def candidates(
    slot,
    levels: Mapping[str, Mapping[str, int]],
    locks: Mapping[str, str],
    out: frozenset[str] | set[str],
) -> tuple[str, ...]:
    """The players who may fill ``slot`` after the reader's declarations, by player id.

    A locked slot takes its locked player only (if he is eligible there and not out). Any other
    slot takes the eligible players who are not out and not locked in another slot.
    """
    row = levels.get(slot.id, {})
    if slot.id in locks:
        player = locks[slot.id]
        return (player,) if player in row and player not in out else ()
    taken = set(locks.values())
    return tuple(sorted(p for p in row if p not in out and p not in taken))


def assignments(
    slots: Iterable,
    levels: Mapping[str, Mapping[str, int]],
    locks: Mapping[str, str] | None = None,
    out: frozenset[str] | set[str] = frozenset(),
) -> list[dict[str, str]]:
    """Every injective assignment of a candidate to every slot: no player twice, every lock
    kept, no out player, every player eligible where he stands. Listed, not searched: each slot
    in turn tries each of its candidates not already used."""
    locks = dict(locks or {})
    seq = ordered(slots)
    pools = [candidates(slot, levels, locks, out) for slot in seq]
    found: list[dict[str, str]] = []
    chosen: list[str] = []

    def walk(i: int) -> None:
        if i == len(seq):
            found.append({slot.id: player for slot, player in zip(seq, chosen, strict=True)})
            return
        for player in pools[i]:
            if player not in chosen:
                chosen.append(player)
                walk(i + 1)
                chosen.pop()

    walk(0)
    return found


def has_xi(
    slots: Iterable,
    levels: Mapping[str, Mapping[str, int]],
    locks: Mapping[str, str] | None = None,
    out: frozenset[str] | set[str] = frozenset(),
) -> bool:
    """Whether at least one XI exists under the declarations."""
    return bool(assignments(slots, levels, locks, out))


def vector_of(
    placement: Mapping[str, str], levels: Mapping[str, Mapping[str, int]], length: int
) -> tuple[int, ...]:
    """``(n1, ..., n_length)``: ``n_j`` is the number of slots given a player at level ``j`` of
    that slot's list."""
    counts = [0] * length
    for slot_id, player in placement.items():
        counts[levels[slot_id][player] - 1] += 1
    return tuple(counts)


def shirt_key(players: Iterable[str], shirts: Mapping[str, int]) -> tuple[int, ...]:
    """Step 2 as a tuple: the players' shirt numbers, ascending. For two sets of the same size,
    the one that holds the lowest number held by exactly one of them has the smaller tuple."""
    return tuple(sorted(shirts[p] for p in players))


def placement_key(
    placement: Mapping[str, str], slots: Iterable, shirts: Mapping[str, int]
) -> tuple[int, ...]:
    """Step 3 as a tuple: the shirt number in each slot, in the slot order."""
    return tuple(shirts[placement[slot.id]] for slot in ordered(slots))


# --------------------------------------------------------------------------- declarations


def declarations(
    slots: Iterable, locks: Mapping[str, str], out: Iterable[str], shirts: Mapping[str, int]
) -> tuple[Declaration, ...]:
    """The reader's declarations in a declared order: locks in slot order, then outs by shirt
    number. The order only lists repairs of one size; it decides nothing else."""
    seq = ordered(slots)
    lock_rows = [Declaration("lock", s.id, locks[s.id]) for s in seq if s.id in locks]
    out_rows = [Declaration("out", None, p) for p in sorted(out, key=lambda p: (shirts[p], p))]
    return tuple(lock_rows + out_rows)


def without(
    locks: Mapping[str, str], out: Iterable[str], removed: Iterable[Declaration]
) -> tuple[dict[str, str], frozenset[str]]:
    """The declarations left once ``removed`` is taken away."""
    removed = set(removed)
    kept_locks = {
        s: p for s, p in locks.items() if Declaration("lock", s, p) not in removed
    }
    kept_out = frozenset(p for p in out if Declaration("out", None, p) not in removed)
    return kept_locks, kept_out


def empty_slots(
    slots: Iterable,
    levels: Mapping[str, Mapping[str, int]],
    locks: Mapping[str, str],
    out: frozenset[str] | set[str],
) -> frozenset[str]:
    """The slots left with no eligible player after locks and outs."""
    return frozenset(s.id for s in ordered(slots) if not candidates(s, levels, locks, out))


def pool_of(
    slots: Iterable,
    levels: Mapping[str, Mapping[str, int]],
    locks: Mapping[str, str],
    out: frozenset[str] | set[str],
    group: Iterable[str],
) -> frozenset[str]:
    """Every candidate of the slots in ``group`` (slot ids), after locks and outs."""
    group = set(group)
    return frozenset(
        p for s in ordered(slots) if s.id in group for p in candidates(s, levels, locks, out)
    )


def starved(
    slots: Iterable,
    levels: Mapping[str, Mapping[str, int]],
    locks: Mapping[str, str],
    out: frozenset[str] | set[str],
    group: Iterable[str],
) -> bool:
    """Whether the slots in ``group`` can take fewer players between them than they number, so
    that no XI fills them all. (When no XI exists, some group of slots is always starved; an
    empty slot is a group of one.)"""
    group = frozenset(group)
    return len(pool_of(slots, levels, locks, out, group)) < len(group)


def _mended(slots, levels, locks, out, goal: str) -> bool:
    if goal == GOAL_XI:
        return has_xi(slots, levels, locks, out)
    if goal == GOAL_FILLED:
        return not empty_slots(slots, levels, locks, out)
    raise ValueError(f"unknown goal: {goal}")


def repairs(
    slots: Iterable,
    levels: Mapping[str, Mapping[str, int]],
    shirts: Mapping[str, int],
    locks: Mapping[str, str] | None = None,
    out: frozenset[str] | set[str] = frozenset(),
    goal: str = GOAL_XI,
) -> tuple[frozenset[Declaration], ...]:
    """Every minimal set of declarations whose removal meets ``goal``, smallest first.

    Removing a declaration only adds candidates, so a superset of a repair is a repair, and a
    repair is minimal exactly when putting back any one of its members undoes it. Every subset
    is tried, size by size. Nothing is listed when the declarations already meet the goal, and
    nothing when no subset does (6.2's "empty declaration set").
    """
    slots = ordered(slots)
    locks = dict(locks or {})
    if _mended(slots, levels, locks, out, goal):
        return ()
    rows = declarations(slots, locks, out, shirts)
    found: list[frozenset[Declaration]] = []
    for size in range(1, len(rows) + 1):
        for combo in itertools.combinations(rows, size):
            chosen = frozenset(combo)
            if any(prior <= chosen for prior in found):
                continue
            if _mended(slots, levels, *without(locks, out, chosen), goal):
                found.append(chosen)
    return tuple(found)


# --------------------------------------------------------------------------- the pick


def solve(
    slots: Iterable,
    levels: Mapping[str, Mapping[str, int]],
    shirts: Mapping[str, int],
    locks: Mapping[str, str] | None = None,
    out: frozenset[str] | set[str] = frozenset(),
    goal: str = GOAL_XI,
) -> Truth:
    """The XI PLAN 6.2 picks, by listing every assignment, or why there is none."""
    slots = ordered(slots)
    locks = dict(locks or {})
    out = frozenset(out)
    every = assignments(slots, levels, locks, out)
    if not every:
        return Truth(
            None,
            None,
            (),
            (),
            0,
            empty_slots(slots, levels, locks, out),
            repairs(slots, levels, shirts, locks, out, goal),
        )
    length = depth(levels)
    vectors = [vector_of(a, levels, length) for a in every]
    top = max(vectors)  # more n1 first, then more n2, ...: tuple order on equal lengths
    optimal = [a for a, v in zip(every, vectors, strict=True) if v == top]
    optimal.sort(
        key=lambda a: (shirt_key(a.values(), shirts), placement_key(a, slots, shirts))
    )
    tied: list[frozenset[str]] = []
    for a in optimal:
        group = frozenset(a.values())
        if group not in tied:
            tied.append(group)
    chosen = optimal[0]
    same = sum(1 for a in optimal if frozenset(a.values()) == tied[0])
    return Truth(chosen, top, tuple(optimal), tuple(tied), same, frozenset(), ())


def necessary(truth: Truth) -> frozenset[str]:
    """The players in every XI equal to the pick on step 1 (REC 3.4's "in every XI that ties")."""
    if not truth.tied:
        return frozenset()
    return frozenset.intersection(*truth.tied)


def possible(truth: Truth) -> frozenset[str]:
    """The players in at least one XI equal to the pick on step 1 ("in some of them")."""
    return frozenset().union(*truth.tied)


# --------------------------------------------------------------------------- lists from facts


def list_levels(
    values: Mapping[str, Sequence[int | None]], criteria: Sequence[Criterion]
) -> dict[str, int]:
    """A slot's list as REC 3.1 writes it, for building instances "through levels".

    Every floor is a yes-or-no criterion placed first (reaching it first; a missing value does
    not reach it), in the criteria's order. Then each criterion in turn decides in its
    direction; a missing value comes after every known one in either direction. Players equal
    on everything share a level; levels are 1, 2, 3, ... with no gap. A floor puts a player
    later; it never removes him.
    """

    def key(player: str) -> tuple:
        row = values[player]
        gates = tuple(
            0 if row[i] is not None and row[i] >= c.floor else 1
            for i, c in enumerate(criteria)
            if c.floor is not None
        )
        rest = tuple(
            (1, 0) if row[i] is None else (0, -row[i] if c.direction == MORE else row[i])
            for i, c in enumerate(criteria)
        )
        return gates + rest

    keys = sorted({key(p) for p in values})
    return {p: keys.index(key(p)) + 1 for p in values}


def raised(levels: Mapping[str, Mapping[str, int]], slot_id: str, player: str, level: int) -> dict:
    """A copy of ``levels`` with ``player`` moved to ``level`` on ``slot_id``'s list."""
    copy = {s: dict(row) for s, row in levels.items()}
    copy[slot_id][player] = level
    return copy


# --------------------------------------------------------------------------- seeded instances


class Instance(
    namedtuple("Instance", "seed slots levels shirts locks out floored")
):
    """One seeded problem. ``slots`` are in a drawn order that is not the slot order;
    ``floored`` is true when a list was built through a floor that changed its levels."""

    __slots__ = ()


def _value(rng: random.Random, top: int) -> int | None:
    return None if rng.random() < 0.15 else rng.randint(0, top)


def instance(seed: int) -> Instance:
    """The problem drawn by ``seed``.

    2 to 5 slots; from one fewer player than slots (at least 2) to 8 players; distinct drawn
    shirt numbers; a drawn eligibility density. Levels are drawn in 1 to 4 (a third of the
    seeds), built from two synthetic facts (a third), or from two facts and a floor (a third).
    About a third get one or two locks, each on a player eligible there; about two in five get
    one to three outs, never a locked player.
    """
    rng = random.Random(seed)
    n_slots = rng.randint(2, 5)
    n_players = rng.randint(max(2, n_slots - 1), 8)
    slots = tuple(
        OracleSlot(slot_id, order)
        for slot_id, order in zip(
            rng.sample(SLOT_POOL, n_slots), rng.sample(range(1, 40), n_slots), strict=True
        )
    )
    players = [f"p{n}" for n in rng.sample(range(10, 100), n_players)]
    shirts = dict(zip(players, rng.sample(range(1, 50), n_players), strict=True))
    density = rng.choice((0.45, 0.65, 0.85, 1.0))
    mode = seed % 3
    floored = False
    levels: dict[str, dict[str, int]] = {}
    for slot in slots:
        eligible = [p for p in players if rng.random() < density]
        if mode == 0:
            levels[slot.id] = {p: rng.randint(1, 4) for p in eligible}
            continue
        values = {p: (_value(rng, 3), _value(rng, 2)) for p in eligible}
        first, second = rng.choice((MORE, FEWER)), rng.choice((MORE, FEWER))
        plain = (Criterion(first, None), Criterion(second, None))
        if mode == 1:
            levels[slot.id] = list_levels(values, plain)
            continue
        # The floor sits on the second fact, so it moves players the first fact put ahead.
        gated = (Criterion(first, None), Criterion(second, rng.randint(1, 2)))
        levels[slot.id] = list_levels(values, gated)
        floored = floored or levels[slot.id] != list_levels(values, plain)
    locks: dict[str, str] = {}
    if rng.random() < 0.35:
        for _ in range(rng.randint(1, 2)):
            free = [s for s in slots if s.id not in locks]
            rng.shuffle(free)
            for slot in free:
                options = sorted(p for p in levels[slot.id] if p not in locks.values())
                if options:
                    locks[slot.id] = rng.choice(options)
                    break
    out: frozenset[str] = frozenset()
    if rng.random() < 0.4:
        spare = sorted(p for p in players if p not in locks.values())
        if spare:
            out = frozenset(rng.sample(spare, rng.randint(1, min(3, len(spare)))))
    return Instance(seed, slots, levels, shirts, locks, out, floored)


# --------------------------------------------------------------------------- listed position


READ_FIRST = "first"
"""REC 2.3 as registered (E-14's reading): class A where the article's FIRST listed position
fits the slot exactly."""
READ_ANY = "any"
"""Phase W decision D02 (the product's): class A where ANY listed position fits the slot
exactly; B otherwise as before (the family listed on the other side or at another depth, or a
second home); C and D unchanged."""


class Meaning(namedtuple("Meaning", "family side depth homes")):
    """What one listed position string means: its family (GK, CB, FB, MF, W, ST); its side,
    "L", "R", "C", or ``None`` where its words give none; its depth for a midfielder ("deep",
    "central", "advanced"), else ``None``; and ``homes``, each (family, slot ids, or ``None``
    for every slot of that family) where it is a second home. A string the vocabulary does not
    know is ``None`` in a player's list, never a :class:`Meaning`."""

    __slots__ = ()


class Place(namedtuple("Place", "family side depth group")):
    """One slot as the classes read it: its family, its side ("L", "R" or "C" for a central
    slot), its depth for a midfield slot, and the squad group it takes its player from."""

    __slots__ = ()


FAMILY_SLOTS = {
    "GK": ("GK",),
    "CB": ("LCB", "CB", "RCB"),
    "FB": ("LB", "RB", "LWB", "RWB"),
    "MF": ("DM", "LDM", "RDM", "LCM", "RCM", "AM"),
    "W": ("LW", "RW", "LM", "RM", "LAM", "RAM"),
    "ST": ("ST", "LS", "RS"),
}
"""REC 2.3's families and their slots."""

_DEPTH_SLOTS = {"deep": ("DM", "LDM", "RDM"), "central": ("LCM", "RCM"), "advanced": ("AM",)}
"""REC 2.3: a midfield slot's depth."""

_GROUP_SLOTS = {
    "GK": ("GK",),
    "DF": ("LCB", "CB", "RCB", "LB", "RB"),
    "MF": ("LWB", "RWB", "DM", "LDM", "RDM", "LCM", "RCM", "AM", "LM", "RM", "LAM", "RAM"),
    "FW": ("LW", "RW", "ST", "LS", "RS"),
}
"""The squad group Lineup's formations take each slot's player from (a 3-5-2's wing-backs and
a 4-4-2's wide midfielders from the midfield, as on Lineup), which class C reads."""


def _place(slot_id: str) -> Place:
    family = next(f for f, ids in FAMILY_SLOTS.items() if slot_id in ids)
    side = slot_id[0] if slot_id[0] in ("L", "R") else "C"
    depth = next((d for d, ids in _DEPTH_SLOTS.items() if slot_id in ids), None)
    group = next(g for g, ids in _GROUP_SLOTS.items() if slot_id in ids)
    return Place(family, side, depth, group)


PLACES = {slot_id: _place(slot_id) for ids in FAMILY_SLOTS.values() for slot_id in ids}
"""Every slot of REC 2.3's families, as the classes read it."""


def exact_fit(meaning: Meaning | None, place: Place) -> bool:
    """Whether one listed position fits a slot exactly: the slot's family, at the slot's depth
    for a midfielder, on a side that does not contradict the slot's (a side the words do not
    give, or a central one, never contradicts; only left against right does)."""
    if meaning is None or meaning.family != place.family:
        return False
    if place.family == "MF" and meaning.depth != place.depth:
        return False
    return not (meaning.side in ("L", "R") and place.side in ("L", "R")
                and meaning.side != place.side)


def _second_home(meaning: Meaning | None, slot_id: str, place: Place) -> bool:
    return meaning is not None and any(
        family == place.family and (slots is None or slot_id in slots)
        for family, slots in meaning.homes
    )


def _outfield(group: str | None, meanings) -> bool:
    """Known to be an outfield player: his squad group, else his first known listed position;
    a player known by neither is not known to be one."""
    if group is not None:
        return group != "GK"
    known = [m for m in meanings if m is not None]
    return bool(known) and known[0].family != "GK"


def listed_class(meanings, group: str | None, slot_id: str, reading: str,
                 other_lines: bool = False) -> str | None:
    """A player's class at a slot under ``reading``, or ``None`` where he is not on its list.

    - A: under :data:`READ_ANY`, any listed position fits the slot exactly; under
      :data:`READ_FIRST`, the first listed position does (an unknown first string fits
      nothing).
    - B, where not A: a listed position is the slot's family (it can only be on the other
      side or at another depth, or, under the registered reading, listed after the first), or
      names the slot as a second home.
    - C: his squad group is the slot's.
    - D, only where other lines are allowed: an outfield player at an outfield slot; a
      goalkeeper never leaves goal, and no outfield player goes in it.
    """
    place = PLACES[slot_id]
    if reading == READ_ANY:
        top = any(exact_fit(m, place) for m in meanings)
    elif reading == READ_FIRST:
        top = bool(meanings) and exact_fit(meanings[0], place)
    else:
        raise ValueError(f"unknown reading {reading!r}")
    if top:
        return "A"
    if any(m is not None and m.family == place.family for m in meanings) or any(
        _second_home(m, slot_id, place) for m in meanings
    ):
        return "B"
    if group is not None and group == place.group:
        return "C"
    if other_lines and place.family != "GK" and _outfield(group, meanings):
        return "D"
    return None
