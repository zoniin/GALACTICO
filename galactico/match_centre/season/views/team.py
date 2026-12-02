"""The season view of Team (``/teams/{key}``) and the Real Madrid club page, their JSON and
panels (PR 6.5). Built by wave P2-B.

**The page**, top to bottom (ADR-0034's answer-first template): the scope line (the club's
country and the season), the H1 (the club's name), the answer (its place in each league table
read and its next match), then the hero, the club's broadcast card: its plate, its
competitions, its coach, ground and year of foundation, Follow, "Copy link" and, where the app
serves the lineup builder, the builder's action ("Build an XI against <next opponent>" on Real
Madrid's page; "Build Real Madrid’s XI against <club>" on the page of a club Real Madrid meet in
La Liga or the Champions League); beside it, the club's place in each league table. Then the
tabs: Overview (the default), Matches, Squad, Season and, for Real Madrid, Transfers. The tab
the address names is in the HTML; another loads from ``/api/season/teams/{key}/panel?tab=…``
on its first opening (``Kit.tabs``). From 1100 px a rail holds the next match and the table
around the club, on every tab but Overview (which holds both).

- **Overview**: the next match; the last five results, newest first, with the server's caption;
  the table around the club in each league competition (the club gold, the page's subject);
  most goals for the club (Real Madrid: Wikipedia's season table, every competition added up;
  another club: football-data.org's scorers of each league, its players only); the club's
  coach and facts.
- **Matches**: the season's schedule in the sources, grouped by month, each row with its day
  and competition and a W, D or L on each result, with a competition filter (``?comp=``) and
  a way to the month of the next match.
- **Squad**: by position group, then shirt number (Real Madrid, Wikipedia's squad list) or name
  (football-data.org's squad of any other club); age from the date of birth at today's Madrid
  date; nationality as the source writes it. Real Madrid's rows add the season's appearances
  and goals (Wikipedia, every competition added up, each competition under the row's
  disclosure), and four orders, each a server fragment (``?order=``): by position, most
  appearances, most goals, by name. Then **who appeared in each match** (premium, PLAN P2-B):
  players in squad-list order, matches by date, each cell "Appeared", "Did not appear" or "Not
  attributable" as ``revisions.py`` worked it out from the article's revisions, with its
  legend and the revision credit; never ordered by any count (R1).
- **Season**: the record (played, won, drawn, lost, goals for and against, each a match to one
  decimal, clean sheets, matches without a goal) by competition and in all; home and away; the
  position after each matchday (a line, 1 at the top; a tap pins a point); goals by 15-minute
  period where minutes are named for at least 80 % of the goals, its coverage line always;
  the largest win and the largest defeat (``derive.LARGEST_ORDER``). Every figure is
  ``derive``'s from the rows the reply holds, and a test recomputes it.
- **Transfers** (Real Madrid): Wikipedia's In, Out and Contract renewals tables, newest first,
  with no fee column (R8) and the article's edit date.

**Reads and budget** (PLAN 3.6, cold cap 2): the club (``Catalog.team``: its league's clubs),
its matches (``Catalog.team_matches``: its league's season, the others where held, Real
Madrid's cup ties from Wikipedia), each league competition's table, then what the tab adds
(Real Madrid's season article and revisions, which make no football-data.org request; another
club's scorers). What the cap does not reach is left out with the partial line and the degraded
lifetime; the next view fills it.

**Addresses.** One canonical query (PR 3.3): ``tab`` (not the default), ``comp`` (the Matches
tab only, a competition listed), ``order`` (Real Madrid's Squad tab only, not the default), in
that order; any other spelling gets a 308. A key spelled out of the grammar gets a 308 to its
folded spelling; a key the catalogue resolves to another (``/teams/86``) a 308 to the club's
own; an unknown key is the designed "Club not found".

Every sentence is ``team_copy``'s; every number a reply field or a derivation ``derive`` makes;
nothing missing is shown as 0 (R8).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .... import site_nav
from ...feed import FeedError
from ...freshness import day_label
from ...openfootball import NoSeason
from .. import adapters, canon, crosswalk, derive, http
from .. import markup as ui
from ..budget import DEFERRED_LINE, Deferred, RequestBudget
from ..catalog import (
    CATALOG_GATES,
    CREDIT_ORDER,
    NO_APPEARANCES,
    NO_SQUADS,
    SCHEDULE_ORDER,
    Catalog,
    MadridFacts,
)
from ..competitions import BY_SLUG, COMPETITIONS
from ..football_data import Unknown, madrid_day
from ..keys import MADRID_FD_ID, MADRID_KEY, fold, parse
from ..model import (
    Freshness,
    GoalEvent,
    Match,
    PersonRef,
    ScorerLine,
    SeasonLine,
    SquadEntry,
    Table,
    Team,
    TeamRef,
    Transfer,
    View,
    to_json,
)
from ..wiki_season import MADRID_REF
from . import season
from . import team_copy as copy
from .competitions import table_markup
from .competitions_copy import listing, long_day, ordinal, place, stage_label

router = APIRouter()

__all__ = ["router", "CAP", "TABS", "ORDERS", "SQUAD_FLOOR", "LEADERS_SHOWN", "GROUPS",
           "Ask", "ask_of", "LINES", "age", "squad_groups", "ordered_squad", "season_totals"]

CAP = 2
"""Team's cold cap (PLAN 3.6): the club's league's clubs and its season's matches."""
TABS = ("overview", "matches", "squad", "season", "transfers")
ORDERS = ("position", "apps", "goals", "name")
SQUAD_FLOOR = 11
"""A club whose squad lists fewer players is "the source lists no squad for this club" (D5)."""
LEADERS_SHOWN = 5
GROUPS: tuple[str | None, ...] = ("GK", "DF", "MF", "FW", None)
MARK_GLYPHS = {"appeared": "●", "did_not_appear": "–", "not_attributable": "?"}
"""The grid's marks as drawn; each cell's words are ``team_copy.MARKS``."""
_LEAGUES = frozenset({"league", "league_phase"})
_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_TO_COME = frozenset({"TIMED", "SCHEDULED"})
_DONE = frozenset({"FINISHED", "AWARDED"})
_FD = "football_data_org"
_WIKI = "wikipedia"

# About lines (fixed; the copy-guard test reads them through LINES).
ABOUT_HERO = ("The club’s facts (country, ground, coach, year founded) are football-data.org’s, "
              "as it states them; a fact it doesn’t state is left out.")
ABOUT_MADRID_HERO = ("Real Madrid’s squad, shirt numbers, appearances, goals and transfers come "
                     "from Wikipedia’s season article, read through MediaWiki.")
ABOUT_ANSWER = ("The place in each league is the competition’s table as last read; the next "
                "match is the earliest one to come in the sources.")
ABOUT_FORM = ("The last five results: the club’s last five finished matches in every "
              "competition this site reads, newest first.")
ABOUT_SQUAD = ("Squad: football-data.org’s list for the season, grouped by the position it "
               "gives; a player it gives none is under “Position not listed”. Age is worked "
               "out from the date of birth at today’s date in Madrid.")
ABOUT_MADRID_SQUAD = ("Real Madrid’s squad: Wikipedia’s squad list in its order, joined to "
                      "football-data.org’s by date of birth and surname; appearances and goals "
                      "are Wikipedia’s season table, every competition added up.")
ABOUT_SEASON = ("Season figures are worked out here from reported results: a match counts "
                "once it is finished; a clean sheet is a match with no goal against.")
ABOUT_POSITIONS = ("Position after each matchday: the table worked out here from the results "
                   "up to that matchday’s last day (points, then goal difference, then goals "
                   "scored, then name). It can differ from the competition’s own tiebreaks.")
ABOUT_PERIODS = ("Goals by 15-minute period are drawn only where minutes are known for at "
                 "least 80% of the goals; a goal in added time counts in the period it ends.")
ABOUT_TRANSFERS = ("Transfers: Wikipedia’s In, Out and Contract renewals tables, with no fee, "
                   "since no source this site may show carries one.")
ABOUT_LACKS = ("The free sources carry no line-ups, minutes, cards by match, injuries or "
               "market values, so this page has none.")
ABOUT_GOLD = "The club the page is about is marked in gold in its tables."
ABOUT_NO_FD = ("football-data.org can’t be read right now, so this page holds what the free "
               "feeds carry.")
NOT_LOADED = "This club’s page is still loading."
COPY_LINK = "Copy link"
NEXT_JUMP = "Go to the next match"
LINES: tuple[str, ...] = (
    ABOUT_HERO, ABOUT_MADRID_HERO, ABOUT_ANSWER, ABOUT_FORM, ABOUT_SQUAD, ABOUT_MADRID_SQUAD,
    ABOUT_SEASON, ABOUT_POSITIONS, ABOUT_PERIODS, ABOUT_TRANSFERS, ABOUT_LACKS, ABOUT_GOLD,
    ABOUT_NO_FD, NOT_LOADED, COPY_LINK, NEXT_JUMP, *copy.LINES,
)
"""Every fixed string this module serves, for the copy-guard test."""

_COPY_ICON = ('<svg class="page-copy-icon" viewBox="0 0 20 20" aria-hidden="true" '
              'focusable="false"><path d="M8.5 11.5a3.5 3.5 0 0 0 5 0l2.5-2.5a3.5 3.5 0 0 '
              '0-5-5l-1 1"/><path d="M11.5 8.5a3.5 3.5 0 0 0-5 0L4 11a3.5 3.5 0 0 0 5 5l1-1"/>'
              '</svg>')
_PITCH_ICON = ('<svg class="tm-action-icon" viewBox="0 0 20 20" aria-hidden="true" '
               'focusable="false"><rect x="3" y="2.5" width="14" height="15" rx="1.5"/>'
               '<path d="M3 10h14"/><circle cx="10" cy="10" r="2.4"/></svg>')

e = ui.e


# ------------------------------------------------------------------ the address


@dataclass(frozen=True)
class Ask:
    """What a Team address asks for, in its canonical form."""

    tab: str = "overview"
    comp: str | None = None
    order: str = "position"

    def pairs(self) -> list[tuple[str, str]]:
        """The canonical query: each parameter its tab serves, none at its default."""
        found: list[tuple[str, str]] = []
        if self.tab != "overview":
            found.append(("tab", self.tab))
        if self.tab == "matches" and self.comp is not None:
            found.append(("comp", self.comp))
        if self.tab == "squad" and self.order != "position":
            found.append(("order", self.order))
        return found


def _is_madrid_key(key: str) -> bool:
    parsed = parse(key)
    return parsed is not None and (parsed.fd_id == MADRID_FD_ID
                                   or parsed.whole in ("real-madrid", MADRID_KEY))


def ask_of(params: Any, *, madrid: bool) -> Ask:
    """The canonical ``Ask`` of a query: an unknown value is dropped, and so is a parameter
    its tab does not serve (``order`` is Real Madrid's only; Transfers is Real Madrid's tab)."""
    def one(name: str) -> str:
        value = params.get(name)
        return value.strip().casefold() if isinstance(value, str) else ""

    tabs = TABS if madrid else TABS[:-1]
    tab = one("tab")
    tab = tab if tab in tabs else "overview"
    comp = one("comp")
    comp = comp if tab == "matches" and comp in BY_SLUG else None
    order = one("order")
    order = order if tab == "squad" and madrid and order in ORDERS else "position"
    return Ask(tab=tab, comp=comp, order=order)


def _query(pairs: Sequence[tuple[str, str]]) -> str:
    return ("?" + urlencode(list(pairs))) if pairs else ""


def _href(key: str, ask: Ask) -> str:
    return f"/teams/{key}" + _query(ask.pairs())


def _panel(key: str, ask: Ask) -> str:
    pairs = [("tab", ask.tab)] + [p for p in ask.pairs() if p[0] != "tab"]
    return f"/api/season/teams/{key}/panel" + _query(pairs)


# ------------------------------------------------------------------ reading, within the cap


@dataclass
class Reads:
    """What one view read: the views, whether a read the page needed was deferred, and the
    lines of a source that couldn't be read."""

    views: list[View] = field(default_factory=list)
    partial: bool = False
    down: list[str] = field(default_factory=list)

    def keep(self, view: View) -> View:
        self.views.append(view)
        if view.freshness.partial:
            self.partial = True
        return view


