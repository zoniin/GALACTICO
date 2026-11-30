"""E-14, the lineup builder's agreement with who played: the pipeline (REC 6.4, 6.5).

**Claim.** Given one club season as a ``Season`` record (its squad, and its competitive matches
in order, each with who appeared, who was named, who started where the source says, and the
goals), this module replays the shipped lineup builder at each decision and counts how many of
its eleven picks appeared (``A_k``), were named (``N_k``) and, where the source records starters,
started (``S_k``), beside the protocol's baselines, and grades them with the protocol's fixed
vocabulary. Every rule here is the registered protocol's (``experiments/preregistered/
E-14-builder-agreement/``); the constants below are its frozen config, and the runner refuses
to execute when the two differ.

- *The builder is the product's.* Each pick is ``builder.criteria``' preset lists, read by
  ``builder.assign.levels_for`` and solved by ``builder.assign.pick``, the functions the page
  calls. This module adds no ordering of its own: it derives the facts the presets read, as of
  the day before each decision (R9), by the catalogue's definitions (REC 2.2).
- *The random draw is exact.* ``random_draw`` is the mean of ``|X ∩ appeared|`` over every XI
  that gives each slot one player of its pool, no player twice, each such XI counted once:
  two dynamic programmes over the 2^11 sets of filled slots, in whole numbers, as a
  ``Fraction``. Nothing is sampled.
- *The verdicts are a fixed vocabulary* (part B): ``AGREES_MORE``, ``NO_DIFFERENCE``,
  ``AGREES_LESS`` by an exact two-sided sign test at 1/20, ties dropped, and ``INCONCLUSIVE``
  below ten untied matches.
- *Part B is information-matched* (``season_from_archive``): only the fact types the free
  2026/27 route gives reach the record. Minutes, substitution times and every event measure are
  never read; listed position is reduced to the squad group.

**Non-claim.** Agreement with who played is a sanity check of the machinery, never a measure of
the picks: it is not a prediction, not a quality and not the manager's choice. ``A_k`` counts
substitutes, so it bounds the starters from above. Nothing here combines two facts into one
number per player: the facts are counts, the lists are the builder's lexicographic levels, and
the only arithmetic is over matches (means of counts) and over XIs (the random draw).

**Orders.** Decisions by match day. Report rows: presets in menu order (``criteria.PRESETS``),
then the baselines in ``BASELINES`` order. Players only ever as sets; no list of players leaves
this module in any order.

This is research code (``tests/test_research_firewall.py``): no product module imports it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from math import comb, floor

from ..match_centre.builder.assign import Conflict, Facts, formation_slots, levels_for, pick
from ..match_centre.builder.criteria import PRESETS
from ..match_centre.feed import FeedError
from ..match_centre.season.goals import madrid_side
from ..match_centre.season.revisions import fixture
from ..match_centre.season.wiki_season import title_key
from ..match_centre.studio import FORMATIONS, GROUPS, propose

__all__ = [
    "AGREEMENT_VERSION", "EXPERIMENT", "FIRST_DECISION", "FORMATION", "MENU", "ARMS",
    "PRIMARY_ARM", "UNAVAILABLE", "LOAD_DAYS", "RECENT_WINDOW", "ALPHA", "MIN_UNTIED",
    "VERDICTS", "BANDS", "BASELINES", "FACT_KINDS", "INFORMATION_MATCHING", "E06_WINDOW",
    "E06_PUBLISHED", "TEAMS", "COMMITTABLE", "frozen_config",
    "Player", "Game", "Season", "Choice", "offered_presets", "frozen_presets", "fact_keys",
    "decisions", "counted", "candidates", "earlier", "facts_before", "builder_choice",
    "random_draw", "lineup_xi", "frequent_xi", "previous_starters", "sign_test", "verdict",
    "run_part_a", "run_part_b", "split_for_commit", "about_lines", "digest",
    "season_from_archive", "season_from_catalog", "band_of_place", "table_places",
]

AGREEMENT_VERSION = "e14-builder-agreement-v1"
EXPERIMENT = "E-14"

FIRST_DECISION = 7
"""The first decision is a club's 7th competitive match of the season: the first with six
earlier ones (REC 6.4)."""
FORMATION = "4-3-3"
"""The fixed formation of the first arm, Lineup's default."""
MENU: tuple[str, ...] = tuple(FORMATIONS)
"""The formation menu the default rule compares, in its order (4-3-3, 4-2-3-1, 4-4-2,
3-5-2): a level count goes to the earlier shape."""
FORMATION_RULE = "most_first_choices"
UNAVAILABLE = ("none", "not_named_previous")
"""Arm 1: no one unavailable. Arm 2: every candidate the previous match's matchday squad did
not name is unavailable."""
ARMS: tuple[tuple[str, str], ...] = (
    (FORMATION, "none"), (FORMATION, "not_named_previous"),
    (FORMATION_RULE, "none"), (FORMATION_RULE, "not_named_previous"),
)
"""Part A's four arms, (formation, unavailable), in report order; the first is primary."""
PRIMARY_ARM = ARMS[0]
LOAD_DAYS = 14
RECENT_WINDOW = 6
"""Baseline (iii): the eleven most frequent appearers in the previous six matches."""
ALPHA = Fraction(1, 20)
MIN_UNTIED = 10
VERDICTS = ("AGREES_MORE", "NO_DIFFERENCE", "AGREES_LESS", "INCONCLUSIVE")
BANDS = ("places_1_6", "places_7_below", "champions_league")
"""The opponent's part of the table before a match: a league club placed 1 to 6 (a club level
on points, goal difference and goals scored with the 6th counts as 6th), placed 7 or below, or
a Champions League opponent. Any other match has no band."""
E06_WINDOW = date(2018, 3, 1)
"""Part B's second window: E-06's, Madrid's matches since 1 March 2018."""
E06_PUBLISHED = {"requirement_overlap": "6.00", "minutes_overlap": "6.83"}
"""E-06's published means on that window (docs/research/E-06-lineup-requirements.md): part B
runs only where its harness, re-run first, gives them again to two decimals."""
TEAMS = {"football_data_org": 86, "pappalardo": 675}
"""Real Madrid's id in each source the two parts read."""

BASELINES = ("season_apps", "frequent_6", "previous_starters", "prior_minutes")
"""The baseline rows in report order. ``season_apps`` is today's Lineup key (most appearances
per squad group, ``studio.propose`` at 4-3-3); ``frequent_6`` the eleven most frequent
appearers in the previous six matches; ``previous_starters`` the previous match's starters
(part B only); ``prior_minutes`` E-06's prior-minutes XI, computed by its harness and handed in
(part B only). The random draw is paired with every row instead of being one."""

FACT_KINDS = ("appearances", "named", "goals", "bands", "started")
"""What a season record states, each kind from one source (``Season.sources``)."""

INFORMATION_MATCHING: tuple[str, ...] = (
    "Only the fact types the free 2026/27 route gives reach the record: appearances per "
    "competition, goals, appeared in each match, named in the matchday squad, and the squad "
    "group.",
    "Appeared: the starting eleven and every player the substitution list brings on.",
    "Named: the starting eleven and the bench, as the source's own match record lists them.",
    "Goals: the source's per-player goals in its own match record, own goals excluded; an "
    "unused substitute's entry is not read.",
    "Listed position is reduced to the squad group: no player has a listed position, so every "
    "eligible player is in the same line as the slot.",
    "No minutes, no substitution times and no event measure are read, though the archive "
    "has them.",
    "The squad at a decision is the players named for the club before that day; the tie key, "
    "which the archive has no shirt number for, is the provider's player id.",
    "The archive holds league matches only, so every competition is La Liga and the window "
    "of the 14 days before kick-off sees league matches only.",
)


# ------------------------------------------------------------------------------ the record


@dataclass(frozen=True)
class Player:
    id: str
    shirt: int                         # the tie key: unique within a season
    group: str | None                  # GK, DF, MF or FW
    positions: tuple[str, ...] = ()    # listed positions, in listed order
    short: str = ""
    known_from: date | None = None     # a candidate only at decisions after this day

    def __post_init__(self) -> None:
        if self.group is not None and self.group not in GROUPS:
            raise ValueError(f"{self.id}: a squad group is one of {GROUPS}")


