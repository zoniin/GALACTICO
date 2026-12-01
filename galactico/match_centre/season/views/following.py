"""The season view of Following (``/following``) and its panel (PR 6.8), and Real Madrid's
matchday squad on the Match page (PR 6.2, section 2), built in wave P3-B.

**Following.** A reader's own clubs, players and saved matches, kept on this device
(``localStorage["galactico.following"]``, the kit's ``Kit.follow``). The server never sees the
list but as the ids of one cacheable GET, and sets no cookie, so the HTML of ``/following`` is
the same for every reader (FL-5): it holds the default list, Real Madrid (PR 3.5, FL-1), and
reads the same with script off. Where a reader's list differs, ``following.js`` asks
``/api/season/following/panel?teams=…&players=…&matches=…`` (each kind's ids in one canonical
order, 30 at most: the kit's ``followingQuery``) and puts the server's board in place of the
default one, with the answer and the freshness line it carries (FL-2).

The board, top to bottom (wide screens: clubs on the left, the rest beside them; with no
club followed, the players and saved matches take the wide column):

1. **Clubs**: one card per club: its plate and name, its place in each league table read
   ("1st in La Liga"), the next match row (or the match in play), the last result row with its
   W, D or L, and the last five results;
2. **Players**: one row per player: his shirt number (Real Madrid, Wikipedia's squad list) or
   position, his name, his club and the server's season line (a Real Madrid player's goals and
   appearances, every competition added up, from Wikipedia; another club's player's goals from
   the source's list of scorers, and no appearances: no free source counts them);
3. **Saved matches**: match rows, by kick-off (the old board's saved fixtures, merged by the
   kit);
4. **Manage this list** (closed): each club and player with its "Following" button (a press
   unfollows), "Copy a link to this list" and "Clear this device’s list";
5. the order line and the privacy line.

With nothing followed: "Follow clubs and players with the star on their pages.", a search
form and, while Real Madrid aren't followed, "Follow Real Madrid". No club is suggested: no
data supports a suggestion (PR 6.8).

**A shared list** (``/following?team=86,90001&player=70017``, ids sorted, 30 of each at most;
any other spelling gets a 308) is read-only (FL-4): no star on its cards, no Manage, and
"Follow all on this device" as its one action (script only).

**The order** is the server's, printed (``following_copy.ORDER_LINE``): Real Madrid first
while followed, then clubs A to Z; players A to Z; saved matches by kick-off. The panel is
asked with ids in a canonical order (the cache key), so the order a reader followed in is not
known to the server, and the browser never orders a list (R10).

**Reads and budget** (PLAN 3.6: three football-data.org requests cold, FL-6). One
``RequestBudget(3)`` for the board: each club (``Catalog.team``, ``team_matches`` and its
league tables, Real Madrid first), then each saved match (``Catalog.match``). Players make no
request: Real Madrid's are Wikipedia's (``Catalog.madrid``), another club's are looked for in
the squads and scorers lists held (``RequestBudget(0)``). What the cap does not reach is left
out with the partial line and the degraded lifetime; the next view fills it.

**Lifetimes.** The page carries Real Madrid's card (its next match, its last result, its
place), so it takes the Team page's lifetimes (``team``, ``team_live`` while a match on it is
in play) rather than PLATFORM 3.6's day for an empty shell, which would show Saturday's next
match on Sunday. The panel takes ``following_data`` (``team_live`` while in play). A board with
a match in play is marked ``data-live`` and polled every 60 s while the page is in view.

**The matchday squad** (``read_named``, ``matchday_squad``). For a finished Real Madrid match
in La Liga or the Champions League: football-data.org's list of the matches each Real Madrid
player was named for, turned round to the players named for this match (PR 6.2). It is shown
only where every check of ``following_copy.CHECKS`` holds (PR 6.2's four, and a fifth that the
"Appeared" list under it never names a player it leaves off); otherwise it is withheld with
one line and the check not met. The lists are read only where held (``RequestBudget(0)``: the
scheduled warm run reads them, PLAN 3.4), so the Match page's cap is untouched.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from .... import site_nav
from ...feed import FeedError
from ...freshness import day_label
from ...openfootball import NoSeason, season_start
from .. import canon, crosswalk, derive, http
from .. import markup as ui
from ..budget import DEFERRED_LINE, Deferred, RequestBudget
from ..catalog import CATALOG_GATES, CREDIT_ORDER, NO_NAMED, Catalog, MadridFacts
from ..competitions import BY_SLUG, COMPETITIONS
from ..football_data import PERSON_MATCHES_LIMIT, Unknown
from ..keys import KEY, MADRID_FD_ID, fold, legacy, parse
from ..model import (
    Appearance,
    Freshness,
    Match,
    Person,
    PersonRef,
    ScorerLine,
    StandingRow,
    Team,
    TeamRef,
    View,
)
from ..wiki_season import MADRID_REF
from . import following_copy as copy
from . import season
from .competitions_copy import listing, ordinal
from .team import season_totals

router = APIRouter()

__all__ = [
    "router", "PAGE", "CAP", "POLL_MS", "DEFAULT_TEAMS", "SETTLE", "SQUAD_SIZE",
    "SQUAD_COMPETITIONS", "Asked", "parse_page", "parse_panel", "page_pairs", "share_path",
    "ClubCard", "PlayerRow", "Composed", "read", "compose", "board", "NamedList",
    "MatchdaySquad", "read_named", "matchday_squad", "LINES",
]

PAGE = "following"
"""The page's ``site_nav.PAGES`` entry (``season/following.html`` at ``/following``)."""
PANEL = "/api/season/following/panel"
CAP = 3
"""PLAN 3.6 (FL-6): football-data.org requests a cold Following view may make."""
POLL_MS = 60_000
DEFAULT_TEAMS: tuple[int, ...] = (MADRID_FD_ID,)
"""The list of a reader who has chosen none (PR 3.5): Real Madrid."""
SETTLE = timedelta(hours=3)
"""Check 1: a player's list counts for a match only when read this long after its kick-off."""
SQUAD_SIZE = (11, 23)
"""Check 2: the size a matchday squad may have."""
SQUAD_COMPETITIONS = ("la-liga", "champions-league")
"""The competitions football-data.org lists a player's matches for (``PERSON_COMPETITIONS``)."""
_LEAGUES = frozenset({"league", "league_phase"})
_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_TO_COME = frozenset({"TIMED", "SCHEDULED"})
_DONE = frozenset({"FINISHED", "AWARDED"})
_GROUPS: tuple[str | None, ...] = ("GK", "DF", "MF", "FW", None)
_GROUP_NAMES = {"GK": "Goalkeepers", "DF": "Defenders", "MF": "Midfielders", "FW": "Forwards",
                None: "Position not listed"}
