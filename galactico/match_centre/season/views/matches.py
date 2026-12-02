"""The Matches page (``/``, ``/match-centre``), its JSON, its Following panel and its in-play
fragment (PR 6.1), built in wave P1-A.

**What the page shows**, top to bottom (PR 6.1's sections, in that order):

1. the date strip: three days before the shown day to seven after, each a link (``?day=``),
   today marked "Today", a day Real Madrid play marked with a dot, Previous and Next, and
   "Go to a date" bounded by the season;
2. the filter strip: All, Following, "In play (n)" while any listed match is in play, then one
   tab per competition with matches that day, in the fixed order (each an address: ``?filter=``,
   ``?comp=``);
3. "In play now", while any listed match is in play or paused: a strip of cards;
4. Following: the day's matches of the clubs and matches followed. The HTML holds the default
   list, Real Madrid (PR 3.5); a reader's own list is applied in the browser, which asks
   ``/api/season/day/panel`` for it (ids only, a cacheable GET);
5. one group per competition with matches that day, in the fixed order;
6. the order line (R1), under the list;
7. the freshness line and "About these numbers", closed.

From 1100 px a rail beside the list holds Real Madrid's next match (or their match in play)
and La Liga's table around Real Madrid.

**One composer** (``compose``) feeds the page, the JSON (``/api/season/day``) and the
fragments, so the sentence, the numbers and the order are one object (M-02). The answer is
always about Real Madrid, whatever a reader follows (PR 6.1).

**Reads and budget** (PLAN 3.6: one football-data.org request cold, for any day). The view
opens a ``RequestBudget`` of one and reads, in this order: the day (``Catalog.day``, the one
resource B3 names), then Real Madrid's competitions' season matches (their schedule: the dot,
the answer's next and last match, the empty day's next day), then La Liga's table (the rail).
A resource the budget cannot reach is read where held and otherwise left out, and the page
says so (the partial line, the degraded lifetime); every view after fills one more, so a page
with nothing warm is whole within a few views, and a warm one makes no request. The warm run
(``warm.py``) keeps all of them warm.

**Polling** (G-11). The list is marked ``data-live`` while any listed match is in play or
paused, with its fragment's address (``data-poll-from``); the page script adds the reader's
own follow list to it and has the kit ask ``/api/season/day/live`` every 60 s while the page
is visible (``Kit.poll``), which stops once the server no longer marks the list live. That
address carries the results the page showed (``seen``), so the fragment can name a changed
result once, politely (``data-announce``):
"Goal reported: …" where the goal feed names the scorer, else "Result now …" (PLAN 1.3).

**Old addresses** (MH-14, B9). ``/?day=`` and ``/match-centre?filter=saved`` open this page
(the latter on the Following filter, by a 308 to the canonical query). ``/?match=<board id>``
goes to the match page (308) once the app serves it and the crosswalk has joined the board id
to a football-data.org match; otherwise the old board opens, which reads its query itself.
Where the private feed is mounted, ``?source=api_football`` serves the old board unchanged;
the hosted app never does.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import Response

from .... import site_nav
from ...feed import FeedError
from ...openfootball import NoSeason
from .. import canon, crosswalk, derive, http
from .. import markup as ui
from ..budget import DEFERRED_LINE, RequestBudget
from ..catalog import Catalog, Unknown
from ..competitions import BY_SLUG
from ..keys import KEY, MADRID_FD_ID, MADRID_KEY, legacy
from ..keys import fold as _fold
from ..model import Freshness, GoalEvent, Match, Table, TeamRef, View, to_json
from . import Season, season
from . import matches_copy as copy
from .match import NO_BUILDER, BuilderLinks, builder_action, builder_links

__all__ = [
    "router", "PAGE", "PATHS", "CAP", "BEFORE", "AFTER", "POLL_MS", "FILTERS", "Asked",
    "Reads", "Composed", "parse_query", "read", "compose", "board", "page", "front",
    "payload",
]

router = APIRouter()

PAGE = "matches"
"""The page's ``site_nav.PAGES`` entry (``season/matches.html``, at ``/match-centre`` and ``/``).
The old board is the "board" entry."""
PATHS = ("/", "/match-centre")
CAP = 1
"""PLAN 3.6: football-data.org requests a cold Matches view may make, whatever the day."""
BEFORE, AFTER = 3, 7
"""The date strip: days before and after the shown day (PR 6.1)."""
POLL_MS = 60_000
FILTERS = ("following", "in-play")
FILTER_ALIASES = {"saved": "following", "followed": "following", "live": "in-play",
                  "in_play": "in-play", "inplay": "in-play"}
"""Old and loose spellings of a filter, each sent to its one spelling by a 308."""
FOLD_AFTER = 4
"""On a phone, competition groups after the fourth start closed (PR 6.1, item 5)."""
MADRID_SEASONS = ("la-liga", "champions-league", "copa-del-rey", "supercopa")
"""Real Madrid's competitions, whose season rows give their schedule: football-data.org (or
the free feeds) for the first two, Wikipedia's season article for the cups."""
DEFAULT_TEAMS = (MADRID_FD_ID,)
"""The follow list of a reader who has chosen none (PR 3.5): Real Madrid."""
_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_PLAYED = frozenset({"FINISHED", "AWARDED"})
_GONE = frozenset({"POSTPONED", "CANCELLED", "SUSPENDED"})
_SEEN = re.compile(r"^(?P<key>[A-Za-z0-9._-]{1,120})~(?P<home>\d{1,2})-(?P<away>\d{1,2})$")


# ------------------------------------------------------------------ the query


@dataclass(frozen=True)
class Asked:
    """What a Matches address asks for, in its one spelling. ``teams`` and ``matches`` are a
    reader's own follow list (the panel and the fragment only; ``None``: the default)."""

    day: date
    comp: str | None = None
    filter: str | None = None
    teams: tuple[int, ...] | None = None
    matches: tuple[str, ...] = ()
    seen: tuple[tuple[str, int, int], ...] = ()

    def pairs(self, today: date) -> list[tuple[str, str]]:
        """The page's canonical query: ``day`` (left out for today), then ``comp`` or
        ``filter``."""
        found = [] if self.day == today else [("day", self.day.isoformat())]
        if self.filter:
            found.append(("filter", self.filter))
        elif self.comp:
            found.append(("comp", self.comp))
        return found

    def follows(self) -> tuple[tuple[int, ...], tuple[str, ...]]:
        return (DEFAULT_TEAMS if self.teams is None else self.teams), self.matches

    @property
    def custom(self) -> bool:
        return self.teams is not None and (self.teams != DEFAULT_TEAMS or bool(self.matches))