async def _try(reads: Reads, call, *, required: bool = True) -> View | None:
    """A catalogue call's view; ``None`` where it was deferred (the page is partial when
    ``required``) or its source is down. ``Unknown`` passes on."""
    try:
        return reads.keep(await call())
    except (Unknown, NoSeason):
        raise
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
    """A catalogue call answered only from what is held: no football-data.org request."""
    with RequestBudget(0):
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
    """What a Team view read."""

    team: Team
    madrid: bool
    now: datetime
    today: date
    matches: list[Match] = field(default_factory=list)
    matches_read: bool = False
    comps: list[str] = field(default_factory=list)
    leagues: list[str] = field(default_factory=list)
    tables: dict[str, Table] = field(default_factory=dict)
    facts: MadridFacts | None = None
    facts_missing: tuple[str, ...] = ()
    scorers: dict[str, View] = field(default_factory=dict)
    seasons: dict[str, list[Match]] = field(default_factory=dict)
    events: list[GoalEvent] = field(default_factory=list)
    events_read: bool = False
    builder: bool = False
    unread: list[str] = field(default_factory=list)
    """The club's competitions whose season this view couldn't read (deferred or down), in
    the fixed order: the last results say so (X-05(b))."""

    @property
    def ref(self) -> TeamRef:
        return self.team.ref


class Loading(Exception):
    """The club couldn't be found within the reads allowed (degraded, never a 404), or its
    source is down: the page says so."""

    def __init__(self, line: str, *, down: bool = False) -> None:
        super().__init__(line)
        self.down = down


def _same(a: TeamRef, b: TeamRef) -> bool:
    return crosswalk.same_club(a, b)


def _plays(ref: TeamRef, match: Match) -> bool:
    return _same(ref, match.home) or _same(ref, match.away)


def _listed(catalog: Catalog, slug: str) -> bool:
    config = BY_SLUG.get(slug)
    if config is None:
        return False
    gate = config.gate or CATALOG_GATES.get(slug)
    return gate is None or gate in catalog.gates


def _competitions(catalog: Catalog, team: Team, matches: Iterable[Match]) -> list[str]:
    """The club's competitions in the fixed order: those its matches are in, and those the
    source lists it in."""
    found = {m.competition for m in matches} | set(team.competitions)
    return sorted((s for s in found if _listed(catalog, s)), key=lambda s: BY_SLUG[s].order)


async def _read(request: Request, key: str, ask: Ask, reads: Reads, *, api: bool) -> Facts:
    """The reads of a Team view, within its cap: the club, its matches, its league tables,
    then what the tab asks for."""
    found = season(request)
    catalog = found.catalog
    now = catalog.now()
    today = madrid_day(now)
    # A key of digits alone is a football-data.org id (``/teams/86``): the id is authoritative
    # while the source answers, and the slug is not read, so any slug finds the club, and the
    # route answers with a 308 to the club's own key.
    lookup = f"{key}-club" if key.isdigit() else key
    try:
        view = await catalog.team(lookup, competition=ask.comp)
    except (Unknown, NoSeason) as error:
        raise http.Missing("club", api=api, private=found.private) from error
    except Deferred as error:
        raise Loading(DEFERRED_LINE) from error
    except FeedError as error:
        raise Loading(str(error), down=str(error) != DEFERRED_LINE) from error
    reads.keep(view)
    team = view.value
    facts = Facts(team=team, madrid=crosswalk.is_madrid(team.ref), now=now, today=today)
    facts.builder = "/lineup/builder" in site_nav.served_paths(request.app)
    if team.ref.key != key:
        return facts  # the route answers with a 308 to the club's own key
    # The club's competitions' seasons first (cold, within the cap): ``team_matches`` reads
    # its league cold and the others only where held, so a competition no page has read yet
    # (the Champions League, for Real Madrid) is read here, and held for the next view.
    wanted = list(team.competitions) + (["la-liga", "champions-league"] if facts.madrid
                                        else [])
    for slug in sorted(dict.fromkeys(s for s in wanted if _listed(catalog, s)
                                     and not BY_SLUG[s].madrid_only),
                       key=lambda s: (BY_SLUG[s].kind != "league", BY_SLUG[s].order)):
        try:
            got = await _try(reads, lambda s=slug: catalog.season_matches(s))
        except (Unknown, NoSeason):
            continue
        if got is None or got.freshness.partial:
            facts.unread.append(slug)
    try:
        matches = await _try(reads, lambda: catalog.team_matches(team.ref.key))
    except (Unknown, NoSeason):
        matches = None
    if matches is not None:
        facts.matches, facts.matches_read = list(matches.value), True
    facts.comps = _competitions(catalog, team, facts.matches)
    facts.leagues = [s for s in facts.comps if BY_SLUG[s].kind in _LEAGUES
                     and BY_SLUG[s].zones is not None]
    for slug in facts.leagues:
        try:
            table = await _try(reads, lambda s=slug: catalog.table(s))
        except (Unknown, NoSeason):
            table = None
        if table is not None and any(_same(team.ref, r.team) for r in table.value.rows):
            facts.tables[slug] = table.value
    if facts.madrid:
        mine = await _try(reads, catalog.madrid, required=False)
        if mine is not None:
            facts.facts, facts.facts_missing = mine.value, mine.missing
        else:
            # The cups' ties are the season article's: unread with it.
            facts.unread += [c.slug for c in COMPETITIONS if c.madrid_only
                             and _listed(catalog, c.slug)]
    elif ask.tab == "overview":
        for slug in facts.leagues:
            try:
                lines = await _try(reads, lambda s=slug: catalog.scorers(s))
            except (Unknown, NoSeason):
                lines = None
            if lines is not None:
                facts.scorers[slug] = lines
    if ask.tab == "season":
        for slug in facts.leagues:
            try:
                rows = await _try(reads, lambda s=slug: catalog.season_matches(s),
                                  required=False)
            except (Unknown, NoSeason):
                rows = None
            if rows is not None:
                facts.seasons[slug] = list(rows.value)
        await _goal_events(catalog, reads, facts)
    return facts


async def _goal_events(catalog: Catalog, reads: Reads, facts: Facts) -> None:
    """The goals of the club's finished matches: Real Madrid's from the season article (every
    competition); another club's from OpenLigaDB's reports where its matches are held (no
    football-data.org request is made for them)."""
    if facts.madrid:
        if facts.facts is not None:
            facts.events = list(facts.facts.article.goals)
            facts.events_read = True
        return
    for match in facts.matches:
        if match.status not in _DONE or match.competition not in adapters.OL_SHORTCUT:
            continue
        found = await _held(reads, lambda k=match.key: catalog.goals(k))
        if found is not None:
            facts.events += list(found.value)
    facts.events_read = True


# ------------------------------------------------------------------ season facts


def _when(match: Match) -> str:
    return match.kickoff_utc or (str(derive.day_of(match) or "") + "T99")


def _upcoming(facts: Facts) -> Match | None:
    """The earliest match to come (by kick-off; a match not played whose day is past is not
    "next")."""
    found = [m for m in facts.matches if m.status in _TO_COME
             and (derive.day_of(m) or facts.today) >= facts.today]
    return min(found, key=_when) if found else None


def _in_play(facts: Facts) -> Match | None:
    found = [m for m in facts.matches if m.status in _LIVE]
    return min(found, key=_when) if found else None


def _row_of(facts: Facts, slug: str):
    table = facts.tables.get(slug)
    if table is None:
        return None
    return next((r for r in table.rows if _same(facts.ref, r.team)), None)


def _places(facts: Facts) -> list[tuple]:
    found = []
    for slug in facts.leagues:
        row = _row_of(facts, slug)
        if row is not None and row.played > 0:
            found.append((BY_SLUG[slug], row, facts.tables[slug].rows))
    return found


def _answer(facts: Facts) -> str:
    upcoming = _upcoming(facts)
    return copy.answer(facts.ref, _places(facts), upcoming, _in_play(facts), facts.today,
                       day=derive.day_of(upcoming) if upcoming else None, madrid=facts.madrid,
                       same=_same, schedule_read=facts.matches_read)


def age(born: str | None, today: date) -> int | None:
    """Whole years from ``born`` (ISO) to ``today`` (TM-4); ``None`` where unknown."""
    if not born:
        return None
    try:
        day = date.fromisoformat(born[:10])
    except ValueError:
        return None
    years = today.year - day.year - ((today.month, today.day) < (day.month, day.day))
    return years if years >= 0 else None


# ------------------------------------------------------------------ small parts


def _card(title: str | None, body: str, *, meta: str = "", link: tuple[str, str] | None = None,
          level: int = 2, cls: str = "", head_id: str | None = None,
          tag: str = "section") -> str:
    head = ""
    if title is not None:
        way = f'<a href="{e(link[0])}">{e(link[1])}</a>' if link else ""
        count = f' <span class="season-card-meta">{e(meta)}</span>' if meta else ""
        hid = f' id="{e(head_id)}"' if head_id else ""
        head = (f'<div class="season-card-head"><h{level}{hid}>{e(title)}{count}</h{level}>'
                f"{way}</div>")
    extra = f" {cls}" if cls else ""
    return f'<{tag} class="season-card{extra}">{head}{body}</{tag}>'


def _scope(parts: Iterable[str | None]) -> str:
    text = " · ".join(p for p in parts if p)
    return f'<p class="page-scope">{e(text)}</p>' if text else ""


def _copy_button() -> str:
    return (f'<button type="button" class="ui-btn page-copy" data-kit-copy>{_COPY_ICON}'
            f"{COPY_LINK}</button>")


def _about_credits(credits: Sequence[str]) -> str | None:
    if not credits:
        return None
    names = [site_nav.SOURCES[c].name for c in credits]
    return "Sources used on this page: " + listing(names) + "."


