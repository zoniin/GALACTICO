"""The lineup builder's API (PLAN L2-A, REC 9; B4, B5, B16): ``/api/season/lineup/builder/*``.

Every route is a GET whose inputs are the link's (REC 8.9); the server reads the catalogue,
works out the facts as of the fixture's day (``facts.AsOf``), orders each position's list by the
reader's criteria and picks the XI by exact assignment (``assign.pick``), and writes every
sentence (``sentences``). The browser computes no pick and no order (R10).

- ``/options``: the menus: the next fixtures, the clubs another fixture may be against, the
  formations and their slots, the formation rules, the presets and the criteria, each with
  whether it can be read now.
- ``/pick``: the pick (REC 9.2): the answer, the formation comparison (each shape's XI under the
  same criteria, locks and unavailable players, and each active criterion's sum over its
  eleven), the XI with each pick's facts and sentence, the bench in squad order, the tied XIs,
  availability, a conflict where no XI is possible, and the link.
- ``/check``: an edited lineup (``xi=`` eleven shirt numbers in slot order) against the pick.
- ``/opponent``: the opponent card (``opponent.card``).

**The link (PLAN 6.1, REC 8.9).** ``fixture`` (a listed fixture: its football-data.org id, else
its key) or ``opponent`` + ``venue`` + ``competition`` (another club, on today's facts);
``preset``; ``lists``; ``formation`` (``auto`` or a shape); ``rule`` (``first``, ``listed``,
``most.<criterion>``); ``lock`` (``ROLE.shirt``, at most five); ``out`` (shirt numbers);
``allow`` (``listed`` or ``line``); ``season``. A query in any other form is answered with a 308
to its canonical form (parameters in that order, defaults dropped, a family's list equal to the
preset's dropped, locks in position order, shirt numbers ascending; another club that is a
listed fixture's opponent at that venue goes to the fixture), so the CDN keeps one copy per
pick. A link the grammar refuses is a 422 with one plain sentence that never echoes it.

**Reads and budget (PLAN 3.6: two football-data.org requests cold, LB-9).** Under one
``RequestBudget(2)``: La Liga's season and the Champions League's (the schedule, and the tables
before each match), then ``Catalog.madrid`` (Wikipedia; no football-data.org request). The named
lists and the scorers lists are read only where held (``RequestBudget(0)``: the warm run reads
them, PLAN 3.4), and the earlier seasons' Wikipedia articles only where a list names
``h2h_goals``. A warm pick makes no request; what the cap leaves unread is off, with its line,
and the reply takes the degraded lifetime.

**States.** Wikipedia unreadable (no squad list): a 503, ``SQUAD_UNAVAILABLE``, never kept. No
football-data.org: a 200 with its criteria off and named (REC 9.4). A conflict: a 200 with
``conflict`` set.

**Kept (an LRU).** The reply of each canonical query, keyed by it, the day, the two
competitions' versions, the article's revision, the grid's size and what is held of the named
and scorers lists; a partial reply is never kept.

Claim: every per-player number in a reply is a fact's value or out-of, a shirt number or a level,
and every number in a sentence is in the reply (the tests recompute both). Non-claim: nothing
here combines criteria into one number per player, or says a pick will play (R1a).
"""

from __future__ import annotations

import re
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from ... import site_nav
from ..feed import FeedError
from ..openfootball import NoSeason, season_start
from ..season import canon, crosswalk, derive, http
from ..season.budget import Deferred, RequestBudget
from ..season.catalog import CREDIT_ORDER, Catalog, MadridFacts
from ..season.competitions import BY_SLUG
from ..season.football_data import Unknown
from ..season.keys import KEY, parse
from ..season.model import Match, ScorerLine, TeamRef, View
from ..season.views import season
from ..season.views.following import NamedList, covers, read_named
from ..season.wiki_season import MadridSeasonFacts
from ..studio import FORMATIONS, ROLE_NAMES
from ..studio import season_label as studio_season
from . import assign as a
from . import criteria as c
from . import sentences as say
from .facts import AsOf, Fact, Fixture, Inputs, Player, fixture_of, madrid_side

__all__ = [
    "router", "PREFIX", "CAP", "MENU", "RULES", "MOST", "MAX_LOCKS", "Query", "Refused",
    "parse_query", "canonical_pairs", "query_text", "Reads", "read", "compose", "options",
    "check", "LINES",
]

PREFIX = "/api/season/lineup/builder"
CAP = 2
"""PLAN 3.6 (LB-9): football-data.org requests a cold pick may make."""
MENU: tuple[str, ...] = tuple(FORMATIONS)
"""The formation menu, in its order (REC 4.2: Lineup's four)."""
RULES: tuple[str, ...] = ("first", "listed")
MOST: tuple[str, ...] = (
    "apps", "apps_comp", "last", "named", "named_last", "load", "goals", "goals_comp",
    "goals_last", "band_apps", "band_goals", "h2h_goals", "venue_apps", "clean_sheets",
    "assists",
)
"""The counts ``most.<criterion>`` may add up over an eleven (REC 4.2); the eleven's sums are
given for these, one criterion at a time, never combined."""
SUMMED = frozenset(MOST) | {"yellow", "red"}
MAX_LOCKS = 5
UPCOMING = frozenset({"TIMED", "SCHEDULED", "IN_PLAY", "PAUSED"})
FIXTURES = 5
"""The next fixtures the opponent picker offers (REC 8.3)."""
ROLE_ORDER: tuple[str, ...] = tuple(ROLE_NAMES)
KEEP = 64
SEASONS = ("la-liga", "champions-league")
FD = "football_data_org"

LINES: tuple[str, ...] = (c.ORDER_RULE, c.MISSING_RULE, c.TIE_KEY, c.PRESET_RULE,
                          c.MENU_ORDER, c.OTHER_LINES, a.OBJECTIVE, a.SHIRT_RULE,
                          a.PLACEMENT_RULE, a.ALTERNATIVES_RULE)


# ------------------------------------------------------------------ the link


@dataclass(frozen=True)
class Refused(Exception):
    """A link this page refuses: a 422 with one plain sentence."""

    sentence: str


@dataclass(frozen=True)
class Query:
    fixture: str | None = None
    opponent: str | None = None
    venue: str | None = None
    competition: str | None = None
    criteria: c.Criteria = field(default_factory=lambda: c.normalise(""))  # type: ignore
    formation: str = "auto"
    rule: str = "first"
    most: c.Token | None = None
    locks: tuple[tuple[str, int], ...] = ()
    out: tuple[int, ...] = ()
    allow: str = "listed"
    season: str | None = None

    @property
    def chosen(self) -> bool:
        return self.formation != "auto"

    @property
    def hypothetical(self) -> bool:
        return self.opponent is not None


_LOCK = re.compile(r"([A-Za-z]{2,3})\.(\d{1,2})")
_NUMBER = re.compile(r"\d{1,2}")


def _numbers(text: str) -> tuple[int, ...]:
    found = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if not _NUMBER.fullmatch(part):
            raise Refused(say.REFUSALS["out_shape"])
        found.append(int(part))
    return tuple(sorted(set(found)))


