"""The sentences of Leagues and Competition (PR 6.3, 6.4): every football sentence these pages
serve is written here, from the numbers the view hands over, so a test can run every shape
through the copy guard (R3) and recompute every number it holds (R8).

Nothing here reads a source or a clock: a function takes the rows the view read and today's
date, and returns words. The browser never writes one of them (R10).

The shapes (PR 6.4's table, with its example clubs replaced by the reply's):

- a league's leader: "<leader> lead La Liga with 36 points from 13 matches, 3 ahead of
  <second>." On Real Madrid's competitions the second club is "Real Madrid in 2nd" where Madrid
  is second alone, and Madrid's own place follows where it is lower;
- clubs level on points at the top: "<a> and <b> have 33 points each after 13 matches; the
  source’s table puts <a> first.";
- the Champions League: "... lead the Champions League league phase with ...";
- a season not started: "The 2026/27 Eredivisie starts on Friday 7 August 2026.";
- a finished tournament: its final as the source reports it ("<a> won the 2026 World Cup
  final against <b>, 2–1, on Sunday 19 July."), or its last day where no final is listed;
- Real Madrid's cup ties: "Real Madrid’s last Copa del Rey tie: won 3–0 at <opponent> in the
  round of 32 on Wednesday 28 October; next, <opponent> at home on <day>.";
- Leagues: "Real Madrid are 2nd in La Liga and 1st of 36 in the Champions League league
  phase; next, <opponent> away in La Liga on Wednesday 2 December."
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ...freshness import season_of
from ..competitions import ORDER_LINE, CompetitionConfig
from ..derive import day_of
from ..model import Match, StandingRow, Table, TeamRef

__all__ = [
    "LEAGUES_ORDER", "TIES_ONLY", "TIES_ONLY_LINE", "IN_PLAY_LINE", "ASSISTS_LINE", "WIKI_UNREAD",
    "GOALS_ORDER", "ASSISTS_ORDER", "CLUBS_ORDER", "MATCHES_ORDER", "NOT_STARTED_ORDER",
    "STAGE_LABELS", "LINES", "ordinal", "place", "long_day", "named", "stage_label",
    "league_answer", "not_started", "tournament_answer", "cup_answer", "leagues_answer",
    "listing", "points", "matches_word", "moved_line", "matchday_line", "of_line",
    "no_tie", "leader_line", "next_line", "zero_line", "counted_live_line", "in_play_short",
]

LEAGUES_ORDER = ORDER_LINE
TIES_ONLY = "Real Madrid’s ties only"
TIES_ONLY_LINE = "This site reads only Real Madrid’s ties."
"""Said once, in About (X-18): the competitions' Wikipedia articles hold the other ties (the
2026-27 Copa del Rey's every tie so far), so the limit is this site's reading, not the
sources'."""
IN_PLAY_LINE = "Results in play aren’t in the table until full time."
ASSISTS_LINE = ("The source records assists only for players who have scored, so a player "
                "with assists and no goal isn’t listed.")
GOALS_ORDER = "By goals, then name."
ASSISTS_ORDER = "By assists, then name."
CLUBS_ORDER = "A to Z by name."
MATCHES_ORDER = "By day, then kick-off, then home club."
NOT_STARTED_ORDER = "A to Z by name: no match of this season has been played yet."
WIKI_UNREAD = ("Real Madrid’s ties come from Wikipedia’s season article, which can’t be read "
               "right now.")

FULL_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
FULL_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")