def _row(match: Match, club: TeamRef, links: ui.Links, checked: str | None) -> str:
    """A match row (``markup.match_row``) with the club's result letter in its status column
    (PR 6.5: "Results carry W/D/L chips"), its words for a screen reader."""
    return ui.match_row(match, checked=checked, links=links, outcome_for=club,
                        followed=crosswalk.is_madrid(match.home)
                        or crosswalk.is_madrid(match.away))


def _fixture_meta(match: Match) -> str:
    """A schedule row's day and competition ("Sat 22 Aug", "La Liga · Matchday 3"): a club's
    matches run across days and competitions, so each row says which."""
    day = ui.time_tag(match.kickoff_utc, "day", cls="tm-fixture-day")
    if not day:
        found = derive.day_of(match)
        day = (f'<span class="tm-fixture-day">{e(_short_date(found)[:-5])}</span>' if found
               else "")
    config = BY_SLUG.get(match.competition)
    stage = (f"Matchday {match.matchday}" if match.matchday is not None
             else stage_label(match.stage))
    where = " · ".join(p for p in (config.name if config else match.competition, stage) if p)
    return (f'<p class="tm-fixture-meta">{day}<span class="tm-fixture-comp">{e(where)}</span>'
            "</p>")


def _rows(matches: Sequence[Match], club: TeamRef, links: ui.Links, checked: str | None, *,
          label: str) -> str:
    """The club's matches in the order given, each with its day and competition, then its
    row (``_row``)."""
    items = "".join(
        f'<li class="tm-fixture">{_fixture_meta(m)}<ol class="ui-match-list tm-results">'
        f"{_row(m, club, links, checked)}</ol></li>" for m in matches)
    return f'<ol class="tm-fixtures" aria-label="{e(label)}">{items}</ol>'


def _opponent(match: Match, club: TeamRef) -> tuple[TeamRef, str]:
    """The other club of a match and the club's venue ("home", "away" or "neutral")."""
    if match.competition == "supercopa":
        other = match.away if _same(club, match.home) else match.home
        return other, "neutral"
    if _same(club, match.home):
        return match.away, "home"
    return match.home, "away"


# ------------------------------------------------------------------ the hero


def _fixture_token(match: Match) -> str:
    """A coming match as the lineup builder's link names it (``fixture=``): its
    football-data.org id, else its key; the builder's canonical form, so the link is no 308."""
    return str(match.fd_id) if match.fd_id is not None else match.key


def _builder_action(facts: Facts) -> tuple[str, str] | None:
    """The lineup builder's action (TM-3), where the app serves the builder: on Real Madrid's
    page against the next match, named as the builder names a fixture (PLAN L3-B: a cup tie
    against a club outside La Liga and the Champions League, or one at a neutral ground, is
    that match, never another club's hypothetical fixture); on the page of a club Real Madrid
    meet in La Liga or the Champions League, against their next meeting where one is to come,
    else against that club (the builder's "another club", at home)."""
    if not facts.builder:
        return None
    if facts.madrid:
        upcoming = _upcoming(facts)
        if upcoming is None:
            return None
        other, _ = _opponent(upcoming, facts.ref)
        return (f"Build an XI against {other.short}",
                "/lineup/builder" + _query([("fixture", _fixture_token(upcoming))]))
    shared = {"la-liga", "champions-league"} & set(facts.comps)
    if not shared:
        return None
    meeting = min((m for m in facts.matches if m.status in _TO_COME
                   and (derive.day_of(m) or facts.today) >= facts.today
                   and (crosswalk.is_madrid(m.home) or crosswalk.is_madrid(m.away))),
                  key=_when, default=None)
    pairs = ([("fixture", _fixture_token(meeting))] if meeting is not None
             else [("opponent", facts.ref.key)])
    return (f"Build Real Madrid’s XI against {facts.ref.short}",
            "/lineup/builder" + _query(pairs))


def _hero_places(facts: Facts, links: ui.Links) -> str:
    items = []
    for config, row, _ in _places(facts):
        pos = f"={row.position}" if row.shared else str(row.position)
        suffix = ordinal(row.position)[len(str(row.position)):]
        said = (f"{place(row)} in {config.name}, {row.points} points from {row.played} "
                "matches")
        body = (f'<span class="tm-place-pos" aria-hidden="true">{e(pos)}'
                f'<span class="tm-place-suffix">{e(suffix)}</span></span>'
                f'<span class="tm-place-text" aria-hidden="true">'
                f'<span class="tm-place-comp">{e(config.name)}</span>'
                f'<span class="tm-place-pts">{row.points} pts · {row.played} played</span>'
                f'</span><span class="sr-only">{e(said)}</span>')
        href = links.competition(config.slug)
        if href and facts.ref.fd_id is not None:
            href += f"?club={facts.ref.fd_id}"
        items.append(f'<li><a class="tm-place" href="{e(href)}">{body}</a></li>' if href
                     else f'<li><span class="tm-place">{body}</span></li>')
    if not items:
        return ""
    return f'<ul class="tm-hero-places" aria-label="League places">{"".join(items)}</ul>'


def _hero(facts: Facts, links: ui.Links) -> str:
    team, ref = facts.team, facts.ref
    # The country and the club's leagues (the cups are in the Matches tab and the club's
    # facts): "Spain · La Liga · Champions League" (PR 6.5).
    eyebrow = " · ".join([p for p in [team.area] if p]
                         + [BY_SLUG[s].name for s in facts.leagues])
    bits = [f"Coach {team.coach.name}" if team.coach else None, team.ground,
            f"Founded {team.founded}" if team.founded else None]
    line = " · ".join(b for b in bits if b)
    actions = []
    if ref.fd_id is not None:
        actions.append(ui.follow_button("team", ref.fd_id, ref.short,
                                        pressed=ref.fd_id == MADRID_FD_ID))
    actions.append(_copy_button())
    action = _builder_action(facts)
    if action is not None:
        actions.append(f'<a class="ui-btn ui-btn-primary tm-builder" href="{e(action[1])}">'
                       f'{_PITCH_ICON}{e(action[0])}</a>')
    facts_html = f'<p class="season-hero-facts">{e(line)}</p>' if line else ""
    eyebrow_html = f'<p class="season-eyebrow">{e(eyebrow)}</p>' if eyebrow else ""
    return (f'<section class="season-hero season-hero-team tm-hero" aria-labelledby='
            f'"tm-hero-name" data-club="{e(ref.key)}">{ui.club_plate(ref, 96, hero=True)}'
            f'{eyebrow_html}<p class="season-hero-name" id="tm-hero-name">{e(ref.short)}</p>'
            f'{facts_html}<div class="season-hero-actions">{"".join(actions)}</div>'
            f"{_hero_places(facts, links)}</section>")


# ------------------------------------------------------------------ overview


def _next_card(facts: Facts, links: ui.Links, checked: str) -> str:
    live = _in_play(facts)
    if live is not None:
        body = _rows([live], facts.ref, links, checked, label="In play")
        return _card("In play", body, cls="tm-next")
    upcoming = _upcoming(facts)
    if upcoming is None:
        if not facts.matches_read:
            return _card("Next match", ui.empty(DEFERRED_LINE), cls="tm-next")
        return _card("Next match", f'<p class="tm-note">{e(copy.NO_FIXTURE)}</p>',
                     cls="tm-next")
    card = ui.next_match(upcoming, team=facts.ref, links=links)
    action = _builder_action(facts) if facts.madrid else None
    foot = (f'<div class="season-card-foot"><a class="tm-foot-link" href="{e(action[1])}">'
            f"{_PITCH_ICON}{e(action[0])}</a></div>") if action else ""
    return _card("Next match", f'<div class="season-card-body">{card}</div>{foot}',
                 cls="tm-next")


def _form_card(facts: Facts, links: ui.Links, checked: str) -> tuple[str, dict]:
    form = derive.form(facts.ref, facts.matches, facts.today + timedelta(days=1))
    caption = copy.form_caption(form)
    title = copy.form_title(len(form.results))
    # X-05(b) (craft-10, real-04): the heading is the true count, and a competition whose
    # results this view hasn't read is named, so a list read from part of the season says so.
    unread = (copy.form_unread([BY_SLUG[s].name for s in facts.unread])
              if facts.unread else None)
    note = f'<p class="tm-note tm-form-unread">{e(unread)}</p>' if unread else ""
    if not form.results:
        line = DEFERRED_LINE if not facts.matches_read else caption
        return _card(title, f'<p class="tm-note">{e(line)}</p>{note}', cls="tm-form"), {
            "results": [], "caption": line, "title": title, "unread": unread}
    rows = _rows([r.match for r in form.results], facts.ref, links, checked,
                 label="Last results, newest first")
    head = (f'<div class="tm-form-head"><p class="tm-form-caption">{e(caption)}</p>'
            f"{note}</div>")
    payload = {"caption": caption, "outcomes": list(form.outcomes), "title": title,
               "unread": unread, "results": [r.match.key for r in form.results],
               "order": "Newest first."}
    return _card(title, head + rows, cls="tm-form"), payload


def _snippet(facts: Facts, slug: str, links: ui.Links, *, around: int = 2,
             level: int = 3) -> str:
    """The table around the club (the club and ``around`` places either side), the club gold
    (the page's subject, TM-8), linked to the full table with ``?club=``."""
    table = facts.tables[slug]
    rows = list(table.rows)
    at = next((n for n, r in enumerate(rows) if _same(facts.ref, r.team)), 0)
    size = 2 * around + 1
    start = max(0, min(at - around, len(rows) - size))
    window = Table(competition=table.competition, view=table.view, after=table.after,
                   rows=tuple(rows[start:start + size]), order=table.order,
                   derived=table.derived, sources=table.sources, group=table.group)
    config = BY_SLUG[slug]
    caption = f"{config.name}: {facts.ref.short} and the places either side"
    body = table_markup(window, links=links, mode="snippet", selected=facts.ref.fd_id,
                        caption=caption, around=around)
    href = links.competition(slug)
    link = None
    if href:
        link = (href + (f"?club={facts.ref.fd_id}" if facts.ref.fd_id is not None else ""),
                "Full table")
    return _card(config.name, body, link=link, level=level, cls="tm-snippet")


def _tables_block(facts: Facts, links: ui.Links) -> str:
    cards = [_snippet(facts, slug, links, level=2) for slug in facts.leagues
             if slug in facts.tables]
    if not cards:
        line = DEFERRED_LINE if facts.leagues and not facts.tables else copy.NO_TABLE
        return _card("Table", f'<p class="tm-note">{e(line)}</p>', cls="tm-snippet")
    return f'<div class="tm-snippets">{"".join(cards)}</div>'


def season_totals(lines: Iterable[SeasonLine]) -> dict[str, dict[str, Any]]:
    """Each player's appearances and goals this season (Wikipedia, every competition added
    up), with the competitions one by one. A sum is ``None`` where any competition's count is
    missing (R8: never a partial sum shown as the whole)."""
    found: dict[str, dict[str, Any]] = {}
    for line in lines:
        entry = found.setdefault(line.person.key, {"person": line.person, "by": [],
                                                   "apps": 0, "goals": 0})
        entry["by"].append((line.competition, line.appearances, line.goals))
        for name, value in (("apps", line.appearances), ("goals", line.goals)):
            if entry[name] is not None:
                entry[name] = None if value is None else entry[name] + value
    return found


