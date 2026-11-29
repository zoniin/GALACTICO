"""The season pages' shared components, written once on the server (PLAN 3.1, PR 7.1).

Every function returns escaped HTML for one component of ``web/season/season-components.css``.
A view composes a page from these and its own parts; the browser inserts the result and never
writes a football sentence or sorts (R10). Every upstream string (a club's or a player's name,
a referee, a ground) is escaped here, because three external APIs supply them and none is
trusted. A value that is already markup is a ``Markup`` (a ``str`` the functions pass through
unescaped); nothing else is.

Licence: no component draws a crest, an emblem, a flag or a photo, and none takes an image URL.
A club is its plate (PR 4.1): its three-letter code on a neutral surface, ``aria-hidden``, with
the club's name always in text beside it. Gold (``--selected``) belongs to the selected subject
only: a standings row the URL selects carries ``data-selected``, and nothing else here does.

**The class vocabulary** (the sheet styles these and nothing else of this module):

- ``ui-club``, with one size class ``ui-club-24|32|48|72|96`` and ``ui-club-hero`` on the hero
  card. The text is the plate. ``ui-club-name`` is a club's name beside it (a link where a team
  page exists).
- ``ui-status[data-status=<FD status>]``: ``ui-status-dot`` (in play and paused only),
  ``ui-status-label``, ``ui-status-time`` (a kick-off), ``ui-status-asof`` ("as of 20:41"),
  ``ui-status-until`` (the browser's "Starts in …", empty in the HTML). ``data-header`` marks the
  match header's longer wording.
- ``ui-match-list`` (``ol``) of ``ui-match-row`` (``li``, ``data-status``, ``data-match``,
  ``data-home``, ``data-away``, ``data-competition``, ``data-followed``). Inside:
  ``ui-match-row-link`` (the row's one link, to the match), ``ui-match-row-when`` (the status
  column), two ``ui-match-row-team[data-side=home|away]`` (``data-won`` on the winner), each
  with a plate, ``ui-match-row-name`` and ``ui-match-row-goals``, and ``ui-match-row-sep``
  between them (``aria-hidden``); then the row's ``ui-follow`` star. DOM order is status, home,
  separator, away, so the phone's two lines and the desktop's one line are both grid layouts
  of the same children (``display: contents`` on the team spans for the desktop line).
- ``ui-match-card`` (an ``a``): ``ui-match-card-team[data-side]`` with a plate,
  ``ui-match-card-name`` and ``ui-match-card-goals``, then a ``ui-status``.
- ``ui-form`` (``ol``) of ``ui-form-chip[data-outcome=W|D|L]``; ``ui-form-none`` when there is
  no result; ``ui-form-mini[data-outcome]`` in a table's Form column.
- ``ui-standings[data-mode=full|snippet]``: a ``ui-table-wrap`` holding
  ``table.ui-table.ui-standings-table``; every cell has ``data-col`` (``pos``, ``club``, ``p``,
  ``w``, ``d``, ``l``, ``gf``, ``ga``, ``gd``, ``pts``, ``form``) for the phone's column rules
  (PR 4.5); a row has ``data-club``, and ``data-highlight`` (bold, ``--surface-3``),
  ``data-selected`` (gold) and ``data-zone`` where they apply; ``ui-standings-legend`` and
  ``ui-order`` follow the table.
- ``ui-fact-list`` (``dl``) of ``ui-fact`` (``div``: ``dt`` and ``dd``).
- ``ui-follow`` (``button``, ``aria-pressed``, ``data-follow``, ``data-follow-id``):
  ``ui-follow-star`` (svg) and ``ui-follow-label`` (``data-on``/``data-off`` hold "Following"
  and "Follow" for the kit). ``ui-follow-icon`` is the 44 px icon-only variant.
- ``page-freshness``: ``page-freshness-part`` spans with ``page-freshness-sep`` between.
- ``ui-next-match`` (an ``a``): ``ui-next-match-eyebrow``, ``ui-next-match-teams`` (two
  ``ui-next-match-team``), ``ui-next-match-when``, ``ui-next-match-venue``.
- ``ui-leader-list`` (``ol``) of ``ui-leader`` (``data-highlight``): ``ui-leader-pos``,
  ``ui-leader-who`` (``ui-leader-name``, ``ui-leader-club``), ``ui-leader-value``
  (``ui-leader-num``, ``ui-leader-unit``), ``ui-leader-extra``; ``ui-leader-legend``.
- ``ui-order`` (a list's declared order), ``ui-attribution`` (football-data.org's credit),
  ``page-about`` (the "About these numbers" disclosure, a ``ui-disclosure``), and the existing
  ``ui-callout``, ``ui-empty`` and ``ui-btn``.

**Times.** Every time is a ``<time datetime="<UTC instant>">`` whose text is the Madrid wall
clock (the first view without JS); ``data-local`` asks the kit to rewrite it in the reader's
zone: ``time`` ("21:00"), ``day`` ("Sat 28 Nov") or ``day-time`` ("Sat 28 Nov · 21:00").
``data-relative`` asks it for a relative time ("in 3 h"), and the element is empty here.
"""