STAGE_LABELS: dict[str, str] = {
    "LEAGUE_STAGE": "League phase", "GROUP_STAGE": "Group stage",
    "PLAYOFFS": "Knockout play-off round", "PLAYOFF_ROUND": "Play-off round",
    "LAST_64": "Round of 64", "LAST_32": "Round of 32", "LAST_16": "Round of 16",
    "QUARTER_FINALS": "Quarter-finals", "SEMI_FINALS": "Semi-finals",
    "THIRD_PLACE": "Third-place match", "FINAL": "Final",
    "PRELIMINARY_ROUND": "Preliminary round", "QUALIFICATION": "Qualifying",
    "QUALIFICATION_ROUND_1": "Qualifying round 1", "QUALIFICATION_ROUND_2": "Qualifying round 2",
    "QUALIFICATION_ROUND_3": "Qualifying round 3", "ROUND_1": "Round 1", "ROUND_2": "Round 2",
    "ROUND_3": "Round 3", "ROUND_4": "Round 4",
}
"""football-data.org's stage words, as a page says them. A stage written in words (a
Wikipedia box's "Round of 32") is said as written."""

_NO_ARTICLE = frozenset({"la-liga", "serie-a", "ligue-1", "copa-del-rey"})
"""Names a sentence writes without "the": "in La Liga", but "in the Premier League". The Copa
del Rey reads "in the Copa del Rey" too, but a possessive ("Real Madrid’s Copa del Rey tie")
takes none: ``named`` is told which."""


# ------------------------------------------------------------------ words


def ordinal(n: int) -> str:
    """"1st", "2nd", "3rd", "4th", "11th", "21st"."""
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def place(row: StandingRow) -> str:
    """A row's place in words: "2nd", or "joint 7th" where clubs share it (ties stay ties)."""
    return f"joint {ordinal(row.position)}" if row.shared else ordinal(row.position)


def points(n: int) -> str:
    return f"{n} {'point' if n == 1 else 'points'}"


def matches_word(n: int) -> str:
    return f"{n} {'match' if n == 1 else 'matches'}"


def listing(names: Sequence[str]) -> str:
    """"A", "A and B", "A, B and C"."""
    items = list(names)
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def long_day(day: date, today: date) -> str:
    """"Saturday 28 November", with the year for a day outside today's season."""
    text = f"{FULL_DAYS[day.weekday()]} {day.day} {FULL_MONTHS[day.month - 1]}"
    return text if season_of(day) == season_of(today) else f"{text} {day.year}"


def named(config: CompetitionConfig, *, phase: bool = False, article: bool = True) -> str:
    """A competition as a sentence names it: "La Liga", "the Premier League", "the Champions
    League league phase" (``phase``); ``article`` false drops "the" (after a possessive)."""
    name = config.name + (" league phase" if phase and config.kind == "league_phase" else "")
    if not article or config.slug in _NO_ARTICLE:
        return name
    return f"the {name}"


def stage_label(stage: str | None) -> str | None:
    """A stage as a page says it: football-data.org's code in words, else as written."""
    if not stage:
        return None
    if stage in STAGE_LABELS:
        return STAGE_LABELS[stage]
    if stage.isupper() and " " not in stage:
        return stage.replace("_", " ").capitalize()
    return stage


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text and not text[:2].isupper() else text


def _club(ref: TeamRef) -> str:
    return ref.short or ref.name


# ------------------------------------------------------------------ a league's sentence