def _shared_positions(values: Sequence[int | None]) -> list[str]:
    """Positions for a list in its order, most first: equal values share one ("=2"); a
    missing value takes none ("—")."""
    known = [v for v in values if v is not None]
    out = []
    for value in values:
        if value is None:
            out.append("—")
            continue
        above = sum(1 for v in known if v > value)
        out.append(f"={above + 1}" if known.count(value) > 1 else str(above + 1))
    return out


MADRID_COMPETITIONS = ("la-liga", "champions-league", "copa-del-rey", "supercopa")
"""Real Madrid's competitions in PR 2.1's fixed order, the order a player's goals are broken
down in (the Player page's Season table follows it too)."""


def _fixed(by: Iterable[tuple[str, Any, Any]]) -> list[tuple[str, Any, Any]]:
    """A player's competitions in the fixed order; one this order does not name goes last, in
    the article's order."""
    rank = {slug: i for i, slug in enumerate(MADRID_COMPETITIONS)}
    return sorted(by, key=lambda row: rank.get(row[0], len(rank)))


TIE_EXTRA = 3
"""Lines a tie across the cut may add before the rest are counted in one line."""


def leaders_cut(values: Sequence[int]) -> tuple[int, int]:
    """How many leader lines to show, and how many lines tied with the last shown are left
    out (R1, V1-R-03): the cut takes every line tied with the last one shown where that adds
    at most ``TIE_EXTRA`` lines; past that, the tied lines past the cut are counted."""
    shown = min(LEADERS_SHOWN, len(values))
    if shown == len(values) or shown == 0:
        return shown, 0
    last = values[shown - 1]
    tied = shown
    while tied < len(values) and values[tied] == last:
        tied += 1
    if tied - shown <= TIE_EXTRA:
        return tied, 0
    return shown, tied - shown


def _madrid_leaders(facts: Facts, links: ui.Links, key: str) -> tuple[str, dict]:
    mine = facts.facts
    if mine is None:
        return f'<p class="tm-note">{e(DEFERRED_LINE)}</p>', {"lines": []}
    totals = season_totals(mine.article.lines)
    scorers = [t for t in totals.values() if t["goals"]]
    scorers.sort(key=lambda t: (-t["goals"], fold(t["person"].name), t["person"].key))
    if not scorers:
        return (f'<p class="tm-note">{e(copy.NO_GOALS_LISTED)}</p>',
                {"lines": [], "order": copy.LEADERS_ORDER})
    positions = _shared_positions([t["goals"] for t in scorers])
    shown, rest = leaders_cut([t["goals"] for t in scorers])
    items = []
    for pos, entry in zip(positions[:shown], scorers[:shown], strict=False):
        person: PersonRef = entry["person"]
        href = links.player(person, MADRID_REF)
        name = (f'<a class="ui-leader-name" href="{e(href)}">{e(person.name)}</a>' if href
                else f'<span class="ui-leader-name">{e(person.name)}</span>')
        split = " · ".join(f"{BY_SLUG[c].name} {g}" for c, _, g in _fixed(entry["by"])
                           if g and c in BY_SLUG)
        unit = "goal" if entry["goals"] == 1 else "goals"
        items.append(
            f'<li class="ui-leader"><span class="ui-leader-pos">{e(pos)}</span>'
            f'<span class="ui-leader-who">{name}</span><span class="ui-leader-value"><span '
            f'class="ui-leader-num">{entry["goals"]}</span><span class="ui-leader-unit">{unit}'
            f'</span></span><span class="ui-leader-extra">{e(split)}</span></li>')
    every = _href(key, Ask(tab="squad", order="goals"))
    if rest:
        # R1 (V1-R-03): a tie across the cut is counted, never cut silently.
        last = scorers[shown - 1]["goals"]
        items.append(f'<li class="ui-leader ui-leader-rest"><a href="{e(every)}">'
                     f"{e(copy.tied_rest(rest, last))}</a></li>")
    more = f'<a class="ui-btn ui-btn-ghost tm-all" href="{e(every)}">All players</a>'
    payload = {"order": copy.LEADERS_ORDER,
               "lines": [{"person": to_json(t["person"]), "goals": t["goals"],
                          "competitions": [{"competition": c, "goals": g}
                                           for c, _, g in _fixed(t["by"])]} for t in scorers]}
    return (f'<ol class="ui-leader-list tm-leaders">{"".join(items)}</ol>{more}'
            f"{ui.order_line(copy.LEADERS_ORDER)}"), payload


def _other_leaders(facts: Facts, links: ui.Links) -> tuple[str, dict]:
    parts, payload = [], []
    for slug in facts.leagues:
        view = facts.scorers.get(slug)
        config = BY_SLUG[slug]
        if view is None:
            parts.append(f'<p class="tm-note">{e(config.name)}: {e(DEFERRED_LINE)}</p>')
            continue
        lines: list[ScorerLine] = [line for line in view.value
                                   if _same(facts.ref, line.team)]
        notes = [c.line for c in view.coverage if c.what == "cut"] + list(view.missing)
        if not lines and view.freshness.partial:
            # X-05(b) (real-04): the list's request was deferred; its scorers are still
            # loading, which is not the source listing none.
            parts.append(f'<p class="tm-note">{e(config.name)}: {e(copy.SCORERS_LOADING)}</p>')
            payload.append({"competition": slug, "lines": [], "loading": True,
                            "line": copy.SCORERS_LOADING})
            continue
        if not lines:
            said = view.missing[0] if view.missing else copy.NO_GOALS_LISTED
            parts.append(f'<p class="tm-note">{e(config.name)}: {e(said)}</p>')
            payload.append({"competition": slug, "lines": []})
            continue
        shown, rest = leaders_cut([line.goals for line in lines])
        listed = ui.leader_list(lines[:shown], links=links)
        if rest:
            notes.insert(0, copy.tied_rest(rest, lines[shown - 1].goals))
        extra = "".join(f'<p class="tm-note">{e(n)}</p>' for n in notes)
        parts.append(f'<h3 class="tm-leaders-comp">{e(config.name)}</h3>{listed}{extra}')
        payload.append({"competition": slug, "lines": [to_json(x) for x in lines]})
    if not parts:
        return f'<p class="tm-note">{e(copy.NO_GOALS_LISTED)}</p>', {"lists": []}
    return "".join(parts) + ui.order_line(copy.LEADERS_ORDER), {
        "order": copy.LEADERS_ORDER, "lists": payload}


def _club_card(facts: Facts) -> str:
    team = facts.team
    items = [("Coach", team.coach.name if team.coach else None), ("Ground", team.ground),
             ("Founded", team.founded), ("Country", team.area),
             ("Competitions", copy.competitions_line(facts.comps) or None)]
    body = ui.fact_list(items, label="Club facts")
    if not body:
        return ""
    return _card("Coach and club", f'<div class="season-card-body">{body}</div>',
                 cls="tm-club")


def _overview(facts: Facts, links: ui.Links, key: str, checked: str) -> tuple[str, dict]:
    form, form_json = _form_card(facts, links, checked)
    if facts.madrid:
        leaders, leaders_json = _madrid_leaders(facts, links, key)
        source = "Every competition"
    else:
        leaders, leaders_json = _other_leaders(facts, links)
        source = "By competition"
    goals = _card("Most goals", f'<div class="season-card-body">{leaders}</div>',
                  meta=source, cls="tm-goals")
    upcoming = _upcoming(facts)
    # PR 6.5's order (next, last five, table, most goals, coach) on a phone; from 900 px two
    # columns, the tables and the club beside the rest (the sheet orders them).
    html = (f'<div class="tm-overview"><div class="tm-col tm-col-main">'
            f"{_next_card(facts, links, checked)}{form}{goals}</div>"
            f'<div class="tm-col tm-col-side">{_tables_block(facts, links)}'
            f"{_club_card(facts)}</div></div>")
    payload = {"next": to_json(upcoming) if upcoming else None,
               "in_play": to_json(_in_play(facts)) if _in_play(facts) else None,
               "form": form_json, "goals": leaders_json,
               "tables": {slug: to_json(t) for slug, t in facts.tables.items()}}
    return html, payload


# ------------------------------------------------------------------ matches


def _matches_panel(facts: Facts, ask: Ask, links: ui.Links, key: str,
                   checked: str) -> tuple[str, dict]:
    comps = [c for c in facts.comps if any(m.competition == c for m in facts.matches)]
    items = [("All", Ask(tab="matches"), ask.comp is None)] + [
        (BY_SLUG[c].name, Ask(tab="matches", comp=c), ask.comp == c) for c in comps]
    seg = "".join(
        f'<a href="{e(_href(key, target))}" data-team-panel="{e(_panel(key, target))}"'
        + (' aria-current="true"' if on else "") + f">{e(text)}</a>"
        for text, target, on in items)
    strip = (f'<nav class="tm-seg" aria-label="Competitions">{seg}</nav>'
             if len(items) > 2 else "")
    shown = [m for m in facts.matches if ask.comp is None or m.competition == ask.comp]
    payload: dict = {"comp": ask.comp, "order": SCHEDULE_ORDER, "months": []}
    if not facts.matches_read:
        return strip + ui.empty(DEFERRED_LINE), payload
    if not shown:
        return strip + ui.empty(copy.NO_MATCHES), payload
    played = sum(1 for m in shown if m.status in _DONE)
    to_come = sum(1 for m in shown if m.status in _TO_COME or m.status in _LIVE)
    upcoming = _upcoming(facts)
    upcoming = upcoming if upcoming in shown else None
    jump = (f'<a href="#tm-month-next">{NEXT_JUMP}</a>' if upcoming is not None
            and played else "")
    summary = (f'<p class="tm-summary"><span>{len(shown)} '
               f'{"match" if len(shown) == 1 else "matches"} · {played} played · {to_come} '
               f"to come</span>{jump}</p>")
    months: dict[tuple[int, int], list[Match]] = {}
    for match in shown:
        day = derive.day_of(match)
        months.setdefault((day.year, day.month) if day else (9999, 12), []).append(match)
    cards = []
    for (year, month), listed in months.items():
        title = copy.month_label(year, month) if year != 9999 else "Date to be confirmed"
        count = f"{len(listed)} {'match' if len(listed) == 1 else 'matches'}"
        card = _card(title, _rows(listed, facts.ref, links, checked, label=title),
                     meta=count, cls="tm-month")
        if upcoming is not None and upcoming in listed:
            card = card.replace('<section class="season-card tm-month">',
                                '<section class="season-card tm-month" id="tm-month-next">', 1)
        cards.append(card)
        payload["months"].append({"month": f"{year:04}-{month:02}" if year != 9999 else None,
                                  "matches": [to_json(m) for m in listed]})
    return (strip + summary + "".join(cards) + ui.order_line(SCHEDULE_ORDER)), payload


# ------------------------------------------------------------------ squad