_STAR = ('<svg class="fl-empty-star" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
         '<path d="M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z"/>'
         '</svg>')
_LINK_ICON = ('<svg class="page-copy-icon" viewBox="0 0 20 20" aria-hidden="true" '
              'focusable="false"><path d="M8.5 11.5a3.5 3.5 0 0 0 5 0l2.5-2.5a3.5 3.5 0 0 '
              '0-5-5l-1 1"/><path d="M11.5 8.5a3.5 3.5 0 0 0-5 0L4 11a3.5 3.5 0 0 0 5 5l1-1"/>'
              '</svg>')
_SEARCH_ICON = ('<svg class="fl-search-icon" viewBox="0 0 20 20" aria-hidden="true" '
                'focusable="false"><circle cx="8.5" cy="8.5" r="5.25"/><path d="M12.5 12.5 17 '
                '17"/></svg>')

LINES: tuple[str, ...] = (*copy.LINES, DEFERRED_LINE, NO_NAMED)
"""Every fixed string this module serves, for the copy-guard test."""

e = ui.e


# ------------------------------------------------------------------ the address


@dataclass(frozen=True)
class Asked:
    """The list a view shows: club and player ids (football-data.org's), saved match keys;
    ``shared`` for the read-only view of a shared link; ``custom`` for a reader's own list
    (the panel), as against the default one in the page's HTML."""

    teams: tuple[int, ...] = DEFAULT_TEAMS
    players: tuple[int, ...] = ()
    matches: tuple[str, ...] = ()
    shared: bool = False
    custom: bool = False

    @property
    def empty(self) -> bool:
        return not (self.teams or self.players or self.matches)

    def query(self) -> str:
        """The panel's query for this list, as the kit writes it (each kind's ids in the
        canonical order, the cache key): "teams=86,90001&players=70017"."""
        parts = [f"{name}={','.join(str(v) for v in values)}"
                 for name, values in (("teams", self.teams), ("players", self.players),
                                      ("matches", self.matches)) if values]
        return "&".join(parts) or "teams="


def _values(params: Mapping[str, str] | object, name: str) -> list[str]:
    getter = getattr(params, "getlist", None)
    if getter is not None:
        return [str(v) for v in getter(name)]
    get = getattr(params, "get", None)
    value = get(name) if get else None
    return [str(value)] if value else []


def _ids(values: Iterable[str]) -> tuple[int, ...]:
    """Whole positive ids, each once, in numeric order, 30 at most (``canon.id_list``)."""
    whole = [item.strip() for value in values for item in str(value).split(",")]
    kept = [v for v in whole if v.isdigit() and 0 < len(v) <= 10 and int(v) > 0]
    return tuple(int(v) for v in canon.id_list(kept))


def _match_keys(values: Iterable[str]) -> tuple[str, ...]:
    """Saved match keys: a season match key or an old board id (never an id alone, which the
    old board kept for the private feed's matches), each once, in text order, 30 at most."""
    found: dict[str, None] = {}
    for value in values:
        for item in str(value).split(","):
            item = item.strip()
            if not item or item.isdigit() or len(item) > 120:
                continue
            if legacy(item) or KEY.fullmatch(item):
                found.setdefault(item, None)
    return tuple(sorted(found))[:canon.ID_LIMIT]


def parse_page(params: Mapping[str, str] | object) -> Asked:
    """The page's list: a shared one where the address names ids (``team``, ``player``), else
    the default (Real Madrid)."""
    teams, players = _ids(_values(params, "team")), _ids(_values(params, "player"))
    if not teams and not players:
        return Asked()
    return Asked(teams=teams, players=players, shared=True)


def page_pairs(asked: Asked) -> list[tuple[str, str]]:
    """The page's canonical query: ``team`` then ``player``, each its ids joined by commas."""
    if not asked.shared:
        return []
    return [(name, ",".join(str(v) for v in values))
            for name, values in (("team", asked.teams), ("player", asked.players)) if values]


def share_path(asked: Asked) -> str:
    """The address of a shared view of ``asked``'s clubs and players (PR 6.8's "Copy a link
    to this list"), in its canonical spelling (each kind's ids in numeric order, whatever
    order the board shows them in); saved matches are not shared."""
    pairs = [(name, ",".join(str(v) for v in sorted(set(values))))
             for name, values in (("team", asked.teams), ("player", asked.players)) if values]
    return "/following" + ("?" + "&".join(f"{k}={v}" for k, v in pairs) if pairs else "")


def parse_panel(params: Mapping[str, str] | object) -> Asked:
    """The panel's list, a reader's own (``teams``, ``players``, ``matches``): what is not an
    id is dropped; none named is an empty list (the panel is asked only for a list that is not
    the default)."""
    return Asked(teams=_ids(_values(params, "teams")), players=_ids(_values(params, "players")),
                 matches=_match_keys(_values(params, "matches")),
                 shared=any(_values(params, "shared")), custom=True)


# ------------------------------------------------------------------ reading, within the cap


@dataclass
class Reads:
    views: list[View] = field(default_factory=list)
    partial: bool = False
    down: list[str] = field(default_factory=list)

    def keep(self, view: View) -> View:
        self.views.append(view)
        if view.freshness.partial:
            self.partial = True
        return view


class _Missing(Exception):
    """The sources this site reads list no such club or match."""


