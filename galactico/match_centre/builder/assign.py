"""Each position's list, and the exact assignment of an XI to a formation's slots (PLAN 6.2,
REC 3.1 to 3.4).

**Lists (REC 3.1).** For a slot, the eligible players (class A, B or C there, D where other
lines are allowed, less the players marked unavailable) are compared on the family's criteria
in the reader's order: the first criterion where two differ decides, in its direction. A missing
value comes after every known one, in either direction; a floor is a yes-or-no criterion, those
who meet it first. Players level on every criterion share a level, numbered 1, 2, 3, … down the
list (dense). Nothing is added up: the comparison is a tuple, compared element by element.

**The assignment (PLAN 6.2).** Among the XIs that give every slot one of its eligible players,
no player twice, respecting locks and never an unavailable player, the pick is the first in
this declared order:

1. *Levels.* The vector ``(n1, …, nL)``, ``n_j`` the slots given a player at level ``j`` of
   that slot's list, compared lexicographically, more first. ``L`` is the deepest level in the
   ``levels`` given, so every vector of one call has the same length.
2. *Shirts.* Among XIs level on 1, at the lowest shirt number held by exactly one of two XIs,
   the XI that holds it comes first.
3. *Placement.* Among placements of the same eleven level on 1, the slots are walked in their
   declared order (``formation_slots``: line by line from the back, each line left to right);
   at the first slot where two differ, the lower shirt number there comes first.

**How it is computed: exactly, in pure Python.** Each step is a maximum-weight assignment of
slots to players (the Hungarian method, on whole numbers). The weights hold the declared order
as positional digits: a slot at level ``j`` is worth ``(S + 1) ** (L - j)``, which keeps step 1's
lexicographic order because no ``n_j`` exceeds ``S``; below it, one bit per player in shirt
order (step 2), and, for the placement, one digit per slot in slot order (step 3). This is REC
3.2's encoding (ADR-0030's X3 idea): internal to this module, never served, logged or stored,
and never a number per player: it combines a slot's level with the tie rules, never two criteria.

**Ties (REC 3.4).** ``Pick.alternatives(k)`` gives the next ``k`` XIs in the same declared order
that are level with the pick on step 1, each a different set of players; ``Pick.membership()``
says which players are in every XI level with it and which in only some.

**Conflicts (PLAN 6.2, REC 3.3).** Where no XI exists, ``pick`` returns a ``Conflict``: the
slots left with no eligible player after the locks and the unavailable players, the fewest of
those declarations whose removal leaves every slot a player (``declarations``), the smallest set
of slots with fewer eligible players between them than slots (``short``, which names the gap
when no single slot is empty), and the fewest declarations whose removal makes an XI possible
(``freeing``). Both repair sets are exact and follow one declared tie rule among as few: the
fewest locks, then the earliest declaration in declared order (locks by slot order, then
unavailable players by shirt number). Both searches are bounded: a set cover over at most
eleven empty slots, and an assignment.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import combinations

from ..studio import FORMATIONS
from .criteria import CLASSES, REGISTERED_READING, Token, family_of, position_class

__all__ = [
    "Slot", "LINE_SPAN", "formation_lines", "formation_slots",
    "Facts", "lists", "levels_for", "by_level",
    "XI", "Pick", "Membership", "Declaration", "Conflict", "pick",
    "OBJECTIVE", "SHIRT_RULE", "PLACEMENT_RULE", "ALTERNATIVES_RULE",
]

OBJECTIVE = ("The XI that gives the most positions the first player on their list, then the "
             "most their second, and so on.")
SHIRT_RULE = ("Where XIs are level on that, the one holding the lower shirt numbers is shown: at "
              "the lowest shirt number only one of them holds, the XI that holds it.")
PLACEMENT_RULE = ("For the same eleven, the positions take the lower shirt numbers first line by "
                  "line from the back, each line from left to right, where every position "
                  "keeps its level.")
ALTERNATIVES_RULE = "Other XIs level with it come in the same order, up to three."


@dataclass(frozen=True)
class Slot:
    id: str          # "LCB"
    order: int       # the formation's slot order: from the back, left to right


LINE_SPAN = 10
"""Slots drawn within this many board units (the board is 100 deep) of a line's deepest slot
stand in that line: a 4-3-3's holding midfielder with its two central midfielders, its striker
with its wingers. On every formation of the menu a line spans at most 8 and lines stand at
least 14 apart (a test holds both)."""


def formation_lines(formation: str) -> tuple[tuple[str, ...], ...]:
    """One of ``studio.FORMATIONS``' lines as the board draws them: from the back (the board
    draws the opponent's goal at the top, so a larger ``y`` is further back), each line left
    to right."""
    lines: list[list[dict]] = []
    for slot in sorted(FORMATIONS[formation], key=lambda slot: (-slot["y"], slot["x"])):
        if lines and lines[-1][0]["y"] - slot["y"] <= LINE_SPAN:
            lines[-1].append(slot)
        else:
            lines.append([slot])
    return tuple(tuple(slot["role"] for slot in sorted(line, key=lambda s: (s["x"], -s["y"])))
                 for line in lines)


def formation_slots(formation: str) -> tuple[Slot, ...]:
    """One of ``studio.FORMATIONS`` as slots in their declared order: line by line from the
    back, each line left to right (a 4-3-3 is GK; LB, LCB, RCB, RB; LCM, DM, RCM; LW, ST,
    RW)."""
    roles = [role for line in formation_lines(formation) for role in line]
    return tuple(Slot(role, order) for order, role in enumerate(roles))


# --- Lists (REC 3.1) ----------------------------------------------------------------------

Value = int | bool | None


@dataclass(frozen=True)
class Facts:
    """What the lists read of one squad player: his squad group (else football-data.org's
    coarse one), his listed positions in order, and his fact values by token key ("apps",
    "last@6"). A key left out, or ``None``, is missing."""

    group: str | None
    positions: tuple[str, ...]
    values: Mapping[str, Value] = field(default_factory=dict)


_MISSING = (1, 0)


def _key(token: Token, facts: Facts, position: str) -> tuple[int, int]:
    """One criterion's comparison for one player: (missing?, then the value in the token's
    direction, smaller first). A tuple, never folded into a number with another criterion."""
    if token.id == "pos":
        return (0, CLASSES.index(position))
    value = facts.values.get(token.key)
    if value is None:
        return _MISSING
    if not isinstance(value, int):
        raise TypeError(f"{token.key}: a fact value is a whole number or yes-or-no")
    if token.floor is not None:
        return (0, 0 if value >= token.floor else 1)
    direction = token.direction
    if direction == "yes":
        return (0, 0 if value else 1)
    return (0, -value) if direction == "more" else (0, value)


def lists(facts: Mapping[str, Facts], tokens: Sequence[Token], slot: str,
          allow: str = "listed", out: Collection[str] = (),
          reading: str = REGISTERED_READING) -> dict[str, int]:
    """A slot's list: each eligible, available player's level (1 is first), by the tokens in
    order. Levels are dense; players level on every token share one. ``reading`` is how
    listed position is read (``criteria.READINGS``): the registered one by default, as E-14's
    pipeline reads it; the product passes ``criteria.PRODUCT_READING``."""
    keyed: dict[str, tuple[tuple[int, int], ...]] = {}
    for player, known in facts.items():
        if player in out:
            continue
        position = position_class(known.positions, known.group, slot, allow, reading)
        if position is not None:
            keyed[player] = tuple(_key(token, known, position) for token in tokens)
    level = {key: n for n, key in enumerate(sorted(set(keyed.values())), start=1)}
    return {player: level[key] for player, key in keyed.items()}


def levels_for(facts: Mapping[str, Facts], tokens_by_family: Mapping[str, Sequence[Token]],
               slots: Sequence[Slot], allow: str = "listed",
               out: Collection[str] = frozenset(),
               reading: str = REGISTERED_READING) -> dict[str, dict[str, int]]:
    """``pick``'s ``levels``: each slot's list over the available players. A player marked
    unavailable who is eligible at a slot is kept there at the level he holds on the list with
    everyone, so that a conflict can name him; ``pick`` never places him. ``reading`` as
    ``lists``: E-14's pipeline passes none and reads the registered one."""
    found: dict[str, dict[str, int]] = {}
    for slot in slots:
        tokens = tokens_by_family[family_of(slot.id)]
        levels = lists(facts, tokens, slot.id, allow, out, reading)
        if out:
            everyone = lists(facts, tokens, slot.id, allow, reading=reading)
            levels.update({player: n for player, n in everyone.items() if player in out})
        found[slot.id] = levels
    return found