def squad_groups(entries: Sequence[SquadEntry], *, madrid: bool
                 ) -> list[tuple[str | None, list[SquadEntry]]]:
    """The squad by position group (``GROUPS``' order), each group by shirt number then name
    (Real Madrid; a player with no number after those with one) or by name (any other club)."""
    def order(entry: SquadEntry) -> tuple:
        if madrid:
            return (entry.shirt is None, entry.shirt or 0, fold(entry.person.name),
                    entry.person.key)
        return (fold(entry.person.name), entry.person.key)

    return [(group, sorted((x for x in entries if x.group == group), key=order))
            for group in GROUPS if any(x.group == group for x in entries)]


def ordered_squad(entries: Sequence[SquadEntry], totals: dict[str, dict], order: str
                  ) -> list[tuple[str, SquadEntry]]:
    """Real Madrid's squad as one list in ``order`` (apps, goals or name), with each row's
    shared position (ties stay ties, in squad-list order); a player with no count last."""
    base = [x for _, group in squad_groups(entries, madrid=True) for x in group]
    if order == "name":
        listed = sorted(base, key=lambda x: (fold(x.person.name), x.person.key))
        return [(str(n + 1), x) for n, x in enumerate(listed)]
    field_ = "apps" if order == "apps" else "goals"

    def value(entry: SquadEntry) -> int | None:
        found = totals.get(entry.person.key)
        return None if found is None else found[field_]

    at = {x.person.key: n for n, x in enumerate(base)}
    listed = sorted(base, key=lambda x: (value(x) is None, -(value(x) or 0),
                                         at[x.person.key]))
    positions = _shared_positions([value(x) for x in listed])
    return list(zip(positions, listed, strict=True))


def _figure(value: int | None) -> str:
    return "—" if value is None else str(value)


def _squad_row(entry: SquadEntry, facts: Facts, links: ui.Links, totals: dict[str, dict], *,
               pos: str | None = None) -> str:
    person = entry.person
    if facts.madrid:
        mark = str(entry.shirt) if entry.shirt is not None else "—"
        mark_said = f"Number {entry.shirt}" if entry.shirt is not None else "No number listed"
    else:
        mark = entry.group or "—"
        mark_said = copy.GROUP_NAMES[entry.group]
    href = links.player(person, facts.ref)
    name = (f'<a class="ui-squad-name" href="{e(href)}">{e(person.name)}</a>' if href
            else f'<span class="ui-squad-name">{e(person.name)}</span>')
    years = age(entry.born, facts.today)
    bits = [f"{years}" if years is not None else None, entry.nationality]
    said_bits = [copy.age_words(years), entry.nationality]
    meta = " · ".join(b for b in bits if b) or "—"
    lead = (f'<span class="ui-squad-pos">{e(pos)}</span>' if pos is not None else "")
    figures, more = "", ""
    if facts.madrid:
        found = totals.get(person.key)
        apps = found["apps"] if found else None
        goals = found["goals"] if found else None
        said = (f"{_figure(apps)} appearances, {_figure(goals)} goals this season"
                if found else "No appearance or goal listed this season")
        figures = (f'<span class="ui-squad-figures"><span class="ui-squad-num" '
                   f'data-col="apps">{_figure(apps)}</span><span class="ui-squad-num" '
                   f'data-col="goals">{_figure(goals)}</span><span class="sr-only">{e(said)}'
                   "</span></span>")
        if found and found["by"]:
            rows = "".join(
                f'<tr><th scope="row">{e(BY_SLUG[c].name if c in BY_SLUG else c)}</th>'
                f"<td>{_figure(a)}</td><td>{_figure(g)}</td></tr>"
                for c, a, g in found["by"])
            more = (f'<details class="ui-squad-more"><summary><span class="sr-only">By '
                    f'competition: {e(person.name)}</span></summary><table class="ui-squad-split">'
                    f'<caption class="sr-only">{e(person.name)} by competition</caption>'
                    f'<thead><tr><th scope="col">Competition</th><th scope="col">Apps</th>'
                    f'<th scope="col">Goals</th></tr></thead><tbody>{rows}</tbody></table>'
                    "</details>")
    return (f'<li class="ui-squad-row" data-person="{e(person.key)}">{lead}'
            f'<span class="ui-squad-mark" aria-hidden="true">{e(mark)}</span>'
            f'<span class="ui-squad-who">{name}<span class="ui-squad-meta"><span '
            f'aria-hidden="true">{e(meta)}</span><span class="sr-only">{e(mark_said)}, '
            f'{e(", ".join(b for b in said_bits if b) or "no age or nationality listed")}'
            f"</span></span></span>{figures}{more}</li>")


def _squad_head(title: str, count: int, *, madrid: bool, head_id: str) -> str:
    cols = ('<span class="ui-squad-cols" aria-hidden="true"><span>Apps</span><span>Goals'
            "</span></span>") if madrid else ""
    return (f'<div class="season-card-head ui-squad-head"><h3 id="{e(head_id)}">{e(title)} '
            f'<span class="season-card-meta">{count}</span></h3>{cols}</div>')


def _order_control(facts: Facts, ask: Ask, key: str) -> str:
    links = "".join(
        f'<a href="{e(_href(key, Ask(tab="squad", order=o)))}" '
        f'data-team-panel="{e(_panel(key, Ask(tab="squad", order=o)))}"'
        + (' aria-current="true"' if o == ask.order else "") + f">{e(copy.ORDER_NAMES[o])}</a>"
        for o in ORDERS)
    return f'<nav class="tm-seg" aria-label="Order of the squad">{links}</nav>'


def _coach_row(facts: Facts) -> str:
    coach = facts.team.coach
    if coach is None:
        return ""
    return (f'<div class="season-card tm-coach"><span class="tm-coach-label">Coach</span>'
            f'<span class="tm-coach-name">{e(coach.name)}</span></div>')


def _squad_panel(facts: Facts, ask: Ask, links: ui.Links, key: str,
                 missing: Sequence[str]) -> tuple[str, dict]:
    entries = list(facts.team.squad)
    payload: dict = {"order": None, "groups": [], "coach": (
        facts.team.coach.name if facts.team.coach else None)}
    if not facts.madrid and len(entries) < SQUAD_FLOOR:
        line = NO_SQUADS if NO_SQUADS in missing else copy.NO_SQUAD_LISTED
        payload["line"] = line
        return ui.empty(line) + _coach_row(facts), payload
    if not entries:
        line = DEFERRED_LINE if facts.madrid and facts.facts is None else copy.NO_SQUAD_LISTED
        if facts.madrid and facts.facts is not None:
            # Wikipedia's squad list unread (its API turned the request away): say so, never
            # that the source lists no squad (R8; P4 root step).
            unread = [f.line for f in facts.facts.article.failures if f.table == "squad"]
            line = unread[0] if unread else line
        return ui.empty(line) + _coach_row(facts), {**payload, "line": line}
    totals = season_totals(facts.facts.article.lines) if facts.facts is not None else {}
    control = _order_control(facts, ask, key) if facts.madrid else ""
    if ask.order == "position":
        order_line = copy.POSITION_ORDER if facts.madrid else copy.POSITION_ORDER_OTHER
        cards = []
        for group, members in squad_groups(entries, madrid=facts.madrid):
            title = copy.GROUP_NAMES[group]
            head_id = f"tm-squad-{(group or 'none').lower()}"
            rows = "".join(_squad_row(x, facts, links, totals) for x in members)
            head = _squad_head(title, len(members), madrid=facts.madrid, head_id=head_id)
            cards.append(f'<section class="season-card ui-squad-group" aria-labelledby='
                         f'"{head_id}">{head}<ol class="ui-squad-list">{rows}</ol></section>')
            payload["groups"].append({"group": title, "players": [
                _player_json(x, facts, totals) for x in members]})
        body = f'<div class="ui-squad">{"".join(cards)}</div>'
    else:
        order_line = {"apps": copy.APPS_ORDER, "goals": copy.GOALS_ORDER,
                      "name": copy.NAME_ORDER}[ask.order]
        listed = ordered_squad(entries, totals, ask.order)
        rows = "".join(_squad_row(x, facts, links, totals,
                                  pos=pos if ask.order != "name" else None)
                       for pos, x in listed)
        title = copy.ORDER_NAMES[ask.order]
        body = (f'<div class="ui-squad"><section class="season-card ui-squad-group" '
                f'data-flat aria-labelledby="tm-squad-all">'
                f'{_squad_head(title, len(listed), madrid=True, head_id="tm-squad-all")}'
                f'<ol class="ui-squad-list">{rows}</ol></section></div>')
        payload["groups"].append({"group": title, "players": [
            {**_player_json(x, facts, totals), "place": pos} for pos, x in listed]})
    payload["order"] = order_line
    grid, grid_json = (_grid(facts, links) if facts.madrid else ("", None))
    if grid_json is not None:
        payload["grid"] = grid_json
    return (control + body + ui.order_line(order_line) + _coach_row(facts) + grid), payload


def _player_json(entry: SquadEntry, facts: Facts, totals: dict[str, dict]) -> dict:
    found = totals.get(entry.person.key)
    data = {"person": to_json(entry.person), "group": entry.group, "shirt": entry.shirt,
            "age": age(entry.born, facts.today), "nationality": entry.nationality}
    if facts.madrid:
        data["appearances"] = found["apps"] if found else None
        data["goals"] = found["goals"] if found else None
        data["competitions"] = [{"competition": c, "appearances": a, "goals": g}
                                for c, a, g in (found["by"] if found else [])]
    return data


# ------------------------------------------------------------------ who appeared


def _grid_matches(facts: Facts) -> dict[str, Match]:
    found = {m.key: m for m in facts.matches}
    if facts.facts is not None:
        for m in facts.facts.article.matches:
            found.setdefault(m.key, m)
            for legacy in m.legacy_keys:
                found.setdefault(legacy, m)
    return found


