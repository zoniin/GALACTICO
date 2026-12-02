"""The season view of Player (``/players/{key}``), its JSON and panel (PR 6.6).
Built by wave P3-A.

**The page**, top to bottom (ADR-0034's answer-first template): the scope line (the club and
the season), the H1 (the player's name: Wikipedia's squad list's for a Real Madrid player,
football-data.org's for anyone else), the answer, then the player's broadcast card
(``ui-person-head``): his shirt number in display type (Real Madrid, Wikipedia's squad list)
or his position mark (anyone else; "—" read "Position not listed"), his club with its plate,
his facts (position, age and date of birth, nationality; for Real Madrid height and place of
birth where Wikidata states them for the player's own item), Follow and "Copy link", and the
season's figures, each the sum the Season table's last row prints. Then the tabs: Season (the
default), Matches and, for Real Madrid, Goals. The tab the address names is in the HTML;
another loads from ``/api/season/players/{key}/panel?tab=…`` on its first opening
(``Kit.tabs``). From 1100 px a rail holds the club's next match and the other players of his
position in the squad.

- **Season**: a table by competition in the fixed order, then all of them together. Real
  Madrid: appearances, goals, cards and clean sheets from Wikipedia's season article; assists
  and penalties from football-data.org's scorers lists of La Liga and the Champions League
  ("—" where the source records none, or where he is on no list: it records assists only for
  players who have scored). Anyone else: one row per competition whose scorers list holds him
  (goals, assists, penalties), and no appearance count (B1: ``playedMatches`` counts the
  matches a player was named for).
- **Matches**: the matches football-data.org names him for, newest first, each with its day,
  competition and his club's result letter, and his goals in it where Wikipedia's match
  reports or OpenLigaDB name him (PR 6.6), under PP-5's subtitle, verbatim.
- **Goals** (Real Madrid): each goal of his that Wikipedia's match reports name, by match,
  newest first, each with its minute and its penalty mark, the match's day, competition and
  opponent; a line where the season table counts a different number.

**Reads and budget** (PLAN 3.6, cold cap 2, and 1 more for another club's player's Matches
tab): the player (``Catalog.person``: the squads held, else football-data.org's person),
his club among the squads held (no request), Real Madrid's season (Wikipedia, no
football-data.org request), the scorers list of each league or league phase of his club, and
what the tab adds (the matches he was named for, his club's schedule). What the cap does not
reach is left out with the partial line and the degraded lifetime; the next view fills it.

**Addresses.** One canonical query: ``tab`` where not Season (Goals is Real Madrid's tab
only); any other spelling gets a 308. A key spelled out of the grammar gets a 308 to its folded
spelling; a key the catalogue resolves to another (``/players/70017``, a slug once the id is
known) a 308 to the player's own; an unknown key is the designed "Player not found".

Every sentence is ``player_copy``'s; every number a reply field or a sum a test recomputes
from the rows the reply holds; nothing missing is shown as 0 (R8). No shirt number appears for
another club's player, and football-data.org's ``shirtNumber`` is never read (PP-3: the
normaliser drops it). No image of a player is drawn (PP-7).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .... import site_nav
from ...feed import FeedError
from ...freshness import day_label
from ...openfootball import NoSeason
from .. import canon, crosswalk, derive, http
from .. import markup as ui
from ..budget import DEFERRED_LINE, Deferred, RequestBudget
from ..catalog import CATALOG_GATES, CREDIT_ORDER, NO_NAMED, Catalog, MadridFacts, cut_line
from ..competitions import BY_SLUG, COMPETITIONS, CompetitionConfig
from ..football_data import Unknown, madrid_day
from ..keys import MADRID_KEY, fold, parse
from ..model import (
    Freshness,
    GoalEvent,
    Match,
    Named,
    Person,
    PersonRef,
    ScorerLine,
    SquadEntry,
    Team,
    TeamRef,
    View,
    to_json,
)
from . import player_copy as copy
from . import season
from .competitions_copy import listing, stage_label
from .match_copy import minute as minute_text
from .team import SQUAD_FLOOR, age

router = APIRouter()

__all__ = ["router", "CAP", "MATCHES_EXTRA", "TABS", "MADRID_ROWS", "LIST_COMPETITIONS",
           "RAIL_SHOWN", "Ask", "ask_of", "LINES", "season_rows", "madrid_figures",
           "other_figures"]

CAP = 2
"""Player's cold cap (PLAN 3.6): the teams resource that holds him, or his person, and the
scorers lists."""
MATCHES_EXTRA = 1
"""What another club's player's Matches tab adds: the matches he was named for (PLAN 3.6)."""
TABS = ("season", "matches", "goals")
MADRID_ROWS = ("la-liga", "champions-league", "copa-del-rey", "supercopa")
"""Real Madrid's competitions, in the fixed order (PR 2.1), each a row of the Season table."""
LIST_COMPETITIONS = ("la-liga", "champions-league")
"""The competitions football-data.org's scorers lists cover for a Real Madrid player."""
RAIL_SHOWN = 8
_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_TO_COME = frozenset({"TIMED", "SCHEDULED"})
_DONE = frozenset({"FINISHED", "AWARDED"})
_LEAGUES = frozenset({"league", "league_phase"})

ABOUT_HEAD = ("His facts (position, date of birth, nationality) are football-data.org’s; a Real "
              "Madrid player’s name, shirt number and position are Wikipedia’s (the squad list "
              "and his article’s first listed position).")
ABOUT_WIKIDATA = ("Height and place of birth are Wikidata’s, read from his own item (the one "
                  "his Wikipedia article names), never matched by name.")
ABOUT_AGE = "Age is worked out from the date of birth at today’s date in Madrid."
ABOUT_LISTS = ("football-data.org records assists and penalties only for players on its "
               "scorers lists, which hold players with at least one goal; “—” means none is "
               "recorded.")
ABOUT_NAMED = ("Matches named for: football-data.org’s list of the La Liga and Champions "
               "League matches he was in the matchday squad for.")
ABOUT_GOALS = ("Goals by match: Wikipedia’s match reports for Real Madrid and OpenLigaDB’s "
               "goal reports, joined to him by name; own goals aren’t his and aren’t counted.")
ABOUT_LACKS = ("The free sources say nothing of line-ups, substitutions, injuries or market "
               "values, so this page doesn’t either.")
ABOUT_NO_FD = ("football-data.org can’t be read right now, so this page holds what Wikipedia "
               "carries.")
NOT_LOADED = "This player’s page is still loading."
COPY_LINK = "Copy link"
FULL_SQUAD = "Full squad"
NEXT_MATCH = "Next match"
IN_PLAY_NOW = "In play now"
TILE_APPS = "Appearances"
TILE_GOALS = "Goals"
TILE_ASSISTS = "Assists"
TILE_SHEETS = "Clean sheets"
LINES: tuple[str, ...] = (
    ABOUT_HEAD, ABOUT_WIKIDATA, ABOUT_AGE, ABOUT_LISTS, ABOUT_NAMED, ABOUT_GOALS, ABOUT_LACKS,
    ABOUT_NO_FD, NOT_LOADED, COPY_LINK, FULL_SQUAD, NEXT_MATCH, IN_PLAY_NOW, TILE_APPS, TILE_GOALS,
    TILE_ASSISTS, TILE_SHEETS, *copy.LINES,
)
"""Every fixed string this module serves, for the copy-guard test."""

_COPY_ICON = ('<svg class="page-copy-icon" viewBox="0 0 20 20" aria-hidden="true" '
              'focusable="false"><path d="M8.5 11.5a3.5 3.5 0 0 0 5 0l2.5-2.5a3.5 3.5 0 0 '
              '0-5-5l-1 1"/><path d="M11.5 8.5a3.5 3.5 0 0 0-5 0L4 11a3.5 3.5 0 0 0 5 5l1-1"/>'
              '</svg>')
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")
_SHORT_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                 "Dec")
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_OUTCOME_WORDS = {"W": "Won", "D": "Drew", "L": "Lost"}

