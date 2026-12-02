"""Every football sentence and label of the Matches page (PR 6.1), written once.

The server writes these; the browser never composes one (R10). Each sentence takes only facts
the reply carries, and ``answer`` also returns them as ``fields`` (MH-2: every number in the
answer is a field of the reply). Dates and times in a sentence are Madrid's (D2), and say so.

Real Madrid's results are written Madrid first ("beat Norte 3–1", "lost 0–1 at Ribera"), as a
sentence about Real Madrid reads; a row and a card write home first, as a fixture does.

Every string here passes the copy guard (``scan_labels``); ``tests/test_season_matches.py``
runs every shape through it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from ..competitions import BY_SLUG
from ..model import GoalEvent, Match

__all__ = [
    "TITLE", "ORDER", "IN_PLAY_ORDER", "DAYS_LINE", "DOT_LINE", "FOLLOWING_LINE", "LACKS",
    "IN_PLAY", "FOLLOWING", "ALL", "FOLLOWING_DEFAULT_EMPTY", "FOLLOWING_EMPTY",
    "FOLLOWING_NOTHING", "MADRID_ONLY", "RAIL_NEXT", "RAIL_LIVE", "RAIL_TABLE", "RAIL_CAPTION",
    "FULL_TABLE", "builder_action", "count_word",
    "GO_TO_DATE", "Answer", "long_day", "short_day", "season_of", "round_label", "count_line",
    "answer", "empty_day", "next_matches", "filter_empty", "future_season", "past_season",
    "sources_line", "in_play_tab", "announce_result", "announce_goal", "result_phrase",
    "followed_next", "followed_unknown", "followed_more", "FOLLOWED_SHOWN", "FOLLOWING_PAGE",
    "followed_meet", "FOLLOWED_ORDER", "FOLLOWED_LIST",
]

TITLE = "Matches"
ORDER = ("Following first, then Real Madrid’s competitions, then a fixed order; within each, "
         "by kick-off time, then home club.")
"""The day's list's declared order (R1), printed under the list and in the JSON."""
IN_PLAY_ORDER = "In play now: competitions in the fixed order, then kick-off time."
DAYS_LINE = "Days follow Madrid time; kick-off times show in your own time zone."
DOT_LINE = ("A day marked with a dot is a day Real Madrid play, in any competition this site "
            "reads.")
FOLLOWING_LINE = ("Following holds Real Madrid until you choose your own clubs; your list stays "
                  "on this device.")
LACKS = ("Line-ups, cards, substitutions, a match clock and match statistics aren’t in the free "
         "sources this site reads.")
IN_PLAY_LINE = ("“In play” and “Paused” show the last result the source reported and the time "
                "this site last read it (“as of”). The free feed carries no match clock and can "
                "run behind the broadcast; the delay isn’t published.")

ALL = "All"
IN_PLAY = "In play now"
FOLLOWING = "Following"
FOLLOWING_DEFAULT_EMPTY = "No Real Madrid match on this day."
FOLLOWING_EMPTY = "None of the clubs you follow play on this day."
FOLLOWING_MATCHES_EMPTY = "None of the clubs or matches you follow are on this day."
FOLLOWING_NOTHING = "You follow no club or match on this device yet. A star follows one."
MADRID_ONLY = {
    "copa-del-rey": "Only Real Madrid’s ties are in the free sources.",
    "supercopa": "Only Real Madrid’s matches are in the free sources.",
}
"""The line a Real Madrid-only competition's group carries (PR 6.1, item 5)."""
RAIL_NEXT = "Real Madrid next"


def builder_action(opponent: str) -> str:
    """X-03 (PR 5.1, 7.1): the way into the lineup builder for Real Madrid's match to come,
    on its match page and on the next-match card, named by the other club as every page
    names it."""
    return f"Build an XI against {opponent}"
RAIL_LIVE = "Real Madrid in play"
RAIL_TABLE = "La Liga"
RAIL_CAPTION = "La Liga table: Real Madrid and the two places either side"
FULL_TABLE = "Full table"
GO_TO_DATE = "Go to a date"

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")
_SHORT_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_SHORT_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                 "Dec")
MADRID = "Real Madrid"