def _grid(facts: Facts, links: ui.Links) -> tuple[str, dict | None]:
    """Who appeared in each of Real Madrid's matches (PLAN P2-B, REC 1.3): players in squad
    order, matches by date, each cell one of three marks. ``revisions.py``'s rows, as they are."""
    title = (f'<div class="tm-grid-head"><h2 id="tm-grid-head">{e(copy.GRID_TITLE)}</h2>'
             f'<p class="tm-grid-label">{e(copy.GRID_LABEL)}</p></div>')
    mine = facts.facts
    if mine is None:
        return (f'<section class="tm-grid-section" aria-labelledby="tm-grid-head">{title}'
                f'<p class="tm-note">{e(DEFERRED_LINE)}</p></section>'), {"lines": [
                    DEFERRED_LINE]}
    if mine.grid is None:
        line = NO_APPEARANCES if NO_APPEARANCES in facts.facts_missing else (
            "Wikipedia’s revision history can’t be read right now.")
        return (f'<section class="tm-grid-section" aria-labelledby="tm-grid-head">{title}'
                f'<p class="tm-note">{e(line)}</p></section>'), {"lines": [line]}
    checks = list(mine.grid.checks)
    if not checks:
        return (f'<section class="tm-grid-section" aria-labelledby="tm-grid-head">{title}'
                f'<p class="tm-note">{e(copy.GRID_EMPTY)}</p></section>'), {"lines": [
                    copy.GRID_EMPTY]}
    by_key = _grid_matches(facts)
    # The catalogue keys a match the crosswalk joined to a schedule by the schedule's key, and
    # keeps the article's own key among its legacy keys; the revision reader's checks name the
    # article's key. One column a match, under the catalogue's key.
    alias = {legacy: m.key for m in mine.article.matches for legacy in m.legacy_keys}
    columns = []
    for check in sorted(checks, key=lambda c: (c.day, c.match)):
        check = replace(check, match=alias.get(check.match, check.match))
        columns.append((check, by_key.get(check.match)))
    states = {(a.person.key, a.match): a.state for a in mine.appearances}
    people: dict[str, PersonRef] = {}
    squad_keys = [x.person.key for _, group in squad_groups(facts.team.squad, madrid=True)
                  for x in group]
    squad_refs = {x.person.key: x for x in facts.team.squad}
    for person_key in squad_keys:
        if any((person_key, c.match) in states for c, _ in columns):
            people[person_key] = squad_refs[person_key].person
    extras = [a.person for a in mine.appearances if a.person.key not in people]
    extra_keys = list(dict.fromkeys(p.key for p in extras))
    extra_refs = {p.key: p for p in extras}
    for person_key in extra_keys:
        people[person_key] = extra_refs[person_key]
    heads = []
    for check, match in columns:
        if match is not None:
            other, venue = _opponent(match, MADRID_REF)
            day = derive.day_of(match)
            said = f"{match.home.short} v {match.away.short}, {long_day(day, facts.today)}" \
                if day else f"{match.home.short} v {match.away.short}"
            short_day = ui.madrid_day_text(match.kickoff_utc) or (
                _short_date(day)[:-5] if day else "")
            when = short_day.split(" ", 1)[1] if " " in short_day else short_day
            body = (f'<span class="ui-grid-day" aria-hidden="true">{e(when)}</span>'
                    f"{ui.club_plate(other, 24)}<span class=\"ui-grid-venue\" aria-hidden="
                    f'"true">{"H" if venue == "home" else "A" if venue == "away" else "N"}'
                    f'</span><span class="sr-only">{e(said)}</span>')
            href = links.match(match)
            inner = (f'<a class="ui-grid-match" href="{e(href)}">{body}</a>' if href
                     else f'<span class="ui-grid-match">{body}</span>')
        else:
            inner = f'<span class="ui-grid-match">{e(check.day)}</span>'
        mark = "" if check.attributable else ' data-unsettled'
        heads.append(f'<th scope="col"{mark}>{inner}</th>')
    rows = []
    shirts = {x.person.key: x.shirt for x in facts.team.squad}
    grid_rows = []
    for person_key, person in people.items():
        cells = []
        row_json = []
        for check, _ in columns:
            state = states.get((person_key, check.match))
            row_json.append(state)
            if state is None:
                cells.append('<td data-state="none"><span aria-hidden="true"></span>'
                             '<span class="sr-only">Not in the table for this match</span></td>')
                continue
            cells.append(f'<td data-state="{state}"><span class="ui-grid-mark" '
                         f'aria-hidden="true">{MARK_GLYPHS[state]}</span><span '
                         f'class="sr-only">{e(copy.MARKS[state])}</span></td>')
        shirt = shirts.get(person_key)
        number = (f'<span class="ui-grid-shirt" aria-hidden="true">{shirt}</span>'
                  if shirt is not None else '<span class="ui-grid-shirt" aria-hidden="true">'
                  "</span>")
        href = links.player(person, MADRID_REF)
        name = (f'<a href="{e(href)}">{e(person.name)}</a>' if href else e(person.name))
        rows.append(f'<tr><th scope="row">{number}<span class="ui-grid-name">{name}</span>'
                    f'</th>{"".join(cells)}</tr>')
        grid_rows.append({"person": to_json(person), "cells": row_json})
    legend = "".join(
        f'<li data-state="{state}"><span class="ui-grid-mark" aria-hidden="true">'
        f"{MARK_GLYPHS[state]}</span>{e(copy.MARKS[state])}</li>" for state in copy.MARKS)
    revisions = sorted({ref.revision for a in mine.appearances for ref in a.sources
                        if ref.revision is not None})
    credit = copy.grid_credit(revisions[0] if revisions else None,
                              revisions[-1] if revisions else None)
    unsettled = []
    for check, match in columns:
        if check.line:
            label = (f"{match.home.short} v {match.away.short}" if match is not None
                     else check.day)
            unsettled.append(f"<li>{e(label)}: {e(check.line)}</li>")
    notes = (f'<ul class="tm-grid-notes">{"".join(unsettled)}</ul>' if unsettled else "")
    mismatch = ""
    if mine.mismatches:
        items = "".join(f"<li>{e(m.line)}</li>" for m in mine.mismatches)
        mismatch = (f'<details class="ui-disclosure tm-grid-mismatch"><summary>Where the '
                    f"counts don’t add up ({len(mine.mismatches)})</summary>"
                    f'<div class="ui-disclosure-body"><ul>{items}</ul></div></details>')
    order = ui.order_line(copy.GRID_ORDER) + (
        ui.order_line(copy.GRID_EXTRA_ORDER) if extra_keys else "")
    table = (f'<div class="ui-table-wrap ui-season-grid-wrap" tabindex="0" role="region" '
             f'aria-labelledby="tm-grid-head"><table class="ui-season-grid"><caption '
             f'class="sr-only">{e(copy.GRID_TITLE)}</caption><thead><tr><th scope="col">'
             f'<span class="sr-only">Player</span></th>{"".join(heads)}</tr></thead><tbody>'
             f'{"".join(rows)}</tbody></table></div>')
    html = (f'<section class="tm-grid-section" aria-labelledby="tm-grid-head">{title}'
            f'<ul class="ui-season-grid-legend">{legend}</ul>{table}{notes}{order}'
            f'<p class="tm-grid-credit">{e(credit)}</p>{mismatch}</section>')
    payload = {"order": copy.GRID_ORDER, "label": copy.GRID_LABEL,
               "matches": [{"match": c.match, "day": c.day, "attributable": c.attributable,
                            "line": c.line} for c, _ in columns],
               "rows": grid_rows, "credit": credit,
               "mismatches": [m.line for m in mine.mismatches]}
    return html, payload


# ------------------------------------------------------------------ season


_FIGURES = (("p", "P", "Played"), ("w", "W", "Won"), ("d", "D", "Drawn"), ("l", "L", "Lost"),
            ("gf", "GF", "Goals for"), ("ga", "GA", "Goals against"),
            ("gfm", "GF/m", "Goals for a match"), ("gam", "GA/m", "Goals against a match"),
            ("cs", "CS", "Clean sheets"), ("ng", "NG", "Matches without a goal"))


def _record_values(record: derive.Record) -> dict[str, str]:
    return {"p": str(record.played), "w": str(record.won), "d": str(record.drawn),
            "l": str(record.lost), "gf": str(record.goals_for), "ga": str(record.goals_against),
            "gfm": copy.per_match(record.goals_for, record.played) or "—",
            "gam": copy.per_match(record.goals_against, record.played) or "—",
            "cs": str(record.clean_sheets), "ng": str(record.without_a_goal)}


def _record_json(record: derive.Record) -> dict:
    data = to_json(record) if hasattr(record, "__dataclass_fields__") else dict(record)
    data["goals_for_per_match"] = copy.per_match(record.goals_for, record.played)
    data["goals_against_per_match"] = copy.per_match(record.goals_against, record.played)
    return data


def _counted(facts: Facts) -> list[Match]:
    """The matches the Season tab counts, each once: the seasons held, then (Real Madrid)
    the season article's boxes no held row joins (``crosswalk.join_madrid_matches``), so the
    record, the splits, the largest margins and the goals chart count the same matches on a
    cold read (V1-A1-05)."""
    matches = list(facts.matches)
    if facts.madrid and facts.facts is not None:
        boxes = list(facts.facts.article.matches)
        joined = crosswalk.join_madrid_matches(matches, boxes)
        keys = {m.key for m in matches}
        matches += [b for b in boxes if b.key not in joined and b.key not in keys]
    return matches


def _records(facts: Facts) -> tuple[list[tuple[str, derive.Record]], derive.Record]:
    counted = _counted(facts)
    rows = []
    for slug in facts.comps:
        record = derive.record(facts.ref, counted, competition=slug)
        if record.played:
            rows.append((slug, record))
    return rows, derive.record(facts.ref, counted)


def _stat_tiles(record: derive.Record) -> str:
    values = _record_values(record)
    tiles = [("Played", values["p"]), ("Won", values["w"]), ("Drawn", values["d"]),
             ("Lost", values["l"]), ("Goals for", values["gf"]),
             ("Goals against", values["ga"]), ("Clean sheets", values["cs"]),
             ("Without a goal", values["ng"])]
    return ('<dl class="tm-tiles">' + "".join(
        f'<div class="tm-tile"><dt>{e(label)}</dt><dd>{e(value)}</dd></div>'
        for label, value in tiles) + "</dl>")


def _record_table(facts: Facts, rows: Sequence[tuple[str, derive.Record]],
                  every: derive.Record) -> str:
    head = "".join(f'<th scope="col" data-col="{c}"><abbr title="{e(t)}">{e(label)}</abbr></th>'
                   for c, label, t in _FIGURES)
    body = []
    for slug, record in [*rows, ("", every)]:
        values = _record_values(record)
        name = BY_SLUG[slug].name if slug else "All competitions in the sources"
        cells = "".join(f'<td data-col="{c}">{e(values[c])}</td>' for c, _, _ in _FIGURES)
        mark = ' data-all' if not slug else ""
        body.append(f'<tr{mark}><th scope="row" data-col="comp">{e(name)}</th>{cells}</tr>')
    return (f'<div class="ui-table-wrap"><table class="ui-table tm-record"><caption '
            f'class="sr-only">{e(copy.record_caption(facts.ref.short))}</caption><thead><tr>'
            f'<th scope="col" data-col="comp">Competition</th>{head}</tr></thead><tbody>'
            f'{"".join(body)}</tbody></table></div>')


def _split_table(facts: Facts) -> tuple[str, dict]:
    counted = _counted(facts)
    home = derive.record(facts.ref, counted, split="home")
    away = derive.record(facts.ref, counted, split="away")
    hv, av = _record_values(home), _record_values(away)
    rows = "".join(f'<tr><th scope="row">{e(t)}</th><td>{e(hv[c])}</td><td>{e(av[c])}</td></tr>'
                   for c, _, t in _FIGURES)
    html = (f'<div class="ui-table-wrap"><table class="ui-table tm-split"><caption '
            f'class="sr-only">{e(facts.ref.short)} at home and away</caption><thead><tr><th '
            f'scope="col"><span class="sr-only">Figure</span></th><th scope="col">Home</th>'
            f'<th scope="col">Away</th></tr></thead><tbody>{rows}</tbody></table></div>')
    return html, {"home": _record_json(home), "away": _record_json(away)}