def _ids(values: Iterable[str]) -> tuple[int, ...]:
    found: dict[int, None] = {}
    for value in values:
        for item in str(value).split(","):
            item = item.strip()
            if item.isdigit() and 0 < len(item) <= 10:
                found.setdefault(int(item), None)
    return tuple(sorted(found))[:canon.ID_LIMIT]


def _keys(values: Iterable[str]) -> tuple[str, ...]:
    found: dict[str, None] = {}
    for value in values:
        for item in str(value).split(","):
            item = item.strip()
            if item and (KEY.fullmatch(item) or legacy(item)):
                found.setdefault(item, None)
    return tuple(sorted(found))[:canon.ID_LIMIT]


def _seen(values: Iterable[str]) -> tuple[tuple[str, int, int], ...]:
    found = []
    for value in values:
        for item in str(value).split(","):
            hit = _SEEN.fullmatch(item.strip())
            if hit:
                found.append((hit["key"], int(hit["home"]), int(hit["away"])))
    return tuple(found[:60])


def parse_query(params: Mapping[str, str] | object, today: date, *,
                lists: bool = False) -> Asked:
    """The address's ``Asked`` in its one spelling: a day that is not a calendar day is today;
    a competition the site does not cover, or a filter it does not know, is dropped; an old
    filter spelling becomes its new one; ``lists`` reads a reader's follow list and the seen
    results (the panel and the fragment)."""
    def get(name: str) -> str:
        getter = getattr(params, "get", None)
        value = getter(name) if getter else None
        return str(value or "").strip()

    def every(name: str) -> list[str]:
        getter = getattr(params, "getlist", None)
        if getter is not None:
            return [str(v) for v in getter(name)]
        value = get(name)
        return [value] if value else []

    try:
        day = date.fromisoformat(get("day")) if get("day") else today
    except ValueError:
        day = today
    wanted = get("filter").casefold()
    wanted = FILTER_ALIASES.get(wanted, wanted)
    chosen = wanted if wanted in FILTERS else None
    comp = get("comp").casefold()
    comp = comp if comp in BY_SLUG else None
    if not lists:
        return Asked(day=day, comp=None if chosen else comp, filter=chosen)
    teams = _ids(every("teams")) if every("teams") else None
    return Asked(day=day, comp=None if chosen else comp, filter=chosen, teams=teams,
                 matches=_keys(every("matches")), seen=_seen(every("seen")))


# ------------------------------------------------------------------ reading


@dataclass
class Reads:
    """What one view read, under its budget."""

    day: View[list[Match]]
    seasons: list[View[list[Match]]] = field(default_factory=list)
    table: View[Table] | None = None
    events: list[GoalEvent] | None = None
    partial: bool = False
    whole: bool = True
    """Whether Real Madrid's schedule was read whole: every one of their competitions this app
    carries, none deferred. Only then does the page name their next or last match as such (R8:
    a schedule read in part would name the wrong one)."""
    read: list[str] = field(default_factory=list)
    """Real Madrid's competitions whose season was read (one view each in ``seasons``)."""
    unread: list[str] = field(default_factory=list)
    """Real Madrid's competitions whose season could not be read (a ``FeedError``)."""

    @property
    def scope(self) -> tuple[str, ...] | None:
        """V4-04: where the schedule is not whole only because the Madrid-only cups are unread
        (Wikipedia refusing, while every league season read is whole), the competitions the
        next match is named from (La Liga, the Champions League); else ``None``."""
        if self.whole or not self.unread:
            return None
        if any(not BY_SLUG[slug].madrid_only for slug in self.unread):
            return None
        if any(view.freshness.partial for view in self.seasons):
            return None
        return tuple(slug for slug in self.read if not BY_SLUG[slug].madrid_only) or None


def _now(catalog: Catalog) -> datetime:
    # The catalogue's clock, so the page's "today" is the day its rows were read for (the
    # stub app and the tests fix it).
    return catalog.now()


def madrid_day(match: Match) -> date | None:
    """A match's Europe/Madrid calendar day (the day it is listed under, D2)."""
    return derive.day_of(match)


def _is_madrid(team: TeamRef) -> bool:
    return crosswalk.is_madrid(team)


def _plays_madrid(match: Match) -> bool:
    return _is_madrid(match.home) or _is_madrid(match.away)


async def read(catalog: Catalog, day: date) -> Reads:
    """The view's reads, in its order, under one request (PLAN 3.6): the day, Real Madrid's
    competitions' seasons, La Liga's table, and the goals of Real Madrid's finished match of
    the day (no football-data.org request: its day is the one just read)."""
    with RequestBudget(CAP):
        found = Reads(day=await catalog.day(day))
        found.partial = found.day.freshness.partial
        for slug in MADRID_SEASONS:
            try:
                view = await catalog.season_matches(slug)
            except Unknown:
                # A competition this app does not carry (a gate, or no key and no free feed).
                continue
            except FeedError:
                # Wikipedia down for the cups: the schedule is not whole; the day's own rows
                # still hold any match of the day, and La Liga's and the Champions League's
                # seasons still name their next match (``Reads.scope``, V4-04).
                found.whole = False
                found.unread.append(slug)
                continue
            found.seasons.append(view)
            found.read.append(slug)
            found.partial = found.partial or view.freshness.partial
            found.whole = found.whole and not view.freshness.partial
        try:
            found.table = await catalog.table("la-liga")
            found.partial = found.partial or found.table.freshness.partial
        except FeedError:
            found.table = None
        mine = [m for m in found.day.value if _plays_madrid(m) and m.status in _PLAYED]
        if mine:
            try:
                goals = await catalog.goals(mine[0].key)
                found.events = list(goals.value)
            except FeedError:
                found.events = None
    return found


# ------------------------------------------------------------------ composing


@dataclass(frozen=True)
class Group:
    slug: str
    name: str
    round: str | None
    matches: tuple[Match, ...]
    note: str | None


@dataclass(frozen=True)
class Tile:
    """One day of the date strip."""

    day: date
    today: bool
    madrid: bool
    current: bool
    href: str


@dataclass(frozen=True)
class Tab:
    label: str
    href: str
    current: bool
    kind: str
    count: int | None = None


@dataclass
class Composed:
    """One view of the Matches page: everything the page, the JSON and the fragments show."""

    asked: Asked
    today: date
    now: datetime
    path: str
    answer: copy.Answer
    rows: list[Match]
    groups: list[Group]
    in_play: list[Match]
    following: list[Match]
    following_empty: str | None
    tiles: list[Tile]
    tabs: list[Tab]
    rail_match: Match | None
    rail_live: bool
    table: Table | None
    freshness: Freshness
    credits: tuple[str, ...]
    state: str
    live: bool
    asof: str | None
    about: list[str]
    empty: tuple[str, str | None, str | None] | None
    links: ui.Links
    announce: str = ""
    season_first: date | None = None
    season_last: date | None = None
    following_next: tuple[tuple[str, str, str], ...] = ()
    """Where none of the followed clubs plays on the day: each one's next match held, as
    (line, address, action) (task 5, V1-B1-05)."""