def parse_query(params: Mapping[str, str], *, today: date) -> Query:
    """The link's inputs, read loosely and checked (``Refused`` with its sentence); their
    data checks (a shirt number, a club, a fixture) wait for the reads."""
    fixture = (params.get("fixture") or "").strip().lower() or None
    opponent = (params.get("opponent") or "").strip().lower() or None
    if fixture and opponent:
        raise Refused(say.REFUSALS["both"])
    if fixture is not None and not KEY.fullmatch(fixture) and not re.fullmatch(
            r"[a-z0-9.]+-\d{4}-[0-9a-f]{16}", fixture):
        raise Refused(say.REFUSALS["fixture"])
    if opponent is not None and not KEY.fullmatch(opponent):
        raise Refused(say.REFUSALS["opponent"])
    venue = (params.get("venue") or "").strip().lower() or None
    if venue is not None and venue not in ("home", "away"):
        raise Refused(say.REFUSALS["venue"])
    competition = (params.get("competition") or "").strip().lower() or None
    if competition is not None and competition not in SEASONS:
        raise Refused(say.REFUSALS["competition"])
    if (venue or competition) and not opponent:
        raise Refused(say.REFUSALS["opponent"])
    criteria = c.normalise(params.get("lists"), params.get("preset"))
    if isinstance(criteria, c.Refusal):
        raise Refused(criteria.sentence)
    formation = (params.get("formation") or "auto").strip()
    if formation != "auto" and formation not in FORMATIONS:
        raise Refused(say.REFUSALS["formation"])
    rule = (params.get("rule") or "first").strip().lower()
    most = None
    if rule.startswith("most."):
        token = c.parse_token(rule[5:])
        if isinstance(token, c.Refusal):
            raise Refused(token.sentence)
        if token.id not in MOST or token.floor is not None or token.fewer:
            raise Refused(say.REFUSALS["rule"])
        most = token
        rule = f"most.{token.text}"
    elif rule == "keep":
        if formation == "auto":
            raise Refused(say.REFUSALS["keep"])
    elif rule not in RULES:
        raise Refused(say.REFUSALS["rule"])
    if formation != "auto":
        rule, most = "keep", None
    locks: list[tuple[str, int]] = []
    for part in (params.get("lock") or "").split(","):
        part = part.strip()
        if not part:
            continue
        found = _LOCK.fullmatch(part)
        if found is None:
            raise Refused(say.REFUSALS["lock_shape"])
        role, number = found[1].upper(), int(found[2])
        if role not in ROLE_NAMES or not any(role in {s["role"] for s in FORMATIONS[f]}
                                             for f in MENU):
            raise Refused(say.REFUSALS["lock_slot"])
        if formation != "auto" and role not in {s["role"] for s in FORMATIONS[formation]}:
            raise Refused(say.REFUSALS["slot"])
        if any(r == role for r, _ in locks):
            raise Refused(say.REFUSALS["lock_twice"])
        if any(n == number for _, n in locks):
            raise Refused(say.REFUSALS["lock_player"])
        locks.append((role, number))
    if len(locks) > MAX_LOCKS:
        raise Refused(say.REFUSALS["lock_many"])
    locks.sort(key=lambda item: ROLE_ORDER.index(item[0]))
    if formation == "auto" and locks and not any(
            {r for r, _ in locks} <= {s["role"] for s in FORMATIONS[f]} for f in MENU):
        raise Refused(say.REFUSALS["lock_shapes"])
    out = _numbers(params.get("out") or "")
    allow = (params.get("allow") or "listed").strip().lower()
    if allow not in c.ALLOW:
        raise Refused(say.REFUSALS["allow"])
    season_text = (params.get("season") or "").strip() or None
    if season_text is not None:
        current = studio_season(today)
        if season_text.replace("-", "/") != current:
            raise Refused(say.REFUSALS["season"])
        season_text = current.replace("/", "-")
    return Query(fixture=fixture, opponent=opponent, venue=venue, competition=competition,
                 criteria=criteria, formation=formation, rule=rule, most=most,
                 locks=tuple(locks), out=out, allow=allow, season=season_text)


def canonical_pairs(query: Query, *, extra: Iterable[tuple[str, str]] = ()
                    ) -> list[tuple[str, str]]:
    """The query's canonical parameters, in order, defaults dropped (REC 8.9)."""
    pairs: list[tuple[str, str]] = []
    if query.fixture:
        pairs.append(("fixture", query.fixture))
    if query.opponent:
        pairs.append(("opponent", query.opponent))
        if query.venue and query.venue != "home":
            pairs.append(("venue", query.venue))
        if query.competition:
            pairs.append(("competition", query.competition))
    if query.criteria.preset != c.DEFAULT_PRESET:
        pairs.append(("preset", query.criteria.preset))
    if query.criteria.query:
        pairs.append(("lists", query.criteria.query))
    if query.formation != "auto":
        pairs.append(("formation", query.formation))
    elif query.rule != "first":
        pairs.append(("rule", query.rule))
    if query.locks:
        pairs.append(("lock", ",".join(f"{r}.{n}" for r, n in query.locks)))
    if query.out:
        pairs.append(("out", ",".join(str(n) for n in query.out)))
    if query.allow != "listed":
        pairs.append(("allow", query.allow))
    if query.season:
        pairs.append(("season", query.season))
    return pairs + list(extra)


def query_text(pairs: Sequence[tuple[str, str]]) -> str:
    """The link's query as written: ``:``, ``,``, ``;``, ``@``, ``~`` and ``.`` kept readable."""
    return urlencode(list(pairs), safe=":,;@~.")


# ------------------------------------------------------------------ the reads


@dataclass
class Reads:
    """What one builder request read, within its cap."""

    today: date
    fd_on: bool
    madrid: MadridFacts | None = None
    madrid_down: bool = False
    league: list[Match] = field(default_factory=list)
    europe: list[Match] = field(default_factory=list)
    schedule: list[Match] = field(default_factory=list)
    named: dict[int, NamedList] | None = None
    scorers: dict[str, list[ScorerLine] | None] = field(default_factory=dict)
    past: list[MadridSeasonFacts] | None = None
    views: list[View] = field(default_factory=list)
    partial: bool = False
    spent: int = 0

    def keep(self, view: View) -> View:
        self.views.append(view)
        if view.freshness.partial:
            self.partial = True
        return view

    @property
    def credits(self) -> tuple[str, ...]:
        used = {p for v in self.views for p in v.credits}
        if self.named:
            used.add(FD)
        if any(lines for lines in self.scorers.values()):
            used.add(FD)
        return tuple(p for p in CREDIT_ORDER if p in used)


async def read(catalog: Catalog, *, squad: bool = True, past: bool = False) -> Reads:
    """The reads of one builder request (module): the two seasons cold, within ``CAP``; Real
    Madrid's season; the named and scorers lists held; the earlier seasons where ``past``."""
    found = Reads(today=catalog.today(),
                  fd_on=catalog.football is not None and catalog.football.enabled)
    with RequestBudget(CAP) as budget:
        for slug in SEASONS:
            try:
                view = found.keep(await catalog.season_matches(slug))
            except (Unknown, NoSeason):
                continue
            except Deferred:
                found.partial = True
                continue
            except FeedError:
                continue
            setattr(found, "league" if slug == "la-liga" else "europe", list(view.value))
        try:
            facts = found.keep(await catalog.madrid())
            found.madrid = facts.value
        except FeedError:
            found.madrid_down = True
        found.spent = budget.spent
    rows = [m for m in found.league + found.europe if madrid_side(m) is not None]
    if found.madrid is not None:
        rows += [m for m in found.madrid.article.matches if BY_SLUG[m.competition].madrid_only]
    found.schedule = sorted(rows, key=lambda m: (m.kickoff_utc or m.key[-10:], m.key))
    if not squad or found.madrid is None:
        return found
    if found.fd_on:
        played = [m for m in found.schedule if covers(m)]
        if played:
            found.named = await read_named(catalog, found.madrid, played[-1]) or {}
        else:
            found.named = {}
        for slug in SEASONS:
            with RequestBudget(0):
                try:
                    view = await catalog.scorers(slug)
                except FeedError:
                    found.scorers[slug] = None
                    continue
            held = (not view.freshness.partial and FD in view.credits)
            found.scorers[slug] = list(view.value) if held else None
    if past:
        found.past = await _past(catalog, found.today)
    return found


async def _past(catalog: Catalog, today: date) -> list[MadridSeasonFacts] | None:
    """The 2023–24 to last season's articles (B14's ``h2h_goals``), through the catalogue's
    reader of the season article (Wikipedia, MediaWiki only); ``None`` where one can't be
    read."""
    found = []
    for year in range(2023, season_start(today)):
        try:
            found.append(await catalog.madrid_season.facts(date(year + 1, 6, 30)))
        except FeedError:
            return None
    return found


# ------------------------------------------------------------------ fixtures and clubs


def _day(match: Match) -> date | None:
    return derive.day_of(match)


def upcoming(reads: Reads) -> list[Match]:
    """Real Madrid's next fixtures (REC 8.3): the schedule's coming Madrid matches, and the
    article's boxes no schedule row joins, by kick-off."""
    rows = [m for m in reads.schedule if m.status in UPCOMING
            and (d := _day(m)) is not None and d >= reads.today]
    if reads.madrid is not None:
        boxes = [m for m in reads.madrid.article.matches if m.status in UPCOMING
                 and (d := _day(m)) is not None and d >= reads.today
                 and not BY_SLUG[m.competition].madrid_only]
        joined = crosswalk.join_madrid_matches(rows, boxes)
        keys = {m.key for m in rows}
        rows += [b for b in boxes if b.key not in joined and b.key not in keys]
    return sorted(rows, key=lambda m: (m.kickoff_utc or m.key[-10:], m.key))


