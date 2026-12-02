"""The season view of Match (``/matches/{key}``), its JSON, its tab panels and its in-play
fragments (PR 6.2), built in wave P2-A.

**What the page shows**, top to bottom:

1. the H1 ("<Home> v <Away>"), the answer and the actions: on a Real Madrid match the lineup
   builder's way in where the app serves it (X-03, PR 5.1: "Build an XI against <opponent>"
   before a match to come, the one primary action; "What the criteria picked before this
   match" after a played one the builder's Past matches lists), then Follow and Copy link; on
   a phone the result card comes first and the H1 under it (``data-hero-first``, PR 6.2's
   wireframe);
2. the result card (``ui-scoreline`` on the broadcast card): the competition and round, both
   plates and names, the result or the kick-off, the status line (PR 4.4), the half-time
   result, the scorers of each side where a source names them, and the date in the reader's
   time zone;
3. the tabs, Summary in the HTML and the others on first opening (``?tab=`` without script):
   - **Summary**: the goals timeline (or the one line that says no free source names this
     competition's scorers), Real Madrid's matchday squad on their finished La Liga and
     Champions League matches (wave P3-B, P-D7: football-data.org's named lists, shown only
     where every check of ``following_copy.CHECKS`` holds, else one line), "Appeared for
     Real Madrid" on Real Madrid's finished matches (Wikipedia's appearance table, by
     revision), the match facts, and the line that says what the free sources do not carry;
     before kick-off, both clubs' form comes first;
   - **Table** (league and league-phase matches): "Before kick-off · After full time · Now",
     the two clubs bold on a filled row (never gold) with two places either side of each,
     the movement line ("After this result, Real Madrid moved up 2 places to 1st"), and the
     full table one link away;
   - **Form**: each club's last five results before kick-off, newest first, with the true
     count;
   - **Head-to-head**: the three-part bar, the meetings newest first and the span line;
4. from 1100 px a rail: the table around both clubs and both clubs' form before kick-off;
5. the freshness line and "About these numbers", closed.

**One composer** (``compose``) feeds the page, the JSON (``/api/season/matches/{key}``), the
panels and the in-play fragments, so the sentence, the numbers and the orders are one object
(M-02).

**Reads and budget** (PLAN 3.6: two football-data.org requests cold, one more for a
head-to-head season not held). The view opens a ``RequestBudget`` and reads, in this order: the
match (its day's resource), its goals (no football-data.org request: the day is held), the
season of its competition (the tables before and after, and the form), Real Madrid's other
competitions on their matches (their form), the source's own table where the budget reaches it
(else the table worked out from the same results, its order line saying so), the home club's
ground only where a list held carries it (never a request of its own), Real Madrid's season
facts (appearances by match: Wikipedia, no football-data.org request), each Real Madrid
player's named list where held (the matchday squad: no request, the warm run reads them), and
the head-to-head where its tab is asked for. A list the budget cannot reach is left out and
the page says so (the partial line, the degraded lifetime); the next view fills it.

**R9.** Positions in the sentence, the "Before kick-off" table, both clubs' form and the
head-to-head count only matches on days before the match's day (Europe/Madrid). "After full
time" is the "Before kick-off" table with this match's result added and nothing else, so the
movement line is this result's alone.

**Polling** (G-11). While the match is in play or paused the result card and the goals carry
``data-live`` and their fragment's address (``data-poll``); the kit asks again every 60 s
while the page is visible and stops once a fragment comes back without ``data-live``. The
card's fragment carries the result the page showed (``seen``), so a changed result is read out
once, politely: "Goal reported: …" where the goal feed names the scorer, else "Result now …".

**Old addresses** (MP-13). A board id at ``/matches/{legacy}`` goes to the numeric key (308)
once the crosswalk has joined it to a football-data.org match, and is the match's address
otherwise; ``/?match=<board id>`` reaches it through the Matches page. A key spelled out of
the grammar, a stale slug or an id alone goes to the match's own key (308).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .... import site_nav
from ...feed import FeedError
from ...openfootball import NoSeason
from .. import canon, crosswalk, derive, http, zones
from .. import goals as goal_rules
from .. import markup as ui
from ..budget import DEFERRED_LINE, RequestBudget
from ..catalog import NO_APPEARANCES, REVISIONS_DOWN, Catalog, MadridFacts, Unknown
from ..competitions import BY_SLUG, season_label, season_year
from ..keys import legacy
from ..model import (
    Appearance,
    Coverage,
    Freshness,
    GoalEvent,
    Match,
    PersonRef,
    SquadEntry,
    StandingRow,
    Table,
    Team,
    TeamRef,
    View,
    to_json,
)
from ..revisions import PENDING
from . import Season, season
from . import following as squad_rules
from . import following_copy as squad_copy
from . import match_copy as copy
from .competitions import table_markup

__all__ = [
    "router", "PAGE", "CAP", "H2H_CAP", "POLL_MS", "TABS", "FORM_N", "AROUND", "RAIL_AROUND",
    "MADRID_SEASONS", "Asked", "Reads", "Composed", "parse_query", "has_table", "read",
    "read_h2h", "compose", "hero", "goals_section", "panel", "payload", "rail",
    "BuilderLinks", "NO_BUILDER", "builder_links", "builder_action", "BUILDER_PATH", "REPLAY_PATH",
    "REPLAY_SAME_DAY",
]

router = APIRouter()

PAGE = "season_match"
"""The page's ``site_nav.PAGES`` entry (``season/match.html``, pattern ``/matches/{key}``)."""
CAP = 2
"""PLAN 3.6: football-data.org requests a cold Match view may make."""
H2H_CAP = 1
"""One more where the head-to-head tab is asked for and a season it reads is not held."""
POLL_MS = 60_000
TABS = ("summary", "table", "form", "h2h")
FORM_N = 5
AROUND = 2
"""The Table tab: places either side of each club (PR 6.2)."""
RAIL_AROUND = 1
"""The rail's table: one place either side of each club."""
MADRID_SEASONS = ("la-liga", "champions-league", "copa-del-rey", "supercopa")
"""Real Madrid's competitions, read for their form on a Real Madrid match."""
_TABLE_STAGES = frozenset({"REGULAR_SEASON", "LEAGUE_STAGE"})
_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_TO_COME = frozenset({"TIMED", "SCHEDULED"})
_NOT_PLAYED = _TO_COME | {"POSTPONED", "CANCELLED"}
"""A match that has not kicked off (or will not): Summary leads with both clubs' form."""
_GROUPS = (("GK", "Goalkeepers"), ("DF", "Defenders"), ("MF", "Midfielders"),
           ("FW", "Forwards"))
BUILDER_PATH = "/lineup/builder"
"""The lineup builder's page (PLAN 3.7): linked only where the app serves it."""
REPLAY_PATH = "/api/season/lineup/builder/replay"
"""Registered only where the builder's replay is on (``builder.routes.REPLAY``, B12)."""
REPLAY_SAME_DAY = False
"""Whether the builder's Past matches lists a match finished today (X-14 makes it so): until
then a played match is linked to its replay from the day after it, as ``past_matches`` lists
it, so no link opens a refusal."""
_PITCH_ICON = ('<svg class="mp-action-icon" viewBox="0 0 20 20" aria-hidden="true" '
               'focusable="false"><rect x="3" y="2.5" width="14" height="15" rx="1.5"/>'
               '<path d="M3 10h14"/><circle cx="10" cy="10" r="2.4"/></svg>')
_COPY_ICON = ('<svg class="page-copy-icon" viewBox="0 0 20 20" aria-hidden="true" '
              'focusable="false"><path d="M8.5 11.5a3.5 3.5 0 0 0 5 0l2.5-2.5a3.5 3.5 0 0 0-5-5'
              'l-1 1"/><path d="M11.5 8.5a3.5 3.5 0 0 0-5 0L4 11a3.5 3.5 0 0 0 5 5l1-1"/></svg>')
_BALL = ('<svg class="ui-timeline-ball" viewBox="0 0 16 16" aria-hidden="true" '
         'focusable="false"><circle cx="8" cy="8" r="6.25"/><path d="M8 4.6l2.4 1.75-.9 2.85'
         'H6.5l-.9-2.85z"/></svg>')


# ------------------------------------------------------------------ the query


@dataclass(frozen=True)
class Asked:
    """What a Match address asks for, in its one spelling: a tab, and on the Table tab the
    table shown ("now" unless asked)."""

    tab: str = "summary"
    table: str = "now"

    def pairs(self) -> list[tuple[str, str]]:
        """The canonical query: ``tab`` (left out for Summary), then ``table`` (Table tab
        only, left out for "now")."""
        found = [] if self.tab == "summary" else [("tab", self.tab)]
        if self.tab == "table" and self.table != "now":
            found.append(("table", self.table))
        return found


def has_table(match: Match) -> bool:
    """Whether the match has a Table tab: a league's or a league phase's match (PR 6.2)."""
    config = BY_SLUG.get(match.competition)
    return (config is not None and config.kind in ("league", "league_phase")
            and config.zones is not None
            and (match.stage is None or match.stage in _TABLE_STAGES))


def parse_query(params: Mapping[str, str] | object, *, table: bool) -> Asked:
    """The address's ``Asked``: an unknown tab is Summary; the Table tab only where the match
    has one; an unknown table is "now"."""
    def get(name: str) -> str:
        getter = getattr(params, "get", None)
        value = getter(name) if getter else None
        return str(value or "").strip().casefold()

    tab = get("tab")
    tab = {"head-to-head": "h2h", "headtohead": "h2h"}.get(tab, tab)
    if tab not in TABS or (tab == "table" and not table):
        tab = "summary"
    shown = get("table")
    shown = shown if shown in copy.SEGMENTS else "now"
    return Asked(tab=tab, table=shown if tab == "table" else "now")


# ------------------------------------------------------------------ reading