def _row_order(match: Match) -> tuple:
    """Within a group: by kick-off time, then home club (MH-4)."""
    day = madrid_day(match)
    return (match.kickoff_utc or (day.isoformat() if day else "") + "T99", match.home.name,
            match.key)


def _comp_order(match: Match) -> tuple:
    config = BY_SLUG.get(match.competition)
    return (config.order if config else 99, *_row_order(match))


def _href(path: str, pairs: Sequence[tuple[str, str]]) -> str:
    return path + (f"?{urlencode(list(pairs))}" if pairs else "")


def _season_bounds(today: date) -> tuple[date, date]:
    start = date(today.year if today.month >= 7 else today.year - 1, 7, 1)
    return start, date(start.year + 1, 6, 30)


def _checked(rows: Sequence[Match], fallback: str) -> str:
    """When the day's rows were read: the newest stamp of their own sources (the today
    resource's snapshot, for football-data.org's rows), else the view's."""
    stamps = [ref.checked for m in rows for ref in m.sources
              if ref.provider == "football_data_org" and ref.checked]
    if not stamps:
        stamps = [ref.checked for m in rows if m.status in _LIVE for ref in m.sources
                  if ref.checked]
    return max(stamps) if stamps else fallback


def _merge(rows: Iterable[Match], over: Iterable[Match]) -> list[Match]:
    """``rows`` with each match ``over`` also holds (by key) taken from ``over``, which was
    read no earlier (the day's rows over the season's)."""
    newer = {m.key: m for m in over}
    merged = {m.key: newer.get(m.key, m) for m in rows}
    for key, match in newer.items():
        merged.setdefault(key, match)
    return list(merged.values())


def _followed(match: Match, teams: Sequence[int], keys: Sequence[str]) -> bool:
    if match.key in keys or any(k in keys for k in match.legacy_keys):
        return True
    for side in (match.home, match.away):
        if side.fd_id is not None and side.fd_id in teams:
            return True
        if MADRID_FD_ID in teams and _is_madrid(side):
            return True
    return False


def _announce(rows: Sequence[Match], seen: Sequence[tuple[str, int, int]],
              events: Mapping[str, Sequence[GoalEvent]]) -> str:
    """The polite line for results that changed since the page showed them (``seen``)."""
    before = {key: (h, a) for key, h, a in seen}
    lines = []
    for match in rows:
        if match.key not in before or match.status not in (_LIVE | _PLAYED):
            continue
        now = (match.result.home, match.result.away)
        if None in now or now == before[match.key]:
            continue
        named = [e for e in events.get(match.key, ()) if e.scorer]
        total = (match.result.home or 0) + (match.result.away or 0)
        if named and len(events.get(match.key, ())) == total:
            last = named[-1]
            club = (match.home if last.side == "home" else match.away).short
            lines.append(copy.announce_goal(match, last.scorer, club))
        else:
            lines.append(copy.announce_result(match))
    return " ".join(lines)


def _next_day(rows: Iterable[Match], day: date) -> date | None:
    later = [d for m in rows if (d := madrid_day(m)) is not None and d > day
             and m.status not in _GONE]
    return min(later) if later else None