_STAGES = {
    "REGULAR_SEASON": None, "LEAGUE_STAGE": "League phase", "GROUP_STAGE": "Group stage",
    "PLAYOFFS": "Knockout play-offs", "PLAYOFF_ROUND_1": "Play-off round",
    "LAST_64": "Round of 64", "LAST_32": "Round of 32", "LAST_16": "Round of 16",
    "QUARTER_FINALS": "Quarter-finals", "SEMI_FINALS": "Semi-finals", "THIRD_PLACE":
    "Third place", "FINAL": "Final", "PRELIMINARY_ROUND": "Preliminary round",
    "QUALIFICATION": "Qualifying", "QUALIFICATION_ROUND_1": "First qualifying round",
    "QUALIFICATION_ROUND_2": "Second qualifying round",
    "QUALIFICATION_ROUND_3": "Third qualifying round", "ROUND_1": "First round",
    "ROUND_2": "Second round", "ROUND_3": "Third round", "ROUND_4": "Fourth round",
}
"""football-data.org's stage codes as a reader reads them. A stage the source writes in words
(Wikipedia's "First round") is shown as written."""


# ------------------------------------------------------------------ days and labels


def long_day(day: date) -> str:
    """"Friday 27 November"."""
    return f"{_WEEKDAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]}"


def short_day(day: date) -> str:
    """"Fri 27 Nov"."""
    return f"{_SHORT_WEEKDAYS[day.weekday()]} {day.day} {_SHORT_MONTHS[day.month - 1]}"


def weekday(day: date) -> str:
    """"Fri"."""
    return _SHORT_WEEKDAYS[day.weekday()]


def season_of(day: date) -> str:
    """"2026/27" for any day from 1 July 2026 to 30 June 2027."""
    start = day.year if day.month >= 7 else day.year - 1
    return f"{start}/{(start + 1) % 100:02d}"


def _stage_words(stage: str | None) -> str | None:
    if not stage:
        return None
    if stage in _STAGES:
        return _STAGES[stage]
    if stage.isupper() and " " not in stage:
        words = stage.replace("_", " ").lower()
        return words[:1].upper() + words[1:]
    return stage


def round_label(match: Match) -> str | None:
    """A match's round as the group header prints it: "Matchday 14", "League phase · Matchday
    6", "Group A · Matchday 2", "Round of 16", "First round"."""
    stage = match.group or _stage_words(match.stage)
    parts = [part for part in (stage, f"Matchday {match.matchday}"
                               if match.matchday is not None else None) if part]
    return " · ".join(parts) or None


def count_word(n: int) -> str:
    """The word after a count of matches ("1 match", "3 matches")."""
    return "match" if n == 1 else "matches"


def count_line(n: int) -> str:
    return f"{n} {count_word(n)}"


def in_play_tab(n: int) -> str:
    """The filter strip's in-play tab, with its count (PR 6.1, item 2)."""
    return f"In play ({n})"


def _comp(slug: str) -> str:
    config = BY_SLUG.get(slug)
    name = config.name if config else slug
    return name if name.startswith(("La Liga", "Serie A", "Ligue 1")) else f"the {name}"


def _comp_name(slug: str) -> str:
    config = BY_SLUG.get(slug)
    return config.name if config else slug


# ------------------------------------------------------------------ the answer


@dataclass(frozen=True)
class Answer:
    """The page's sentence and the facts it states (``fields``: what the JSON carries as
    ``answer_fields``)."""

    sentence: str
    fields: dict = field(default_factory=dict)


def _madrid_home(match: Match, is_madrid) -> bool:
    return bool(is_madrid(match.home))


def _opponent(match: Match, home: bool) -> str:
    return (match.away if home else match.home).short


def _madrid_first(match: Match, home: bool) -> tuple[int | None, int | None]:
    h, a = match.result.home, match.result.away
    return (h, a) if home else (a, h)


def result_phrase(outcome: str, goals_for: int, goals_against: int, opponent: str, *,
                  home: bool | None) -> str:
    """Real Madrid's result, Madrid first: "beat Norte 3–1 at home", "drew 1–1 at Ribera",
    "lost 0–1 to Norte at home". ``home`` ``None`` leaves the venue out ("last time out they
    beat Norte 3–1")."""
    r = f"{goals_for}–{goals_against}"
    if outcome == "W":
        venue = "" if home is None else (" at home" if home else " away")
        return f"beat {opponent} {r}{venue}"
    if outcome == "D":
        if home is None:
            return f"drew {r} with {opponent}"
        return f"drew {r} with {opponent} at home" if home else f"drew {r} at {opponent}"
    if home is None:
        return f"lost {r} to {opponent}"
    return f"lost {r} to {opponent} at home" if home else f"lost {r} at {opponent}"