@dataclass
class Reads:
    """What one view read, under its budget."""

    match: View[Match]
    goals: View[list[GoalEvent]] | None = None
    season: View[list[Match]] | None = None
    others: list[View[list[Match]]] = field(default_factory=list)
    standings: View[Table] | None = None
    teams: View[list[Team]] | None = None
    madrid: View[MadridFacts] | None = None
    madrid_down: bool = False
    named: dict[int, squad_rules.NamedList] | None = None
    fd_on: bool = False
    h2h: View[derive.H2H] | None = None
    h2h_line: str | None = None
    partial: bool = False


def _now(catalog: Catalog) -> datetime:
    return catalog.now()


def _config_kind(match: Match) -> str | None:
    config = BY_SLUG.get(match.competition)
    return config.kind if config else None


async def read(catalog: Catalog, first: View[Match], *, light: bool = False) -> Reads:
    """The view's reads after the match (``first``), in the module's order, under the budget
    the caller opened. ``light``: the in-play fragments, which read the match and its goals
    only."""
    found = Reads(match=first)
    match = first.value
    try:
        found.goals = await catalog.goals(match.key)
    except FeedError:
        found.goals = None
    if light:
        found.partial = first.freshness.partial
        return found
    madrid = goal_rules.madrid_side(match) is not None
    try:
        found.season = await catalog.season_matches(match.competition)
    except (Unknown, NoSeason, FeedError):
        found.season = None
    if madrid:
        for slug in MADRID_SEASONS:
            if slug == match.competition:
                continue
            try:
                found.others.append(await catalog.season_matches(slug))
            except (Unknown, NoSeason, FeedError):
                # A competition this app does not carry (a gate, no key and no free feed), or
                # Wikipedia down for the cups: that form is left out, and the line says from
                # which competitions it was read.
                continue
    if has_table(match):
        try:
            found.standings = await catalog.table(match.competition)
        except (Unknown, FeedError):
            # Not held and past the cap: the table is worked out from the season's results
            # instead, and its order line says so.
            found.standings = None
    if match.ground is None and _config_kind(match) == "league":
        # The home club's ground (a fact line only): from a list held, never a request.
        with RequestBudget(0):
            try:
                teams = await catalog.teams(match.competition)
                found.teams = None if teams.freshness.partial else teams
            except (Unknown, FeedError):
                found.teams = None
    if madrid and match.status == "FINISHED":
        try:
            found.madrid = await catalog.madrid()
        except FeedError:
            found.madrid, found.madrid_down = None, True
    found.fd_on = catalog.football is not None
    if found.madrid is not None and squad_rules.covers(match):
        # The matchday squad's lists: only where held (no request, P-D7).
        found.named = await squad_rules.read_named(catalog, found.madrid.value, match)
    views = [first, found.goals, found.season, *found.others, found.madrid]
    found.partial = any(v is not None and v.freshness.partial for v in views)
    return found


async def read_h2h(catalog: Catalog, found: Reads) -> None:
    """The head-to-head of the match's clubs, before its day (R9), under the cap the caller
    opened (``H2H_CAP``); where it cannot be read, its line, and the view is partial."""
    match = found.match.value
    day = derive.day_of(match)
    if day is None:
        return
    try:
        found.h2h = await catalog.h2h(match.home.key, match.away.key, day)
    except (Unknown, NoSeason, FeedError) as exc:
        found.h2h, found.h2h_line = None, str(exc) or DEFERRED_LINE
        found.partial = True
        return
    found.partial = found.partial or found.h2h.freshness.partial


# ------------------------------------------------------------------ composing


@dataclass(frozen=True)
class ClubForm:
    club: TeamRef
    form: derive.Form
    caption: str
    searched: tuple[str, ...]


@dataclass(frozen=True)
class Appeared:
    """"Appeared for Real Madrid" (PLAN P2-A): the players, or the line in their place."""

    players: tuple[tuple[SquadEntry | None, Appearance], ...]
    line: str | None
    revised: str | None
    revision_url: str | None


@dataclass(frozen=True)
class Tables:
    before: Table | None
    after: Table | None
    now: Table | None
    now_derived: bool
    movement: str
    marked: dict[str, dict[int, zones.Zone]]
    rule: zones.Rule | None


@dataclass
class Composed:
    """One view of the Match page: everything the page, the JSON and the fragments show."""

    match: Match
    asked: Asked
    now: datetime
    links: ui.Links
    day: date | None
    madrid: str | None
    events: list[GoalEvent] | None
    coverage: tuple[Coverage, ...]
    goals_line: str | None
    count_lines: tuple[str, ...]
    answer: copy.Answer
    table: Tables | None
    table_tab: bool
    forms: tuple[ClubForm, ...]
    appeared: Appeared | None
    squad: squad_rules.MatchdaySquad | None
    facts: list[tuple[str, object]]
    facts_json: list[dict]
    h2h: derive.H2H | None
    h2h_line: str | None
    freshness: Freshness
    credits: tuple[str, ...]
    state: str
    live: bool
    asof: str | None
    about: list[str]
    announce: str = ""
    builder: tuple[str, str, bool] | None = None
    h2h_unread: tuple[str, ...] = ()
    """The head-to-head's seasons not read yet, one line per competition (X-05(b))."""


def _rows(reads: Reads) -> list[Match]:
    """The match's competition's rows, this match's own row in place of the season's (the
    match view was read no earlier)."""
    match = reads.match.value
    rows = [m for m in (reads.season.value if reads.season else ()) if m.key != match.key]
    return [*rows, match]


def _table_rows(rows: Iterable[Match]) -> list[Match]:
    return [m for m in rows if m.stage is None or m.stage in _TABLE_STAGES]


def _club_row(table: Table | None, club: TeamRef) -> StandingRow | None:
    if table is None:
        return None
    return next((row for row in table.rows if crosswalk.same_club(row.team, club)), None)


def _counted_any(table: Table | None) -> bool:
    return table is not None and any(row.played for row in table.rows)


def _order_clubs(match: Match, madrid: str | None) -> tuple[TeamRef, TeamRef]:
    """Real Madrid first where they play (B17), else the home club first."""
    if madrid == "away":
        return match.away, match.home
    return match.home, match.away


def _tables(reads: Reads, match: Match, day: date | None, madrid: str | None,
            today: date) -> Tables | None:
    if not has_table(match) or day is None:
        return None
    slug = match.competition
    config = BY_SLUG[slug]
    if match.season != season_label(config, season_year(config, today)):
        # A match of an earlier season: this season's rows are not its table.
        return None
    rows = _table_rows(_rows(reads))
    if not any(m.key != match.key for m in rows) and reads.standings is None:
        return None
    before = derive.table(rows, view="after", before=day, competition=slug)
    after = None
    if derive.counted(match):
        # This result added to the table before kick-off, and nothing else: every other
        # match on or after the day is listed (its clubs keep their rows) but not counted.
        kept = [m if m.key == match.key or ((d := derive.day_of(m)) is not None and d < day)
                else replace(m, status="SCHEDULED") for m in rows]
        after = derive.table(kept, view="after", after=day, competition=slug)
    if reads.standings is not None and any(_club_row(reads.standings.value, c)
                                           for c in (match.home, match.away)):
        now, derived = reads.standings.value, False
    else:
        now, derived = derive.table(rows, view="all", competition=slug), True
    clubs = _order_clubs(match, madrid)
    movement = ""
    if after is not None and _counted_any(before):
        changes = []
        for club in clubs:
            was, now_row = _club_row(before, club), _club_row(after, club)
            if was is None or now_row is None:
                changes = []
                break
            changes.append((club.short, was.position, now_row.position, now_row.shared))
        movement = copy.movement(changes)
    rule = zones.rule(slug, match.season)
    marked = {name: zones.places(rule, table.rows) for name, table in
              (("before", before), ("after", after), ("now", now)) if table is not None}
    return Tables(before=before, after=after, now=now, now_derived=derived, movement=movement,
                  marked=marked, rule=rule)


def _forms(reads: Reads, match: Match, day: date | None,
           madrid: str | None) -> tuple[ClubForm, ...]:
    if day is None:
        return ()
    views = [v for v in ([reads.season] if reads.season else []) + reads.others]
    rows = [*_rows(reads), *(m for v in reads.others for m in v.value)]
    found = []
    for club in (match.home, match.away):
        form = derive.form(club, rows, day, n=FORM_N)
        searched = []
        for view in views:
            # The competitions it played in before the match's day (R9): where its form
            # was looked for.
            slugs = {m.competition for m in view.value
                     if (d := derive.day_of(m)) is not None and d < day
                     and (crosswalk.same_club(m.home, club)
                          or crosswalk.same_club(m.away, club))}
            searched += [s for s in sorted(slugs, key=lambda s: BY_SLUG[s].order)
                         if s not in searched]
        if not searched:
            searched = [match.competition]
        # In the fixed order of competitions (PR 2.1), Real Madrid's first.
        searched.sort(key=lambda slug: BY_SLUG[slug].order)
        found.append(ClubForm(club=club, form=form,
                              caption=copy.form_caption(form.count, FORM_N),
                              searched=tuple(searched)))
    return tuple(found)


def _appeared(reads: Reads, match: Match) -> Appeared | None:
    """Real Madrid's appearances in this match from the revision reader's grid, in the squad
    list's order; the pending line where the match is not attributable (yet)."""
    if goal_rules.madrid_side(match) is None or match.status != "FINISHED":
        return None
    if reads.madrid is None:
        return (Appeared((), REVISIONS_DOWN, None, None) if reads.madrid_down else None)
    facts = reads.madrid.value
    if facts.grid is None:
        if NO_APPEARANCES in reads.madrid.missing:
            return None
        line = REVISIONS_DOWN if REVISIONS_DOWN in reads.madrid.freshness.lines else PENDING
        return Appeared((), line, None, None)
    keys = {match.key, *match.legacy_keys}
    for box in facts.article.matches:
        if box.key in keys or keys & set(box.legacy_keys):
            keys |= {box.key, *box.legacy_keys}
    check = next((c for c in facts.grid.checks if c.match in keys), None)
    rows = [a for a in facts.appearances if a.match in keys]
    if check is None and not rows:
        return Appeared((), PENDING, None, None)
    if check is not None and not check.attributable:
        return Appeared((), check.line or PENDING, None, None)
    squad = {entry.person.key: (n, entry) for n, entry in enumerate(facts.squad)}
    shown = [a for a in rows if a.state == "appeared"]
    ordered = sorted(enumerate(shown), key=lambda item: (
        squad[item[1].person.key][0] if item[1].person.key in squad else len(squad), item[0]))
    players = tuple((squad.get(a.person.key, (0, None))[1], a) for _, a in ordered)
    stamps = [(ref.revised, ref.url) for _, a in players for ref in a.sources if ref.revised]
    revised, url = max(stamps) if stamps else (None, None)
    if not players:
        return Appeared((), PENDING, None, None)
    return Appeared(players, None, revised, url)