def compose(reads: Reads, asked: Asked, *, now: datetime, links: ui.Links,
            path: str = "/",
            events_by_match: Mapping[str, Sequence[GoalEvent]] | None = None) -> Composed:
    """The view: its answer, its groups in their declared orders, the strip, the tabs, the
    rail and its lines (``Reads`` -> ``Composed``)."""
    today = derive.cutoff(now)
    day = asked.day
    rows = [m for m in reads.day.value if m.competition in BY_SLUG and madrid_day(m) == day]
    season_rows = [m for view in reads.seasons for m in view.value]
    schedule = sorted((m for m in _merge(season_rows, reads.day.value) if _plays_madrid(m)),
                      key=_row_order)
    checked = _checked(rows, reads.day.freshness.checked)
    asof = ui.madrid_clock(checked)

    # The answer, about Real Madrid (PR 6.1): their match of the day, else next and last.
    on_day = next((m for m in sorted(rows, key=_row_order) if _plays_madrid(m)), None)
    if on_day is None:
        on_day = next((m for m in schedule if madrid_day(m) == day and m.status not in _GONE),
                      None)
    # V4-04: with only the Madrid-only cups unread (Wikipedia refusing), the next match is
    # named from the competitions read, in words that say so; the last result is not (a cup
    # tie could be it).
    scope = reads.scope
    named = [m for m in schedule if reads.whole or (scope and m.competition in scope)]
    upcoming = [m for m in named if (d := madrid_day(m)) is not None and d > day
                and m.status not in _GONE] if reads.whole or scope else []
    form = derive.form(MADRID_KEY, schedule, day, n=1)
    last = form.results[0].match if form.results and reads.whole else None
    answer = copy.answer(day, today, on_day=on_day, events=reads.events, next_=(
        upcoming[0] if upcoming else None), last=last, asof=asof, is_madrid=_is_madrid,
        day_of=madrid_day, clock_of=lambda m: ui.madrid_clock(m.kickoff_utc), scope=scope)

    # Groups, in the fixed order; rows by kick-off, then home club.
    by_comp: dict[str, list[Match]] = {}
    for match in sorted(rows, key=_comp_order):
        by_comp.setdefault(match.competition, []).append(match)
    in_play_all = sorted((m for m in rows if m.status in _LIVE), key=_comp_order)
    teams, keys = asked.follows()
    following = sorted((m for m in rows if _followed(m, teams, keys)), key=_row_order)

    def group(slug: str, listed: Sequence[Match]) -> Group:
        labels = list(dict.fromkeys(label for m in listed if (label := copy.round_label(m))))
        return Group(slug=slug, name=BY_SLUG[slug].name,
                     round=" and ".join(labels) if labels else None, matches=tuple(listed),
                     note=copy.MADRID_ONLY.get(slug))

    if asked.filter == "in-play":
        shown = {}
        for match in in_play_all:
            shown.setdefault(match.competition, []).append(match)
        groups = [group(slug, listed) for slug, listed in shown.items()]
    elif asked.filter == "following":
        groups = []
    elif asked.comp:
        groups = [group(asked.comp, by_comp[asked.comp])] if asked.comp in by_comp else []
    else:
        groups = [group(slug, listed) for slug, listed in by_comp.items()]
    in_play = in_play_all if asked.filter is None and asked.comp is None else []

    if not asked.custom:
        following_empty = copy.FOLLOWING_DEFAULT_EMPTY
    elif not teams and not keys:
        following_empty = copy.FOLLOWING_NOTHING
    else:
        following_empty = (copy.FOLLOWING_MATCHES_EMPTY if keys else copy.FOLLOWING_EMPTY)
    following_empty = None if following else following_empty

    # The date strip and the filter strip: links, keeping the filter across days.
    keep = [pair for pair in asked.pairs(today) if pair[0] != "day"]
    madrid_days = {d for m in schedule if (d := madrid_day(m)) is not None
                   and m.status not in _GONE}
    tiles = []
    for offset in range(-BEFORE, AFTER + 1):
        shown_day = day + timedelta(days=offset)
        pairs = ([] if shown_day == today else [("day", shown_day.isoformat())]) + keep
        tiles.append(Tile(day=shown_day, today=shown_day == today,
                          madrid=shown_day in madrid_days, current=offset == 0,
                          href=_href("/", pairs)))
    base = [] if day == today else [("day", day.isoformat())]
    nothing = asked.filter is None and asked.comp is None
    tabs = [Tab(copy.ALL, _href("/", base), nothing, "all"),
            Tab(copy.FOLLOWING, _href("/", base + [("filter", "following")]),
                asked.filter == "following", "following")]
    if in_play_all or asked.filter == "in-play":
        tabs.append(Tab(copy.in_play_tab(len(in_play_all)),
                        _href("/", base + [("filter", "in-play")]),
                        asked.filter == "in-play", "in-play", len(in_play_all)))
    comps = list(by_comp)
    if asked.comp and asked.comp not in comps:
        comps = sorted([*comps, asked.comp], key=lambda s: BY_SLUG[s].order)
    for slug in comps:
        tabs.append(Tab(BY_SLUG[slug].name, _href("/", base + [("comp", slug)]),
                        asked.comp == slug, "competition", len(by_comp.get(slug, ()))))

    # The empty states.
    empty = None
    if not rows and asked.filter != "following":
        later = _next_day([*season_rows, *reads.day.value], day)
        href = (_href("/", ([] if later == today else [("day", later.isoformat())]) + keep)
                if later else None)
        empty = (copy.empty_day(day), href, copy.next_matches(later) if later else None)
    elif not groups and asked.filter == "in-play":
        empty = (copy.filter_empty("in-play"), None, None)
    elif not groups and asked.comp:
        empty = (copy.filter_empty("competition", asked.comp), None, None)

    # The rail: Real Madrid in play now, else their next match; La Liga around them.
    live_now = [m for m in schedule if m.status in _LIVE]
    rail_match = live_now[0] if live_now else next(
        (m for m in named if m.status in ("TIMED", "SCHEDULED")
         and (d := madrid_day(m)) is not None and d >= today),
        None) if reads.whole or scope else None
    table = reads.table.value if reads.table is not None else None
    if table is not None and not any(_is_madrid(row.team) for row in table.rows):
        table = None

    # Freshness and credits: the day's, plus whatever else the page shows.
    used = list(reads.day.credits)
    if schedule or rail_match is not None:
        for view in reads.seasons:
            used += [c for c in view.credits if c not in used]
    if table is not None and reads.table is not None:
        used += [c for c in reads.table.credits if c not in used]
    lines = list(reads.day.freshness.lines)
    others = [*reads.seasons, *([reads.table] if reads.table is not None else [])]
    for view in others:
        for line in view.freshness.lines:
            if not line.startswith("Results through ") and line not in lines:
                lines.append(line)
    if reads.partial and DEFERRED_LINE not in lines:
        lines.append(DEFERRED_LINE)
    freshness = replace(reads.day.freshness, lines=tuple(lines), partial=reads.partial,
                        checked=checked)
    credits = tuple(c for c in ("football_data_org", "openfootball", "openligadb", "wikipedia",
                                "wikidata") if c in used)
    live = any(m.status in _LIVE for m in (rows if nothing else [
        *in_play, *following, *(m for g in groups for m in g.matches)]))
    state = http.settled(reads.day, http.day_state(rows, now))
    if reads.partial:
        state = "degraded"
    # The answer first, whole: a phone draws it in two lines (X-07).
    about = [answer.sentence, *copy.sources_line(credits), copy.IN_PLAY_LINE, copy.DAYS_LINE,
             copy.DOT_LINE, copy.ORDER, copy.IN_PLAY_ORDER, copy.FOLLOWING_LINE, copy.LACKS]
    first, last_day = _season_bounds(today)
    announce = _announce(rows, asked.seen, events_by_match or {}) if asked.seen else ""
    return Composed(
        asked=asked, today=today, now=now, path=path, answer=answer, rows=rows, groups=groups,
        in_play=in_play, following=following if asked.filter in (None, "following")
        and asked.comp is None else [], following_empty=following_empty, tiles=tiles,
        tabs=tabs, rail_match=rail_match, rail_live=bool(live_now), table=table,
        freshness=freshness, credits=credits, state=state, live=live, asof=asof, about=about,
        empty=empty, links=links, announce=announce, season_first=first,
        season_last=last_day)


# ------------------------------------------------------------------ markup


_PREV = ('<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M12.5 4.5 7 10'
         'l5.5 5.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
         'stroke-linejoin="round"/></svg>')
_NEXT = ('<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M7.5 4.5 13 10'
         'l-5.5 5.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
         'stroke-linejoin="round"/></svg>')
_CALENDAR = ('<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><rect x="3" y="4.5" '
             'width="14" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/>'
             '<path d="M3 8.5h14M7 2.5v4M13 2.5v4" fill="none" stroke="currentColor" '
             'stroke-width="1.6" stroke-linecap="round"/></svg>')
_LINK = ('<svg class="page-copy-icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false">'
         '<path d="M8.5 11.5a3.5 3.5 0 0 0 5 0l2.5-2.5a3.5 3.5 0 0 0-5-5l-1 1"/>'
         '<path d="M11.5 8.5a3.5 3.5 0 0 0-5 0L4 11a3.5 3.5 0 0 0 5 5l1-1"/></svg>')
_PITCH = ('<svg class="mh-action-icon" viewBox="0 0 20 20" aria-hidden="true" '
          'focusable="false"><rect x="3" y="2.5" width="14" height="15" rx="1.5"/>'
          '<path d="M3 10h14"/><circle cx="10" cy="10" r="2.4"/></svg>')
_STAR = ('<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3.6l2.6 '
         '5.3 5.8.8-4.2 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z"/></svg>')
