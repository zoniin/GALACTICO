"""Each squad player's facts as of a fixture's date (PLAN L2-A, REC 2.1, 2.2, 4.3, 6.2).

``AsOf(inputs, fixture)`` holds Real Madrid's squad as Wikipedia's squad list gives it and, for
each criterion of the catalogue (``criteria.CATALOGUE``), each player's ``Fact``: its value,
what it is out of, how many matches it could not settle, its source, the day it runs to, its
evidence class, and, where the value is missing, why. A criterion's facts are worked out once,
when a list first asks for them, so a pick reads only the facts its criteria name.

**Before the date (R9).** Only matches on Europe/Madrid days before the fixture's day count.
Wikipedia's season table runs to its own stamp (``{{Fb cs footer|u=…}}``); where it already
counts a match on or after the fixture's day, a count is taken back to the fixture's day by
the revision grid (his appearance) or the match box (his goals) of that match, and is missing
where they cannot say (``MISSING["later"]``). Cards and clean sheets have no per-match source,
so they are missing in that case. football-data.org's scorers list is "now", so assists are off
where it may count such a match (``OFF["later_fd"]``).

**The matches (declared).** Real Madrid's played matches before the date are the article's
finished match boxes and the schedule's finished Madrid matches no box joins
(``crosswalk.join_madrid_matches``): those are "not yet in Wikipedia's tables", so nobody's
appearance or goals in them are attributable. In kick-off order; "the last N" are the last N
of them.

**Rules, criterion by criterion** (each in ``MISSING`` and ``OFF`` where it fails):

- ``apps``, ``apps_comp``, ``goals``, ``goals_comp``: Wikipedia's season table (``{{Efs
  player2}}``); an all-competitions count is the sum of the competitions', missing where any
  is blank (the Team page's rule). Out of: Real Madrid's matches the table counts before the
  date (for goals, his appearances).
- ``last@N``, ``load``, ``rest``, ``venue_apps``, ``band_apps``: the revision grid (REC 1.3).
  A match not attributable for him is left out of the count and counted in ``unresolved``
  (``last``, ``venue_apps``, ``band_apps``: out of N less those); ``load`` and ``rest`` are
  missing where one such match could change them.
- ``named@N``, ``named_last``: football-data.org's lists of matchday squads, read only where
  held, turned round to each match and used only for a match whose squad passes P-D7's
  checks (``following.matchday_squad``); a match that has none is not covered (``unresolved``).
- ``goals_last@N``, ``band_goals``, ``h2h_goals``: goals in Wikipedia's match boxes, own goals
  left out; a match whose box does not name every Real Madrid goal is not counted
  (``unresolved``). ``h2h_goals`` reads the 2023–24 to 2025–26 articles too.
- ``band_apps``, ``band_goals``: a La Liga fixture's part of the table is the opponent's place
  in the table worked out from La Liga's results before the date (``derive.table``): places
  1–6, or 7 and below; each earlier league match is placed by the table before its own day,
  and a match before the table had a result is in neither part. A Champions League fixture's
  part is "Champions League opponents": Real Madrid's Champions League matches.
- ``yellow`` (yellow and second yellow), ``red`` (red and second yellow), ``clean_sheets``:
  Wikipedia's tables; a player a table does not list is missing (the table does not say it
  lists every player).
- ``assists``: football-data.org's scorers lists of La Liga and the Champions League, held.
- ``age``: his date of birth (football-data.org's, else his infobox's), in whole days on the
  fixture's day; ``age_parts`` gives the years and days.

Claim: every value is a count of the rows handed in, under the rules above, and a test
recomputes it. Non-claim: no fact says how well anyone played, and none is combined with
another into one number per player (R1a).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Literal

from ..season import crosswalk, derive
from ..season.catalog import MadridFacts
from ..season.competitions import BY_SLUG
from ..season.keys import parse
from ..season.model import GoalEvent, Match, ScorerLine, SeasonLine, TeamRef
from ..season.views.following import MatchdaySquad, NamedList, covers, matchday_squad
from ..season.wiki_season import MadridSeasonFacts, person_key
from ..studio import short_name
from . import criteria as c
from .sentences import MISSING, OFF

__all__ = [
    "Fixture", "Player", "Fact", "Availability", "Inputs", "AsOf", "LeftOut", "BAND_SPLIT",
    "LOAD_DAYS", "H2H_SINCE", "age_parts", "madrid_side", "fixture_of",
]

WP = "wikipedia"
FD = "football_data_org"
BAND_SPLIT = 6
"""The opponent's part of the table: places 1 to 6, or 7 and below (REC 2.2)."""
LOAD_DAYS = 14
H2H_SINCE = 2023
"""The first season of ``h2h_goals`` (B14: the 2023–24 to 2025–26 articles passed)."""
_FD_COMPETITIONS = ("la-liga", "champions-league")