def clubs(reads: Reads) -> list[tuple[TeamRef, str]]:
    """Every club Real Madrid meet in La Liga and the Champions League (PR 6.9), each once:
    La Liga's, then the Champions League's, each A to Z."""
    found: list[tuple[TeamRef, str]] = []
    seen: list[TeamRef] = []
    for slug, rows in (("la-liga", reads.league), ("champions-league", reads.europe)):
        here: dict[str, TeamRef] = {}
        for match in rows:
            for team in (match.home, match.away):
                if crosswalk.is_madrid(team) or team.fd_id is None and not team.name:
                    continue
                if any(crosswalk.same_club(team, other) for other in seen) or (
                        team.key in here):
                    continue
                here[team.key] = team
        ordered = sorted(here.values(), key=lambda t: (t.name.casefold(), t.key))
        seen += ordered
        found += [(team, slug) for team in ordered]
    return found


def _token(match: Match) -> str:
    return str(match.fd_id) if match.fd_id is not None else match.key


def resolve(query: Query, reads: Reads) -> Fixture | None:
    """The fixture the link names, the next one where it names none (``None`` where none is
    listed), or another club's on today's facts; ``Refused`` where the link names none this
    page lists."""
    if query.fixture:
        rows = list(reads.schedule) + list(reads.madrid.article.matches if reads.madrid
                                           else ())
        for match in rows:
            if query.fixture in (str(match.fd_id), match.key, *match.legacy_keys):
                if madrid_side(match) is None or _day(match) is None:
                    break
                if match.status in ("FINISHED", "AWARDED") or (
                        match.status not in UPCOMING) or _day(match) < reads.today:
                    raise Refused(say.REFUSALS["played"])
                return fixture_of(match, key=_token(match))
        raise Refused(say.REFUSALS["fixture"])
    if query.opponent:
        listed = clubs(reads)
        asked = parse(query.opponent)
        found = [(team, slug) for team, slug in listed if team.key == query.opponent
                 or (asked is not None and asked.fd_id is not None
                     and team.fd_id == asked.fd_id)]
        if not found:
            raise Refused(say.REFUSALS["opponent"])
        team = found[0][0]
        slugs = [slug for other, slug in listed if crosswalk.same_club(other, team)]
        competition = query.competition or slugs[0]
        if competition not in slugs:
            raise Refused(say.REFUSALS["competition"])
        return Fixture(None, None, team, query.venue or "home", competition, reads.today,
                       None, hypothetical=True)
    coming = upcoming(reads)
    return fixture_of(coming[0], key=_token(coming[0])) if coming else None


def settle_hypothetical(query: Query, reads: Reads, fixture: Fixture) -> str | None:
    """The listed fixture another club's link names: the first coming match against that
    club at that venue (in that competition, where the link names one)."""
    if not fixture.hypothetical:
        return None
    for match in upcoming(reads):
        listed = fixture_of(match)
        if (crosswalk.same_club(listed.opponent, fixture.opponent)
                and listed.venue == fixture.venue
                and (query.competition is None or listed.competition == query.competition)):
            return _token(match)
    return None


# ------------------------------------------------------------------ the pick


@dataclass
class Shape:
    formation: str
    slots: tuple[a.Slot, ...]
    levels: dict[str, dict[str, int]] | None = None
    result: a.Pick | a.Conflict | None = None
    absent: tuple[str, ...] = ()       # locked roles it lacks

    @property
    def xi(self) -> a.Pick | None:
        return self.result if isinstance(self.result, a.Pick) else None


def _player_json(p: Player) -> dict:
    return {"id": p.id, "name": p.name, "short": p.short, "number": p.number}


def _coords(formation: str) -> dict[str, dict]:
    return {slot["role"]: slot for slot in FORMATIONS[formation]}


class Pick:
    """One pick worked out (``compose`` serialises it)."""

    def __init__(self, reads: Reads, query: Query, fixture: Fixture) -> None:
        self.reads, self.query, self.fixture = reads, query, fixture
        inputs = Inputs(madrid=reads.madrid, schedule=tuple(reads.schedule),
                        league=tuple(reads.league), named=reads.named,
                        scorers=reads.scorers, past=reads.past, fd_on=reads.fd_on,
                        revisions=reads.madrid.grid is not None)
        self.asof = AsOf(inputs, fixture)
        self.players = self.asof.players
        self.by_number = {p.number: p for p in self.players}
        for number in [n for _, n in query.locks] + list(query.out):
            if number not in self.by_number:
                raise Refused(say.REFUSALS["shirt"])
        self.shirts = {p.id: p.number for p in self.players}
        self.lists = query.criteria.lists
        keys = [t.key for tokens in self.lists.values() for t in tokens]
        if query.most is not None:
            keys.append(query.most.key)
        self.keys = list(dict.fromkeys(keys))
        values = self.asof.values(self.keys)
        self.facts = {p.id: a.Facts(p.group, p.positions, values[p.id]) for p in self.players}
        self.out = frozenset(self.by_number[n].id for n in query.out)
        self.locks = {role: self.by_number[n].id for role, n in query.locks}
        self.shapes = {f: self._solve(f, self.locks, self.out) for f in MENU}
        self.picked = self._rule()
        self.shape = self.shapes[self.picked]
        self.baseline: Shape | None = None
        if (self.locks or self.out) and self.shape.xi is not None:
            self.baseline = self._solve(self.picked, {}, frozenset())

    def _solve(self, formation: str, locks: Mapping[str, str], out: frozenset[str]) -> Shape:
        slots = a.formation_slots(formation)
        roles = {s.id for s in slots}
        absent = tuple(r for r in locks if r not in roles)
        shape = Shape(formation, slots, absent=absent)
        if absent:
            return shape
        shape.levels = a.levels_for(self.facts, self.lists, slots, self.query.allow, out)
        try:
            shape.result = a.pick(slots, shape.levels, self.shirts, dict(locks), out)
        except ValueError as error:
            raise Refused(say.REFUSALS["lock_ineligible"]) from error
        return shape

    # -- the formation rule

    def figure(self, shape: Shape) -> int | None:
        """The shape's figure under the rule: its first choices, its class-A placements, or
        the eleven's sum of one criterion (``None``: a value missing, or no XI)."""
        xi = shape.xi
        if xi is None:
            return None
        rule = self.query.rule if self.query.rule != "keep" else "first"
        if rule == "first":
            return xi.vector[0] if xi.vector else 0
        if rule == "listed":
            return self.classes(shape).count("A")
        return self.sum(shape, self.query.most.key)["value"]

    def _rule(self) -> str:
        if self.query.chosen:
            return self.query.formation
        candidates = [self.shapes[f] for f in MENU if not self.shapes[f].absent]
        solved = [s for s in candidates if s.xi is not None]
        if not solved:
            return candidates[0].formation if candidates else MENU[0]
        rule = self.query.rule

        def key(shape: Shape) -> tuple:
            if rule == "first":
                depth = max(len(s.xi.vector) for s in solved)
                vector = tuple(shape.xi.vector) + (0,) * (depth - len(shape.xi.vector))
                return tuple(-n for n in vector)
            figure = self.figure(shape)
            return (figure is None, -(figure or 0))

        return min(solved, key=lambda s: (key(s), MENU.index(s.formation))).formation

    # -- per slot

    def classes(self, shape: Shape) -> list[str]:
        xi = shape.xi
        if xi is None:
            return []
        found = []
        for slot in shape.slots:
            player = self.asof.by_id[xi.placement[slot.id]]
            found.append(c.position_class(player.positions, player.group, slot.id,
                                          self.query.allow) or "D")
        return found

    def sum(self, shape: Shape, key: str) -> dict:
        """One criterion added up over the shape's eleven: a fact about the eleven, one
        criterion at a time (REC 4.2); ``value`` is ``None`` where any is missing."""
        xi = shape.xi
        facts = self.asof.facts(key)
        values = [facts[pid].value for pid in xi.placement.values()] if xi else []
        known = [int(v) for v in values if v is not None]
        return {"value": sum(known) if xi and len(known) == len(values) else None,
                "known": len(known), "of": len(values)}