async def _try(reads: Reads, call) -> View | None:
    """A catalogue call's view; ``None`` where it was deferred (the view is then partial) or
    its source is down. ``_Missing`` where no source lists what was asked."""
    try:
        return reads.keep(await call())
    except (Unknown, NoSeason) as error:
        raise _Missing() from error
    except Deferred:
        reads.partial = True
        return None
    except FeedError as error:
        if str(error) == DEFERRED_LINE:
            reads.partial = True
        elif str(error) not in reads.down:
            reads.down.append(str(error))
        return None


async def _held(call) -> View | None:
    """A catalogue call answered only from what is held: no football-data.org request."""
    with RequestBudget(0):
        try:
            found = await call()
        except FeedError:
            return None
    return None if found.freshness.partial else found


def _listed(catalog: Catalog, slug: str) -> bool:
    config = BY_SLUG.get(slug)
    if config is None:
        return False
    gate = config.gate or CATALOG_GATES.get(slug)
    return gate is None or gate in catalog.gates


@dataclass
class ClubCard:
    """One followed club, as the view read it."""

    ref: TeamRef
    matches: list[Match] = field(default_factory=list)
    read: bool = False
    places: list[tuple[str, StandingRow]] = field(default_factory=list)
    leagues: list[str] = field(default_factory=list)

    @property
    def live(self) -> Match | None:
        found = [m for m in self.matches if m.status in _LIVE]
        return min(found, key=_when) if found else None

    def upcoming(self, today: date) -> Match | None:
        found = [m for m in self.matches if m.status in _TO_COME
                 and (derive.day_of(m) or today) >= today]
        return min(found, key=_when) if found else None

    def last(self, today: date) -> Match | None:
        """The latest finished match on a day up to ``today`` (R9: a row dated later is not
        a result yet, whatever its status says)."""
        found = [m for m in self.matches if m.status in _DONE
                 and (derive.day_of(m) or today) <= today]
        return max(found, key=_when) if found else None


@dataclass
class PlayerRow:
    """One followed player: his mark (shirt number, else position group), his club and the
    server's season line."""

    fd_id: int
    person: PersonRef
    club: TeamRef | None
    shirt: int | None
    group: str | None
    season: str | None
    madrid: bool


def _when(match: Match) -> str:
    return match.kickoff_utc or (str(derive.day_of(match) or "") + "T99")


@dataclass
class Found:
    """What one view read."""

    asked: Asked
    now: datetime
    today: date
    clubs: list[ClubCard] = field(default_factory=list)
    unknown_clubs: int = 0
    unread_clubs: int = 0
    players: list[PlayerRow] = field(default_factory=list)
    unfound_players: int = 0
    matches: list[Match] = field(default_factory=list)
    unread_matches: int = 0
    reads: Reads = field(default_factory=Reads)


async def _read_club(catalog: Catalog, found: Found, fd_id: int) -> None:
    reads = found.reads
    try:
        view = await _try(reads, lambda: catalog.team(f"{fd_id}-club"))
    except _Missing:
        found.unknown_clubs += 1
        return
    if view is None:
        found.unread_clubs += 1
        return
    team: Team = view.value
    card = ClubCard(ref=team.ref)
    # The club's competitions' seasons first, its league first (cold, within the cap):
    # ``team_matches`` reads its league cold and the others only where held, so a competition
    # no page has read yet (the Champions League, for Real Madrid) is read here, and the last
    # result is never an older one for want of it. Its tables come after.
    wanted = list(team.competitions) + (["la-liga", "champions-league"]
                                        if crosswalk.is_madrid(team.ref) else [])
    for slug in sorted(dict.fromkeys(s for s in wanted if _listed(catalog, s)
                                     and not BY_SLUG[s].madrid_only),
                       key=lambda s: (BY_SLUG[s].kind != "league", BY_SLUG[s].order)):
        try:
            await _try(reads, lambda s=slug: catalog.season_matches(s))
        except _Missing:
            continue
    try:
        matches = await _try(reads, lambda: catalog.team_matches(team.ref.key))
    except _Missing:
        matches = None
    if matches is not None:
        card.matches, card.read = list(matches.value), True
    comps = {m.competition for m in card.matches} | set(team.competitions)
    card.leagues = sorted((s for s in comps if _listed(catalog, s)
                           and BY_SLUG[s].kind in _LEAGUES and BY_SLUG[s].zones is not None),
                          key=lambda s: BY_SLUG[s].order)
    for slug in card.leagues:
        try:
            table = await _try(reads, lambda s=slug: catalog.table(s))
        except _Missing:
            table = None
        if table is None:
            continue
        row = next((r for r in table.value.rows if crosswalk.same_club(team.ref, r.team)), None)
        if row is not None and row.played > 0:
            card.places.append((slug, row))
    found.clubs.append(card)


def _fd_slugs(catalog: Catalog) -> list[str]:
    return [c.slug for c in COMPETITIONS if c.fd_code and _listed(catalog, c.slug)]


async def _read_players(catalog: Catalog, found: Found) -> None:
    """Each followed player: Real Madrid's from the joined squad (Wikipedia, no
    football-data.org request); another club's from a squad held, his goals from the scorers
    list held."""
    wanted = list(found.asked.players)
    if not wanted:
        return
    madrid: MadridFacts | None = None
    try:
        view = await catalog.madrid()
        madrid = view.value
        found.reads.keep(view)
    except FeedError:
        madrid = None
    by_id: dict[int, Person] = {}
    if madrid is not None:
        by_id = {p.fd_id: p for p in madrid.people if p.fd_id is not None}
        totals = season_totals(madrid.article.lines)
    rest = []
    for fd_id in wanted:
        person = by_id.get(fd_id)
        if person is None:
            rest.append(fd_id)
            continue
        total = totals.get(person.ref.key, {}) if madrid is not None else {}
        found.players.append(PlayerRow(
            fd_id=fd_id, person=person.ref, club=MADRID_REF, shirt=person.shirt,
            group=person.group, season=copy.madrid_season(total.get("apps"),
                                                          total.get("goals"))
            if total else None, madrid=True))
    if not rest:
        return
    located: dict[int, tuple[TeamRef, object, str]] = {}
    for slug in _fd_slugs(catalog):
        if len(located) == len(rest):
            break
        held = await _held(lambda s=slug: catalog.teams(s))
        if held is None:
            continue
        for team in held.value:
            for entry in team.squad:
                parsed = parse(entry.person.key)
                if parsed is not None and parsed.fd_id in rest and parsed.fd_id not in located:
                    located[parsed.fd_id] = (team.ref, entry, slug)
    scorers: dict[str, list[ScorerLine] | None] = {}
    for fd_id in rest:
        if fd_id not in located:
            found.unfound_players += 1
            continue
        club, entry, slug = located[fd_id]
        config = BY_SLUG[slug]
        line = None
        if config.kind in _LEAGUES:
            if slug not in scorers:
                held = await _held(lambda s=slug: catalog.scorers(s))
                scorers[slug] = list(held.value) if held is not None else None
                if held is not None:
                    found.reads.keep(held)
            listed = scorers[slug]
            if listed is not None:
                mine = next((s for s in listed if parse(s.person.key) is not None
                             and parse(s.person.key).fd_id == fd_id), None)
                line = copy.scorer_season(slug, mine.goals if mine else None)
        found.players.append(PlayerRow(
            fd_id=fd_id, person=entry.person, club=club, shirt=None, group=entry.group,
            season=line, madrid=False))