e = ui.e


# ------------------------------------------------------------------ the address


@dataclass(frozen=True)
class Ask:
    """What a Player address asks for, in its canonical form."""

    tab: str = "season"

    def pairs(self) -> list[tuple[str, str]]:
        return [("tab", self.tab)] if self.tab != "season" else []


def ask_of(params: Any) -> Ask:
    """The canonical ``Ask`` of a query: an unknown tab is the default. Goals is Real
    Madrid's tab; the view sends another club's player's Goals address to his Season."""
    value = params.get("tab")
    tab = value.strip().casefold() if isinstance(value, str) else ""
    return Ask(tab=tab if tab in TABS else "season")


def _query(pairs: Sequence[tuple[str, str]]) -> str:
    return ("?" + urlencode(list(pairs))) if pairs else ""


def _href(key: str, ask: Ask) -> str:
    return f"/players/{key}" + _query(ask.pairs())


def _panel(key: str, ask: Ask) -> str:
    return f"/api/season/players/{key}/panel" + _query([("tab", ask.tab)])


# ------------------------------------------------------------------ reading, within the cap


@dataclass
class Reads:
    """What one view read: the views, whether a read the page needed was deferred, and the
    lines of a source that couldn't be read."""

    views: list[View] = field(default_factory=list)
    partial: bool = False
    down: list[str] = field(default_factory=list)

    def keep(self, view: View, *, needed: bool = True) -> View:
        self.views.append(view)
        if view.freshness.partial and needed:
            self.partial = True
        return view


async def _try(reads: Reads, call, *, required: bool = True) -> View | None:
    """A catalogue call's view; ``None`` where it was deferred (the page is partial when
    ``required``), its source is down, or it lists no such entry."""
    try:
        return reads.keep(await call())
    except (Unknown, NoSeason):
        return None
    except Deferred:
        if required:
            reads.partial = True
        return None
    except FeedError as error:
        if str(error) == DEFERRED_LINE:
            reads.partial = reads.partial or required
        elif str(error) not in reads.down:
            reads.down.append(str(error))
        return None


async def _held(reads: Reads, call) -> View | None:
    """A catalogue call answered only from what is held: no football-data.org request, and
    what isn't held yet leaves the page whole (the rail's next match, a row's schedule)."""
    with RequestBudget(0):
        try:
            found = await call()
        except FeedError:
            return None
    if found.freshness.partial and not found.value:
        return None
    return reads.keep(found, needed=False)


def _merged(reads: Reads, today: date, now: datetime) -> Freshness:
    through = max((v.freshness.through for v in reads.views if v.freshness.through),
                  default=None)
    lines = [f"Results through {day_label(through, today)}."] if through else []
    for view in reads.views:
        for line in view.freshness.lines:
            if line.startswith("Results through ") or line == DEFERRED_LINE:
                continue
            if line not in lines:
                lines.append(line)
    for line in reads.down:
        if line not in lines:
            lines.append(line)
    if reads.partial:
        lines.append(DEFERRED_LINE)
    checked = min((v.freshness.checked for v in reads.views), default=now.isoformat())
    return Freshness(through=through, checked=checked, lines=tuple(lines),
                     partial=reads.partial)


def _credits(reads: Reads) -> list[str]:
    used = {credit for view in reads.views for credit in view.credits}
    return [c for c in CREDIT_ORDER if c in used and c in site_nav.SOURCES]


def _missing_lines(reads: Reads) -> list[str]:
    return list(dict.fromkeys(m for v in reads.views for m in v.missing))


# ------------------------------------------------------------------ what a view read


@dataclass
class Facts:
    """What a Player view read."""

    person: Person
    now: datetime
    today: date
    fd: bool = False
    club: Team | None = None
    madrid: bool = False
    squads_unheld: int = 0
    mine: MadridFacts | None = None
    lines: dict[str, ScorerLine] = field(default_factory=dict)
    lists_read: list[str] = field(default_factory=list)
    lists_wanted: list[str] = field(default_factory=list)
    named: list[Named] | None = None
    named_outside: bool = False
    schedule: dict[str, Match] = field(default_factory=dict)
    goal_matches: dict[str, Match] = field(default_factory=dict)

    @property
    def ref(self) -> PersonRef:
        return self.person.ref


class Loading(Exception):
    """The player couldn't be found within the reads allowed (degraded, never a 404), or his
    source is down: the page says so."""

    def __init__(self, line: str, *, down: bool = False) -> None:
        super().__init__(line)
        self.down = down


def _fd_on(catalog: Catalog) -> bool:
    return catalog.football is not None and catalog.football.enabled


def _listed(catalog: Catalog, config: CompetitionConfig) -> bool:
    gate = config.gate or CATALOG_GATES.get(config.slug)
    return gate is None or gate in catalog.gates


def _same(entry: PersonRef, person: Person) -> bool:
    if entry.key == person.ref.key:
        return True
    parsed = parse(entry.key)
    return parsed is not None and parsed.fd_id is not None and parsed.fd_id == person.fd_id


def _holding(found: View, person: Person) -> Team | None:
    return next((team for team in found.value
                 if any(_same(entry.person, person) for entry in team.squad)), None)


async def _club_of(catalog: Catalog, person: Person) -> tuple[Team | None, int]:
    """The club whose squad lists ``person``, and how many competitions' squads are still
    unread. The squads held are looked in first (no request); then, within what is left of the
    view's cap, the squads not read yet, in the fixed order (PLAN 3.6: "the teams resource
    that holds him"), until one lists him or the cap is reached (the next view goes on). Real
    Madrid's is found in La Liga's."""
    fd = _fd_on(catalog)
    if not fd:
        # Without football-data.org the only squad is Real Madrid's (Wikipedia's list).
        try:
            with RequestBudget(0):
                madrid = await catalog.team(MADRID_KEY)
        except FeedError:
            return None, 1
        found = madrid.value
        listed = any(_same(entry.person, person) for entry in found.squad)
        return (found, 0) if listed else (None, 0)
    configs = [c for c in COMPETITIONS if _listed(catalog, c) and not c.madrid_only
               and c.fd_code is not None]
    unheld: list[CompetitionConfig] = []
    with RequestBudget(0):
        for config in configs:
            try:
                found = await catalog.teams(config.slug)
            except FeedError:
                unheld.append(config)
                continue
            if found.freshness.partial and not found.value:
                unheld.append(config)
                continue
            team = _holding(found, person)
            if team is not None:
                return team, 0
    for config in list(unheld):
        try:
            found = await catalog.teams(config.slug)
        except Deferred:
            break
        except FeedError as error:
            if str(error) == DEFERRED_LINE:
                break
            unheld.remove(config)  # its source has no squads for it: nothing more to read
            continue
        if found.freshness.partial and not found.value:
            break
        unheld.remove(config)
        team = _holding(found, person)
        if team is not None:
            return team, 0
    return None, len(unheld)