def by_level(levels: Mapping[str, int], shirts: Mapping[str, int]
             ) -> tuple[tuple[int, tuple[str, ...]], ...]:
    """A slot's list for display: each level with its players, lower shirt number first (the
    tie key orders only within a level)."""
    grouped: dict[int, list[str]] = {}
    for player, n in levels.items():
        grouped.setdefault(n, []).append(player)
    return tuple((n, tuple(sorted(grouped[n], key=lambda player: shirts[player])))
                 for n in sorted(grouped))


# --- Results ------------------------------------------------------------------------------

@dataclass(frozen=True)
class XI:
    placement: dict[str, str]       # slot id -> player id, in slot order
    vector: tuple[int, ...]         # (n1, ..., nL)


@dataclass(frozen=True)
class Membership:
    """Across every XI level with the pick on step 1: who is in all of them, and who in some
    but not all (each in shirt order)."""

    every: tuple[str, ...]
    some: tuple[str, ...]


@dataclass(frozen=True)
class Pick(XI):
    """The XI ``pick`` returns. The solve it came from is held outside the dataclass's fields
    (``pick`` sets it), so ``dataclasses.fields`` and ``asdict`` give the placement and the
    vector only: nothing the solver works in can reach a reply that way."""

    def alternatives(self, k: int = 3) -> tuple[XI, ...]:
        """Up to ``k`` other XIs level with this one on step 1, the next ones in the declared
        order (steps 2 and 3), each a different set of players from this XI and each other."""
        return self._problem.alternatives(k)

    def membership(self) -> Membership:
        """Who is in every XI level with this one on step 1, and who only in some."""
        return self._problem.membership()