@dataclass(frozen=True)
class Game:
    """One of the club's competitive matches, as the record states it."""

    key: str
    day: date                          # the calendar day decisions compare (R9)
    competition: str                   # a slug
    venue: str                         # "home" or "away"
    opponent: str
    band: str | None = None            # BANDS, before this match's day
    appeared: frozenset[str] = frozenset()
    unknown: frozenset[str] = frozenset()      # players not attributable in it
    attributable: bool = True                  # the source's match check passed
    extra: Mapping[str, int] = field(default_factory=dict)
    """Season-count units the source does not attribute to a match, credited here (the
    snapshot after this match holds them); always this match's competition."""
    named: frozenset[str] | None = None        # None: not known
    started: frozenset[str] | None = None      # None: not known (part A always)
    goals: Mapping[str, int] | None = None     # None: the match's goals are not known
    kickoff: str | None = None                 # ISO UTC
    saved: str | None = None                   # when the source's snapshot after it was saved

    def __post_init__(self) -> None:
        if self.venue not in ("home", "away"):
            raise ValueError(f"{self.key}: a venue is home or away")
        if self.band is not None and self.band not in BANDS:
            raise ValueError(f"{self.key}: a band is one of {BANDS}")


@dataclass(frozen=True)
class Season:
    label: str
    squad: tuple[Player, ...]
    games: tuple[Game, ...]
    sources: Mapping[str, str]          # FACT_KINDS -> provider id
    before: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    """Each player's count before the season's first match, by competition (normally none)."""
    rowed: frozenset[str] | None = None
    """The players the source's appearance table has a row for (``None``: every player). A
    player without one has no appearance or season-goal fact (missing, never 0)."""
    unjoined: frozenset[str] = frozenset()
    """The players the matchday squads' source does not name (no id joins him): his named
    facts are missing."""

    def __post_init__(self) -> None:
        days = [game.day for game in self.games]
        if days != sorted(days) or len(set(days)) != len(days):
            raise ValueError("a season's games are in day order, one a day")
        shirts = [player.shirt for player in self.squad]
        if len(set(shirts)) != len(shirts):
            raise ValueError("shirt numbers are unique within a season")
        ids = [player.id for player in self.squad]
        if len(set(ids)) != len(ids):
            raise ValueError("a player is in the squad once")
        unknown = set(self.sources) - set(FACT_KINDS)
        if unknown:
            raise ValueError(f"unknown fact kinds: {sorted(unknown)}")


# ------------------------------------------------------------------------------ presets


def offered_presets() -> tuple[str, ...]:
    """The presets the builder offers, in menu order (a withdrawn one, B14's Experience, is
    reported as withdrawn and never run)."""
    return tuple(pid for pid, preset in PRESETS.items() if not preset.withdrawn)


def frozen_presets() -> dict[str, dict]:
    """The presets as the protocol freezes them: every preset in menu order, its label, its
    withdrawn line, and each family's tokens in canonical form. The runner refuses to execute
    when this differs from the registered config's ``presets``."""
    return {pid: {"label": preset.label, "withdrawn": preset.withdrawn,
                  "lists": {family: [token.text for token in tokens]
                            for family, tokens in preset.lists.items()}}
            for pid, preset in PRESETS.items()}


def frozen_config() -> dict:
    """Every rule this module holds that the protocol freezes, as the registered config's
    ``frozen`` block must hold it: the runner refuses to execute where the two differ."""
    return {
        "experiment": EXPERIMENT, "version": AGREEMENT_VERSION,
        "first_decision": FIRST_DECISION, "formation": FORMATION,
        "formation_rule": FORMATION_RULE, "menu": list(MENU),
        "slots": {shape: [slot.id for slot in formation_slots(shape)] for shape in MENU},
        "arms": [list(arm) for arm in ARMS], "primary_arm": list(PRIMARY_ARM),
        "graded_arms": [list(arm) for arm in ARMS if arm[1] == "none"],
        "load_days": LOAD_DAYS, "recent_window": RECENT_WINDOW,
        "alpha": _exact(ALPHA), "min_untied": MIN_UNTIED, "verdicts": list(VERDICTS),
        "verdict_outcome": "started", "verdict_reference": "season_apps",
        "bands": list(BANDS), "baselines": list(BASELINES), "fact_kinds": list(FACT_KINDS),
        "fact_keys": list(fact_keys()), "e06_window": E06_WINDOW.isoformat(),
        "e06_published": dict(E06_PUBLISHED), "teams": dict(TEAMS),
        "committable_sources": sorted(COMMITTABLE),
        "information_matching": list(INFORMATION_MATCHING),
        "presets": frozen_presets(),
    }


def fact_keys() -> tuple[str, ...]:
    """Every fact key an offered preset reads (``pos`` is a class, not a fact), sorted."""
    return tuple(sorted({token.key for pid in offered_presets()
                         for tokens in PRESETS[pid].lists.values() for token in tokens
                         if token.id != "pos"}))


def _reads(preset: str) -> set[str]:
    """The fact kinds a preset reads beyond appearances."""
    ids = {token.id for tokens in PRESETS[preset].lists.values() for token in tokens}
    kinds = {"appearances"}
    if ids & {"named", "named_last"}:
        kinds.add("named")
    if ids & {"goals", "goals_comp", "goals_last", "band_goals"}:
        kinds.add("goals")
    if ids & {"band_apps", "band_goals"}:
        kinds.add("bands")
    return kinds


# ------------------------------------------------------------------------------ facts


def decisions(season: Season) -> tuple[int, ...]:
    """The decisions: the index of every game from the ``FIRST_DECISION``-th on."""
    return tuple(range(FIRST_DECISION - 1, len(season.games)))


def counted(game: Game) -> bool:
    """Whether a decision's match is counted: the source attributes every appearance in it
    (its match check passed and no player's change across it is unattributable). A match
    that is not is excluded from every row, and the report counts it."""
    return game.attributable and not game.unknown


def earlier(season: Season, k: int) -> tuple[Game, ...]:
    """The games on days before game ``k``'s day (R9): the only ones its facts read."""
    day = season.games[k].day
    return tuple(game for game in season.games if game.day < day)


def candidates(season: Season, k: int) -> tuple[Player, ...]:
    """The squad players who may be picked at decision ``k``, in squad order."""
    day = season.games[k].day
    return tuple(p for p in season.squad if p.known_from is None or p.known_from < day)


_ROWED = frozenset({"apps", "apps_comp", "last", "load", "band_apps", "goals", "goals_comp"})
"""The facts read from the source's appearance table: missing for a player it has no row
for."""
_NAMED = frozenset({"named", "named_last"})


def _settled(pid: str, game: Game) -> bool:
    """Whether the source says whether he appeared in ``game``."""
    return game.attributable and pid not in game.unknown


def _appeared(pid: str, games: Iterable[Game]) -> int:
    return sum(1 for game in games if pid in game.appeared)


def _goals(pid: str, games: Iterable[Game]) -> int:
    return sum(game.goals.get(pid, 0) for game in games if game.goals is not None)


def _count(season: Season, pid: str, games: Iterable[Game], competition: str | None) -> int:
    """His appearance count in the source's table as of these games: attributed appearances,
    units not attributable to a match, and his count before the season's first match."""
    kept = [g for g in games if competition is None or g.competition == competition]
    before = season.before.get(pid, {})
    start = sum(before.values()) if competition is None else before.get(competition, 0)
    return start + _appeared(pid, kept) + sum(g.extra.get(pid, 0) for g in kept)