Value = int | bool | None


@dataclass(frozen=True)
class Fixture:
    """The match the facts are for: a listed Real Madrid fixture, or another club
    (``hypothetical``), whose day is today (REC 8.3)."""

    key: str | None            # the link's token: the football-data.org id, else the match key
    match: Match | None
    opponent: TeamRef
    venue: Literal["home", "away", "neutral"]
    competition: str           # slug
    day: date                  # facts are from the days before it (R9)
    kickoff_utc: str | None
    hypothetical: bool = False


@dataclass(frozen=True)
class Player:
    """A squad player as the builder reads him: Wikipedia's squad list's name and shirt number
    (ADR-0035 D3), his listed positions in order, and his date of birth with its source."""

    id: str
    name: str
    short: str
    number: int
    group: str | None
    positions: tuple[str, ...]
    born: str | None
    born_source: str | None
    fd_id: int | None
    wp_title: str | None


@dataclass(frozen=True)
class Fact:
    """One criterion's fact for one player. ``value`` is a count, days, yes or no, or
    ``None`` (missing, with ``missing`` saying why); ``out_of`` what it is out of;
    ``unresolved`` the matches it could not settle; ``split`` its count by competition."""

    key: str
    value: Value
    out_of: int | None = None
    unresolved: int = 0
    source: str = WP
    as_of: str | None = None
    evidence: str = "OBSERVED"
    missing: str | None = None
    split: tuple[tuple[str, int | None], ...] = ()


@dataclass(frozen=True)
class Availability:
    available: bool
    why: str | None = None


@dataclass(frozen=True)
class Inputs:
    """What the catalogue gave a pick: Real Madrid's season (``Catalog.madrid``), the
    schedule's Madrid matches, La Liga's season (every club, for the tables), the named lists
    held (``None``: football-data.org isn't read), the scorers lists held by competition
    (``None``: not held), and the earlier seasons' articles (``None``: not read)."""

    madrid: MadridFacts
    schedule: tuple[Match, ...] = ()
    league: tuple[Match, ...] = ()
    named: Mapping[int, NamedList] | None = None
    scorers: Mapping[str, Sequence[ScorerLine] | None] = field(default_factory=dict)
    past: Sequence[MadridSeasonFacts] | None = None
    fd_on: bool = False
    revisions: bool = True
    revisions_down: bool = False
    """The revision history was asked for and refused (a freshness line says so): the
    criteria it feeds say it can't be read right now, not that it isn't read here."""


def madrid_side(match: Match) -> str | None:
    home, away = crosswalk.is_madrid(match.home), crosswalk.is_madrid(match.away)
    return "home" if home and not away else "away" if away and not home else None


def _venue(match: Match) -> str | None:
    """Real Madrid's venue in ``match``: home, away, or neutral (the Supercopa)."""
    side = madrid_side(match)
    if side is None:
        return None
    return "neutral" if match.competition == "supercopa" else side


def fixture_of(match: Match, *, key: str | None = None) -> Fixture:
    """A listed Real Madrid match as a fixture."""
    side = madrid_side(match)
    if side is None:
        raise ValueError("not a Real Madrid match")
    day = derive.day_of(match)
    if day is None:
        raise ValueError("a fixture needs a day")
    opponent = match.away if side == "home" else match.home
    venue = "neutral" if match.competition == "supercopa" else side
    token = key or (str(match.fd_id) if match.fd_id is not None else match.key)
    return Fixture(token, match, opponent, venue, match.competition, day, match.kickoff_utc)


def age_parts(born: date, on: date) -> tuple[int, int]:
    """Whole years from his birthday to ``on``, and the days since his last birthday."""
    years = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
    try:
        last = born.replace(year=born.year + years)
    except ValueError:              # born 29 February
        last = date(born.year + years, 3, 1)
    return years, (on - last).days


def _kick(match: Match) -> tuple:
    return (match.kickoff_utc or (derive.day_of(match) or date.min).isoformat() + "T99",
            match.key)


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day is not None else None


def _sum(values: Iterable[int | None]) -> int | None:
    total = 0
    for value in values:
        if value is None:
            return None
        total += value
    return total