@dataclass(frozen=True, order=True)
class Declaration:
    """One thing the reader declared: a lock (a player in a slot) or an unavailable player."""

    kind: str                # "lock" or "out"
    player: str
    slot: str | None = None  # the locked slot; None for an unavailable player


@dataclass(frozen=True)
class Conflict:
    slots: tuple[str, ...]                 # left with no eligible player, in slot order
    declarations: tuple[Declaration, ...]  # fewest whose removal leaves every slot a player
    short: tuple[str, ...] = ()            # fewest slots with fewer eligible players than slots
    pool: tuple[str, ...] = ()             # the players eligible at those slots, shirt order
    freeing: tuple[Declaration, ...] = ()  # fewest whose removal makes an XI possible


# --- The assignment -----------------------------------------------------------------------

def _hungarian(cost: list[list[int]]) -> list[int]:
    """The minimum-cost assignment of every row to a distinct column (rows <= columns), on
    whole numbers: each row's column. The shortest-augmenting-path form with potentials."""
    n, m = len(cost), len(cost[0]) if cost else 0
    u, v = [0] * (n + 1), [0] * (m + 1)
    owner, way = [0] * (m + 1), [0] * (m + 1)
    for row in range(1, n + 1):
        owner[0], j0 = row, 0
        least: list[int | None] = [None] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = owner[j0]
            line, ui = cost[i0 - 1], u[i0]
            delta: int | None = None
            j1 = 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                reduced = line[j - 1] - ui - v[j]
                current = least[j]
                if current is None or reduced < current:
                    least[j] = current = reduced
                    way[j] = j0
                if delta is None or current < delta:
                    delta, j1 = current, j
            for j in range(m + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    least[j] -= delta
            j0 = j1
            if owner[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            owner[j0] = owner[j1]
            j0 = j1
    chosen = [0] * n
    for j in range(1, m + 1):
        if owner[j]:
            chosen[owner[j] - 1] = j - 1
    return chosen


def _best(rows: int, cols: Sequence[str], weight: Callable[[int, str], int | None]
          ) -> list[str] | None:
    """The maximum-weight assignment giving every row a distinct column, or ``None`` where
    none exists. ``weight`` is ``None`` for a pair that may not be chosen."""
    if rows == 0:
        return []
    if len(cols) < rows:
        return None
    table = [[weight(t, col) for col in cols] for t in range(rows)]
    allowed = [w for line in table for w in line if w is not None]
    if not allowed:
        return None
    top = max(allowed)
    barred = rows * (top - min(allowed)) + 1   # dearer than any assignment of allowed pairs
    cost = [[barred if w is None else top - w for w in line] for line in table]
    chosen = _hungarian(cost)
    if any(table[t][j] is None for t, j in enumerate(chosen)):
        return None
    return [cols[j] for j in chosen]


def _matching(avail: Sequence[Collection[str]]) -> int:
    """The most slots that can be given distinct players, each from its own set."""
    holder: dict[str, int] = {}

    def place(t: int, seen: set[str]) -> bool:
        for player in sorted(avail[t]):
            if player in seen:
                continue
            seen.add(player)
            if player not in holder or place(holder[player], seen):
                holder[player] = t
                return True
        return False

    return sum(place(t, set()) for t in range(len(avail)))


class _Problem:
    """One call's slots, levels, shirts and declarations, checked, with the solves on them."""

    def __init__(self, slots: Sequence[Slot], levels: Mapping[str, Mapping[str, int]],
                 shirts: Mapping[str, int], locks: Mapping[str, str],
                 out: Collection[str]) -> None:
        ids = [slot.id for slot in slots]
        if len(set(ids)) != len(ids) or len({slot.order for slot in slots}) != len(ids):
            raise ValueError("every slot needs its own id and its own order")
        unknown = set(levels) - set(ids)
        if unknown:
            raise ValueError(f"levels for slots not in the formation: {sorted(unknown)}")
        self.slots = [slot.id for slot in sorted(slots, key=lambda slot: slot.order)]
        self.at = {sid: t for t, sid in enumerate(self.slots)}
        self.size = len(self.slots)
        self.levels: dict[str, dict[str, int]] = {}
        for sid in self.slots:
            given = dict(levels.get(sid, {}))
            for player, n in given.items():
                if isinstance(n, bool) or not isinstance(n, int) or n < 1:
                    raise ValueError(f"{sid}: {player}'s level must be a whole number >= 1")
            self.levels[sid] = given
        everyone = {player for given in self.levels.values() for player in given}
        missing = sorted(everyone - set(shirts))
        if missing:
            raise ValueError(f"no shirt number for {missing}")
        numbers = [shirts[player] for player in everyone]
        if any(isinstance(n, bool) or not isinstance(n, int) for n in numbers):
            raise ValueError("a shirt number is a whole number")
        if len(set(numbers)) != len(numbers):
            raise ValueError("shirt numbers must be unique")
        self.shirts = {player: shirts[player] for player in everyone}
        self.players = sorted(everyone, key=lambda player: self.shirts[player])
        self.rank = {player: r for r, player in enumerate(self.players)}
        self.count = len(self.players)
        self.depth = max((n for given in self.levels.values() for n in given.values()),
                         default=0)
        self.base = self.size + 1
        self.locks: dict[str, str] = {}
        self.locked: dict[str, str] = {}
        for sid, player in locks.items():
            if sid not in self.at:
                raise ValueError(f"a lock on {sid!r}, which is not a slot of this formation")
            if player not in self.levels[sid]:
                raise ValueError(f"{player!r} is not eligible at {sid}, where he is locked")
            if player in self.locked:
                raise ValueError(f"{player!r} is locked in two slots")
            self.locks[sid] = player
            self.locked[player] = sid
        self.out = frozenset(out)
        self._first: list[str] | None = None
        self._vector: tuple[int, ...] | None = None

    # The rules every solve keeps.

    def allowed(self, t: int, player: str) -> int | None:
        """The player's level at slot ``t`` where he may take it, else ``None``."""
        sid = self.slots[t]
        n = self.levels[sid].get(player)
        if n is None or player in self.out:
            return None
        if sid in self.locks and self.locks[sid] != player:
            return None
        if player in self.locked and self.locked[player] != sid:
            return None
        return n

    def vector(self, placed: Sequence[str]) -> tuple[int, ...]:
        counts = [0] * self.depth
        for t, player in enumerate(placed):
            counts[self.levels[self.slots[t]][player] - 1] += 1
        return tuple(counts)

    # Steps 1 and 2: the set of players.

    def solve(self, forced_in: Collection[str] = (), forced_out: Collection[str] = ()
              ) -> list[str] | None:
        """The assignment that comes first on steps 1 and 2 among those holding every player
        of ``forced_in`` and none of ``forced_out`` (where none holds them all, the one holding
        the most); ``None`` where no XI exists without ``forced_out``."""
        cols = [player for player in self.players
                if player not in self.out and player not in forced_out
                and any(self.allowed(t, player) is not None for t in range(self.size))]
        shift, top_bit = self.count, self.count - 1
        bonus = (self.base ** self.depth << shift) * (self.size + 1) if forced_in else 0
        wanted = frozenset(forced_in)

        def weight(t: int, player: str) -> int | None:
            n = self.allowed(t, player)
            if n is None:
                return None
            w = (self.base ** (self.depth - n) << shift) | (1 << (top_bit - self.rank[player]))
            return w + bonus if player in wanted else w

        return _best(self.size, cols, weight)

    def first(self) -> list[str] | None:
        if self._first is None:
            self._first = self.solve()
            if self._first is not None:
                self._vector = self.vector(self._first)
        return self._first

    def best_in(self, forced_in: Collection[str], forced_out: Collection[str]
                ) -> frozenset[str] | None:
        """The set that comes first on step 2 among the sets level with the pick on step 1
        that hold every player of ``forced_in`` and none of ``forced_out``; ``None`` where no
        such set exists."""
        found = self.solve(forced_in, forced_out)
        if found is None or not set(forced_in) <= set(found):
            return None
        return frozenset(found) if self.vector(found) == self._vector else None

    # Step 3: the placement.

    def place(self, members: Collection[str]) -> dict[str, str]:
        cols = sorted(members, key=lambda player: self.shirts[player])
        within = {player: r for r, player in enumerate(cols)}
        digit = self.size + 1
        span = digit ** self.size

        def weight(t: int, player: str) -> int | None:
            n = self.allowed(t, player)
            if n is None:
                return None
            return (self.base ** (self.depth - n) * span
                    + (self.size - 1 - within[player]) * digit ** (self.size - 1 - t))

        placed = _best(self.size, cols, weight)
        assert placed is not None
        return {sid: placed[t] for t, sid in enumerate(self.slots)}

    def xi(self, members: Collection[str]) -> XI:
        placement = self.place(members)
        vector = self.vector([placement[sid] for sid in self.slots])
        assert vector == self._vector
        return XI(placement, vector)

    # Ties.

    def _parts(self, members: frozenset[str], forced_in: frozenset[str],
               forced_out: frozenset[str], start: int) -> list[tuple]:
        """The parts of a part that hold the sets after ``members`` in step 2's order. The part
        has decided every player below rank ``start``; for each member from ``start`` on, one
        part holds the sets that agree with ``members`` on every lower shirt number and leave
        him out. Each part's sets all come after the next part's, so they are returned in
        ascending order and the last holds the next sets (a lexicographic search)."""
        parts = []
        ranks = sorted(self.rank[player] for player in members)
        for r in ranks:
            if r < start:
                continue
            player = self.players[r]
            if player in self.locked:
                continue
            kept = forced_in | {self.players[q] for q in ranks if start <= q < r}
            dropped = (forced_out | {player}
                       | {self.players[q] for q in range(start, r)
                          if self.players[q] not in members})
            later = sum(1 for q in range(r + 1, self.count)
                        if self.players[q] not in self.out)
            if len(kept) + later >= self.size:
                parts.append((frozenset(kept), frozenset(dropped), r + 1))
        return parts

    def alternatives(self, k: int) -> tuple[XI, ...]:
        first = self.first()
        if first is None or k <= 0:
            return ()
        found: list[XI] = []
        stack = self._parts(frozenset(first), frozenset(), frozenset(), 0)
        while stack and len(found) < k:
            forced_in, forced_out, start = stack.pop()
            members = self.best_in(forced_in, forced_out)
            if members is None:
                continue
            found.append(self.xi(members))
            stack.extend(self._parts(members, forced_in, forced_out, start))
        return tuple(found)

    def membership(self) -> Membership:
        first = self.first()
        if first is None:
            return Membership((), ())
        chosen = set(first)
        every, possible, not_every = set(), set(chosen), set()
        for player in sorted(chosen, key=self.shirts.__getitem__):
            if player in self.locked:
                every.add(player)
                continue
            if player in not_every:
                continue
            other = self.best_in((), (player,))
            if other is None:
                every.add(player)
            else:
                possible |= other
                not_every |= chosen - other
        for player in self.players:
            if player in possible or player in self.out:
                continue
            if all(self.allowed(t, player) is None for t in range(self.size)):
                continue
            other = self.best_in((player,), ())
            if other is not None:
                possible |= other
        some = possible - every
        return Membership(tuple(sorted(every, key=self.shirts.__getitem__)),
                          tuple(sorted(some, key=self.shirts.__getitem__)))

    # Conflicts.

    def _declared(self) -> list[Declaration]:
        """The reader's declarations in declared order: locks by slot order, then unavailable
        players by shirt number (one no list names last, by id)."""
        locks = [Declaration("lock", player, sid) for sid, player in self.locks.items()]
        outs = [Declaration("out", player) for player in self.out]
        return (sorted(locks, key=lambda declaration: self.at[declaration.slot])
                + sorted(outs, key=lambda declaration: (declaration.player not in self.shirts,
                                                        self.shirts.get(declaration.player, 0),
                                                        declaration.player)))

    def _charges(self) -> dict[Declaration, int]:
        """What dropping each declaration costs a repair: one whole number per declaration,
        internal like the solver's weights and never served. Summed over a set, smaller comes
        first, in this declared order: the fewest declarations; then the fewest locks (the
        reader's locks are kept where as few will do); then the set holding the earliest
        declaration, in declared order, that only one of two sets holds."""
        declared = self._declared()
        n = len(declared)
        unit = 1 << n                 # above any sum of the declared-order bits
        one = unit * (n + 2)          # above any count of locks with those bits
        return {declaration: one + (unit if declaration.kind == "lock" else 0)
                - (1 << (n - 1 - i)) for i, declaration in enumerate(declared)}

    def _sorted(self, chosen: Collection[Declaration]) -> tuple[Declaration, ...]:
        place = {declaration: i for i, declaration in enumerate(self._declared())}
        return tuple(sorted(chosen, key=place.__getitem__))

    def avail(self, removed: Collection[Declaration] = ()) -> list[set[str]]:
        """Each slot's eligible players once the declarations in ``removed`` are dropped."""
        gone = set(removed)
        locks = {sid: player for sid, player in self.locks.items()
                 if Declaration("lock", player, sid) not in gone}
        locked = {player: sid for sid, player in locks.items()}
        out = {player for player in self.out if Declaration("out", player) not in gone}
        found = []
        for sid in self.slots:
            if sid in locks:
                found.append(set() if locks[sid] in out else {locks[sid]})
            else:
                found.append({player for player in self.levels[sid]
                              if player not in out and player not in locked})
        return found

    def _fewest_nonempty(self, holes: Sequence[int]) -> tuple[Declaration, ...]:
        """The fewest declarations whose removal leaves every slot an eligible player (PLAN
        6.2's words), first in ``_charges``' order among as few; ``()`` where no removal is
        enough.

        Exact, and bounded: a set cover over the empty slots, at most eleven, so at most
        2 ** 11 states. Dropping declarations only ever adds players to a slot, so a set works
        when each empty slot gains one, in one of two ways: its locked player is made
        available and the lock kept (one declaration); or a player eligible there, where no
        one else is locked, is set free: made available and unlocked from wherever he is
        locked, as his declarations require. Dropping a lock while its player stays
        unavailable is never needed: making him available instead is as few, fills the same
        slots and keeps the lock. The moves of a set share no declaration, so a set's charge
        is the sum of its moves'."""
        charge = self._charges()
        bit = {t: 1 << i for i, t in enumerate(holes)}
        moves: list[tuple[int, frozenset[Declaration]]] = []
        for t in holes:
            sid = self.slots[t]
            if sid in self.locks:
                moves.append((bit[t], frozenset({Declaration("out", self.locks[sid])})))
        for player in self.players:
            freed = set()
            if player in self.out:
                freed.add(Declaration("out", player))
            if player in self.locked:
                freed.add(Declaration("lock", player, self.locked[player]))
            covers = 0
            for t in holes:
                sid = self.slots[t]
                if player in self.levels[sid] and self.locks.get(sid, player) == player:
                    covers |= bit[t]
            if freed and covers:
                moves.append((covers, frozenset(freed)))
        priced = [(covers, sum(charge[d] for d in chosen), chosen) for covers, chosen in moves]
        full = (1 << len(holes)) - 1
        best: list[tuple[int, int, int] | None] = [None] * (full + 1)   # (charge, from, move)
        best[0] = (0, 0, -1)
        for mask in range(full):
            here = best[mask]
            if here is None:
                continue
            for index, (covers, cost, _) in enumerate(priced):
                after = mask | covers
                if after != mask and (best[after] is None
                                      or here[0] + cost < best[after][0]):
                    best[after] = (here[0] + cost, mask, index)
        if best[full] is None:
            return ()
        chosen: set[Declaration] = set()
        mask = full
        while mask:
            _, mask, index = best[mask]
            chosen |= priced[index][2]
        return self._sorted(chosen)

    def _fewest_freeing(self) -> tuple[Declaration, ...]:
        """The fewest declarations whose removal makes an XI possible, first in ``_charges``'
        order among as few; ``()`` where no removal is enough. Exact: a minimum-charge
        assignment where giving slot ``t`` a player charges ``t``'s lock where someone else
        is locked there, and his unavailability where he has it. A lock is charged only at
        its slot, which every XI fills, and a player at the one slot he takes, so each
        dropped declaration is charged once."""
        charge = self._charges()

        def weight(t: int, player: str) -> int | None:
            sid = self.slots[t]
            if player not in self.levels[sid]:
                return None
            cost = 0
            if sid in self.locks and self.locks[sid] != player:
                cost += charge[Declaration("lock", self.locks[sid], sid)]
            if player in self.out:
                cost += charge[Declaration("out", player)]
            return -cost

        placed = _best(self.size, list(self.players), weight)
        if placed is None:
            return ()
        dropped = set()
        for t, player in enumerate(placed):
            sid = self.slots[t]
            if sid in self.locks and self.locks[sid] != player:
                dropped.add(Declaration("lock", self.locks[sid], sid))
            if player in self.out:
                dropped.add(Declaration("out", player))
        return self._sorted(dropped)

    def conflict(self) -> Conflict | None:
        avail = self.avail()
        if _matching(avail) == self.size:
            return None
        empty = tuple(sid for sid, a in zip(self.slots, avail, strict=True) if not a)
        short, pool = (), ()
        for k in range(1, self.size + 1):
            for chosen in combinations(range(self.size), k):
                shared = set().union(*(avail[t] for t in chosen))
                if len(shared) < k:
                    short = tuple(self.slots[t] for t in chosen)
                    pool = tuple(sorted(shared, key=self.shirts.__getitem__))
                    break
            if short:
                break
        holes = [t for t, a in enumerate(avail) if not a]
        return Conflict(empty, self._fewest_nonempty(holes) if holes else (), short, pool,
                        self._fewest_freeing())


def pick(slots: Sequence[Slot],
         levels: Mapping[str, Mapping[str, int]],
         shirts: Mapping[str, int],
         locks: Mapping[str, str] | None = None,
         out: Collection[str] = frozenset()) -> Pick | Conflict:
    """The XI that comes first in PLAN 6.2's order, or the ``Conflict`` that stops every XI.

    ``levels`` maps each slot id to its eligible players' levels (>= 1); a player not listed
    at a slot may not take it. ``shirts`` gives every listed player's (unique) shirt number.
    ``locks`` puts a player in a slot (he must be eligible there, and in one slot only);
    ``out`` players are never picked. A malformed call raises ``ValueError``."""
    problem = _Problem(slots, levels, shirts, dict(locks or {}), out)
    conflict = problem.conflict()
    if conflict is not None:
        return conflict
    first = problem.first()
    assert first is not None
    xi = problem.xi(first)
    found = Pick(xi.placement, xi.vector)
    object.__setattr__(found, "_problem", problem)   # not a field (Pick's docstring)
    return found
