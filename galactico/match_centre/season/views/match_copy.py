"""Every football sentence and label of the Match page (PR 6.2), written once.

The server writes these; the browser never composes one (R10). Each sentence takes only facts
the reply carries, and ``answer`` also returns them as ``fields`` (MP-2: every number in the
answer is a field of the reply: the result, the half-time result, the positions before
kick-off and the scorers' counts). Dates and times in a sentence are Madrid's (D2), and say so.

**Who a sentence leads with.** A Real Madrid match is written Madrid first, as a sentence about
Real Madrid reads ("Real Madrid beat Norte 3–1 at home", "Real Madrid lost 1–2 at Ribera"); any
other match leads with its winner ("Norte won 2–0 at Ribera"), or with the home club for a
draw or a match still to come ("Ribera host Norte"), as a fixture does (B17).

**Scorers.** The scorers of the side the sentence leads with are named only where the source
names every one of that side's goals, in the order of each player's first goal, with his
count in words ("Kai Delantero scored twice, Nico Enlace one"). An own goal is counted for the
side it was given to, and said as one ("plus an own goal"), never as the player's goal.

Every string here passes the copy guard (``scan_labels``); ``tests/test_season_match.py`` runs
every shape through it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from ...kickoff import from_utc
from ..competitions import BY_SLUG
from ..model import GoalEvent, Match, StandingRow
from .matches_copy import builder_action, long_day, result_phrase, round_label, short_day

__all__ = [
    "LACKS", "STRIP_ORDER", "BEFORE_KICKOFF", "DELAY_NOTE", "TAB_NAMES", "SEGMENTS",
    "SEGMENT_NAMES",
    "GOALS", "APPEARED", "FACTS", "FORM", "H2H", "TABLE", "FULL_TABLE", "TIMELINE_ORDER",
    "APPEARED_ORDER", "FORM_ORDER", "H2H_ORDER", "AFTER_RULE", "BEFORE_RULE", "NOW_SOURCE",
    "NOW_DERIVED", "Answer", "comp_phrase", "comp_name", "eyebrow", "ordinal", "answer",
    "minute", "no_goal_source", "APPEARED_HEAD", "appeared_label", "revision_day",
    "appeared_count", "movement", "fixture_day",
    "form_caption", "form_from", "h2h_summary", "h2h_side", "sources_lines", "about_lines",
    "announce_goal", "announce_result", "title", "LINES", "BUILDER_REPLAY", "builder_action",
]

LACKS = ("Line-ups, cards, substitutions and match statistics aren’t in the free sources this "
         "site reads.")
"""Summary's last line (MP-6): printed once on the page, and nowhere else."""
BEFORE_KICKOFF = "Goals appear here once the match starts, where the free sources name them."
DELAY_NOTE = "This feed can run behind the broadcast; the delay isn’t published."
"""Under an in-play result, once (PR 4.4)."""

TAB_NAMES = {"summary": "Summary", "table": "Table", "form": "Form", "h2h": "Head-to-head"}
SEGMENTS = ("before", "after", "now")
"""The Table tab's three tables, in the order the control lists them (PLAN P2-A)."""
SEGMENT_NAMES = {"before": "Before kick-off", "after": "After full time", "now": "Now"}

GOALS = "Goals"
APPEARED = "Appeared for Real Madrid"
FACTS = "Match facts"
FORM = "Form"
H2H = "Head-to-head"
TABLE = "Table"
FULL_TABLE = "Full table"

BUILDER_REPLAY = "What the criteria picked before this match"
"""X-03: a played Real Madrid match's way into the lineup builder's replay (``?match=``)."""


TIMELINE_ORDER = "Goals by minute; a goal the source gives no minute goes last."
APPEARED_ORDER = "By position, then shirt number."
FORM_ORDER = "Each club’s results newest first, with its own goals first."
STRIP_ORDER = "Each club’s last five results before kick-off, oldest first."
H2H_ORDER = "Meetings newest first."
BEFORE_RULE = ("Before kick-off: worked out here from the results on days before the match "
               "(Madrid time), so a result later the same day isn’t counted.")
AFTER_RULE = "After full time: the table before kick-off with this match’s result added."
NOW_SOURCE = "Now: football-data.org’s table, as the source publishes it."
NOW_DERIVED = "Now: worked out here from every result reported so far."
APPEARED_RULE = ("Appeared for Real Madrid: worked out here from Wikipedia’s appearance table, "
                 "as the change in each player’s count between the revision before this match "
                 "and the revision after it. It says who appeared, not who started or for how "
                 "long.")