async def _read_matches(catalog: Catalog, found: Found) -> None:
    for key in found.asked.matches:
        try:
            view = await _try(found.reads, lambda k=key: catalog.match(k))
        except _Missing:
            found.unread_matches += 1
            continue
        if view is None:
            found.unread_matches += 1
            continue
        if all(m.key != view.value.key for m in found.matches):
            found.matches.append(view.value)


async def read(catalog: Catalog, asked: Asked) -> Found:
    """The view's reads, under its cap (``CAP``), in the order the board shows them: Real
    Madrid first, then the other clubs, then players (no request) and saved matches."""
    now = catalog.now()
    found = Found(asked=asked, now=now, today=derive.cutoff(now))
    ordered = sorted(asked.teams, key=lambda i: (i != MADRID_FD_ID, i))
    with RequestBudget(CAP):
        for fd_id in ordered:
            await _read_club(catalog, found, fd_id)
        await _read_players(catalog, found)
        await _read_matches(catalog, found)
    return found


# ------------------------------------------------------------------ composing


@dataclass
class Composed:
    """One Following view: everything the page and the panel show."""

    found: Found
    clubs: list[ClubCard]
    players: list[PlayerRow]
    matches: list[Match]
    answer: str
    freshness: Freshness
    credits: list[str]
    state: str
    live: bool
    links: ui.Links
    private: bool = False

    @property
    def asked(self) -> Asked:
        return self.found.asked


def _club_order(card: ClubCard) -> tuple:
    # ORDER_LINE: Real Madrid first while followed, then A to Z by name.
    return (not crosswalk.is_madrid(card.ref), fold(card.ref.short or card.ref.name),
            card.ref.key)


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
    lines += [line for line in reads.down if line not in lines]
    if reads.partial:
        lines.append(DEFERRED_LINE)
    checked = min((v.freshness.checked for v in reads.views), default=now.isoformat())
    return Freshness(through=through, checked=checked, lines=tuple(lines),
                     partial=reads.partial)


def _next_up(clubs: Sequence[ClubCard], matches: Sequence[Match], today: date
             ) -> tuple[TeamRef | None, Match] | None:
    """The soonest match to come among the clubs' and the saved matches (by kick-off; a tie
    goes to the club first in the board's order, then to a saved match)."""
    found: list[tuple[str, int, TeamRef | None, Match]] = []
    for n, card in enumerate(clubs):
        upcoming = card.upcoming(today)
        if upcoming is not None:
            found.append((_when(upcoming), n, card.ref, upcoming))
    for match in matches:
        if match.status in _TO_COME and (derive.day_of(match) or today) >= today:
            found.append((_when(match), len(clubs), None, match))
    if not found:
        return None
    _, _, club, match = min(found, key=lambda item: (item[0], item[1]))
    return club, match


def _live(clubs: Sequence[ClubCard], matches: Sequence[Match]) -> Match | None:
    for card in clubs:
        if card.live is not None:
            return card.live
    found = [m for m in matches if m.status in _LIVE]
    return min(found, key=_when) if found else None


def compose(found: Found, *, links: ui.Links, private: bool = False) -> Composed:
    clubs = sorted(found.clubs, key=_club_order)
    players = sorted(found.players, key=lambda p: (fold(p.person.name), p.fd_id))
    matches = sorted(found.matches, key=lambda m: (_when(m), m.key))
    freshness = _merged(found.reads, found.today, found.now)
    live = _live(clubs, matches)
    asof = ui.madrid_clock(freshness.checked) if live is not None else None
    asked = found.asked
    answer = copy.answer([c.ref for c in clubs], club_count=len(clubs) + found.unread_clubs,
                         players=len(players) + found.unfound_players,
                         matches=len(matches) + found.unread_matches, today=found.today,
                         same=crosswalk.same_club,
                         next_up=_next_up(clubs, matches, found.today),
                         live=(live, asof) if live is not None else None,
                         shared=asked.shared,
                         read=not (freshness.partial or found.reads.down))
    used = {credit for view in found.reads.views for credit in view.credits}
    credits = [c for c in CREDIT_ORDER if c in used and c in site_nav.SOURCES]
    shown = [m for card in clubs for m in card.matches] + matches
    state = http.listing_state("team", shown)
    if freshness.partial or found.reads.down:
        state = "degraded"
    return Composed(found=found, clubs=clubs, players=players, matches=matches, answer=answer,
                    freshness=freshness, credits=credits, state=state,
                    live=live is not None, links=links, private=private)


# ------------------------------------------------------------------ markup: a club's card


_READ_ONLY = re.compile(r'<button type="button" class="ui-follow[^"]*" data-follow="[a-z]+"'
                        r"[^>]*>.*?</button>", re.S)


def _read_only(markup: str) -> str:
    """A shared list's markup with every follow star taken out: the view changes nothing on
    this device until "Follow all on this device" (FL-4)."""
    return _READ_ONLY.sub("", markup)


def _instant_text(text: str | None) -> str | None:
    found = _instant(text)
    return found.strftime("%Y-%m-%dT%H:%M:%SZ") if found is not None else None