def _axis_labels(count: int) -> list[int]:
    """The values an axis of ``count`` steps labels: each where few, else 1 and every fifth
    (the last too where it stands apart)."""
    if count <= 12:
        return list(range(1, count + 1))
    found = [1] + list(range(5, count + 1, 5))
    if count not in found and count - found[-1] >= 3:
        found.append(count)
    return found


def _position_chart(facts: Facts, slug: str) -> tuple[str, dict] | None:
    """``ui-chart-line``: the club's position after each matchday (1 at the top), the line and
    its points drawn in SVG, every label HTML text, each point's sentence the server's."""
    config = BY_SLUG[slug]
    rows = facts.seasons.get(slug)
    title = f"{config.name}: position after each matchday"
    if rows is None:
        return (_card(title, f'<p class="tm-note">{e(copy.POSITIONS_UNREAD)}</p>', level=3,
                      cls="tm-chart-card"), {"competition": slug, "points": []})
    points = derive.team_places(facts.ref, derive.positions_by_matchday(slug, rows))
    if not points:
        return (_card(title, f'<p class="tm-note">{e(copy.NO_POSITIONS)}</p>', level=3,
                      cls="tm-chart-card"), {"competition": slug, "points": []})
    clubs = len(facts.tables[slug].rows) if slug in facts.tables else max(
        len(p.places) for p in derive.positions_by_matchday(slug, rows))
    clubs = max(clubs, max(p.position for p in points), 2)
    last_md = max(m.matchday for m in rows if m.matchday is not None and (
        m.stage is None or m.stage in ("REGULAR_SEASON", "LEAGUE_STAGE")))
    columns = max(last_md, max(p.matchday for p in points))
    width, height = columns * 10, (clubs - 1) * 10
    at = {p.matchday: p for p in points}

    def x(md: int) -> float:
        return (md - 0.5) * 10

    def y(pos: int) -> float:
        return (pos - 1) * 10

    grid = "".join(f'<line class="ui-chart-grid" x1="0" x2="{width}" y1="{y(v):g}" '
                   f'y2="{y(v):g}" vector-effect="non-scaling-stroke"/>'
                   for v in _axis_labels(clubs))
    path = " ".join(f"{x(p.matchday):g},{y(p.position):g}" for p in points)
    dots = "".join(f'<line class="ui-chart-dot" x1="{x(p.matchday):g}" y1="{y(p.position):g}" '
                   f'x2="{x(p.matchday):g}" y2="{y(p.position):g}" '
                   'vector-effect="non-scaling-stroke"/>' for p in points)
    svg = (f'<svg class="ui-chart-svg" viewBox="0 0 {width} {height}" preserveAspectRatio='
           f'"none" aria-hidden="true" focusable="false">{grid}<polyline class="ui-chart-path" '
           f'points="{path}" vector-effect="non-scaling-stroke"/>{dots}</svg>')
    labelled = set(_axis_labels(clubs))
    ys = "".join(f"<li>{v if v in labelled else ''}</li>" for v in range(1, clubs + 1))
    x_labelled = set(_axis_labels(columns))
    xs = "".join(f"<li>{v if v in x_labelled else ''}</li>" for v in range(1, columns + 1))
    last = points[-1].matchday
    cols = []
    for md in range(1, columns + 1):
        point = at.get(md)
        if point is None:
            cols.append('<li class="ui-chart-col" data-empty></li>')
            continue
        said = copy.chart_point(md, point.position, point.shared)
        marks = (" data-pinned" if md == last else "") + (
            " data-end" if md > (columns + 1) / 2 else "")
        cols.append(f'<li class="ui-chart-col"{marks}><span class="ui-chart-pin">{e(said)}'
                    "</span></li>")
    dense = " data-dense" if columns > 20 else ""
    html = (f'<figure class="ui-chart-line" data-rows="{clubs}" data-cols="{columns}"{dense}>'
            f'<figcaption class="ui-chart-caption">{e(title)}</figcaption>'
            f'<div class="ui-chart-frame"><ol class="ui-chart-y" aria-hidden="true">{ys}</ol>'
            f'<div class="ui-chart-plot">{svg}<ol class="ui-chart-cols">{"".join(cols)}</ol>'
            f'</div><ol class="ui-chart-x" aria-hidden="true">{xs}</ol></div>'
            f'<p class="ui-chart-axis-note" aria-hidden="true">Matchday</p></figure>')
    payload = {"competition": slug, "clubs": clubs, "order": derive.DERIVED_ORDER,
               "points": [to_json(p) for p in points]}
    return _card(None, html, cls="tm-chart-card"), payload


def _periods(facts: Facts) -> tuple[str, dict]:
    """``ui-chart-bars``: goals for and against by 15-minute period, one block a goal, drawn
    only where minutes are known for at least 80% of the goals; the coverage line always."""
    if not facts.events_read:
        return (f'<p class="tm-note">{e(DEFERRED_LINE)}</p>', {"periods": None})
    goals, coverage = derive.team_goals(facts.ref, _counted(facts), facts.events)
    found = derive.goal_periods(goals, coverage)
    payload = {"coverage": to_json(coverage), "reason": found.reason,
               "periods": [to_json(p) for p in found.periods] if found.periods else None,
               "extra_time_for": found.extra_time_for,
               "extra_time_against": found.extra_time_against}
    line = f'<p class="tm-coverage">{e(coverage.line)}</p>'
    if found.periods is None:
        return f'<p class="tm-note">{e(found.reason)}</p>{line}', payload
    top = max(max(p.goals_for, p.goals_against) for p in found.periods) or 1
    scale = "s" if top <= 10 else "m" if top <= 18 else "l"
    items = []
    for period in found.periods:
        said = (f"{period.label}: {period.goals_for} for, {period.goals_against} against")
        blocks_for = "<i></i>" * period.goals_for
        blocks_against = "<i></i>" * period.goals_against
        items.append(
            f'<li class="ui-bars-period"><span class="ui-bars-side" data-side="for" '
            f'aria-hidden="true"><span class="ui-bars-num">{period.goals_for}</span><span '
            f'class="ui-bars-stack">{blocks_for}</span></span><span class="ui-bars-label" '
            f'aria-hidden="true">{e(period.label)}</span><span class="ui-bars-side" '
            f'data-side="against" aria-hidden="true"><span class="ui-bars-stack">'
            f'{blocks_against}</span><span class="ui-bars-num">{period.goals_against}</span>'
            f'</span><span class="sr-only">{e(said)}</span></li>')
    extra = ""
    if found.extra_time_for or found.extra_time_against:
        extra = (f'<p class="tm-note">In extra time: {found.extra_time_for} for, '
                 f"{found.extra_time_against} against (in no period).</p>")
    legend = ('<ul class="ui-bars-legend" aria-hidden="true"><li data-side="for">Goals for'
              '</li><li data-side="against">Goals against</li></ul>')
    html = (f'<figure class="ui-chart-bars" data-scale="{scale}"><figcaption class="sr-only">'
            f"Goals by 15-minute period</figcaption>{legend}"
            f'<ol class="ui-bars">{"".join(items)}</ol></figure>{line}{extra}')
    return html, payload


def _largest(facts: Facts, links: ui.Links, checked: str) -> tuple[str, dict]:
    found = derive.largest(facts.ref, _counted(facts))
    parts = []
    for kind, margin in (("win", found.win), ("defeat", found.defeat)):
        line = copy.largest_line(kind, margin, facts.today)
        rows = (_rows([margin.match], facts.ref, links, checked, label=line.split(":")[0])
                if margin else "")
        parts.append(f'<div class="tm-largest" data-kind="{kind}"><p class="tm-largest-line">'
                     f"{e(line)}</p>{rows}</div>")
    payload = {"order": found.order,
               "win": to_json(found.win.match) if found.win else None,
               "defeat": to_json(found.defeat.match) if found.defeat else None}
    return "".join(parts) + ui.order_line(found.order), payload


def _season_panel(facts: Facts, links: ui.Links, checked: str) -> tuple[str, dict]:
    if not facts.matches_read:
        return ui.empty(DEFERRED_LINE), {}
    rows, every = _records(facts)
    if not every.played:
        return ui.empty(copy.NO_RESULTS), {"records": []}
    record = _card("Record", f'<div class="season-card-body">{_stat_tiles(every)}</div>'
                   + _record_table(facts, rows, every)
                   + f'<p class="tm-card-line">{e(copy.WORKED_OUT)}</p>',
                   meta="All competitions in the sources", cls="tm-record-card")
    split, split_json = _split_table(facts)
    split_card = _card("Home and away", split, cls="tm-split-card")
    charts, chart_json = [], []
    for slug in facts.leagues:
        found = _position_chart(facts, slug)
        if found is not None:
            charts.append(found[0])
            chart_json.append(found[1])
    periods, periods_json = _periods(facts)
    periods_card = _card("Goals by 15-minute period",
                         f'<div class="season-card-body">{periods}</div>', cls="tm-periods")
    largest, largest_json = _largest(facts, links, checked)
    largest_card = _card("Largest win and defeat", f'<div class="season-card-body">{largest}'
                         "</div>", cls="tm-largest-card")
    chart_block = (f'<section class="tm-section" aria-labelledby="tm-positions-head"><h2 '
                   f'class="tm-section-head" id="tm-positions-head">Position by matchday</h2>'
                   f'<div class="tm-charts">{"".join(charts)}</div></section>') if charts else ""
    html = (f'<div class="tm-season">{record}<div class="tm-season-pair">{split_card}'
            f'{periods_card}</div>{chart_block}{largest_card}</div>')
    payload = {"records": [{"competition": slug, **_record_json(r)} for slug, r in rows],
               "all": _record_json(every), "order": copy.RECORD_ORDER,
               "split": split_json, "positions": chart_json, "periods": periods_json,
               "largest": largest_json, "source": copy.WORKED_OUT,
               "matches": [to_json(m) for m in facts.matches]}
    return html, payload


# ------------------------------------------------------------------ transfers