FORM_RULE = ("Form: each club’s last five results on days before the match (Madrid time), in "
             "the competitions this page reads; fewer where the sources hold fewer.")
H2H_RULE = ("Head-to-head: counted here from the match lists, meetings on days before this "
            "match only; football-data.org’s own head-to-head totals aren’t used.")
GROUND_RULE = ("Ground: the match’s own ground where Wikipedia or OpenLigaDB states it; for a "
               "league match otherwise, the home club’s ground as football-data.org lists it, "
               "labelled so.")

MADRID = "Real Madrid"
_NUMBERS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_LIVE = frozenset({"IN_PLAY", "PAUSED"})


def _number(n: int) -> str:
    return _NUMBERS[n] if 0 <= n < len(_NUMBERS) else str(n)


def _listing(names: Sequence[str]) -> str:
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# ------------------------------------------------------------------ names and labels


def title(match: Match) -> str:
    """The H1 (PR 6.2): "<Home> v <Away>"."""
    return f"{match.home.short} v {match.away.short}"


def comp_name(slug: str) -> str:
    config = BY_SLUG.get(slug)
    return config.name if config else slug


def comp_phrase(slug: str) -> str:
    """A competition inside a sentence: "La Liga", "the Champions League"."""
    name = comp_name(slug)
    return name if name.startswith(("La Liga", "Serie A", "Ligue 1")) else f"the {name}"


def eyebrow(match: Match) -> str:
    """The header's competition line (PR 6.2): "La Liga · Matchday 14", "Champions League ·
    League phase · Matchday 5", "Copa del Rey · First round"."""
    parts = [comp_name(match.competition)]
    label = round_label(match)
    if label:
        parts.append(label)
    return " · ".join(parts)


def ordinal(position: int, shared: bool = False) -> str:
    """"1st", "22nd", "13th"; a shared position is "joint 7th" (ties stay ties)."""
    if 10 <= position % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(position % 10, "th")
    return f"{'joint ' if shared else ''}{position}{suffix}"


def minute(event: GoalEvent) -> str:
    """A goal's minute as the source gives it: "52’", "90+2’"; "—" where it gives none."""
    if event.minute is None:
        return "—"
    return f"{event.minute}+{event.added}’" if event.added else f"{event.minute}’"


def no_goal_source(slug: str) -> str:
    """The line in place of the timeline where no goal source covers the competition (MP-5)."""
    return f"Goal scorers for {comp_phrase(slug)} aren’t in the free sources this site reads."


# ------------------------------------------------------------------ the answer


@dataclass(frozen=True)
class Answer:
    """The page's sentence and the facts it states (``fields``: the JSON's
    ``answer_fields``)."""

    sentence: str
    fields: dict = field(default_factory=dict)


def _scorers(events: Sequence[GoalEvent], side: str, goals: int) -> tuple[str, list] | None:
    """The scorers of ``side``'s ``goals`` goals: "Kai Delantero scored twice, Nico Enlace
    one"; ``None`` where the events do not name every one of them."""
    mine = [e for e in events if e.side == side]
    if goals <= 0 or len(mine) != goals or any(not e.own_goal and not e.scorer for e in mine):
        return None
    counts: dict[str, int] = {}
    for event in mine:
        if not event.own_goal:
            counts[event.scorer] = counts.get(event.scorer, 0) + 1
    own = sum(1 for e in mine if e.own_goal)
    fields = [{"name": name, "goals": n} for name, n in counts.items()]
    if own:
        fields.append({"name": "own goal", "goals": own})
    if not counts:
        said = ("the goal was an own goal" if own == 1
                else f"all {_number(own)} goals were own goals")
        return said, fields
    groups: dict[int, list[str]] = {}
    for name, n in counts.items():
        groups.setdefault(n, []).append(name)
    ordered = sorted(groups.items(), key=lambda item: -item[0])
    if len(ordered) == 1 and ordered[0][0] == 1:
        said = f"{_listing(ordered[0][1])} scored"
    else:
        parts = []
        for at, (n, names) in enumerate(ordered):
            each = " each" if len(names) > 1 else ""
            if at == 0:
                count = "twice" if n == 2 and len(names) == 1 else _number(n)
                parts.append(f"{_listing(names)} scored {count}{each}")
            else:
                parts.append(f"{_listing(names)} {_number(n)}{each}")
        said = ", ".join(parts)
    if own:
        said += ", plus an own goal" if own == 1 else f", plus {_number(own)} own goals"
    return said, fields