def _fixture_meta(label: str | None, match: Match, *, until: bool = False) -> str:
    """A fixture's label, day, competition and round, each its own line on a wide card and
    one dotted line on a narrow one: "Next · Sat 28 Nov · La Liga · Matchday 4"; ``until``
    adds the kit's "Starts in 1 day" (a kick-off to come within a week)."""
    day = ui.time_tag(match.kickoff_utc, "day", cls="fl-fixture-day")
    if not day:
        found = derive.day_of(match)
        day = (f'<span class="fl-fixture-day">{e(found.strftime("%a %-d %b"))}</span>'
               if found else "")
    config = BY_SLUG.get(match.competition)
    comp = config.name if config else match.competition
    stage = f"Matchday {match.matchday}" if match.matchday is not None else None
    tag = f'<span class="fl-fixture-label">{e(label)}</span>' if label else ""
    when = _instant_text(match.kickoff_utc) if until and match.status == "TIMED" else None
    soon = (f'<time class="fl-fixture-until" datetime="{when}" data-relative></time>'
            if when else "")
    parts = f'<span class="fl-fixture-comp">{e(comp)}</span>' + (
        f'<span class="fl-fixture-round">{e(stage)}</span>' if stage else "")
    return f'<p class="fl-fixture-meta">{tag}{day}{parts}{soon}</p>'


def _fixture(c: Composed, label: str, match: Match, club: TeamRef | None, kind: str) -> str:
    row = ui.match_row(match, checked=c.freshness.checked, links=c.links,
                       outcome_for=club if kind == "last" else None,
                       followed=not c.asked.shared)
    if c.asked.shared:
        row = _read_only(row)
    named = copy.list_label(label.lower(), club.short) if club else label
    meta = _fixture_meta(label, match, until=kind == "next")
    return (f'<div class="fl-fixture" data-kind="{kind}">{meta}'
            f'<ol class="ui-match-list" aria-label="{e(named)}">{row}</ol></div>')


def _places(c: Composed, card: ClubCard) -> str:
    if not card.places:
        return ""
    items = []
    for slug, row in card.places:
        config = BY_SLUG[slug]
        text = copy.places_words([(slug, row)])[0]
        pos = f"={row.position}" if row.shared else str(row.position)
        suffix = ordinal(row.position)[len(str(row.position)):]
        body = (f'<span class="fl-place-pos" aria-hidden="true">{e(pos)}'
                f'<span class="fl-place-suffix">{e(suffix)}</span></span>'
                f'<span class="fl-place-comp" aria-hidden="true">{e(config.name)}</span>'
                f'<span class="sr-only">{e(text)}</span>')
        href = c.links.competition(slug)
        if href and card.ref.fd_id is not None:
            href += f"?club={card.ref.fd_id}"
        items.append(f'<li><a class="fl-place" href="{e(href)}">{body}</a></li>' if href
                     else f'<li><span class="fl-place">{body}</span></li>')
    return f'<ul class="fl-places" aria-label="League places">{"".join(items)}</ul>'


def _club_card(c: Composed, card: ClubCard) -> str:
    ref = card.ref
    name = ui.club_name(ref, c.links, short=True)
    star = ""
    if not c.asked.shared and ref.fd_id is not None:
        star = ui.follow_button("team", ref.fd_id, ref.short, pressed=True)
    head = (f'<div class="season-hero fl-club-head">{ui.club_plate(ref, 48, hero=True)}'
            f'<div class="fl-club-id"><h3 class="fl-club-name">{name}</h3>'
            f'{_places(c, card)}</div>{star}</div>')
    parts = []
    live = card.live
    upcoming = card.upcoming(c.found.today)
    if live is not None:
        parts.append(_fixture(c, copy.IN_PLAY, live, ref, "live"))
    elif upcoming is not None:
        parts.append(_fixture(c, copy.NEXT, upcoming, ref, "next"))
    last = card.last(c.found.today)
    if last is not None:
        parts.append(_fixture(c, copy.LAST, last, ref, "last"))
    if not card.read:
        parts.append(f'<p class="fl-note">{e(DEFERRED_LINE)}</p>')
    elif live is None and upcoming is None:
        parts.insert(0, f'<p class="fl-note">{e(copy.NO_NEXT)}</p>')
    form = derive.form(ref, card.matches, c.found.today + timedelta(days=1))
    if card.read and form.results:
        parts.append(f'<div class="fl-form"><span class="fl-form-label">{e(copy.FORM)}</span>'
                     f"{ui.form_strip(form)}</div>")
    return (f'<li class="fl-club" data-club="{e(ref.key)}">{head}'
            f'<div class="fl-club-body">{"".join(parts)}</div></li>')


def _clubs(c: Composed) -> str:
    found = c.found
    notes = []
    if found.unread_clubs:
        notes.append(copy.unread_clubs(found.unread_clubs))
    if found.unknown_clubs:
        notes.append(copy.unknown_clubs(found.unknown_clubs))
    note = "".join(f'<p class="fl-note">{e(n)}</p>' for n in notes)
    if not c.clubs and not notes:
        return ""
    cards = "".join(_club_card(c, card) for card in c.clubs)
    count = f' <span class="season-card-meta">{len(c.clubs)}</span>' if c.clubs else ""
    return (f'<section class="fl-clubs" aria-labelledby="fl-clubs-title">'
            f'<div class="season-section-head"><h2 id="fl-clubs-title">{e(copy.CLUBS)}{count}'
            f'</h2></div><ul class="fl-club-list">{cards}</ul>{note}</section>')


# ------------------------------------------------------------------ markup: the side cards


def _card(title: str, body: str, *, cls: str, meta: str = "", ident: str) -> str:
    count = f' <span class="season-card-meta">{e(meta)}</span>' if meta else ""
    return (f'<section class="season-card {cls}" aria-labelledby="{ident}">'
            f'<div class="season-card-head"><h2 id="{ident}">{e(title)}{count}</h2></div>'
            f"{body}</section>")