# ------------------------------------------------------------------ composing


def _decider(pick: Pick, slot: str, tokens: Sequence[c.Token], one: str, other: str
             ) -> c.Token | None:
    """The first criterion of the list on which ``one`` and ``other`` differ at ``slot`` (the
    same comparison the lists are ordered by, ``assign``'s)."""
    allow = pick.query.allow
    p, q = pick.asof.by_id[one], pick.asof.by_id[other]
    pc = c.position_class(p.positions, p.group, slot, allow) or "D"
    qc = c.position_class(q.positions, q.group, slot, allow) or "D"
    for token in tokens:
        if a._key(token, pick.facts[one], pc) != a._key(token, pick.facts[other], qc):
            return token
    return None


def _shown(token: c.Token, fact: Fact | None, position: str | None, pick: Pick,
           player: str) -> str:
    """A fact as "a to b" names it in a sentence."""
    if token.id == "pos":
        return c.CLASS_LABELS[position or "D"].lower()
    if fact is None or fact.value is None:
        return "not known"
    if token.floor is not None:
        return "meets it" if int(fact.value) >= token.floor else "below it"
    if token.id == "named_last":
        return "named" if fact.value else "not named"
    if token.id == "age":
        years, days = pick.asof.age_of(player)
        return f"{years} years and {say.count(days, 'day')}"
    return str(int(fact.value))


def _extra(pick: Pick, token: c.Token) -> str | None:
    fixture = pick.fixture
    if token.id in ("apps_comp", "goals_comp"):
        return BY_SLUG[fixture.competition].name
    if token.id in ("band_apps", "band_goals"):
        return pick.asof.band_words()
    if token.id == "h2h_goals":
        return fixture.opponent.short
    if token.id == "venue_apps":
        return say.venue_words(fixture.venue)
    return None


def _span(token: c.Token, fact: Fact) -> int | None:
    """A "last N" fact's matches: N, or fewer where fewer were played before the date."""
    if token.window is None:
        return None
    if fact.out_of is None:
        return token.window
    return fact.out_of + fact.unresolved


def _fact_row(pick: Pick, token: c.Token, player: str, slot: str) -> dict:
    p = pick.asof.by_id[player]
    if token.id == "pos":
        position = c.position_class(p.positions, p.group, slot, pick.query.allow) or "D"
        listed = ", ".join(p.positions) if p.positions else None
        text = c.CLASS_LABELS[position] + (f": {listed}" if listed else "")
        return {"criterion": "pos", "key": "pos", "token": token.text,
                "label": c.token_label(token), "value": position, "out_of": None,
                "unresolved": 0, "text": text, "source": "wikipedia", "as_of": None,
                "evidence": "OBSERVED", "missing": None, "floor": None, "meets": None,
                "split": []}
    fact = pick.asof.fact(player, token.key)
    age = pick.asof.age_of(player) if token.id == "age" and fact.value is not None else None
    meets = (int(fact.value) >= token.floor if token.floor is not None
             and fact.value is not None else None)
    return {
        "criterion": token.id, "key": token.key, "token": token.text,
        "label": c.token_label(token), "value": fact.value, "out_of": fact.out_of,
        "unresolved": fact.unresolved,
        "text": say.fact_text(token.id, value=fact.value, out_of=fact.out_of,
                              window=_span(token, fact), unresolved=fact.unresolved,
                              missing=fact.missing, age=age),
        "source": fact.source, "as_of": fact.as_of, "evidence": fact.evidence,
        "missing": fact.missing, "floor": token.floor, "meets": meets,
        "split": [{"competition": name, "value": n} for name, n in fact.split],
    }


def _clause(pick: Pick, token: c.Token, player: str, slot: str) -> str | None:
    p = pick.asof.by_id[player]
    if token.id == "pos":
        position = c.position_class(p.positions, p.group, slot, pick.query.allow) or "D"
        return say.phrase("pos", value=None, position=position)
    fact = pick.asof.fact(player, token.key)
    age = pick.asof.age_of(player) if token.id == "age" and fact.value is not None else None
    return say.phrase(token.id, value=fact.value, out_of=fact.out_of,
                      window=_span(token, fact), asked=token.window,
                      unresolved=fact.unresolved, floor=token.floor,
                      split=fact.split if token.id in ("apps", "goals", "assists") else (),
                      extra=_extra(pick, token), age=age)


def _where(pick: Pick, shape: Shape, player: str) -> str | None:
    xi = shape.xi
    if xi is None:
        return None
    return next((sid for sid, pid in xi.placement.items() if pid == player), None)


def _why(pick: Pick, shape: Shape, slot: a.Slot, player: str) -> dict:
    family = c.family_of(slot.id)
    tokens = pick.lists[family]
    levels = shape.levels[slot.id]
    level = levels[player]
    p = pick.asof.by_id[player]
    ordered = [pid for _, group in a.by_level(levels, pick.shirts) for pid in group]
    shared = [pick.asof.by_id[q].short for q in ordered if q != player and levels[q] == level]
    ahead = []
    for q in ordered:
        if levels[q] >= level:
            break
        name = pick.asof.by_id[q].short
        if q in pick.out:
            ahead.append(say.ahead_clause(name, levels[q], out=True))
        else:
            where = _where(pick, shape, q)
            locked = where if where and pick.locks.get(where) == q else None
            ahead.append(say.ahead_clause(name, levels[q], role=where, locked=locked))
    place = say.place_sentence(level=level, shared=shared[:3], ahead=ahead[:3])
    in_xi = set(shape.xi.placement.values())
    below = [q for q in ordered[ordered.index(player) + 1:]
             if q not in in_xi and q not in pick.out]
    versus = None
    versus_text = None
    if below:
        other = below[0]
        token = _decider(pick, slot.id, tokens, player, other)
        name = pick.asof.by_id[other].short
        if token is None:
            versus_text = say.versus_sentence(other=name, noun=None)
            versus = {"player": _player_json(pick.asof.by_id[other]), "criterion": None,
                      "values": [], "sentence": versus_text}
        else:
            fact_a = None if token.id == "pos" else pick.asof.fact(player, token.key)
            fact_b = None if token.id == "pos" else pick.asof.fact(other, token.key)
            pa = c.position_class(p.positions, p.group, slot.id, pick.query.allow)
            q = pick.asof.by_id[other]
            pb = c.position_class(q.positions, q.group, slot.id, pick.query.allow)
            mine = _shown(token, fact_a, pa, pick, player)
            theirs = _shown(token, fact_b, pb, pick, other)
            span = _span(token, fact_a) if fact_a is not None else token.window
            noun = say.versus_noun(token.id, window=span, floor=token.floor)
            versus_text = (say.versus_position(other=name, theirs=pb or "D")
                           if token.id == "pos"
                           else say.versus_sentence(other=name, noun=noun, mine=mine,
                                                    theirs=theirs))
            values = ([fact_a.value, fact_b.value] if token.id != "pos" else [pa, pb])
            versus = {"player": _player_json(q), "criterion": token.key,
                      "values": values, "sentence": versus_text}
            if token.id == "age" and token.floor is None:
                versus["parts"] = [list(pick.asof.age_of(player) or ()),
                                   list(pick.asof.age_of(other) or ())]
    rows = [_fact_row(pick, token, player, slot.id) for token in tokens]
    clauses = [cl for token in tokens if (cl := _clause(pick, token, player, slot.id))]
    missing = [row["label"] for row in rows if row["value"] is None and row["criterion"] != "pos"
               and pick.asof.availability(row["criterion"]).available]
    sentence = say.pick_sentence(short=p.short, role=slot.id, clauses=clauses, place=place,
                                 versus=versus_text, missing=missing)
    after = ordered[ordered.index(player) + 1:][:2]
    following = []
    for q in after:
        token = _decider(pick, slot.id, tokens, player, q)
        qp = pick.asof.by_id[q]
        if token is None or token.id == "pos":
            qc = c.position_class(qp.positions, qp.group, slot.id, pick.query.allow) or "D"
            text = c.CLASS_LABELS[qc] if token is not None else "Level on every criterion"
        else:
            fact = pick.asof.fact(q, token.key)
            text = say.fact_text(token.id, value=fact.value, out_of=fact.out_of,
                                 window=_span(token, fact), unresolved=fact.unresolved,
                                 age=pick.asof.age_of(q) if token.id == "age"
                                 and fact.value is not None else None)
            text = f"{c.token_label(token)}: {text}"
        following.append({"player": _player_json(qp), "level": levels[q],
                          "slot": _where(pick, shape, q), "out": q in pick.out,
                          "text": text})
    also = [{"slot": s.id, "level": shape.levels[s.id][player]} for s in shape.slots
            if s.id != slot.id and player in shape.levels[s.id]]
    return {"sentence": sentence, "place": place, "facts": rows, "versus": versus,
            "next": following, "also": also,
            "missing": [{"label": row["label"], "why": row["missing"]} for row in rows
                        if row["value"] is None and row["missing"]]}