def _venue_words(home: bool) -> str:
    return "at home" if home else "away"


def _when(day: date, today: date) -> str:
    return "today" if day == today else f"on {long_day(day)}"


def _clock_clause(match: Match, clock: str | None) -> str:
    if match.status == "TIMED" and clock:
        return f" at {clock} Madrid time"
    return ", the kick-off time to be confirmed"


def _scorers(events: Sequence[GoalEvent], side: str) -> tuple[str, list[dict]] | None:
    """Real Madrid's scorers, in the order of their first goal, with a count where a player
    scored more than once, and the own goals that counted for Madrid: "Kai Delantero (2) and
    Nico Enlace scored". ``None`` where Madrid's goals hold one the source does not name."""
    mine = [e for e in events if e.side == side]
    if not mine:
        return None
    if any(not e.own_goal and not e.scorer for e in mine):
        return None
    counts: dict[str, int] = {}
    for event in mine:
        if not event.own_goal:
            counts[event.scorer] = counts.get(event.scorer, 0) + 1
    own = sum(1 for e in mine if e.own_goal)
    names = [f"{name} ({n})" if n > 1 else name for name, n in counts.items()]
    fields = [{"name": name, "goals": n} for name, n in counts.items()]
    if own:
        fields.append({"name": "own goal", "goals": own})
    if not names:
        clause = ("Real Madrid’s goal was an own goal" if own == 1
                  else f"all {own} of Real Madrid’s goals were own goals")
        return clause, fields
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    tail = "" if not own else (" with an own goal" if own == 1 else f" with {own} own goals")
    return f"{joined} scored{',' if own else ''}{tail}", fields


def _finished(match: Match, home: bool, *, day: date, today: date,
              events: Sequence[GoalEvent] | None, fields: dict) -> str:
    goals_for, goals_against = _madrid_first(match, home)
    opponent = _opponent(match, home)
    comp = _comp(match.competition)
    fields.update(madrid_goals=goals_for, opponent_goals=goals_against)
    if goals_for is None or goals_against is None:
        return f"Real Madrid’s {_comp_name(match.competition)} match with {opponent} " \
               f"{_when(day, today)} has no result in the source yet."
    if match.status == "AWARDED":
        winner = MADRID if goals_for > goals_against else opponent
        prefix = "" if day == today else f"On {long_day(day)}, "
        return (f"{prefix}Real Madrid’s {_comp_name(match.competition)} match with {opponent} "
                f"{'today ' if day == today else ''}was awarded to {winner}, "
                f"{max(goals_for, goals_against)}–{min(goals_for, goals_against)}, as the "
                "source reports.")
    outcome = "W" if goals_for > goals_against else "L" if goals_for < goals_against else "D"
    phrase = result_phrase(outcome, goals_for, goals_against, opponent, home=home)
    extra = ""
    if match.duration == "EXTRA_TIME":
        extra = " after extra time"
    elif match.duration == "PENALTY_SHOOTOUT" and match.winner in ("HOME_TEAM", "AWAY_TEAM"):
        won = (match.winner == "HOME_TEAM") == home
        extra = f" and {'won' if won else 'lost'} on penalties"
    named = ""
    if events is not None and goals_for > 0:
        found = _scorers(events, "home" if home else "away")
        if found is not None and sum(f["goals"] for f in found[1]) == goals_for:
            named = f"; {found[0]}"
            fields["scorers"] = found[1]
    if day == today:
        return f"Real Madrid {phrase} in {comp} today{extra}{named}."
    return f"On {long_day(day)}, Real Madrid {phrase} in {comp}{extra}{named}."


def _last_clause(last: Match | None, is_madrid, fields: dict) -> str:
    if last is None:
        return ""
    home = _madrid_home(last, is_madrid)
    goals_for, goals_against = _madrid_first(last, home)
    if goals_for is None or goals_against is None:
        return ""
    outcome = "W" if goals_for > goals_against else "L" if goals_for < goals_against else "D"
    fields["last"] = {"match": last.key, "madrid_goals": goals_for,
                      "opponent_goals": goals_against}
    phrase = result_phrase(outcome, goals_for, goals_against, _opponent(last, home), home=None)
    return f"; last time out they {phrase} in {_comp(last.competition)}"