def _squad(reads: Reads, match: Match) -> squad_rules.MatchdaySquad | None:
    """Real Madrid's matchday squad (PR 6.2 section 2, P-D7): ``following.matchday_squad``
    on the facts and the named lists this view read, with Wikipedia's appearances in this
    match for its fifth check; ``None`` where it is not worked out for this match."""
    if reads.madrid is None or not squad_rules.covers(match):
        return None
    facts = reads.madrid.value
    keys = {match.key, *match.legacy_keys}
    for box in facts.article.matches:
        if box.key in keys or keys & set(box.legacy_keys):
            keys |= {box.key, *box.legacy_keys}
    appeared = [a for a in facts.appearances if a.match in keys]
    return squad_rules.matchday_squad(match, facts, reads.named, appeared=appeared,
                                      fd_on=reads.fd_on)


def _ground_fact(reads: Reads, match: Match, links: ui.Links) -> tuple[str, object] | None:
    if match.ground:
        return ("Ground", match.ground)
    if _config_kind(match) != "league" or reads.teams is None:
        return None
    team = next((t for t in reads.teams.value if crosswalk.same_club(t.ref, match.home)), None)
    if team is None or not team.ground:
        return None
    return ("Home club’s ground", team.ground)


def _report(url: str) -> ui.Markup:
    host = (urlsplit(url).hostname or url).removeprefix("www.")
    return ui.Markup(f'<a href="{ui.e(url)}" rel="noopener nofollow" data-no-prefetch>'
                     f"{ui.e(host)}</a>")


def _facts(reads: Reads, match: Match, links: ui.Links, day: date | None
           ) -> tuple[list[tuple[str, object]], list[dict]]:
    """The match facts (PR 6.2), each only where a source states it (MP-8)."""
    items: list[tuple[str, object]] = []
    shown: list[dict] = []
    if match.kickoff_utc and match.status != "SCHEDULED":
        items.append(("Kick-off", ui.Markup(ui.time_tag(match.kickoff_utc, "day-time"))))
        shown.append({"label": "Kick-off", "value": match.kickoff_utc})
    elif day is not None:
        said = f"{copy.fixture_day(day)}, the time to be confirmed"
        items.append(("Kick-off", said))
        shown.append({"label": "Kick-off", "value": said})
    href = links.competition(match.competition)
    name = copy.comp_name(match.competition)
    label = copy.eyebrow(match)
    rest = label[len(name):]
    comp = (ui.Markup(f'<a href="{ui.e(href)}">{ui.e(name)}</a>{ui.e(rest)}') if href
            else label)
    items.append(("Competition", comp))
    shown.append({"label": "Competition", "value": label})
    ground = _ground_fact(reads, match, links)
    if ground is not None:
        items.append(ground)
        shown.append({"label": ground[0], "value": ground[1]})
    if match.referee:
        items.append(("Referee", match.referee))
        shown.append({"label": "Referee", "value": match.referee})
    if match.attendance:
        items.append(("Attendance", f"{match.attendance:,}"))
        shown.append({"label": "Attendance", "value": match.attendance})
    if match.report_url:
        items.append(("Match report", _report(match.report_url)))
        shown.append({"label": "Match report", "value": match.report_url})
    return items, shown


def _goals(reads: Reads, match: Match) -> tuple[list[GoalEvent] | None, tuple[Coverage, ...],
                                                 str | None, tuple[str, ...]]:
    """The events to show, the coverage, the line in place of the timeline (``None`` where
    the timeline shows), and the lines under it: the count line exactly where the named
    goals differ from the result (MP-4), and the disagreement line while in play."""
    if reads.goals is None:
        return None, (), None, ()
    events = list(reads.goals.value)
    coverage = tuple(reads.goals.coverage)
    if match.status in _TO_COME or match.status in ("POSTPONED", "CANCELLED"):
        return events, coverage, None, ()
    lines = []
    replaced = None
    for item in coverage:
        if item.line == goal_rules.NO_SOURCE:
            replaced = copy.no_goal_source(match.competition)
        elif item.line in (goal_rules.NO_REPORT, goal_rules.DROPPED, goal_rules.AWARDED):
            replaced = item.line
        elif item.what == "goal_reports" or (item.what == "scorers" and item.of
                                             and item.known != item.of):
            # The disagreement line while in play; the count line exactly where the named
            # goals differ from the result (MP-4).
            lines.append(item.line)
    if replaced is not None and not events:
        return events, coverage, replaced, tuple(lines)
    return events, coverage, None, tuple(lines)


def _credits(reads: Reads, *, appeared: bool, tables: bool, h2h: bool) -> tuple[str, ...]:
    used: list[str] = list(reads.match.credits)
    views = [reads.goals, reads.season, *reads.others]
    if tables:
        views.append(reads.standings)
    if appeared:
        views.append(reads.madrid)
    if h2h:
        views.append(reads.h2h)
    for view in views:
        if view is not None:
            used += [c for c in view.credits if c not in used]
    order = ("football_data_org", "wikipedia", "wikidata", "openfootball", "openligadb")
    return tuple(c for c in order if c in used)


def _freshness(reads: Reads) -> Freshness:
    lines: list[str] = []
    views = [reads.match, reads.goals, reads.season, *reads.others, reads.madrid, reads.h2h]
    for view in views:
        if view is None:
            continue
        for line in view.freshness.lines:
            if not line.startswith("Results through ") and line != DEFERRED_LINE \
                    and line not in lines:
                lines.append(line)
    if reads.partial:
        lines.append(DEFERRED_LINE)
    return Freshness(through=None, checked=reads.match.freshness.checked, lines=tuple(lines),
                     partial=reads.partial)


# ------------------------------------------------------------------ into the lineup builder


@dataclass(frozen=True)
class BuilderLinks:
    """What of the lineup builder the serving app answers (X-03): its page (a fixture's
    link) and its replay (a played match's link). The default links nothing."""

    fixture: bool = False
    replay: bool = False


_BUILDER_STATE = "season_match_builder_links"
"""Where ``builder_links`` keeps its answer on ``app.state``, with the routes it read."""


def _answers(app: object, path: str) -> bool:
    # A GET scope for the path, matched through every route as a request is (an included
    # router through, whatever form the framework keeps it in), as ``site_nav`` asks.
    scope = {"type": "http", "method": "GET", "path": path, "root_path": "",
             "query_string": b"", "headers": []}
    for route in getattr(app, "routes", ()):
        matches = getattr(route, "matches", None)
        if matches is not None and getattr(matches(scope)[0], "name", None) == "FULL":
            return True
    return False


NO_BUILDER = BuilderLinks()
"""An app that serves neither the builder nor its replay: no link."""


def builder_links(app: object) -> BuilderLinks:
    """The builder links ``app`` serves: its page where ``site_nav`` finds it served, and the
    replay where its route is registered (``builder.routes.REPLAY``); worked out once per
    set of routes."""
    routes = tuple(getattr(app, "routes", ()))
    stamp = tuple(id(route) for route in routes)
    state = getattr(app, "state", None)
    known = getattr(state, _BUILDER_STATE, None) if state is not None else None
    if known is not None and known[0] == stamp:
        return known[1]
    fixture = BUILDER_PATH in site_nav.served_paths(app)
    found = BuilderLinks(fixture=fixture, replay=fixture and _answers(app, REPLAY_PATH))
    if state is not None:
        setattr(state, _BUILDER_STATE, (stamp, found))
    return found


def _builder_token(match: Match) -> str:
    """The builder's own spelling of a match (its football-data.org id, else its key), so
    the link opens with no 308 (``routes._token``, ``page._match_token``)."""
    return str(match.fd_id) if match.fd_id is not None else match.key


def builder_action(match: Match, *, today: date, served: BuilderLinks
                   ) -> tuple[str, str, bool] | None:
    """The lineup builder's action on a match page (X-03), as (label, address, primary), or
    ``None``: only on Real Madrid's matches in the competitions the builder reads
    (``MADRID_SEASONS``); before a match to come (from its own day, as the builder lists
    fixtures), "Build an XI against <opponent>", the page's one primary action; after a
    played one, from the day after it (``REPLAY_SAME_DAY``), the replay of what the criteria
    picked before it. Nothing new is read: the link names the match, and the builder picks
    from the reader's criteria (R1a)."""
    side = goal_rules.madrid_side(match)
    day = derive.day_of(match)
    if side is None or day is None or match.competition not in MADRID_SEASONS:
        return None
    token = _builder_token(match)
    if match.status in _TO_COME and day >= today and served.fixture:
        other = match.away if side == "home" else match.home
        return (copy.builder_action(other.short),
                f"{BUILDER_PATH}?{urlencode([('fixture', token)])}", True)
    played = day <= today if REPLAY_SAME_DAY else day < today
    if match.status == "FINISHED" and played and served.replay:
        return (copy.BUILDER_REPLAY, f"{BUILDER_PATH}?{urlencode([('match', token)])}", False)
    return None