def _names(pick: Pick, shape: Shape) -> str:
    """The eleven for a screen reader, line by line from the back."""
    xi = shape.xi
    lines = a.formation_lines(shape.formation)
    return "; ".join(", ".join(pick.asof.by_id[xi.placement[r]].short for r in line)
                     for line in lines) + "."


def _xi_json(pick: Pick, shape: Shape, *, why: bool) -> list[dict]:
    xi = shape.xi
    coords = _coords(shape.formation)
    classes = pick.classes(shape)
    found = []
    for n, slot in enumerate(shape.slots):
        pid = xi.placement[slot.id]
        p = pick.asof.by_id[pid]
        entry = {"slot": slot.id, "role": slot.id, "role_name": ROLE_NAMES[slot.id],
                 "family": c.family_of(slot.id), "x": coords[slot.id]["x"],
                 "y": coords[slot.id]["y"], "player": _player_json(p),
                 "level": shape.levels[slot.id][pid], "position_class": classes[n],
                 "class_label": c.CLASS_LABELS[classes[n]],
                 "locked": pick.locks.get(slot.id) == pid}
        if why:
            entry["why"] = _why(pick, shape, slot, pid)
        found.append(entry)
    return found


def _sums(pick: Pick, shape: Shape) -> dict[str, dict]:
    found = {}
    for key in pick.keys:
        name = key.partition("@")[0]
        if name in SUMMED:
            item = pick.sum(shape, key)
            token = next((t for tokens in pick.lists.values() for t in tokens
                          if t.key == key and t.floor is None), None)
            label = c.token_label(token) if token else c.CATALOGUE[name].template.format(
                n=key.partition("@")[2] or "N")
            item["label"] = label
            found[key] = item
    return found


def _comparison(pick: Pick) -> list[dict]:
    found = []
    for formation in MENU:
        shape = pick.shapes[formation]
        item: dict[str, Any] = {"formation": formation, "picked": formation == pick.picked}
        if shape.absent:
            item.update({"levels": [], "first_choices": None, "listed_first": None,
                         "other_line": None, "sums": {}, "xi": [], "conflict": False,
                         "sentence": say.lock_absent(formation, shape.absent)})
        elif shape.xi is None:
            item.update({"levels": [], "first_choices": None, "listed_first": None,
                         "other_line": None, "sums": {}, "xi": [], "conflict": True,
                         "sentence": _conflict(pick, shape)["sentence"]})
        else:
            xi = shape.xi
            classes = pick.classes(shape)
            first = xi.vector[0] if xi.vector else 0
            item.update({
                "levels": list(xi.vector), "first_choices": first,
                "listed_first": classes.count("A"), "other_line": classes.count("D"),
                "sums": _sums(pick, shape), "conflict": False,
                "xi": [{"slot": s.id, "player": xi.placement[s.id],
                        "number": pick.shirts[xi.placement[s.id]],
                        "short": pick.asof.by_id[xi.placement[s.id]].short,
                        "level": shape.levels[s.id][xi.placement[s.id]]}
                       for s in shape.slots],
                "sentence": (f"{formation}: {first} of {len(shape.slots)} positions get the "
                             "first player on their list."),
            })
        found.append(item)
    return found


def _formation(pick: Pick) -> dict:
    query = pick.query
    shape = pick.shape
    rule = query.rule
    criterion_label = (c.token_label(query.most) if query.most is not None else None)
    others = [(f, pick.figure(pick.shapes[f])) for f in MENU
              if f != pick.picked and not pick.shapes[f].absent]
    value = pick.figure(shape)
    deciding = None
    tie = False
    tied: list[str] = []
    if rule == "first" and shape.xi is not None:
        rivals = [f for f in MENU if f != pick.picked and pick.shapes[f].xi]
        depth = max(len(pick.shapes[f].xi.vector) for f in (pick.picked, *rivals))

        def padded(formation: str) -> tuple[int, ...]:
            vector = tuple(pick.shapes[formation].xi.vector)
            return vector + (0,) * (depth - len(vector))

        mine = padded(pick.picked)
        level_with = [f for f in rivals if padded(f)[:1] == mine[:1]]
        tied = [f for f in level_with if padded(f) == mine]
        if tied:
            tie = True
        elif level_with:
            # The closest of the shapes level on first choices: the one a later level
            # separates last (its vector the largest; an earlier shape where two are equal).
            closest = max(level_with, key=lambda f: (padded(f), -MENU.index(f)))
            theirs = padded(closest)
            step = next(j for j in range(depth) if mine[j] != theirs[j])
            deciding = (step + 1, mine[step], theirs[step])
    elif shape.xi is not None and not query.chosen:
        tied = [f for f in MENU if f != pick.picked and pick.shapes[f].xi
                and pick.figure(pick.shapes[f]) == value]
        tie = bool(tied)
    rule_shown = "keep" if query.chosen else rule
    if shape.xi is None and not query.chosen:
        # Every shape the rule may take is a conflict: say so rather than "gives the most".
        sentence = say.formation_unpicked(pick.picked, locked=bool(query.locks))
    else:
        sentence = say.formation_sentence(
            rule="first" if query.chosen else rule, picked=pick.picked, value=value,
            chosen=query.chosen, others=others, tie=tie, deciding=deciding,
            criterion_label=criterion_label, slots=len(shape.slots), tied=tied)
    return {"picked": pick.picked, "asked": query.formation, "rule": rule_shown,
            "rule_label": say.rule_label(rule_shown, criterion_label),
            "rule_sentence": say.rule_sentence(rule_shown, criterion_label),
            "sentence": sentence, "opponent_note": say.opponent_note(pick.fixture.opponent.short),
            "comparison": _comparison(pick)}


def _declaration_words(pick: Pick, item: a.Declaration) -> str:
    name = pick.asof.by_id[item.player].short if item.player in pick.asof.by_id else item.player
    if item.kind == "out":
        return f"{name} is marked unavailable"
    return f"{name} is locked at {say.role_words(item.slot)}"


def _declared_words(pick: Pick, items: Sequence[a.Declaration]) -> list[str]:
    """The declarations as a sentence groups them: "Lateral and Central are marked
    unavailable", "Ala is locked at left wing"."""
    outs = [pick.asof.by_id[d.player].short for d in items if d.kind == "out"]
    found = [f"{say.listing(outs)} {'is' if len(outs) == 1 else 'are'} marked unavailable"
             ] if outs else []
    return found + [_declaration_words(pick, d) for d in items if d.kind == "lock"]


def _undo_words(pick: Pick, items: Sequence[a.Declaration]) -> list[str]:
    """The repair, in words: "make Lateral and Central available", "unlock Ala"."""
    outs = [pick.asof.by_id[d.player].short for d in items if d.kind == "out"]
    found = [f"make {say.listing(outs)} available"] if outs else []
    return found + [f"unlock {pick.asof.by_id[d.player].short} at {say.role_words(d.slot)}"
                    for d in items if d.kind == "lock"]


def _without(pick: Pick, item: a.Declaration) -> list[tuple[str, str]]:
    query = pick.query
    number = pick.shirts.get(item.player)
    if item.kind == "out":
        changed = Query(**{**query.__dict__, "out": tuple(n for n in query.out if n != number)})
    else:
        changed = Query(**{**query.__dict__,
                           "locks": tuple((r, n) for r, n in query.locks if r != item.slot)})
    return canonical_pairs(changed)