async def _read(request: Request, key: str, ask: Ask, reads: Reads, *, api: bool) -> Facts:
    """The reads of a Player view, within its cap: the player, his club among the squads
    held, his season, then what the tab asks for."""
    found = season(request)
    catalog = found.catalog
    now = catalog.now()
    today = madrid_day(now)
    lookup = f"{key}-player" if key.isdigit() else key
    try:
        view = await catalog.person(lookup)
    except (Unknown, NoSeason) as error:
        raise http.Missing("player", api=api, private=found.private) from error
    except Deferred as error:
        raise Loading(DEFERRED_LINE) from error
    except FeedError as error:
        raise Loading(str(error), down=str(error) != DEFERRED_LINE) from error
    reads.keep(view)
    facts = Facts(person=view.value, now=now, today=today, fd=_fd_on(catalog))
    if facts.ref.key != key:
        return facts  # the route answers with a 308 to the player's own key
    facts.club, facts.squads_unheld = await _club_of(catalog, facts.person)
    if facts.club is None and facts.squads_unheld:
        # A squad not held yet may list him: the page is partial, never "in no squad".
        reads.partial = True
    facts.madrid = facts.club is not None and crosswalk.is_madrid(facts.club.ref)
    if facts.madrid:
        mine = await _try(reads, catalog.madrid, required=False)
        if mine is not None:
            facts.mine = mine.value
    await _lists(catalog, reads, facts)
    if ask.tab == "matches":
        await _named(catalog, reads, facts)
    if ask.tab in ("matches", "goals") or facts.club is not None:
        await _schedule(catalog, reads, facts, cold=ask.tab == "matches")
    return facts


async def _lists(catalog: Catalog, reads: Reads, facts: Facts) -> None:
    """His line on each scorers list football-data.org keeps for his club's competitions
    (Real Madrid: La Liga and the Champions League), read cold within the cap."""
    if not _fd_on(catalog) or facts.club is None:
        return
    if facts.madrid:
        wanted = list(LIST_COMPETITIONS)
    else:
        wanted = [c.slug for c in COMPETITIONS if c.slug in facts.club.competitions
                  and c.fd_code is not None and _listed(catalog, c) and c.kind in _LEAGUES]
    facts.lists_wanted = [s for s in wanted if _listed(catalog, BY_SLUG[s])]
    for slug in facts.lists_wanted:
        view = await _try(reads, lambda s=slug: catalog.scorers(s))
        if view is None or (view.freshness.partial and not view.value):
            continue
        facts.lists_read.append(slug)
        line = next((x for x in view.value if _same(x.person, facts.person)), None)
        if line is not None:
            facts.lines[slug] = line


async def _named(catalog: Catalog, reads: Reads, facts: Facts) -> None:
    """The matches football-data.org names him for: under the view's cap for a Real Madrid
    player (the warm run reads his list each day), one request more for anyone else."""
    if not facts.fd:
        return
    if (not facts.madrid and facts.club is not None
            and not set(facts.club.competitions) & set(LIST_COMPETITIONS)):
        # football-data.org's list covers La Liga and the Champions League only: for a club
        # in neither it would be empty, and say nothing true. No request; the tab says so.
        facts.named_outside = True
        return
    if facts.madrid:
        view = await _try(reads, lambda: catalog.named(facts.ref.key))
    else:
        with RequestBudget(MATCHES_EXTRA):
            view = await _try(reads, lambda: catalog.named(facts.ref.key))
    if view is not None and not (view.freshness.partial and not view.value):
        facts.named = list(view.value)


async def _schedule(catalog: Catalog, reads: Reads, facts: Facts, *, cold: bool) -> None:
    """The matches a row may be drawn from: Real Madrid's season article's (no request), his
    club's schedule, and the seasons held of the competitions his named matches are in."""
    if facts.mine is not None:
        for match in facts.mine.article.matches:
            facts.schedule.setdefault(match.key, match)
            facts.goal_matches[match.key] = match
    if facts.club is not None:
        club = facts.club.ref.key

        def call():
            return catalog.team_matches(club)

        view = (await _try(reads, call, required=False) if cold else await _held(reads, call))
        if view is not None:
            for match in view.value:
                facts.schedule[match.key] = match
    # X-06: a Goals row's box the club's schedule didn't give football-data.org's match for
    # takes it from a season held (no request), so it is drawn as every other page draws it.
    boxes = {k for k, m in facts.goal_matches.items()
             if m.fd_id is not None and facts.schedule.get(k) is m}
    for slug in LIST_COMPETITIONS if boxes else ():
        if not _listed(catalog, BY_SLUG[slug]):
            continue
        held = await _held(reads, lambda s=slug: catalog.season_matches(s))
        for match in held.value if held is not None else ():
            if match.key in boxes:
                facts.schedule[match.key] = match
    wanted = {n.match for n in facts.named or ()} - set(facts.schedule)
    for slug in LIST_COMPETITIONS if wanted else ():
        if not _listed(catalog, BY_SLUG[slug]):
            continue

        def season_call(s=slug):
            return catalog.season_matches(s)

        # The Matches tab reads a season it needs within the cap (partial past it); the
        # other tabs only look in what is held.
        view = (await _try(reads, season_call) if cold else await _held(reads, season_call))
        if view is not None:
            for match in view.value:
                if match.key in wanted:
                    facts.schedule[match.key] = match


# ------------------------------------------------------------------ the season's figures


def season_rows(facts: Facts) -> list[dict[str, Any]]:
    """The Season table's rows, in the fixed order: each competition's figures (``None``
    where the source records none)."""
    if facts.madrid:
        mine = {line.competition: line for line in (facts.mine.article.lines
                                                     if facts.mine else ())
                if line.person.key == facts.ref.key}
        rows = []
        for slug in MADRID_ROWS:
            line = mine.get(slug)
            if line is None:
                continue
            listed = facts.lines.get(slug)
            rows.append({
                "competition": slug, "appearances": line.appearances, "goals": line.goals,
                "assists": listed.assists if listed is not None else None,
                "penalties": listed.penalties if listed is not None else None,
                "yellow": line.yellow, "second_yellow": line.second_yellow, "red": line.red,
                "clean_sheets": line.clean_sheets,
            })
        return rows
    return [{"competition": slug, "goals": line.goals, "assists": line.assists,
             "penalties": line.penalties}
            for slug in (c.slug for c in COMPETITIONS) if (line := facts.lines.get(slug))]


def _sum(values: Iterable[int | None]) -> int | None:
    found = list(values)
    if not found or any(v is None for v in found):
        return None
    return sum(v for v in found if v is not None)