@dataclass(frozen=True)
class LeftOut:
    """A squad player no list takes, and why: ``not_listed`` (football-data.org's only),
    ``no_shirt``, ``shared_shirt`` (``shirt`` also given to ``other``), ``joined`` (Transfers › In
    dated ``day``, after the fixture's day) or ``left`` (Transfers › Out dated ``day``, after
    it, and no longer on the squad list)."""

    name: str
    reason: Literal["not_listed", "no_shirt", "shared_shirt", "joined", "left"]
    shirt: int | None = None
    other: str | None = None
    day: str | None = None


@dataclass(frozen=True)
class _Moves:
    joined: dict[str, str]                  # folded name -> In day, after the fixture's day
    left: dict[str, tuple[str, str]]        # folded name -> (name, Out day), after it
    read: bool                              # Wikipedia's transfers tables were read


def _folded(name: str) -> str:
    return person_key(name)


def _moves(article: MadridSeasonFacts, day: date) -> _Moves:
    """Who joined and who left after ``day``, by the article's Transfers › In and › Out (the
    product's own reading, as E-14's pipeline does with ``known_from``; never imported)."""
    joined: dict[str, str] = {}
    left: dict[str, tuple[str, str]] = {}
    for move in article.transfers:
        try:
            when = date.fromisoformat(move.day)
        except ValueError:
            continue
        if when <= day:
            continue
        if move.direction == "in":
            joined.setdefault(_folded(move.person), move.day)
        elif move.direction == "out":
            left.setdefault(_folded(move.person), (move.person, move.day))
    read = bool(article.transfers) and not any(f.table == "transfers"
                                               for f in article.failures)
    return _Moves(joined, left, read)


