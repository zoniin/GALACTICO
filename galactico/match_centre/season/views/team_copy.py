"""The sentences of Team and the Real Madrid club page (PR 6.5): every football sentence these
pages serve is written here, from the numbers the view hands over, so a test can run every
shape through the copy guard (R3) and recompute every number it holds (R8).

Nothing here reads a source or a clock: a function takes the rows the view read and today's
date, and returns words. The browser never writes one of them (R10).

The shapes (PR 6.5's table, its example clubs replaced by the reply's):

- Real Madrid: "Real Madrid are 2nd in La Liga, 3 points behind <leader>, and 1st in the
  Champions League league phase, 2 points ahead of <second>; they play <opponent> at home on
  Saturday 28 November.";
- another club: "<Club> are 18th in La Liga with 12 points from 13 matches; they play
  <opponent> away on Saturday 29 November.";
- no fixture to come: "…; no further fixture is listed.";
- the last five: "Won 3, drew 1 and lost 1 of the last five results in the sources this site
  reads.";
- a point of the position chart: "After matchday 9: 2nd".
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime

from ...kickoff import from_utc
from ..competitions import BY_SLUG, CompetitionConfig
from ..derive import LARGEST_ORDER, Form, Margin, day_of
from ..model import Match, StandingRow, TeamRef
from .competitions_copy import listing, long_day, named, ordinal, place, points
from .competitions_copy import matches_word as matches_count

__all__ = [
    "TAB_NAMES", "GROUP_NAMES", "ORDER_NAMES", "POSITION_ORDER", "POSITION_ORDER_OTHER",
    "APPS_ORDER", "GOALS_ORDER", "NAME_ORDER", "GRID_ORDER", "GRID_EXTRA_ORDER",
    "GRID_LABEL", "GRID_TITLE", "MARKS", "WORKED_OUT", "RECORD_ORDER", "LARGEST_ORDER",
    "TRANSFERS_ORDER", "LEADERS_ORDER", "NO_FIXTURE", "NO_SQUAD_LISTED", "LINES",
    "answer", "form_caption", "chart_point", "record_caption", "per_match",
    "transfer_credit", "grid_credit", "largest_line", "leaders_line", "squad_caption",
    "month_label", "competitions_line", "age_words", "appeared_line", "tied_rest",
    "SCORERS_LOADING", "form_title", "form_unread",
]

TAB_NAMES = {"overview": "Overview", "matches": "Matches", "squad": "Squad",
             "season": "Season", "transfers": "Transfers"}
GROUP_NAMES = {"GK": "Goalkeepers", "DF": "Defenders", "MF": "Midfielders", "FW": "Forwards",
               None: "Position not listed"}
"""The squad's groups (PR 6.5), in this order."""
ORDER_NAMES = {"position": "By position", "apps": "Most appearances", "goals": "Most goals",
               "name": "By name"}
"""Real Madrid's squad orders (PR 6.5), each a server fragment (``?order=``)."""

POSITION_ORDER = ("By position, then shirt number (Wikipedia’s squad list); a player the list "
                  "gives no number follows, by name.")
POSITION_ORDER_OTHER = "By position, then name."
APPS_ORDER = ("Most appearances first (Wikipedia’s season table, every competition added up); "
              "players level share a place and keep the squad list’s order.")
GOALS_ORDER = ("Most goals first (Wikipedia’s season table, every competition added up); "
               "players level share a place and keep the squad list’s order.")
NAME_ORDER = "A to Z by name."
GRID_TITLE = "Who appeared in each match"
GRID_ORDER = "By position, then shirt number; matches by date."
GRID_EXTRA_ORDER = ("Players the appearance table lists who aren’t on the squad list follow, "
                    "in the table’s order.")
GRID_LABEL = ("Appeared, starting or as a substitute (Wikipedia’s appearance table, the "
              "revisions either side of each match).")
