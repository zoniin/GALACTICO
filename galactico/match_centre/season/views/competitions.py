"""The season view of Leagues (`/competitions`) and Competition (`/competitions/{slug}`), their
JSON and panels (PR 6.3, 6.4). Built by wave P1-B.

**Leagues** (``/competitions``): Real Madrid's place in each of its competitions and its next
match (the answer), a card for each of Madrid's competitions (its place, a table snippet around
Madrid, its next match; a cup's ties), then the other leagues grouped by area in the fixed order
(PR 2.1), each with its matchday and its leader. Cold cap: two football-data.org requests, spent
in this order: the competitions list, then Real Madrid's tables and matches, then the other
leagues' tables; whatever is not held past the cap is left out of its row and the page says it
is still loading (``budget.DEFERRED_LINE``).

**Competition** (``/competitions/{slug}``): the scope line, the answer, four tabs (Table,
Matches, Goals, Clubs; a cup Real Madrid's ties only, Matches alone) and, from 1100 px, a rail
with the matchday in course. The tab the address names is in the HTML; another loads from
``/api/season/competitions/{slug}/panel?tab=…`` on its first opening (``Kit.tabs``). Cold cap:
two requests (the table and the season's matches), plus one for the Goals or Clubs tab.

**Addresses.** One canonical query per view (PR 3.3): ``tab``, ``view``, ``after``,
``matchday``, ``stage``, ``list`` and ``club``, each only on the tab it serves, in that order,
none at its default; any other spelling gets a 308 to it. A slug spelled out of the grammar
gets a 308 to its folded spelling; an unknown slug is the designed "Competition not found"; a
competition this app does not list (a gate not passed, a competition football-data.org does not
reach) is "Competition not covered".

**Orders** (R1), each printed: tables as the source publishes them, or the derived order
(``derive.DERIVED_ORDER``) for Home, Away and a date; matches by day, then kick-off, then home
club; goals by goals then name, assists by assists then name (``catalog.SCORERS_ORDER``);
clubs A to Z; the competitions in the fixed order. Ties stay ties ("=3"). Zones come from
``zones.py`` alone, each citing its competition's published rules.

Every sentence is ``competitions_copy``'s; every number is a reply field or a derivation
``derive`` makes; nothing missing is shown as 0 (R8).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .... import site_nav
from ...feed import FeedError
from ...freshness import day_label
from ...openfootball import NoSeason
from .. import canon, crosswalk, derive, http, zones
from .. import markup as ui
from ..budget import DEFERRED_LINE, Deferred, RequestBudget
from ..catalog import CATALOG_GATES, CREDIT_ORDER, SCORERS_ORDER, Catalog, in_play_line
from ..catalog import table_note as _catalog_note
from ..competitions import BY_SLUG, COMPETITIONS, CompetitionConfig, season_year
from ..competitions import competition as competition_object
from ..football_data import AFTER_FINISH, KICKOFF_LEAD, PLAY, Unknown, madrid_day
from ..football_data import OFF_LINE as REFUSED_LINE
from ..keys import MADRID_KEY, fold
from ..model import (
    Competition,
    Freshness,
    Match,
    ScorerLine,
    StandingRow,
    Table,
    Team,
    TeamRef,
    View,
    to_json,
)
from ..wiki_season import MADRID_REF
from . import competitions_copy as copy
from . import season

router = APIRouter()

__all__ = ["router", "LEAGUES_CAP", "COMPETITION_CAP", "LAZY_CAP", "TABS", "VIEWS", "LISTS",
           "SHOWN", "MADRID_SLUGS", "Ask", "ask_of", "LINES"]

LEAGUES_CAP = 2
"""Leagues' cold cap (PLAN 3.6)."""
COMPETITION_CAP = 2
"""Competition's cold cap: the table and the season's matches (PLAN 3.6)."""
LAZY_CAP = 1
"""What a lazy tab (Goals, Clubs) may add (PLAN 3.6)."""
TABS = ("table", "matches", "goals", "clubs")
TAB_NAMES = {"table": "Table", "matches": "Matches", "goals": "Goals", "clubs": "Clubs"}
VIEWS = ("all", "home", "away")
VIEW_NAMES = {"all": "All matches", "home": "Home", "away": "Away"}
LISTS = ("goals", "assists")
LIST_NAMES = {"goals": "Most goals", "assists": "Assists, among scorers"}
SHOWN = 25
"""Scorers shown before "Players 26 to N" (PR 6.4)."""
MADRID_SLUGS = ("la-liga", "champions-league", "copa-del-rey", "supercopa")
"""Real Madrid's competitions, Leagues' first section (PR 6.3)."""
MOVED_DAYS = 4
"""A declared rule: a day of a matchday's list more than this many days from the matchday's
middle day is "played apart from the rest of the matchday's dates"."""
STRIP_LABELS = {"PLAYOFFS": "Play-offs", "LAST_32": "Round of 32", "LAST_16": "Round of 16",
                "QUARTER_FINALS": "Quarter-finals", "SEMI_FINALS": "Semi-finals",
                "THIRD_PLACE": "Third place", "FINAL": "Final", "GROUP_STAGE": "Groups"}
_TABLE_STAGES = frozenset({"REGULAR_SEASON", "LEAGUE_STAGE"})
_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_DONE = frozenset({"FINISHED", "AWARDED", "CANCELLED"})
_TO_COME = frozenset({"TIMED", "SCHEDULED", "IN_PLAY", "PAUSED"})
_STAGE = re.compile(r"[A-Z][A-Z0-9_]{1,39}")
_FD = "football_data_org"

# About lines (fixed; the copy-guard test reads them through LINES).
ABOUT_FD_TABLE = ("All matches: football-data.org’s table, positions as the source publishes "
                  "them.")
ABOUT_DERIVED = ("Home, Away and the table after a date are worked out here from the "
                 "season’s reported results.")
ABOUT_SETTLED = ("While a match is in play, or has just finished and the source’s table "
                 "doesn’t have its result yet, All matches is worked out here from finished "
                 "results too, and a line names the match.")
"""X-01: the settled table, said in About (root decision U3)."""
ABOUT_FORM = ("Form: each club’s last five results in this competition, oldest first, worked "
              "out here from the season’s matches. A match in play counts only once the "
              "source reports it finished.")
ABOUT_GOALS = ("Most goals and assists: football-data.org’s scorers list. The source records "
               "assists only for players who have scored.")
ABOUT_CLUBS = ("Clubs: the source’s list of this season’s clubs, with each club’s ground and "
               "coach as it states them.")
ABOUT_MATCHES = ("Matches: the season’s fixtures and results as the source lists them, by "
                 "matchday or stage; a rescheduled match stays under its own matchday, with "
                 "its actual date.")
ABOUT_LACKS = ("The free sources carry no appearances, minutes, cards or clean sheets across a "
               "competition, so this page lists goals and assists only.")
ABOUT_CUP = ("Real Madrid’s ties come from Wikipedia’s season article, its match boxes read "
             "through MediaWiki.")
ABOUT_CUP_GOALS = ("Goals: as Wikipedia’s match boxes name them. This site reads no "
                   "appearances, minutes or cards for these ties.")
"""Shown only where the page lists a goal (X-18, X0-real-15)."""
ABOUT_MADRID_ROW = "Real Madrid’s row is marked in bold; a club the address selects, in gold."
ABOUT_LEAGUES = ("Positions and points: each competition’s table as last read, the source’s "
                 "own where football-data.org is read, else worked out here from reported "
                 "results. A table not read yet shows no leader.")
ABOUT_MATCHDAYS = ("The number of matchdays is counted here from the season’s matches; where "
                   "they aren’t read yet, the current matchday is football-data.org’s.")
ABOUT_MATCHDAY_RULE = ("The current matchday is worked out from the season’s dates: the first "
                       "with a match still to be played whose matches mostly fall from three "
                       "days ago on, so a match brought forward from a later matchday doesn’t "
                       "move it on.")
ABOUT_NOT_REACHED = ("The free sources this site reads don’t reach the Conference League, the "
                     "FA Cup, the Coppa Italia, the Coupe de France or the DFB-Pokal, so they "
                     "aren’t listed. The Copa del Rey and the Supercopa de España appear "
                     "through Real Madrid’s own ties, from Wikipedia; this site doesn’t read "
                     "their other ties yet. The Europa League isn’t listed on this page yet.")
ABOUT_NO_FD = ("football-data.org can’t be read right now, so the list holds the competitions "
               "the free feeds carry.")
NO_TABLE = "This competition has no table in the sources this site reads."
NO_MATCHES = "No match of this selection is in the sources this site reads."
NO_SCORERS_YET = "No goal is listed for this competition yet."
NO_CLUBS = "The sources this site reads list no clubs for this competition yet."
COPY_LINK = "Copy link"
ON_A_DATE = "On a date"
"""The chip that opens the table-on-a-date form (X-16: closed, on the table's head line)."""

LINES: tuple[str, ...] = (
    ABOUT_FD_TABLE, ABOUT_DERIVED, ABOUT_SETTLED, ABOUT_FORM, ABOUT_GOALS, ABOUT_CLUBS,
    ABOUT_MATCHES, ABOUT_LACKS, ABOUT_CUP, ABOUT_CUP_GOALS, ABOUT_MADRID_ROW, ABOUT_LEAGUES,
    ABOUT_MATCHDAYS, ABOUT_MATCHDAY_RULE, ABOUT_NOT_REACHED,
    ABOUT_NO_FD, NO_TABLE, NO_MATCHES, NO_SCORERS_YET, NO_CLUBS, COPY_LINK, ON_A_DATE,
    *TAB_NAMES.values(), *VIEW_NAMES.values(), *LIST_NAMES.values(), *STRIP_LABELS.values(),
)
"""Every fixed string this module serves, for the copy-guard test."""

_COPY_ICON = ('<svg class="page-copy-icon" viewBox="0 0 20 20" aria-hidden="true" '
              'focusable="false"><path d="M8.5 11.5a3.5 3.5 0 0 0 5 0l2.5-2.5a3.5 3.5 0 0 '
              '0-5-5l-1 1"/><path d="M11.5 8.5a3.5 3.5 0 0 0-5 0L4 11a3.5 3.5 0 0 0 5 5l1-1"/>'
              '</svg>')
_CHEVRON = ('<svg class="cp-chevron" viewBox="0 0 20 20" aria-hidden="true" focusable="false">'
            '<path d="M8 5l5 5-5 5"/></svg>')