def _transfers_panel(facts: Facts) -> tuple[str, dict]:
    mine = facts.facts
    if mine is None:
        return ui.unavailable("Wikipedia"), {"tables": []}
    moves = list(mine.article.transfers)
    revised = next((s.revised for s in mine.article.sources if s.revised), None)
    credit = copy.transfer_credit(revised, facts.today)
    if not moves:
        return ui.empty(copy.NO_TRANSFERS) + f'<p class="tm-panel-line">{e(credit)}</p>', {
            "tables": [], "credit": credit}
    cards, payload = [], []
    for direction, title, club_head in (("in", "In", "From"), ("out", "Out", "To"),
                                        ("renewal", "Contract renewals", None)):
        listed: list[Transfer] = [m for m in moves if m.direction == direction]
        listed = sorted(listed, key=lambda m: m.day, reverse=True)  # stable: table order kept
        if not listed:
            continue
        heads = ['<th scope="col">Date</th>', '<th scope="col">Player</th>']
        if club_head:
            heads += [f'<th scope="col">{club_head}</th>', '<th scope="col">Type</th>']
        rows = []
        for move in listed:
            day = date.fromisoformat(move.day)
            cells = [f'<td><span class="tm-date">{e(_short_date(day))}</span></td>',
                     f'<th scope="row">{e(move.person)}</th>']
            if club_head:
                cells += [f"<td>{e(move.club or '—')}</td>", f"<td>{e(move.kind)}</td>"]
            rows.append(f"<tr>{''.join(cells)}</tr>")
        table = (f'<div class="ui-table-wrap"><table class="ui-table tm-transfers"><caption '
                 f'class="sr-only">{e(title)}</caption><thead><tr>{"".join(heads)}</tr></thead>'
                 f'<tbody>{"".join(rows)}</tbody></table></div>')
        cards.append(_card(title, table, meta=f"{len(listed)}", cls="tm-transfer-card"))
        payload.append({"direction": direction, "moves": [to_json(m) for m in listed]})
    html = (f'<div class="tm-transfers-grid">{"".join(cards)}</div>'
            + ui.order_line(copy.TRANSFERS_ORDER) + f'<p class="tm-panel-line">{e(credit)}</p>')
    return html, {"order": copy.TRANSFERS_ORDER, "tables": payload, "credit": credit}


_SHORT_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                 "Dec")


def _short_date(day: date) -> str:
    """"28 Oct 2026", in English whatever the server's locale."""
    return f"{day.day} {_SHORT_MONTHS[day.month - 1]} {day.year}"


# ------------------------------------------------------------------ the rail


def _rail(facts: Facts, links: ui.Links) -> str:
    parts = []
    upcoming = _upcoming(facts)
    live = _in_play(facts)
    if live is not None or upcoming is not None:
        parts.append(_next_card(facts, links, facts.now.isoformat()))
    for slug in facts.leagues[:2]:
        if slug in facts.tables:
            parts.append(_snippet(facts, slug, links, around=2))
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


def _tabs_of(facts: Facts) -> tuple[str, ...]:
    return TABS if facts.madrid else TABS[:-1]


def _tablist(facts: Facts, ask: Ask, key: str) -> str:
    items = []
    for tab in _tabs_of(facts):
        on = tab == ask.tab
        target = ask if on else Ask(tab=tab)
        items.append(
            f'<a class="ui-tab" role="tab" id="tm-tab-{tab}" href="{e(_href(key, target))}"'
            f' aria-controls="tm-panel-{tab}" aria-selected="{"true" if on else "false"}"'
            f' data-panel="{e(_panel(key, target))}">{copy.TAB_NAMES[tab]}</a>')
    return (f'<div class="ui-tablist tm-tabs" role="tablist" aria-label="{e(facts.ref.short)}"'
            f' data-kit-tabs>{"".join(items)}</div>')


async def _panel_html(facts: Facts, ask: Ask, links: ui.Links, key: str, checked: str,
                      missing: Sequence[str]) -> tuple[str, dict]:
    if ask.tab == "matches":
        return _matches_panel(facts, ask, links, key, checked)
    if ask.tab == "squad":
        return _squad_panel(facts, ask, links, key, missing)
    if ask.tab == "season":
        return _season_panel(facts, links, checked)
    if ask.tab == "transfers":
        return _transfers_panel(facts)
    return _overview(facts, links, key, checked)


def _about(facts: Facts, credits: Sequence[str], fd_off: bool) -> list[str | None]:
    return [ABOUT_ANSWER, ABOUT_HERO, ABOUT_MADRID_HERO if facts.madrid else None, ABOUT_FORM,
            ABOUT_GOLD, ABOUT_MADRID_SQUAD if facts.madrid else ABOUT_SQUAD,
            copy.POSITION_ORDER if facts.madrid else copy.POSITION_ORDER_OTHER,
            SCHEDULE_ORDER, ABOUT_SEASON, ABOUT_POSITIONS, ABOUT_PERIODS,
            copy.GRID_LABEL if facts.madrid else None,
            ABOUT_TRANSFERS if facts.madrid else None, ABOUT_LACKS,
            ABOUT_NO_FD if fd_off else None, _about_credits(credits)]


def _state(facts: Facts, freshness: Freshness) -> str:
    if freshness.partial:
        return "degraded"
    return http.listing_state("team", facts.matches)


async def compose(request: Request, key: str, ask: Ask, *, api: bool = False) -> Composed:
    found = season(request)
    catalog, links = found.catalog, found.links
    reads = Reads()
    with RequestBudget(CAP):
        facts = await _read(request, key, ask, reads, api=api)
        if facts.ref.key != key:
            return Composed(slots={}, payload={}, state="team", credits=[], name="",
                            canonical="", madrid=facts.madrid, moved=facts.ref.key)
        checked = _merged(reads, facts.today, facts.now).checked
        missing = _missing_lines(reads)
        panel, panel_json = await _panel_html(facts, ask, links, key, checked, missing)
    freshness = _merged(reads, facts.today, facts.now)
    credits = _credits(reads)
    answer = _answer(facts)
    panels = "".join(
        f'<div class="ui-tabpanel tm-panel" role="tabpanel" id="tm-panel-{tab}" '
        f'aria-labelledby="tm-tab-{tab}"'
        + (f" data-loaded>{panel}" if tab == ask.tab else " hidden>") + "</div>"
        for tab in _tabs_of(facts))
    fd_off = catalog.football is None or not catalog.football.enabled
    scope = [facts.team.area, site_nav.current_season(facts.today)]
    upcoming = _upcoming(facts)
    payload = {
        "club": {"key": facts.ref.key, "name": facts.ref.name, "short": facts.ref.short,
                 "plate": facts.ref.plate, "fd_id": facts.ref.fd_id, "area": facts.team.area,
                 "founded": facts.team.founded, "ground": facts.team.ground,
                 "coach": facts.team.coach.name if facts.team.coach else None,
                 "competitions": facts.comps},
        "answer": answer, "tab": ask.tab, "query": dict(ask.pairs()),
        "places": [{"competition": c.slug, "position": r.position, "shared": r.shared,
                    "points": r.points, "played": r.played} for c, r, _ in _places(facts)],
        "next": to_json(upcoming) if upcoming else None,
        "builder": (dict(zip(("label", "href"), _builder_action(facts), strict=True))
                    if _builder_action(facts) else None),
        "panel": panel_json, "freshness": to_json(freshness), "credits": credits,
        "missing": _missing_lines(reads),
    }
    slots = {
        "scope": _scope(scope), "title": e(facts.ref.short), "answer": e(answer),
        "actions": "", "controls": "", "primary": _hero(facts, links),
        "tabs": _tablist(facts, ask, key) + panels, "rail": _rail(facts, links),
        "freshness": ui.freshness_line(freshness),
        "about": ui.about([line for line in _about(facts, credits, fd_off) if line]),
    }
    return Composed(slots=slots, payload=payload, state=_state(facts, freshness),
                    credits=credits, name=facts.ref.short, canonical=_href(key, ask),
                    madrid=facts.madrid)


def _loading_page(request: Request, key: str, error: Loading) -> Response:
    """The club couldn't be found within the reads allowed (or its source is down): the page
    says so, with the degraded lifetime (never a 404, never kept long)."""
    private = season(request).private
    line = error.args[0] if error.args else DEFERRED_LINE
    body = (ui.unavailable("football-data.org") if error.down else ui.empty(line))
    slots = {"scope": "", "title": e("Club"), "answer": e(NOT_LOADED), "actions": "",
             "controls": "", "primary": body, "tabs": "", "rail": "",
             "freshness": "", "about": ""}
    page = site_nav.page(request, "madrid" if _is_madrid_key(key) else "team", slots=slots,
                         sources=[], canonical=f"/teams/{key}")
    return http.html(page, "degraded", private=private)


# ------------------------------------------------------------------ routes


def _canonical_key(request: Request, key: str) -> Response | None:
    spelled = canon.spelling(key)
    if spelled is None:
        return None
    return canon.permanent(f"/teams/{spelled}", list(request.query_params.multi_items()),
                           private=season(request).private)


def _redirect_query(request: Request, key: str, ask: Ask) -> Response | None:
    asked = list(request.query_params.multi_items())
    if asked == ask.pairs():
        return None
    return canon.permanent(f"/teams/{key}", ask.pairs(), private=season(request).private)


@router.get("/teams/{key}", response_class=HTMLResponse)
async def team_page(request: Request, key: str) -> Response:
    moved = _canonical_key(request, key)
    if moved is not None:
        return moved
    ask = ask_of(request.query_params, madrid=_is_madrid_key(key))
    moved = _redirect_query(request, key, ask)
    if moved is not None:
        return moved
    try:
        composed = await compose(request, key, ask)
    except Loading as error:
        return _loading_page(request, key, error)
    if composed.moved is not None:
        return canon.settle(request, "/teams/", key, composed.moved,
                            private=season(request).private)
    page = site_nav.page(request, "madrid" if composed.madrid else "team",
                         slots=composed.slots, name=composed.name, sources=composed.credits,
                         canonical=composed.canonical,
                         nav=None if composed.madrid else "leagues")
    return http.html(page, composed.state, private=season(request).private)


@router.get("/api/season/teams/{key}")
async def team_json(request: Request, key: str) -> JSONResponse:
    private = season(request).private
    ask = ask_of(request.query_params, madrid=_is_madrid_key(key))
    try:
        composed = await compose(request, key, ask, api=True)
    except Loading as error:
        return http.json({"detail": str(error.args[0] if error.args else DEFERRED_LINE)},
                         "degraded", private=private)
    if composed.moved is not None:
        raise http.Missing("club", api=True, private=private)
    payload = composed.payload
    article = season(request).catalog.article_ref() if _is_madrid_key(key) else None
    if article is not None and isinstance(payload, dict):
        # The season article the page reuses (CC BY-SA): its title, link, revision and time.
        payload = {**payload, "article": {"title": article[0], **to_json(article[1])}}
    return http.json(payload, composed.state, private=private)


@router.get("/api/season/teams/{key}/panel", response_class=HTMLResponse)
async def team_panel(request: Request, key: str) -> Response:
    """One tab's panel, for ``Kit.tabs`` and the squad's orders and the matches' filter: the
    reads of the page (held after its first view), within the cap."""
    private = season(request).private
    ask = ask_of(request.query_params, madrid=_is_madrid_key(key))
    reads = Reads()
    links = season(request).links
    try:
        with RequestBudget(CAP):
            facts = await _read(request, key, ask, reads, api=True)
            if facts.ref.key != key:
                raise http.Missing("club", api=True, private=private)
            checked = _merged(reads, facts.today, facts.now).checked
            panel, _ = await _panel_html(facts, ask, links, key, checked,
                                         _missing_lines(reads))
    except Loading as error:
        line = error.args[0] if error.args else DEFERRED_LINE
        return http.html(ui.empty(line), "degraded", api=True, private=private)
    freshness = _merged(reads, facts.today, facts.now)
    note = (f'<p class="page-freshness" data-partial>{e(DEFERRED_LINE)}</p>'
            if freshness.partial else "")
    return http.html(panel + note, _state(facts, freshness), api=True, private=private)