def _announce(match: Match, seen: tuple[int, int] | None,
              events: Sequence[GoalEvent] | None) -> str:
    if seen is None or match.status not in (_LIVE | {"FINISHED"}):
        return ""
    now = (match.result.home, match.result.away)
    if None in now or now == seen:
        return ""
    total = (match.result.home or 0) + (match.result.away or 0)
    named = [e for e in events or () if e.scorer]
    if named and len(events or ()) == total:
        last = named[-1]
        club = (match.home if last.side == "home" else match.away).short
        return copy.announce_goal(match, last.scorer, club)
    return copy.announce_result(match)


def compose(reads: Reads, asked: Asked, *, now: datetime, links: ui.Links,
            seen: tuple[int, int] | None = None,
            builder: BuilderLinks = NO_BUILDER) -> Composed:
    """The view (``Reads`` -> ``Composed``)."""
    match = reads.match.value
    day = derive.day_of(match)
    madrid = goal_rules.madrid_side(match)
    events, coverage, goals_line, count_lines = _goals(reads, match)
    tables = _tables(reads, match, day, madrid, derive.cutoff(now))
    table_tab = has_table(match) and (tables is not None or reads.partial)
    if asked.tab == "table" and not table_tab:
        asked = Asked()
    positions = None
    if match.status == "TIMED" and tables is not None and _counted_any(tables.before):
        rows = [(club.key, _club_row(tables.before, club))
                for club in _order_clubs(match, madrid)]
        if all(row is not None for _, row in rows):
            positions = rows
    asof = ui.madrid_clock(reads.match.freshness.checked) if match.status in _LIVE else None
    answer = copy.answer(match, day=day, clock=ui.madrid_clock(match.kickoff_utc), asof=asof,
                         madrid=madrid, events=events, positions=positions)
    forms = _forms(reads, match, day, madrid)
    appeared = _appeared(reads, match)
    squad = _squad(reads, match)
    facts, facts_json = _facts(reads, match, links, day)
    h2h = reads.h2h.value if reads.h2h is not None else None
    credits = _credits(reads, appeared=bool(appeared and appeared.players)
                       or bool(squad and squad.shown),
                       tables=tables is not None, h2h=h2h is not None)
    freshness = _freshness(reads)
    state = "degraded" if reads.partial else http.match_state(match, now)
    goal_sources = tuple(dict.fromkeys(ref.provider for e in events or () for ref in e.sources))
    about = [*copy.sources_lines(credits, goals=goal_sources),
             *(line.line for line in coverage if line.line),
             *copy.about_lines(goals=match.status not in _TO_COME, table=tables is not None,
                               after=tables is not None and tables.after is not None,
                               appeared=appeared is not None, h2h=asked.tab == "h2h")]
    if tables is not None:
        about.append(copy.NOW_DERIVED if tables.now_derived else copy.NOW_SOURCE)
        about += zones.about_lines(tables.rule)
    if h2h is not None:
        about.append(h2h.span)
    if squad is not None:
        about += list(squad_copy.SQUAD_ABOUT)
        if not squad.shown and squad.failed is not None:
            # The withheld squad's check, here rather than on the page (C01).
            about.append(squad_copy.check_failed(squad.failed))
    elif madrid is not None and match.status == "FINISHED":
        about.append(squad_copy.SQUAD_NOT_COVERED)
    about += list(reads.match.missing)
    return Composed(
        match=match, asked=asked, now=now, links=links, day=day, madrid=madrid, events=events,
        coverage=coverage, goals_line=goals_line, count_lines=count_lines, answer=answer,
        table=tables, table_tab=table_tab, forms=forms, appeared=appeared, squad=squad,
        facts=facts, facts_json=facts_json,
        h2h=h2h, h2h_line=reads.h2h_line, freshness=freshness, credits=credits, state=state,
        live=match.status in _LIVE, asof=asof, about=list(dict.fromkeys(about)),
        announce=_announce(match, seen, events),
        builder=builder_action(match, today=derive.cutoff(now), served=builder),
        h2h_unread=tuple(reads.h2h.missing) if reads.h2h is not None else ())


# ------------------------------------------------------------------ markup: the result card


def _href(path: str, pairs: Sequence[tuple[str, str]]) -> str:
    return path + (f"?{urlencode(list(pairs))}" if pairs else "")


def live_url(c: Composed, part: str) -> str:
    pairs = [("part", part)]
    if part == "head" and c.match.result.home is not None and c.match.result.away is not None:
        pairs.append(("seen", f"{c.match.result.home}-{c.match.result.away}"))
    return _href(f"/api/season/matches/{c.match.key}/live", pairs)


def _live_attrs(c: Composed, part: str) -> str:
    if not c.live:
        return ""
    return (f' data-live data-poll="{ui.e(live_url(c, part))}" data-poll-ms="{POLL_MS}"')


def _hero_side(c: Composed, side: str) -> str:
    ref: TeamRef = getattr(c.match, side)
    name = ui.club_name(ref, c.links, competition=c.match.competition)
    return (f'<div class="ui-scoreline-team" data-side="{side}" data-club="{ui.e(ref.key)}">'
            f"{ui.club_plate(ref, 72, hero=True)}{name}</div>")


def _hero_goals(c: Composed, side: str) -> str:
    """One side's scorers under its name: "Kai Delantero 12’ (pen.), 55’", each scorer once,
    in the order of his first goal; an own goal under the side it counted for."""
    events = [e for e in c.events or () if e.side == side and e.scorer]
    by: dict[tuple[str, bool], list[GoalEvent]] = {}
    for event in events:
        by.setdefault((event.scorer, event.own_goal), []).append(event)
    items = []
    for (name, _), goals in by.items():
        marks = ", ".join(copy.minute(g) + (" (pen.)" if g.penalty else "")
                          + (" (o.g.)" if g.own_goal else "") for g in goals)
        items.append(f'<li><span class="ui-scoreline-scorer">{ui.e(name)}</span> '
                     f'<span class="ui-scoreline-minutes">{ui.e(marks)}</span></li>')
    if not items:
        return ""
    label = f"{getattr(c.match, side).short} goals"
    return (f'<ul class="ui-scoreline-goals" data-side="{side}" aria-label="{ui.e(label)}">'
            f'{"".join(items)}</ul>')


def _hero_centre(c: Composed) -> str:
    m = c.match
    h, a = m.result.home, m.result.away
    if m.status in ("IN_PLAY", "PAUSED", "FINISHED", "AWARDED") and h is not None \
            and a is not None:
        said = f"{m.home.short} {h}, {m.away.short} {a}"
        result = (f'<p class="ui-scoreline-result"><span class="sr-only">{ui.e(said)}</span>'
                  f'<span aria-hidden="true" data-kit-key="{ui.e(m.key)}:home">{h}</span>'
                  f'<span aria-hidden="true" class="ui-scoreline-dash">–</span>'
                  f'<span aria-hidden="true" data-kit-key="{ui.e(m.key)}:away">{a}</span></p>')
        parts = [result, ui.status(m, c.freshness.checked, header=True)]
        ht_home, ht_away = m.half_time.home, m.half_time.away
        if m.status == "FINISHED" and ht_home is not None and ht_away is not None:
            # Only once the match is over: while it is in play the source's half-time field
            # may hold the running result (P-D4).
            parts.append(f'<p class="ui-scoreline-ht">Half-time {ht_home}–{ht_away}</p>')
        return f'<div class="ui-scoreline-centre">{"".join(parts)}</div>'
    if m.status == "TIMED" and m.kickoff_utc:
        clock = ui.time_tag(m.kickoff_utc, "time", cls="ui-scoreline-clock")
        day = ui.time_tag(m.kickoff_utc, "day")
        until = (f'<time class="ui-scoreline-until" datetime="{ui.e(m.kickoff_utc)}" '
                 'data-relative></time>')
        return (f'<div class="ui-scoreline-centre" data-kickoff><p class="ui-scoreline-result">'
                f'<span class="sr-only">Kick-off </span>{clock}</p>'
                f'<p class="ui-scoreline-ht">{day}</p>{until}</div>')
    return (f'<div class="ui-scoreline-centre" data-kickoff>'
            f'<p class="ui-scoreline-result ui-scoreline-vs" aria-hidden="true">v</p>'
            f"{ui.status(m, c.freshness.checked, header=True)}</div>")


def hero(c: Composed) -> str:
    """The result card (PR 6.2's header, ``ui-scoreline``): the element the in-play poll
    replaces (``data-live``), its announce line inside it."""
    m = c.match
    href = c.links.competition(m.competition)
    name = copy.comp_name(m.competition)
    label = copy.eyebrow(m)
    eyebrow = (f'<a href="{ui.e(href)}">{ui.e(name)}</a>{ui.e(label[len(name):])}' if href
               else ui.e(label))
    when = ""
    if m.status not in _TO_COME and m.kickoff_utc:
        when = f'<p class="ui-scoreline-when">{ui.time_tag(m.kickoff_utc, "day-time")}</p>'
    elif m.status not in _TO_COME and c.day is not None:
        when = f'<p class="ui-scoreline-when">{ui.e(copy.fixture_day(c.day))}</p>'
    said = f'<p class="sr-only" data-announce>{ui.e(c.announce)}</p>'
    goals = (_hero_goals(c, "home") + when + _hero_goals(c, "away")
             if m.status not in _TO_COME else when)
    if m.status in _LIVE:
        # Once, under the result, across the card (PR 4.4).
        goals += f'<p class="ui-scoreline-note">{ui.e(copy.DELAY_NOTE)}</p>'
    return (f'<section class="season-hero ui-scoreline" id="mp-head" aria-label="Result" '
            f'data-status="{ui.e(m.status)}" data-match="{ui.e(m.key)}" '
            f'data-home="{ui.e(m.home.key)}" data-away="{ui.e(m.away.key)}"'
            f'{_live_attrs(c, "head")}>'
            f'<p class="season-eyebrow">{eyebrow}</p>{_hero_side(c, "home")}{_hero_centre(c)}'
            f'{_hero_side(c, "away")}{goals}{said}</section>')


# ------------------------------------------------------------------ markup: Summary