def _conflict(pick: Pick, shape: Shape) -> dict:
    conflict = shape.result
    assert isinstance(conflict, a.Conflict)
    empty = list(conflict.slots)
    where = empty or list(conflict.short)
    eligible = {pid for sid in where for pid in shape.levels.get(sid, {})}
    involved = []
    for role, number in pick.query.locks:
        player = pick.by_number[number]
        if role in where or player.id in eligible:
            involved.append(a.Declaration("lock", player.id, role))
    for number in pick.query.out:
        player = pick.by_number[number]
        if player.id in eligible:
            involved.append(a.Declaration("out", player.id))
    declared = _declared_words(pick, involved)
    pool = [pick.asof.by_id[p].short for p in conflict.pool if p in pick.asof.by_id]
    undo = _undo_words(pick, conflict.freeing)
    repairs = []
    for item in conflict.freeing:
        name = pick.asof.by_id[item.player].short
        label = (f"Make {name} available" if item.kind == "out"
                 else f"Unlock {name} at {say.role_words(item.slot)}")
        repairs.append({"kind": item.kind, "player": _player_json(pick.asof.by_id[item.player]),
                        "slot": item.slot, "label": label,
                        "query": query_text(_without(pick, item))})
    other_lines = False
    if pick.query.allow != "line" and any(c.family_of(r) != "GK" for r in where):
        line = Query(**{**pick.query.__dict__, "allow": "line"})
        wider = Pick(pick.reads, line, pick.fixture).shapes[shape.formation]
        if wider.xi is not None:
            other_lines = True
            repairs.append({"kind": "allow", "player": None, "slot": None,
                            "label": "Allow players from other lines",
                            "query": query_text(canonical_pairs(line))})
    sentence = say.conflict_sentence(empty=empty, declared=declared, short=conflict.short,
                                     pool=pool, undo=undo, other_lines=other_lines)
    return {"formation": shape.formation, "slots": empty,
            "declarations": [{"kind": d.kind, "player": d.player, "slot": d.slot}
                             for d in conflict.declarations],
            "short": list(conflict.short), "pool": list(conflict.pool),
            "sentence": sentence, "repairs": repairs}


def _changes(pick: Pick) -> str | None:
    if pick.baseline is None or pick.baseline.xi is None or pick.shape.xi is None:
        return None
    outs = [pick.by_number[n].short for n in pick.query.out]
    locks = [f"{pick.by_number[n].short} locked at {say.role_words(r)}"
             for r, n in pick.query.locks]
    parts = []
    if outs:
        parts.append(f"{say.listing(outs)} marked unavailable")
    if locks:
        parts.append(say.listing(locks))
    declared = "With " + " and ".join(parts)
    before, now = pick.baseline.xi.placement, pick.shape.xi.placement
    moves = [(pick.asof.by_id[now[s.id]].short, s.id, pick.shape.levels[s.id][now[s.id]])
             for s in pick.shape.slots if now[s.id] != before[s.id]]
    return say.changes_sentence(declared=declared, moves=moves)


def _availability(pick: Pick) -> dict:
    by_reader = [{"player": _player_json(pick.by_number[n]), "out": n} for n in pick.query.out]
    not_named = None
    latest = pick.asof.last_squad() if pick.reads.fd_on else None
    if latest is not None:
        match, squad = latest
        named = {person.fd_id for person in squad.named}
        missing = [p for p in pick.players if p.fd_id is not None and p.fd_id not in named
                   and p.id not in pick.out]
        if missing:
            numbers = sorted(set(pick.query.out) | {p.number for p in missing})
            mark = Query(**{**pick.query.__dict__, "out": tuple(numbers)})
            not_named = {"players": [_player_json(p) for p in missing],
                         "match": match.key,
                         "sentence": say.not_named_sentence([p.short for p in missing]),
                         "action": "Mark them unavailable",
                         "query": query_text(canonical_pairs(mark))}
    return {"by_reader": by_reader, "sentence": _changes(pick), "not_named_last": not_named}


def _ties(pick: Pick) -> dict:
    xi = pick.shape.xi
    if xi is None:
        return {"count": 0, "more": False, "sentence": None, "alternatives": [],
                "necessary": None, "possible": None}
    alternatives = xi.alternatives(3)
    found = []
    for alt in alternatives:
        ins = [pid for pid in alt.placement.values() if pid not in xi.placement.values()]
        found.append({"xi": [{"slot": s.id, "player": alt.placement[s.id],
                              "number": pick.shirts[alt.placement[s.id]],
                              "short": pick.asof.by_id[alt.placement[s.id]].short}
                             for s in pick.shape.slots],
                      "levels": list(alt.vector),
                      "differs": [pick.asof.by_id[pid].short for pid in ins]})
    return {"count": len(found), "more": len(found) == 3,
            "sentence": say.ties_sentence(len(found), more=len(found) == 3),
            "alternatives": found, "necessary": None, "possible": None}


def _criteria_json(pick: Pick) -> dict:
    query = pick.query
    lists = {}
    off = []
    for family in c.FAMILIES:
        rows = []
        for token in pick.lists[family]:
            available = pick.asof.availability(token.id)
            rows.append({"token": token.text, "id": token.id, "key": token.key,
                         "label": c.token_label(token), "direction": c.direction_words(token),
                         "floor": token.floor, "window": token.window,
                         "available": available.available, "why": available.why})
            if not available.available:
                line = say.off_line(c.token_label(token), available.why)
                if line not in off:
                    off.append(line)
        lists[family] = rows
    preset = c.PRESETS[query.criteria.preset]
    return {"preset": preset.id, "preset_label": preset.label, "adjusted": bool(
        query.criteria.query), "lists": lists, "query": query.criteria.query,
        "tie_key": c.TIE_KEY, "order": c.ORDER_RULE, "missing": c.MISSING_RULE,
        "off": off, "family_labels": dict(c.FAMILY_LABELS)}


def _fixture_json(fixture: Fixture, today: date) -> dict:
    opponent = fixture.opponent
    name = BY_SLUG[fixture.competition].name
    match = fixture.match
    return {"key": fixture.key, "match": match.key if match else None,
            "hypothetical": fixture.hypothetical,
            "opponent": {"key": opponent.key, "name": opponent.name, "short": opponent.short,
                         "plate": opponent.plate, "fd_id": opponent.fd_id},
            "venue": fixture.venue, "competition": {"slug": fixture.competition, "name": name},
            "day": fixture.day.isoformat(), "kickoff_utc": fixture.kickoff_utc,
            "status": match.status if match else None,
            "label": say.fixture_label(fixture.day, today, opponent.short, fixture.venue, name,
                                       fixture.hypothetical),
            "note": say.HYPOTHETICAL if fixture.hypothetical else None}


def _board_link(pick: Pick, shape: Shape) -> str | None:
    """LB-6: "Open on the lineup board": ``/lineup`` with the same XI and formation, the
    shirt numbers in the board's own slot order (``studio.FORMATIONS``)."""
    xi = shape.xi
    if xi is None:
        return None
    numbers = [str(pick.shirts[xi.placement[slot["role"]]])
               for slot in FORMATIONS[shape.formation]]
    season_text = studio_season(pick.reads.today).replace("/", "-")
    return "/lineup?" + urlencode({"formation": shape.formation, "xi": "-".join(numbers),
                                   "season": season_text})


def _freshness(pick: Pick) -> dict:
    asof = pick.asof
    through = asof.through
    label = None
    if through is not None:
        label = f"{through.home.short} v {through.away.short}"
    stamp = asof.stamp if asof.stamp is not None and asof.stamp < pick.fixture.day else None
    if asof.stamp is not None and stamp is None and through is not None:
        stamp = derive.day_of(through)
    checked = [v.freshness.checked for v in pick.reads.views if v.freshness.checked]
    return {"through": _iso(derive.day_of(through)) if through else None,
            "checked": min(checked) if checked else None,
            "partial": pick.reads.partial,
            "lines": _lines(pick.reads),
            "sentence": say.freshness_sentence(
                through=label, through_day=derive.day_of(through) if through else None,
                today=pick.reads.today, stamp=stamp,
                fd=bool(pick.reads.named) or any(pick.reads.scorers.values()))}


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


def _lines(reads: Reads) -> list[str]:
    """The reads' own freshness lines a builder reply repeats: a source down, a partial read;
    not each schedule's "Results through" (the facts' own line says how far they run)."""
    return list(dict.fromkeys(line for v in reads.views for line in v.freshness.lines
                              if not line.startswith("Results through")))


