"""Every football sentence and label of Following (PR 6.8) and of Real Madrid's matchday squad
on the Match page (PR 6.2, section 2), written once.

The server writes these; the browser never composes one (R10). Each sentence takes only facts
the view read, and every number in it is a field of what the view read: a club's place is its
table row's, a next match its schedule's, a player's season his source's (R8). Days are
Madrid's (D2), in words.

**The answer** (PR 6.8's shapes, its example clubs replaced by the reader's):

- one club: "You follow Real Madrid; they play Norte at home in La Liga on Saturday 28
  November." (in play: "You follow Real Madrid; in play now: Real Madrid 1–0 Norte, as of
  20:41 Madrid time."; nothing to come: "…; no match of theirs to come is in the sources
  yet.");
- a list: "You follow 3 clubs and 2 players; next up, Real Madrid play Norte at home on
  Saturday 28 November.";
- nothing: "You don’t follow any club or player on this device yet.";
- a shared list: "This list holds 2 clubs and 1 player; next up, …".

**The order** (settled here, PLAN P3-B; P0 root step: "In the order you followed them" is
P3-B's to settle). The panel is asked with each kind's ids in one canonical order, the cache
key (PR 3.5), so the server cannot know the order a reader followed in, and the browser never
orders a list (R10). The page's order is the server's and is printed: Real Madrid first while
the reader follows them, then the other clubs A to Z; players A to Z; saved matches by
kick-off.

**The matchday squad.** Its title, subtitle, the "Not named" disclosure, the line that
withholds it and each of its checks in words. None of them says "injured", "suspended" or
"out" (MP-7): a player not named is "not named", and nothing more is said about why.

Every string here passes the copy guard (``scan_labels``); ``tests/test_season_following.py``
runs every shape through it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ..competitions import BY_SLUG
from ..derive import day_of
from ..model import Match, StandingRow, TeamRef
from .competitions_copy import listing, long_day, named, place

__all__ = [
    "TITLE", "SHARED_TITLE", "SHARED_SCOPE", "CLUBS", "PLAYERS", "SAVED", "MANAGE",
    "MANAGE_SUMMARY", "COPY_LIST", "CLEAR_LIST", "FOLLOW_ALL", "OPEN_MINE", "FOLLOW_MADRID",
    "EMPTY", "EMPTY_HINT", "SEARCH_LABEL", "SEARCH_BUTTON", "NOTHING", "ORDER_LINE",
    "PRIVACY_LINE", "SHARED_LINE", "NEXT", "IN_PLAY", "LAST", "FORM", "NO_NEXT", "NO_LAST",
    "NO_CLUBS", "NO_PLAYERS", "SOURCES_LINE", "LACKS", "ABOUT", "SQUAD_TITLE", "SQUAD_SUBTITLE",
    "SQUAD_ORDER", "NOT_NAMED", "SQUAD_WITHHELD", "SQUAD_UNCONFIRMED", "SQUAD_NOT_COVERED",
    "SQUAD_ABOUT",
    "CHECKS", "LINES", "answer", "counts", "places_line", "places_words", "club_said",
    "madrid_season", "scorer_season", "unread_clubs", "unknown_clubs", "unread_players",
    "unread_matches",
    "named_count", "scored", "not_named_label", "unjoined_line", "check_failed", "list_label",
    "sources_line",
]

TITLE = "Following"
SHARED_TITLE = "A shared list"
SHARED_SCOPE = "Following"
CLUBS = "Clubs"
PLAYERS = "Players"
SAVED = "Saved matches"
MANAGE = "Manage this list"
MANAGE_SUMMARY = "Unfollow, copy a link to this list, or clear it"
COPY_LIST = "Copy a link to this list"
CLEAR_LIST = "Clear this device’s list"
FOLLOW_ALL = "Follow all on this device"
OPEN_MINE = "Open your list"
FOLLOW_MADRID = "Follow Real Madrid"
EMPTY = "Follow clubs and players with the star on their pages."
EMPTY_HINT = "Or look one up:"
SEARCH_LABEL = "Search clubs, players and leagues"
SEARCH_BUTTON = "Search"
NOTHING = "You don’t follow any club or player on this device yet."
ORDER_LINE = ("Real Madrid first while you follow them, then clubs A to Z; players A to Z; "
              "saved matches by kick-off.")
PRIVACY_LINE = ("Your list stays on this device: no account and no cookie, and only the "
                "ids in it are sent, to ask for this page.")
SHARED_LINE = ("A list someone shared with you. It changes nothing on this device until you "
               "follow it.")
NEXT = "Next"
IN_PLAY = "In play"
LAST = "Last"
FORM = "Form"
NO_NEXT = "No match to come is in the sources yet."
SCHEDULES_LOADING = "their matches are still loading."
NO_LAST = "No result is in the sources yet."
NO_CLUBS = "Follow a club with the star on its page."
NO_PLAYERS = "Follow a player with the star on his page."
SOURCES_LINE = "Sources of this list: {names}."
LACKS = ("The free sources carry no line-ups, minutes, injuries or market values, so this "
         "page has none.")
ABOUT = (
    "Each club’s next match is the earliest one to come in the sources; its last result is "
    "the latest one finished.",
    "A club’s place is its league’s table as last read: football-data.org’s own, or worked "
    "out here from reported results where its order line says so.",
    "Form: the club’s last five finished matches in every competition this site reads, "
    "oldest first.",
    "A Real Madrid player’s season: Wikipedia’s season table, every competition added up. "
    "Another club’s player: his goals in the source’s list of scorers; appearances aren’t "
    "given, since no free source counts them.",
)

SQUAD_TITLE = "Real Madrid’s matchday squad"
SQUAD_SUBTITLE = "Named for this match: started or on the bench. The source doesn’t say which."
SQUAD_ORDER = "By position, then shirt number; a player with no number follows, by name."
NOT_NAMED = "Not named"
SQUAD_WITHHELD = "The matchday squad for this match can’t be confirmed from the sources."
SQUAD_UNCONFIRMED = "Real Madrid’s matchday squad isn’t confirmed for this match."
"""The one muted line where the squad is withheld (C01); the check not met is in About."""
SQUAD_NOT_COVERED = ("Matchday squads come from football-data.org, which lists them for La "
                     "Liga and the Champions League only.")
CHECKS: dict[int, str] = {
    1: ("Every Real Madrid player’s list of matches was read whole from football-data.org, "
        "three hours or more after kick-off."),
    2: "Between 11 and 23 players are named.",
    3: ("Every Real Madrid goal is named in Wikipedia’s match report, and each scorer is "
        "named for the match."),
    4: ("Each player is named for at least as many La Liga and Champions League matches as "
        "Wikipedia’s season table counts him appearing in."),
    5: ("Every player Wikipedia’s revisions record as appearing in this match is named for "
        "it."),
}
"""The checks the matchday squad passes before it is shown (PR 6.2's four, and a fifth that
holds the page together: the "Appeared" list under it never names a player this list leaves
off)."""
SQUAD_ABOUT = (
    "Real Madrid’s matchday squad: worked out here from football-data.org’s list of the "
    "matches each Real Madrid player was named for, turned round to the players named for "
    "this match. It says who was named, not who started or who came on.",
    "It is shown only where every check holds: " + " ".join(
        f"({n}) {text}" for n, text in CHECKS.items()),
    "Shirt numbers and positions are Wikipedia’s squad list’s; a player it doesn’t list "
    "takes football-data.org’s position and no number.",
)

LINES: tuple[str, ...] = (
    TITLE, SHARED_TITLE, SHARED_SCOPE, CLUBS, PLAYERS, SAVED, MANAGE, MANAGE_SUMMARY,
    COPY_LIST, CLEAR_LIST, FOLLOW_ALL, OPEN_MINE, FOLLOW_MADRID, EMPTY, EMPTY_HINT,
    SEARCH_LABEL, SEARCH_BUTTON, NOTHING, ORDER_LINE, PRIVACY_LINE, SHARED_LINE, NEXT, LAST,
    FORM, IN_PLAY, NO_NEXT, NO_LAST, NO_CLUBS, NO_PLAYERS, LACKS, *ABOUT, SQUAD_TITLE,
    SQUAD_SUBTITLE, SQUAD_ORDER, NOT_NAMED, SQUAD_WITHHELD, SQUAD_UNCONFIRMED, SQUAD_NOT_COVERED,
    *CHECKS.values(),
    *SQUAD_ABOUT,
)
"""Every fixed string this module serves, for the copy-guard test."""



# ------------------------------------------------------------------ small words


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def counts(clubs: int, players: int, matches: int) -> str:
    """"3 clubs and 2 players", "1 club, 1 player and 2 matches": each kind followed, in
    that order, a kind with none left out; "nothing" where every kind is empty."""
    parts = [text for n, text in ((clubs, _count(clubs, "club", "clubs")),
                                  (players, _count(players, "player", "players")),
                                  (matches, _count(matches, "match", "matches"))) if n]
    return listing(parts) if parts else "nothing"


def _day(match: Match, today: date) -> str | None:
    found = day_of(match)
    return long_day(found, today) if found is not None else None


def _venue(club: TeamRef, match: Match, same) -> str:
    """"at home", "away" or "" (the Supercopa's neutral ground: no venue word)."""
    if match.competition == "supercopa":
        return ""
    if same(club, match.home):
        return "at home"
    if same(club, match.away):
        return "away"
    return ""


def _other(club: TeamRef, match: Match, same) -> TeamRef:
    return match.away if same(club, match.home) else match.home


def _result(match: Match) -> str:
    home, away = match.result.home, match.result.away
    if home is None or away is None:
        return f"{match.home.short} v {match.away.short}"
    return f"{match.home.short} {home}–{away} {match.away.short}"


def club_said(club: TeamRef, match: Match, today: date, same, *, with_comp: bool) -> str:
    """"Real Madrid play Norte at home in La Liga on Saturday 28 November" (``with_comp``
    names the competition)."""
    other = _other(club, match, same)
    venue = _venue(club, match, same)
    config = BY_SLUG.get(match.competition)
    comp = f" in {named(config)}" if with_comp and config is not None else ""
    day = _day(match, today)
    when = f" on {day}" if day else ""
    return f"{club.short} play {other.short}{' ' + venue if venue else ''}{comp}{when}"


def _in_play(match: Match, asof: str | None) -> str:
    asof_text = f", as of {asof} Madrid time" if asof else ""
    return f"in play now: {_result(match)}{asof_text}"


def _saved_said(match: Match, today: date) -> str:
    config = BY_SLUG.get(match.competition)
    comp = f" in {named(config)}" if config is not None else ""
    day = _day(match, today)
    when = f" on {day}" if day else ""
    return f"{match.home.short} v {match.away.short}{comp}{when}"


# ------------------------------------------------------------------ the answer


def answer(clubs: Sequence[TeamRef], *, club_count: int, players: int, matches: int,
           today: date, same, next_up: tuple[TeamRef | None, Match] | None,
           live: tuple[Match, str | None] | None, shared: bool = False,
           read: bool = True) -> str:
    """The page's answer for the list the view read (PR 6.8). ``clubs`` are the clubs read,
    in the board's order, of ``club_count`` followed; ``next_up`` is the soonest match to come
    (with the followed club it is about, or ``None`` for a saved match), ``live`` a match in
    play (with the time it was checked, Madrid's clock); ``same`` is the crosswalk's club
    rule."""
    if not club_count and not players and not matches:
        return "This list holds no club or player." if shared else NOTHING
    lead = "This list holds" if shared else "You follow"
    only_club = club_count == 1 and len(clubs) == 1 and not players and not matches
    head = f"{lead} {clubs[0].short}" if only_club else (
        f"{lead} {counts(club_count, players, matches)}")
    if live is not None:
        return f"{head}; {_in_play(*live)}."
    if next_up is None:
        if only_club and not read:
            # The schedules weren't read: never "no match … in the sources" (V1-A2-06).
            return f"{head}; {SCHEDULES_LOADING}"
        if only_club:
            return f"{head}; no match of theirs to come is in the sources yet."
        return f"{head}."
    club, match = next_up
    if club is None:
        return f"{head}; next up, {_saved_said(match, today)}."
    if only_club:
        said = club_said(club, match, today, same, with_comp=True)
        return f"{head}; they{said[len(club.short):]}."
    return f"{head}; next up, {club_said(club, match, today, same, with_comp=False)}."


# ------------------------------------------------------------------ a club's card


def places_words(found: Sequence[tuple[str, StandingRow]]) -> list[str]:
    """"1st in La Liga", "joint 3rd in the Champions League league phase": a club's place in
    each league table read (competition slug, its row), in the order given."""
    out = []
    for slug, row in found:
        config = BY_SLUG.get(slug)
        if config is None:
            continue
        out.append(f"{place(row)} in {named(config, phase=True)}")
    return out


def places_line(found: Sequence[tuple[str, StandingRow]]) -> str | None:
    """The card's place line, every league together ("1st in La Liga and 1st in the
    Champions League league phase"); ``None`` where no table holds the club."""
    words = places_words(found)
    return listing(words) if words else None


def unread_clubs(n: int) -> str:
    return (f"{_count(n, 'club', 'clubs')} you follow {'is' if n == 1 else 'are'} still "
            "loading.")


def unknown_clubs(n: int) -> str:
    return (f"{_count(n, 'club', 'clubs')} you follow {'isn’t' if n == 1 else 'aren’t'} in the "
            "sources this site reads.")


def unread_players(n: int) -> str:
    return (f"{_count(n, 'player', 'players')} you follow {'isn’t' if n == 1 else 'aren’t'} "
            "in the squads read so far.")


def unread_matches(n: int) -> str:
    return (f"{_count(n, 'saved match', 'saved matches')} {'isn’t' if n == 1 else 'aren’t'} "
            "in the sources this site reads right now.")


def list_label(kind: str, name: str) -> str:
    """A list's accessible name: "Real Madrid: next match"."""
    return f"{name}: {kind}"


def sources_line(names: Sequence[str]) -> str | None:
    return SOURCES_LINE.format(names=listing(list(names))) if names else None


# ------------------------------------------------------------------ a player's season


def madrid_season(apps: int | None, goals: int | None) -> str | None:
    """A Real Madrid player's season, every competition added up (Wikipedia): "3 goals in 4
    appearances, all competitions", "No goal in 4 appearances, all competitions", "No
    appearance yet in any competition"; ``None`` where the table
    doesn't give both in full (R8: a partial sum is never shown as the whole)."""
    if apps is None or goals is None:
        return None
    if apps == 0:
        return "No appearance yet in any competition"
    goal_words = "No goal" if goals == 0 else _count(goals, "goal", "goals")
    return f"{goal_words} in {_count(apps, 'appearance', 'appearances')}, all competitions"


def scorer_season(slug: str, goals: int | None) -> str | None:
    """Another club's player: "3 La Liga goals" from the source's scorers list; "No La Liga
    goal in the source’s list of scorers" where the list is read and does not hold him."""
    config = BY_SLUG.get(slug)
    if config is None:
        return None
    if not goals:
        return f"No {config.name} goal in the source’s list of scorers"
    return f"{goals} {config.name} {'goal' if goals == 1 else 'goals'}"


# ------------------------------------------------------------------ the matchday squad


def named_count(n: int) -> str:
    return f"{n} named"


def scored(n: int) -> str:
    """A named player's goals in the match, for a screen reader: "scored once", "scored
    twice", "scored 3"."""
    return {1: "scored once", 2: "scored twice"}.get(n, f"scored {n}")


def not_named_label(n: int) -> str:
    return f"{NOT_NAMED} ({n})"


def unjoined_line(names: Sequence[str]) -> str | None:
    """Squad-list players football-data.org's squad doesn't join: whether they were named
    isn't known, and the page says so rather than call them not named (R8)."""
    if not names:
        return None
    verb = "isn’t" if len(names) == 1 else "aren’t"
    return (f"{listing(list(names))} {verb} joined to football-data.org’s squad, so whether "
            f"{'he was' if len(names) == 1 else 'they were'} named isn’t known.")


def check_failed(number: int) -> str:
    """The check that withheld the squad, in words, for the line under the withheld line."""
    return f"Check not met: {CHECKS[number][0].lower()}{CHECKS[number][1:]}"