from __future__ import annotations

import html
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from ..kickoff import from_utc
from . import crosswalk
from .competitions import BY_SLUG
from .derive import Form, outcome
from .keys import parse
from .model import Freshness, Match, PersonRef, ScorerLine, StandingRow, Table, TeamRef

__all__ = [
    "Markup", "Links", "NO_LINKS", "EVERY_LINK", "PLATE_SIZES", "STATUS_WORDS",
    "HEADER_WORDS", "ACCESSIBLE_WORDS", "FD_ATTRIBUTION", "DELAY_LINE", "NONE_RECORDED",
    "UNAVAILABLE", "e", "madrid_clock", "madrid_day_text", "time_tag", "club_plate",
    "club_name", "status", "match_row", "match_list", "match_card", "form_strip", "form_mini",
    "standings", "fact_list", "follow_button", "freshness_line", "next_match", "leader_list",
    "order_line", "attribution", "unavailable", "empty", "about",
]


class Markup(str):
    """HTML this module (or a view) has already written and escaped: passed through as is."""


def e(value: object) -> str:
    """``value`` escaped for text and attributes, or passed through where it is ``Markup``."""
    if isinstance(value, Markup):
        return value
    return html.escape(str(value), quote=True)


FD_ATTRIBUTION = "Football data provided by the Football-Data.org API"
"""football-data.org's terms (7.1): verbatim wherever its data shows."""
DELAY_LINE = "Results can take an hour or more to appear after full time."
"""The fixed delay line, until the live watch measures the delay (PR 1.2)."""
NONE_RECORDED = "— none recorded by the source"
"""The legend of a missing count (R8): "—" is shown, never 0."""
UNAVAILABLE = "{source} can’t be reached right now. Try again in a few minutes."
"""The unavailable state (PR 5.2), with the source's name."""


# ------------------------------------------------------------------ where links go


@dataclass(frozen=True)
class Links:
    """Which entity pages the serving app answers, so a component links only to a page that
    exists (a link to a page the app does not serve would be a 404). The season routes work it
    out once per app (``routes.links``); the default links nothing."""

    matches: bool = False
    teams: bool = False
    players: bool = False
    competitions: bool = False

    def match(self, match: Match) -> str | None:
        return f"/matches/{match.key}" if self.matches else None

    def team(self, ref: TeamRef, competition: str | None = None) -> str | None:
        """A club's page, where one exists: a football-data.org club, Real Madrid, or a club
        of a competition the free feeds carry. A cup opponent known only from Real Madrid's
        season article has none, and is plain text (MH-8)."""
        if not self.teams:
            return None
        if ref.fd_id is not None or crosswalk.is_madrid(ref):
            return f"/teams/{ref.key}"
        config = BY_SLUG.get(competition or "")
        if config is not None and not config.madrid_only:
            return f"/teams/{ref.key}"
        return None

    def player(self, person: PersonRef, team: TeamRef | None = None) -> str | None:
        """A player's page, where one exists: a football-data.org player, or a Real Madrid
        player (the squad list's). Another club's player with no id has none."""
        if not self.players:
            return None
        parsed = parse(person.key)
        if parsed is None:
            return None
        if parsed.fd_id is not None or (team is not None and crosswalk.is_madrid(team)):
            return f"/players/{person.key}"
        return None

    def competition(self, slug: str) -> str | None:
        return f"/competitions/{slug}" if self.competitions and slug in BY_SLUG else None


NO_LINKS = Links()
EVERY_LINK = Links(matches=True, teams=True, players=True, competitions=True)


def _a(href: str | None, body: str, cls: str, **attrs: str | None) -> str:
    extra = "".join(f' {name.replace("_", "-")}="{e(value)}"' for name, value in attrs.items()
                    if value is not None)
    if href is None:
        return f'<span class="{cls}"{extra}>{body}</span>'
    return f'<a class="{cls}" href="{e(href)}"{extra}>{body}</a>'


