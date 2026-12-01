"""The sentences of Search (PR 6.7): every one the page and its suggestions serve is written
here, from the counts the view hands over, so a test runs every shape through the copy guard
(R3) and recomputes every count (R8). Nothing here reads a source; the browser writes none of
them (R10).

The shapes:

- no search: "Find a club, a player or a league in the competitions this site reads.";
- a search: "3 clubs, 12 players and 1 competition match “real”." (a kind with none is left
  out; "1 player matches “kai”.");
- nothing found: "No club, player or league called “xyz” in the sources this site reads.";
- the coverage line: "Search covers the clubs and squads of 12 competitions." and, where some
  aren't held yet, "3 are still loading.";
- the suggestions' count, read out politely: "8 of 16 results. Enter shows them all."
"""

from __future__ import annotations

from collections.abc import Mapping

__all__ = [
    "TITLE", "EMPTY_ANSWER", "ORDER_LINE", "RULE_LINE", "SOURCE_LINE", "KEYLESS_LINE",
    "KEYLESS_UNREAD_LINE",
    "TYPE_NAMES", "GROUP_TITLES", "LABEL", "PLACEHOLDER", "SUBMIT", "START_TITLE",
    "SQUAD_TITLE", "SQUAD_ORDER", "CLEAR", "LINES", "none_of_kind", "answer",
    "coverage_line", "suggestion_count", "show_all", "result_words",
]

TITLE = "Search"
EMPTY_ANSWER = "Find a club, a player or a league in the competitions this site reads."
ORDER_LINE = ("Exact matches first, then names that start with your search, then the rest; "
              "Real Madrid first within each; then A to Z.")
"""PR 6.7's declared order, printed on the page (SR-2)."""
RULE_LINE = ("Accents and case are set aside, hyphens, apostrophes and full stops count as "
             "spaces, and a search matches the start of any word of a name.")
"""The declared matching rule (PR 6.7), in About."""
SOURCE_LINE = ("Search reads only what this site already holds: the clubs and squads "
               "football-data.org lists for each competition, and Real Madrid’s squad from "
               "Wikipedia. It asks no source anything new.")
KEYLESS_LINE = ("Search covers the competitions this site reads, Real Madrid and Real Madrid’s "
                "squad: other clubs’ squads come from a source this site can’t reach right "
                "now.")
KEYLESS_UNREAD_LINE = ("Search covers the competitions this site reads and Real Madrid: Real "
                       "Madrid’s squad list couldn’t be read just now, and other clubs’ squads "
                       "come from a source this site can’t reach right now.")
"""The keyless line where Wikipedia's squad list wasn't read: never "covers the squad" while
it holds none (P4 root step, R8)."""
TYPE_NAMES = {"all": "All", "club": "Clubs", "player": "Players", "competition": "Leagues"}
"""The type filter strip (PR 6.7), in this order."""
GROUP_TITLES = {"club": "Clubs", "player": "Players", "competition": "Leagues"}
LABEL = "Search clubs, players and leagues"
"""The search field's accessible name, in the header and on the page (PR 3.2)."""
PLACEHOLDER = "Club, player or league"
SUBMIT = "Search"
START_TITLE = "Every competition this site reads"
SQUAD_TITLE = "Squad"
SQUAD_ORDER = "By shirt number (Wikipedia’s squad list), then A to Z."
CLEAR = "Clear the search"

LINES: tuple[str, ...] = (
    TITLE, EMPTY_ANSWER, ORDER_LINE, RULE_LINE, SOURCE_LINE, KEYLESS_LINE, KEYLESS_UNREAD_LINE,
    *TYPE_NAMES.values(), *GROUP_TITLES.values(), LABEL, PLACEHOLDER, SUBMIT, START_TITLE,
    SQUAD_TITLE, SQUAD_ORDER, CLEAR,
)
"""Every fixed string of this module, for the copy-guard test."""

_WORDS = {"club": ("club", "clubs"), "player": ("player", "players"),
          "competition": ("competition", "competitions")}


def _count(n: int, kind: str) -> str:
    one, many = _WORDS[kind]
    return f"{n} {one if n == 1 else many}"


def _listing(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def answer(q: str, counts: Mapping[str, int]) -> str:
    """The answer to search ``q`` with ``counts`` by kind (club, player, competition)."""
    if not q:
        return EMPTY_ANSWER
    parts = [_count(counts[kind], kind) for kind in ("club", "player", "competition")
             if counts.get(kind)]
    if not parts:
        return f"No club, player or league called “{q}” in the sources this site reads."
    verb = "matches" if sum(counts.values()) == 1 else "match"
    return f"{_listing(parts)} {verb} “{q}”."


def not_read_yet(q: str, loading: int) -> str:
    """No result while covered competitions are still loading (V1-A2-06): never "no club
    called … in the sources"."""
    unit = "competition is" if loading == 1 else "competitions are"
    return (f"“{q}” isn’t among the clubs and players read so far; {loading} {unit} still "
            "loading.")


KEYLESS_SCOPE = ("Without football-data.org, search finds the clubs of the six free "
                 "competitions and Real Madrid’s players only.")


def keyless_none(q: str) -> str:
    """No result on an app without football-data.org (V1-B1-24): the limit is named."""
    return f"No club or player called “{q}” found. {KEYLESS_SCOPE}"


def none_of_kind(kind: str, q: str) -> str:
    """A type filter with no result: “No player matches “kai”.”"""
    return f"No {_WORDS[kind][0]} matches “{q}”."


def coverage_line(covered: int, loading: int, *, keyless: bool = False,
                  squad: bool = True) -> str:
    """Which competitions' clubs and squads the search holds (PL 3.7: cached teams only).
    ``squad``: whether Real Madrid's squad is held (keyless, it is the only one)."""
    if keyless:
        return KEYLESS_LINE if squad else KEYLESS_UNREAD_LINE
    unit = "competition" if covered == 1 else "competitions"
    line = f"Search covers the clubs and squads of {covered} {unit}."
    if loading:
        line += f" {loading} {'is' if loading == 1 else 'are'} still loading."
    return line


def result_words(n: int) -> str:
    return f"{n} {'result' if n == 1 else 'results'}"


def suggestion_count(shown: int, found: int) -> str:
    """What the suggestions list announces (SR-7), politely."""
    if not found:
        return "No result."
    if shown < found:
        return f"{shown} of {result_words(found)}. Enter shows them all."
    return f"{result_words(found)}."


def show_all(n: int) -> str:
    return f"Show all {n}"