def facts_before(season: Season, k: int) -> dict[str, Facts]:
    """Each candidate's facts as of the day before decision ``k``, by the catalogue's
    definitions, keyed as the builder's tokens read them (``fact_keys``). A fact the record
    cannot state is missing (``None``), never 0 (R8)."""
    fixture = season.games[k]
    games = earlier(season, k)
    last = games[-1] if games else None
    start = fixture.day - timedelta(days=LOAD_DAYS)
    load = [g for g in games if g.day >= start]
    in_comp = [g for g in games if g.competition == fixture.competition]
    banded = [g for g in games if fixture.band is not None and g.band == fixture.band]
    keys = fact_keys()
    found: dict[str, Facts] = {}
    for player in candidates(season, k):
        pid = player.id
        rowed = season.rowed is None or pid in season.rowed
        joined = pid not in season.unjoined
        values: dict[str, int | bool | None] = {}
        for key in keys:
            name, _, window = key.partition("@")
            span = games[-int(window):] if window else games
            if (not rowed and name in _ROWED) or (not joined and name in _NAMED):
                value = None
            elif name == "apps":
                value = _count(season, pid, games, None)
            elif name == "apps_comp":
                value = _count(season, pid, games, fixture.competition)
            elif name == "last":
                value = _appeared(pid, span)
            elif name == "named":
                known = [g for g in span if g.named is not None]
                value = sum(1 for g in known if pid in g.named) if known else None
            elif name == "named_last":
                value = None if last is None or last.named is None else pid in last.named
            elif name == "load":
                value = (None if any(not _settled(pid, g) for g in load)
                         else _appeared(pid, load))
            elif name == "goals":
                value = _goals(pid, games)
            elif name == "goals_comp":
                value = _goals(pid, in_comp)
            elif name == "goals_last":
                value = _goals(pid, span)
            elif name == "band_apps":
                value = None if fixture.band is None else _appeared(pid, banded)
            elif name == "band_goals":
                value = None if fixture.band is None else _goals(pid, banded)
            else:
                raise ValueError(f"the protocol defines no fact {key!r}")
            values[key] = value
        found[pid] = Facts(player.group, player.positions, values)
    return found


# ------------------------------------------------------------------------------ the picks


@dataclass(frozen=True)
class Choice:
    """One row's XI at one decision: the formation, the eleven as a set, and each slot's pool
    (its eligible available players), or why there is none."""

    formation: str | None
    players: frozenset[str] | None
    pools: Mapping[str, frozenset[str]] | None = None
    reason: str | None = None          # "no_xi" (a conflict) or "not_known"


def _unavailable(season: Season, k: int, arm: str) -> frozenset[str] | None:
    """The unavailable players of an arm at decision ``k``; ``None`` where the arm cannot be
    computed (the previous match's matchday squad is not known)."""
    if arm == "none":
        return frozenset()
    if arm != "not_named_previous":
        raise ValueError(f"unknown unavailability arm {arm!r}")
    games = earlier(season, k)
    if not games or games[-1].named is None:
        return None
    return frozenset(p.id for p in candidates(season, k) if p.id not in games[-1].named)


def _padded(vector: Sequence[int], length: int) -> tuple[int, ...]:
    return tuple(vector) + (0,) * (length - len(vector))


def _solve(facts: Mapping[str, Facts], shirts: Mapping[str, int], preset: str,
           formation: str, out: frozenset[str]):
    slots = formation_slots(formation)
    levels = levels_for(facts, PRESETS[preset].lists, slots, out=out)
    found = pick(slots, levels, shirts, out=out)
    if isinstance(found, Conflict):
        return None
    pools = {slot: frozenset(p for p in lv if p not in out) for slot, lv in levels.items()}
    return found, pools


def builder_choice(season: Season, k: int, preset: str, formation: str, arm: str, *,
                   facts: Mapping[str, Facts] | None = None) -> Choice:
    """The builder's XI at decision ``k``: ``preset``'s lists over the facts before the day,
    ``formation`` fixed or chosen by the default rule (``FORMATION_RULE``: the shape whose XI
    has the most positions with the first player on their list, by the full level vector, a
    level count to the earlier shape in ``MENU``), no locks, the arm's unavailable players."""
    out = _unavailable(season, k, arm)
    if out is None:
        return Choice(None, None, reason="not_known")
    facts = facts_before(season, k) if facts is None else facts
    shirts = {p.id: p.shirt for p in candidates(season, k)}
    shapes = MENU if formation == FORMATION_RULE else (formation,)
    solved = [(shape, _solve(facts, shirts, preset, shape, out)) for shape in shapes]
    solved = [(shape, found) for shape, found in solved if found is not None]
    if not solved:
        return Choice(None, None, reason="no_xi")
    length = max(len(found[0].vector) for _, found in solved)
    shape, (xi, pools) = max(solved, key=lambda item: (_padded(item[1][0].vector, length),
                                                        -shapes.index(item[0])))
    return Choice(shape, frozenset(xi.placement.values()), pools)


def random_draw(slots: Sequence[str], pools: Mapping[str, Collection[str]],
                appeared: Collection[str]) -> Fraction | None:
    """The mean of ``|X ∩ appeared|`` over every XI ``X`` that gives each slot one player of
    its pool, no player twice (each such XI once), exactly; ``None`` where there is none.

    ``prefix[i][m]`` counts the ways the first ``i`` players (in id order) fill exactly the
    slots of mask ``m``, each used at most once, and ``suffix[i][m]`` the ways the players from
    ``i`` on do. The XIs without player ``i`` are ``Σ_m prefix[i][m] · suffix[i+1][full ^ m]``,
    so each player's share of the XIs is exact, and the mean is the sum of the appeared
    players' shares."""
    players = sorted(set().union(*(set(pool) for pool in pools.values())))
    where = {slot: n for n, slot in enumerate(slots)}
    if set(pools) != set(where):
        raise ValueError("a pool for every slot")
    full = (1 << len(slots)) - 1
    bits = [[where[slot] for slot in slots if player in pools[slot]] for player in players]

    def step(counts: list[int], free: list[int]) -> list[int]:
        new = counts[:]
        for mask, ways in enumerate(counts):
            if ways:
                for bit in free:
                    if not mask >> bit & 1:
                        new[mask | 1 << bit] += ways
        return new

    empty = [1] + [0] * full
    prefix = [empty]
    for free in bits:
        prefix.append(step(prefix[-1], free))
    suffix = [empty]
    for free in reversed(bits):
        suffix.append(step(suffix[-1], free))
    suffix.reverse()                     # suffix[i]: the players from i on
    xis = prefix[-1][full]
    if xis == 0:
        return None
    mean = Fraction(0)
    for i, player in enumerate(players):
        if player not in appeared:
            continue
        without = sum(ways * suffix[i + 1][full ^ mask]
                      for mask, ways in enumerate(prefix[i]) if ways)
        mean += Fraction(xis - without, xis)
    return mean


def lineup_xi(season: Season, k: int, *, facts: Mapping[str, Facts] | None = None
              ) -> frozenset[str] | None:
    """Baseline (ii), today's Lineup key: ``studio.propose`` at 4-3-3, each candidate with his
    appearances in all competitions before the day. ``None`` where the squad is too short."""
    facts = facts_before(season, k) if facts is None else facts
    players = [{"id": p.id, "name": p.short or p.id, "short": p.short or p.id,
                "number": p.shirt, "group": p.group, "apps": facts[p.id].values["apps"]}
               for p in candidates(season, k) if p.group is not None]
    try:
        xi, _ = propose(players, FORMATION)
    except FeedError:
        return None
    return frozenset(xi)


def frequent_xi(season: Season, k: int) -> frozenset[str] | None:
    """Baseline (iii): the eleven candidates who appeared in most of the previous six
    matches, a tie at the cut to the lower shirt number. Only the eleven count: ``A_k`` does
    not depend on where they stand."""
    games = earlier(season, k)[-RECENT_WINDOW:]
    order = sorted(candidates(season, k), key=lambda p: (-_appeared(p.id, games), p.shirt))
    return frozenset(p.id for p in order[:11]) if len(order) >= 11 else None


def previous_starters(season: Season, k: int) -> frozenset[str] | None:
    """The previous match's starters, where the source records them (part B)."""
    games = earlier(season, k)
    return games[-1].started if games else None


# ------------------------------------------------------------------------------ grading