def scope_words(scope: Sequence[str]) -> str:
    """"La Liga or the Champions League": the competitions a next match was named from."""
    names = [_comp(slug) for slug in scope]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def _next_clause(next_: Match | None, day_of, clock_of, is_madrid, fields: dict,
                 scope: Sequence[str] | None = None) -> str:
    """The answer's clause on Real Madrid's next match. With ``scope`` (V4-04: their cups
    unread while Wikipedia refuses), it says the match is the next of those competitions only:
    "; next in La Liga or the Champions League, they play …" (a cup tie could come first)."""
    if next_ is None:
        return ""
    home = _madrid_home(next_, is_madrid)
    on = day_of(next_)
    if on is None:
        return ""
    opponent = _opponent(next_, home)
    clock = clock_of(next_) if next_.status == "TIMED" else None
    fields["next"] = {"match": next_.key, "day": on.isoformat(), "kickoff": clock}
    lead = "; next"
    if scope:
        fields["next"]["scope"] = list(scope)
        lead = f"; next in {scope_words(scope)}"
    if next_.status in ("FINISHED", "AWARDED") and next_.result.home is not None:
        goals_for, goals_against = _madrid_first(next_, home)
        if goals_for is None or goals_against is None:
            return ""
        fields["next"].update(madrid_goals=goals_for, opponent_goals=goals_against)
        outcome = "W" if goals_for > goals_against else "L" if goals_for < goals_against else "D"
        phrase = result_phrase(outcome, goals_for, goals_against, opponent, home=home)
        return f"{lead}, on {long_day(on)}, they {phrase} in {_comp(next_.competition)}"
    if next_.status in ("IN_PLAY", "PAUSED"):
        said = f"{lead}, on {long_day(on)}, they are" if scope else f"; on {long_day(on)} they are"
        return (f"{said} playing {opponent} {_venue_words(home)} in "
                f"{_comp(next_.competition)}")
    said = f"{lead}, they play" if scope else "; they play"
    return (f"{said} {opponent} {_venue_words(home)} in {_comp(next_.competition)} on "
            f"{long_day(on)}{_clock_clause(next_, clock)}")


def answer(day: date, today: date, *, on_day: Match | None, events: Sequence[GoalEvent] | None,
           next_: Match | None, last: Match | None, asof: str | None, is_madrid, day_of,
           clock_of, scope: Sequence[str] | None = None) -> Answer:
    """The Matches page's sentence (PR 6.1's shapes), about Real Madrid whatever the reader
    follows: their match of day ``day``, else their next (or, for a past day, the next they
    played) and their last result before ``day`` (R9: ``last`` is the caller's, from days
    before ``day`` only).

    ``on_day`` is Madrid's match of the day, ``events`` its goal events (``None`` where not
    read), ``asof`` the Madrid wall-clock time the day's rows were read, and ``is_madrid``,
    ``day_of`` and ``clock_of`` the rules that say whether a club is Real Madrid, a match's
    Madrid day and its Madrid kick-off time. ``scope``: the competitions ``next_`` was named
    from where Real Madrid's schedule was read in part (V4-04), else ``None``."""
    fields: dict = {"day": day.isoformat()}
    if on_day is not None:
        home = _madrid_home(on_day, is_madrid)
        opponent = _opponent(on_day, home)
        comp = _comp(on_day.competition)
        fields["match"] = on_day.key
        status = on_day.status
        if status in ("IN_PLAY", "PAUSED"):
            goals_for, goals_against = _madrid_first(on_day, home)
            fields.update(madrid_goals=goals_for, opponent_goals=goals_against, as_of=asof)
            result = (f"{goals_for}–{goals_against}" if goals_for is not None
                      and goals_against is not None else "no result reported yet")
            tail = ", paused" if status == "PAUSED" else ""
            if asof:
                tail += f"{' ' if tail else ', '}as of {asof} Madrid time"
            return Answer(f"Real Madrid are playing {opponent} {_venue_words(home)} in {comp}: "
                          f"{result}{tail}.", fields)
        if status in ("FINISHED", "AWARDED"):
            return Answer(_finished(on_day, home, day=day, today=today, events=events,
                                    fields=fields), fields)
        if status in ("TIMED", "SCHEDULED"):
            clock = clock_of(on_day) if status == "TIMED" else None
            fields["kickoff"] = clock
            sentence = (f"Real Madrid play {opponent} {_venue_words(home)} in {comp} "
                        f"{_when(day, today)}{_clock_clause(on_day, clock)}"
                        f"{_last_clause(last, is_madrid, fields)}.")
            return Answer(sentence, fields)
        words = {"POSTPONED": "postponed", "SUSPENDED": "suspended",
                 "CANCELLED": "cancelled"}.get(status, status.lower())
        where = f"at home to {opponent}" if home else f"at {opponent}"
        return Answer(f"Real Madrid’s {_comp_name(on_day.competition)} match {where} "
                      f"{_when(day, today)} is {words}, as the source reports"
                      f"{_next_clause(next_, day_of, clock_of, is_madrid, fields, scope)}.",
                      fields)
    sentence = (f"No Real Madrid match on {long_day(day)}"
                f"{_next_clause(next_, day_of, clock_of, is_madrid, fields, scope)}.")
    return Answer(sentence, fields)