MARKS = {"appeared": "Appeared", "did_not_appear": "Did not appear",
         "not_attributable": "Not attributable"}
"""The grid's three marks, each the cell's accessible name."""
WORKED_OUT = "Worked out here from reported results."
RECORD_ORDER = "Competitions in the fixed order, then every competition in the sources."
TRANSFERS_ORDER = "Newest first."
LEADERS_ORDER = "By goals, then name."
NO_FIXTURE = "No further fixture is listed."
NO_SQUAD_LISTED = "The source lists no squad for this club."
NO_WIN = "No win is in the sources yet."
NO_DEFEAT = "No defeat is in the sources yet."
NO_GOALS_LISTED = "No goal is listed for this club’s players yet."
SCORERS_LOADING = "Scorers still loading. Reload in a minute to see them."
"""X-05(b) (real-04): a competition's scorers list deferred, after its name; never
``NO_GOALS_LISTED``, which says the source lists none."""
NO_RESULTS = "No result of this club is in the sources yet."
NO_TABLE = "No league table of this club is in the sources this site reads."
NO_MATCHES = "No match of this club is in the sources this site reads."
NO_TRANSFERS = "Wikipedia’s season article lists no transfer yet."
NO_POSITIONS = "No matchday has a result yet, so there is no line to draw."
POSITIONS_UNREAD = ("The rest of this competition’s results aren’t read yet, so its line "
                    "isn’t drawn.")
GRID_EMPTY = "No Real Madrid match has been played yet."
NOT_ATTRIBUTED = "Matches with no appearance attributed"
LINES: tuple[str, ...] = (
    POSITION_ORDER, POSITION_ORDER_OTHER, APPS_ORDER, GOALS_ORDER, NAME_ORDER, GRID_TITLE,
    GRID_ORDER, GRID_EXTRA_ORDER, GRID_LABEL, WORKED_OUT, RECORD_ORDER, LARGEST_ORDER,
    TRANSFERS_ORDER, LEADERS_ORDER, NO_FIXTURE, NO_SQUAD_LISTED, NO_WIN, NO_DEFEAT,
    NO_GOALS_LISTED, SCORERS_LOADING, NO_RESULTS, NO_TABLE, NO_MATCHES, NO_TRANSFERS, NO_POSITIONS,
    POSITIONS_UNREAD, GRID_EMPTY, NOT_ATTRIBUTED,
    *TAB_NAMES.values(), *GROUP_NAMES.values(), *ORDER_NAMES.values(), *MARKS.values(),
)
"""Every fixed sentence and label this module serves, for the copy-guard test."""

_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")
_NEUTRAL = frozenset({"supercopa"})
"""Competitions whose matches are played at a ground of neither club (the Supercopa)."""


def _club(ref: TeamRef) -> str:
    return ref.short or ref.name


def _gap(n: int) -> str:
    return points(n)


# ------------------------------------------------------------------ the answer


def _madrid_place(config: CompetitionConfig, row: StandingRow,
                  rows: Sequence[StandingRow]) -> str:
    """"2nd in La Liga, 3 points behind <leader>"; "1st in …, 2 points ahead of <second>";
    level clubs named as level (ties stay ties)."""
    where = named(config, phase=True)
    head = f"{place(row)} in {where}"
    others = [r for r in rows if r.team.key != row.team.key]
    if not others:
        return head
    if row.position == 1:
        second = max(r.points for r in others)
        nearest = [_club(r.team) for r in others if r.points == second]
        gap = row.points - second
        if gap == 0:
            return f"{head}, level on points with {listing(nearest)}"
        return f"{head}, {_gap(gap)} ahead of {listing(nearest)}"
    leaders = [r for r in rows if r.position == 1 and r.team.key != row.team.key]
    if not leaders:
        return head
    gap = leaders[0].points - row.points
    if gap == 0:
        return f"{head}, level on points with {listing([_club(r.team) for r in leaders])}"
    return f"{head}, {_gap(gap)} behind {listing([_club(r.team) for r in leaders])}"