def _all(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The last row: each column's sum where every row's value is known, else ``None``."""
    names = [k for k in (rows[0] if rows else {}) if k != "competition"]
    return {name: _sum(r[name] for r in rows) for name in names}


def madrid_figures(facts: Facts) -> list[copy.Row]:
    return [copy.Row(r["competition"], r["appearances"], r["goals"], r["clean_sheets"])
            for r in season_rows(facts)]


def other_figures(facts: Facts) -> list[copy.Listed]:
    return [copy.Listed(r["competition"], r["goals"], r["assists"])
            for r in season_rows(facts)]


def _loading(facts: Facts) -> bool:
    """Whether what the answer needs isn't read yet: a squad that may list him, Real Madrid's
    season article, or every scorers list of his club's leagues."""
    if facts.club is None:
        return bool(facts.squads_unheld)
    if facts.madrid:
        return facts.mine is None
    return bool(facts.lists_wanted) and not facts.lists_read


def _answer(facts: Facts) -> str:
    name = facts.ref.name
    if _loading(facts):
        return copy.loading_answer(name)
    if facts.club is None:
        return copy.no_squad_answer(name)
    if facts.madrid:
        return copy.madrid_answer(name, madrid_figures(facts), facts.person.group)
    return copy.other_answer(name, facts.club.ref.short, other_figures(facts),
                             group=facts.person.group, read=facts.lists_read)


# ------------------------------------------------------------------ small parts


def _card(title: str | None, body: str, *, meta: str = "", link: tuple[str, str] | None = None,
          level: int = 2, cls: str = "", head_id: str | None = None) -> str:
    head = ""
    if title is not None:
        way = f'<a href="{e(link[0])}">{e(link[1])}</a>' if link else ""
        count = f' <span class="season-card-meta">{e(meta)}</span>' if meta else ""
        hid = f' id="{e(head_id)}"' if head_id else ""
        head = (f'<div class="season-card-head"><h{level}{hid}>{e(title)}{count}</h{level}>'
                f"{way}</div>")
    extra = f" {cls}" if cls else ""
    return f'<section class="season-card{extra}">{head}{body}</section>'


def _figure(value: int | None) -> str:
    return "—" if value is None else str(value)


def _long_date(born: str | None) -> str | None:
    if not born:
        return None
    try:
        day = date.fromisoformat(born[:10])
    except ValueError:
        return None
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def _short_day(day: date | None) -> str:
    if day is None:
        return ""
    return f"{_DAYS[day.weekday()]} {day.day} {_SHORT_MONTHS[day.month - 1]}"


def _position(facts: Facts) -> str:
    """WP's first listed position for a Real Madrid player, else the squad group's word."""
    if facts.madrid and facts.person.positions:
        return facts.person.positions[0]
    return copy.GROUP_WORDS[facts.person.group]


def _mark(facts: Facts) -> tuple[str, str]:
    """The number or the position mark, and its words: the shirt number only for a Real
    Madrid player (Wikipedia's squad list; PP-3)."""
    if facts.madrid and facts.person.shirt is not None:
        return str(facts.person.shirt), f"Shirt number {facts.person.shirt}"
    group = facts.person.group
    return (group or "—"), copy.GROUP_WORDS[group]


def _comp_name(slug: str) -> str:
    config = BY_SLUG.get(slug)
    return config.name if config else slug


# ------------------------------------------------------------------ the head


def _facts_list(facts: Facts) -> list[tuple[str, str | None]]:
    person = facts.person
    years = age(person.born, facts.today)
    born = _long_date(person.born)
    age_text = (f"{years} ({born})" if years is not None and born else
                str(years) if years is not None else born)
    # His position is the card's eyebrow, over his name (PR 6.6's facts line, in the head).
    items: list[tuple[str, str | None]] = [
        ("Age", age_text),
        ("Nationality", person.nationality),
    ]
    if facts.madrid and person.qid:
        items.append(("Height", f"{person.height_cm} cm" if person.height_cm else None))
        items.append(("Born in", person.birthplace))
    return items


def _tiles(facts: Facts) -> tuple[str, list[dict[str, Any]]]:
    """The season's figures on the card: each the Season table's last row (PP-2)."""
    rows = season_rows(facts)
    if not rows:
        return "", []
    every = _all(rows)
    if facts.madrid:
        wanted = [(TILE_APPS, "appearances"), (TILE_GOALS, "goals")]
        if facts.person.group == "GK":
            wanted.append((TILE_SHEETS, "clean_sheets"))
    else:
        wanted = [(TILE_GOALS, "goals"), (TILE_ASSISTS, "assists")]
    items, payload = [], []
    for label, name in wanted:
        value = every.get(name)
        items.append(f'<li class="pl-tile"><span class="pl-tile-num">{_figure(value)}</span>'
                     f'<span class="pl-tile-label">{e(label)}</span></li>')
        payload.append({"label": label, "field": name, "value": value})
    scope = "All competitions" if facts.madrid else "Scorers lists"
    return (f'<div class="pl-tiles-wrap"><p class="pl-tiles-scope">{e(scope)} · '
            f'{e(site_nav.current_season(facts.today))}</p><ul class="pl-tiles" aria-label='
            f'"This season">{"".join(items)}</ul></div>'), payload


def _club_line(facts: Facts, links: ui.Links) -> str:
    club = facts.club
    if club is None:
        line = DEFERRED_LINE if facts.squads_unheld else copy.NOT_IN_SQUAD
        return f'<p class="pl-club pl-club-none">{e(line)}</p>'
    href = links.team(club.ref)
    name = (f'<a class="ui-club-name" href="{e(href)}">{e(club.ref.short)}</a>' if href
            else f'<span class="ui-club-name">{e(club.ref.short)}</span>')
    return (f'<p class="pl-club" data-club="{e(club.ref.key)}">'
            f"{ui.club_plate(club.ref, 32, hero=True)}{name}</p>")


def _copy_button() -> str:
    return (f'<button type="button" class="ui-btn page-copy" data-kit-copy>{_COPY_ICON}'
            f"{COPY_LINK}</button>")


def _hero(facts: Facts, links: ui.Links) -> tuple[str, list[dict[str, Any]]]:
    mark, mark_said = _mark(facts)
    numbered = facts.madrid and facts.person.shirt is not None
    actions = []
    if facts.person.fd_id is not None:
        actions.append(ui.follow_button("player", facts.person.fd_id, facts.ref.name))
    actions.append(_copy_button())
    eyebrow = _position(facts)
    tiles, tiles_json = _tiles(facts)
    body = ui.fact_list(_facts_list(facts), label="Player facts")
    html = (f'<section class="season-hero pl-hero ui-person-head" aria-labelledby="pl-hero-name"'
            f' data-person="{e(facts.ref.key)}">'
            f'<span class="pl-mark" data-kind="{"number" if numbered else "position"}" '
            f'aria-hidden="true">{e(mark)}</span>'
            f'<div class="pl-head"><p class="season-eyebrow">{e(eyebrow)}</p>'
            f'<p class="season-hero-name" id="pl-hero-name">{e(facts.ref.name)}'
            f'<span class="sr-only">, {e(mark_said)}</span></p>{_club_line(facts, links)}'
            f'{body}<div class="season-hero-actions">{"".join(actions)}</div></div>'
            f"{tiles}</section>")
    return html, tiles_json


# ------------------------------------------------------------------ the season tab


def _num_cell(value: int | None, col: str) -> str:
    return f'<td data-col="{col}">{_figure(value)}</td>'


def _comp_cell(slug: str, links: ui.Links) -> str:
    href = links.competition(slug)
    name = _comp_name(slug)
    inner = f'<a href="{e(href)}">{e(name)}</a>' if href else e(name)
    return f'<th scope="row" data-col="comp">{inner}</th>'


def _table(rows: Sequence[dict[str, Any]], columns: Sequence[tuple[str, str, str]],
           caption: str, links: ui.Links, *, cls: str) -> tuple[str, bool]:
    """A by-competition table: ``columns`` are (field, heading, abbreviation's words); the
    last row is every competition together. Returns the table and whether a "—" shows."""
    head = "".join(
        f'<th scope="col" data-col="{f}">'
        + (f'<abbr title="{e(title)}">{e(label)}</abbr>' if title else e(label)) + "</th>"
        for f, label, title in columns)
    body, dashes = [], False
    for row in rows:
        cells = "".join(_num_cell(row[f], f) for f, _, _ in columns)
        dashes = dashes or any(row[f] is None for f, _, _ in columns)
        body.append(f'<tr data-competition="{e(row["competition"])}">'
                    f'{_comp_cell(row["competition"], links)}{cells}</tr>')
    foot = ""
    if len(rows) > 1:
        every = _all(rows)
        dashes = dashes or any(every[f] is None for f, _, _ in columns)
        cells = "".join(_num_cell(every[f], f) for f, _, _ in columns)
        foot = (f'<tfoot><tr data-competition="all"><th scope="row" data-col="comp">All'
                f"</th>{cells}</tr></tfoot>")
    table = (f'<div class="ui-table-wrap"><table class="ui-table pl-table {cls}">'
             f'<caption class="pl-caption">{e(caption)}</caption><thead><tr>'
             f'<th scope="col" data-col="comp">Competition</th>{head}</tr></thead>'
             f'<tbody>{"".join(body)}</tbody>{foot}</table></div>')
    return table, dashes


def _pct(n: int, top: int) -> str:
    return f"{n / top * 100:.1f}%"


def _bars(rows: Sequence[dict[str, Any]]) -> str:
    """Appearances and goals by competition (Real Madrid), one pair of bars a competition,
    each measure on its own scale (the most in its column is the full bar; a Phase V decision,
    C07, said in words under the bars), drawn from the table's own rows: hidden from assistive
    technology, since the table says every number. Drawn as SVG (no inline style)."""
    known = [r for r in rows if r.get("appearances") is not None]
    if not known or not any(r["appearances"] for r in known):
        return ""
    top = max(r["appearances"] for r in known) or 1
    top_goals = max((r["goals"] or 0) for r in known) or 1
    items = []
    for row in known:
        apps, goals = row["appearances"], row["goals"]
        shapes = ['<rect class="pl-bar-rail" x="0" y="1" width="100%" height="10" rx="5"/>',
                  '<rect class="pl-bar-rail" x="0" y="15" width="100%" height="6" rx="3"/>']
        if apps:
            shapes.append(f'<rect class="pl-bar-apps" x="0" y="1" width="{_pct(apps, top)}" '
                          'height="10" rx="5"/>')
        if goals:
            shapes.append(f'<rect class="pl-bar-goals" x="0" y="15" width="'
                          f'{_pct(goals, top_goals)}" height="6" rx="3"/>')
        items.append(
            f'<li class="pl-bar"><span class="pl-bar-name">{e(_comp_name(row["competition"]))}'
            f'</span><svg class="pl-bar-svg" width="100%" height="22" focusable="false">'
            f'{"".join(shapes)}</svg><span class="pl-bar-nums"><b data-kind="apps">{apps}</b>'
            f'<b data-kind="goals">{_figure(goals)}</b></span></li>')
    legend = ('<ul class="pl-bar-legend"><li data-kind="apps">Appearances</li>'
              '<li data-kind="goals">Goals</li></ul>')
    return (f'<figure class="pl-bars" aria-hidden="true">{legend}'
            f'<ol class="pl-bar-list">{"".join(items)}</ol></figure>'
            f'<p class="pl-note pl-bar-scale">{e(copy.BARS_SCALE)}</p>')


def _season_panel(facts: Facts, links: ui.Links) -> tuple[str, dict]:
    rows = season_rows(facts)
    unread = _unread_lists(facts)
    payload: dict[str, Any] = {"rows": rows, "all": _all(rows) if rows else None,
                               "order": copy.SEASON_ORDER,
                               "sources": copy.MADRID_SOURCES if facts.madrid
                               else copy.OTHER_SOURCES,
                               "lists_read": list(facts.lists_read),
                               "lists_unread": unread}
    if facts.club is None:
        return ui.empty(DEFERRED_LINE if facts.squads_unheld else copy.NOT_IN_SQUAD), payload
    if not rows:
        if facts.madrid:
            line = DEFERRED_LINE if facts.mine is None else copy.madrid_answer(
                facts.ref.name, [], facts.person.group)
        else:
            line = (copy.NO_LIST_LINE if facts.lists_read or not facts.lists_wanted
                    else DEFERRED_LINE)
        return ui.empty(line), payload
    parts = []
    if facts.madrid:
        main, dash_main = _table(rows, (
            ("appearances", "Apps", "Appearances"), ("goals", "Goals", None),
            ("assists", "Ast", "Assists"), ("penalties", "Pens", "Penalties")),
            copy.MADRID_SOURCES, links, cls="pl-table-main")
        cards_cols = [("yellow", "Y", "Yellow cards"), ("second_yellow", "2Y",
                                                         "Second yellow cards"),
                      ("red", "R", "Red cards")]
        keeper = facts.person.group == "GK"
        carded = any(r[f] is not None for r in rows for f in ("yellow", "second_yellow", "red"))
        # "Not read yet" is told apart from "none recorded" (R8, V1-R-09): a scorers list
        # not read yet explains its competition's assists and penalties (and All's).
        legend = ""
        if unread:
            shown = [r["competition"] for r in rows if r["competition"] in unread]
            if shown:
                legend += (f'<p class="ui-leader-legend">'
                           f'{e(copy.lists_unread([_comp_name(c) for c in shown]))}</p>')
        if _dash_recorded(rows, unread):
            legend += f'<p class="ui-leader-legend">{e(ui.NONE_RECORDED)}</p>'
        foot = ""
        if not carded:
            # No row of Wikipedia's disciplinary table names him (or the table couldn't be
            # read, which the article's own line says): one line, never a column of dashes.
            foot = f'<p class="pl-note">{e(_cards_line(facts))}</p>'
        parts.append(_card("By competition", main + legend + foot + _bars(rows),
                           meta=site_nav.current_season(facts.today), cls="pl-season-card"))
        columns = ((cards_cols if carded else [])
                   + ([("clean_sheets", "CS", "Clean sheets")] if keeper else []))
        if columns:
            title = ("Cards and clean sheets" if carded and keeper else
                     "Cards" if carded else "Clean sheets")
            sources = (copy.CARDS_SOURCES if carded and keeper else
                       copy.DISCIPLINE_SOURCES if carded else copy.SHEETS_SOURCES)
            cards, dash_cards = _table(rows, columns, sources, links, cls="pl-table-cards")
            legend = (f'<p class="ui-leader-legend">{e(ui.NONE_RECORDED)}</p>'
                      if dash_cards else "")
            parts.append(_card(title, cards + legend, cls="pl-cards-card"))
    else:
        main, dashes = _table(rows, (
            ("goals", "Goals", None), ("assists", "Ast", "Assists"),
            ("penalties", "Pens", "Penalties")), copy.OTHER_SOURCES, links,
            cls="pl-table-main")
        legend = f'<p class="ui-leader-legend">{e(ui.NONE_RECORDED)}</p>' if dashes else ""
        notes = "".join(f'<p class="pl-note">{e(ui_line)}</p>' for ui_line in _cut_lines(facts))
        parts.append(_card("By competition", main + legend + notes,
                           meta=site_nav.current_season(facts.today), cls="pl-season-card"))
    # The order is printed where the table has an "All" row to order rows before.
    html = (f'<div class="pl-season">{"".join(parts)}</div>'
            + (ui.order_line(copy.SEASON_ORDER) if len(rows) > 1 else ""))
    return html, payload


def _unread_lists(facts: Facts) -> list[str]:
    """Real Madrid's scorers lists football-data.org keeps that weren't read for this view
    (its assists and penalties are "not read yet", not "none recorded")."""
    if not facts.madrid or not facts.fd:
        return []
    return [slug for slug in facts.lists_wanted if slug not in facts.lists_read]


_LISTED = ("assists", "penalties")


def _dash_recorded(rows: Sequence[dict[str, Any]], unread: Sequence[str]) -> bool:
    """Whether a "—" of the main table is a count the source records none of: one that a
    list not read yet doesn't explain."""
    fields = ("appearances", "goals", *_LISTED)
    for row in rows:
        for f in fields:
            if row[f] is None and not (f in _LISTED and row["competition"] in unread):
                return True
    if len(rows) > 1:
        every = _all(rows)
        explained = any(r["competition"] in unread for r in rows)
        return any(every[f] is None and not (f in _LISTED and explained) for f in fields)
    return False


def _cards_line(facts: Facts) -> str:
    """The line in place of a cards table no row of which names him: the article's own
    line where its disciplinary table couldn't be read."""
    failed = next((f.line for f in (facts.mine.article.failures if facts.mine else ())
                   if f.table == "discipline" and f.item is None), None)
    return failed or copy.NO_CARDS


def _cut_lines(facts: Facts) -> list[str]:
    """B2's stop line for each list that reached its limit (a player with fewer goals may be
    missing)."""
    return [cut_line(line.listed) for line in facts.lines.values() if line.cut]


# ------------------------------------------------------------------ the matches tab


def _goals_by_match(facts: Facts) -> dict[str, int]:
    """His goals in each match whose goals a source names: Real Madrid's from Wikipedia's
    match reports (every match of the article with a result), joined to him by key."""
    found: dict[str, int] = {}
    if facts.mine is None:
        return found
    for match in facts.mine.article.matches:
        if match.status in _DONE:
            found[match.key] = 0
    for goal in facts.mine.article.goals:
        if goal.scorer_key == facts.ref.key and not goal.own_goal and goal.match in found:
            found[goal.match] += 1
    return found


def _meta(match: Match) -> str:
    config = BY_SLUG.get(match.competition)
    stage = (f"Matchday {match.matchday}" if match.matchday is not None
             else stage_label(match.stage))
    where = " · ".join(p for p in (config.name if config else match.competition, stage) if p)
    day = ui.time_tag(match.kickoff_utc, "day", cls="pl-fixture-day")
    if not day:
        day = f'<span class="pl-fixture-day">{e(_short_day(derive.day_of(match)))}</span>'
    return f'{day}<span class="pl-fixture-comp">{e(where)}</span>'


def _scored(match: Match, goals: dict[str, int]) -> str:
    if match.status not in _DONE:
        return ""
    count = goals.get(match.key)
    if count is None:
        return ('<span class="pl-scored" data-goals="unknown">Goals —<span class="sr-only">'
                ", not named by a source this site reads</span></span>")
    if count == 0:
        return '<span class="pl-scored" data-goals="0">No goal</span>'
    return f'<span class="pl-scored" data-goals="{count}">Scored {count}</span>'


def _matches_panel(facts: Facts, links: ui.Links, checked: str) -> tuple[str, dict]:
    # Another club's player: the list's scope is said (V1-B1-06), and where his league is in
    # neither competition, so is that.
    # A club in the Champions League and not La Liga plays its league elsewhere.
    league_out = (not facts.madrid and facts.club is not None
                  and "la-liga" not in facts.club.competitions
                  and "champions-league" in facts.club.competitions)
    subtitle = f'<p class="pl-subtitle">{e(copy.NAMED_SUBTITLE)}</p>'
    scope = None
    if not facts.madrid:
        scope = copy.NAMED_SCOPE + (f" {copy.LEAGUE_NOT_LISTED}" if league_out else "")
        subtitle += f'<p class="pl-note">{e(scope)}</p>'
    payload: dict[str, Any] = {"subtitle": copy.NAMED_SUBTITLE, "scope": scope,
                               "order": copy.NAMED_ORDER, "matches": []}
    if facts.named_outside:
        return subtitle + ui.empty(copy.NAMED_OUTSIDE), payload
    if facts.named is None:
        return subtitle + ui.empty(DEFERRED_LINE if facts.fd else NO_NAMED), payload
    if not facts.named:
        empty = copy.NO_NAMED if facts.madrid else copy.NO_NAMED_SCOPED
        return subtitle + ui.empty(empty), payload
    goals = _goals_by_match(facts)
    club = facts.club.ref if facts.club is not None else None
    shown = sorted((facts.schedule[n.match] for n in facts.named if n.match in facts.schedule),
                   key=lambda m: m.kickoff_utc or m.key[-10:], reverse=True)  # NAMED_ORDER
    comps = [c.slug for c in COMPETITIONS if any(m.competition == c.slug for m in shown)]
    items, legend = [], False
    for match in shown:
        # Goals by match are named for Real Madrid's matches only (Wikipedia's reports):
        # another club's player's rows carry no Goals column (C08), never "Goals —" a row.
        scored = _scored(match, goals) if facts.madrid else ""
        legend = legend or 'data-goals="unknown"' in scored
        row = ui.match_row(match, checked=checked, links=links, outcome_for=club)
        items.append(f'<li class="pl-fixture"><p class="pl-fixture-meta">{_meta(match)}'
                     f'{scored}</p><ol class="ui-match-list">{row}</ol></li>')
        payload["matches"].append({"match": to_json(match), "goals": goals.get(match.key)
                                   if match.status in _DONE else None})
    missing = len(facts.named) - len(shown)
    note = (f'<p class="pl-note">{e(DEFERRED_LINE)}</p>' if missing else "")
    summary = f'<p class="pl-summary">{e(copy.named_line(len(shown), comps))}</p>'
    card = _card(None, f'<ol class="pl-fixtures" aria-label="Matches named for, newest first">'
                 f'{"".join(items)}</ol>', cls="pl-fixtures-card")
    tail = (f'<p class="ui-leader-legend">{e(ui.NONE_RECORDED)}</p>' if legend else "")
    payload["count"] = len(shown)
    return (subtitle + summary + card + tail + note + ui.order_line(copy.NAMED_ORDER)), payload


# ------------------------------------------------------------------ the goals tab


def _track(goals: Sequence[GoalEvent]) -> str:
    """The match's 90 minutes, half-time marked, a dot at each of his goals (a ring for a
    penalty); hidden from assistive technology, since the list beside it says each minute.
    Drawn as SVG (no inline style)."""
    marks = []
    for goal in goals:
        if goal.minute is None:
            continue
        at = min(goal.minute, 90) / 90 * 100
        kind = "pen" if goal.penalty else "goal"
        marks.append(f'<circle class="pl-track-goal" data-kind="{kind}" cx="{at:.1f}%" '
                     'cy="9" r="6"/>')
    if not marks:
        return ""
    return ('<svg class="pl-track" width="100%" height="18" aria-hidden="true" '
            'focusable="false"><rect class="pl-track-line" x="0" y="7" width="100%" '
            'height="4" rx="2"/><rect class="pl-track-half" x="50%" y="2" width="1" '
            f'height="14"/>{"".join(marks)}</svg>')


def _goals_panel(facts: Facts, links: ui.Links) -> tuple[str, dict]:
    payload: dict[str, Any] = {"order": copy.GOALS_ORDER, "matches": []}
    if facts.mine is None:
        return ui.empty(DEFERRED_LINE), payload
    mine = [g for g in facts.mine.article.goals
            if g.scorer_key == facts.ref.key and not g.own_goal]
    table = _sum(r["goals"] for r in season_rows(facts)) if season_rows(facts) else None
    if not mine:
        return ui.empty(copy.NO_GOALS), payload
    by_match: dict[str, list[GoalEvent]] = {}
    for goal in mine:
        by_match.setdefault(goal.match, []).append(goal)
    # X-06 (real-06): a box the crosswalk joined to football-data.org's match (the same key,
    # held in the schedule) is drawn from that match: its competition, matchday, kick-off,
    # result and the opponent's name and plate, as every other page draws it; the box gives
    # only his goals and their minutes. A box no held match joins keeps the article's words.
    matches = [_listed_match(facts, facts.goal_matches[k]) for k in by_match
               if k in facts.goal_matches]
    matches.sort(key=lambda m: m.kickoff_utc or m.key[-10:], reverse=True)
    cards = []
    for match in matches:
        goals = sorted(by_match[match.key],
                       key=lambda g: (g.minute is None, g.minute or 0, g.added or 0))
        side = _madrid_venue(match) or goals[0].side
        other = match.away if side == "home" else match.home
        venue = "home" if side == "home" else "away"
        if match.competition == "supercopa":
            venue = "neutral"
        items = "".join(
            f'<li class="pl-goal"><span class="pl-minute">{e(minute_text(g))}</span>'
            + ('<span class="pl-pen">pen.</span>' if g.penalty else "")
            + f'<span class="sr-only">{e(_goal_words(g))}</span></li>' for g in goals)
        result = ""
        if match.result.home is not None and match.result.away is not None:
            letter = (derive.outcome(facts.club.ref, match) if facts.club is not None
                      else None)
            chip = (f'<span class="ui-outcome" data-outcome="{letter}"><span aria-hidden="true">'
                    f'{letter}</span><span class="sr-only">{_OUTCOME_WORDS[letter]}, </span>'
                    "</span>" if letter else "")
            result = (f'<span class="pl-goal-result">{chip}<span class="pl-goal-score">'
                      f"{match.result.home}–{match.result.away}</span></span>")
        venue_word = {"home": "Home", "away": "Away", "neutral": "Neutral"}[venue]
        head = (f'<span class="pl-goal-when">{_meta(match)}</span>'
                f'<span class="pl-goal-opp">{ui.club_plate(other, 24)}<span class="pl-goal-v">'
                f'v</span><span class="pl-goal-name">{e(other.short)}</span>'
                f'<span class="pl-goal-venue">{venue_word}</span>{result}</span>')
        href = links.match(match)
        head_html = (f'<a class="pl-goal-head" href="{e(href)}">{head}</a>' if href
                     else f'<div class="pl-goal-head">{head}</div>')
        count = copy.goal_words(len(goals))
        cards.append(f'<li class="pl-goal-match" data-match="{e(match.key)}">{head_html}'
                     f'<div class="pl-goal-body">{_track(goals)}<ul class="pl-goal-list" '
                     f'aria-label="{e(count)}">{items}</ul></div></li>')
        payload["matches"].append({"match": match.key, "goals": [to_json(g) for g in goals]})
    listed = sum(len(by_match[m.key]) for m in matches)
    line = copy.goals_line(listed, table)
    summary = (f'<p class="pl-summary">{e(copy.goal_words(listed))} in Wikipedia’s match '
               f"reports.</p>")
    payload["count"] = listed
    payload["season_table"] = table
    note = f'<p class="pl-note">{e(line)}</p>' if line else ""
    return (summary + f'<ol class="pl-goal-matches">{"".join(cards)}</ol>' + note
            + ui.order_line(copy.GOALS_ORDER)), payload


def _listed_match(facts: Facts, box: Match) -> Match:
    """The match a Goals row is drawn from (X-06): football-data.org's, where the schedule
    holds one under the box's key (the crosswalk re-keyed the box to it), else the box."""
    held = facts.schedule.get(box.key)
    if held is None or held is box or held.fd_id is None or held.fd_id != box.fd_id:
        return box
    return held


def _madrid_venue(match: Match) -> str | None:
    """Real Madrid's side of ``match`` ("home" or "away"), where one side is theirs."""
    if crosswalk.is_madrid(match.home):
        return "home"
    if crosswalk.is_madrid(match.away):
        return "away"
    return None


def _goal_words(goal: GoalEvent) -> str:
    said = minute_text(goal).replace("’", "")
    return f"minute {said}" + (", penalty" if goal.penalty else "")


# ------------------------------------------------------------------ the rail


def _upcoming(facts: Facts) -> Match | None:
    found = [m for m in facts.schedule.values() if m.status in _TO_COME | _LIVE
             and (derive.day_of(m) or facts.today) >= facts.today]
    keyed = [m for m in found if m.fd_id is not None] or found
    return min(keyed, key=lambda m: m.kickoff_utc or (str(derive.day_of(m)) + "T99"),
               default=None)


def _squad_rail(facts: Facts, links: ui.Links) -> str:
    club = facts.club
    if club is None or (not facts.madrid and len(club.squad) < SQUAD_FLOOR):
        return ""
    group = facts.person.group
    mates: list[SquadEntry] = [x for x in club.squad if x.group == group
                               and not _same(x.person, facts.person)]
    if not mates:
        return ""
    if facts.madrid:
        mates.sort(key=lambda x: (x.shirt is None, x.shirt or 0, fold(x.person.name)))
        order = copy.SQUAD_ORDER_MADRID
    else:
        mates.sort(key=lambda x: (fold(x.person.name), x.person.key))
        order = copy.SQUAD_ORDER_OTHER
    items = []
    for mate in mates[:RAIL_SHOWN]:
        href = links.player(mate.person, club.ref)
        mark = (str(mate.shirt) if facts.madrid and mate.shirt is not None
                else (mate.group or "—"))
        name = (f'<a class="pl-mate-name" href="{e(href)}">{e(mate.person.name)}</a>' if href
                else f'<span class="pl-mate-name">{e(mate.person.name)}</span>')
        items.append(f'<li class="pl-mate"><span class="pl-mate-mark" aria-hidden="true">'
                     f"{e(mark)}</span>{name}</li>")
    href = links.team(club.ref)
    link = (f"{href}?tab=squad", FULL_SQUAD) if href else None
    title = f"{possessive_short(club.ref)} {copy.GROUP_PLURALS[group].lower()}"
    body = (f'<ol class="pl-mates">{"".join(items)}</ol>'
            f'<p class="ui-order">{e(order)}</p>')
    return _card(title, body, link=link, cls="pl-squad-card")


def possessive_short(ref: TeamRef) -> str:
    return copy.possessive(ref.short)


def _rail(facts: Facts, links: ui.Links) -> str:
    parts = []
    upcoming = _upcoming(facts)
    if upcoming is not None and facts.club is not None:
        card = ui.next_match(upcoming, team=facts.club.ref, links=links)
        title = IN_PLAY_NOW if upcoming.status in _LIVE else NEXT_MATCH
        parts.append(_card(title, f'<div class="season-card-body">{card}</div>',
                           cls="pl-next"))
    parts.append(_squad_rail(facts, links))
    return "".join(parts)


# ------------------------------------------------------------------ composing


@dataclass
class Composed:
    slots: dict[str, str]
    payload: dict
    state: str
    credits: list[str]
    name: str
    canonical: str
    madrid: bool
    moved: str | None = None
    tab_moved: bool = False


def _tabs_of(facts: Facts) -> tuple[str, ...]:
    return TABS if facts.madrid else TABS[:-1]


def _tablist(facts: Facts, ask: Ask, key: str) -> str:
    items = []
    for tab in _tabs_of(facts):
        on = tab == ask.tab
        target = Ask(tab=tab)
        items.append(
            f'<a class="ui-tab" role="tab" id="pl-tab-{tab}" href="{e(_href(key, target))}"'
            f' aria-controls="pl-panel-{tab}" aria-selected="{"true" if on else "false"}"'
            f' data-panel="{e(_panel(key, target))}">{copy.TAB_NAMES[tab]}</a>')
    return (f'<div class="ui-tablist pl-tabs" role="tablist" aria-label="{e(facts.ref.name)}"'
            f' data-kit-tabs>{"".join(items)}</div>')


def _panel_html(facts: Facts, ask: Ask, links: ui.Links, checked: str) -> tuple[str, dict]:
    if ask.tab == "matches":
        return _matches_panel(facts, links, checked)
    if ask.tab == "goals":
        return _goals_panel(facts, links)
    return _season_panel(facts, links)


def _about_credits(credits: Sequence[str]) -> str | None:
    if not credits:
        return None
    names = [site_nav.SOURCES[c].name for c in credits]
    return "Sources used on this page: " + listing(names) + "."


def _about(facts: Facts, credits: Sequence[str], fd_off: bool) -> list[str | None]:
    return [ABOUT_HEAD, ABOUT_WIKIDATA if facts.madrid else None, ABOUT_AGE,
            copy.MADRID_SOURCES if facts.madrid else copy.OTHER_SOURCES, ABOUT_LISTS,
            copy.SEASON_ORDER, ABOUT_NAMED, ABOUT_GOALS,
            copy.SQUAD_ORDER_MADRID if facts.madrid else copy.SQUAD_ORDER_OTHER,
            ABOUT_LACKS, ABOUT_NO_FD if fd_off else None, _about_credits(credits)]


def _state(facts: Facts, freshness: Freshness) -> str:
    if freshness.partial:
        return "degraded"
    return "player"


def _scope(facts: Facts) -> str:
    parts = [facts.club.ref.short if facts.club else None,
             site_nav.current_season(facts.today)]
    text = " · ".join(p for p in parts if p)
    return f'<p class="page-scope">{e(text)}</p>' if text else ""


async def compose(request: Request, key: str, ask: Ask, *, api: bool = False) -> Composed:
    found = season(request)
    catalog, links = found.catalog, found.links
    reads = Reads()
    with RequestBudget(CAP):
        facts = await _read(request, key, ask, reads, api=api)
    if facts.ref.key != key:
        return Composed(slots={}, payload={}, state="player", credits=[], name="",
                        canonical="", madrid=facts.madrid, moved=facts.ref.key)
    if ask.tab not in _tabs_of(facts):
        if not api:
            return Composed(slots={}, payload={}, state="player", credits=[], name="",
                            canonical=_href(key, Ask()), madrid=facts.madrid, tab_moved=True)
        ask = Ask()
    freshness = _merged(reads, facts.today, facts.now)
    checked = freshness.checked
    panel, panel_json = _panel_html(facts, ask, links, checked)
    credits = _credits(reads)
    answer = _answer(facts)
    hero, tiles_json = _hero(facts, links)
    panels = "".join(
        f'<div class="ui-tabpanel pl-panel" role="tabpanel" id="pl-panel-{tab}" '
        f'aria-labelledby="pl-tab-{tab}"'
        + (f" data-loaded>{panel}" if tab == ask.tab else " hidden>") + "</div>"
        for tab in _tabs_of(facts))
    fd_off = not _fd_on(catalog)
    person = facts.person
    payload = {
        "player": {"key": facts.ref.key, "name": facts.ref.name, "fd_id": person.fd_id,
                   "born": person.born, "age": age(person.born, facts.today),
                   "nationality": person.nationality, "group": person.group,
                   "position": _position(facts),
                   "shirt": person.shirt if facts.madrid else None,
                   "height_cm": person.height_cm if facts.madrid and person.qid else None,
                   "birthplace": person.birthplace if facts.madrid and person.qid else None,
                   "qid": person.qid},
        "club": ({"key": facts.club.ref.key, "name": facts.club.ref.name,
                  "short": facts.club.ref.short, "plate": facts.club.ref.plate,
                  "fd_id": facts.club.ref.fd_id} if facts.club else None),
        "madrid": facts.madrid, "answer": answer, "tab": ask.tab, "query": dict(ask.pairs()),
        "season": {"rows": season_rows(facts),
                   "all": _all(season_rows(facts)) if season_rows(facts) else None,
                   "order": copy.SEASON_ORDER},
        "figures": tiles_json, "panel": panel_json, "freshness": to_json(freshness),
        "credits": credits, "missing": _missing_lines(reads),
    }
    slots = {
        "scope": _scope(facts), "title": e(facts.ref.name), "answer": e(answer),
        "actions": "", "controls": "", "primary": hero,
        "tabs": _tablist(facts, ask, key) + panels, "rail": _rail(facts, links),
        "freshness": ui.freshness_line(freshness),
        "about": ui.about([line for line in _about(facts, credits, fd_off) if line]),
    }
    return Composed(slots=slots, payload=payload, state=_state(facts, freshness),
                    credits=credits, name=facts.ref.name, canonical=_href(key, ask),
                    madrid=facts.madrid)


def _loading_page(request: Request, key: str, error: Loading) -> Response:
    """The player couldn't be found within the reads allowed (or his source is down): the
    page says so, with the degraded lifetime (never a 404, never kept long)."""
    private = season(request).private
    line = error.args[0] if error.args else DEFERRED_LINE
    body = (ui.unavailable("football-data.org") if error.down else ui.empty(line))
    slots = {"scope": "", "title": e("Player"), "answer": e(NOT_LOADED), "actions": "",
             "controls": "", "primary": body, "tabs": "", "rail": "", "freshness": "",
             "about": ""}
    page = site_nav.page(request, "season_player", slots=slots, sources=[],
                         canonical=f"/players/{key}")
    # A source down is the designed 503, which no one keeps (V1-R-20); a deferral is 200.
    return http.html(page, "degraded", status=503 if error.down else 200, private=private)


# ------------------------------------------------------------------ routes


def _canonical_key(request: Request, key: str) -> Response | None:
    spelled = canon.spelling(key)
    if spelled is None:
        return None
    return canon.permanent(f"/players/{spelled}", list(request.query_params.multi_items()),
                           private=season(request).private)


def _redirect_query(request: Request, key: str, ask: Ask) -> Response | None:
    asked = list(request.query_params.multi_items())
    if asked == ask.pairs():
        return None
    return canon.permanent(f"/players/{key}", ask.pairs(), private=season(request).private)


@router.get("/players/{key}", response_class=HTMLResponse)
async def player_page(request: Request, key: str) -> Response:
    moved = _canonical_key(request, key)
    if moved is not None:
        return moved
    ask = ask_of(request.query_params)
    moved = _redirect_query(request, key, ask)
    if moved is not None:
        return moved
    private = season(request).private
    try:
        composed = await compose(request, key, ask)
    except Loading as error:
        return _loading_page(request, key, error)
    if composed.moved is not None:
        return canon.settle(request, "/players/", key, composed.moved, private=private)
    if composed.tab_moved:
        return canon.permanent(composed.canonical, private=private)
    page = site_nav.page(request, "season_player", slots=composed.slots, name=composed.name,
                         sources=composed.credits, canonical=composed.canonical,
                         nav="madrid" if composed.madrid else "leagues")
    return http.html(page, composed.state, private=private)


@router.get("/api/season/players/{key}")
async def player_json(request: Request, key: str) -> JSONResponse:
    private = season(request).private
    ask = ask_of(request.query_params)
    try:
        composed = await compose(request, key, ask, api=True)
    except Loading as error:
        return http.json({"detail": str(error.args[0] if error.args else DEFERRED_LINE)},
                         "degraded", status=503 if error.down else 200, private=private)
    if composed.moved is not None or composed.tab_moved:
        raise http.Missing("player", api=True, private=private)
    return http.json(composed.payload, composed.state, private=private)


@router.get("/api/season/players/{key}/panel", response_class=HTMLResponse)
async def player_panel(request: Request, key: str) -> Response:
    """One tab's panel, for ``Kit.tabs``: the reads of the page (held after its first view),
    within the cap."""
    private = season(request).private
    ask = ask_of(request.query_params)
    reads = Reads()
    links = season(request).links
    try:
        with RequestBudget(CAP):
            facts = await _read(request, key, ask, reads, api=True)
    except Loading as error:
        line = error.args[0] if error.args else DEFERRED_LINE
        return http.html(ui.empty(line), "degraded", status=503 if error.down else 200,
                         api=True, private=private)
    if facts.ref.key != key or ask.tab not in _tabs_of(facts):
        raise http.Missing("player", api=True, private=private)
    freshness = _merged(reads, facts.today, facts.now)
    panel, _ = _panel_html(facts, ask, links, freshness.checked)
    note = (f'<p class="page-freshness" data-partial>{e(DEFERRED_LINE)}</p>'
            if freshness.partial else "")
    return http.html(panel + note, _state(facts, freshness), api=True, private=private)