def _section(ident: str, title: str, body: str, *, extra: str = "", cls: str = "",
             attrs: str = "") -> str:
    return (f'<section class="mp-section{" " + cls if cls else ""}" id="{ident}" '
            f'aria-labelledby="{ident}-title"{attrs}><div class="season-section-head">'
            f'<h2 id="{ident}-title">{ui.e(title)}</h2>{extra}</div>{body}</section>')


def _timeline_goal(c: Composed, event: GoalEvent) -> str:
    ref: TeamRef = getattr(c.match, event.side)
    person = (PersonRef(key=event.scorer_key, name=event.scorer) if event.scorer_key
              else None)
    href = c.links.player(person, ref) if person is not None and not event.own_goal else None
    who = (f'<a class="ui-timeline-scorer" href="{ui.e(href)}">{ui.e(event.scorer)}</a>'
           if href else f'<span class="ui-timeline-scorer">{ui.e(event.scorer or "—")}</span>')
    marks = ""
    if event.penalty:
        marks += '<span class="ui-timeline-mark" title="Penalty">pen.</span>'
    if event.own_goal:
        marks += '<span class="ui-timeline-mark" title="Own goal">o.g.</span>'
    running = ""
    if event.running is not None and event.running.home is not None:
        running = (f'<span class="ui-timeline-running"><span class="sr-only">Result after the '
                   f'goal: </span>{event.running.home}–{event.running.away}</span>')
    attrs = f' data-side="{event.side}"' + (" data-penalty" if event.penalty else "") + (
        " data-own-goal" if event.own_goal else "")
    return (f'<li class="ui-timeline-goal"{attrs}>'
            f'<span class="ui-timeline-minute">{ui.e(copy.minute(event))}</span>'
            f'<span class="ui-timeline-body">{_BALL}<span class="ui-timeline-who">{who}{marks}'
            f'</span><span class="ui-timeline-club">{ui.club_plate(ref, 24)}'
            f'<span class="ui-timeline-club-name">{ui.e(ref.short)}</span></span></span>'
            f"{running}</li>")


def _break(kind: str, words: str, result: tuple[int | None, int | None] | None) -> str:
    shown = ""
    if result is not None and None not in result:
        shown = f' <span class="ui-timeline-break-result">{result[0]}–{result[1]}</span>'
    return (f'<li class="ui-timeline-break" data-kind="{kind}">'
            f'<span class="ui-timeline-break-label">{ui.e(words)}{shown}</span></li>')


def _first_half(event: GoalEvent) -> bool:
    return event.minute is not None and event.minute <= 45


def goals_section(c: Composed) -> str:
    """The goals timeline (``ui-timeline``, PR 6.2 Summary 1), the element the in-play poll
    of the goals replaces: minute order, a half-time divider with its result, a full-time
    marker, the running result after each goal; or the one line in its place (MP-5)."""
    m = c.match
    attrs = _live_attrs(c, "goals")
    if m.status in _NOT_PLAYED:
        return ""
    if c.goals_line is not None:
        return (f'<div class="mp-section mp-goals mp-goals-none" id="mp-goals"{attrs}>'
                f'<p class="mp-line">{ui.e(c.goals_line)}</p>'
                + "".join(f'<p class="mp-line">{ui.e(line)}</p>' for line in c.count_lines)
                + "</div>")
    if c.events is None:
        return (f'<div class="mp-section mp-goals mp-goals-none" id="mp-goals"{attrs}>'
                f'<p class="mp-line">{ui.e(DEFERRED_LINE)}</p></div>')
    # Only named goals are listed (MP-4); the count line says how many the source names.
    named = [e for e in c.events if e.scorer]
    if not named and not c.count_lines and m.status not in (_LIVE | {"FINISHED"}):
        # Suspended or awarded with no goal named: nothing to list, so no empty heading.
        return ""
    timed = [e for e in named if e.minute is not None]
    untimed = [e for e in named if e.minute is None]
    items = []
    ht_shown = False
    halftime = (m.half_time.home, m.half_time.away)
    ht_known = None not in halftime and m.status == "FINISHED"
    started_second = m.status in ("FINISHED", "AWARDED") or any(
        not _first_half(e) for e in timed)
    for event in timed:
        if not ht_shown and not _first_half(event):
            items.append(_break("half-time", "Half-time", halftime if ht_known else None))
            ht_shown = True
        items.append(_timeline_goal(c, event))
    if not ht_shown and started_second and m.status != "AWARDED":
        items.append(_break("half-time", "Half-time", halftime if ht_known else None))
    items += [_timeline_goal(c, e) for e in untimed]
    if m.status == "FINISHED":
        words = {"EXTRA_TIME": "After extra time", "PENALTY_SHOOTOUT": "On penalties"}.get(
            m.duration or "", "Full time")
        items.append(_break("full-time", words, (m.result.home, m.result.away)))
    elif m.status in _LIVE:
        asof = ui.time_tag(c.freshness.checked)
        items.append(f'<li class="ui-timeline-break" data-kind="live"><span '
                     f'class="ui-timeline-break-label">{ui.STATUS_WORDS[m.status]}'
                     f'{" · as of " + asof if asof else ""}</span></li>')
    lines = "".join(f'<p class="ui-timeline-coverage">{ui.e(line)}</p>'
                    for line in c.count_lines)
    if not c.events and m.status == "FINISHED":
        lines = '<p class="ui-timeline-coverage">No goals in this match.</p>' + lines
    sides = "".join(f'<span class="ui-timeline-side" data-side="{side}">'
                    f'{ui.club_plate(getattr(m, side), 24)}<span>{ui.e(getattr(m, side).short)}'
                    "</span></span>" for side in ("home", "away"))
    timeline = (f'<div class="ui-timeline-sides" aria-hidden="true">{sides}</div>'
                f'<ol class="ui-timeline" aria-label="Goals, by minute">{"".join(items)}</ol>'
                f"{lines}")
    return _section("mp-goals", copy.GOALS, timeline, cls="mp-goals", attrs=attrs)


_SQUAD_GROUPS = (("GK", "Goalkeepers"), ("DF", "Defenders"), ("MF", "Midfielders"),
                 ("FW", "Forwards"), (None, "Position not listed"))


def _appeared_keys(c: Composed) -> set[str] | None:
    """Who appeared, by person key, where the revision history says it (C01)."""
    found = c.appeared
    if found is None or not found.players:
        return None
    return {row.person.key for _, row in found.players if row.state == "appeared"}


def _squad_player(c: Composed, person, goals: int = 0, *, appeared: set[str] | None = None
                  ) -> str:
    club = c.match.home if c.madrid == "home" else c.match.away
    shirt = person.shirt
    mark = (f'<span class="mp-shirt" aria-hidden="true">{shirt}</span>' if shirt is not None
            else '<span class="mp-shirt" data-none aria-hidden="true">—</span>')
    said = f'<span class="sr-only">Number {shirt}, </span>' if shirt is not None else ""
    href = c.links.player(person.ref, club)
    name = (f'<a class="mp-player-name" href="{ui.e(href)}">{ui.e(person.ref.name)}</a>'
            if href else f'<span class="mp-player-name">{ui.e(person.ref.name)}</span>')
    scored = ""
    if goals:
        count = f'<span class="mp-squad-goals-n">{goals}</span>' if goals > 1 else ""
        scored = (f'<span class="mp-squad-goals">{_BALL}{count}<span class="sr-only">, '
                  f'{ui.e(squad_copy.scored(goals))}</span></span>')
    # Who appeared, marked inside the sheet (a Phase V decision, C01): a tick for the eye, the
    # word for a screen reader; the separate "Appeared" list is then not repeated.
    if appeared is not None and person.ref.key in appeared:
        tick = ('<span class="sr-only">, appeared</span>'
                '<span class="ms-tick" aria-hidden="true"></span>')
        return f'<li class="mp-player" data-appeared="true">{mark}{said}{name}{scored}{tick}</li>'
    return f'<li class="mp-player">{mark}{said}{name}{scored}</li>'


def _squad_section(c: Composed) -> str:
    """Real Madrid's matchday squad (PR 6.2 section 2): by position, then shirt number, with
    "Not named (N)" closed under it; or the one line that withholds it (MP-7)."""
    found = c.squad
    if found is None:
        return ""
    if not found.shown:
        # Withheld: no card, one muted line; the check that wasn't met is in About (C01).
        return f'<p class="mp-caption mp-squad-withheld">{ui.e(squad_copy.SQUAD_UNCONFIRMED)}</p>'
    goals = dict(found.goals)
    appeared = _appeared_keys(c)
    groups = []
    for group, label in _SQUAD_GROUPS:
        people = [p for p in found.named
                  if (p.group if p.group in ("GK", "DF", "MF", "FW") else None) == group]
        if not people:
            continue
        items = "".join(_squad_player(c, p, goals.get(p.fd_id, 0), appeared=appeared)
                        for p in people)
        groups.append(f'<div class="mp-squad-group" data-group="{group or "none"}">'
                      f'<h3 class="mp-group-title">{ui.e(label)}'
                      f'<span class="mp-group-count">{len(people)}</span></h3>'
                      f'<ul class="mp-players">{items}</ul></div>')
    rest = ""
    if found.not_named:
        items = "".join(_squad_player(c, p) for p in found.not_named)
        rest = (f'<details class="ui-disclosure mp-not-named"><summary>'
                f'{ui.e(squad_copy.not_named_label(len(found.not_named)))}</summary>'
                f'<div class="ui-disclosure-body"><ul class="mp-players mp-not-named-list">'
                f"{items}</ul></div></details>")
    unjoined = squad_copy.unjoined_line([p.ref.name for p in found.unjoined])
    note = f'<p class="mp-caption">{ui.e(unjoined)}</p>' if unjoined else ""
    if appeared is not None:
        # The ticks' source, said once under the sheet (the separate list is not shown).
        note += (f'<p class="mp-caption mp-squad-ticked"><span class="ms-tick" '
                 f'aria-hidden="true"></span>{_appeared_label(c.appeared)}</p>')
    count = (f'<span class="mp-count">{ui.e(squad_copy.named_count(len(found.named)))}'
             "</span>")
    body = (f'<p class="mp-caption">{ui.e(squad_copy.SQUAD_SUBTITLE)}</p>'
            f'<div class="mp-squad-groups">{"".join(groups)}</div>{rest}{note}'
            f"{ui.order_line(squad_copy.SQUAD_ORDER)}")
    return _section("mp-squad", squad_copy.SQUAD_TITLE, body, extra=count, cls="mp-squad")