def _player(c: Composed, row: PlayerRow) -> str:
    mark = str(row.shirt) if row.shirt is not None else (row.group or "—")
    said = (f"Number {row.shirt}" if row.shirt is not None
            else _GROUP_NAMES.get(row.group, "Position not listed"))
    href = c.links.player(row.person, row.club)
    name = (f'<a class="fl-player-name" href="{e(href)}">{e(row.person.name)}</a>' if href
            else f'<span class="fl-player-name">{e(row.person.name)}</span>')
    club = ""
    if row.club is not None:
        club = (f'<span class="fl-player-club">{ui.club_plate(row.club, 24)}'
                f"{ui.club_name(row.club, c.links)}</span>")
    season_line = (f'<span class="fl-player-season">{e(row.season)}</span>' if row.season
                   else "")
    star = ("" if c.asked.shared else
            ui.follow_button("player", row.fd_id, row.person.name, icon=True, pressed=True))
    kind = "shirt" if row.shirt is not None else "group"
    return (f'<li class="fl-player"><span class="fl-player-mark" data-kind="{kind}" '
            f'aria-hidden="true">{e(mark)}</span><span class="sr-only">{e(said)}, </span>'
            f'<span class="fl-player-id">{name}{club}{season_line}</span>{star}</li>')


def _players(c: Composed) -> str:
    if not c.players and not c.found.unfound_players:
        if c.asked.shared:
            return ""
        body = f'<p class="fl-card-note">{e(copy.NO_PLAYERS)}</p>'
        return _card(copy.PLAYERS, body, cls="fl-players", ident="fl-players-title")
    rows = "".join(_player(c, row) for row in c.players)
    note = (f'<p class="fl-card-note">{e(copy.unread_players(c.found.unfound_players))}</p>'
            if c.found.unfound_players else "")
    body = (f'<ol class="fl-player-list">{rows}</ol>' if rows else "") + note
    return _card(copy.PLAYERS, body, cls="fl-players", ident="fl-players-title",
                 meta=str(len(c.players)) if c.players else "")


def _saved(c: Composed) -> str:
    if not c.matches and not c.found.unread_matches:
        return ""
    items = "".join(
        f'<li class="fl-saved-item">{_fixture_meta(None, m)}<ol class="ui-match-list">'
        f"{ui.match_row(m, checked=c.freshness.checked, links=c.links)}</ol></li>"
        for m in c.matches)
    note = (f'<p class="fl-card-note">{e(copy.unread_matches(c.found.unread_matches))}</p>'
            if c.found.unread_matches else "")
    body = (f'<ol class="fl-saved-list" aria-label="{e(copy.SAVED)}">{items}</ol>'
            if items else "") + note
    return _card(copy.SAVED, body, cls="fl-saved", ident="fl-saved-title",
                 meta=str(len(c.matches)) if c.matches else "")



def _manage(c: Composed) -> str:
    if c.asked.shared or c.asked.empty:
        return ""
    items = []
    for card in c.clubs:
        if card.ref.fd_id is None:
            continue
        items.append(f'<li class="fl-manage-item">{ui.club_plate(card.ref, 24)}'
                     f'<span class="fl-manage-name">{e(card.ref.short)}</span>'
                     f'{ui.follow_button("team", card.ref.fd_id, card.ref.short, pressed=True)}'
                     "</li>")
    for row in c.players:
        mark = str(row.shirt) if row.shirt is not None else (row.group or "—")
        items.append(f'<li class="fl-manage-item"><span class="fl-player-mark" '
                     f'aria-hidden="true">{e(mark)}</span>'
                     f'<span class="fl-manage-name">{e(row.person.name)}</span>'
                     f'{ui.follow_button("player", row.fd_id, row.person.name, pressed=True)}'
                     "</li>")
    listed = f'<ul class="fl-manage-list">{"".join(items)}</ul>' if items else ""
    share = share_path(Asked(teams=tuple(card.ref.fd_id for card in c.clubs
                                         if card.ref.fd_id is not None),
                             players=tuple(row.fd_id for row in c.players)))
    actions = ('<div class="fl-manage-actions">'
               + (f'<button type="button" class="ui-btn fl-copy" data-kit-copy="{e(share)}" '
                  f'hidden>{_LINK_ICON}{e(copy.COPY_LIST)}</button>'
                  if share != "/following" else "")
               + f'<button type="button" class="ui-btn ui-btn-ghost fl-clear" data-fl-clear '
               f'hidden>{e(copy.CLEAR_LIST)}</button></div>')
    return (f'<details class="ui-disclosure fl-manage" data-kit-persist="following-manage">'
            f'<summary>{e(copy.MANAGE)}</summary><div class="ui-disclosure-body">'
            f'<p class="fl-card-note">{e(copy.MANAGE_SUMMARY)}</p>{listed}{actions}</div>'
            "</details>")


def _empty(c: Composed) -> str:
    madrid = ("" if MADRID_FD_ID in c.asked.teams else
              f'<button type="button" class="ui-btn ui-btn-primary fl-follow-madrid" '
              f'data-fl-follow-madrid hidden>{e(copy.FOLLOW_MADRID)}</button>')
    search = (f'<form class="fl-search" action="/search" method="get" role="search">'
              f'<label class="sr-only" for="fl-search-q">{e(copy.SEARCH_LABEL)}</label>'
              f'{_SEARCH_ICON}<input class="ui-input" id="fl-search-q" name="q" type="search" '
              f'autocomplete="off" maxlength="60">'
              f'<button type="submit" class="ui-btn">{e(copy.SEARCH_BUTTON)}</button></form>')
    return (f'<div class="ui-empty fl-empty">{_STAR}<p class="fl-empty-line">{e(copy.EMPTY)}'
            f'</p><p class="fl-empty-hint">{e(copy.EMPTY_HINT)}</p>{search}{madrid}</div>')