def compose(reads: Reads, query: Query, fixture: Fixture) -> dict:
    """The pick's reply (REC 9.2)."""
    pick = Pick(reads, query, fixture)
    shape = pick.shape
    today = reads.today
    opponent = fixture.opponent.short
    preset = c.PRESETS[query.criteria.preset]
    competition = BY_SLUG[fixture.competition].name
    conflict = None if shape.xi is not None or shape.absent else _conflict(pick, shape)
    first = shape.xi.vector[0] if shape.xi is not None and shape.xi.vector else 0
    answer = say.answer(
        opponent=opponent, venue=fixture.venue,
        day=None if fixture.hypothetical else fixture.day, today=today,
        competition=competition, preset=preset.label, adjusted=bool(query.criteria.query),
        formation=pick.picked, chosen=query.chosen, first=first, slots=len(shape.slots),
        conflict=conflict["sentence"] if conflict else None)
    xi = _xi_json(pick, shape, why=True) if shape.xi is not None else []
    in_xi = set(shape.xi.placement.values()) if shape.xi is not None else set()
    bench = [{**_player_json(p), "group": p.group, "unavailable": p.id in pick.out}
             for p in pick.players if p.id not in in_xi]
    missing = []
    for token_row in (row for rows in _criteria_json(pick)["lists"].values() for row in rows):
        if not token_row["available"]:
            item = {"what": token_row["label"], "why": token_row["why"]}
            if item not in missing:
                missing.append(item)
    if pick.asof.left_out:
        missing.append({"what": "Players", "why": say.left_out_line(pick.asof.left_out)})
    for view in reads.views:
        for line in view.missing:
            item = {"what": "Sources", "why": line}
            if item not in missing:
                missing.append(item)
    credits = reads.credits
    pairs = canonical_pairs(query)
    if fixture.hypothetical is False and query.fixture is None and fixture.key:
        share_pairs = [("fixture", fixture.key), *pairs]
    else:
        share_pairs = pairs
    reply = {
        "question": say.question(opponent), "answer": answer,
        "names": _names(pick, shape) if shape.xi is not None else None,
        "fixture": _fixture_json(fixture, today), "as_of": fixture.day.isoformat(),
        "facts_through": _iso(derive.day_of(pick.asof.through)) if pick.asof.through else None,
        "criteria": _criteria_json(pick), "formation": _formation(pick), "xi": xi,
        "bench": bench, "bench_order": "By position, then shirt number.",
        "ties": _ties(pick), "unavailable": _availability(pick), "conflict": conflict,
        "missing": missing,
        "status": {"method": "exact", "objective": a.OBJECTIVE, "evidence": "OPTIMIZED",
                   "tie_rules": [a.SHIRT_RULE, a.PLACEMENT_RULE], "words": say.STATUS_METHOD},
        "share": {"query": query_text(share_pairs),
                  "path": "/lineup/builder" + (f"?{query_text(share_pairs)}" if share_pairs
                                               else ""),
                  "board": _board_link(pick, shape), "copied": say.COPIED},
        "lines": {"denial": say.NO_RATING, "not_forecast": say.NOT_FORECAST,
                  "about": say.ABOUT_PICK, "cannot_know": list(say.CANNOT_KNOW),
                  "agreement": list(say.AGREEMENT),
                  "allow": c.OTHER_LINES if query.allow == "line" else None},
        "credits": list(credits),
        "attribution": site_nav.FD_ATTRIBUTION if FD in credits else None,
        "freshness": _freshness(pick),
    }
    return reply


# ------------------------------------------------------------------ the other replies


def options(reads: Reads) -> dict:
    """The menus (REC 9.1)."""
    today = reads.today
    fixtures = []
    for n, match in enumerate(upcoming(reads)[:FIXTURES]):
        fixture = fixture_of(match, key=_token(match))
        item = _fixture_json(fixture, today)
        item["selected"] = n == 0
        fixtures.append(item)
    asof = None
    if reads.madrid is not None and fixtures:
        first = upcoming(reads)[0]
        asof = AsOf(Inputs(madrid=reads.madrid, schedule=tuple(reads.schedule),
                           league=tuple(reads.league), named=reads.named,
                           scorers=reads.scorers, past=None, fd_on=reads.fd_on,
                           revisions=reads.madrid.grid is not None),
                    fixture_of(first, key=_token(first)))
    criteria = []
    for item in c.CATALOGUE.values():
        if asof is not None:
            state = asof.availability(item.id)
            available, why = state.available, state.why
            if item.id == "h2h_goals":
                available, why = True, None   # read when a list names it
        else:
            available = not item.withdrawn and not (
                item.id in ("named", "named_last", "assists") and not reads.fd_on)
            why = item.withdrawn
        criteria.append({
            "id": item.id, "label": item.label, "definition": item.definition,
            "sources": list(item.sources), "out_of": item.out_of, "direction": item.direction,
            "reversible": item.reversible, "windows": list(item.windows),
            "floor": item.floor is not None, "families": list(item.families),
            "evidence": item.evidence, "menu": item.menu, "available": available,
            "why": why})
    presets = [{"id": p.id, "label": p.label, "note": p.note,
                "lists": {f: [t.text for t in p.lists[f]] for f in c.FAMILIES},
                "available": p.withdrawn is None, "why": p.withdrawn}
               for p in c.PRESETS.values()]
    formations = {f: [{"role": s.id, "name": ROLE_NAMES[s.id], "family": c.family_of(s.id),
                       "x": _coords(f)[s.id]["x"], "y": _coords(f)[s.id]["y"]}
                      for s in a.formation_slots(f)] for f in MENU}
    rules = [{"id": r, "label": say.rule_label(r), "sentence": say.rule_sentence(r)}
             for r in (*RULES, "keep")]
    rules.insert(2, {"id": "most", "label": "Most of one criterion among the eleven",
                     "sentence": say.rule_sentence("most.apps", "the criterion you choose"),
                     "criteria": list(MOST)})
    return {
        "season_label": studio_season(today), "as_of": today.isoformat(),
        "fixtures": fixtures, "past": [],
        "clubs": [{"key": t.key, "name": t.name, "short": t.short, "plate": t.plate,
                   "competition": slug} for t, slug in clubs(reads)],
        "formations": formations, "formation_menu": list(MENU), "rules": rules,
        "presets": presets, "preset_rule": say.PRESET_RULE, "criteria": criteria,
        "families": {role: family for role, family in c.SLOT_FAMILY.items()},
        "family_labels": dict(c.FAMILY_LABELS),
        "allow": [{"id": "listed", "label": "Positions their lists include"},
                  {"id": "line", "label": "Players from other lines too",
                   "sentence": c.OTHER_LINES}],
        "order": c.MENU_ORDER, "tie_key": c.TIE_KEY,
        "credits": list(reads.credits),
        "attribution": site_nav.FD_ATTRIBUTION if FD in reads.credits else None,
        "freshness": {"partial": reads.partial, "lines": _lines(reads)},
    }


def check(reads: Reads, query: Query, fixture: Fixture, xi_text: str) -> dict:
    """An edited lineup against the pick of the same formation (REC 9.3, 5.4)."""
    pick = Pick(reads, query, fixture)
    shape = pick.shape
    slots = shape.slots
    if not re.fullmatch(rf"\d{{1,2}}(-\d{{1,2}}){{{len(slots) - 1}}}", xi_text or ""):
        raise Refused(say.REFUSALS["xi_shape"])
    numbers = [int(n) for n in xi_text.split("-")]
    if len(set(numbers)) != len(numbers):
        raise Refused(say.REFUSALS["xi_twice"])
    if any(n not in pick.by_number for n in numbers):
        raise Refused(say.REFUSALS["shirt"])
    edited = {s.id: pick.by_number[n].id for s, n in zip(slots, numbers, strict=True)}
    picked = shape.xi.placement if shape.xi is not None else {}
    rows = []
    for s in slots:
        pid = edited[s.id]
        level = shape.levels[s.id].get(pid) if shape.levels else None
        p = pick.asof.by_id[pid]
        cls = c.position_class(p.positions, p.group, s.id, query.allow)
        rows.append({"slot": s.id, "role_name": ROLE_NAMES[s.id], "player": _player_json(p),
                     "picked": (_player_json(pick.asof.by_id[picked[s.id]])
                                if s.id in picked else None),
                     "level": level, "position_class": cls,
                     "same": picked.get(s.id) == pid})
    kept = len(set(edited.values()) & set(picked.values()))
    ins = [(pick.asof.by_id[edited[s.id]].short, s.id, shape.levels[s.id].get(edited[s.id])
            if shape.levels else None)
           for s in slots if edited[s.id] not in picked.values()]
    outs = [pick.asof.by_id[pid].short for pid in picked.values()
            if pid not in edited.values()]
    moved = [(pick.asof.by_id[edited[s.id]].short, s.id) for s in slots
             if edited[s.id] in picked.values() and picked.get(s.id) != edited[s.id]]
    sentence = say.check_sentence(formation=shape.formation, kept=kept, ins=ins, outs=outs,
                                  moved=moved, slots=len(slots))
    return {"formation": shape.formation, "sentence": sentence, "kept": kept, "slots": rows,
            "credits": list(reads.credits),
            "attribution": site_nav.FD_ATTRIBUTION if FD in reads.credits else None}