def league_answer(table: Table, config: CompetitionConfig, *, source: bool,
                  madrid: TeamRef | None = None, finished: bool = False) -> str | None:
    """The answer for a league or a league phase from its table (PR 6.4), in the table's own
    order. ``source``: the table is the source's own (else worked out here); ``madrid``: Real
    Madrid's club, on Real Madrid's competitions, whose place the sentence gives. ``None``
    where no club has played (the "starts on" sentence is the view's then)."""
    rows = list(table.rows)
    if not rows or all(row.played == 0 for row in rows):
        return None
    where = named(config, phase=True)
    first = rows[0]
    top = [row for row in rows if row.points == first.points]
    own = next((row for row in rows if madrid is not None and row.team.key == madrid.key),
               None)
    if len(top) > 1:
        names = listing([_club(row.team) for row in top])
        played = {row.played for row in top}
        after = f" after {matches_word(first.played)}" if len(played) == 1 else ""
        verb = "finished on" if finished else "have"
        each = f"{names} {verb} {points(first.points)} each{after} in {where}"
        if all(row.position == first.position for row in top):
            sentence = f"{each}, level on goal difference and goals scored too"
        elif source:
            sentence = f"{each}; the source’s table puts {_club(first.team)} first"
        else:
            reason = ("goal difference" if first.goal_difference != top[1].goal_difference
                      else "goals scored" if first.goals_for != top[1].goals_for else "name")
            sentence = (f"{each}; the table worked out here puts {_club(first.team)} first, "
                        f"on {reason}")
        if own is not None and own not in top:
            sentence += f"; {_club(own.team)} are {place(own)} with {points(own.points)}"
        return sentence + "."
    verb = "finished first in" if finished else "lead"
    sentence = (f"{_club(first.team)} {verb} {where} with {points(first.points)} from "
                f"{matches_word(first.played)}")
    rest = rows[1:]
    if rest:
        second = [row for row in rest if row.points == rest[0].points]
        gap = first.points - rest[0].points
        if own is not None and own in second and len(second) == 1:
            behind = f"{_club(own.team)} in {place(own)}"
        else:
            behind = listing([_club(row.team) for row in second])
        sentence += f", {gap} ahead of {behind}"
        if own is not None and own is not first and own not in second:
            sentence += f"; {_club(own.team)} are {place(own)} with {points(own.points)}"
    return sentence + "."


def not_started(config: CompetitionConfig, season: str, first_day: date | None,
                today: date) -> str:
    """A season with no result in the sources: "The 2026/27 Eredivisie starts on Friday 7
    August 2026." where its first listed kick-off is to come; else what the sources hold (a
    season file that lists no match, or no result, says nothing of whether it has begun)."""
    name = f"{season} {config.name}"
    if first_day is None:
        return f"The sources this site reads list no match of the {name} yet."
    if first_day < today:
        return f"The sources this site reads hold no result of the {name} yet."
    shown = long_day(first_day, today)
    if str(first_day.year) not in shown:
        shown = f"{shown} {first_day.year}"
    return f"The {name} starts on {shown}."


def _result_words(match: Match, side: str) -> str | None:
    """Real Madrid's (or ``side``'s) result in words: "won 3–0", "lost on penalties after
    1–1", "drew 2–2 after extra time"; ``None`` without a result."""
    home, away = match.result.home, match.result.away
    if home is None or away is None:
        return None
    goals_for, goals_against = (home, away) if side == "home" else (away, home)
    mine = "HOME_TEAM" if side == "home" else "AWAY_TEAM"
    other = "AWAY_TEAM" if side == "home" else "HOME_TEAM"
    if match.duration == "PENALTY_SHOOTOUT" and match.winner in (mine, other):
        verb = "won" if match.winner == mine else "lost"
        return f"{verb} on penalties after {goals_for}–{goals_against}"
    verb = ("won" if goals_for > goals_against else "lost" if goals_for < goals_against
            else "drew")
    extra = " after extra time" if match.duration == "EXTRA_TIME" else ""
    return f"{verb} {goals_for}–{goals_against}{extra}"


def tournament_answer(config: CompetitionConfig, season: str, final: Match | None,
                      last_day: date | None, today: date, *,
                      winner: TeamRef | None = None) -> str:
    """A finished tournament: football-data.org's season winner where it reports one (PR 6.4,
    "<Winner> won the 2026 World Cup."); else its final, as the source reports its result and
    winner; else its last day where no final is listed."""
    name = f"the {season} {config.name}"
    if winner is not None:
        return f"{_club(winner)} won {name}."
    if final is not None and final.winner in ("HOME_TEAM", "AWAY_TEAM"):
        side = "home" if final.winner == "HOME_TEAM" else "away"
        winner = final.home if side == "home" else final.away
        loser = final.away if side == "home" else final.home
        words = _result_words(final, side) or "won"
        result = words.split(" ", 1)[1] if words.startswith("won ") else ""
        day = _day_of(final)
        when = f", on {long_day(day, today)}" if day else ""
        detail = f", {result}" if result else ""
        return f"{_club(winner)} won {name} final against {_club(loser)}{detail}{when}."
    if last_day is not None:
        return (f"{name[0].upper()}{name[1:]} is finished: its last match was on "
                f"{long_day(last_day, today)}.")
    return f"{name[0].upper()}{name[1:]} is finished."