class AsOf:
    """Real Madrid's squad and each criterion's facts on the days before ``fixture.day``."""

    def __init__(self, inputs: Inputs, fixture: Fixture) -> None:
        self.inputs = inputs
        self.fixture = fixture
        self.day = fixture.day
        facts = inputs.madrid
        self.article = facts.article
        people = {p.ref.key: p for p in facts.people}
        players: list[Player] = []
        left: list[str] = []
        why: list[LeftOut] = []
        numbers: dict[int, str] = {}
        listed = {entry.person.key for entry in self.article.squad}
        moves = _moves(self.article, self.day)
        for entry in facts.squad:
            if entry.person.key not in listed and entry.shirt is None:
                # football-data.org's only, not on Wikipedia's list: no list takes him, and
                # the reply says so (REC 1.4.4).
                left.append(entry.person.name)
                why.append(LeftOut(entry.person.name, "not_listed"))
                continue
            joined = moves.joined.get(_folded(entry.person.name))
            if joined is not None:
                # R9 (V1-A1-01): Wikipedia's Transfers › In dates him after the fixture's day,
                # so he was not at the club before it and no list takes him.
                left.append(entry.person.name)
                why.append(LeftOut(entry.person.name, "joined", day=joined))
                continue
            person = people.get(entry.person.key)
            if entry.shirt is None:
                left.append(entry.person.name)
                why.append(LeftOut(entry.person.name, "no_shirt"))
                continue
            if entry.shirt in numbers:
                left.append(entry.person.name)
                why.append(LeftOut(entry.person.name, "shared_shirt", shirt=entry.shirt,
                                   other=short_name(numbers[entry.shirt])))
                continue
            numbers[entry.shirt] = entry.person.name
            fd_born = person is not None and person.fd_id is not None and entry.born
            players.append(Player(
                id=entry.person.key, name=entry.person.name, short=short_name(entry.person.name),
                number=entry.shirt, group=entry.group,
                positions=tuple(person.positions) if person else (), born=entry.born,
                born_source=(FD if fd_born else WP if entry.born else None),
                fd_id=person.fd_id if person else None,
                wp_title=person.wp_title if person else None))
        self.players: tuple[Player, ...] = tuple(players)
        self.left_out: tuple[str, ...] = tuple(left)
        self.left_why: tuple[LeftOut, ...] = tuple(why)
        squad_names = {_folded(entry.person.name) for entry in facts.squad}
        self.departed: tuple[LeftOut, ...] = tuple(
            LeftOut(name, "left", day=day) for key, (name, day) in moves.left.items()
            if key not in squad_names)
        """Players Wikipedia's Transfers › Out dates after the fixture's day and today's squad
        list no longer lists: at the club then, on no list here (no shirt number to read)."""
        self.moves_read = moves.read
        self.by_id = {p.id: p for p in players}
        stamp = self.article.stamps.statistics
        self.stamp: date | None = date.fromisoformat(stamp) if stamp else None
        boxes = [m for m in self.article.matches if m.status == "FINISHED"
                 and derive.day_of(m) is not None]
        self.boxed = {m.key for m in boxes}
        before = [m for m in boxes if derive.day_of(m) < self.day]
        self.later = [m for m in boxes if derive.day_of(m) >= self.day and self._tabled(m)]
        others = [m for m in inputs.schedule if m.status == "FINISHED"
                  and madrid_side(m) is not None and (d := derive.day_of(m)) is not None
                  and d < self.day]
        joined = crosswalk.join_madrid_matches(others, boxes)
        taken = {id(m) for m in joined.values()}
        unboxed = [m for m in others if id(m) not in taken and m.key not in self.boxed]
        self.played: tuple[Match, ...] = tuple(sorted(before + unboxed, key=_kick))
        self.unboxed = {m.key for m in unboxed}
        self.fd_later = any(m.status == "FINISHED" and madrid_side(m) is not None
                            and (d := derive.day_of(m)) is not None and d >= self.day
                            for m in (*inputs.schedule, *self.article.matches))
        self.states: dict[tuple[str, str], str] = {
            (a.person.key, a.match): a.state for a in facts.appearances}
        self.rowed = {a.person.key for a in facts.appearances}
        self.grid = facts.grid is not None and inputs.revisions
        lines: dict[str, dict[str, SeasonLine]] = {}
        for line in self.article.lines:
            lines.setdefault(line.person.key, {})[line.competition] = line
        self.lines = lines
        self.columns = list(dict.fromkeys(line.competition for line in self.article.lines))
        self._facts: dict[str, dict[str, Fact]] = {}
        self._squads: dict[str, MatchdaySquad | None] = {}
        self._tables: dict[date, dict[str, int]] = {}

    # -- what the article's tables count

    def _tabled(self, match: Match) -> bool:
        """Whether Wikipedia's season table counts ``match``: on or before its stamp."""
        day = derive.day_of(match)
        return self.stamp is None or (day is not None and day <= self.stamp)

    @property
    def counted(self) -> tuple[Match, ...]:
        """The matches before the date that Wikipedia's season table counts."""
        return tuple(m for m in self.played if m.key in self.boxed and self._tabled(m))

    @property
    def through(self) -> Match | None:
        """The latest match the facts count."""
        return self.counted[-1] if self.counted else None

    def table_day(self) -> str | None:
        """The day the season table's counts run to, before the date."""
        last = self.through
        return _iso(derive.day_of(last)) if last is not None else None

    # -- availability

    def availability(self, criterion: str) -> Availability:
        """Whether a criterion can be read for this pick, and why not (REC 3.5)."""
        item = c.CATALOGUE[criterion]
        if item.withdrawn:
            return Availability(False, item.withdrawn)
        if criterion in ("named", "named_last", "assists") and not self.inputs.fd_on:
            return Availability(False, OFF["fd"])
        if criterion in ("named", "named_last") and not self.inputs.named:
            return Availability(False, OFF["named_unread"])
        if criterion == "assists":
            if all(self.inputs.scorers.get(slug) is None for slug in _FD_COMPETITIONS):
                return Availability(False, OFF["scorers_unread"])
            if self.fd_later:
                return Availability(False, OFF["later_fd"])
        if criterion in ("last", "load", "rest", "venue_apps", "band_apps") and not self.grid:
            return Availability(False, OFF["revisions_down" if self.inputs.revisions_down
                                           else "revisions"])
        if criterion in ("band_apps", "band_goals"):
            band = self.band()
            if isinstance(band, str):
                return Availability(False, band)
        if criterion == "venue_apps" and self.fixture.venue == "neutral":
            return Availability(False, OFF["venue_neutral"])
        if criterion == "h2h_goals" and self.inputs.past is None:
            return Availability(False, OFF["h2h_unread"])
        return Availability(True)

    # -- the facts

    def facts(self, key: str) -> dict[str, Fact]:
        """Every player's fact for one token key ("apps", "last@6")."""
        if key not in self._facts:
            name, _, window = key.partition("@")
            available = self.availability(name)
            if not available.available:
                self._facts[key] = {p.id: Fact(key, None, missing=available.why,
                                               source=c.CATALOGUE[name].sources[0],
                                               evidence=c.CATALOGUE[name].evidence)
                                    for p in self.players}
            else:
                reader = getattr(self, f"_{name}")
                found = reader(key, int(window)) if window else reader(key)
                evidence = c.CATALOGUE[name].evidence
                self._facts[key] = {pid: fact if fact.evidence == evidence
                                    else replace(fact, evidence=evidence)
                                    for pid, fact in found.items()}
        return self._facts[key]

    def fact(self, player: str, key: str) -> Fact:
        return self.facts(key)[player]

    def values(self, keys: Iterable[str]) -> dict[str, dict[str, Value]]:
        """Each player's values by token key, as ``assign.Facts`` takes them."""
        wanted = [k for k in dict.fromkeys(keys) if k != "pos"]
        found: dict[str, dict[str, Value]] = {p.id: {} for p in self.players}
        for key in wanted:
            for pid, fact in self.facts(key).items():
                found[pid][key] = fact.value
        return found

    # -- Wikipedia's season table

    def _line_counts(self, pid: str, what: str, competitions: Sequence[str]
                     ) -> tuple[int | None, str | None, tuple[tuple[str, int | None], ...]]:
        """His count of ``what`` (appearances or goals) in ``competitions``, taken back to the
        fixture's day; (value, why missing, split by competition)."""
        mine = self.lines.get(pid)
        if not mine:
            return None, MISSING["no_line"], ()
        split = []
        for slug in competitions:
            line = mine.get(slug)
            raw = getattr(line, what) if line is not None else None
            if raw is None:
                return None, MISSING["blank"], ()
            back = self._after(pid, slug, what)
            if back is None:
                return None, MISSING["later"], ()
            split.append((slug, raw - back))
        return sum(n for _, n in split), None, tuple(split)

    def _after(self, pid: str, slug: str, what: str) -> int | None:
        """What the season table counts for him in ``slug`` on or after the fixture's day:
        his appearances (the grid) or goals (the boxes) in those matches; ``None`` where they
        can't be told apart."""
        found = 0
        for match in self.later:
            if match.competition != slug:
                continue
            if what == "appearances":
                state = self.states.get((pid, match.key)) if self.grid else None
                if state == "appeared":
                    found += 1
                elif state != "did_not_appear":
                    return None
            else:
                goals = self._box_goals(match)
                if goals is None:
                    return None
                found += goals.get(pid, 0)
        return found

    def _competitions(self) -> list[str]:
        return [s for s in self.columns if s in BY_SLUG]

    def _out_of(self, competition: str | None = None) -> int:
        return sum(1 for m in self.counted if competition is None or m.competition == competition)

    def _apps(self, key: str) -> dict[str, Fact]:
        comps = self._competitions()
        out = self._out_of()
        found = {}
        for p in self.players:
            value, why, split = self._line_counts(p.id, "appearances", comps)
            found[p.id] = Fact(key, value, out, as_of=self.table_day(), missing=why,
                               split=tuple((BY_SLUG[s].name, n) for s, n in split))
        return found

    def _apps_comp(self, key: str) -> dict[str, Fact]:
        slug = self.fixture.competition
        out = self._out_of(slug)
        found = {}
        for p in self.players:
            value, why, _ = self._line_counts(p.id, "appearances", [slug])
            found[p.id] = Fact(key, value, out, as_of=self.table_day(), missing=why)
        return found

    def _goals(self, key: str) -> dict[str, Fact]:
        comps = self._competitions()
        apps = self.facts("apps")
        found = {}
        for p in self.players:
            value, why, split = self._line_counts(p.id, "goals", comps)
            found[p.id] = Fact(key, value, apps[p.id].value, as_of=self.table_day(),
                               missing=why, split=tuple((BY_SLUG[s].name, n) for s, n in split))
        return found

    def _goals_comp(self, key: str) -> dict[str, Fact]:
        slug = self.fixture.competition
        apps = self.facts("apps_comp")
        found = {}
        for p in self.players:
            value, why, _ = self._line_counts(p.id, "goals", [slug])
            found[p.id] = Fact(key, value, apps[p.id].value, as_of=self.table_day(),
                               missing=why)
        return found

    def _cards(self, key: str, fields: tuple[str, ...], why: str) -> dict[str, Fact]:
        found = {}
        for p in self.players:
            mine = self.lines.get(p.id)
            if self.later:
                found[p.id] = Fact(key, None, missing=MISSING["later_all"])
                continue
            if not mine:
                found[p.id] = Fact(key, None, missing=MISSING["no_line"])
                continue
            value = _sum(getattr(line, name) for line in mine.values() for name in fields)
            apps = self.facts("apps")[p.id].value
            found[p.id] = Fact(key, value, apps, as_of=self.table_day(),
                               missing=None if value is not None else why)
        return found

    def _yellow(self, key: str) -> dict[str, Fact]:
        return self._cards(key, ("yellow", "second_yellow"), MISSING["cards_unlisted"])

    def _red(self, key: str) -> dict[str, Fact]:
        return self._cards(key, ("red", "second_yellow"), MISSING["cards_unlisted"])

    def _clean_sheets(self, key: str) -> dict[str, Fact]:
        return self._cards(key, ("clean_sheets",), MISSING["sheets_unlisted"])

    # -- the revision grid

    def _state(self, pid: str, match: Match) -> str:
        if match.key in self.unboxed:
            return "not_attributable"
        return self.states.get((pid, match.key), "not_attributable")

    def _appeared(self, key: str, matches: Sequence[Match], *, strict: bool = False,
                  evidence: str = "DERIVED") -> dict[str, Fact]:
        """His appearances in ``matches``: (appeared, out of those attributable, how many
        are not); ``strict``: missing where one is not attributable."""
        last = _iso(derive.day_of(matches[-1])) if matches else None
        found = {}
        for p in self.players:
            if p.id not in self.rowed:
                found[p.id] = Fact(key, None, missing=MISSING["no_rows"], evidence=evidence)
                continue
            states = [self._state(p.id, m) for m in matches]
            appeared = states.count("appeared")
            unsettled = sum(s not in ("appeared", "did_not_appear") for s in states)
            if strict and unsettled:
                found[p.id] = Fact(key, None, len(matches), unsettled, as_of=last,
                                   evidence=evidence, missing=MISSING["load_unsettled"])
                continue
            found[p.id] = Fact(key, appeared, len(matches) - unsettled, unsettled, as_of=last,
                               evidence=evidence)
        return found

    def _last(self, key: str, window: int) -> dict[str, Fact]:
        return self._appeared(key, self.played[-window:] if window else ())

    def _load(self, key: str) -> dict[str, Fact]:
        start = self.day - timedelta(days=LOAD_DAYS)
        inside = [m for m in self.played if start <= derive.day_of(m) < self.day]
        return self._appeared(key, inside, strict=True)

    def _rest(self, key: str) -> dict[str, Fact]:
        found = {}
        for p in self.players:
            if p.id not in self.rowed:
                found[p.id] = Fact(key, None, missing=MISSING["no_rows"], evidence="DERIVED")
                continue
            value: int | None = None
            why = MISSING["no_appearance"]
            for match in reversed(self.played):
                state = self._state(p.id, match)
                if state == "appeared":
                    value, why = (self.day - derive.day_of(match)).days, None
                    break
                if state != "did_not_appear":
                    why = MISSING["rest_unsettled"]
                    break
            found[p.id] = Fact(key, value, evidence="DERIVED", missing=why,
                               as_of=_iso(derive.day_of(self.played[-1])) if self.played
                               else None)
        return found

    def _venue_apps(self, key: str) -> dict[str, Fact]:
        matches = [m for m in self.played if _venue(m) == self.fixture.venue]
        return self._appeared(key, matches)

    # -- the parts of the table

    def _places(self, day: date) -> dict[str, int]:
        """Each La Liga club's place (by key) in the table worked out from results before
        ``day``; empty where no result counts yet."""
        if day not in self._tables:
            rows = [m for m in self.inputs.league if m.competition == "la-liga"]
            places: dict[str, int] = {}
            if rows:
                table = derive.table(rows, view="all", before=day, competition="la-liga")
                if any(r.played for r in table.rows):
                    places = {r.team.key: r.position for r in table.rows}
                    for r in table.rows:
                        if r.team.fd_id is not None:
                            places[f"fd:{r.team.fd_id}"] = r.position
            self._tables[day] = places
        return self._tables[day]

    def _place_of(self, club: TeamRef, day: date) -> int | None:
        places = self._places(day)
        if club.fd_id is not None and f"fd:{club.fd_id}" in places:
            return places[f"fd:{club.fd_id}"]
        for row in self.inputs.league:
            for team in (row.home, row.away):
                if crosswalk.same_club(team, club) and team.key in places:
                    return places[team.key]
        return None

    def band(self) -> tuple[str, int | None] | str:
        """The fixture's part of the table: ("top" or "rest", the opponent's place) for La
        Liga, ("europe", None) for the Champions League; else why there is none."""
        slug = self.fixture.competition
        if slug == "champions-league":
            return ("europe", None)
        if slug != "la-liga":
            return OFF["band_cup"]
        if not self.inputs.league:
            return OFF["band_table"]
        place = self._place_of(self.fixture.opponent, self.day)
        if place is None:
            return OFF["band_unplaced"]
        return ("top" if place <= BAND_SPLIT else "rest", place)

    def band_words(self) -> str | None:
        band = self.band()
        if isinstance(band, str):
            return None
        return {"top": f"clubs in places 1–{BAND_SPLIT}",
                "rest": f"clubs in places {BAND_SPLIT + 1} and below",
                "europe": "Champions League opponents"}[band[0]]

    def band_matches(self) -> list[Match]:
        band = self.band()
        if isinstance(band, str):
            return []
        if band[0] == "europe":
            return [m for m in self.played if m.competition == "champions-league"]
        found = []
        for match in self.played:
            if match.competition != "la-liga":
                continue
            side = madrid_side(match)
            other = match.away if side == "home" else match.home
            place = self._place_of(other, derive.day_of(match))
            if place is None:
                continue    # before the table had a result: in neither part
            if (place <= BAND_SPLIT) == (band[0] == "top"):
                found.append(match)
        return found

    def _band_apps(self, key: str) -> dict[str, Fact]:
        return self._appeared(key, self.band_matches())

    def _band_goals(self, key: str) -> dict[str, Fact]:
        return self._scored(key, self.band_matches())

    # -- goals in the match boxes

    def _box_goals(self, match: Match, goals: Sequence[GoalEvent] | None = None,
                   side: str | None = None) -> dict[str, int] | None:
        """Each Real Madrid scorer's goals in ``match``'s box (own goals left out); ``None``
        where the box does not name every Real Madrid goal."""
        side = side or madrid_side(match)
        if side is None or match.key in self.unboxed:
            return None
        events = [g for g in (self.article.goals if goals is None else goals)
                  if g.match == match.key and g.side == side]
        result = getattr(match.result, side)
        if result is None or len(events) != result:
            return None
        found: dict[str, int] = {}
        for event in events:
            if event.own_goal:
                continue
            if event.scorer_key is None:
                return None
            found[event.scorer_key] = found.get(event.scorer_key, 0) + 1
        return found

    def _scored(self, key: str, matches: Sequence[Match], *,
                goals: Sequence[GoalEvent] | None = None, ids: Mapping[str, str] | None = None
                ) -> dict[str, Fact]:
        tallies = [self._box_goals(m, goals) for m in matches]
        settled = [t for t in tallies if t is not None]
        unsettled = len(tallies) - len(settled)
        last = _iso(derive.day_of(matches[-1])) if matches else None
        found = {}
        for p in self.players:
            pid = (ids or {}).get(p.id, p.id)
            value = sum(t.get(pid, 0) for t in settled)
            found[p.id] = Fact(key, value, len(settled), unsettled, as_of=last)
        return found

    def _goals_last(self, key: str, window: int) -> dict[str, Fact]:
        return self._scored(key, self.played[-window:] if window else ())

    def _h2h_goals(self, key: str) -> dict[str, Fact]:
        """Goals against this club since 2023/24: the earlier seasons' boxes (scorers by their
        article, ``person_key``) and this season's, before the date."""
        opponent = self.fixture.opponent
        meetings: list[tuple[Match, Sequence[GoalEvent], bool]] = []
        for article in self.inputs.past or ():
            for match in article.matches:
                if self._meets(match, opponent):
                    meetings.append((match, article.goals, True))
        for match in self.played:
            if self._meets(match, opponent):
                meetings.append((match, self.article.goals, False))
        meetings.sort(key=lambda item: (_kick(item[0]), item[2]))
        # One meeting, one row: a box another article repeats (the same Madrid day and
        # competition) is read once, this season's first.
        seen: set[tuple] = set()
        kept = []
        for item in sorted(meetings, key=lambda item: item[2]):
            mark = (derive.day_of(item[0]), item[0].competition)
            if mark not in seen:
                seen.add(mark)
                kept.append(item)
        meetings = sorted(kept, key=lambda item: _kick(item[0]))
        last = _iso(derive.day_of(meetings[-1][0])) if meetings else None
        found = {}
        for p in self.players:
            value = 0
            settled = unsettled = 0
            for match, goals, earlier in meetings:
                tally = self._box_goals(match, goals)
                if tally is None:
                    unsettled += 1
                    continue
                settled += 1
                pid = person_key(p.wp_title) if earlier and p.wp_title else p.id
                value += tally.get(pid, 0)
            found[p.id] = Fact(key, value, settled, unsettled, as_of=last)
        return found

    def _meets(self, match: Match, opponent: TeamRef) -> bool:
        side = madrid_side(match)
        if side is None or match.status != "FINISHED":
            return False
        day = derive.day_of(match)
        if day is None or day >= self.day:
            return False
        other = match.away if side == "home" else match.home
        return crosswalk.same_club(other, opponent)

    # -- football-data.org's matchday squads

    def squad_of(self, match: Match) -> MatchdaySquad | None:
        """``match``'s matchday squad where its lists are held and P-D7's checks pass."""
        if match.key not in self._squads:
            found = None
            if covers(match) and self.inputs.named is not None:
                appeared = [a for a in self.inputs.madrid.appearances if a.match == match.key]
                found = matchday_squad(match, self.inputs.madrid, dict(self.inputs.named),
                                       appeared=appeared, fd_on=self.inputs.fd_on)
            self._squads[match.key] = found
        squad = self._squads[match.key]
        return squad if squad is not None and squad.shown else None

    def _named(self, key: str, window: int) -> dict[str, Fact]:
        matches = self.played[-window:] if window else ()
        squads = [(m, self.squad_of(m)) for m in matches]
        shown = [(m, s) for m, s in squads if s is not None]
        unsettled = len(squads) - len(shown)
        last = _iso(derive.day_of(shown[-1][0])) if shown else None
        found = {}
        for p in self.players:
            if p.fd_id is None:
                found[p.id] = Fact(key, None, source=FD, evidence="DERIVED",
                                   missing=MISSING["not_joined"])
                continue
            if not shown:
                found[p.id] = Fact(key, None, len(matches), unsettled, source=FD,
                                   evidence="DERIVED", missing=MISSING["named_none"])
                continue
            value = sum(1 for _, s in shown if any(n.fd_id == p.fd_id for n in s.named))
            found[p.id] = Fact(key, value, len(shown), unsettled, source=FD, as_of=last,
                               evidence="DERIVED")
        return found

    def last_squad(self) -> tuple[Match, MatchdaySquad] | None:
        """Real Madrid's latest match before the date, with its squad where shown."""
        if not self.played:
            return None
        squad = self.squad_of(self.played[-1])
        return (self.played[-1], squad) if squad is not None else None

    def _named_last(self, key: str) -> dict[str, Fact]:
        latest = self.last_squad()
        found = {}
        for p in self.players:
            if p.fd_id is None:
                found[p.id] = Fact(key, None, source=FD, evidence="DERIVED",
                                   missing=MISSING["not_joined"])
            elif latest is None:
                found[p.id] = Fact(key, None, source=FD, evidence="DERIVED",
                                   missing=MISSING["named_last_none"])
            else:
                match, squad = latest
                found[p.id] = Fact(key, any(n.fd_id == p.fd_id for n in squad.named),
                                   source=FD, evidence="DERIVED",
                                   as_of=_iso(derive.day_of(match)))
        return found

    # -- football-data.org's scorers, and the date of birth

    def _assists(self, key: str) -> dict[str, Fact]:
        found = {}
        for p in self.players:
            if p.fd_id is None:
                found[p.id] = Fact(key, None, source=FD, missing=MISSING["not_joined"])
                continue
            split: list[tuple[str, int | None]] = []
            listed = False
            for slug in _FD_COMPETITIONS:
                lines = self.inputs.scorers.get(slug) or ()
                mine = [line for line in lines if _fd_id(line.person.key) == p.fd_id]
                if mine:
                    listed = True
                    split.append((BY_SLUG[slug].name, mine[0].assists))
            known = [n for _, n in split if n is not None]
            if not listed:
                found[p.id] = Fact(key, None, source=FD, missing=MISSING["assists_unlisted"])
            elif not known:
                found[p.id] = Fact(key, None, source=FD, missing=MISSING["assists_none"])
            else:
                found[p.id] = Fact(key, sum(known), source=FD,
                                   split=tuple((n, v) for n, v in split if v is not None))
        return found

    def _age(self, key: str) -> dict[str, Fact]:
        found = {}
        for p in self.players:
            if not p.born:
                found[p.id] = Fact(key, None, source=FD, missing=MISSING["no_birth"])
                continue
            born = date.fromisoformat(p.born[:10])
            found[p.id] = Fact(key, (self.day - born).days, source=p.born_source or FD,
                               as_of=self.day.isoformat())
        return found

    def age_of(self, player: str) -> tuple[int, int] | None:
        p = self.by_id[player]
        return age_parts(date.fromisoformat(p.born[:10]), self.day) if p.born else None


def _fd_id(key: str) -> int | None:
    parsed = parse(key)
    return parsed.fd_id if parsed is not None else None