# ------------------------------------------------------------------ states


def empty_day(day: date) -> str:
    return f"No matches in the competitions this site reads on {long_day(day)}."


def followed_next(club: str, day: date, home: str, away: str, clock: str | None) -> str:
    """Task 5 (V1-B1-05): where none of the followed clubs plays on the shown day, each one's
    next match held: "Norte play next on Saturday 28 November: Real Madrid v Norte, 21:00
    Madrid time." (no time where none is confirmed)."""
    at = f", {clock} Madrid time" if clock else ""
    return f"{club} play next on {long_day(day)}: {home} v {away}{at}."


def followed_meet(first: str, second: str, day: date, home: str, away: str,
                  clock: str | None) -> str:
    """N-04 (V4): two followed clubs that meet next, said once: "Real Madrid and Norte play
    each other next on Saturday 28 November: Real Madrid v Norte, 21:00 Madrid time."."""
    at = f", {clock} Madrid time" if clock else ""
    return f"{first} and {second} play each other next on {long_day(day)}: {home} v {away}{at}."


FOLLOWED_ORDER = "Real Madrid first while you follow them, then by the next match’s kick-off."
"""V4-02: the declared order of the followed clubs' next matches (R1, B17), printed under
them where there are two or more."""
FOLLOWED_LIST = "The next match of each club you follow"
"""The list's name for a screen reader."""


def followed_unknown(club: str | None) -> str:
    """A followed club whose next match isn't held here: Following says it."""
    return (f"{club}’s next match is on Following." if club
            else "The next match of a club you follow is on Following.")


def followed_more(n: int) -> str:
    return f"And {n} more on Following."


FOLLOWING_PAGE = "Open Following"
FOLLOWED_SHOWN = 3
"""At most this many followed clubs' next matches in Matches' Following group."""


def next_matches(day: date) -> str:
    """The empty day's way on: the next day the season rows hold a match."""
    return f"Next matches: {long_day(day)}"


def filter_empty(kind: str, slug: str | None = None) -> str:
    """A filter with nothing in it on the shown day."""
    if kind == "in-play":
        return "No match is in play on this day."
    return f"No {_comp_name(slug or '')} matches on this day."


def future_season(day: date) -> str:
    """H10, kept: a season no feed holds yet."""
    return f"The free feeds have no fixtures for {season_of(day)} yet."


def past_season(first: date) -> str:
    return f"This page lists matches from the {season_of(first)} season on."


def sources_line(credits: Sequence[str]) -> list[str]:
    """What "About these numbers" says each element comes from, for the sources used."""
    lines = []
    if "football_data_org" in credits:
        lines.append("Fixtures, kick-off times, results and each match’s status are reported "
                     "by football-data.org.")
    free = [name for key, name in (("openfootball", "OpenFootball"),
                                   ("openligadb", "OpenLigaDB")) if key in credits]
    if free:
        lines.append(f"Fixtures and results are reported by {' and '.join(free)}.")
    if "wikipedia" in credits:
        lines.append("Real Madrid’s Copa del Rey and Supercopa matches, and the names of Real "
                     "Madrid’s scorers, come from Wikipedia’s season article.")
    return lines


# ------------------------------------------------------------------ the live line


def announce_result(match: Match) -> str:
    """The polite line a poll reads out when a result changes and no source names the
    scorer (PLAN 1.3, football-data.org only): the result, home first."""
    return (f"Result now {match.home.short} {match.result.home}–{match.result.away} "
            f"{match.away.short}.")


def announce_goal(match: Match, scorer: str, club: str) -> str:
    """The line where the goal feed names the scorer of the newest goal."""
    return (f"Goal reported: {scorer} for {club}. {match.home.short} {match.result.home}–"
            f"{match.result.away} {match.away.short}.")