def sign_test(differences: Iterable[int]) -> tuple[int, int, int, Fraction]:
    """(untied, more, less, p): the exact two-sided sign test on per-match differences, ties
    dropped. ``p = min(1, 2 · Σ_{i ≤ min(more, less)} C(n, i) / 2^n)``."""
    values = list(differences)
    more = sum(1 for d in values if d > 0)
    less = sum(1 for d in values if d < 0)
    n = more + less
    if n == 0:
        return 0, 0, 0, Fraction(1)
    tail = sum(comb(n, i) for i in range(min(more, less) + 1))
    return n, more, less, min(Fraction(1), Fraction(2 * tail, 2 ** n))


def verdict(differences: Iterable[int]) -> dict:
    """The fixed vocabulary for one preset against ``season_apps``: INCONCLUSIVE below
    ``MIN_UNTIED`` untied matches; else AGREES_MORE or AGREES_LESS where ``p ≤ ALPHA`` (the
    side with more matches), else NO_DIFFERENCE."""
    n, more, less, p = sign_test(differences)
    if n < MIN_UNTIED:
        word = "INCONCLUSIVE"
    elif p <= ALPHA:
        word = "AGREES_MORE" if more > less else "AGREES_LESS"
    else:
        word = "NO_DIFFERENCE"
    return {"verdict": word, "untied": n, "more": more, "less": less, "p": _exact(p)}


def _exact(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}" if value.denominator != 1 else str(
        value.numerator)


def _decimal(value: Fraction) -> str:
    """Two decimals, half away from zero (a report figure; the exact value is beside it)."""
    sign = "-" if value < 0 else ""
    hundredths = floor(abs(value) * 100 + Fraction(1, 2))
    return f"{sign}{hundredths // 100}.{hundredths % 100:02d}"


def _summary(values: Sequence[Fraction | int | None]) -> dict:
    kept = [Fraction(v) for v in values if v is not None]
    if not kept:
        return {"mean": None, "exact": None, "matches": 0}
    mean = sum(kept, Fraction(0)) / len(kept)
    return {"mean": _decimal(mean), "exact": _exact(mean), "matches": len(kept)}


def _intersect(players: frozenset[str] | None, found: frozenset[str] | None) -> int | None:
    return None if players is None or found is None else len(players & found)


# ------------------------------------------------------------------------------ the runs


class _Run:
    """One run's caches: each decision's facts (they do not depend on the arm or the preset)
    and each random draw (a slot's pool depends on the formation and the unavailable players,
    never on the criteria)."""

    def __init__(self, season: Season) -> None:
        self.season = season
        self._facts: dict[int, dict[str, Facts]] = {}
        self._draws: dict[tuple, Fraction | None] = {}

    def facts(self, k: int) -> dict[str, Facts]:
        if k not in self._facts:
            self._facts[k] = facts_before(self.season, k)
        return self._facts[k]

    def draw(self, k: int, choice: Choice, outcome: str, found: frozenset[str]
             ) -> Fraction | None:
        pools = tuple(sorted((slot, tuple(sorted(pool)))
                             for slot, pool in (choice.pools or {}).items()))
        key = (k, choice.formation, pools, outcome)
        if key not in self._draws:
            slots = [slot.id for slot in formation_slots(choice.formation)]
            self._draws[key] = random_draw(slots, choice.pools, found)
        return self._draws[key]


def _decision_rows(season: Season, only: Sequence[int]) -> list[dict]:
    rows = []
    for k in only:
        game = season.games[k]
        before = earlier(season, k)
        late = bool(before and before[-1].saved and game.kickoff
                    and before[-1].saved >= game.kickoff)
        ids = {p.id for p in candidates(season, k)}
        row = {"k": k + 1, "day": game.day.isoformat(), "competition": game.competition,
               "counted": counted(game), "late": late,
               "candidates_appeared": len(ids & game.appeared) if counted(game) else None}
        if game.started is not None:
            row["candidates_started"] = len(ids & game.started) if counted(game) else None
        rows.append(row)
    return rows


def _row_reads(season: Season, kinds: Iterable[str]) -> list[str]:
    return sorted({season.sources[kind] for kind in kinds if kind in season.sources})


PAIRED = ("appeared", "started")
"""The outcomes a random draw is paired with: ``A_k`` (consequence 2) and ``S_k``."""


def _evaluate(run: _Run, choose: Callable[[int], Choice], outcomes: Sequence[str], *,
              paired: bool, only: Sequence[int]) -> dict:
    """One row over the decisions ``only``: each outcome's per-match values (``None`` where
    the match is not counted, its outcome is not known, or the row has no XI), their summary,
    and, for a preset, the random draw paired with it over the same matches."""
    season = run.season
    per: dict[str, list] = {name: [] for name in outcomes}
    draws: dict[str, list] = {name: [] for name in outcomes if paired and name in PAIRED}
    formations: list[str | None] = []
    reasons = {"no_xi": 0, "not_known": 0}
    for k in only:
        game = season.games[k]
        choice = choose(k)
        formations.append(choice.formation)
        if choice.players is None and counted(game):
            reasons[choice.reason or "not_known"] += 1
        sets = {"appeared": game.appeared, "named": game.named, "started": game.started}
        for name in outcomes:
            value = _intersect(choice.players, sets[name]) if counted(game) else None
            per[name].append(value)
            if name in draws:
                draws[name].append(None if value is None or choice.pools is None
                                   else run.draw(k, choice, name, sets[name]))
    row: dict = {}
    for name in outcomes:
        row[name] = {**_summary(per[name]), "values": per[name]}
        if name in draws:
            row[name]["random_draw"] = {**_summary(draws[name]),
                                        "values": [None if d is None else _exact(d)
                                                   for d in draws[name]]}
    if "appeared" in outcomes and "started" in outcomes:
        gaps = [None if a is None or s is None else a - s
                for a, s in zip(per["appeared"], per["started"], strict=True)]
        row["gap"] = {**_summary(gaps), "values": gaps}
    row.update(reasons)
    if paired:
        row["formations"] = formations
    return row


def _preset_rows(run: _Run, formation: str, arm: str, outcomes: Sequence[str],
                 only: Sequence[int]) -> list[dict]:
    rows = []
    for pid, preset in PRESETS.items():
        head = {"row": pid, "label": preset.label, "kind": "preset"}
        if preset.withdrawn:
            rows.append({**head, "withdrawn": preset.withdrawn})
            continue
        kinds = _reads(pid) | ({"named"} if arm != "none" else set())

        def choose(k: int, pid: str = pid) -> Choice:
            return builder_choice(run.season, k, pid, formation, arm, facts=run.facts(k))

        rows.append({**head, "reads": _row_reads(run.season, kinds),
                     **_evaluate(run, choose, outcomes, paired=True, only=only)})
    return rows


def _as_choice(players: frozenset[str] | None, reason: str) -> Choice:
    return Choice(FORMATION if players is not None else None, players,
                  reason=None if players is not None else reason)


def _baseline_rows(run: _Run, outcomes: Sequence[str], only: Sequence[int],
                   handed: Mapping[str, Mapping[str, frozenset[str] | None]], *,
                   part: str) -> list[dict]:
    season = run.season
    made: dict[str, tuple[Callable[[int], Choice], set[str]]] = {
        "season_apps": (lambda k: _as_choice(lineup_xi(season, k, facts=run.facts(k)),
                                             "no_xi"), {"appearances"}),
        "frequent_6": (lambda k: _as_choice(frequent_xi(season, k), "no_xi"),
                       {"appearances"}),
    }
    if part == "B":
        made["previous_starters"] = (lambda k: _as_choice(previous_starters(season, k),
                                                          "not_known"),
                                     {"appearances", "started"})
    for name, sets in handed.items():
        if name not in BASELINES or name in made:
            raise ValueError(f"no baseline {name!r} is handed in")
        made[name] = ((lambda k, sets=sets: _as_choice(sets.get(season.games[k].key),
                                                       "not_known")), {"appearances"})
    rows = []
    for name in BASELINES:
        if name in made:
            choose, kinds = made[name]
            rows.append({"row": name, "kind": "baseline", "reads": _row_reads(season, kinds),
                         **_evaluate(run, choose, outcomes, paired=False, only=only)})
    return rows