def _other_place(config: CompetitionConfig, row: StandingRow) -> str:
    return (f"{place(row)} in {named(config, phase=True)} with {points(row.points)} from "
            f"{matches_count(row.played)}")


def _venue(match: Match, club: TeamRef, same) -> str:
    if match.competition in _NEUTRAL:
        return f"in {named(BY_SLUG[match.competition])}"
    return "at home" if same(club, match.home) else "away"


def _next_clause(club: TeamRef, upcoming: Match | None, in_play: Match | None, today: date,
                 day: date | None, same) -> str:
    if in_play is not None:
        other = in_play.away if same(club, in_play.home) else in_play.home
        return f"their match against {_club(other)} is in play"
    if upcoming is None:
        return "no further fixture is listed"
    other = upcoming.away if same(club, upcoming.home) else upcoming.home
    when = f" on {long_day(day, today)}" if day is not None else ""
    return f"they play {_club(other)} {_venue(upcoming, club, same)}{when}"


def answer(club: TeamRef, places: Sequence[tuple[CompetitionConfig, StandingRow,
                                                  Sequence[StandingRow]]],
           upcoming: Match | None, in_play: Match | None, today: date, *, day: date | None,
           madrid: bool, same, schedule_read: bool = True) -> str:
    """The page's answer (PR 6.5). ``places``: each league competition read, with the club's
    row and the table's rows, in the fixed order; ``upcoming``: the earliest match to come
    (``day`` its Europe/Madrid day); ``in_play``: a match of the club in play; ``same``: the
    crosswalk's club rule. ``schedule_read`` false (the schedule wasn't read) leaves the
    fixture clause out rather than say none is listed."""
    name = _club(club)
    if madrid:
        parts = [_madrid_place(config, row, rows) for config, row, rows in places]
    else:
        parts = [_other_place(config, row) for config, row, _ in places]
    fixture = (_next_clause(club, upcoming, in_play, today, day, same) if schedule_read
               else None)
    if parts:
        joined = parts[0] if len(parts) == 1 else ", and ".join(
            [", ".join(parts[:-1]), parts[-1]]) if madrid else " and ".join(parts)
        sentence = f"{name} are {joined}"
        return sentence + (f"; {fixture}." if fixture else ".")
    if fixture is None:
        return f"{name}: the season’s table and matches are still loading."
    if fixture.startswith("they play "):
        return f"{name} play {fixture[len('they play '):]}."
    if fixture.startswith("their match "):
        return f"{name}’s match {fixture[len('their match '):]}."
    return f"{NO_FIXTURE[:-1]} for {name}."


# ------------------------------------------------------------------ overview


def form_caption(form: Form) -> str:
    """"Won three, drew one and lost one of the last five results in the sources this site
    reads." The true count where fewer are held ("of the last three results"), each count in
    words, as the count it is out of is (X-05(b), craft-10)."""
    if not form.results:
        return NO_RESULTS
    won = sum(r.outcome == "W" for r in form.results)
    drew = sum(r.outcome == "D" for r in form.results)
    lost = sum(r.outcome == "L" for r in form.results)
    parts = [f"{verb} {_WORDS.get(n, str(n))}" for verb, n in
             (("won", won), ("drew", drew), ("lost", lost)) if n]
    said = listing(parts)
    said = said[:1].upper() + said[1:]
    count = len(form.results)
    of = "the last result" if count == 1 else f"the last {_WORDS.get(count, str(count))} results"
    return f"{said} of {of} in the sources this site reads."


def form_title(count: int) -> str:
    """The last results card's heading, its true count (X-05(b), craft-10): "Last five
    results", "Last four results", "Last result"; "Last results" where none is held."""
    if count <= 0:
        return "Last results"
    if count == 1:
        return "Last result"
    return f"Last {_WORDS.get(count, str(count))} results"