def _appeared_label(found) -> str:
    """The appeared list's source label, linked to its revision where it is known."""
    if found.revision_url and found.revised:
        return (f'{ui.e(copy.APPEARED_HEAD)}, revision of <a href="'
                f'{ui.e(found.revision_url)}" rel="noopener nofollow" data-no-prefetch>'
                f"{ui.e(copy.revision_day(found.revised))}</a>)")
    return ui.e(copy.appeared_label(found.revised))


def _appeared_section(c: Composed) -> str:
    found = c.appeared
    if found is None:
        return ""
    if not found.players:
        return _section("mp-appeared", copy.APPEARED,
                        f'<p class="mp-line">{ui.e(found.line or PENDING)}</p>',
                        cls="mp-appeared")
    groups: list[tuple[str, list[tuple[SquadEntry | None, Appearance]]]] = []
    names = dict(_GROUPS)
    for entry, row in found.players:
        group = entry.group if entry is not None and entry.group in names else None
        label = names.get(group or "", "Not in the squad list")
        if not groups or groups[-1][0] != label:
            groups.append((label, []))
        groups[-1][1].append((entry, row))
    blocks = []
    for label, rows in groups:
        items = []
        for entry, row in rows:
            shirt = entry.shirt if entry is not None else None
            mark = (f'<span class="mp-shirt" aria-hidden="true">{shirt}</span>' if shirt
                    is not None else '<span class="mp-shirt" aria-hidden="true">—</span>')
            said = f'<span class="sr-only">Number {shirt}, </span>' if shirt is not None else ""
            href = c.links.player(row.person, c.match.home if c.madrid == "home"
                                  else c.match.away)
            name = (f'<a class="mp-player-name" href="{ui.e(href)}">{ui.e(row.person.name)}</a>'
                    if href else f'<span class="mp-player-name">{ui.e(row.person.name)}</span>')
            items.append(f'<li class="mp-player">{mark}{said}{name}</li>')
        blocks.append(f'<div class="mp-appeared-group"><h3 class="mp-group-title">'
                      f'{ui.e(label)}</h3><ul class="mp-players">{"".join(items)}</ul></div>')
    label_html = _appeared_label(found)
    count = (f'<span class="mp-count">{ui.e(copy.appeared_count(len(found.players)))}</span>')
    body = (f'<p class="mp-caption">{label_html}</p><div class="mp-appeared-groups">'
            f'{"".join(blocks)}</div>{ui.order_line(copy.APPEARED_ORDER)}')
    return _section("mp-appeared", copy.APPEARED, body, extra=count, cls="mp-appeared")


def _facts_section(c: Composed) -> str:
    facts = ui.fact_list(c.facts, label=copy.FACTS)
    if not facts:
        return ""
    return _section("mp-facts", copy.FACTS, facts, cls="mp-facts")


def _forms_block(c: Composed, ident: str) -> str:
    """Both clubs' form strips, oldest first (the rail's card, and Summary before kick-off)."""
    if not c.forms:
        return ""
    rows = []
    for found in c.forms:
        rows.append(f'<li class="mp-form-strip" data-club="{ui.e(found.club.key)}">'
                    f'{ui.club_plate(found.club, 24)}<span class="mp-form-strip-name">'
                    f'{ui.e(found.club.short)}</span>{ui.form_strip(found.form)}</li>')
    return f'<ul class="mp-form-strips" id="{ident}">{"".join(rows)}</ul>'


def summary(c: Composed) -> str:
    """The Summary panel (PR 6.2): in its declared order."""
    parts = []
    if c.match.status in _NOT_PLAYED:
        forms = _forms_block(c, "mp-summary-forms")
        if forms:
            parts.append(_section("mp-summary-form", "Form before kick-off",
                                  forms + f'<p class="mp-caption">{ui.e(copy.STRIP_ORDER)}</p>',
                                  cls="mp-summary-form"))
        if c.match.status in _TO_COME:
            parts.append(f'<p class="mp-line mp-before">{ui.e(copy.BEFORE_KICKOFF)}</p>')
    else:
        parts.append(goals_section(c))
    parts.append(_squad_section(c))
    if c.squad is None or not c.squad.shown or _appeared_keys(c) is None:
        parts.append(_appeared_section(c))
    parts.append(_facts_section(c))
    parts.append(f'<p class="mp-lacks">{ui.e(copy.LACKS)}</p>')
    return "".join(part for part in parts if part)


# ------------------------------------------------------------------ markup: Table


_GAP = "data-gap"


def _window(rows: Sequence[StandingRow], clubs: Sequence[TeamRef], around: int) -> list[int]:
    """The indexes the tab shows: each club's row and ``around`` either side, merged."""
    wanted: set[int] = set()
    for club in clubs:
        at = next((n for n, row in enumerate(rows) if crosswalk.same_club(row.team, club)),
                  None)
        if at is None:
            continue
        wanted |= set(range(max(0, at - around), min(len(rows), at + around + 1)))
    return sorted(wanted) or list(range(min(len(rows), 2 * around + 1)))


def _table(c: Composed, table: Table, name: str, *, around: int, mode: str,
           caption: str) -> str:
    """One table in ``competitions.table_markup``'s vocabulary (the one table component),
    cut to the rows either side of both clubs, with both clubs' rows bold on a filled row
    (``data-highlight``, MP-10: never gold), and a gap marked where the cut skips places."""
    assert c.table is not None
    clubs = (c.match.home, c.match.away)
    shown = _window(table.rows, clubs, around)
    marked = c.table.marked.get(name, {})
    cut = replace(table, rows=tuple(table.rows[n] for n in shown))
    remapped = {at: marked[n] for at, n in enumerate(shown) if n in marked}
    markup = table_markup(cut, links=c.links, marked=remapped, mode=mode, caption=caption,
                          around=len(shown))
    previous = None
    for n in shown:
        row = table.rows[n]
        anchor = f'<tr data-club="{ui.e(row.team.key)}"'
        lit = anchor + " data-highlight"
        mine = any(crosswalk.same_club(row.team, club) for club in clubs)
        if mine and lit not in markup:
            markup = markup.replace(anchor, lit, 1)
        elif not mine and lit in markup:
            markup = markup.replace(lit, anchor, 1)
        if previous is not None and n != previous + 1:
            markup = markup.replace(f'<tr data-club="{ui.e(row.team.key)}"',
                                    f'<tr {_GAP} data-club="{ui.e(row.team.key)}"', 1)
        previous = n
    return markup


def _table_name(c: Composed) -> str:
    return f"{copy.comp_name(c.match.competition)} table"


def table_panel(c: Composed) -> str:
    """The Table tab: the control "Before kick-off · After full time · Now" over the three
    tables (each in the HTML; the control switches them, and each is an address without
    script), the movement line, and the full table one link away."""
    found = c.table
    if found is None:
        return ui.empty(DEFERRED_LINE if c.freshness.partial else
                        "This match’s competition has no table in the sources this site reads.")
    tables = {"before": found.before, "after": found.after, "now": found.now}
    offered = [s for s in copy.SEGMENTS if tables[s] is not None]
    chosen = c.asked.table if c.asked.table in offered else (offered[-1] if offered else None)
    base = f"/matches/{c.match.key}"
    tabs, panels = [], []
    for segment in offered:
        on = segment == chosen
        href = _href(base, Asked(tab="table", table=segment).pairs())
        tabs.append(f'<a class="mp-seg-item" role="tab" id="mp-seg-{segment}" '
                    f'href="{ui.e(href)}" aria-controls="mp-seg-panel-{segment}" '
                    f'aria-selected="{"true" if on else "false"}">'
                    f"{copy.SEGMENT_NAMES[segment]}</a>")
        table = tables[segment]
        assert table is not None
        if segment == "before" and not _counted_any(table):
            body = (f'<p class="mp-line">No {ui.e(copy.comp_name(c.match.competition))} result '
                    "had counted before this match.</p>")
        else:
            body = _table(c, table, segment, around=AROUND, mode="full",
                          caption=f"{_table_name(c)}, {copy.SEGMENT_NAMES[segment].lower()}")
        rule = {"before": copy.BEFORE_RULE, "after": copy.AFTER_RULE,
                "now": copy.NOW_DERIVED if found.now_derived else copy.NOW_SOURCE}[segment]
        note = (f'<p class="mp-caption">{ui.e(rule)}</p>')
        panels.append(f'<div class="mp-seg-panel" role="tabpanel" id="mp-seg-panel-{segment}" '
                      f'aria-labelledby="mp-seg-{segment}" data-loaded'
                      + ("" if on else " hidden") + f">{note}{body}</div>")
    control = (f'<div class="mp-seg" role="tablist" aria-label="Which table" data-kit-tabs>'
               f'{"".join(tabs)}</div>' if len(offered) > 1 else "")
    full = c.links.competition(c.match.competition)
    link = (f'<a href="{ui.e(full)}">{copy.FULL_TABLE}</a>' if full else "")
    moved = f'<p class="mp-movement">{ui.e(found.movement)}</p>' if found.movement else ""
    return _section("mp-table", _table_name(c), control + moved + "".join(panels), extra=link,
                    cls="mp-table")


# ------------------------------------------------------------------ markup: Form


_OUTCOME_WORDS = {"W": "Won", "D": "Drew", "L": "Lost"}