def _day_of(match: Match) -> date | None:
    return day_of(match)


# ------------------------------------------------------------------ Real Madrid's cup ties


def _venue(match: Match, madrid: TeamRef, *, neutral: bool) -> tuple[str, TeamRef]:
    """("home"|"away"|"v", the opponent) of a Madrid match."""
    side = "home" if match.home.key == madrid.key else "away"
    other = match.away if side == "home" else match.home
    return ("v" if neutral else side), other


def _tie_phrase(match: Match, madrid: TeamRef, *, neutral: bool) -> str:
    venue, other = _venue(match, madrid, neutral=neutral)
    return {"home": f"at home to {_club(other)}", "away": f"at {_club(other)}",
            "v": f"v {_club(other)}"}[venue]


def cup_answer(config: CompetitionConfig, last: Match | None, upcoming: Match | None,
               madrid: TeamRef, today: date) -> str:
    """Real Madrid's last tie in a cup the free sources carry only through Real Madrid
    (PR 6.4's cup shape), and the next where one is listed."""
    word = "tie" if config.slug == "copa-del-rey" else "match"
    neutral = config.slug == "supercopa"
    own = f"Real Madrid’s {{which}} {named(config, article=False)} {word}"
    parts = []
    if last is not None:
        side = "home" if last.home.key == madrid.key else "away"
        result = _result_words(last, side)
        stage = stage_label(last.stage)
        day = _day_of(last)
        text = own.format(which="last") + ": "
        text += f"{result} " if result else ""
        text += _tie_phrase(last, madrid, neutral=neutral)
        text += f" in the {_lower_first(stage)}" if stage else ""
        text += f" on {long_day(day, today)}" if day else ""
        parts.append(text)
    if upcoming is not None:
        venue, other = _venue(upcoming, madrid, neutral=neutral)
        where = {"home": "at home", "away": "away", "v": ""}[venue]
        stage = stage_label(upcoming.stage)
        day = _day_of(upcoming)
        text = (f"{_club(other)} {where}".strip() if venue != "v" else f"v {_club(other)}")
        text += f" in the {_lower_first(stage)}" if stage else ""
        text += f" on {long_day(day, today)}" if day else ""
        if parts:
            parts.append(f"next, {text}")
        else:
            parts.append(own.format(which="next") + f": {text}")
    if not parts:
        return no_tie(config)
    return "; ".join(parts) + "."


def no_tie(config: CompetitionConfig) -> str:
    word = "tie" if config.slug == "copa-del-rey" else "match"
    return (f"Wikipedia’s season article lists no Real Madrid {named(config, article=False)} "
            f"{word} yet.")


# ------------------------------------------------------------------ Leagues


def leagues_answer(places: Sequence[tuple[CompetitionConfig, StandingRow, int]],
                   upcoming: tuple[Match, CompetitionConfig] | None, madrid: TeamRef,
                   today: date, *, competitions: Sequence[CompetitionConfig] = ()) -> str:
    """Leagues' answer (PR 6.3): Real Madrid's place in each competition whose table is read
    (``places``: the competition, Madrid's row, the table's number of clubs), then the next
    Madrid match. Without a place, the competitions are named instead."""
    clauses = []
    for config, row, clubs in places:
        if config.kind == "league_phase":
            clauses.append(f"{place(row)} of {clubs} in {named(config, phase=True)}")
        else:
            clauses.append(f"{place(row)} in {named(config)}")
    if clauses:
        sentence = f"{_club(madrid)} are {listing(clauses)}"
    elif competitions:
        sentence = (f"{_club(madrid)}’s competitions this season are "
                    f"{listing([named(c) for c in competitions])}")
    else:
        sentence = f"{_club(madrid)}’s competitions this season aren’t in the sources read"
    if upcoming is not None:
        match, config = upcoming
        neutral = config.slug == "supercopa" or match.stage == "FINAL"
        venue, other = _venue(match, madrid, neutral=neutral)
        if match.status in ("IN_PLAY", "PAUSED"):
            sentence += (f"; in play now: {_club(match.home)} v {_club(match.away)} in "
                         f"{named(config)}")
        else:
            where = {"home": f"{_club(other)} at home", "away": f"{_club(other)} away",
                     "v": f"v {_club(other)}"}[venue]
            day = _day_of(match)
            when = f" on {long_day(day, today)}" if day else ""
            sentence += f"; next, {where} in {named(config)}{when}"
    return sentence + "."