def _half_time(match: Match, side: str, fields: dict) -> str:
    """"after trailing 1–0 at half-time" where the side the sentence leads with trailed at
    half-time and did not lose; "after leading 1–0 at half-time" where it led and did not win.
    The half-time result is written larger first, as a lead is said."""
    other = "away" if side == "home" else "home"
    mine, theirs = getattr(match.half_time, side), getattr(match.half_time, other)
    full_mine, full_theirs = getattr(match.result, side), getattr(match.result, other)
    if None in (mine, theirs, full_mine, full_theirs):
        return ""
    fields["half_time"] = {"home": match.half_time.home, "away": match.half_time.away}
    high, low = max(mine, theirs), min(mine, theirs)
    if mine < theirs and full_mine >= full_theirs:
        return f" after trailing {high}–{low} at half-time"
    if mine > theirs and full_mine <= full_theirs:
        return f" after leading {high}–{low} at half-time"
    return ""


def _positions(positions: Sequence[tuple[str, StandingRow]] | None, fields: dict) -> str:
    """"; Real Madrid are 2nd and Norte 5th": the table before kick-off (R9)."""
    if not positions:
        return ""
    fields["positions"] = [{"club": key, "position": row.position, "shared": row.shared}
                           for key, row in positions]
    (_, first), (_, second) = positions
    return (f"; {first.team.short} are {ordinal(first.position, first.shared)} and "
            f"{second.team.short} {ordinal(second.position, second.shared)}")


def _finished(match: Match, madrid: str | None, events: Sequence[GoalEvent] | None,
              fields: dict) -> str:
    home, away = match.home.short, match.away.short
    comp = comp_phrase(match.competition)
    h, a = match.result.home, match.result.away
    if h is None or a is None:
        return f"{home} v {away} in {comp} has finished; the source reports no result yet."
    fields["result"] = {"home": h, "away": a}
    if match.duration == "PENALTY_SHOOTOUT" and match.winner in ("HOME_TEAM", "AWAY_TEAM"):
        winner, loser = (home, away) if match.winner == "HOME_TEAM" else (away, home)
        drawn = f" after a {h}–{a} draw" if h == a else ""
        return f"{winner} beat {loser} on penalties in {comp}{drawn}."
    extra = " after extra time" if match.duration == "EXTRA_TIME" else ""
    if madrid is not None:
        side = madrid
        mine, theirs = (h, a) if side == "home" else (a, h)
        opponent = away if side == "home" else home
        outcome = "W" if mine > theirs else "L" if mine < theirs else "D"
        phrase = result_phrase(outcome, mine, theirs, opponent, home=side == "home")
        lead = f"Real Madrid {phrase}"
    elif h > a:
        side, mine = "home", h
        lead = f"{home} beat {away} {h}–{a} at home"
    elif a > h:
        side, mine = "away", a
        lead = f"{away} won {a}–{h} at {home}"
    else:
        return f"{home} and {away} drew {h}–{a} in {comp}{extra}."
    sentence = f"{lead} in {comp}{extra}{_half_time(match, side, fields)}"
    if events is not None and mine > 0:
        found = _scorers(events, side, mine)
        if found is not None:
            sentence += f"; {found[0]}"
            fields["scorers"] = found[1]
    return sentence + "."