e = ui.e


# ------------------------------------------------------------------ the address


@dataclass(frozen=True)
class Ask:
    """What a Competition address asks for, in its canonical form."""

    tab: str = "table"
    view: str = "all"
    after: date | None = None
    matchday: int | None = None
    stage: str | None = None
    list: str = "goals"
    club: int | None = None

    def pairs(self, default_tab: str = "table") -> list[tuple[str, str]]:
        """The canonical query: each parameter its tab serves, none at its default."""
        found: list[tuple[str, str]] = []
        if self.tab != default_tab:
            found.append(("tab", self.tab))
        if self.tab == "table":
            if self.view != "all":
                found.append(("view", self.view))
            if self.after is not None:
                found.append(("after", self.after.isoformat()))
        if self.tab == "matches":
            if self.matchday is not None:
                found.append(("matchday", str(self.matchday)))
            elif self.stage is not None:
                found.append(("stage", self.stage))
        if self.tab == "goals" and self.list != "goals":
            found.append(("list", self.list))
        if self.tab == "table" and self.club is not None:
            found.append(("club", str(self.club)))
        return found


def _tabs_of(config: CompetitionConfig) -> tuple[str, ...]:
    return ("matches",) if config.madrid_only else TABS


def _default_tab(config: CompetitionConfig) -> str:
    return _tabs_of(config)[0]


def _season_start(config: CompetitionConfig, today: date) -> date:
    year = season_year(config, today)
    return date(year, 1, 1) if config.span == "calendar" else date(year, 7, 1)


def _whole(text: str | None, low: int, high: int) -> int | None:
    if text is None or not re.fullmatch(r"\d{1,10}", text.strip()):
        return None
    value = int(text)
    return value if low <= value <= high else None


def ask_of(params: Any, config: CompetitionConfig, today: date) -> Ask:
    """The canonical ``Ask`` of a query: an unknown or out-of-range value is dropped, and a
    parameter its tab does not serve is dropped."""
    def one(name: str) -> str | None:
        value = params.get(name)
        return value.strip() if isinstance(value, str) else None

    tabs = _tabs_of(config)
    tab = (one("tab") or "").casefold()
    tab = tab if tab in tabs else tabs[0]
    view = (one("view") or "all").casefold()
    view = view if view in VIEWS else "all"
    after = None
    try:
        after = date.fromisoformat(one("after") or "")
    except ValueError:
        after = None
    if after is not None and not _season_start(config, today) <= after < today:
        after = None
    stage = one("stage")
    stage = stage.upper() if stage and _STAGE.fullmatch(stage.upper()) else None
    listed = (one("list") or "goals").casefold()
    return Ask(tab=tab, view=view if tab == "table" else "all",
               after=after if tab == "table" else None,
               matchday=_whole(one("matchday"), 1, 99) if tab == "matches" else None,
               stage=stage if tab == "matches" else None,
               list=listed if tab == "goals" and listed in LISTS else "goals",
               club=_whole(one("club"), 1, 10**10) if tab == "table" else None)


def _href(slug: str, ask: Ask, config: CompetitionConfig) -> str:
    pairs = ask.pairs(_default_tab(config))
    query = "&".join(f"{name}={e(value)}" for name, value in pairs)
    return f"/competitions/{slug}" + (f"?{query}" if query else "")


def _panel(slug: str, ask: Ask, config: CompetitionConfig) -> str:
    pairs = [("tab", ask.tab)] + [p for p in ask.pairs(_default_tab(config)) if p[0] != "tab"]
    return f"/api/season/competitions/{slug}/panel?" + "&".join(f"{n}={e(v)}" for n, v in pairs)


# ------------------------------------------------------------------ reading, within the cap


def _now(catalog: Catalog) -> datetime:
    return catalog.now()  # the catalogue's clock: the stub's, in a test


@dataclass
class Reads:
    """What one page view read: the views, the parts left out, and whether the budget
    deferred a read the page needed."""

    views: list[View] = field(default_factory=list)
    partial: bool = False
    down: list[str] = field(default_factory=list)

    def keep(self, view: View) -> View:
        self.views.append(view)
        if view.freshness.partial:
            self.partial = True
        return view


async def _try(reads: Reads, call, *, required: bool = True) -> View | None:
    """A catalogue call's view, or ``None`` where it was deferred (the page is partial when
    ``required``) or its source is down. ``Unknown`` passes on (a 404)."""
    try:
        return reads.keep(await call())
    except (Unknown, NoSeason):
        raise
    except Deferred:
        if required:
            reads.partial = True
        return None
    except FeedError as error:
        reads.down.append(str(error))
        return None


async def _held(reads: Reads, call) -> View | None:
    """A catalogue call answered only from what the caches hold: no request is made."""
    with RequestBudget(0):
        try:
            found = await call()
        except FeedError:
            return None
    return None if found.freshness.partial else reads.keep(found)


async def _spare(reads: Reads, call) -> View | None:
    """A catalogue call read again within what the view's cap has left (a finish seen since
    its first read moves a season's version): its view is kept only where whole, so a
    request the cap has no room for leaves the page as it was, never partial."""
    budget = RequestBudget.current()
    if budget is not None and budget.spent >= budget.max_calls:
        return await _held(reads, call)
    try:
        found = await call()
    except FeedError:
        return None
    return None if found.freshness.partial else reads.keep(found)


def _merged(reads: Reads, today: date, now: datetime) -> Freshness:
    """One freshness for the page: the latest through-date, the earliest "as of", every
    view's own lines once, and the partial line where a needed read was deferred."""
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
    partial = reads.partial
    if partial:
        lines.append(DEFERRED_LINE)
    checked = min((v.freshness.checked for v in reads.views), default=now.isoformat())
    return Freshness(through=through, checked=checked, lines=tuple(lines), partial=partial)


def _credits(reads: Reads) -> list[str]:
    used = {credit for view in reads.views for credit in view.credits}
    return [c for c in CREDIT_ORDER if c in used and c in site_nav.SOURCES]


def _listed(catalog: Catalog, config: CompetitionConfig) -> bool:
    gate = config.gate or CATALOG_GATES.get(config.slug)
    return gate is None or gate in catalog.gates


# ------------------------------------------------------------------ season facts


def _is_madrid(ref: TeamRef) -> bool:
    return crosswalk.is_madrid(ref)


def _plays(match: Match) -> bool:
    return _is_madrid(match.home) or _is_madrid(match.away)


def _when(match: Match) -> str:
    return match.kickoff_utc or (str(derive.day_of(match) or "") + "T99")


def _upcoming(matches: Iterable[Match], today: date | None = None) -> Match | None:
    """The first match still to come or in play, by kick-off. With ``today``, a match not
    played whose day is past (a free file that lags lists it with no result) is not "next"."""
    found = [m for m in matches if m.status in _LIVE or (
        m.status in _TO_COME and (today is None or (derive.day_of(m) or today) >= today))]
    return min(found, key=_when) if found else None


def _last(matches: Iterable[Match]) -> Match | None:
    found = [m for m in matches if m.status in ("FINISHED", "AWARDED")]
    return max(found, key=_when) if found else None


def _matchdays(matches: Sequence[Match]) -> int | None:
    """How many matchdays the season's matches list (league or league phase)."""
    days = [m.matchday for m in matches if m.matchday is not None
            and (m.stage is None or m.stage in _TABLE_STAGES)]
    return max(days) if days else None


def _finished(matches: Sequence[Match]) -> bool:
    return bool(matches) and all(m.status in _DONE for m in matches)


def _current_stage(matches: Sequence[Match]) -> str | None:
    """The stage of the next match to come, else of the last one played (``None`` for a
    league's matches, which have no stage of their own)."""
    found = _upcoming(matches) or _last(matches)
    if found is None or found.stage in (None, "REGULAR_SEASON"):
        return None
    return found.stage


def _current_matchday(competition: Competition | None, matches: Sequence[Match],
                      now: datetime | None = None) -> int | None:
    """The matchday a page calls current (X-04): worked out from the season's matches where
    they are held (``_derived_matchday``, the declared rule, with ``now``), so two matches
    brought forward don't move it on for months (football-data.org read 23 on 2 December
    2026 while matchday 15 was the weekend's); football-data.org's only where they aren't
    (and only where it names no more matchdays than the season lists)."""
    if now is not None and _matchdays(matches) is not None:
        found = _derived_matchday(matches, now)
        if found is not None:
            return found
    current = competition.current_matchday if competition is not None else None
    of = _matchdays(matches)
    if current is not None and (of is None or current <= of):
        return current
    return None