# ------------------------------------------------------------------ times

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _instant(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value.astimezone(UTC) if value.tzinfo is not None else None


def _utc(instant: datetime) -> str:
    return instant.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def madrid_clock(text: str | None) -> str | None:
    """The Madrid wall-clock time of an ISO instant, "21:00"; ``None`` for no instant."""
    instant = _instant(text)
    return None if instant is None else from_utc(instant, "CET").strftime("%H:%M")


def madrid_day_text(text: str | None) -> str | None:
    """The Madrid day of an ISO instant, "Sat 28 Nov"; ``None`` for no instant."""
    instant = _instant(text)
    if instant is None:
        return None
    local = from_utc(instant, "CET")
    return f"{_DAYS[local.weekday()]} {local.day} {_MONTHS[local.month - 1]}"


def time_tag(text: str | None, form: str = "time", *, cls: str | None = None) -> str:
    """A ``<time>`` of the instant ``text``: Madrid's wall clock in the HTML, the reader's zone
    once the kit has run (``form``: ``time``, ``day`` or ``day-time``). Empty for no instant."""
    instant = _instant(text)
    if instant is None:
        return ""
    clock, day = madrid_clock(text), madrid_day_text(text)
    shown = {"time": clock, "day": day, "day-time": f"{day} · {clock}"}.get(form)
    if shown is None:
        raise ValueError(f"{form!r} is not a time form")
    attr = f' class="{cls}"' if cls else ""
    return f'<time{attr} datetime="{_utc(instant)}" data-local="{form}">{e(shown)}</time>'


def _until(text: str | None, cls: str) -> str:
    instant = _instant(text)
    if instant is None:
        return ""
    return f'<time class="{cls}" datetime="{_utc(instant)}" data-relative></time>'


# ------------------------------------------------------------------ the club plate

PLATE_SIZES = (24, 32, 48, 72, 96)
"""PR 4.1: match rows; tables and lists; cards and the phone's match header; the desktop's
match header; the team page's hero."""


def club_plate(ref: TeamRef, size: int = 24, *, hero: bool = False) -> str:
    """A club's plate: its code in the display face, hidden from assistive technology (the
    name is always in text beside it). ``hero`` takes the hero card's roles."""
    if size not in PLATE_SIZES:
        raise ValueError(f"{size!r} is not a plate size; sizes are {PLATE_SIZES}")
    cls = f"ui-club ui-club-{size}" + (" ui-club-hero" if hero else "")
    return f'<span class="{cls}" aria-hidden="true">{e(ref.plate)}</span>'


def club_name(ref: TeamRef, links: Links = NO_LINKS, *, competition: str | None = None,
              short: bool = True) -> str:
    """A club's name in text, linked to its page where one exists."""
    return _a(links.team(ref, competition), e(ref.short if short else ref.name),
              "ui-club-name")


# ------------------------------------------------------------------ status

STATUS_WORDS: dict[str, str] = {
    "SCHEDULED": "TBC", "IN_PLAY": "In play", "PAUSED": "Paused", "FINISHED": "FT",
    "POSTPONED": "Postponed", "SUSPENDED": "Suspended", "CANCELLED": "Cancelled",
    "AWARDED": "Awarded",
}
"""A row's status words (PR 4.4); a TIMED row shows its kick-off instead."""
HEADER_WORDS: dict[str, str] = {
    "SCHEDULED": "Time to be confirmed", "IN_PLAY": "In play", "PAUSED": "Paused",
    "FINISHED": "Full time", "POSTPONED": "Postponed, as the source reports",
    "SUSPENDED": "Suspended, as the source reports",
    "CANCELLED": "Cancelled, as the source reports", "AWARDED": "Awarded, as the source reports",
}
"""The match header's status words (PR 4.4)."""
ACCESSIBLE_WORDS: dict[str, str] = {
    "TIMED": "Kick-off", "SCHEDULED": "Time to be confirmed", "FINISHED": "Full time",
}
"""What a screen reader hears in place of a short visible word."""
_DURATION_ROW = {"EXTRA_TIME": ("AET", "After extra time"),
                 "PENALTY_SHOOTOUT": ("Pens", "On penalties")}
_DURATION_HEADER = {"EXTRA_TIME": "After extra time", "PENALTY_SHOOTOUT": "On penalties"}
_LIVE = frozenset({"IN_PLAY", "PAUSED"})
_WITH_RESULT = frozenset({"IN_PLAY", "PAUSED", "FINISHED", "AWARDED"})


def _asof(checked: str | None) -> str:
    tag = time_tag(checked)
    return f'<span class="ui-status-asof">as of {tag}</span>' if tag else ""


def status(match: Match, checked: str | None = None, *, header: bool = False) -> str:
    """A match's status (PR 4.4): a row's short form, or the match header's (``header``).

    In play and paused carry the dot and "as of" the time ``checked`` (the snapshot's), and
    no minute: the free feed carries none. "Paused" never reads "Half-time" (P-D4)."""
    state = match.status
    attrs = f' data-status="{e(state)}"' + (" data-header" if header else "")
    parts: list[str] = []
    if state in _LIVE:
        parts.append('<span class="ui-status-dot" aria-hidden="true"></span>')
        parts.append(f'<span class="ui-status-label">{STATUS_WORDS[state]}</span>')
        asof = _asof(checked)
        if asof:
            parts.append((" · " if header else " ") + asof)
    elif state == "TIMED":
        form = "day-time" if header else "time"
        tag = time_tag(match.kickoff_utc, form, cls="ui-status-time")
        if tag:
            parts.append(f'<span class="sr-only">{ACCESSIBLE_WORDS["TIMED"]} </span>{tag}')
            if header:
                parts.append(" " + _until(match.kickoff_utc, "ui-status-until"))
        else:
            parts.append(f'<span class="ui-status-label">{HEADER_WORDS["SCHEDULED"]}</span>')
    elif state == "SCHEDULED":
        if header:
            day = time_tag(match.kickoff_utc, "day", cls="ui-status-time")
            # The comma stays with its words: the status is a flex row, and a bare ", " would
            # be an item of its own, spaced off the words it follows.
            comma = "," if day else ""
            parts.append(f'<span class="ui-status-label">{HEADER_WORDS[state]}{comma}</span>')
            if day:
                parts.append(f" {day}")
        else:
            parts.append(f'<span class="ui-status-label" aria-hidden="true">TBC</span>'
                         f'<span class="sr-only">{ACCESSIBLE_WORDS[state]}</span>')
    elif state == "FINISHED":
        if header:
            words = _DURATION_HEADER.get(match.duration or "", HEADER_WORDS[state])
            parts.append(f'<span class="ui-status-label">{words}</span>')
        else:
            short, said = _DURATION_ROW.get(match.duration or "",
                                            ("FT", ACCESSIBLE_WORDS["FINISHED"]))
            parts.append(f'<span class="ui-status-label" aria-hidden="true">{short}</span>'
                         f'<span class="sr-only">{said}</span>')
    else:
        words = (HEADER_WORDS if header else STATUS_WORDS)[state]
        parts.append(f'<span class="ui-status-label">{words}</span>')
    return f'<span class="ui-status"{attrs}>{"".join(parts)}</span>'


def _goals(match: Match, side: str) -> int | None:
    if match.status not in _WITH_RESULT:
        return None
    return getattr(match.result, side)


def _winner(match: Match) -> str | None:
    if match.status not in ("FINISHED", "AWARDED"):
        return None
    home, away = match.result.home, match.result.away
    if match.winner == "HOME_TEAM" or (match.winner is None and home is not None
                                       and away is not None and home > away):
        return "home"
    if match.winner == "AWAY_TEAM" or (match.winner is None and home is not None
                                       and away is not None and away > home):
        return "away"
    return None


# ------------------------------------------------------------------ the match row


def _row_team(match: Match, side: str, won: str | None) -> str:
    ref: TeamRef = getattr(match, side)
    goals = _goals(match, side)
    mark = " data-won" if won == side else ""
    # The kit fades in a count a poll changed ([data-kit-key], PL 6.2).
    count = (f'<span class="ui-match-row-goals" data-kit-key="{e(match.key)}:{side}">'
             f'{goals}</span>' if goals is not None else "")
    return (f'<span class="ui-match-row-team" data-side="{side}"{mark}>{club_plate(ref, 24)}'
            f'<span class="ui-match-row-name">{e(ref.short)}</span>{count}</span>')


def match_row(match: Match, *, checked: str | None = None, followed: bool = False,
              links: Links = NO_LINKS, outcome_for: TeamRef | None = None) -> str:
    """One match as a list row (PR 4.5, 7.1): its status column, both clubs with their plates
    and goals, and its follow star. The row is one link, to the match page where the app
    serves it; the clubs' names inside it are text (a link may not hold another, and a phone
    needs one 44 px target per row). ``checked`` is the snapshot's time, shown on an in-play
    row; ``followed`` marks the row as the default follow list's (the browser applies the
    reader's own). ``outcome_for`` puts that club's result letter (``derive.outcome``: W, D
    or L, its word for a screen reader) in the status column, where the result counts (PR
    6.5's "Results carry W/D/L chips"; a club's or a player's matches)."""
    won = _winner(match)
    has_result = _goals(match, "home") is not None and _goals(match, "away") is not None
    letter = outcome(outcome_for, match) if outcome_for is not None else None
    chip = (f'<span class="ui-outcome" data-outcome="{letter}"><span aria-hidden="true">'
            f'{letter}</span><span class="sr-only">{_OUTCOME_WORDS[letter]}, </span></span>'
            if letter else "")
    body = (f'<span class="ui-match-row-when">{chip}{status(match, checked)}</span>'
            f'{_row_team(match, "home", won)}'
            f'<span class="ui-match-row-sep" aria-hidden="true">{"–" if has_result else "v"}'
            f'</span>{_row_team(match, "away", won)}')
    link = _a(links.match(match), body, "ui-match-row-link")
    star = follow_button("match", match.key, f"{match.home.short} v {match.away.short}",
                         icon=True)
    attrs = (f' data-match="{e(match.key)}" data-status="{e(match.status)}"'
             f' data-competition="{e(match.competition)}" data-home="{e(match.home.key)}"'
             f' data-away="{e(match.away.key)}"' + (" data-followed" if followed else ""))
    return f'<li class="ui-match-row"{attrs}>{link}{star}</li>'


def match_list(matches: Iterable[Match], *, checked: str | None = None,
               followed: Iterable[str] = (), links: Links = NO_LINKS,
               label: str | None = None) -> str:
    """Rows in the order given (the view's declared order: this function never sorts).
    ``followed`` holds club keys of the default follow list."""
    keys = frozenset(followed)
    rows = "".join(match_row(m, checked=checked, links=links,
                             followed=m.home.key in keys or m.away.key in keys)
                   for m in matches)
    named = f' aria-label="{e(label)}"' if label else ""
    return f'<ol class="ui-match-list"{named}>{rows}</ol>'


def match_card(match: Match, *, checked: str | None = None, links: Links = NO_LINKS) -> str:
    """A compact card for the "In play now" strip and the builder: both clubs, their goals and
    the status."""
    def side(name: str) -> str:
        ref: TeamRef = getattr(match, name)
        goals = _goals(match, name)
        count = (f'<span class="ui-match-card-goals" data-kit-key="{e(match.key)}:{name}">'
                 f'{goals}</span>' if goals is not None else "")
        return (f'<span class="ui-match-card-team" data-side="{name}">{club_plate(ref, 24)}'
                f'<span class="ui-match-card-name">{e(ref.short)}</span>{count}</span>')

    body = side("home") + side("away") + status(match, checked)
    return _a(links.match(match), body, "ui-match-card", data_status=match.status,
              data_match=match.key)


# ------------------------------------------------------------------ form

_OUTCOME_WORDS = {"W": "Won", "D": "Drew", "L": "Lost"}


def form_strip(form: Form, *, label: str | None = None) -> str:
    """A club's last results, oldest first (``derive.form``): one chip per result with its
    letter and its sentence ("Won 3–1 v Norte"). Fewer chips than asked where the rows hold
    fewer: the true count, never padded."""
    if not form.results:
        return '<p class="ui-form-none">No earlier result in the sources.</p>'
    chips = []
    for result in reversed(form.results):
        other = result.match.away if result.venue == "home" else result.match.home
        said = (f"{_OUTCOME_WORDS[result.outcome]} {result.goals_for}–{result.goals_against}"
                f" v {other.short}")
        chips.append(f'<li class="ui-form-chip" data-outcome="{result.outcome}">'
                     f'<span aria-hidden="true">{result.outcome}</span>'
                     f'<span class="sr-only">{e(said)}</span></li>')
    count = len(form.results)
    named = label or (f"Last {count} {'result' if count == 1 else 'results'}, oldest first")
    return f'<ol class="ui-form" aria-label="{e(named)}">{"".join(chips)}</ol>'


def form_mini(outcomes: Sequence[str]) -> str:
    """A table row's form letters, oldest first (``StandingRow.form``)."""
    if not outcomes:
        return '<span class="ui-form-mini-none">—</span>'
    return "".join(f'<span class="ui-form-mini" data-outcome="{e(o)}">{e(o)}</span>'
                   for o in outcomes)


# ------------------------------------------------------------------ standings

_FULL = ("pos", "club", "p", "w", "d", "l", "gf", "ga", "gd", "pts", "form")
_SNIPPET = ("pos", "club", "p", "gd", "pts")
_HEADS = {"pos": ("Pos", "Position"), "club": ("Club", None), "p": ("P", "Played"),
          "w": ("W", "Won"), "d": ("D", "Drawn"), "l": ("L", "Lost"),
          "gf": ("GF", "Goals for"), "ga": ("GA", "Goals against"),
          "gd": ("GD", "Goal difference"), "pts": ("Pts", "Points"), "form": ("Form", None)}


def _signed(value: int) -> str:
    return f"+{value}" if value > 0 else ("0" if value == 0 else f"−{-value}")


def _window(rows: Sequence[StandingRow], highlight: frozenset[str], around: int
            ) -> Sequence[StandingRow]:
    marked = [n for n, row in enumerate(rows) if row.team.key in highlight]
    if not marked:
        return rows[:2 * around + 1]
    start = max(0, min(marked[0] - around, len(rows) - (2 * around + 1)))
    return rows[start:start + 2 * around + 1]


def standings(table: Table, *, mode: str = "full", highlight: Iterable[str] = (),
              selected: str | None = None, links: Links = NO_LINKS,
              zones: Mapping[int, str] | None = None,
              legend: Sequence[tuple[str, str]] = (), caption: str | None = None,
              around: int = 2) -> str:
    """A table (PR 6.4, 7.1) in the source's own order: positions as the reply has them, a
    shared one as "=7" (ties stay ties). ``mode="snippet"`` shows the highlighted club and
    ``around`` places either side, with Pos, Club, P, GD and Pts. ``highlight`` (club keys)
    is bold on ``--surface-3``; ``selected`` (the club the URL selects) is the gold row.
    ``zones`` maps a position to a zone id (``advance``, ``playoff``, ``relegation-playoff``,
    ``relegation``) and ``legend`` lists (zone id, label) in the order the legend prints
    them. The Form column is left out where no row's form is known. The table's own order
    line follows it."""
    if mode not in ("full", "snippet"):
        raise ValueError(f"{mode!r} is not a standings mode")
    marked = frozenset(highlight)
    columns = _FULL if mode == "full" else _SNIPPET
    if not any(row.form for row in table.rows):
        # A column that would hold only dashes is left out: no row's form is known.
        columns = tuple(col for col in columns if col != "form")
    rows = table.rows if mode == "full" else _window(table.rows, marked, around)
    zones = zones or {}
    head = "".join(
        f'<th scope="col" data-col="{col}">'
        + (f'<abbr title="{e(title)}">{e(label)}</abbr>' if title else e(label)) + "</th>"
        for col in columns for label, title in [_HEADS[col]])
    body = []
    for row in rows:
        attrs = f' data-club="{e(row.team.key)}"'
        if row.team.key in marked:
            attrs += " data-highlight"
        if selected is not None and row.team.key == selected:
            attrs += ' data-selected aria-current="true"'
        if row.position in zones:
            attrs += f' data-zone="{e(zones[row.position])}"'
        cells = []
        for col in columns:
            if col == "club":
                cells.append(f'<th scope="row" data-col="club">{club_plate(row.team, 24)}'
                             f'{club_name(row.team, links, competition=table.competition)}'
                             "</th>")
                continue
            value = {
                "pos": f"={row.position}" if row.shared else str(row.position),
                "p": str(row.played), "w": str(row.won), "d": str(row.drawn),
                "l": str(row.lost), "gf": str(row.goals_for), "ga": str(row.goals_against),
                "gd": _signed(row.goal_difference), "pts": str(row.points),
                "form": Markup(form_mini(row.form)),
            }[col]
            cells.append(f'<td data-col="{col}">{e(value)}</td>')
        body.append(f"<tr{attrs}>{''.join(cells)}</tr>")
    named = f'<caption class="sr-only">{e(caption)}</caption>' if caption else ""
    shown = [(zone, text) for zone, text in legend if zone in set(zones.values())]
    keyed = ("".join(f'<li data-zone="{e(zone)}">{e(text)}</li>' for zone, text in shown))
    legend_html = f'<ul class="ui-standings-legend">{keyed}</ul>' if keyed else ""
    return (f'<div class="ui-standings" data-mode="{mode}"><div class="ui-table-wrap">'
            f'<table class="ui-table ui-standings-table">{named}<thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>{legend_html}'
            f'{order_line(table.order)}</div>')


# ------------------------------------------------------------------ facts and following


def fact_list(items: Iterable[tuple[str, object | None]], *, label: str | None = None) -> str:
    """A ``<dl>`` of facts in the order given; a fact whose value is ``None`` is left out
    (each line is conditional, PR 7.1). Empty when no fact is known."""
    facts = "".join(f'<div class="ui-fact"><dt>{e(name)}</dt><dd>{e(value)}</dd></div>'
                    for name, value in items if value is not None and value != "")
    if not facts:
        return ""
    named = f' aria-label="{e(label)}"' if label else ""
    return f'<dl class="ui-fact-list"{named}>{facts}</dl>'


_STAR = ('<svg class="ui-follow-star" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
         '<path d="M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z"/>'
         '</svg>')
_FOLLOW_KINDS = frozenset({"team", "player", "match"})


def follow_button(kind: str, id: str | int, name: str, *, icon: bool = False,
                  pressed: bool = False) -> str:
    """The follow star (PR 3.5): ``aria-pressed``, "Follow" or "Following" in its text, or the
    44 px icon-only variant (``icon``) named "Follow <name>". The kit keeps the reader's list in
    ``localStorage`` and sets the state; the server writes the default."""
    if kind not in _FOLLOW_KINDS:
        raise ValueError(f"{kind!r} is not a kind a reader follows")
    state = "true" if pressed else "false"
    if icon:
        label = f'<span class="ui-follow-label sr-only">Follow {e(name)}</span>'
        cls = "ui-follow ui-follow-icon"
    else:
        label = (f'<span class="ui-follow-label" data-on="Following" data-off="Follow">'
                 f'{"Following" if pressed else "Follow"}</span>'
                 f'<span class="sr-only"> {e(name)}</span>')
        cls = "ui-follow ui-btn"
    return (f'<button type="button" class="{cls}" data-follow="{kind}" '
            f'data-follow-id="{e(id)}" aria-pressed="{state}">{_STAR}{label}</button>')


# ------------------------------------------------------------------ freshness and attribution


def _part(text: str) -> str:
    return f'<span class="page-freshness-part">{text}</span>'


def freshness_line(freshness: Freshness, *, delay: bool = True) -> str:
    """The page's one freshness line (PR 5.1): the through-date, "as of" the time the server
    last read the sources, the view's own lines (the partial line among them), and the fixed
    delay line."""
    parts = []
    lines = list(freshness.lines)
    through = [line for line in lines if line.startswith("Results through ")]
    for line in through:
        parts.append(_part(e(line.rstrip("."))))
    asof = time_tag(freshness.checked)
    if asof:
        # "Results through Wed 25 Nov · as of 20:41 · …" (PR 5.1); "As of" opens the line.
        parts.append(_part(f"{'as of' if parts else 'As of'} {asof}"))
    for line in lines:
        if line not in through:
            parts.append(_part(e(line.rstrip("."))))
    if delay:
        parts.append(_part(e(DELAY_LINE.rstrip("."))))
    sep = '<span class="page-freshness-sep" aria-hidden="true"> · </span>'
    marks = (" data-partial" if freshness.partial else "")
    return f'<p class="page-freshness"{marks}>{sep.join(parts)}</p>'


def attribution(credits: Iterable[str]) -> str:
    """football-data.org's credit, verbatim, where the view used its data; else nothing.

    A full page does not call it: the footer prints the credit from the sources the page
    passes to ``site_nav.page`` (PR 5.1 item 7). It is for a fragment that brings
    football-data.org's data onto a page whose footer does not credit it."""
    if "football_data_org" not in set(credits):
        return ""
    return f'<p class="ui-attribution">{FD_ATTRIBUTION}</p>'


def order_line(text: str | None) -> str:
    """A list's declared order, printed (R1)."""
    return f'<p class="ui-order">{e(text)}</p>' if text else ""


def unavailable(source: str) -> str:
    """The unavailable state: the source is down and nothing is held (PR 5.2)."""
    return (f'<div class="ui-callout" role="status"><p>{e(UNAVAILABLE.format(source=source))}'
            "</p></div>")


def empty(line: str, *, href: str | None = None, action: str | None = None) -> str:
    """An empty view: one line and, where there is one, one way on."""
    way = (f'<a class="ui-btn" href="{e(href)}">{e(action)}</a>' if href and action else "")
    return f'<div class="ui-empty"><p>{e(line)}</p>{way}</div>'


def about(items: Iterable[str], *, heading: str = "About these numbers") -> str:
    """"About these numbers", closed on arrival (PR 5.1 item 6): one paragraph per line in the
    order given (sources, orders, coverage, what the free sources do not carry, credits)."""
    body = "".join(f"<p>{e(item)}</p>" for item in items if item)
    return (f'<details class="ui-disclosure page-about"><summary>{e(heading)}</summary>'
            f'<div class="ui-disclosure-body">{body}</div></details>')


# ------------------------------------------------------------------ the next match


def next_match(match: Match, *, team: TeamRef | None = None, links: Links = NO_LINKS) -> str:
    """The next match card (PR 7.1): the competition line, both plates, the kick-off in the
    reader's time (the browser's) and "Starts in …" (the browser's). ``team`` is the club the
    card is about: the card says whether it plays at home or away."""
    config = BY_SLUG.get(match.competition)
    eyebrow = config.name if config else match.competition
    if match.matchday is not None:
        eyebrow = f"{eyebrow} · Matchday {match.matchday}"

    def side(name: str) -> str:
        ref: TeamRef = getattr(match, name)
        return (f'<span class="ui-next-match-team" data-side="{name}">{club_plate(ref, 48)}'
                f'<span class="ui-club-name">{e(ref.short)}</span></span>')

    middle = '<span class="ui-next-match-v" aria-hidden="true">v</span>'
    live = match.status in _LIVE
    if live and match.result.home is not None and match.result.away is not None:
        # In play: the last result the source reports, then "as of" its read time (P-D4),
        # never a minute (P4 root step: a card titled "In play now" shows its result).
        middle = (f'<span class="ui-next-match-result">{match.result.home}'
                  f'<span aria-hidden="true">–</span><span class="sr-only"> to </span>'
                  f'{match.result.away}</span>')
    if match.status == "TIMED":
        when = time_tag(match.kickoff_utc, "day-time") + " " + _until(match.kickoff_utc,
                                                                      "ui-next-match-until")
    elif live:
        checked = next((ref.checked for ref in match.sources if ref.checked), None)
        when = status(match, checked)
    else:
        day = time_tag(match.kickoff_utc, "day")
        when = (f"{day} · " if day else "") + e(STATUS_WORDS.get(match.status, "TBC")
                                                if match.status != "SCHEDULED"
                                                else HEADER_WORDS["SCHEDULED"])
    venue = ""
    if team is not None:
        if crosswalk.same_club(team, match.home):
            venue = '<span class="ui-next-match-venue">Home</span>'
        elif crosswalk.same_club(team, match.away):
            venue = '<span class="ui-next-match-venue">Away</span>'
    body = (f'<span class="ui-next-match-eyebrow">{e(eyebrow)}</span>'
            f'<span class="ui-next-match-teams">{side("home")}{middle}{side("away")}</span>'
            f'<span class="ui-next-match-when">{when}</span>{venue}')
    return _a(links.match(match), body, "ui-next-match", data_match=match.key)


# ------------------------------------------------------------------ leaders


def leader_list(lines: Sequence[ScorerLine], *, value: str = "goals",
                links: Links = NO_LINKS, highlight: Iterable[str] = (),
                limit: int | None = None, show_all: str | None = None) -> str:
    """A scorers list (PR 7.1) in the order given, which is the view's declared order: by
    ``value`` (goals or assists), most first, then name. Equal values share a position ("=2",
    ties stay ties). A missing count shows "—", with the legend, and takes no position.
    ``highlight`` holds club keys (bold). ``limit`` shows the first lines, with "Show all"
    linking ``show_all``. Raises ``ValueError`` where the lines are not in that order."""
    if value not in ("goals", "assists"):
        raise ValueError(f"{value!r} is not a leader value")
    counts = [getattr(line, value) for line in lines]
    known = [c for c in counts if c is not None]
    if known != sorted(known, reverse=True) or None in counts[:len(known)]:
        raise ValueError("the lines are not in the declared order (most first, missing last)")
    marked = frozenset(highlight)
    shown = list(lines if limit is None else lines[:limit])
    items, missing = [], False
    for line in shown:
        count = getattr(line, value)
        if count is None:
            missing = True
            pos = "—"
        else:
            above = sum(1 for c in known if c > count)
            pos = f"={above + 1}" if known.count(count) > 1 else str(above + 1)
        unit = ("goal" if count == 1 else "goals") if value == "goals" else (
            "assist" if count == 1 else "assists")
        num = "—" if count is None else str(count)
        extra = []
        if value == "goals":
            if line.assists is None:
                extra.append("assists —")
                missing = True
            else:
                extra.append(f"{line.assists} {'assist' if line.assists == 1 else 'assists'}")
            if line.penalties is None:
                extra.append("penalties —")
                missing = True
            elif line.penalties:
                extra.append(f"{line.penalties} "
                             f"{'penalty' if line.penalties == 1 else 'penalties'}")
        who = (_a(links.player(line.person, line.team), e(line.person.name), "ui-leader-name")
               + f'<span class="ui-leader-club">{club_plate(line.team, 24)}'
               f'{club_name(line.team, links, competition=line.competition)}</span>')
        mark = " data-highlight" if line.team.key in marked else ""
        items.append(
            f'<li class="ui-leader"{mark}><span class="ui-leader-pos">{pos}</span>'
            f'<span class="ui-leader-who">{who}</span>'
            f'<span class="ui-leader-value"><span class="ui-leader-num">{num}</span>'
            f'<span class="ui-leader-unit">{unit}</span></span>'
            + (f'<span class="ui-leader-extra">{e(" · ".join(extra))}</span>' if extra else "")
            + "</li>")
    more = ""
    if limit is not None and len(lines) > limit and show_all:
        more = f'<a class="ui-btn ui-btn-ghost" href="{e(show_all)}">Show all {len(lines)}</a>'
    legend = f'<p class="ui-leader-legend">{e(NONE_RECORDED)}</p>' if missing else ""
    return f'<ol class="ui-leader-list">{"".join(items)}</ol>{legend}{more}'