def board(c: Composed) -> str:
    """The board: what the page shows of the list, one element (the panel's whole reply, and
    the element the kit polls while a match on it is in play)."""
    asked = c.asked
    query = asked.query() if (asked.custom or asked.shared) else "teams=86"
    attrs = f' data-fl-query="{e(query)}"'
    if asked.shared:
        attrs += " data-fl-shared"
    if c.live:
        poll = PANEL + "?" + query + ("&shared=1" if asked.shared else "")
        attrs += f' data-live data-poll="{e(poll)}" data-poll-ms="{POLL_MS}"'
    carriers = (f'<template data-fl-answer>{e(c.answer)}</template>'
                f'<template data-fl-freshness>{ui.freshness_line(c.freshness, delay=c.live)}'
                "</template>")
    if asked.empty:
        body = _empty(c)
    else:
        side = _players(c) + _saved(c) + _manage(c)
        clubs = _clubs(c)
        if clubs:
            body = f'<div class="fl-grid">{clubs}<div class="fl-side">{side}</div></div>'
        else:
            # No club: the players and saved matches take the wide column, and the one line
            # about clubs the narrow one.
            body = (f'<div class="fl-grid" data-clubs="none"><div class="fl-side">{side}</div>'
                    f"{_no_clubs(c)}</div>")
    names = [site_nav.SOURCES[s].name for s in c.credits if s in site_nav.SOURCES]
    sources = copy.sources_line(names) if asked.custom and names else None
    foot = (ui.order_line(copy.ORDER_LINE) if not asked.empty else "") + (
        f'<p class="fl-privacy">{e(copy.SHARED_LINE if asked.shared else copy.PRIVACY_LINE)}'
        "</p>") + (f'<p class="fl-sources">{e(sources)}</p>' if sources else "")
    return (f'<div class="fl-board" id="fl-board"{attrs}>{carriers}{body}'
            f'<div class="fl-foot">{foot}</div></div>')


def _no_clubs(c: Composed) -> str:
    if c.asked.shared:
        return ""
    return _card(copy.CLUBS, f'<p class="fl-card-note">{e(copy.NO_CLUBS)}</p>',
                 cls="fl-clubs-none", ident="fl-clubs-title")


# ------------------------------------------------------------------ the page


def _about(c: Composed) -> list[str]:
    lines = [*copy.ABOUT, copy.ORDER_LINE, copy.PRIVACY_LINE, copy.LACKS]
    names = [site_nav.SOURCES[s].name for s in c.credits if s in site_nav.SOURCES]
    if names:
        lines.append("Sources used on this page: " + listing(names) + ".")
    return lines


def _actions(c: Composed) -> str:
    if not c.asked.shared:
        return ""
    teams = ",".join(str(v) for v in c.asked.teams)
    players = ",".join(str(v) for v in c.asked.players)
    return (f'<button type="button" class="ui-btn ui-btn-primary fl-follow-all" '
            f'data-fl-follow-all data-teams="{e(teams)}" data-players="{e(players)}" hidden>'
            f'{e(copy.FOLLOW_ALL)}</button>'
            f'<a class="ui-btn fl-open-mine" href="/following">{e(copy.OPEN_MINE)}</a>')


def slots(c: Composed) -> dict[str, str]:
    """The template's slots, in its order."""
    shared = c.asked.shared
    return {
        "scope": (f'<p class="page-scope">{e(copy.SHARED_SCOPE)}</p>' if shared else ""),
        "title": e(copy.SHARED_TITLE if shared else copy.TITLE),
        "answer": e(c.answer),
        "actions": _actions(c),
        "controls": "",
        "primary": (f'<div class="fl-list" id="fl-list" data-following-panel="{PANEL}"'
                    f' aria-live="polite">{board(c)}</div>'),
        "tabs": "",
        "freshness": ui.freshness_line(c.freshness, delay=c.live),
        "about": ui.about(_about(c)),
    }


def _sources(c: Composed, catalog: Catalog) -> list[str]:
    """The footer's credits: the sources this view used, and football-data.org wherever the
    app reads it (the board a reader's list puts in place of this one is football-data.org's
    data, and its credit is the footer's, PLAN P0 root step)."""
    found = list(c.credits)
    if catalog.football is not None and "football_data_org" not in found:
        found.insert(0, "football_data_org")
    return [s for s in CREDIT_ORDER if s in found and s in site_nav.SOURCES]


async def _view(request: Request, asked: Asked) -> Composed:
    context = season(request)
    found = await read(context.catalog, asked)
    return compose(found, links=context.links, private=context.private)


@router.get("/following", response_class=HTMLResponse)
async def following_page(request: Request) -> Response:
    """Following: the default list (Real Madrid) in the HTML, the same for every reader; a
    shared list where the address names one (read-only)."""
    context = season(request)
    asked = parse_page(request.query_params)
    wanted = page_pairs(asked)
    if list(request.query_params.multi_items()) != wanted:
        target = "/following" + ("?" + "&".join(f"{k}={v}" for k, v in wanted)
                                 if wanted else "")
        return canon.permanent(target, private=context.private)
    composed = await _view(request, asked)
    canonical = share_path(asked) if asked.shared else "/following"
    page = site_nav.page(request, PAGE, slots=slots(composed), description=composed.answer,
                         sources=_sources(composed, context.catalog), canonical=canonical)
    return http.html(page, composed.state, private=context.private)


@router.get(PANEL, response_class=HTMLResponse)
async def following_panel(request: Request) -> Response:
    """The board for a reader's own list (``teams``, ``players``, ``matches``): one cacheable
    GET, never personalised beyond its query (FL-2)."""
    context = season(request)
    asked = parse_panel(request.query_params)
    composed = await _view(request, asked)
    state = "following_data" if composed.state == "team" else composed.state
    return http.html(board(composed), state, api=True, private=context.private)


# ------------------------------------------------------------------ the matchday squad


@dataclass(frozen=True)
class NamedList:
    """One Real Madrid player's list of the matches football-data.org names him for, as held:
    the football-data.org ids of those matches in the season, how many the list holds, and
    when it was read."""

    person: PersonRef
    fd_id: int
    matches: frozenset[int]
    count: int
    checked: str | None


@dataclass(frozen=True)
class MatchdaySquad:
    """Real Madrid's matchday squad for one match, or the line that withholds it."""

    shown: bool
    named: tuple[Person, ...]
    not_named: tuple[Person, ...]
    unjoined: tuple[Person, ...]
    checks: tuple[tuple[int, bool], ...]
    failed: int | None
    line: str | None
    goals: tuple[tuple[int, int], ...] = ()
    """Each named Real Madrid scorer's goals in this match (football-data.org id, count), in
    the order of the squad: Wikipedia's report, own goals left out."""