# ------------------------------------------------------------------ the routes


def _refused(sentence: str, private: bool) -> JSONResponse:
    return http.json({"detail": sentence}, "missing", status=422, private=private)


def _unavailable() -> JSONResponse:
    return JSONResponse({"detail": say.SQUAD_UNAVAILABLE, "state": "unavailable"},
                        status_code=503, headers=http.headers("builder", api=True, status=503))


def _redirect(path: str, pairs: Sequence[tuple[str, str]], private: bool) -> RedirectResponse:
    target = path + (f"?{query_text(pairs)}" if pairs else "")
    return RedirectResponse(target, status_code=308,
                            headers=canon.PRIVATE_LIFETIME if private else canon.REDIRECT_LIFETIME)


def _asked(request: Request) -> list[tuple[str, str]]:
    return list(request.query_params.multi_items())


def _params(request: Request) -> dict[str, str]:
    return {key: value for key, value in reversed(_asked(request))}


class _Kept:
    """The replies kept, by canonical query and the data they were read from."""

    def __init__(self, size: int = KEEP) -> None:
        self.size = size
        self.items: OrderedDict[tuple, dict] = OrderedDict()

    def get(self, key: tuple) -> dict | None:
        found = self.items.get(key)
        if found is not None:
            self.items.move_to_end(key)
        return found

    def put(self, key: tuple, value: dict) -> None:
        self.items[key] = value
        self.items.move_to_end(key)
        while len(self.items) > self.size:
            self.items.popitem(last=False)


def _stamp(catalog: Catalog, reads: Reads) -> tuple:
    facts = reads.madrid
    return (reads.today.isoformat(), catalog.version("la-liga"),
            catalog.version("champions-league"),
            facts.article.stamps.revision if facts else None,
            len(facts.appearances) if facts else 0,
            tuple(sorted((k, v.count, v.checked or "") for k, v in (reads.named or {}).items())),
            tuple((slug, None if lines is None else len(lines))
                  for slug, lines in sorted(reads.scorers.items())),
            sum(1 for p in facts.people if p.fd_id is not None) if facts else 0,
            reads.fd_on, len(reads.past) if reads.past is not None else None,
            len(reads.schedule), len(reads.league))


def _wants_h2h(query: Query) -> bool:
    return any(t.id == "h2h_goals" for tokens in query.criteria.lists.values() for t in tokens)


def router() -> APIRouter:
    """The builder's routes, with their own kept replies (one router per app)."""
    routes = APIRouter()
    kept = _Kept()

    async def _setup(request: Request) -> tuple:
        context = season(request)
        catalog = context.catalog
        try:
            query = parse_query(_params(request), today=catalog.today())
        except Refused as refused:
            return None, None, None, _refused(refused.sentence, context.private)
        reads = await read(catalog, past=_wants_h2h(query))
        return context, query, reads, None

    def _canonical(request: Request, query: Query, fixture: Fixture | None, reads: Reads,
                   extra: Sequence[str] = ()) -> list[tuple[str, str]] | None:
        """The canonical query where the asked one differs (a 308), else ``None``."""
        if fixture is not None and fixture.hypothetical and query.opponent != (
                fixture.opponent.key):
            query = Query(**{**query.__dict__, "opponent": fixture.opponent.key})
        if (fixture is not None and not fixture.hypothetical and query.fixture
                and query.fixture != fixture.key):
            # A fixture named by its whole key or a board id: its football-data.org id.
            query = Query(**{**query.__dict__, "fixture": fixture.key})
        pairs = canonical_pairs(query)
        if fixture is not None and fixture.hypothetical:
            settled = settle_hypothetical(query, reads, fixture)
            if settled is not None:
                fixed = Query(**{**query.__dict__, "fixture": settled, "opponent": None,
                                 "venue": None, "competition": None})
                pairs = canonical_pairs(fixed)
            elif query.competition is not None:
                listed = [slug for team, slug in clubs(reads)
                          if crosswalk.same_club(team, fixture.opponent)]
                if listed and listed[0] == query.competition:
                    dropped = Query(**{**query.__dict__, "competition": None})
                    pairs = canonical_pairs(dropped)
        asked = _asked(request)
        tail = [(k, v) for k, v in asked if k in extra]
        tail = [(k, dict(tail)[k]) for k in extra if k in dict(tail)]
        pairs = pairs + tail
        return pairs if asked != pairs else None

    @routes.get(PREFIX + "/options", include_in_schema=False)
    async def builder_options(request: Request) -> Response:
        context = season(request)
        if _asked(request):
            return _redirect(request.url.path, [], context.private)
        reads = await read(context.catalog, squad=True)
        state = "degraded" if reads.partial else "builder"
        return http.json(options(reads), state, private=context.private)

    async def _pick_reply(request: Request, *, extra: Sequence[str] = (), what: str = "pick"
                          ) -> Response:
        context, query, reads, refused = await _setup(request)
        if refused is not None:
            return refused
        if reads.madrid is None or not reads.madrid.squad:
            return _unavailable()
        try:
            fixture = resolve(query, reads)
        except Refused as error:
            return _refused(error.sentence, context.private)
        target = _canonical(request, query, fixture, reads, extra)
        if target is not None:
            return _redirect(request.url.path, target, context.private)
        if fixture is None:
            return http.json({"detail": say.NO_FIXTURE, "state": "no_fixture",
                              "fixture": None},
                             "degraded" if reads.partial else "builder",
                             private=context.private)
        extras = tuple((k, _params(request).get(k, "")) for k in extra)
        key = (what, query_text(canonical_pairs(query)), extras, fixture.key,
               _stamp(context.catalog, reads))
        found = kept.get(key)
        if found is None:
            try:
                if what == "check":
                    found = check(reads, query, fixture, _params(request).get("xi", ""))
                else:
                    found = compose(reads, query, fixture)
            except Refused as error:
                return _refused(error.sentence, context.private)
            if not reads.partial:
                kept.put(key, found)
        state = "degraded" if reads.partial else "builder"
        return http.json(found, state, private=context.private)

    @routes.get(PREFIX + "/pick", include_in_schema=False)
    async def builder_pick(request: Request) -> Response:
        return await _pick_reply(request)

    @routes.get(PREFIX + "/check", include_in_schema=False)
    async def builder_check(request: Request) -> Response:
        return await _pick_reply(request, extra=("xi",), what="check")

    @routes.get(PREFIX + "/opponent", include_in_schema=False)
    async def builder_opponent(request: Request) -> Response:
        from . import opponent as card

        context = season(request)
        catalog = context.catalog
        try:
            query = parse_query(_params(request), today=catalog.today())
        except Refused as refused:
            return _refused(refused.sentence, context.private)
        only = Query(fixture=query.fixture, opponent=query.opponent, venue=query.venue,
                     competition=query.competition)
        reads = await read(catalog, squad=False)
        try:
            fixture = resolve(only, reads)
        except Refused as error:
            return _refused(error.sentence, context.private)
        target = _canonical(request, only, fixture, reads)
        if target is not None:
            return _redirect(request.url.path, target, context.private)
        if fixture is None:
            return http.json({"detail": say.NO_FIXTURE, "state": "no_fixture",
                              "fixture": None}, "builder", private=context.private)
        found, partial = await card.read_card(catalog, reads, fixture)
        state = "degraded" if (partial or reads.partial) else "builder"
        return http.json(found, state, private=context.private)

    return routes