def _form_row(c: Composed, found: ClubForm, result: derive.FormResult) -> str:
    match = result.match
    other = match.away if result.venue == "home" else match.home
    day = derive.day_of(match)
    when = ui.time_tag(match.kickoff_utc, "day") if match.kickoff_utc else (
        ui.e(copy.fixture_day(day)) if day else "")
    venue = "H" if result.venue == "home" else "A"
    venue_said = "at home" if result.venue == "home" else "away"
    chip = (f'<span class="ui-form-chip" data-outcome="{result.outcome}">'
            f'<span aria-hidden="true">{result.outcome}</span><span class="sr-only">'
            f'{_OUTCOME_WORDS[result.outcome]}</span></span>')
    body = (f'{chip}<span class="mp-form-when">{when}</span>'
            f'<span class="mp-form-comp">{ui.e(copy.comp_name(match.competition))}</span>'
            f'<span class="mp-form-opp">{ui.club_plate(other, 24)}<span class="mp-form-name">'
            f'{ui.e(other.short)}</span><span class="mp-form-venue" aria-hidden="true">'
            f'{venue}</span><span class="sr-only"> {venue_said}</span></span>'
            f'<span class="mp-form-result">{result.goals_for}–{result.goals_against}</span>')
    href = c.links.match(match) if match.fd_id is not None or BY_SLUG[
        match.competition].madrid_only else None
    if href:
        return f'<li><a class="mp-form-row" href="{ui.e(href)}">{body}</a></li>'
    return f'<li><span class="mp-form-row">{body}</span></li>'


def form_panel(c: Composed) -> str:
    """The Form tab: each club's last five results before kick-off, newest first, with the
    true count (R8-3) and the competitions it was read in."""
    if not c.forms:
        return ui.empty("No earlier result is in the sources this season.")
    blocks = []
    for n, found in enumerate(c.forms):
        rows = "".join(_form_row(c, found, r) for r in found.form.results)
        listed = (f'<ol class="mp-form-list" aria-label="{ui.e(found.club.short)}, newest '
                  f'first">{rows}</ol>' if rows else "")
        head = (f'<span class="mp-form-head">{ui.club_plate(found.club, 32)}'
                f'{ui.club_name(found.club, c.links, competition=c.match.competition)}</span>')
        strip = ui.form_strip(found.form)
        blocks.append(
            f'<section class="mp-form" aria-labelledby="mp-form-{n}-title" '
            f'data-club="{ui.e(found.club.key)}"><div class="mp-form-top">'
            f'<h2 id="mp-form-{n}-title">{head}</h2>{strip}</div>'
            f'<p class="mp-caption">{ui.e(found.caption)}</p>{listed}'
            f'<p class="mp-from">{ui.e(copy.form_from(found.searched))}</p></section>')
    return (f'<div class="mp-forms">{"".join(blocks)}</div>'
            f"{ui.order_line(copy.FORM_ORDER)}")


# ------------------------------------------------------------------ markup: Head-to-head


def h2h_panel(c: Composed) -> str:
    """The Head-to-head tab (``ui-h2h``): the three-part bar with each count in words, the
    meetings newest first, and the span line, which is always printed (MP-9)."""
    found = c.h2h
    if found is None:
        return ui.empty(c.h2h_line or DEFERRED_LINE)
    home, away = c.match.home, c.match.away
    # X-05(b) (real-04): a season not read yet is named under the span line, and the count
    # is "in the seasons read" until every season is.
    unread = "".join(f'<p class="ui-h2h-unread">{ui.e(line)}</p>'
                     for line in c.h2h_unread)
    if found.meetings == 0:
        body = (f'<p class="mp-line">{ui.e(found.empty or "")}</p>'
                f'<p class="ui-h2h-span">{ui.e(found.span)}</p>{unread}')
        return _section("mp-h2h", copy.H2H, body, cls="ui-h2h")
    parts = (("home", found.wins, copy.h2h_side(home.short)),
             ("draw", found.draws, "Draws"),
             ("away", found.losses, copy.h2h_side(away.short)))
    said = ", ".join(f"{label} {n}" for _, n, label in parts)
    # The bar is drawn in the meetings' own units (an SVG stretched to the column), so each
    # part's length is its count: no style is written into the page.
    shown = [(side, n) for side, n, _ in parts if n]
    gap = found.meetings * 0.012
    rects, x = [], 0.0
    for at, (side, n) in enumerate(shown):
        width = n - (gap if at < len(shown) - 1 else 0)
        rects.append(f'<rect class="ui-h2h-part" data-side="{side}" x="{x:.3f}" y="0" '
                     f'width="{width:.3f}" height="1"/>')
        x += n
    bar = "".join(rects)
    counts = "".join(f'<div class="ui-h2h-count" data-side="{side}"><dt>{ui.e(label)}</dt>'
                     f"<dd>{n}</dd></div>" for side, n, label in parts)
    meetings = []
    for match in found.matches:
        day = derive.day_of(match)
        when = ui.e(copy.fixture_day(day)) if day else ""
        result = (f'<span class="ui-h2h-result"><span class="ui-h2h-club" data-side="home">'
                  f'{ui.club_plate(match.home, 24)}<span>{ui.e(match.home.short)}</span></span>'
                  f'<span class="ui-h2h-goals">{match.result.home}–{match.result.away}</span>'
                  f'<span class="ui-h2h-club" data-side="away"><span>{ui.e(match.away.short)}'
                  f"</span>{ui.club_plate(match.away, 24)}</span></span>")
        body = (f'<span class="ui-h2h-when">{when}</span><span class="ui-h2h-comp">'
                f'{ui.e(copy.comp_name(match.competition))}</span>{result}')
        href = c.links.match(match) if match.fd_id is not None else None
        meetings.append(f'<li><a class="ui-h2h-meeting" href="{ui.e(href)}">{body}</a></li>'
                        if href else f'<li><span class="ui-h2h-meeting">{body}</span></li>')
    summary_line = copy.h2h_summary(found.meetings, home.short, away.short, found.wins,
                                    found.draws, found.losses, read=not c.h2h_unread)
    body = (f'<div class="ui-h2h-board"><svg class="ui-h2h-bar" viewBox="0 0 '
            f'{found.meetings} 1" preserveAspectRatio="none" role="img" '
            f'aria-label="{ui.e(said)}" focusable="false">{bar}</svg>'
            f'<dl class="ui-h2h-counts">{counts}</dl></div>'
            f'<p class="ui-h2h-summary">{ui.e(summary_line)}</p>'
            f'<ol class="ui-h2h-list" aria-label="Meetings, newest first">{"".join(meetings)}'
            f'</ol><p class="ui-h2h-span">{ui.e(found.span)}</p>{unread}'
            f"{ui.order_line(copy.H2H_ORDER)}")
    return _section("mp-h2h", copy.H2H, body, cls="ui-h2h")


# ------------------------------------------------------------------ tabs and the rail


def _tabs_of(c: Composed) -> tuple[str, ...]:
    return tuple(t for t in TABS if t != "table" or c.table_tab)


def panel(c: Composed, tab: str) -> str:
    """One tab's panel (the HTML a tab's fragment answers)."""
    return {"summary": summary, "table": table_panel, "form": form_panel,
            "h2h": h2h_panel}[tab](c)


def _panel_url(c: Composed, tab: str) -> str:
    pairs = Asked(tab=tab).pairs() if tab != "summary" else [("tab", "summary")]
    return _href(f"/api/season/matches/{c.match.key}/panel", pairs)


def tabs(c: Composed) -> str:
    """The tab list and the panels: the asked one in the HTML, the others on first opening
    (``Kit.tabs``), each tab an ordinary address without script (G-12)."""
    shown = _tabs_of(c)
    base = f"/matches/{c.match.key}"
    items, panels = [], []
    for tab in shown:
        on = tab == c.asked.tab
        href = _href(base, (c.asked if on else Asked(tab=tab)).pairs())
        items.append(f'<a class="ui-tab" role="tab" id="mp-tab-{tab}" href="{ui.e(href)}" '
                     f'aria-controls="mp-panel-{tab}" aria-selected="{"true" if on else "false"}"'
                     f' data-panel="{ui.e(_panel_url(c, tab))}">{copy.TAB_NAMES[tab]}</a>')
        panels.append(f'<div class="ui-tabpanel mp-panel" role="tabpanel" id="mp-panel-{tab}" '
                      f'aria-labelledby="mp-tab-{tab}"'
                      + (f" data-loaded>{panel(c, tab)}" if on else " hidden>") + "</div>")
    return (f'<div class="ui-tablist mp-tabs" role="tablist" aria-label="Match" data-kit-tabs>'
            f'{"".join(items)}</div>{"".join(panels)}')


def rail(c: Composed) -> str:
    """From 1100 px: the table around both clubs, and both clubs' form before kick-off."""
    parts = []
    found = c.table
    if found is not None:
        table = found.after or found.now
        name = "after" if found.after is not None else "now"
        if table is not None and _counted_any(table):
            full = c.links.competition(c.match.competition)
            link = f'<a href="{ui.e(full)}">{copy.FULL_TABLE}</a>' if full else ""
            title = (f"{copy.comp_name(c.match.competition)} · "
                     f"{copy.SEGMENT_NAMES[name].lower()}")
            snippet = _table(c, table, name, around=RAIL_AROUND, mode="snippet",
                             caption=f"{_table_name(c)}, {copy.SEGMENT_NAMES[name].lower()}")
            parts.append(f'<section class="season-card mp-rail-table" '
                         f'aria-labelledby="mp-rail-table-title"><div class="season-card-head">'
                         f'<h2 id="mp-rail-table-title">{ui.e(title)}</h2>{link}</div>'
                         f"{snippet}</section>")
    if c.forms and c.match.status not in _NOT_PLAYED:
        parts.append(f'<section class="season-card mp-rail-form" '
                     f'aria-labelledby="mp-rail-form-title"><div class="season-card-head">'
                     f'<h2 id="mp-rail-form-title">Form before kick-off</h2></div>'
                     f'<div class="season-card-body">{_forms_block(c, "mp-rail-forms")}</div>'
                     "</section>")
    return "".join(parts)