def _withdrawals(rows: Iterable[dict], arm: tuple[str, str]) -> list[dict]:
    """Consequence (2): a preset whose mean ``A_k`` is at or below the paired random draw's
    is withdrawn pending a defect investigation. It is read on the arms with no one marked
    unavailable (4-3-3 and the default formation rule): an arm that marks players unavailable
    can leave a slot's pool as small as its share of the eleven, where the pick and the draw
    are the same XI, so its rows are reported and not graded."""
    found = []
    for row in rows:
        if row.get("kind") != "preset" or "appeared" not in row:
            continue
        mean, draw = row["appeared"]["exact"], row["appeared"]["random_draw"]["exact"]
        if mean is not None and draw is not None and Fraction(mean) <= Fraction(draw):
            found.append({"row": row["row"], "label": row["label"], "formation": arm[0],
                          "unavailable": arm[1], "mean": row["appeared"]["mean"],
                          "random_draw": row["appeared"]["random_draw"]["mean"]})
    return found


def run_part_a(season: Season, *, handed: Mapping[str, Mapping] | None = None) -> dict:
    """E-14 part A on ``season``: every arm, every preset in menu order (the primary arm with
    the baselines), ``A_k`` and ``N_k`` per decision, the random draw paired with ``A_k``, and
    consequence (2)."""
    run = _Run(season)
    only = decisions(season)
    arms, withdrawn = [], []
    for formation, arm in ARMS:
        rows = _preset_rows(run, formation, arm, ("appeared", "named"), only)
        if (formation, arm) == PRIMARY_ARM:
            rows += _baseline_rows(run, ("appeared", "named"), only, handed or {}, part="A")
        if arm == "none":
            withdrawn += _withdrawals(rows, (formation, arm))
        arms.append({"formation": formation, "unavailable": arm, "rows": rows})
    listed = _decision_rows(season, only)
    return {
        "experiment": EXPERIMENT, "part": "A", "version": AGREEMENT_VERSION,
        "season": season.label, "sources": dict(sorted(season.sources.items())),
        "decisions": listed,
        "not_attributable": sum(1 for row in listed if not row["counted"]),
        "late": sum(1 for row in listed if row["late"]),
        "arms": arms, "withdrawn": withdrawn,
    }


def run_part_b(season: Season, *, handed: Mapping[str, Mapping] | None = None) -> dict:
    """E-14 part B on an information-matched archive season: the primary arm, ``S_k``,
    ``A_k`` and their gap per decision with the paired random draws, in two windows (from the
    7th match; E-06's, since 1 March 2018), each preset's verdict against ``season_apps`` on
    ``S_k``, and the harness's prior-minutes XIs where they are handed in."""
    run = _Run(season)
    formation, arm = PRIMARY_ARM
    every = decisions(season)
    since = tuple(k for k in every if season.games[k].day >= E06_WINDOW)
    windows = []
    for name, only in (("from_7th", every), ("since_2018_03_01", since)):
        rows = _preset_rows(run, formation, arm, ("started", "appeared"), only)
        rows += _baseline_rows(run, ("started", "appeared"), only, handed or {}, part="B")
        base = next(row for row in rows if row["row"] == "season_apps")["started"]["values"]
        verdicts = []
        for row in rows:
            if row.get("kind") == "preset" and "started" in row:
                pairs = [a - b for a, b in zip(row["started"]["values"], base, strict=True)
                         if a is not None and b is not None]
                verdicts.append({"row": row["row"], "label": row["label"], **verdict(pairs)})
        windows.append({"window": name, "decisions": _decision_rows(season, only),
                        "rows": rows, "verdicts": verdicts,
                        "withdrawn": _withdrawals(rows, PRIMARY_ARM)})
    return {"experiment": EXPERIMENT, "part": "B", "version": AGREEMENT_VERSION,
            "season": season.label, "sources": dict(sorted(season.sources.items())),
            "information_matching": list(INFORMATION_MATCHING), "windows": windows}


COMMITTABLE = frozenset({"wikipedia", "pappalardo"})
"""The sources whose derived figures may be committed (ROOT-DECISIONS, Phase L): Wikipedia
(CC BY-SA, credited) and the public archive (credited). A row that read anything else, and
every ``named`` outcome from another source, stays in the local results until the root
judges it within ADR-0036's reading."""

HELD_LOCALLY = ("This row read football-data.org’s facts; its figures are in the local "
                "results only.")


def split_for_commit(report: dict) -> tuple[dict, dict]:
    """(committable, local): the report with every row that read a source outside
    ``COMMITTABLE`` reduced to its name and ``HELD_LOCALLY``, every ``named`` outcome from such
    a source removed, and the withdrawals of the rows kept; and the whole report, for the local
    results file only."""
    local = json.loads(json.dumps(report))
    public = json.loads(json.dumps(report))
    named_elsewhere = report.get("sources", {}).get("named") not in COMMITTABLE

    def strip(rows: list[dict]) -> tuple[list[dict], set[str]]:
        kept, names = [], set()
        for row in rows:
            if row.get("reads") and not set(row["reads"]) <= COMMITTABLE:
                kept.append({key: row[key] for key in ("row", "label", "kind") if key in row}
                            | {"held_locally": HELD_LOCALLY})
                continue
            if named_elsewhere:
                row.pop("named", None)
            kept.append(row)
            names.add(row["row"])
        return kept, names

    shown: set[tuple[str, str, str]] = set()
    for arm in public.get("arms", []):
        arm["rows"], names = strip(arm["rows"])
        shown |= {(name, arm["formation"], arm["unavailable"]) for name in names}
    if "withdrawn" in public:
        public["withdrawn"] = [item for item in public["withdrawn"]
                               if (item["row"], item["formation"], item["unavailable"]) in shown]
    for window in public.get("windows", []):
        window["rows"], names = strip(window["rows"])
        window["withdrawn"] = [item for item in window["withdrawn"] if item["row"] in names]
        window["verdicts"] = [item for item in window["verdicts"] if item["row"] in names]
    return public, local


# ------------------------------------------------------------------------------ the About lines


ABOUT_DEFINITION = (
    "For each Real Madrid match from the 7th of the season on, the builder picked an XI in "
    "4-3-3 from the facts before that match’s day, with no one marked unavailable, and the "
    "count is how many of the 11 picks Wikipedia’s appearance table shows appearing in it.")
ABOUT_BOUND = ("Appearing includes coming on as a substitute, so the count is at least the "
               "number of picks who started; no free source says who started.")
ABOUT_DENIAL = ("Agreement with who played is not a measure of the picks, and it is not a "
                "prediction.")
ABOUT_ROW = ("{label}: {mean} of the 11 picks appeared, on average over {n} {matches}; an XI "
             "drawn at random from the same positions: {draw}.")
ABOUT_UNCOUNTED = ("{n} {matches} could not be counted: Wikipedia’s table does not attribute "
                   "every appearance in {them}.")
ABOUT_WITHDRAWN = ("{label} is withdrawn while a fault is looked for: its picks appeared no "
                   "more often than an XI drawn at random from the same positions.")
ABOUT_ARCHIVE = ("In a replay of 2017/18, where starters are known, the picks that appeared "
                 "exceeded the picks that started by {gap} per match on average.")
ABOUT_NOT_RUN = "This comparison has not been run yet: {reason}"


def _matches(n: int) -> str:
    return "match" if n == 1 else "matches"


def about_lines(part_a: dict | None, part_b: dict | None = None) -> list[str]:
    """Consequence (1): the sentences "About these numbers" prints, from the committable
    reports (``split_for_commit``). For part A: the definition, the bound, the denial, the
    primary arm's presets in menu order, the uncounted matches and any withdrawal. For part B:
    the gap of the default preset (Season use) from the 7th match, and the denial where part A
    has not printed it."""
    lines = [ABOUT_DEFINITION, ABOUT_BOUND, ABOUT_DENIAL] if part_a is not None else []
    if part_a is not None:
        primary = next(arm for arm in part_a["arms"]
                       if (arm["formation"], arm["unavailable"]) == PRIMARY_ARM)
        for row in primary["rows"]:
            if row.get("kind") != "preset" or "appeared" not in row:
                continue
            shown = row["appeared"]
            if shown["mean"] is None:
                continue
            lines.append(ABOUT_ROW.format(label=row["label"], mean=shown["mean"],
                                          n=shown["matches"], matches=_matches(shown["matches"]),
                                          draw=shown["random_draw"]["mean"]))
        uncounted = part_a["not_attributable"]
        if uncounted:
            lines.append(ABOUT_UNCOUNTED.format(n=uncounted, matches=_matches(uncounted),
                                                them="it" if uncounted == 1 else "them"))
        for item in part_a.get("withdrawn", []):
            if (item["formation"], item["unavailable"]) == PRIMARY_ARM:
                lines.append(ABOUT_WITHDRAWN.format(label=item["label"]))
    if part_b is not None:
        first = next(w for w in part_b["windows"] if w["window"] == "from_7th")
        row = next((r for r in first["rows"] if r["row"] == "season"), None)
        if row is not None and row.get("gap", {}).get("mean") is not None:
            lines.append(ABOUT_ARCHIVE.format(gap=row["gap"]["mean"]))
            if part_a is None:
                lines.append(ABOUT_DENIAL)
    return lines