def answer(match: Match, *, day: date | None, clock: str | None, asof: str | None,
           madrid: str | None, events: Sequence[GoalEvent] | None,
           positions: Sequence[tuple[str, StandingRow]] | None = None) -> Answer:
    """The Match page's sentence (PR 6.2's shapes).

    ``day`` and ``clock`` are the kick-off's Madrid day and wall-clock time; ``asof`` the
    Madrid time the result was read (in play); ``madrid`` Real Madrid's side ("home",
    "away") or ``None``; ``events`` the goal events read (``None`` where not read);
    ``positions`` the two clubs' rows of the table before kick-off, in the order the sentence
    names them (R9; league and league-phase matches only, and only where a result counted)."""
    fields: dict = {"match": match.key, "status": match.status}
    home, away = match.home.short, match.away.short
    comp = comp_phrase(match.competition)
    status = match.status
    when = long_day(day) if day else None
    if status in _LIVE:
        word = "In play" if status == "IN_PLAY" else "Paused"
        h, a = match.result.home, match.result.away
        fields["as_of"] = asof
        tail = f", as of {asof} Madrid time" if asof else ""
        if h is None or a is None:
            return Answer(f"{word}: {home} v {away} in {comp}, no result reported yet{tail}.",
                          fields)
        fields["result"] = {"home": h, "away": a}
        return Answer(f"{word}: {home} {h}–{a} {away}{tail}.", fields)
    if status == "FINISHED":
        return Answer(_finished(match, madrid, events, fields), fields)
    if status == "AWARDED":
        h, a = match.result.home, match.result.away
        if h is not None and a is not None:
            fields["result"] = {"home": h, "away": a}
        winner = {"HOME_TEAM": home, "AWAY_TEAM": away}.get(match.winner or "")
        if winner is None and h is not None and a is not None and h != a:
            winner = home if h > a else away
        to = f" to {winner}" if winner else ""
        return Answer(f"{home} v {away} in {comp} was awarded{to}, as the source reports.",
                      fields)
    if status == "TIMED" and when:
        fields["kickoff"] = clock
        at = f" at {clock} Madrid time" if clock else ""
        return Answer(f"{home} host {away} in {comp} on {when}{at}"
                      f"{_positions(positions, fields)}.", fields)
    if status in ("TIMED", "SCHEDULED"):
        on = f" on {when}" if when else ""
        return Answer(f"{home} host {away} in {comp}{on}; the kick-off time isn’t confirmed "
                      "yet.", fields)
    words = {"POSTPONED": "postponed", "SUSPENDED": "suspended",
             "CANCELLED": "cancelled"}.get(status, status.lower())
    return Answer(f"{home} v {away} in {comp} is {words}, as the source reports.", fields)


# ------------------------------------------------------------------ sections


APPEARED_HEAD = "Appeared, starting or as a substitute (Wikipedia’s appearance table"
"""The appeared list's label up to its revision (PLAN P2-A): the only place it says
"starting"."""


def appeared_label(revised: str | None) -> str:
    """The appeared list's label: "Appeared, starting or as a substitute (Wikipedia’s
    appearance table, revision of 25 November 2026)"."""
    day = f", revision of {revision_day(revised)}" if revised else ""
    return f"{APPEARED_HEAD}{day})"


def revision_day(revised: str) -> str:
    """A revision's day as the label writes it: "25 November 2026", Madrid's day of the edit
    (root step V3, N-G04: the footer's "last edited" is Madrid's day too, so a revision made
    at 23:30 UTC is not dated a day earlier here than there)."""
    try:
        instant = datetime.fromisoformat(revised.replace("Z", "+00:00"))
    except ValueError:
        return _long_date(revised)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    day = from_utc(instant, "CET").date()
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def appeared_count(n: int) -> str:
    return f"{n} {'player' if n == 1 else 'players'}"


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def _long_date(stamp: str) -> str:
    """"25 November 2026" from an ISO stamp (its UTC day, as Wikipedia stamps a revision)."""
    day = date.fromisoformat(stamp[:10])
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def movement(changes: Sequence[tuple[str, int, int, bool]]) -> str:
    """"After this result, Real Madrid moved up 2 places to 1st and A FC stayed 4th." from
    (club, place before, place after, shared after) for each club, in the order given."""
    phrases = []
    for club, before, after, shared in changes:
        place = ordinal(after, shared)
        moved = before - after
        if moved > 0:
            phrases.append(f"{club} moved up {moved} {'place' if moved == 1 else 'places'} "
                           f"to {place}")
        elif moved < 0:
            phrases.append(f"{club} moved down {-moved} {'place' if moved == -1 else 'places'} "
                           f"to {place}")
        else:
            phrases.append(f"{club} stayed {place}")
    return f"After this result, {_listing(phrases)}." if phrases else ""


def form_caption(count: int, asked: int) -> str:
    """The true count (R8-3): never padded."""
    if count >= asked:
        return f"Last {asked} results before kick-off, newest first."
    if count == 0:
        return "No earlier result is in the sources this season."
    noun = "result is" if count == 1 else "results are"
    return f"{count} of {asked}: only {_number(count)} earlier {noun} in the sources this season."