def leader_line(rows: Sequence[StandingRow]) -> str | None:
    """A Leagues row's leader: "<club> lead", or "<a> and <b> level on points"."""
    if not rows or all(row.played == 0 for row in rows):
        return None
    top = [row for row in rows if row.points == rows[0].points]
    if len(top) > 1:
        names = [_club(r.team) for r in top[:3]] + (["others"] if len(top) > 3 else [])
        return f"{listing(names)} level on {points(rows[0].points)}"
    return f"{_club(rows[0].team)} lead"


def matchday_line(current: int | None, of: int | None, stage: str | None = None) -> str | None:
    """"Matchday 14 of 38", "League phase · Matchday 6 of 8", "Matchday 14", "Round of 16"."""
    if stage and stage not in ("REGULAR_SEASON", "LEAGUE_STAGE"):
        return stage_label(stage)
    if current is None:
        return None
    text = f"Matchday {current}" + (f" of {of}" if of else "")
    return f"League phase · {text}" if stage == "LEAGUE_STAGE" else text


def of_line(of: int | None) -> str | None:
    """"38 matchdays", where the current matchday isn't known."""
    return f"{of} matchdays" if of else None


def next_line(match: Match, madrid: TeamRef) -> str:
    """A Leagues card's next-match words: "Next: Norte, at home"."""
    venue, other = _venue(match, madrid, neutral=False)
    return f"{_club(other)}, {'at home' if venue == 'home' else 'away'}"


def moved_line(matchday: int) -> str:
    """A date of a matchday's list that is apart from the rest of the matchday's dates."""
    return f"Played apart from the rest of matchday {matchday}’s dates."


def zero_line() -> str:
    return NOT_STARTED_ORDER


def in_play_short(matches: Sequence[Match]) -> str | None:
    """The in-play note's short form for a phone (X-16), the whole sentence kept for a screen
    reader: "In play: Ribera v A FC, not counted yet"."""
    names = [f"{_club(m.home)} v {_club(m.away)}" for m in matches]
    if not names:
        return None
    if len(names) > 2:
        return f"{len(names)} matches in play, not counted yet"
    return f"In play: {listing(names)}, not counted yet"


def counted_live_line(matches: Sequence[Match]) -> str | None:
    """X-01, the rare case where the source's table counts a match in play and the season's
    rows weren't held to work out the settled one: the line says what the table shows,
    naming the matches it counts (never "aren't in the table")."""
    names = [f"{_club(m.home)} v {_club(m.away)}" for m in matches]
    if not names:
        return None
    if len(names) > 3:
        return (f"This table, the source’s, already counts {len(names)} matches in play at "
                "their results when it was read.")
    return (f"This table, the source’s, already counts {listing(names)}, in play, at "
            f"{'its result' if len(names) == 1 else 'their results'} when it was read.")


LINES: tuple[str, ...] = (
    LEAGUES_ORDER, TIES_ONLY, TIES_ONLY_LINE, IN_PLAY_LINE, ASSISTS_LINE, GOALS_ORDER,
    ASSISTS_ORDER, CLUBS_ORDER, MATCHES_ORDER, NOT_STARTED_ORDER, WIKI_UNREAD,
    *STAGE_LABELS.values(),
)
"""Every fixed sentence and label, for the copy-guard test (each shape is tested too)."""