def digest(report: dict) -> str:
    """sha256 of the report's canonical JSON: the determinism re-run compares it."""
    text = json.dumps(report, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------ tables


def table_places(results: Iterable[tuple[date, str, str, int, int]], day: date
                 ) -> dict[str, int]:
    """Each club's place in a league table before ``day``, from ``(day, home, away, home
    goals, away goals)`` results on earlier days: 3 points a win, 1 a draw; a club's place is
    one more than the clubs strictly ahead of it on (points, goal difference, goals scored),
    so level clubs share a place (``season.derive.table``'s rule). Before any result there is
    no place, so the opponent is in neither part (the builder's rule)."""
    results = list(results)
    if not any(when < day for when, *_ in results):
        return {}
    tally: dict[str, list[int]] = {}
    for when, home, away, hg, ag in results:
        for club in (home, away):
            tally.setdefault(club, [0, 0, 0])
        if when >= day:
            continue
        for club, scored, conceded in ((home, hg, ag), (away, ag, hg)):
            row = tally[club]
            row[0] += 3 if scored > conceded else 1 if scored == conceded else 0
            row[1] += scored - conceded
            row[2] += scored
    keys = {club: tuple(row) for club, row in tally.items()}
    return {club: 1 + sum(other > key for other in keys.values()) for club, key in keys.items()}


def band_of_place(place: int | None) -> str | None:
    """A league opponent's band from its place before the match."""
    if place is None:
        return None
    return "places_1_6" if place <= 6 else "places_7_below"


# ------------------------------------------------------------------------------ part B's record

_WYSCOUT_GROUP = {"GK": "GK", "DF": "DF", "MD": "MF", "FW": "FW"}


def _ids(entries: object) -> list[int]:
    return [int(entry["playerId"]) for entry in entries or [] if isinstance(entry, Mapping)]


def _whole(value: object) -> int | None:
    text = str(value).strip()
    return int(text) if text.isdecimal() else None


def season_from_archive(matches: Sequence[Mapping], groups: Mapping[int, str | None], *,
                        team: int, competition: str = "la-liga",
                        label: str = "2017/18") -> Season:
    """Part B's record, information-matched (``INFORMATION_MATCHING``), from the archive's
    own match records of one league (Wyscout's ``matches_<competition>.json`` rows: ``wyId``,
    ``dateutc``, ``status`` and ``teamsData``, each side with ``side``, ``score`` and its
    ``formation``: ``lineup``, ``bench`` and ``substitutions``) and each player's Wyscout role
    code (GK, DF, MD, FW). Days are the archive's UTC dates, the harness's cut-off rule
    (ADR-0014). Only the club ``team``'s matches become games; every played match of the
    league places the opponents. Substitution minutes are never read."""
    played = [m for m in matches if str(m.get("status", "Played")) == "Played"]
    results = []
    for match in played:
        sides = {int(k): v for k, v in (match.get("teamsData") or {}).items()}
        home = next((k for k, v in sides.items() if v.get("side") == "home"), None)
        away = next((k for k, v in sides.items() if v.get("side") == "away"), None)
        if home is None or away is None:
            continue
        hg, ag = _whole(sides[home].get("score")), _whole(sides[away].get("score"))
        if hg is None or ag is None:
            continue
        results.append((date.fromisoformat(str(match["dateutc"])[:10]), str(home), str(away),
                        hg, ag))
    own = sorted((m for m in played if str(team) in (m.get("teamsData") or {})),
                 key=lambda m: (str(m["dateutc"]), int(m["wyId"])))
    games, first_named = [], {}
    for match in own:
        day = date.fromisoformat(str(match["dateutc"])[:10])
        side = match["teamsData"][str(team)]
        other = next(k for k in match["teamsData"] if k != str(team))
        formation = side.get("formation") or {}
        lineup, bench = _ids(formation.get("lineup")), _ids(formation.get("bench"))
        subs = formation.get("substitutions")
        came_on = {int(s["playerIn"]) for s in subs if isinstance(s, Mapping)} if isinstance(
            subs, list) else set()
        played = {*lineup, *came_on}
        goals: dict[str, int] | None = {}
        for entry in [*(formation.get("lineup") or []), *(formation.get("bench") or [])]:
            if int(entry["playerId"]) not in played:
                continue                    # an unused substitute scored nothing
            count = _whole(entry.get("goals"))
            if count is None:
                goals = None
                break
            if count:
                goals[str(entry["playerId"])] = count
        for pid in (*lineup, *bench):
            first_named.setdefault(pid, day)
        place = table_places(results, day).get(other)
        games.append(Game(
            key=str(match["wyId"]), day=day, competition=competition,
            venue="home" if side.get("side") == "home" else "away", opponent=other,
            band=band_of_place(place), appeared=frozenset(str(p) for p in {*lineup, *came_on}),
            named=frozenset(str(p) for p in (*lineup, *bench)),
            started=frozenset(str(p) for p in lineup), goals=goals,
            kickoff=str(match["dateutc"])))
    squad = tuple(Player(id=str(pid), shirt=pid, group=_WYSCOUT_GROUP.get(groups.get(pid) or ""),
                         short=str(pid), known_from=day)
                  for pid, day in sorted(first_named.items()))
    return Season(label=label, squad=squad, games=tuple(games),
                  sources={kind: "pappalardo" for kind in FACT_KINDS})


# ------------------------------------------------------------------------------ part A's record


def season_from_catalog(*, squad, people, matches, appearances, checks, unattributed=(),
                        first: Mapping[str, Mapping[str, int]] | None = None, goals=(),
                        named: Mapping[str, frozenset[str] | None],
                        bands: Mapping[str, str | None], label: str,
                        sources: Mapping[str, str]) -> Season:
    """Part A's record from the season catalogue's pieces: ``Catalog.madrid()``'s joined squad
    and people, the article's matches and goals, and the revision grid's appearances, checks,
    unattributed units and counts before the first match; each match's matchday squad where
    the product shows one (``named``: match key to the named players' keys, from
    ``following.matchday_squad``, P-D7's checks; ``None`` where it is withheld); and each
    league match's band.

    A game is a match the grid checked, on its Europe/Madrid day. A squad player with no row
    in the grid has no appearance facts (``rowed``); one with no football-data.org id has no
    named facts (``unjoined``). A player's state the grid does not give for a match is not
    attributable (the builder's rule), and so is everyone's in a match whose check failed. A
    game's goals are known only where Madrid's goals in its box (own goals for Madrid
    included) equal Madrid's result and every Madrid scorer is joined."""
    keys = {entry.person.key for entry in squad}
    by_key = {person.ref.key: person for person in people}
    title_to_key = {title_key(person.wp_title): person.ref.key for person in people
                    if person.wp_title}
    players = tuple(Player(id=entry.person.key, shirt=entry.shirt, group=entry.group,
                           positions=tuple(by_key[entry.person.key].positions)
                           if entry.person.key in by_key else (),
                           short=entry.person.name)
                    for entry in squad if entry.shirt is not None)
    rowed = frozenset(item.person.key for item in appearances) & keys
    unjoined = frozenset(key for key in keys
                         if key not in by_key or by_key[key].fd_id is None)
    check_of = {check.match: check for check in checks}
    states: dict[str, dict[str, str]] = {}
    saved: dict[str, str] = {}
    for item in appearances:
        states.setdefault(item.match, {})[item.person.key] = item.state
        stamps = [s.revised for s in item.sources if s.revised]
        if stamps:
            saved[item.match] = max([saved.get(item.match, ""), *stamps])
    extra: dict[str, dict[str, int]] = {}
    for unit in unattributed:
        if unit.matches:
            into = extra.setdefault(unit.matches[-1], {})
            into[unit.person.key] = into.get(unit.person.key, 0) + unit.units
    scored: dict[str, list] = {}
    for event in goals:
        scored.setdefault(event.match, []).append(event)
    games = []
    for match in sorted((m for m in matches if m.key in check_of),
                        key=lambda m: (fixture(m).day, m.key)):
        side = madrid_side(match)
        if side is None:
            continue
        check = check_of[match.key]
        state = states.get(match.key, {})
        appeared = frozenset(p for p, s in state.items() if s == "appeared")
        unknown = frozenset(p for p in rowed
                            if not check.attributable
                            or state.get(p) not in ("appeared", "did_not_appear"))
        madrid_goals = getattr(match.result, side)
        events = [e for e in scored.get(match.key, []) if e.side == side]
        game_goals: dict[str, int] | None = None
        if madrid_goals is not None and len(events) == madrid_goals and all(
                e.scorer_key for e in events if not e.own_goal):
            game_goals = {}
            for e in events:
                if not e.own_goal:
                    game_goals[e.scorer_key] = game_goals.get(e.scorer_key, 0) + 1
        band = ("champions_league" if match.competition == "champions-league"
                else bands.get(match.key))
        games.append(Game(
            key=match.key, day=date.fromisoformat(fixture(match).day),
            competition=match.competition, venue=side,
            opponent=(match.away if side == "home" else match.home).key, band=band,
            appeared=appeared, unknown=unknown, attributable=check.attributable,
            extra=extra.get(match.key, {}), named=named.get(match.key), goals=game_goals,
            kickoff=match.kickoff_utc, saved=saved.get(match.key)))
    before = {title_to_key[title_key(title)]: dict(counts)
              for title, counts in (first or {}).items()
              if title_key(title) in title_to_key and any(counts.values())}
    return Season(label=label, squad=players, games=tuple(games), sources=dict(sources),
                  before=before, rowed=rowed, unjoined=unjoined)


# ------------------------------------------------------------------------------ synthetic seasons
#
# Invented clubs and players with known answers, for the tests and the acceptance stamp
# (R5: the pipeline is developed and checked on synthetic data only). Nothing here is a
# recording or a real player.

SYNTHETIC_SLOTS: tuple[tuple[str, str, str], ...] = (
    ("GK", "GK", "Goalkeeper"), ("LB", "DF", "Left-back"), ("LCB", "DF", "Centre-back"),
    ("RCB", "DF", "Centre-back"), ("RB", "DF", "Right-back"),
    ("LCM", "MF", "Central midfielder"), ("DM", "MF", "Defensive midfielder"),
    ("RCM", "MF", "Central midfielder"), ("LW", "FW", "Left winger"),
    ("ST", "FW", "Striker"), ("RW", "FW", "Right winger"),
)
"""A 4-3-3's eleven slots in their order, each with the squad group and the listed position
of the invented player made for it."""


def synthetic_squad(*, listed: bool = True) -> tuple[Player, ...]:
    """Two invented players for every 4-3-3 slot: team A (shirts 1 to 11) and team B (12 to
    22), alike in everything but the shirt. ``listed=False`` gives none a listed position, as
    part B's information matching does."""
    players = []
    for team, base in (("A", 0), ("B", 11)):
        for n, (slot, group, position) in enumerate(SYNTHETIC_SLOTS, start=1):
            players.append(Player(id=f"{team}-{slot}", shirt=base + n, group=group,
                                  positions=(position,) if listed else (),
                                  short=f"{team} {slot}"))
    return tuple(players)


def _team(team: str) -> frozenset[str]:
    return frozenset(f"{team}-{slot}" for slot, _, _ in SYNTHETIC_SLOTS)


def synthetic_split(matches: int = 12, *, switch: int = 6, listed: bool = True) -> Season:
    """Team A plays the first ``switch`` matches, team B every later one; the facts before
    each decision favour team A until team B's count catches up. Known answers: Season use
    picks A at every decision up to the 12th (``A_k`` = 0, ``S_k`` = 0), the random draw is
    exactly 11/2 (A and B are alike, so each half of the squad holds half the XIs' places),
    and consequence (2) withdraws Season use."""
    start = date(2031, 8, 16)
    games = []
    for n in range(matches):
        team = "A" if n < switch else "B"
        games.append(Game(key=f"m{n + 1:02d}", day=start + timedelta(days=7 * n),
                          competition="la-liga", venue="home" if n % 2 == 0 else "away",
                          opponent=f"club-{n % 5}", band="places_7_below",
                          appeared=_team(team), named=_team(team), started=_team(team),
                          goals={f"{team}-ST": 1}))
    return Season(label="2031/32", squad=synthetic_squad(listed=listed), games=tuple(games),
                  sources={kind: "synthetic" for kind in FACT_KINDS})


def synthetic_settled(matches: int = 14, *, listed: bool = True) -> Season:
    """Team A starts and appears in every match, three of team B come on in each, and every
    matchday squad names both teams; each of team B comes on at most once in any 14 days.
    Known answers: every preset but Rotation picks team A
    (``A_k`` = ``S_k`` = 11, gap 0), and so do Lineup's key and the six-match appearers;
    Rotation, whose second criterion puts fewer appearances in the 14 days before kick-off
    first once everyone was named, picks team B (``A_k`` = 3, the substitutes; ``S_k`` = 0)."""
    start = date(2031, 8, 16)
    games = []
    subs = sorted(_team("B"))
    for n in range(matches):
        bench = frozenset(subs[(3 * n + i) % 11] for i in range(3))
        games.append(Game(key=f"m{n + 1:02d}", day=start + timedelta(days=4 * n),
                          competition="la-liga" if n % 3 else "champions-league",
                          venue="home" if n % 2 == 0 else "away", opponent=f"club-{n % 4}",
                          band="champions_league" if n % 3 == 0 else "places_1_6",
                          appeared=_team("A") | bench, named=_team("A") | _team("B"),
                          started=_team("A"), goals={"A-ST": 1, "A-LW": n % 2}))
    return Season(label="2031/32", squad=synthetic_squad(listed=listed), games=tuple(games),
                  sources={kind: "synthetic" for kind in FACT_KINDS})


def synthetic_season(seed: int, *, matches: int = 18, extra_players: int = 4) -> Season:
    """A random invented season for the invariants: 22 slot players plus ``extra_players``
    (no listed position, a squad group only), eleven starters drawn each match with three to
    five substitutes, matchday squads of 18 to 23, goals for the attackers, two competitions,
    and now and then a match or a player the source does not attribute."""
    import random

    rng = random.Random(seed)
    squad = list(synthetic_squad())
    for n in range(extra_players):
        squad.append(Player(id=f"X-{n}", shirt=23 + n, group=GROUPS[1 + n % 3],
                            short=f"X {n}"))
    ids = [p.id for p in squad]
    start = date(2031, 8, 16)
    games, day = [], start
    for n in range(matches):
        day += timedelta(days=rng.choice((3, 4, 7)))
        starters = set()
        for slot, _, _ in SYNTHETIC_SLOTS:
            starters.add(f"{'A' if rng.random() < 0.7 else 'B'}-{slot}")
        rest = [pid for pid in ids if pid not in starters]
        subs = set(rng.sample(rest, rng.randint(3, 5)))
        named = starters | subs | set(rng.sample([p for p in rest if p not in subs],
                                                 rng.randint(4, 7)))
        attributable = rng.random() > 0.08
        unknown = frozenset(rng.sample(ids, 1)) if rng.random() < 0.08 else frozenset()
        goals = {pid: 1 for pid in starters if pid[2:] in ("ST", "LW", "RW")
                 and rng.random() < 0.3}
        competition = "champions-league" if n % 3 == 2 else "la-liga"
        band = "champions_league" if competition == "champions-league" else rng.choice(
            ("places_1_6", "places_7_below"))
        games.append(Game(
            key=f"m{n + 1:02d}", day=day, competition=competition,
            venue=rng.choice(("home", "away")), opponent=f"club-{rng.randint(0, 9)}",
            band=band, appeared=frozenset(starters | subs) - unknown if attributable
            else frozenset(), unknown=unknown if attributable else frozenset(ids),
            attributable=attributable,
            extra={pid: 2 for pid in unknown} if attributable else {},
            named=frozenset(named) if rng.random() > 0.1 else None,
            started=frozenset(starters), goals=goals if rng.random() > 0.05 else None))
    return Season(label="2031/32", squad=tuple(squad), games=tuple(games),
                  sources={kind: "synthetic" for kind in FACT_KINDS})


def archive_records(season: Season, *, team: int = 9001) -> list[dict]:
    """``season`` written as the archive's own match records (Wyscout-shaped, invented ids),
    with substitution minutes and per-player cards the record carries but the pipeline must
    never read, so that ``season_from_archive`` can be checked against it."""
    ids = {p.id: 100 + n for n, p in enumerate(season.squad)}
    records = []
    for n, game in enumerate(season.games):
        started = sorted(ids[p] for p in game.started or ())
        came_on = sorted(ids[p] for p in game.appeared - (game.started or frozenset()))
        bench = sorted(ids[p] for p in (game.named or frozenset()) - (game.started or set()))
        goals = {ids[p]: g for p, g in (game.goals or {}).items()}

        def entry(pid: int, goals=goals) -> dict:
            return {"playerId": pid, "goals": str(goals.get(pid, 0)), "ownGoals": "0",
                    "yellowCards": "0", "redCards": "0"}

        other = 8000 + n % 7
        ours = {"side": game.venue, "score": 2, "formation": {
            "lineup": [entry(p) for p in started], "bench": [entry(p) for p in bench],
            "substitutions": [{"playerIn": p, "playerOut": started[i % len(started)],
                               "minute": 60 + i} for i, p in enumerate(came_on)]}}
        theirs = {"side": "away" if game.venue == "home" else "home", "score": n % 3,
                  "formation": {"lineup": [], "bench": [], "substitutions": "null"}}
        records.append({"wyId": 700000 + n, "dateutc": f"{game.day.isoformat()} 19:00:00",
                        "status": "Played", "teamsData": {str(team): ours, str(other): theirs}})
    return records


# ------------------------------------------------------------------------------ acceptance


def brute_draw(slots: Sequence[str], pools: Mapping[str, Collection[str]],
               appeared: Collection[str]) -> Fraction | None:
    """``random_draw`` by listing every XI: for small cases only (the acceptance check)."""
    found: list[int] = []

    def walk(i: int, used: frozenset[str]) -> None:
        if i == len(slots):
            found.append(len(used & set(appeared)))
            return
        for player in sorted(pools[slots[i]]):
            if player not in used:
                walk(i + 1, used | {player})

    walk(0, frozenset())
    return Fraction(sum(found), len(found)) if found else None


def _preset_values(report: dict, arm: tuple[str, str], outcome: str, *,
                   window: str | None = None) -> dict[str, list]:
    if window is None:
        rows = next(a for a in report["arms"]
                    if (a["formation"], a["unavailable"]) == arm)["rows"]
    else:
        rows = next(w for w in report["windows"] if w["window"] == window)["rows"]
    return {row["row"]: row[outcome]["values"] for row in rows if outcome in row}


def archive_groups(season: Season) -> dict[int, str]:
    """Each invented player's Wyscout role code, under the ids ``archive_records`` gives."""
    code = {"GK": "GK", "DF": "DF", "MF": "MD", "FW": "FW"}
    return {100 + n: code[p.group] for n, p in enumerate(season.squad) if p.group}


def acceptance() -> dict:
    """The synthetic acceptance run (R5): each known-answer case, what the protocol says it
    must give, and what the pipeline gave. ``passed`` only where every case does."""
    import random

    cases: list[dict] = []

    def case(name: str, expected: object, found: object) -> None:
        cases.append({"case": name, "expected": expected, "found": found,
                      "passed": expected == found})

    split = run_part_a(synthetic_split())
    values = _preset_values(split, PRIMARY_ARM, "appeared")
    case("split season: Season use picks the team that has stopped playing",
         [0] * 6, values["season"])
    row = next(r for r in split["arms"][0]["rows"] if r["row"] == "season")
    case("split season: the random draw is 11/2 at every decision",
         ["11/2"] * 6, row["appeared"]["random_draw"]["values"])
    case("split season: consequence (2) withdraws Season use on both graded arms",
         [["season", FORMATION, "none"], ["season", FORMATION_RULE, "none"]],
         [[w["row"], w["formation"], w["unavailable"]] for w in split["withdrawn"]
          if w["row"] == "season"])

    settled = synthetic_settled(18, listed=False)
    records = archive_records(settled, team=9001)
    archive = season_from_archive(records, archive_groups(settled), team=9001)
    part_b = run_part_b(archive)
    started = _preset_values(part_b, PRIMARY_ARM, "started", window="from_7th")
    appeared = _preset_values(part_b, PRIMARY_ARM, "appeared", window="from_7th")
    others = [pid for pid in offered_presets() if pid != "rotation"]
    case("settled archive: every preset but Rotation, S_k and A_k are 11",
         {pid: ([11] * 12, [11] * 12) for pid in others},
         {pid: (started[pid], appeared[pid]) for pid in others})
    case("settled archive: Rotation picks the substitutes, S_k 0 and A_k 3",
         ([0] * 12, [3] * 12), (started["rotation"], appeared["rotation"]))
    verdicts = {v["row"]: (v["verdict"], v["p"]) for v in part_b["windows"][0]["verdicts"]}
    case("settled archive: Rotation agrees less with the starters, p = 1/2048",
         ("AGREES_LESS", "1/2048"), verdicts["rotation"])
    case("settled archive: no untied match, so Season use is inconclusive",
         ("INCONCLUSIVE", "1"), verdicts["season"])

    case("sign test: 9 of 10 one way gives p = 11/512",
         (10, 9, 1, "11/512"), (*sign_test([1] * 9 + [-1])[:3], _exact(sign_test(
             [1] * 9 + [-1])[3])))
    case("sign test: ties are dropped", (10, 9, 1),
         sign_test([1] * 9 + [-1] + [0] * 5)[:3])

    rng = random.Random(14)
    agree = 0
    for _ in range(300):
        slots = [f"s{i}" for i in range(rng.randint(1, 5))]
        people = [f"p{i}" for i in range(rng.randint(1, 8))]
        pools = {slot: {p for p in people if rng.random() < 0.6} for slot in slots}
        seen = {p for p in people if rng.random() < 0.5}
        agree += random_draw(slots, pools, seen) == brute_draw(slots, pools, seen)
    case("random draw: equal to listing every XI on 300 small cases", 300, agree)

    season = synthetic_season(5)
    k = len(season.games) - 4
    poisoned = Season(label=season.label, squad=season.squad, sources=season.sources,
                      games=season.games[:k + 1] + tuple(
                          Game(key=g.key, day=g.day, competition=g.competition,
                               venue=g.venue, opponent=g.opponent, band=g.band,
                               appeared=frozenset(p.id for p in season.squad),
                               named=frozenset(), goals={p.id: 9 for p in season.squad})
                          for g in season.games[k + 1:]))
    case("R9: matches on or after the decision's day change no fact",
         True, facts_before(season, k) == facts_before(poisoned, k))

    moved = json.loads(json.dumps(records))
    for record in moved:
        for side in record["teamsData"].values():
            subs = side["formation"].get("substitutions")
            if isinstance(subs, list):
                for sub in subs:
                    sub["minute"] = 1
    again = season_from_archive(moved, archive_groups(settled), team=9001)
    case("information matching: substitution minutes are never read", True, again == archive)

    return {"experiment": EXPERIMENT, "version": AGREEMENT_VERSION,
            "passed": all(c["passed"] for c in cases), "cases": cases}