def form_from(slugs: Sequence[str]) -> str:
    """The competitions a club's form was looked for in: "From La Liga and the Champions
    League." """
    if not slugs:
        return ""
    return f"From {_listing([comp_phrase(s) for s in slugs])}."


def h2h_summary(meetings: int, home: str, away: str, wins: int, draws: int,
                losses: int, *, read: bool = True) -> str:
    """The head-to-head's sentence: the count and how each side came out (``wins`` and
    ``losses`` are the home club's). While a season it looks in isn't read yet (``read``
    false), the count is "in the seasons read" (X-05(b), the builder's opponent card's
    rule), never a settled total."""
    if meetings == 0:
        return ""
    before = "before this match" if read else "before this match in the seasons read"
    if meetings == 1:
        who = home if wins else away if losses else None
        return (f"1 meeting {before}, which {who} won." if who
                else f"1 meeting {before}, which was drawn.")
    return (f"{meetings} meetings {before}: {home} won {wins}, {away} won {losses}, "
            f"{draws} drawn.")


def h2h_side(club: str) -> str:
    """A side's part of the head-to-head bar: "Real Madrid wins"."""
    return f"{club} wins"


def sources_lines(credits: Sequence[str], *, goals: Sequence[str] = ()) -> list[str]:
    """What "About these numbers" says each element comes from, for the sources used."""
    lines = []
    if "football_data_org" in credits:
        lines.append("The result, the half-time result, the kick-off time, the status and the "
                     "referee are reported by football-data.org.")
    free = [name for key, name in (("openfootball", "OpenFootball"),
                                   ("openligadb", "OpenLigaDB")) if key in credits
            and key not in goals]
    if free:
        lines.append(f"Fixtures and results are reported by {_listing(free)}.")
    if "openligadb" in goals:
        lines.append("Goals and scorers: OpenLigaDB’s goal reports, each with the minute and "
                     "the result after it, as the feed lists them.")
    if "wikipedia" in credits:
        lines.append("Real Madrid’s goals, ground, attendance and report link, and their cup "
                     "ties, come from Wikipedia’s season article (CC BY-SA), read through "
                     "MediaWiki.")
    return lines


def about_lines(*, goals: bool, table: bool, after: bool, appeared: bool,
                h2h: bool) -> list[str]:
    """The declared rules and orders the page prints in About (R1), for what it shows."""
    lines = [TIMELINE_ORDER] if goals else []
    if appeared:
        lines += [APPEARED_RULE, APPEARED_ORDER]
    lines += [FORM_RULE, FORM_ORDER, STRIP_ORDER]
    if table:
        lines.append(BEFORE_RULE)
    if after:
        lines.append(AFTER_RULE)
    if h2h:
        lines += [H2H_RULE, H2H_ORDER]
    lines.append(GROUND_RULE)
    return lines


# ------------------------------------------------------------------ the live line


def announce_goal(match: Match, scorer: str, club: str) -> str:
    """A poll's polite line where the goal feed names the scorer of the newest goal."""
    return (f"Goal reported: {scorer} for {club}. {match.home.short} {match.result.home}–"
            f"{match.result.away} {match.away.short}.")


def announce_result(match: Match) -> str:
    """A poll's polite line where no source names the scorer (PLAN 1.3)."""
    return (f"Result now {match.home.short} {match.result.home}–{match.result.away} "
            f"{match.away.short}.")


def fixture_day(day: date) -> str:
    """A meeting's or a result's day in a list: "Sat 22 Aug 2026"."""
    return f"{short_day(day)} {day.year}"


LINES: tuple[str, ...] = (
    LACKS, BEFORE_KICKOFF, DELAY_NOTE, *TAB_NAMES.values(), *SEGMENT_NAMES.values(), GOALS,
    APPEARED, FACTS, FORM, H2H, TABLE, FULL_TABLE, TIMELINE_ORDER, APPEARED_ORDER, FORM_ORDER,
    H2H_ORDER, STRIP_ORDER, BEFORE_RULE, AFTER_RULE, NOW_SOURCE, NOW_DERIVED, APPEARED_RULE,
    FORM_RULE, H2H_RULE, GROUND_RULE,
)
"""The fixed sentences, for the copy-guard test (the shapes are tested one by one)."""