def _instant(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value.astimezone(UTC) if value.tzinfo is not None else None


def covers(match: Match) -> bool:
    """A match the matchday squad is worked out for: Real Madrid's, finished, in La Liga or
    the Champions League (the competitions football-data.org lists a player's matches in),
    with a football-data.org id."""
    return (match.status == "FINISHED" and match.fd_id is not None
            and match.competition in SQUAD_COMPETITIONS
            and (crosswalk.is_madrid(match.home) or crosswalk.is_madrid(match.away)))


async def read_named(catalog: Catalog, facts: MadridFacts | None, match: Match
                     ) -> dict[int, NamedList] | None:
    """Each Real Madrid player's list of matches, only where held (no request: the warm run
    reads them). ``None`` where the match is not one the squad is worked out for, or
    football-data.org is not read; a player whose list is not held is left out (check 1)."""
    if facts is None or not covers(match) or catalog.football is None:
        return None
    since = date(season_start(derive.day_of(match) or catalog.today()), 7, 1)
    found: dict[int, NamedList] = {}
    for person in facts.people:
        if person.fd_id is None:
            continue
        with RequestBudget(0):
            try:
                view = await catalog.named(person.ref.key)
            except FeedError:
                continue
        if view.missing or view.freshness.partial:
            continue
        ids = set()
        for row in view.value:
            parsed = parse(row.match)
            day = row.match[-10:]
            if parsed is None or parsed.fd_id is None:
                continue
            try:
                if date.fromisoformat(day) < since:
                    continue
            except ValueError:
                pass
            ids.add(parsed.fd_id)
        stamps = [ref.checked for row in view.value for ref in row.sources if ref.checked]
        checked = min(stamps) if stamps else view.freshness.checked
        found[person.fd_id] = NamedList(person=person.ref, fd_id=person.fd_id,
                                        matches=frozenset(ids), count=len(view.value),
                                        checked=checked)
    return found


def _fd_of(key: str | None) -> int | None:
    parsed = parse(key) if key else None
    return parsed.fd_id if parsed is not None else None


def _squad_order(person: Person) -> tuple:
    group = person.group if person.group in _GROUPS else None
    return (_GROUPS.index(group), person.shirt is None, person.shirt or 0, fold(person.ref.name),
            person.ref.key)


def matchday_squad(match: Match, facts: MadridFacts | None, lists: dict[int, NamedList] | None,
                   *, appeared: Sequence[Appearance] = (), fd_on: bool = True
                   ) -> MatchdaySquad | None:
    """PR 6.2's matchday squad and its checks (``following_copy.CHECKS``) for ``match``.
    ``None`` where the match is not one it is worked out for (``covers``); withheld, with its
    line and the first check not met, unless every check holds. ``appeared`` is Wikipedia's
    appearances in this match (the revisions' grid), for check 5."""
    if not covers(match) or facts is None:
        return None
    if not fd_on:
        return MatchdaySquad(False, (), (), (), (), None, NO_NAMED)
    lists = lists or {}
    people = list(facts.people)
    joined = [p for p in people if p.fd_id is not None]
    kickoff = _instant(match.kickoff_utc)
    # 1. Every player's list read whole, three hours or more after kick-off.
    first = bool(joined) and kickoff is not None and all(
        p.fd_id in lists and lists[p.fd_id].count < PERSON_MATCHES_LIMIT
        and (_instant(lists[p.fd_id].checked) or datetime.min.replace(tzinfo=UTC))
        >= kickoff + SETTLE for p in joined)
    named_ids = {p.fd_id for p in joined if p.fd_id in lists
                 and match.fd_id in lists[p.fd_id].matches}
    named = sorted((p for p in joined if p.fd_id in named_ids), key=_squad_order)
    # 2. Between 11 and 23 named.
    second = SQUAD_SIZE[0] <= len(named) <= SQUAD_SIZE[1]
    # 3. Every Real Madrid goal named in Wikipedia's report, and each scorer named.
    madrid_side = "home" if crosswalk.is_madrid(match.home) else "away"
    keys = {match.key, *match.legacy_keys}
    boxed = any(m.key in keys or keys & set(m.legacy_keys) for m in facts.article.matches)
    goals = [g for g in facts.article.goals if g.match in keys and g.side == madrid_side]
    madrid_goals = getattr(match.result, madrid_side)
    third = (boxed and madrid_goals is not None and len(goals) == madrid_goals
             and all(g.own_goal or _fd_of(g.scorer_key) in named_ids for g in goals))
    # 4. Named for at least as many league and Champions League matches as he appeared in.
    apps: dict[str, int] = {}
    for line in facts.article.lines:
        if line.competition in SQUAD_COMPETITIONS and line.appearances is not None:
            apps[line.person.key] = apps.get(line.person.key, 0) + line.appearances
    fourth = True
    for person in people:
        played = apps.get(person.ref.key, 0)
        if person.fd_id is None:
            fourth = fourth and played == 0
        elif person.fd_id in lists:
            fourth = fourth and len(lists[person.fd_id].matches) >= played
        else:
            fourth = False
    # 5. Every player Wikipedia's revisions record as appearing is named.
    fifth = all(row.state != "appeared" or _fd_of(row.person.key) in named_ids
                for row in appeared)
    checks = ((1, first), (2, second), (3, third), (4, fourth), (5, fifth))
    failed = next((n for n, ok in checks if not ok), None)
    if failed is not None:
        return MatchdaySquad(False, (), (), (), checks, failed, copy.SQUAD_WITHHELD)
    not_named = sorted((p for p in joined if p.fd_id not in named_ids), key=_squad_order)
    unjoined = tuple(p for p in people if p.fd_id is None)
    scored: dict[int, int] = {}
    for goal in goals:
        found = _fd_of(goal.scorer_key)
        if not goal.own_goal and found is not None:
            scored[found] = scored.get(found, 0) + 1
    tally = tuple((p.fd_id, scored[p.fd_id]) for p in named if p.fd_id in scored)
    return MatchdaySquad(True, tuple(named), tuple(not_named), unjoined, checks, None, None,
                         tally)