def _actions(c: Composed) -> str:
    """The page's actions: the builder's way in first (X-03; on a match to come the one
    primary action, PR 5.1), then Follow and Copy link."""
    follow = ui.follow_button("match", c.match.key, copy.title(c.match))
    builder = ""
    if c.builder is not None:
        label, href, primary = c.builder
        cls = "ui-btn ui-btn-primary mp-builder" if primary else "ui-btn mp-builder"
        builder = f'<a class="{cls}" href="{ui.e(href)}">{_PITCH_ICON}{ui.e(label)}</a>'
    return (f"{builder}{follow}<button type=\"button\" class=\"ui-btn page-copy\" "
            f"data-kit-copy>{_COPY_ICON}Copy link</button>")


def slots(c: Composed) -> dict[str, str]:
    """The template's slots (P0-B R3), in its order."""
    delay = c.match.status in _LIVE or c.state in ("match_recent", "match_soon")
    return {
        "scope": "",
        "title": ui.e(copy.title(c.match)),
        "answer": ui.e(c.answer.sentence),
        "actions": _actions(c),
        "controls": "",
        "primary": hero(c),
        "tabs": tabs(c),
        "rail": rail(c),
        "freshness": ui.freshness_line(c.freshness, delay=delay),
        "about": ui.about(c.about),
    }


# ------------------------------------------------------------------ JSON


def _table_json(table: Table | None) -> dict | None:
    return to_json(table) if table is not None else None


def payload(c: Composed) -> dict:
    """The view as JSON: what the page shows, and nothing more (B16)."""
    tables = None
    if c.table is not None:
        tables = {"before": _table_json(c.table.before), "after": _table_json(c.table.after),
                  "now": _table_json(c.table.now), "now_worked_out": c.table.now_derived,
                  "movement": c.table.movement or None,
                  "rules": {"before": copy.BEFORE_RULE, "after": copy.AFTER_RULE}}
    appeared = None
    if c.appeared is not None:
        appeared = {
            "label": copy.appeared_label(c.appeared.revised),
            "line": c.appeared.line,
            "order": copy.APPEARED_ORDER,
            "revised": c.appeared.revised,
            "players": [{"person": to_json(row.person), "shirt": entry.shirt if entry else None,
                         "group": entry.group if entry else None}
                        for entry, row in c.appeared.players],
        }
    squad = None
    if c.squad is not None:
        found = c.squad

        def person(p) -> dict:
            return {"person": to_json(p.ref), "shirt": p.shirt, "group": p.group}

        squad = {
            "shown": found.shown,
            "title": squad_copy.SQUAD_TITLE,
            "line": found.line,
            "subtitle": squad_copy.SQUAD_SUBTITLE if found.shown else None,
            "order": squad_copy.SQUAD_ORDER if found.shown else None,
            "named": [person(p) for p in found.named],
            "not_named": [person(p) for p in found.not_named],
            "unjoined": [to_json(p.ref) for p in found.unjoined],
            "goals": [{"player": fd_id, "goals": n} for fd_id, n in found.goals],
            "checks": [{"check": n, "held": ok, "rule": squad_copy.CHECKS[n]}
                       for n, ok in found.checks],
        }
    forms = [{"club": to_json(f.club), "caption": f.caption, "count": f.form.count,
              "asked": f.form.asked, "before": f.form.before, "outcomes": list(f.form.outcomes),
              "from": list(f.searched),
              "results": [{"match": r.match.key, "competition": r.match.competition,
                           "venue": r.venue, "outcome": r.outcome, "goals_for": r.goals_for,
                           "goals_against": r.goals_against} for r in f.form.results]}
             for f in c.forms]
    return {
        "match": to_json(c.match),
        "title": copy.title(c.match),
        "eyebrow": copy.eyebrow(c.match),
        "tab": c.asked.tab,
        "answer": c.answer.sentence,
        "answer_fields": c.answer.fields,
        "goals": {"events": to_json(c.events or []), "order": copy.TIMELINE_ORDER,
                  "coverage": to_json(list(c.coverage)), "line": c.goals_line,
                  "lines": list(c.count_lines)},
        "appeared": appeared,
        "matchday_squad": squad,
        "facts": c.facts_json,
        "tables": tables,
        "form": {"order": copy.FORM_ORDER, "clubs": forms},
        "h2h": to_json(c.h2h) if c.h2h is not None else None,
        "h2h_unread": list(c.h2h_unread),
        "lacks": copy.LACKS,
        "builder": ({"label": c.builder[0], "href": c.builder[1]} if c.builder is not None
                    else None),
        "live": c.live,
        "as_of": c.asof,
        "freshness": to_json(c.freshness),
        "credits": list(c.credits),
    }


# ------------------------------------------------------------------ the routes


def _sources(credits: Sequence[str]) -> list[str]:
    return [c for c in credits if c in site_nav.SOURCES]


def _source_name(context: Season) -> str:
    return ("football-data.org" if context.catalog.football is not None
            else "The free feeds")


def _unavailable(request: Request, context: Season) -> Response:
    source = _source_name(context)
    line = ui.UNAVAILABLE.format(source=source)
    page = site_nav.page(request, PAGE, slots={
        "scope": "", "title": "Match", "answer": ui.e(line), "actions": "", "controls": "",
        "primary": ui.unavailable(source), "tabs": "", "rail": "", "freshness": "",
        "about": ""}, description=line, sources=[])
    return http.html(page, "degraded", status=503, private=context.private)


async def _first(context: Season, key: str, *, api: bool) -> View[Match]:
    """The match ``key`` names; the designed 404 where no source lists it."""
    try:
        return await context.catalog.match(key)
    except (Unknown, NoSeason) as exc:
        raise http.Missing("match", api=api, private=context.private) from exc


def _seen(value: str | None) -> tuple[int, int] | None:
    parts = (value or "").split("-")
    if len(parts) == 2 and all(p.isdigit() and len(p) <= 2 for p in parts):
        return int(parts[0]), int(parts[1])
    return None


async def _view(context: Season, key: str, params: Mapping[str, str] | object, *, api: bool,
                light: bool = False, seen: tuple[int, int] | None = None,
                builder: BuilderLinks = NO_BUILDER) -> tuple[Composed, View[Match]]:
    """The composed view of match ``key`` for the query ``params``: the page's reads under
    its cap, then the head-to-head under a cap of its own (PLAN 3.6: 2, and 1 more)."""
    catalog = context.catalog
    with RequestBudget(CAP):
        first = await _first(context, key, api=api)
        asked = parse_query(params, table=has_table(first.value))
        reads = await read(catalog, first, light=light)
    if asked.tab == "h2h" and not light:
        with RequestBudget(H2H_CAP):
            await read_h2h(catalog, reads)
    return compose(reads, asked, now=_now(catalog), links=context.links, seen=seen,
                   builder=builder), first


@router.get("/matches/{key}", response_class=HTMLResponse)
async def match_page(request: Request, key: str) -> Response:
    """The Match page."""
    context = season(request)
    spelled = canon.spelling(key)
    if spelled is not None:
        return canon.permanent(f"/matches/{spelled}", list(request.query_params.multi_items()),
                               private=context.private)
    try:
        composed, first = await _view(context, key, request.query_params, api=False,
                                      builder=builder_links(request.app))
    except FeedError:
        return _unavailable(request, context)
    match = first.value
    if legacy(key) is not None:
        target = canon.legacy_target(key, match)
        if target is not None:
            return canon.permanent(f"/matches/{target}", composed.asked.pairs(),
                                   private=context.private)
        address = key
    else:
        moved = canon.settle(request, "/matches/", key, match.key, private=context.private)
        if moved is not None:
            return moved
        address = match.key
    wanted = composed.asked.pairs()
    if list(request.query_params.multi_items()) != wanted:
        return canon.permanent(f"/matches/{address}", wanted, private=context.private)
    page = site_nav.page(request, PAGE, slots=slots(composed), name=copy.title(match),
                         description=composed.answer.sentence,
                         sources=_sources(composed.credits),
                         canonical=_href(f"/matches/{address}", wanted))
    return http.html(page, composed.state, private=context.private)


@router.get("/api/season/matches/{key}")
async def match_json(request: Request, key: str) -> JSONResponse:
    """The Match view as JSON (B16: page-shaped)."""
    context = season(request)
    try:
        composed, _ = await _view(context, key, request.query_params, api=True,
                                  builder=builder_links(request.app))
    except FeedError:
        return http.json({"detail": ui.UNAVAILABLE.format(source=_source_name(context))},
                         "degraded", status=503, private=context.private)
    return http.json(payload(composed), composed.state, private=context.private)


@router.get("/api/season/matches/{key}/panel", response_class=HTMLResponse)
async def match_panel(request: Request, key: str) -> Response:
    """One tab's panel, for ``Kit.tabs`` (``tab``: summary, table, form, h2h)."""
    context = season(request)
    try:
        composed, _ = await _view(context, key, request.query_params, api=True)
    except FeedError:
        return http.html(ui.unavailable(_source_name(context)), "degraded", api=True,
                         status=503, private=context.private)
    tab = composed.asked.tab
    note = (f'<p class="page-freshness" data-partial>{ui.e(DEFERRED_LINE)}</p>'
            if composed.freshness.partial else "")
    return http.html(panel(composed, tab) + note, composed.state, api=True,
                     private=context.private)


@router.get("/api/season/matches/{key}/live", response_class=HTMLResponse)
async def match_live(request: Request, key: str) -> Response:
    """The in-play fragments (``part``: ``head``, the result card; ``goals``, the timeline):
    the element the page marked live, again; without ``data-live`` once the match is not in
    play, so the poll ends."""
    context = season(request)
    part = (request.query_params.get("part") or "head").strip().casefold()
    try:
        composed, _ = await _view(context, key, {}, api=True, light=True,
                                  seen=_seen(request.query_params.get("seen")))
    except FeedError:
        return http.html(ui.unavailable(_source_name(context)), "degraded", api=True,
                         status=503, private=context.private)
    body = goals_section(composed) if part == "goals" else hero(composed)
    if not body:
        body = '<div class="mp-section mp-goals" id="mp-goals"></div>'
    return http.html(body, "live_fragment", api=True, private=context.private)