_CHEVRON = ('<svg class="mh-group-chevron" viewBox="0 0 20 20" aria-hidden="true" '
            'focusable="false"><path d="M5.5 8 10 12.5 14.5 8" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def _date_strip(c: Composed) -> str:
    day = c.asked.day
    keep = [pair for pair in c.asked.pairs(c.today) if pair[0] != "day"]

    def step(offset: int, rel: str, icon: str, words: str) -> str:
        target = day + timedelta(days=offset)
        pairs = ([] if target == c.today else [("day", target.isoformat())]) + keep
        return (f'<a class="mh-step" href="{ui.e(_href("/", pairs))}" rel="{rel}">{icon}'
                f'<span class="sr-only">{words}, {ui.e(copy.long_day(target))}</span></a>')

    tiles = []
    for tile in c.tiles:
        said = copy.long_day(tile.day) + (", today" if tile.today else "") + (
            ", Real Madrid play" if tile.madrid else "")
        attrs = (' aria-current="date"' if tile.current else "") + (
            " data-today" if tile.today else "") + (" data-madrid" if tile.madrid else "")
        name = "Today" if tile.today else copy.weekday(tile.day)
        dot = '<span class="mh-day-dot" aria-hidden="true"></span>' if tile.madrid else ""
        tiles.append(f'<li><a class="mh-day" href="{ui.e(tile.href)}"{attrs}>'
                     f'<span class="mh-day-name" aria-hidden="true">{name}</span>'
                     f'<span class="mh-day-num" aria-hidden="true">{tile.day.day}</span>{dot}'
                     f'<span class="sr-only">{ui.e(said)}</span></a></li>')
    hidden = "".join(f'<input type="hidden" name="{ui.e(k)}" value="{ui.e(v)}">' for k, v in keep)
    bounds = ""
    if c.season_first and c.season_last:
        bounds = f' min="{c.season_first.isoformat()}" max="{c.season_last.isoformat()}"'
    goto = (f'<form class="mh-goto" action="/" method="get" data-kit-autosubmit>{hidden}'
            f'<label class="mh-goto-label">{_CALENDAR}<span class="mh-goto-text">'
            f'{copy.GO_TO_DATE}</span><input class="mh-goto-input ui-input" type="date" '
            f'name="day" value="{day.isoformat()}"{bounds}></label>'
            '<button type="submit" class="ui-btn mh-goto-submit">Go</button></form>')
    return (f'<nav class="mh-dates" aria-label="Days">{step(-1, "prev", _PREV, "Previous day")}'
            f'<ol class="mh-days ui-strip">{"".join(tiles)}</ol>'
            f'{step(1, "next", _NEXT, "Next day")}{goto}</nav>')


def _filter_strip(c: Composed) -> str:
    items = []
    for tab in c.tabs:
        current = ' aria-current="page"' if tab.current else ""
        dot = ('<span class="ui-status-dot" aria-hidden="true"></span>' if tab.kind == "in-play"
               else "")
        items.append(f'<a class="ui-tab mh-tab" data-tab="{ui.e(tab.kind)}" '
                     f'href="{ui.e(tab.href)}"{current}>{dot}{ui.e(tab.label)}</a>')
    return f'<nav class="ui-tablist mh-tabs" aria-label="Show">{"".join(items)}</nav>'


def _head(title_id: str, title: str, count: int | None = None, *, extra: str = "",
          dot: bool = False) -> str:
    mark = '<span class="ui-status-dot" aria-hidden="true"></span>' if dot else ""
    shown = (f'<span class="mh-count">{ui.e(copy.count_line(count))}</span>'
             if count is not None else "")
    return (f'<div class="mh-section-head"><h2 id="{title_id}">{mark}{ui.e(title)}</h2>'
            f'{shown}{extra}</div>')


def _in_play(c: Composed) -> str:
    if not c.in_play:
        return ""
    cards = "".join(f"<li>{ui.match_card(m, checked=c.freshness.checked, links=c.links)}</li>"
                    for m in c.in_play)
    return (f'<section class="mh-live" aria-labelledby="mh-live-title">'
            f'{_head("mh-live-title", copy.IN_PLAY, len(c.in_play), dot=True)}'
            f'<ul class="ui-match-strip ui-strip mh-live-strip" aria-label="{copy.IN_PLAY}">'
            f"{cards}</ul></section>")


def following_body(c: Composed, *, edit: str | None = None) -> str:
    """The Following section's inside: its heading row and its rows, or its empty line (the
    panel the browser swaps in for a reader's own list)."""
    extra = (f'<a class="mh-section-link" href="{ui.e(edit)}">Edit</a>' if edit else "")
    if not c.following and not c.following_next:
        # X-07 (craft-02): an empty Following is one line (its name, its line, Edit), not a
        # heading over a box: on a phone the day's rows come into the first screen.
        return (f'<div class="mh-following-line">{_STAR}<h2 class="sr-only" '
                f'id="mh-following-title">{ui.e(copy.FOLLOWING)}</h2><span '
                f'class="mh-following-label" aria-hidden="true">{ui.e(copy.FOLLOWING)}</span>'
                f'<p class="mh-following-empty">{ui.e(c.following_empty or "")}</p>'
                f"{extra}</div>")
    head = _head("mh-following-title", copy.FOLLOWING,
                 len(c.following) if c.following else None, extra=extra)
    if c.following:
        body = ui.match_list(c.following, checked=c.freshness.checked, links=c.links,
                             followed=(MADRID_KEY,) if not c.asked.custom else (),
                             label=copy.FOLLOWING)
        body = f'<div class="mh-card">{body}</div>'
    else:
        body = (f'<p class="mh-following-empty">{_STAR}'
                f'{ui.e(c.following_empty or "")}</p>')
        if c.following_next:
            # Task 5 (V1-B1-05): each followed club's next match held, with a link to it, as
            # compact rows inside the one muted empty state (N-04), in the printed order.
            rows = "".join(
                f'<li class="mh-next"><p>{ui.e(line)}</p>'
                f'<a class="ui-btn mh-next-followed" href="{ui.e(href)}">'
                f"{ui.e(action)}</a></li>" for line, href, action in c.following_next)
            order = (f'<p class="mh-next-order">{ui.e(copy.FOLLOWED_ORDER)}</p>'
                     if len(c.following_next) > 1 else "")
            body = (f'<div class="mh-following-none">{body}'
                    f'<ul class="mh-next-list" aria-label="{ui.e(copy.FOLLOWED_LIST)}">{rows}'
                    f"</ul>{order}</div>")
    return head + body


async def followed_next(catalog: Catalog, teams: Sequence[int], day: date,
                        today: date) -> tuple[tuple[str, str, str], ...]:
    """Each followed club's next match after ``day`` from what is held only (no
    football-data.org request), as (line, address, action).

    The order is declared and printed (``copy.FOLLOWED_ORDER``; R1, B17): Real Madrid first
    while followed, then by the next match's kick-off, then by club name; a club whose next
    match isn't held comes last and is sent to Following. The address's ascending ids order
    only the cache key, never these lines (V4-02: any club with an id below Real Madrid's 86
    came above them, and Real Madrid could drop into "And 1 more"). Two followed clubs that
    meet next share one line (N-04). At most ``FOLLOWED_SHOWN`` lines, counted after
    ordering, then one line for the clubs not named."""
    read: list[tuple[int, TeamRef | None, Match | None]] = []
    for fd_id in teams:
        club, nxt = None, None
        with RequestBudget(0):
            try:
                view = await catalog.team_matches(f"{fd_id}-club")
            except FeedError:
                view = None
        if view is not None:
            club = next((side for m in view.value for side in (m.home, m.away)
                         if side.fd_id == fd_id or (fd_id == MADRID_FD_ID and _is_madrid(side))),
                        None)
            nxt = next((m for m in sorted(view.value, key=_row_order)
                        if (d := madrid_day(m)) is not None and d > day
                        and m.status not in _GONE), None)
        read.append((fd_id, club, nxt if club is not None else None))

    def order(item: tuple[int, TeamRef | None, Match | None]) -> tuple:
        fd_id, club, nxt = item
        return (fd_id != MADRID_FD_ID, nxt is None,
                _row_order(nxt) if nxt is not None else (),
                _fold(club.short) if club is not None else "~", fd_id)

    rows: list[tuple[Match | None, list[TeamRef | None]]] = []
    shared: dict[str, list[TeamRef | None]] = {}
    for _fd_id, club, nxt in sorted(read, key=order):
        if nxt is None:
            rows.append((None, [club]))
        elif nxt.key in shared:
            shared[nxt.key].append(club)
        else:
            shared[nxt.key] = [club]
            rows.append((nxt, shared[nxt.key]))
    found: list[tuple[str, str, str]] = []
    for nxt, clubs in rows[:copy.FOLLOWED_SHOWN]:
        if nxt is None:
            club = clubs[0]
            found.append((copy.followed_unknown(club.short if club else None), "/following",
                          copy.FOLLOWING_PAGE))
            continue
        when = madrid_day(nxt)
        clock = ui.madrid_clock(nxt.kickoff_utc) if nxt.kickoff_confirmed else None
        names = [club.short for club in clubs if club is not None]
        line = (copy.followed_meet(names[0], names[1], when, nxt.home.short, nxt.away.short,
                                   clock) if len(names) > 1
                else copy.followed_next(names[0], when, nxt.home.short, nxt.away.short, clock))
        pairs = ([] if when == today else [("day", when.isoformat())]) + [
            ("filter", "following")]
        found.append((line, _href("/", pairs), copy.next_matches(when)))
    rest = sum(len(clubs) for _, clubs in rows[copy.FOLLOWED_SHOWN:])
    if rest > 0:
        found.append((copy.followed_more(rest), "/following", copy.FOLLOWING_PAGE))
    return tuple(found)


def _following(c: Composed, *, edit: str | None) -> str:
    if c.asked.comp or c.asked.filter == "in-play":
        return ""
    panel = _href("/api/season/day/panel", [("day", c.asked.day.isoformat())])
    return (f'<section class="mh-following" id="mh-following" '
            f'aria-labelledby="mh-following-title" data-following-panel="{ui.e(panel)}">'
            f"{following_body(c, edit=edit)}</section>")


def _groups(c: Composed) -> str:
    out = []
    for n, group in enumerate(c.groups):
        ident = f"mh-g-{group.slug}"
        fold = " data-fold" if n >= FOLD_AFTER else ""
        round_ = (f'<span class="mh-group-round">{ui.e(group.round)}</span>'
                  if group.round else "")
        note = f'<p class="mh-group-note">{ui.e(group.note)}</p>' if group.note else ""
        table = c.links.competition(group.slug)
        link = (f'<a class="mh-group-table" href="{ui.e(table)}"><span class="sr-only">'
                f'{ui.e(group.name)} </span>Table</a>' if table else "")
        rows = ui.match_list(group.matches, checked=c.freshness.checked, links=c.links,
                             followed=(MADRID_KEY,), label=f"{group.name} matches")
        out.append(
            f'<section class="mh-group" aria-labelledby="{ident}" '
            f'data-competition="{ui.e(group.slug)}"{" data-linked" if link else ""}>'
            f'<h2 class="sr-only" id="{ident}">{ui.e(group.name)}</h2>'
            f'<details class="mh-group-box" open data-kit-persist="matches-group:'
            f'{ui.e(group.slug)}"{fold}><summary class="mh-group-head">'
            f'<span class="mh-group-name">{ui.e(group.name)}</span>{round_}'
            f'<span class="mh-group-count">{len(group.matches)}<span class="mh-group-count-word">'
            f' {ui.e(copy.count_word(len(group.matches)))}</span><span class="sr-only '
            f'mh-group-count-sr"> {ui.e(copy.count_word(len(group.matches)))}</span></span>'
            f"{_CHEVRON}</summary>{note}{rows}</details>{link}</section>")
    return "".join(out)


def live_url(c: Composed) -> str:
    """The fragment the kit polls: the page's query, and the results it showed."""
    seen = ",".join(f"{m.key}~{m.result.home}-{m.result.away}" for m in c.rows
                    if m.status in _LIVE and m.result.home is not None
                    and m.result.away is not None)
    pairs = [("day", c.asked.day.isoformat()), *[p for p in c.asked.pairs(c.today)
                                                  if p[0] != "day"]]
    if c.asked.custom and c.asked.teams is not None:
        pairs.append(("teams", ",".join(str(t) for t in c.asked.teams)))
        if c.asked.matches:
            pairs.append(("matches", ",".join(c.asked.matches)))
    if seen:
        pairs.append(("seen", seen))
    return _href("/api/season/day/live", pairs)


def board(c: Composed, *, edit: str | None = None) -> str:
    """The day's list: "In play now", Following, the groups and the order line, in one
    element the in-play poll replaces (``data-live`` while any listed match is in play)."""
    # The fragment's address without the reader's own list: the page script adds it and
    # starts the kit's poll (Kit.poll), so a poll keeps the reader's Following section.
    live = (f' data-live data-poll-from="{ui.e(live_url(c))}" data-poll-ms="{POLL_MS}"'
            if c.live else "")
    if c.empty is not None and c.asked.filter != "following":
        line, href, action = c.empty
        lists = ui.empty(line, href=href, action=action)
    else:
        lists = _in_play(c) + _following(c, edit=edit) + _groups(c)
    said = (f'<p class="sr-only" data-announce>{ui.e(c.announce)}</p>' if c.announce
            else '<p class="sr-only" data-announce></p>')
    order = ui.order_line(copy.ORDER) if c.groups or c.following else ""
    return f'<div class="mh-board" id="mh-board"{live}>{said}{lists}{order}</div>'


def _rail(c: Composed, builder: BuilderLinks = NO_BUILDER) -> str:
    parts = []
    if c.rail_match is not None:
        madrid = next((side for side in (c.rail_match.home, c.rail_match.away)
                       if _is_madrid(side)), None)
        if c.rail_live:
            card = ui.match_card(c.rail_match, checked=c.freshness.checked, links=c.links)
            title = copy.RAIL_LIVE
        else:
            card = ui.next_match(c.rail_match, team=madrid, links=c.links)
            title = copy.RAIL_NEXT
            # X-03 (PR 7.1, 6.5): Real Madrid's next match leads into the builder, against
            # that fixture, where the app serves it.
            action = builder_action(c.rail_match, today=c.today, served=builder)
            if action is not None:
                card += (f'<a class="ui-btn mh-rail-builder" href="{ui.e(action[1])}">{_PITCH}'
                         f"{ui.e(action[0])}</a>")
        parts.append(f'<section class="season-section mh-rail-next" '
                     f'aria-labelledby="mh-rail-next-title"><div class="season-section-head">'
                     f'<h2 id="mh-rail-next-title">{ui.e(title)}</h2></div>{card}</section>')
    if c.table is not None:
        full = c.links.competition("la-liga")
        link = (f'<a href="{ui.e(full)}">{copy.FULL_TABLE}</a>' if full else "")
        snippet = ui.standings(c.table, mode="snippet", highlight=(MADRID_KEY,),
                               links=c.links, caption=copy.RAIL_CAPTION)
        parts.append(f'<section class="season-card mh-rail-table" '
                     f'aria-labelledby="mh-rail-table-title"><div class="season-card-head">'
                     f'<h2 id="mh-rail-table-title">{copy.RAIL_TABLE}</h2>{link}</div>'
                     f"{snippet}</section>")
    return "".join(parts)


def _scope(c: Composed) -> str:
    words = copy.long_day(c.asked.day)
    if c.asked.day == c.today:
        words = f"Today · {words}"
    elif c.asked.day.year != c.today.year:
        # Another year's day: its year is said nowhere else, so a phone keeps this line
        # (X-07 drops it there otherwise: the strip says the day).
        return f'<p class="page-scope" data-year>{ui.e(f"{words} {c.asked.day.year}")}</p>'
    return f'<p class="page-scope">{ui.e(words)}</p>'


def slots(c: Composed, *, edit: str | None = None,
          builder: BuilderLinks = NO_BUILDER) -> dict[str, str]:
    """The template's slots (P0-B R3), in its order."""
    # Drawn from the first frame (X-07, perf-01: shown by the script, it moved the page), and
    # not drawn without the script (``:root:not(.js)``, ``scripting: none``); on a phone it
    # is the icon on the H1's line, its words its name.
    copy_link = ('<button type="button" class="ui-btn page-copy" data-kit-copy>'
                 f'{_LINK}<span class="page-copy-text">Copy link</span></button>')
    return {
        "scope": _scope(c),
        "title": copy.TITLE,
        "answer": ui.e(c.answer.sentence),
        "actions": copy_link,
        "controls": _date_strip(c) + _filter_strip(c),
        "primary": board(c, edit=edit),
        "tabs": "",
        "rail": _rail(c, builder),
        "freshness": ui.freshness_line(c.freshness),
        "about": ui.about(c.about),
    }


# ------------------------------------------------------------------ JSON


def _match_json(match: Match) -> dict:
    found = to_json(match)
    found["madrid_day"] = (madrid_day(match) or date.min).isoformat()
    return found


def payload(c: Composed) -> dict:
    """The page as JSON: what the view shows, and nothing more (B16)."""
    return {
        "day": c.asked.day.isoformat(),
        "today": c.today.isoformat(),
        "comp": c.asked.comp,
        "filter": c.asked.filter,
        "answer": c.answer.sentence,
        "answer_fields": c.answer.fields,
        "order": copy.ORDER,
        "in_play_order": copy.IN_PLAY_ORDER,
        "in_play": [_match_json(m) for m in c.in_play],
        "following": {"teams": list(c.asked.follows()[0]),
                      "matches": [_match_json(m) for m in c.following],
                      "empty": c.following_empty},
        "groups": [{"competition": g.slug, "name": g.name, "round": g.round,
                    "count": len(g.matches), "note": g.note,
                    "matches": [_match_json(m) for m in g.matches]} for g in c.groups],
        "empty": ({"line": c.empty[0], "href": c.empty[1], "action": c.empty[2]}
                  if c.empty else None),
        "days": [{"day": t.day.isoformat(), "today": t.today, "madrid": t.madrid,
                  "current": t.current} for t in c.tiles],
        "tabs": [{"label": t.label, "href": t.href, "current": t.current, "kind": t.kind,
                  "count": t.count} for t in c.tabs],
        "rail": {"match": _match_json(c.rail_match) if c.rail_match else None,
                 "in_play": c.rail_live, "table": to_json(c.table) if c.table else None},
        "as_of": c.asof,
        "live": c.live,
        "freshness": to_json(c.freshness),
        "credits": list(c.credits),
    }


# ------------------------------------------------------------------ the routes


def _sources(credits: Sequence[str]) -> list[str]:
    return [c for c in credits if c in site_nav.SOURCES]


def render(request: Request, page_slots: Mapping[str, str], *, description: str | None,
           sources: Sequence[str], canonical: str | None) -> str:
    """The page in the shell: the "matches" entry of ``site_nav.PAGES`` (its name, its
    destination, its addresses ``/match-centre`` and ``/``, so the navigation marks it
    ``aria-current="page"``), crediting the sources this view used."""
    return site_nav.page(request, "matches", slots=dict(page_slots), description=description,
                         sources=list(dict.fromkeys(sources)), canonical=canonical)


def _edit(request: Request) -> str | None:
    path = site_nav.PAGES["following"].path
    return path if path in site_nav.served_paths(request.app) else None


async def _goal_events(catalog: Catalog, rows: Sequence[Match], seen: Sequence[tuple]) -> dict:
    """Goal events of the matches whose result changed since the page showed them, where the
    goal feed may name the scorer (the live line); no football-data.org request beyond the
    day's own."""
    before = {key: (h, a) for key, h, a in seen}
    found = {}
    for match in rows:
        if match.key not in before or (match.result.home, match.result.away) == before[
                match.key]:
            continue
        try:
            view = await catalog.goals(match.key)
        except FeedError:
            continue
        found[match.key] = list(view.value)
    return found


def _bounds(today: date) -> tuple[date, date]:
    """The days the page lists: from the start of the previous season to the end of this one."""
    first, last = _season_bounds(today)
    return date(first.year - 1, 7, 1), last


async def _view(context: Season, asked: Asked, path: str, *, seen_events: bool = False
                ) -> tuple[Composed | None, str | None]:
    """The composed view, or the line of a day the page does not list."""
    catalog = context.catalog
    now = _now(catalog)
    today = derive.cutoff(now)
    earliest, latest = _bounds(today)
    if asked.day > latest:
        return None, copy.future_season(asked.day)
    if asked.day < earliest:
        return None, copy.past_season(earliest)
    try:
        reads = await read(catalog, asked.day)
    except NoSeason as exc:
        return None, str(exc)
    events = None
    if seen_events and asked.seen:
        with RequestBudget(CAP):
            events = await _goal_events(catalog, reads.day.value, asked.seen)
    return compose(reads, asked, now=now, links=context.links, path=path,
                   events_by_match=events), None


def _missing_page(request: Request, context: Season, line: str, day: date) -> Response:
    back = ('<p class="mh-missing"><a class="ui-btn ui-btn-primary" href="/">'
            "Go to today’s matches</a></p>")
    html = render(request, {
        "scope": f'<p class="page-scope">{ui.e(copy.long_day(day))} {day.year}</p>',
        "title": copy.TITLE, "answer": ui.e(line), "actions": "", "controls": "",
        "primary": back, "tabs": "", "rail": "", "freshness": "", "about": ""},
        description=line, sources=[], canonical=None)
    return http.html(html, "missing", status=404, private=context.private)


def _unavailable_page(request: Request, context: Season, source: str) -> Response:
    line = ui.UNAVAILABLE.format(source=source)
    html = render(request, {
        "scope": "", "title": copy.TITLE, "answer": ui.e(line), "actions": "",
        "controls": "", "primary": ui.unavailable(source), "tabs": "", "rail": "",
        "freshness": "", "about": ""}, description=line, sources=[], canonical=None)
    return http.html(html, "missing", status=503, private=context.private)


def _source_name(context: Season) -> str:
    football = context.catalog.football
    return "football-data.org" if football is not None else "The free feeds"


async def page(request: Request, context: Season) -> Response:
    """The Matches page at ``request``'s path (``/`` or ``/match-centre``)."""
    path = request.url.path if request.url.path in PATHS else "/"
    today = derive.cutoff(_now(context.catalog))
    asked = parse_query(request.query_params, today)
    wanted = asked.pairs(today)
    given = list(request.query_params.multi_items())
    if given != wanted:
        return canon.permanent(path, wanted, private=context.private)
    try:
        composed, missing = await _view(context, asked, path)
    except FeedError:
        return _unavailable_page(request, context, _source_name(context))
    if composed is None:
        return _missing_page(request, context, missing or "", asked.day)
    html = render(request, slots(composed, edit=_edit(request),
                                 builder=builder_links(request.app)),
                  description=composed.answer.sentence, sources=_sources(composed.credits),
                  canonical=_href("/", wanted))
    return http.html(html, composed.state, private=context.private)


Board = Callable[[Request], Awaitable[Response]]


async def front(request: Request, context: Season, *, old_board: Board) -> Response:
    """``/`` and ``/match-centre``: the private board where asked for and mounted (B9); an old
    board id's match (MH-14); else the Matches page."""
    params = request.query_params
    if context.private and params.get("source") == "api_football":
        return await old_board(request)
    asked = (params.get("match") or "").strip()
    if asked:
        if legacy(asked) is not None and context.links.matches:
            try:
                with RequestBudget(CAP):
                    found = await context.catalog.match(asked)
            except FeedError:
                found = None
            target = canon.legacy_target(asked, found.value) if found is not None else None
            if target is not None:
                return canon.permanent(f"/matches/{target}", private=context.private)
        # The old board's report: it reads ?match= itself (its own 2017/18 archive link too).
        return await old_board(request)
    return await page(request, context)


@router.get("/api/season/day", include_in_schema=False)
async def day_json(request: Request) -> Response:
    context = season(request)
    today = derive.cutoff(_now(context.catalog))
    asked = parse_query(request.query_params, today, lists=True)
    try:
        composed, missing = await _view(context, asked, "/")
    except FeedError:
        return http.json({"detail": ui.UNAVAILABLE.format(source=_source_name(context))},
                         "degraded", status=503, private=context.private)
    if composed is None:
        return http.json({"detail": missing}, "missing", status=404, private=context.private)
    return http.json(payload(composed), composed.state, private=context.private)


@router.get("/api/season/day/panel", include_in_schema=False)
async def day_panel(request: Request) -> Response:
    """The Following section for a reader's own list (``teams``, ``matches``), for the day."""
    context = season(request)
    today = derive.cutoff(_now(context.catalog))
    asked = parse_query(request.query_params, today, lists=True)
    if asked.teams is None:
        asked = replace(asked, teams=())
    try:
        composed, missing = await _view(context, asked, "/")
    except FeedError:
        return http.html(ui.unavailable(_source_name(context)), "degraded", api=True,
                         status=503, private=context.private)
    if composed is None:
        return http.html(ui.empty(missing or ""), "missing", api=True, status=404,
                         private=context.private)
    if not composed.following and composed.asked.teams:
        composed = replace(composed, following_next=await followed_next(
            context.catalog, composed.asked.teams, composed.asked.day, today))
    return http.html(following_body(composed, edit=_edit(request)), composed.state, api=True,
                     private=context.private)


@router.get("/api/season/day/live", include_in_schema=False)
async def day_live(request: Request) -> Response:
    """The day's list, for the in-play poll: the element the page marked live, again."""
    context = season(request)
    today = derive.cutoff(_now(context.catalog))
    asked = parse_query(request.query_params, today, lists=True)
    try:
        composed, missing = await _view(context, asked, "/", seen_events=True)
    except FeedError:
        return http.html(ui.unavailable(_source_name(context)), "degraded", api=True,
                         status=503, private=context.private)
    if composed is None:
        return http.html(ui.empty(missing or ""), "missing", api=True, status=404,
                         private=context.private)
    return http.html(board(composed, edit=_edit(request)), "live_fragment", api=True,
                     private=context.private)