def _derived_matchday(matches: Sequence[Match], now: datetime) -> int | None:
    """A declared rule (``ABOUT_MATCHDAY_RULE``): the first matchday, in number order, with a
    match still to be played whose matchday's middle kick-off is no more than three days
    past; else the last matchday listed. A straggler of an old matchday (postponed, or moved
    later) does not hold the count back, and a match brought forward does not push it on."""
    by_day: dict[int, list[date]] = {}
    for m in matches:
        day = derive.day_of(m)
        if day is not None and m.matchday is not None and (m.stage is None
                                                            or m.stage in _TABLE_STAGES):
            by_day.setdefault(m.matchday, []).append(day)
    if not by_day:
        return None
    floor = madrid_day(now) - timedelta(days=3)
    for matchday in sorted(by_day):
        days = sorted(by_day[matchday])
        due = any(m.status in _TO_COME and m.matchday == matchday for m in matches)
        if due and days[len(days) // 2] >= floor:
            return matchday
    return max(by_day)


def _default_matchday(current: int | None, matches: Sequence[Match]) -> tuple[int | None,
                                                                              str | None]:
    """The matchday (or stage) the Matches tab opens on: football-data.org's current
    matchday where known, else the next match's, else the last played."""
    in_table = [m for m in matches if m.stage is None or m.stage in _TABLE_STAGES]
    if current is not None and any(m.matchday == current for m in in_table):
        return current, None
    found = _upcoming(matches) or _last(matches)
    if found is None:
        return None, None
    if found.stage not in (None, *_TABLE_STAGES) and found.stage:
        return None, found.stage
    return found.matchday, None


def _first_day(matches: Sequence[Match]) -> date | None:
    days = [d for d in (derive.day_of(m) for m in matches) if d is not None]
    return min(days) if days else None


def _lively(matches: Sequence[Match], now: datetime) -> bool:
    """Whether a match is in play, or kicks off or finished near ``now`` (football-data.org's
    "near" window: thirty minutes before a kick-off to four hours after it)."""
    for match in matches:
        if match.status in _LIVE:
            return True
        if match.status in ("POSTPONED", "CANCELLED", "SUSPENDED") or not match.kickoff_utc:
            continue
        try:
            kickoff = datetime.fromisoformat(match.kickoff_utc.replace("Z", "+00:00"))
        except ValueError:
            continue
        if now - (PLAY + AFTER_FINISH) <= kickoff <= now + KICKOFF_LEAD:
            return True
    return False


def _asof(matches: Sequence[Match], fallback: str) -> str:
    """When the in-play rows shown were read: the newest stamp of their own football-data.org
    source (the today resource's, where it was laid over the season's), as Matches gives it;
    else ``fallback``."""
    stamps = [ref.checked for m in matches if m.status in _LIVE for ref in m.sources
              if ref.provider == _FD and ref.checked]
    return max(stamps) if stamps else fallback


def _table_stage(match: Match) -> bool:
    return match.stage is None or match.stage in _TABLE_STAGES or match.stage == "GROUP_STAGE"


# ------------------------------------------------------------------ the table


_FULL = ("pos", "club", "p", "w", "d", "l", "gf", "ga", "gd", "pts", "form")
_SNIPPET = ("pos", "club", "p", "gd", "pts")
_HEADS = {"pos": ("Pos", "Position"), "club": ("Club", None), "p": ("P", "Played"),
          "w": ("W", "Won"), "d": ("D", "Drawn"), "l": ("L", "Lost"),
          "gf": ("GF", "Goals for"), "ga": ("GA", "Goals against"),
          "gd": ("GD", "Goal difference"), "pts": ("Pts", "Points"), "form": ("Form", None)}
_OUTCOME = {"W": "won", "D": "drew", "L": "lost"}


def _signed(value: int) -> str:
    return f"+{value}" if value > 0 else ("0" if value == 0 else f"−{-value}")


def _form_cell(outcomes: Sequence[str]) -> str:
    if not outcomes:
        return ('<span class="ui-form-mini-none" aria-hidden="true">—</span>'
                '<span class="sr-only">No result yet</span>')
    count = len(outcomes)
    said = (f"Last {count} {'result' if count == 1 else 'results'}, oldest first: "
            + ", ".join(_OUTCOME[o] for o in outcomes))
    return (f'<span class="cp-form" aria-hidden="true">{ui.form_mini(outcomes)}</span>'
            f'<span class="sr-only">{e(said)}</span>')


def _window(rows: Sequence[StandingRow], around: int) -> list[int]:
    """The indexes a snippet shows: Real Madrid's row and ``around`` either side."""
    at = next((n for n, row in enumerate(rows) if _is_madrid(row.team)), 0)
    size = 2 * around + 1
    start = max(0, min(at - around, len(rows) - size))
    return list(range(start, min(len(rows), start + size)))


def table_markup(table: Table, *, links: ui.Links, marked: dict[int, zones.Zone] | None = None,
                 forms: dict[str, Sequence[str]] | None = None, selected: int | None = None,
                 mode: str = "full", caption: str | None = None, zero: bool = False,
                 order: str | None = None, around: int = 1) -> str:
    """A table in the class vocabulary of ``markup.standings`` (so the component sheet draws
    it), with what this page adds: each zone's words in its row's accessible name, the form
    letters with their words, and the season-not-started order (A to Z, no position).

    ``forms`` maps a club key to its letters, oldest first (the source's table carries none);
    ``selected`` is the football-data.org id the address selects (gold); Real Madrid's row is
    highlighted. ``mode="snippet"`` shows Madrid's row and ``around`` rows either side."""
    marked = marked or {}
    rows = list(table.rows)
    indexes = list(range(len(rows))) if mode == "full" else _window(rows, around)
    if zero:
        indexes = sorted(indexes, key=lambda n: (fold(rows[n].team.name), rows[n].team.key))
    columns = _FULL if mode == "full" else _SNIPPET
    has_form = forms is not None and any(forms.get(r.team.key) for r in rows) or any(
        r.form for r in rows)
    if not has_form:
        columns = tuple(c for c in columns if c != "form")
    head = "".join(
        f'<th scope="col" data-col="{col}">'
        + (f'<abbr title="{e(title)}">{e(label)}</abbr>' if title else e(label)) + "</th>"
        for col in columns for label, title in [_HEADS[col]])
    body = []
    for n in indexes:
        row = rows[n]
        zone = marked.get(n)
        attrs = f' data-club="{e(row.team.key)}"'
        if _is_madrid(row.team):
            attrs += " data-highlight"
        if selected is not None and row.team.fd_id == selected:
            attrs += ' data-selected aria-current="true"'
        if zone is not None:
            attrs += f' data-zone="{e(zone.id)}"'
        cells = []
        for col in columns:
            if col == "club":
                cells.append(f'<th scope="row" data-col="club">{ui.club_plate(row.team, 24)}'
                             f'{ui.club_name(row.team, links, competition=table.competition)}'
                             "</th>")
            elif col == "pos":
                shown = "—" if zero else (f"={row.position}" if row.shared else str(row.position))
                said = zones.row_words(zone)
                extra = f'<span class="sr-only">{e(said)}</span>' if said else ""
                cells.append(f'<td data-col="pos">{shown}{extra}</td>')
            elif col == "form":
                letters = (forms or {}).get(row.team.key, row.form)
                cells.append(f'<td data-col="form">{_form_cell(letters)}</td>')
            else:
                value = {"p": row.played, "w": row.won, "d": row.drawn, "l": row.lost,
                         "gf": row.goals_for, "ga": row.goals_against,
                         "gd": _signed(row.goal_difference), "pts": row.points}[col]
                cells.append(f'<td data-col="{col}">{e(value)}</td>')
        body.append(f"<tr{attrs}>{''.join(cells)}</tr>")
    named = f'<caption class="sr-only">{e(caption)}</caption>' if caption else ""
    shown_zones = zones.legend({n: z for n, z in marked.items() if n in indexes})
    keyed = "".join(f'<li data-zone="{e(z.id)}">{e(z.label)}</li>' for z in shown_zones)
    legend = f'<ul class="ui-standings-legend">{keyed}</ul>' if keyed else ""
    line = ui.order_line(order if order is not None else table.order) if mode == "full" else ""
    return (f'<div class="ui-standings cp-standings" data-mode="{mode}"><div '
            f'class="ui-table-wrap"><table class="ui-table ui-standings-table">{named}<thead>'
            f'<tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>{legend}'
            f"{line}</div>")


def _forms(table: Table, matches: Sequence[Match], today: date) -> dict[str, tuple[str, ...]]:
    """Each club's last five results up to today in the matches of the table's own stage (a
    group's for a group's table, the league phase's for its table): the form column of the
    source's table, which carries none."""
    if table.derived:
        return {row.team.key: row.form for row in table.rows}
    stages = {"GROUP_STAGE"} if table.group else {None, *_TABLE_STAGES}
    matches = [m for m in matches if m.stage in stages]
    if not matches:
        return {}
    tomorrow = today + timedelta(days=1)
    return {row.team.key: derive.form(row.team, matches, tomorrow).outcomes
            for row in table.rows}


# ------------------------------------------------------------------ small parts


def _card(title: str | None, body: str, *, meta: str = "", link: tuple[str, str] | None = None,
          level: int = 2, cls: str = "", tag: str = "section", head_id: str | None = None) -> str:
    head = ""
    if title is not None:
        way = f'<a href="{e(link[0])}">{e(link[1])}</a>' if link else ""
        count = f' <span class="season-card-meta">{e(meta)}</span>' if meta else ""
        hid = f' id="{e(head_id)}"' if head_id else ""
        head = (f'<div class="season-card-head"><h{level}{hid}>{e(title)}{count}</h{level}>'
                f"{way}</div>")
    extra = f" {cls}" if cls else ""
    return f'<{tag} class="season-card{extra}">{head}{body}</{tag}>'


def _link(href: str | None, body: str, cls: str) -> str:
    if href is None:
        return f'<span class="{cls}">{body}</span>'
    return f'<a class="{cls}" href="{e(href)}">{body}</a>'


def _copy_button() -> str:
    # The words in their own span: on a phone the button is its icon, its name kept (X-16).
    return (f'<button type="button" class="ui-btn page-copy" data-kit-copy>{_COPY_ICON}'
            f'<span class="page-copy-text">{COPY_LINK}</span></button>')


def _scope(parts: Iterable[str | None]) -> str:
    text = " · ".join(p for p in parts if p)
    return f'<p class="page-scope">{e(text)}</p>' if text else ""


def _day_heading(day: date, today: date) -> str:
    return copy.long_day(day, today)


def _about_credits(credits: Sequence[str]) -> str | None:
    if not credits:
        return None
    names = [site_nav.SOURCES[c].name for c in credits]
    return "Sources used on this page: " + copy.listing(names) + "."


# ------------------------------------------------------------------ Leagues


@dataclass
class LeagueRow:
    config: CompetitionConfig
    competition: Competition
    line: str | None = None
    leader: TeamRef | None = None
    leader_text: str | None = None
    table: Table | None = None
    madrid_row: StandingRow | None = None
    clubs: int = 0
    matches: list[Match] = field(default_factory=list)
    next_match: Match | None = None
    last_match: Match | None = None
    finished: bool = False
    read: bool = True

    def to_json(self, links: ui.Links) -> dict:
        return {
            "slug": self.config.slug, "name": self.config.name, "area": self.config.area,
            "kind": self.config.kind, "season": self.competition.season,
            "href": links.competition(self.config.slug), "line": self.line,
            "ties_only": self.config.madrid_only,
            "current_matchday": self.competition.current_matchday,
            "leader": to_json(self.leader) if self.leader else None,
            "leader_line": self.leader_text,
            "madrid": (None if self.madrid_row is None else {
                "position": self.madrid_row.position, "shared": self.madrid_row.shared,
                "points": self.madrid_row.points, "played": self.madrid_row.played,
                "of": self.clubs}),
            "next": to_json(self.next_match) if self.next_match else None,
            "last": to_json(self.last_match) if self.last_match else None,
            "finished": self.finished,
        }


async def _league_row(catalog: Catalog, reads: Reads, config: CompetitionConfig,
                      comp: Competition, now: datetime, *, madrid: bool) -> LeagueRow | None:
    """One competition's row of Leagues, or ``None`` where the sources can't reach it."""
    row = LeagueRow(config=config, competition=comp)
    down = len(reads.down)
    try:
        if config.madrid_only:
            season_view = await _try(reads, lambda: catalog.season_matches(config.slug))
            row.matches = list(season_view.value) if season_view else []
            row.read = season_view is not None
        else:
            if config.kind != "tournament":
                found = await _try(reads, lambda: catalog.table(config.slug))
                if found is not None:
                    row.table = found.value
            if madrid or config.kind == "tournament":
                season_view = await _try(reads, lambda: catalog.season_matches(config.slug),
                                         required=madrid)
            else:
                season_view = await _held(reads, lambda: catalog.season_matches(config.slug))
            row.matches = list(season_view.value) if season_view else []
            if row.table is not None and _lively(row.matches, now):
                # The season's rows are held now: the table again, settled (X-01).
                again = await _held(reads, lambda: catalog.table(config.slug))
                if again is not None:
                    row.table = again.value
    except (Unknown, NoSeason):
        return None
    if (row.table is None and not row.matches and not config.madrid_only
            and REFUSED_LINE in reads.down[down:]):
        # The source refuses it right now and nothing is held: no row, so Leagues never
        # links a page that can't answer (V1-R-07); it comes back once read.
        return None
    rows = list(row.table.rows) if row.table else []
    row.clubs = len(rows)
    row.madrid_row = next((r for r in rows if _is_madrid(r.team)), None)
    # Finished where football-data.org names the season's winner, or every match is played.
    row.finished = comp.winner is not None or _finished(row.matches)
    of = _matchdays(row.matches)
    stage = _current_stage(row.matches)
    if config.madrid_only:
        ties = [m for m in row.matches if _plays(m)]
        row.next_match, row.last_match = _upcoming(ties, madrid_day(now)), _last(ties)
        shown = row.next_match or row.last_match
        row.line = copy.stage_label(shown.stage) if shown else None
    else:
        if row.finished:
            row.line = "Finished"
        elif config.kind == "tournament":
            row.line = copy.stage_label(stage) if stage else None
        else:
            current = _current_matchday(comp, row.matches, now)
            row.competition = replace(comp, current_matchday=current)
            row.line = (copy.matchday_line(current, of, stage) if current is not None
                        else copy.stage_label(stage) if stage and stage not in _TABLE_STAGES
                        else copy.of_line(of))
        if madrid:
            mine = [m for m in row.matches if _plays(m)]
            row.next_match, row.last_match = _upcoming(mine, madrid_day(now)), _last(mine)
        if config.kind == "tournament" and row.finished:
            final = next((m for m in row.matches if m.stage == "FINAL"), None)
            if comp.winner is not None:
                row.leader, row.leader_text = comp.winner, f"{comp.winner.short} won"
            elif final is not None and final.winner in ("HOME_TEAM", "AWAY_TEAM"):
                won = final.home if final.winner == "HOME_TEAM" else final.away
                row.leader, row.leader_text = won, f"{won.short} won the final"
        elif rows:
            row.leader_text = copy.leader_line(rows)
            # One leader's plate; clubs level on points share the lead, so none is singled
            # out (R1: ties stay ties) and the line names them.
            sole = sum(1 for r in rows if r.points == rows[0].points) == 1
            row.leader = rows[0].team if row.leader_text and sole else None
    return row


def _leader_html(row: LeagueRow) -> str:
    if row.leader_text is None:
        return ""
    plate = ui.club_plate(row.leader, 24) if row.leader is not None else ""
    return f'<span class="cp-league-leader">{plate}<span>{e(row.leader_text)}</span></span>'


def _next_html(match: Match | None, links: ui.Links, *, label: str = "Next",
               neutral: bool = False) -> str:
    """A Madrid card's line for one match (its next, or a cup's last): the label, the
    opponent's plate and name, home or away, and the kick-off or the result; one link to the
    match page where the app serves it."""
    if match is None:
        return ""
    other = match.away if _is_madrid(match.home) else match.home
    side = "home" if _is_madrid(match.home) else "away"
    venue = "" if neutral else ("Home" if side == "home" else "Away")
    if match.status in _LIVE:
        when, label = ui.status(match), "In play"
    elif match.status in ("FINISHED", "AWARDED") and match.result.home is not None:
        mine, theirs = ((match.result.home, match.result.away) if side == "home"
                        else (match.result.away, match.result.home))
        won = {"HOME_TEAM": "home", "AWAY_TEAM": "away"}.get(match.winner or "")
        outcome = ("W" if won == side else "L" if won is not None else
                   "W" if mine > theirs else "L" if mine < theirs else "D")
        said = {"W": "Won", "D": "Drew", "L": "Lost"}[outcome]
        when = (ui.time_tag(match.kickoff_utc, "day") + f' <span class="cp-result" '
                f'data-outcome="{outcome}"><span class="sr-only">{said} </span>{mine}–{theirs}'
                "</span>")
    elif match.status == "TIMED":
        when = ui.time_tag(match.kickoff_utc, "day-time")
    else:
        word = ui.STATUS_WORDS.get(match.status, "") if match.status != "SCHEDULED" else ""
        when = ui.time_tag(match.kickoff_utc, "day") + (
            f' <span class="cp-mnext-tbc">{e(word)}</span>' if word else "")
    venue_html = f'<span class="cp-mnext-venue">{venue}</span>' if venue else ""
    body = (f'<span class="cp-mnext-label">{e(label)}</span>{ui.club_plate(other, 24)}'
            f'<span class="cp-mnext-who"><span class="cp-mnext-name">{e(other.short)}</span>'
            f'{venue_html}</span><span class="cp-mnext-when">{when}</span>')
    href = links.match(match)
    if href is None:
        return f'<p class="cp-mnext">{body}</p>'
    return f'<a class="cp-mnext" href="{e(href)}">{body}{_CHEVRON}</a>'


def _madrid_card(row: LeagueRow, links: ui.Links, today: date) -> str:
    config = row.config
    href = links.competition(config.slug)
    name = (f'<a href="{e(href)}">{e(config.name)}</a>' if href else e(config.name))
    meta = " · ".join(p for p in (config.area, copy.TIES_ONLY if config.madrid_only
                                  else row.line) if p)
    head = (f'<div class="season-card-head"><h3>{name}</h3>'
            f'<span class="season-card-meta">{e(meta)}</span></div>')
    parts, foot = [], ""
    if config.madrid_only:
        neutral = config.slug == "supercopa"
        if row.line:
            parts.append(f'<p class="cp-mstage">{e(row.line)}</p>')
        if not row.read:
            parts.append(f'<p class="cp-mempty">{e(copy.WIKI_UNREAD)}</p>')
        elif row.last_match is None and row.next_match is None:
            parts.append(f'<p class="cp-mempty">{e(copy.no_tie(config))}</p>')
        foot = (_next_html(row.last_match, links, label="Last", neutral=neutral)
                + _next_html(row.next_match, links, label="Next", neutral=neutral))
    else:
        own = row.madrid_row
        if own is not None:
            of = f" of {row.clubs}" if config.kind == "league_phase" else ""
            clubs = f" · {row.clubs} clubs" if config.kind == "league_phase" else ""
            said = (f"Real Madrid are {copy.place(own)}{of} with {copy.points(own.points)} "
                    f"from {copy.matches_word(own.played)}")
            pos = f"={own.position}" if own.shared else str(own.position)
            suffix = copy.ordinal(own.position)[len(str(own.position)):]
            form = derive.form(own.team, row.matches, today + timedelta(days=1))
            strip = (f'<span class="cp-mplace-form">{ui.form_strip(form)}</span>'
                     if form.results else "")
            parts.append(
                f'<div class="cp-mplace"><p class="sr-only">{e(said)}.</p>'
                f'<span class="cp-mplace-pos" aria-hidden="true">{e(pos)}'
                f'<span class="cp-mplace-suffix">{e(suffix)}</span></span>'
                f'<span class="cp-mplace-facts" aria-hidden="true"><span class="cp-mplace-pts">'
                f'{own.points} pts</span><span class="cp-mplace-sub">{own.played} played'
                f'{e(clubs)}</span></span>{strip}</div>')
            parts.append(table_markup(row.table, links=links, mode="snippet",
                                      caption=f"{config.name}: Real Madrid’s place"))
        elif row.table is None:
            parts.append(f'<p class="cp-mempty">{e(DEFERRED_LINE)}</p>')
        foot = _next_html(row.next_match, links)
    body = f'<div class="cp-mcard-body">{"".join(parts)}</div>{foot}'
    kind = ' data-kind="cup"' if config.madrid_only else ""
    return f'<li class="season-card cp-mcard"{kind}>{head}{body}</li>'


def _league_link(row: LeagueRow, links: ui.Links) -> str:
    href = links.competition(row.config.slug)
    meta = f'<span class="cp-league-meta">{e(row.line)}</span>' if row.line else ""
    body = (f'<span class="cp-league-main"><span class="cp-league-name">{e(row.config.name)}'
            f"</span>{meta}</span>{_leader_html(row)}")
    if href is None:
        return f'<li><span class="cp-league">{body}</span></li>'
    return f'<li><a class="cp-league" href="{e(href)}">{body}{_CHEVRON}</a></li>'


@dataclass
class Composed:
    """A composed page: its slots, its JSON, its state, freshness and credits."""

    slots: dict[str, str]
    payload: dict
    state: str
    credits: list[str]
    name: str | None = None
    canonical: str | None = None


async def compose_leagues(request: Request) -> Composed:
    found = season(request)
    catalog, links = found.catalog, found.links
    now = _now(catalog)
    today = madrid_day(now)
    reads = Reads()
    rows: list[LeagueRow] = []
    with RequestBudget(LEAGUES_CAP):
        comps = reads.keep(await catalog.competitions())
        listed = {c.slug: c for c in comps.value}
        ordered = ([c for c in COMPETITIONS if c.slug in MADRID_SLUGS]
                   + [c for c in COMPETITIONS if c.slug not in MADRID_SLUGS])
        for config in ordered:
            comp = listed.get(config.slug)
            if comp is None or not _listed(catalog, config):
                continue
            row = await _league_row(catalog, reads, config, comp, now,
                                    madrid=config.slug in MADRID_SLUGS)
            if row is not None:
                rows.append(row)
    madrid_rows = [r for r in rows if r.config.slug in MADRID_SLUGS]
    other_rows = [r for r in rows if r.config.slug not in MADRID_SLUGS]
    # The answer: Madrid's place in each table read; the next match only where every Madrid
    # competition's matches were read (a next match from part of them could skip one).
    places = [(r.config, r.madrid_row, r.clubs) for r in madrid_rows if r.madrid_row]
    every = all(r.matches or r.config.madrid_only for r in madrid_rows)
    upcoming = [(r.next_match, r.config) for r in madrid_rows if r.next_match is not None]
    nxt = min(upcoming, key=lambda pair: _when(pair[0])) if upcoming and every else None
    answer = copy.leagues_answer(places, nxt, MADRID_REF, today,
                                 competitions=[r.config for r in madrid_rows])
    freshness = _merged(reads, today, now)
    credits = _credits(reads)
    cards = "".join(_madrid_card(r, links, today) for r in madrid_rows)
    madrid_html = (
        '<section class="season-section cp-madrid" aria-labelledby="cp-madrid-head">'
        '<div class="season-section-head"><h2 id="cp-madrid-head">Real Madrid’s competitions'
        f'</h2></div><ul class="cp-mgrid">{cards}</ul></section>') if cards else ""
    areas: dict[str, list[LeagueRow]] = {}
    for row in other_rows:
        areas.setdefault(row.config.area, []).append(row)
    groups = "".join(
        f'<section class="cp-area" aria-labelledby="cp-area-{n}"><h3 class="cp-area-name" '
        f'id="cp-area-{n}">{e(area)}</h3><ul class="cp-league-list">'
        f'{"".join(_league_link(r, links) for r in rs)}</ul></section>'
        for n, (area, rs) in enumerate(areas.items()))
    more_html = (
        '<section class="season-section cp-more" aria-labelledby="cp-more-head">'
        '<div class="season-section-head"><h2 id="cp-more-head">More leagues</h2></div>'
        f'<div class="cp-areas">{groups}</div></section>') if groups else ""
    order = ui.order_line(copy.LEAGUES_ORDER)
    fd_off = catalog.football is None or not catalog.football.enabled
    about = [copy.LEAGUES_ORDER, ABOUT_LEAGUES, ABOUT_MATCHDAYS, ABOUT_MATCHDAY_RULE,
             ABOUT_NOT_REACHED,
             ABOUT_NO_FD if fd_off and catalog.football is not None else None,
             _about_credits(credits)]
    payload = {
        "answer": answer, "order": copy.LEAGUES_ORDER,
        "madrid": [r.to_json(links) for r in madrid_rows],
        "areas": [{"area": area, "competitions": [r.to_json(links) for r in rs]}
                  for area, rs in areas.items()],
        "freshness": to_json(freshness), "credits": credits,
        "missing": sorted({m for v in reads.views for m in v.missing}),
    }
    live = any(m.status in _LIVE for r in rows for m in r.matches)
    state = "degraded" if freshness.partial else ("competition_live" if live else "competition")
    count = len(rows)
    slots = {
        "scope": _scope([f"{count} {'competition' if count == 1 else 'competitions'}",
                         site_nav.current_season(today)]),
        "title": "Leagues", "answer": e(answer), "actions": _copy_button(), "controls": "",
        "primary": madrid_html + more_html + order, "tabs": "",
        "freshness": ui.freshness_line(freshness),
        "about": ui.about([line for line in about if line]),
    }
    return Composed(slots=slots, payload=payload, state=state, credits=credits,
                    canonical="/competitions")


# ------------------------------------------------------------------ Competition


@dataclass
class Facts:
    """What a Competition view read."""

    config: CompetitionConfig
    competition: Competition
    now: datetime
    season: list[Match] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    shown: list[Table] = field(default_factory=list)
    scorers: View | None = None
    teams: View | None = None
    season_read: bool = False
    table_read: bool = False
    table_lines: tuple[str, ...] = ()
    """The "all" tables view's own lines (the settled table's line among them, X-01)."""


def _missing(slug: str, *, api: bool, private: bool) -> http.Missing:
    return http.Missing("not_covered" if slug in BY_SLUG else "competition", api=api,
                        private=private)


async def _facts(request: Request, slug: str, ask: Ask, reads: Reads, today: date, *,
                 header: bool, api: bool) -> Facts:
    """The reads of a Competition view, within its cap: the "all" tables and the season's
    matches for the header (``header``) and the Table and Matches tabs, then the tab's own."""
    found = season(request)
    catalog = found.catalog
    config = BY_SLUG.get(slug)
    if config is None or not _listed(catalog, config):
        raise _missing(slug, api=api, private=found.private)
    year = season_year(config, today)
    comps = await _held(reads, catalog.competitions)
    comp = next((c for c in (comps.value if comps else ()) if c.slug == slug), None)
    facts = Facts(config=config, competition=comp or competition_object(config, year),
                  now=_now(catalog))
    try:
        if config.zones is not None and (header or ask.tab == "table"):
            view = await _try(reads, lambda: catalog.tables(slug))
            if view is not None:
                facts.tables, facts.table_read = list(view.value), True
                facts.table_lines = view.freshness.lines
        if header or ask.tab in ("table", "matches"):
            view = await _try(reads, lambda: catalog.season_matches(slug))
            if view is not None:
                facts.season, facts.season_read = list(view.value), True
        if facts.season_read and _lively(facts.season, facts.now):
            # A match in play, due or just finished (X-01, real-11): today's resource read
            # where the cap has a request to spare (never a lazy tab's), its rows laid over the
            # season's, and the table read again now the season's rows are held.
            await catalog.refresh_today(within=COMPETITION_CAP)
            again = await _spare(reads, lambda: catalog.season_matches(slug))
            if again is not None:
                facts.season = list(again.value)
            if facts.table_read:
                view = await _spare(reads, lambda: catalog.tables(slug))
                if view is not None:
                    facts.tables, facts.table_lines = list(view.value), view.freshness.lines
        if facts.season_read and config.kind != "tournament":
            facts.competition = replace(facts.competition, current_matchday=_current_matchday(
                facts.competition, facts.season, facts.now))
        if ask.tab == "table" and (ask.view != "all" or ask.after is not None) and \
                config.zones is not None:
            asked = "after" if ask.view == "all" else ask.view
            view = await _try(reads, lambda: catalog.tables(slug, asked, ask.after))
            facts.shown = list(view.value) if view is not None else []
        elif ask.tab == "table":
            facts.shown = facts.tables
        if ask.tab == "goals":
            facts.scorers = await _try(reads, lambda: catalog.scorers(slug))
        if ask.tab == "clubs":
            facts.teams = await _try(reads, lambda: catalog.teams(slug))
    except (Unknown, NoSeason) as error:
        raise _missing(slug, api=api, private=found.private) from error
    return facts


def _scope_line(facts: Facts, today: date) -> list[str | None]:
    config, comp = facts.config, facts.competition
    parts: list[str | None] = [config.area, comp.season]
    if config.madrid_only:
        return [*parts, copy.TIES_ONLY]
    if comp.winner is not None or (facts.season_read and _finished(facts.season)):
        return [*parts, "Finished"]
    stage = _current_stage(facts.season)
    of = _matchdays(facts.season)
    if config.kind == "tournament":
        return [*parts, copy.stage_label(stage)]
    current = _current_matchday(comp, facts.season, facts.now)
    if current is not None:
        return [*parts, copy.matchday_line(current, of, stage)]
    if stage and stage not in _TABLE_STAGES:
        return [*parts, copy.stage_label(stage)]
    return [*parts, copy.of_line(of)]


def _answer(facts: Facts, today: date) -> str:
    config = facts.config
    season_text = facts.competition.season
    if config.madrid_only:
        if not facts.season_read:
            return copy.WIKI_UNREAD
        ties = [m for m in facts.season if _plays(m)]
        return copy.cup_answer(config, _last(ties), _upcoming(ties, today), MADRID_REF, today)
    winner = facts.competition.winner
    finished = (facts.season_read and _finished(facts.season)) or winner is not None
    if config.kind == "tournament" and finished:
        final = next((m for m in facts.season if m.stage == "FINAL"), None)
        days = [d for d in (derive.day_of(m) for m in facts.season) if d]
        return copy.tournament_answer(config, season_text, final, max(days) if days else None,
                                      today, winner=winner)
    table = facts.tables[0] if facts.tables else None
    if table is not None and len(facts.tables) == 1:
        madrid = MADRID_REF if config.slug in MADRID_SLUGS else None
        sentence = copy.league_answer(table, config, source=not table.derived, madrid=madrid,
                                      finished=finished)
        if sentence:
            return sentence
        if facts.season_read:
            return copy.not_started(config, season_text, _first_day(facts.season), today)
    if config.kind == "tournament" and facts.season_read:
        stage = _current_stage(facts.season)
        nxt = _upcoming(facts.season, today)
        if stage and nxt is not None:
            day = derive.day_of(nxt)
            when = f" on {copy.long_day(day, today)}" if day else ""
            return (f"The {season_text} {config.name} is at the "
                    f"{copy.stage_label(stage).lower()}; the next match listed is "
                    f"{nxt.home.short} v {nxt.away.short}{when}.")
        if table is not None:
            sentence = copy.league_answer(table, config, source=not table.derived)
            if sentence and table.group:
                return f"{table.group}: {sentence}"
    if facts.season_read:
        return copy.not_started(config, season_text, _first_day(facts.season), today)
    return f"{config.name}, {season_text}: the table and matches are still loading."


def _tablist(slug: str, config: CompetitionConfig, ask: Ask) -> str:
    tabs = _tabs_of(config)
    if len(tabs) < 2:
        return ""
    items = []
    for tab in tabs:
        on = tab == ask.tab
        target = ask if on else Ask(tab=tab)
        href = e(_href(slug, target, config))
        items.append(
            f'<a class="ui-tab" role="tab" id="cp-tab-{tab}" href="{href}"'
            f' aria-controls="cp-panel-{tab}" aria-selected="{"true" if on else "false"}"'
            f' data-panel="{e(_panel(slug, target, config))}">{TAB_NAMES[tab]}</a>')
    return (f'<div class="ui-tablist cp-tabs" role="tablist" aria-label="{e(config.name)}" '
            f'data-kit-tabs>{"".join(items)}</div>')


def _segmented(label: str, items: Sequence[tuple[str, str, bool]]) -> str:
    links = "".join(
        f'<a href="{e(href)}"' + (' aria-current="true"' if on else "") + f">{_seg_label(text)}</a>"
        for text, href, on in items)
    return f'<nav class="cp-seg" aria-label="{e(label)}">{links}</nav>'


def _seg_label(text: str) -> str:
    """A segment's words; "All matches" reads "All" on a narrow phone, its name kept whole
    (" matches" is hidden from sight only, X-16)."""
    if text == VIEW_NAMES["all"]:
        # A no-break space: a flex item's leading space would be dropped ("Allmatches").
        return 'All<span class="cp-seg-more">&nbsp;matches</span>'
    return e(text)


def _table_note(facts: Facts) -> str | None:
    """X-01: the one line about a match in play or just finished, under the table's head.
    The catalogue's, where it served the settled table; else, while a match is in play, the
    line naming it (the table shown counts finished matches only), or, where the source's
    table counts it and couldn't be settled, the line that says so. Never "aren't in the
    table" beside a table that counts one."""
    if facts.config.zones is None:
        return None
    own = next((line for line in facts.table_lines if _catalog_note(line)), None)
    if own is not None:
        return own
    live = [m for m in facts.season if m.status in _LIVE and _table_stage(m)]
    if not live:
        return None
    source = facts.tables[0] if len(facts.tables) == 1 and not facts.tables[0].derived \
        else None
    if source is not None:
        counted = [m for m in facts.season if m.stage is None or m.stage in _TABLE_STAGES]
        if counted and derive.unsettled(
                source, derive.table(counted, view="all", competition=facts.config.slug),
                [club for m in live for club in (m.home, m.away)]):
            return copy.counted_live_line(live)
    return in_play_line(live)


def _on_a_date(slug: str, facts: Facts, ask: Ask, today: date) -> str:
    """The table-on-a-date form behind a closed chip (X-16: the table comes first on a phone);
    open where the address names a date, with the way back to the latest table."""
    config = facts.config
    first = _first_day(facts.season)
    low = max(_season_start(config, today), first) if first else _season_start(config, today)
    high = today - timedelta(days=1)
    hidden = "".join(f'<input type="hidden" name="{n}" value="{e(v)}">'
                     for n, v in replace(ask, after=None).pairs(_default_tab(config)))
    value = f' value="{ask.after.isoformat()}"' if ask.after else ""
    back = e(_href(slug, replace(ask, after=None), config))
    latest = (f'<a class="ui-btn ui-btn-ghost cp-latest" href="{back}">Latest table</a>'
              if ask.after else "")
    form = (f'<form class="cp-date" method="get" action="/competitions/{e(slug)}">{hidden}'
            f'<label for="cp-after">Choose a date</label><input class="ui-input" '
            f'type="date" id="cp-after" name="after" min="{low.isoformat()}" '
            f'max="{high.isoformat()}"{value} required>'
            f'<button type="submit" class="ui-btn">Show table</button></form>')
    return (f'<details class="cp-ondate"><summary class="ui-chip">{e(ON_A_DATE)}</summary>'
            f"{form}</details>{latest}")


def _note_html(note: str | None, facts: Facts) -> str:
    """The note under the table's head: one line. Its sentence whole, and on a phone, where
    the line names the matches in play, its short form in sight (the whole sentence kept for
    a screen reader, X-16)."""
    if not note:
        return ""
    live = [m for m in facts.season if m.status in _LIVE and _table_stage(m)]
    short = copy.in_play_short(live) if live and _catalog_note(note) and \
        "in play" in note else None
    tail = (f'<span class="cp-note-short" aria-hidden="true">{e(short)}</span>'
            if short else "")
    return (f'<p class="cp-note" data-tone="live"{" data-short" if short else ""}>'
            f'<span class="cp-note-long">{e(note)}</span>{tail}</p>')


def _table_card(title: str, meta: str, body: str, *, tools: str = "", note: str = "") -> str:
    """One table's card: its head line (the title, and for a league the view links and the
    date chip), the in-play line under it, then the table (X-16)."""
    tooled = " data-tools" if tools else ""
    count = f' <span class="season-card-meta">{e(meta)}</span>' if meta else ""
    return (f'<section class="season-card cp-table-card"><div class="season-card-head '
            f'cp-table-head"{tooled}><h2 class="cp-table-title">{e(title)}{count}</h2>{tools}'
            f"</div>{note}{body}</section>")


def _table_panel(slug: str, facts: Facts, ask: Ask, links: ui.Links, today: date) -> tuple[str,
                                                                                        dict]:
    config = facts.config
    if config.zones is None:
        return ui.empty(NO_TABLE), {"tables": []}
    tools = ""
    if config.kind in ("league", "league_phase"):
        seg = _segmented("Which matches count", [
            (VIEW_NAMES[v], _href(slug, replace(ask, view=v), config), v == ask.view)
            for v in VIEWS])
        tools = seg + _on_a_date(slug, facts, ask, today)
    # The in-play line is about the latest table: a table on a date stops before today.
    note = _table_note(facts) if ask.after is None else None
    notes = _note_html(note, facts)
    if not facts.shown:
        body = ui.empty(NO_TABLE) if facts.table_read or not facts.season_read else ui.empty(
            DEFERRED_LINE)
        head = f'<div class="cp-table-head cp-tools" data-tools>{tools}</div>' if tools else ""
        return head + notes + body, {"tables": [], "note": note}
    rule = zones.rule(slug, facts.competition.season)
    cards, payload = [], []
    final = next((m for m in facts.season if m.stage == "FINAL"), None)
    if config.kind == "tournament" and final is not None and final.status in _DONE:
        cards.append(_card("Final", ui.match_list([final], links=links, label="Final"),
                           meta=_day_heading(derive.day_of(final), today)
                           if derive.day_of(final) else "", cls="cp-final"))
    title = "All matches" if ask.view == "all" else f"{VIEW_NAMES[ask.view]} matches"
    one = len(facts.shown) == 1
    for n, table in enumerate(facts.shown):
        zero = all(r.played == 0 for r in table.rows)
        marked = ({} if zero or ask.view != "all" else zones.places(rule, table.rows))
        forms = _forms(table, facts.season, today) if facts.season else {}
        order = copy.NOT_STARTED_ORDER if zero else table.order
        meta = (f"After {copy.long_day(ask.after, today)}" if ask.after else
                f"{len(table.rows)} clubs")
        heading = table.group or title
        caption = f"{config.name} table" + (f", {table.group}" if table.group else "")
        cards.append(_table_card(heading, meta, table_markup(
            table, links=links, marked=marked, forms=forms, selected=ask.club,
            caption=caption, zero=zero, order=order),
            tools=tools if n == 0 else "", note=notes if one else ""))
        payload.append({**to_json(table), "order": order,
                        "zones": {str(table.rows[n].position): z.id for n, z in marked.items()},
                        "legend": [z.label for z in zones.legend(marked)],
                        "form": {k: list(v) for k, v in forms.items()} if forms else {}})
    lead = cards[0] if cards and final is not None and config.kind == "tournament" and \
        final.status in _DONE else ""
    groups = cards[1:] if lead else cards
    tables_html = "".join(groups)
    if len(facts.shown) > 1:
        tables_html = f'<div class="cp-groups">{tables_html}</div>'
    tables_html = lead + ("" if one else notes) + tables_html
    return tables_html, {"tables": payload, "note": note}


def _strip(slug: str, facts: Facts, ask: Ask, chosen: tuple[int | None, str | None],
           current: int | None) -> str:
    config = facts.config
    in_table = sorted({m.matchday for m in facts.season if m.matchday is not None
                       and (m.stage is None or m.stage in _TABLE_STAGES)})
    stages = list(dict.fromkeys(m.stage for m in facts.season
                                if m.stage and m.stage not in _TABLE_STAGES))
    if len(in_table) + len(stages) < 2:
        return ""
    items = []
    for n in in_table:
        on = chosen == (n, None)
        mark = " data-current" if n == current else ""
        items.append(
            f'<li><a class="cp-md" href="{e(_href(slug, Ask(tab="matches", matchday=n), config))}"'
            + (' aria-current="page"' if on else "") + f"{mark}>"
            f'<span class="sr-only">Matchday </span>{n}</a></li>')
    for stage in stages:
        on = chosen == (None, stage)
        label = STRIP_LABELS.get(stage) or copy.stage_label(stage) or stage
        items.append(
            f'<li><a class="cp-md cp-md-stage" '
            f'href="{e(_href(slug, Ask(tab="matches", stage=stage), config))}"'
            + (' aria-current="page"' if on else "") + f">{e(label)}</a></li>")
    lead = ('<span class="cp-strip-label" aria-hidden="true">'
            + ("League phase" if config.kind == "league_phase" else "Matchday") + "</span>"
            if in_table else "")
    return (f'<nav class="cp-strip" aria-label="Matchdays and stages">{lead}'
            f'<ol class="ui-strip cp-matchdays">{"".join(items)}</ol></nav>')


def _match_days(matches: Sequence[Match], links: ui.Links, checked: str, today: date, *,
                matchday: int | None, level: int = 3) -> tuple[str, list[dict]]:
    """Rows grouped by Europe/Madrid day, each day in kick-off order, a day apart from the
    rest of a matchday's dates said so."""
    by_day: dict[date | None, list[Match]] = {}
    for match in sorted(matches, key=lambda m: (_when(m), m.home.name, m.key)):
        by_day.setdefault(derive.day_of(match), []).append(match)
    days = sorted(d for d in by_day if d is not None)
    middle = days[len(days) // 2] if days else None
    cards, payload = [], []
    for day in [*days, *([None] if None in by_day else [])]:
        listed = by_day[day]
        moved = (matchday is not None and middle is not None and day is not None
                 and abs((day - middle).days) > MOVED_DAYS and len(days) > 1)
        note = (f'<p class="cp-moved">{e(copy.moved_line(matchday))}</p>'
                if moved and matchday is not None else "")
        title = _day_heading(day, today) if day else "Date to be confirmed"
        count = f"{len(listed)} {'match' if len(listed) == 1 else 'matches'}"
        rows = ui.match_list(listed, checked=_asof(listed, checked), links=links,
                             followed=(MADRID_KEY,), label=title)
        cards.append(_card(title, note + rows, meta=count, level=level, cls="cp-day"))
        payload.append({"day": day.isoformat() if day else None, "moved": moved,
                        "matches": [to_json(m) for m in listed]})
    return "".join(cards), payload


def _matches_panel(slug: str, facts: Facts, ask: Ask, links: ui.Links, today: date,
                   checked: str) -> tuple[str, dict]:
    config = facts.config
    if config.madrid_only:
        return "", {}
    current = _current_matchday(facts.competition, facts.season, facts.now)
    chosen = ((ask.matchday, None) if ask.matchday is not None else (None, ask.stage)
              if ask.stage else _default_matchday(current, facts.season))
    strip = _strip(slug, facts, ask, chosen, current)
    matchday, stage = chosen
    if matchday is not None:
        listed = [m for m in facts.season if m.matchday == matchday
                  and (m.stage is None or m.stage in _TABLE_STAGES)]
        heading = f"Matchday {matchday}"
    elif stage is not None:
        listed = [m for m in facts.season if m.stage == stage]
        heading = copy.stage_label(stage) or stage
    else:
        listed, heading = [], ""
    payload = {"matchday": matchday, "stage": stage, "order": copy.MATCHES_ORDER}
    if not facts.season_read:
        return strip + ui.empty(DEFERRED_LINE), {**payload, "days": []}
    if not listed:
        return strip + ui.empty(NO_MATCHES), {**payload, "days": []}
    days, found = _match_days(listed, links, checked, today, matchday=matchday)
    title = (f'<div class="cp-matches-head"><h2>{e(heading)}</h2>'
             f'<span class="season-card-meta">{len(listed)} '
             f'{"match" if len(listed) == 1 else "matches"}</span></div>')
    return (strip + title + days + ui.order_line(copy.MATCHES_ORDER),
            {**payload, "days": found})


def _cup_panel(facts: Facts, links: ui.Links, today: date, checked: str,
               goals: dict[str, list]) -> tuple[str, dict]:
    """A cup's one panel: Real Madrid's ties by round, in kick-off order, with the goals
    Wikipedia's boxes name."""
    ties = sorted((m for m in facts.season if _plays(m)), key=_when)
    if not facts.season_read:
        return ui.unavailable("Wikipedia"), {"ties": []}
    if not ties:
        return ui.empty(copy.no_tie(facts.config)), {"ties": []}
    cards, payload = [], []
    for match in ties:
        stage = copy.stage_label(match.stage) or "Tie"
        events = goals.get(match.key, [])
        scorers = ""
        if events:
            sides = []
            for side in ("home", "away"):
                said = [f"{ev.scorer} {_minute(ev)}" + (" (pen.)" if ev.penalty else "")
                        + (" (o.g.)" if ev.own_goal else "") for ev in events if ev.side == side]
                club = (match.home if side == "home" else match.away).short
                if said:
                    sides.append(f'<li><span class="cp-scorers-club">{e(club)}</span> '
                                 f'{e(", ".join(said))}</li>')
            scorers = f'<ul class="cp-scorers" aria-label="Goals">{"".join(sides)}</ul>'
        rows = ui.match_list([match], checked=checked, links=links, followed=(MADRID_KEY,),
                             label=stage)
        day = derive.day_of(match)
        cards.append(_card(stage, rows + scorers, meta=copy.long_day(day, today) if day else "",
                           level=2, cls="cp-day"))
        payload.append({"stage": stage, "match": to_json(match),
                        "goals": [to_json(ev) for ev in events]})
    return "".join(cards) + ui.order_line("By kick-off."), {"ties": payload}


def _minute(event: Any) -> str:
    if event.minute is None:
        return ""
    return f"{event.minute}+{event.added}′" if event.added else f"{event.minute}′"


def _leaders_rows(lines: Sequence[ScorerLine], value: str, links: ui.Links,
                  counts: Sequence[int]) -> tuple[str, bool]:
    rows, missing = [], False
    for line in lines:
        count = getattr(line, value)
        above = sum(1 for c in counts if c > count)
        pos = f"={above + 1}" if counts.count(count) > 1 else str(above + 1)
        who = (_link(links.player(line.person, line.team), e(line.person.name),
                     "cp-leader-name")
               + f'<span class="cp-leader-club">{ui.club_plate(line.team, 24)}'
               f'{ui.club_name(line.team, links, competition=line.competition)}</span>')
        cells = [f'<td data-col="pos">{e(pos)}</td>',
                 f'<th scope="row" data-col="player">{who}</th>']
        figures = (("goals", "assists", "penalties") if value == "goals"
                   else ("assists", "goals"))
        for name in figures:
            figure = getattr(line, name)
            if figure is None:
                missing = True
            shown = "—" if figure is None else str(figure)
            cells.append(f'<td data-col="{name}"'
                         + (' data-main' if name == value else "") + f">{shown}</td>")
        mark = " data-highlight" if _is_madrid(line.team) else ""
        rows.append(f"<tr{mark}>{''.join(cells)}</tr>")
    return "".join(rows), missing


def _leaders_table(lines: Sequence[ScorerLine], value: str, links: ui.Links, caption: str,
                   counts: Sequence[int], *, more: bool = False) -> tuple[str, bool]:
    heads = ((("pos", "Pos", "Position"), ("player", "Player", None), ("goals", "Goals", None),
              ("assists", "Assists", None), ("penalties", "Pens", "Penalties"))
             if value == "goals" else
             (("pos", "Pos", "Position"), ("player", "Player", None),
              ("assists", "Assists", None), ("goals", "Goals", None)))
    head = "".join(f'<th scope="col" data-col="{c}">'
                   + (f'<abbr title="{e(t)}">{e(label)}</abbr>' if t else e(label)) + "</th>"
                   for c, label, t in heads)
    rows, missing = _leaders_rows(lines, value, links, counts)
    cls = "ui-table cp-leaders" + (" cp-leaders-more" if more else "")
    return (f'<div class="ui-table-wrap"><table class="{cls}" data-list="{value}">'
            f'<caption class="sr-only">{e(caption)}</caption><thead><tr>{head}</tr></thead>'
            f"<tbody>{rows}</tbody></table></div>", missing)


def _goals_panel(slug: str, facts: Facts, ask: Ask, links: ui.Links) -> tuple[str, dict]:
    config = facts.config
    seg = _segmented("Which list", [
        (LIST_NAMES[name], _href(slug, Ask(tab="goals", list=name), config), name == ask.list)
        for name in LISTS])
    view = facts.scorers
    if view is None:
        return seg + ui.empty(DEFERRED_LINE), {"list": ask.list, "lines": []}
    lines = list(view.value)
    coverage = [c.line for c in view.coverage]
    if view.missing and not lines:
        return seg + ui.empty(view.missing[0]), {"list": ask.list, "lines": [],
                                                 "missing": list(view.missing)}
    if ask.list == "assists":
        lines = sorted((line for line in lines if line.assists is not None),
                       key=lambda line: (-(line.assists or 0), fold(line.person.name),
                                         line.team.key))
        order = copy.ASSISTS_ORDER
        notes = [copy.ASSISTS_LINE]
    else:
        order = SCORERS_ORDER
        notes = []
    if not lines:
        empty = NO_SCORERS_YET if ask.list == "goals" else copy.ASSISTS_LINE
        return seg + ui.empty(empty), {"list": ask.list, "lines": [], "order": order}
    counts = [getattr(line, ask.list) for line in lines]
    caption = f"{LIST_NAMES[ask.list]} in {config.name}"
    first, missing = _leaders_table(lines[:SHOWN], ask.list, links, caption, counts)
    rest = ""
    if len(lines) > SHOWN:
        table, more_missing = _leaders_table(lines[SHOWN:], ask.list, links,
                                             f"{caption}, players {SHOWN + 1} to {len(lines)}",
                                             counts, more=True)
        missing = missing or more_missing
        rest = (f'<details class="ui-disclosure cp-more-rows"><summary>Players {SHOWN + 1} to '
                f"{len(lines)}</summary>{table}</details>")
    said = "".join(f'<p class="cp-line">{e(text)}</p>' for text in [*notes, *coverage])
    legend = f'<p class="ui-leader-legend">{e(ui.NONE_RECORDED)}</p>' if missing else ""
    card = _card(LIST_NAMES[ask.list], first + rest + legend + ui.order_line(order),
                 meta=f"{len(lines)} {'player' if len(lines) == 1 else 'players'}",
                 cls="cp-leaders-card")
    payload = {"list": ask.list, "order": order, "lines": [to_json(line) for line in lines],
               "notes": notes, "coverage": coverage}
    return seg + said + card, payload


def _clubs_panel(facts: Facts, links: ui.Links) -> tuple[str, dict]:
    view = facts.teams
    if view is None:
        return ui.empty(DEFERRED_LINE), {"clubs": []}
    teams = sorted(view.value, key=lambda t: (fold(t.ref.name), t.ref.key))
    if not teams:
        return ui.empty(NO_CLUBS), {"clubs": [], "order": copy.CLUBS_ORDER}
    cards = []
    for team in teams:
        name = ui.club_name(team.ref, links, competition=facts.config.slug, short=False)
        facts_html = ui.fact_list([("Ground", team.ground),
                                   ("Coach", team.coach.name if team.coach else None)])
        cards.append(f'<li class="cp-club">{ui.club_plate(team.ref, 48)}<div '
                     f'class="cp-club-text"><h3 class="cp-club-name">{name}</h3>'
                     f"{facts_html}</div></li>")
    payload = {"order": copy.CLUBS_ORDER, "clubs": [_team_json(t) for t in teams]}
    return (f'<ul class="cp-clubs">{"".join(cards)}</ul>' + ui.order_line(copy.CLUBS_ORDER),
            payload)


def _team_json(team: Team) -> dict:
    return {"key": team.ref.key, "name": team.ref.name, "short": team.ref.short,
            "plate": team.ref.plate, "ground": team.ground,
            "coach": team.coach.name if team.coach else None}


def _rail(slug: str, facts: Facts, links: ui.Links, today: date, checked: str) -> str:
    config = facts.config
    if config.madrid_only or not facts.season or _finished(facts.season):
        return ""
    current = _current_matchday(facts.competition, facts.season, facts.now)
    matchday, stage = _default_matchday(current, facts.season)
    if matchday is not None:
        listed = [m for m in facts.season if m.matchday == matchday
                  and (m.stage is None or m.stage in _TABLE_STAGES)]
        title = f"Matchday {matchday}"
        target = Ask(tab="matches", matchday=matchday)
    elif stage is not None:
        listed = [m for m in facts.season if m.stage == stage]
        title = copy.stage_label(stage) or stage
        target = Ask(tab="matches", stage=stage)
    else:
        return ""
    if not listed:
        return ""
    listed = sorted(listed, key=lambda m: (_when(m), m.home.name, m.key))
    by_day: dict[date | None, list[Match]] = {}
    for match in listed:
        by_day.setdefault(derive.day_of(match), []).append(match)
    rows = "".join(
        f'<p class="cp-rail-day">{e(copy.long_day(day, today) if day else "Date to be confirmed")}'
        "</p>" + ui.match_list(day_matches, checked=_asof(day_matches, checked), links=links,
                               followed=(MADRID_KEY,),
                               label=copy.long_day(day, today) if day else title)
        for day, day_matches in by_day.items())
    card = _card(title, rows, meta=f"{len(listed)} {'match' if len(listed) == 1 else 'matches'}",
                 link=(_href(slug, target, config), "All matches"), cls="cp-rail-card")
    return card


async def _goal_events(catalog: Catalog, reads: Reads, matches: Sequence[Match]
                       ) -> dict[str, list]:
    found: dict[str, list] = {}
    for match in matches:
        if match.status not in ("FINISHED", "AWARDED", "IN_PLAY", "PAUSED"):
            continue
        try:
            view = await catalog.goals(match.key)
        except FeedError:
            continue
        reads.keep(view)
        found[match.key] = list(view.value)
    return found


async def _panel_html(request: Request, slug: str, ask: Ask, facts: Facts, reads: Reads,
                      today: date, checked: str) -> tuple[str, dict]:
    links = season(request).links
    if facts.config.madrid_only:
        goals = await _goal_events(season(request).catalog, reads,
                                   [m for m in facts.season if _plays(m)])
        return _cup_panel(facts, links, today, checked, goals)
    if ask.tab == "table":
        return _table_panel(slug, facts, ask, links, today)
    if ask.tab == "matches":
        return _matches_panel(slug, facts, ask, links, today, checked)
    if ask.tab == "goals":
        return _goals_panel(slug, facts, ask, links)
    return _clubs_panel(facts, links)


def _no_table(facts: Facts) -> bool:
    """The Table tab's NO_TABLE state: a competition with no table, or one the sources read
    hold none for (``_table_panel``'s test)."""
    return facts.config.zones is None or (
        not facts.tables and not facts.shown and (facts.table_read or not facts.season_read))


def _about(facts: Facts, ask: Ask, credits: Sequence[str], *,
           goals: bool = False) -> list[str | None]:
    config = facts.config
    if config.madrid_only:
        # The limit said once (X-18); the goals line only where the page lists a goal.
        return [ABOUT_CUP, copy.TIES_ONLY_LINE, "By kick-off.",
                ABOUT_CUP_GOALS if goals else None, _about_credits(credits)]
    fd_table = any(not t.derived for t in facts.tables)
    rule = zones.rule(config.slug, facts.competition.season)
    # V4-08: where the Table tab says NO_TABLE, About keeps no note on a table it doesn't show.
    table = ([] if _no_table(facts) else
             [ABOUT_FD_TABLE if fd_table else None,
              facts.tables[0].order if facts.tables and facts.tables[0].derived else None,
              ABOUT_DERIVED, ABOUT_SETTLED if config.kind in ("league", "league_phase")
              else None, ABOUT_FORM, *zones.about_lines(rule), ABOUT_MADRID_ROW])
    return [*table, ABOUT_MATCHDAYS, ABOUT_MATCHDAY_RULE, ABOUT_MATCHES, copy.MATCHES_ORDER,
            ABOUT_GOALS, SCORERS_ORDER, copy.ASSISTS_ORDER,
            ABOUT_CLUBS, copy.CLUBS_ORDER, ABOUT_LACKS, _about_credits(credits)]


async def compose_competition(request: Request, slug: str, ask: Ask) -> Composed:
    found = season(request)
    catalog, links = found.catalog, found.links
    now = _now(catalog)
    today = madrid_day(now)
    reads = Reads()
    lazy = ask.tab in ("goals", "clubs")
    with RequestBudget(COMPETITION_CAP + (LAZY_CAP if lazy else 0)):
        facts = await _facts(request, slug, ask, reads, today, header=True, api=False)
        checked = _merged(reads, today, now).checked
        panel, panel_json = await _panel_html(request, slug, ask, facts, reads, today,
                                              checked)
    config = facts.config
    freshness = _merged(reads, today, now)
    note = panel_json.get("note") if ask.tab == "table" else None
    if note:
        # The note is said once, under the table's head (X-01, X-16).
        freshness = replace(freshness, lines=tuple(line for line in freshness.lines
                                                   if line != note))
    credits = _credits(reads)
    answer = _answer(facts, today)
    scope = _scope_line(facts, today)
    tabs = _tabs_of(config)
    if len(tabs) > 1:
        panels = "".join(
            f'<div class="ui-tabpanel cp-panel" role="tabpanel" id="cp-panel-{tab}"'
            f' aria-labelledby="cp-tab-{tab}"'
            + (f" data-loaded>{panel}" if tab == ask.tab else " hidden>") + "</div>"
            for tab in tabs)
    else:
        panels = f'<div class="cp-panel">{panel}</div>'
    rail = "" if ask.tab == "matches" else _rail(slug, facts, links, today, freshness.checked)
    live = any(m.status in _LIVE for m in facts.season)
    state = "degraded" if freshness.partial else (
        "competition_live" if live else "competition")
    payload = {
        "competition": to_json(facts.competition), "scope": " · ".join(p for p in scope if p),
        "answer": answer, "tab": ask.tab, "query": dict(ask.pairs(_default_tab(config))),
        **panel_json, "freshness": to_json(freshness), "credits": credits,
        "missing": sorted({m for v in reads.views for m in v.missing}),
    }
    slots = {
        "scope": _scope(scope), "title": e(config.name), "answer": e(answer),
        "actions": _copy_button(), "controls": _tablist(slug, config, ask), "primary": "",
        "tabs": panels, "rail": rail, "freshness": ui.freshness_line(freshness),
        "about": ui.about([line for line in _about(
            facts, ask, credits, goals=any(t.get("goals") for t in panel_json.get("ties", ())))
            if line]),
    }
    return Composed(slots=slots, payload=payload, state=state, credits=credits,
                    name=config.name, canonical=_href(slug, ask, config))


# ------------------------------------------------------------------ routes


def _canonical_slug(request: Request, slug: str) -> Response | None:
    spelled = canon.spelling(slug)
    if spelled is None:
        return None
    return canon.permanent(f"/competitions/{spelled}", list(request.query_params.multi_items()),
                           private=season(request).private)


def _redirect_query(request: Request, slug: str, ask: Ask,
                    config: CompetitionConfig) -> Response | None:
    asked = list(request.query_params.multi_items())
    wanted = ask.pairs(_default_tab(config))
    if asked == wanted:
        return None
    return canon.permanent(f"/competitions/{slug}", wanted, private=season(request).private)


def _today(request: Request) -> date:
    return madrid_day(_now(season(request).catalog))


@router.get("/competitions", response_class=HTMLResponse)
async def leagues_page(request: Request) -> Response:
    if request.query_params:
        return canon.permanent("/competitions", (), private=season(request).private)
    composed = await compose_leagues(request)
    page = site_nav.page(request, "leagues", slots=composed.slots, sources=composed.credits,
                         canonical=composed.canonical)
    return http.html(page, composed.state, private=season(request).private)


@router.get("/api/season/competitions")
async def leagues_json(request: Request) -> JSONResponse:
    composed = await compose_leagues(request)
    return http.json(composed.payload, composed.state, private=season(request).private)


def _config_or_missing(request: Request, slug: str, *, api: bool) -> CompetitionConfig:
    config = BY_SLUG.get(slug)
    if config is None or not _listed(season(request).catalog, config):
        raise _missing(slug, api=api, private=season(request).private)
    return config


@router.get("/competitions/{slug}", response_class=HTMLResponse)
async def competition_page(request: Request, slug: str) -> Response:
    moved = _canonical_slug(request, slug)
    if moved is not None:
        return moved
    config = _config_or_missing(request, slug, api=False)
    ask = ask_of(request.query_params, config, _today(request))
    moved = _redirect_query(request, slug, ask, config)
    if moved is not None:
        return moved
    composed = await compose_competition(request, slug, ask)
    page = site_nav.page(request, "competition", slots=composed.slots, name=composed.name,
                         sources=composed.credits, canonical=composed.canonical)
    return http.html(page, composed.state, private=season(request).private)


@router.get("/api/season/competitions/{slug}")
async def competition_json(request: Request, slug: str) -> JSONResponse:
    config = _config_or_missing(request, slug, api=True)
    ask = ask_of(request.query_params, config, _today(request))
    composed = await compose_competition(request, slug, ask)
    return http.json(composed.payload, composed.state, private=season(request).private)


@router.get("/api/season/competitions/{slug}/panel", response_class=HTMLResponse)
async def competition_panel(request: Request, slug: str) -> Response:
    """One tab's panel, for ``Kit.tabs``: within the lazy cap where the page has read the
    header's tables and matches (a Goals or Clubs panel makes at most one request)."""
    private = season(request).private
    config = _config_or_missing(request, slug, api=True)
    today = _today(request)
    ask = ask_of(request.query_params, config, today)
    catalog = season(request).catalog
    now = _now(catalog)
    reads = Reads()
    cap = LAZY_CAP if ask.tab in ("goals", "clubs") else COMPETITION_CAP
    with RequestBudget(cap):
        facts = await _facts(request, slug, ask, reads, today, header=False, api=True)
        checked = _merged(reads, today, now).checked
        panel, _ = await _panel_html(request, slug, ask, facts, reads, today, checked)
    freshness = _merged(reads, today, now)
    note = (f'<p class="page-freshness" data-partial>{e(DEFERRED_LINE)}</p>'
            if freshness.partial else "")
    state = "degraded" if freshness.partial else (
        "competition_live" if any(m.status in _LIVE for m in facts.season) else "competition")
    return http.html(panel + note, state, api=True, private=private)