def form_unread(names: Sequence[str]) -> str:
    """The competitions whose results this view hasn't read yet, under the last results
    (X-05(b), real-04): "Champions League results aren’t read yet, so this list may leave
    some out." """
    return f"{listing(list(names))} results aren’t read yet, so this list may leave some out."


def leaders_line(count: int) -> str:
    return f"{count} {'player has' if count == 1 else 'players have'} a goal this season."


def competitions_line(slugs: Sequence[str]) -> str:
    return " · ".join(BY_SLUG[s].name for s in slugs if s in BY_SLUG)


def age_words(age: int | None) -> str | None:
    return None if age is None else f"{age} years old"


def squad_caption(count: int) -> str:
    return f"{count} {'player' if count == 1 else 'players'}"


def month_label(year: int, month: int) -> str:
    return f"{_MONTHS[month - 1]} {year}"


# ------------------------------------------------------------------ season


def chart_point(matchday: int, position: int, shared: bool) -> str:
    """One point of the position chart, as the pin and a screen reader say it."""
    return f"After matchday {matchday}: {'joint ' if shared else ''}{ordinal(position)}"


def record_caption(name: str) -> str:
    return f"{name}: record by competition"


def per_match(goals: int, played: int) -> str | None:
    """Goals a match, one decimal; ``None`` where no match is counted (never 0.0)."""
    if played == 0:
        return None
    return f"{goals / played:.1f}"


def largest_line(kind: str, margin: Margin | None, today: date) -> str:
    """"Largest win: 4–0 away at <opponent> on Wednesday 28 October." (by margin, then goals
    scored, then the earlier date)."""
    if margin is None:
        return NO_WIN if kind == "win" else NO_DEFEAT
    match = margin.match
    other = match.away if margin.venue == "home" else match.home
    where = "at home to" if margin.venue == "home" else "away at"
    if match.competition in _NEUTRAL:
        where = "against"
    day = day_of(match)
    when = f" on {long_day(day, today)}" if day is not None else ""
    label = "Largest win" if kind == "win" else "Largest defeat"
    return (f"{label}: {margin.goals_for}–{margin.goals_against} {where} {_club(other)}"
            f"{when}.")


# ------------------------------------------------------------------ transfers and the grid


def _madrid_day(stamp: str) -> date:
    """Madrid's day of a revision stamp (root step V3, N-G04: as the footer dates the edit)."""
    try:
        instant = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return date.fromisoformat(stamp[:10])
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    return from_utc(instant, "CET").date()


def transfer_credit(revised: str | None, today: date) -> str:
    """Wikipedia's credit, with the edit date of the revision read."""
    if not revised:
        return "Wikipedia’s season article (Wikipedia contributors, CC BY-SA 4.0)."
    day = _madrid_day(revised)
    return (f"Wikipedia’s season article, as edited on {long_day(day, today)} (Wikipedia "
            "contributors, CC BY-SA 4.0). No fee is shown: none is in a source this site "
            "may show.")


def grid_credit(first: int | None, last: int | None) -> str:
    """How the grid was worked out, with the revision ids read."""
    span = ""
    if first is not None and last is not None:
        span = (f" (revisions {first} to {last})" if first != last
                else f" (revision {first})")
    return ("Worked out here from the revisions of Wikipedia’s season article"
            f"{span}: each match’s change in the appearance table, between the revision "
            "before it and the revision after it. An appearance is a change in a count "
            "editors keep, not a record of who started or for how long.")


def appeared_line(appeared: int, of: int) -> str:
    return f"{appeared} of {of} listed players appeared"


def tied_rest(others: int, goals: int) -> str:
    """The tied lines past the leaders' cut, counted (R1): "and 4 others on 4 goals"."""
    unit = "goal" if goals == 1 else "goals"
    who = "other" if others == 1 else "others"
    return f"and {others} {who} on {goals} {unit}"
