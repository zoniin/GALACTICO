"""The sentences of the Player page (PR 6.6): every football sentence it serves is written
here, from the numbers the view hands over, so a test runs every shape through the copy guard
(R3) and recomputes every number it holds (R8).

Nothing here reads a source or a clock: a function takes the rows the view read and returns
words. The browser never writes one of them (R10).

The shapes (PR 6.6's table, as PLAN 5 amends it: no appearance count for another club's
player, since football-data.org's ``playedMatches`` is not one, B1):

- Real Madrid, has scored: "<Name> has scored 8 goals in 5 appearances this season: 3 in La
  Liga, 2 in the Champions League and 3 in the Copa del Rey." (the competitions in the fixed
  order, the Season table's);
- Real Madrid, no goal: "<Name> has made 5 appearances this season, 2 in La Liga, 2 in the
  Champions League and 1 in the Copa del Rey, without a goal.";
- Real Madrid, a goalkeeper: "<Name> has made 4 appearances this season, with 1 clean sheet.";
- Real Madrid, no appearance: "<Name> is in Real Madrid’s squad and has made no appearance this
  season.";
- Real Madrid, not in Wikipedia's table: "<Name> is in Real Madrid’s squad; Wikipedia’s season
  table doesn’t list him yet.";
- another club, on a scorers list: "<Name> has 3 La Liga goals for <Club> this season, with 1
  assist.";
- another club, on no list: "<Name> is in <Club>’s squad as a forward; no La Liga goal is
  listed for him this season.";
- in no squad read: "<Name> isn’t in a squad this site reads now.";
- his club or his season not read yet (a squad not held, Wikipedia's article not read): "<Name>’s
  club and season are still loading."
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..competitions import BY_SLUG
from .competitions_copy import listing, named

__all__ = [
    "TAB_NAMES", "GROUP_WORDS", "GROUP_PLURALS", "NAMED_SUBTITLE", "SEASON_ORDER",
    "NAMED_ORDER", "GOALS_ORDER", "SQUAD_ORDER_MADRID", "SQUAD_ORDER_OTHER", "NOT_IN_SQUAD",
    "NO_NAMED", "NAMED_SCOPE", "NO_NAMED_SCOPED", "LEAGUE_NOT_LISTED", "BARS_SCALE",
    "lists_unread",
    "NAMED_OUTSIDE", "NO_GOALS", "NO_LIST_LINE", "MADRID_SOURCES", "OTHER_SOURCES",
    "CARDS_SOURCES", "SHEETS_SOURCES", "DISCIPLINE_SOURCES", "NO_CARDS",
    "LINES",
    "Row", "Listed", "madrid_answer", "other_answer", "no_squad_answer", "loading_answer",
    "count_words",
    "goals_line", "named_line", "possessive", "apps_words", "goal_words",
]

TAB_NAMES = {"season": "Season", "matches": "Matches", "goals": "Goals"}
GROUP_WORDS = {"GK": "Goalkeeper", "DF": "Defender", "MF": "Midfielder", "FW": "Forward",
               None: "Position not listed"}
"""A squad group as the header names it (PR 4.1: "—" reads "Position not listed")."""
GROUP_PLURALS = {"GK": "Goalkeepers", "DF": "Defenders", "MF": "Midfielders",
                 "FW": "Forwards", None: "Players with no position listed"}
_GROUP_ARTICLES = {"GK": "a goalkeeper", "DF": "a defender", "MF": "a midfielder",
                   "FW": "a forward"}

NAMED_SUBTITLE = ("Matches he was named for, started or on the bench. The source doesn’t say "
                  "which, or for how long.")
"""PP-5's subtitle, verbatim: the only place those words appear on the page."""
SEASON_ORDER = "Competitions in the fixed order, then all of them together."
NAMED_ORDER = "Newest first."
GOALS_ORDER = "Newest first; within a match, by minute."
SQUAD_ORDER_MADRID = "By shirt number (Wikipedia’s squad list)."
SQUAD_ORDER_OTHER = "A to Z by name."
NOT_IN_SQUAD = "Not in a squad this site reads now."
NO_NAMED = "football-data.org names him for no match of this season yet."
NAMED_SCOPE = "football-data.org lists these for La Liga and the Champions League only."
"""Another club's player (V1-B1-06): the list's scope, under PP-5's subtitle."""
NO_NAMED_SCOPED = ("football-data.org names him for no La Liga or Champions League match this "
                   "season yet.")
LEAGUE_NOT_LISTED = "His league’s matches aren’t in this list."
BARS_SCALE = "Each bar is scaled to the most in its column."


def lists_unread(competitions: Sequence[str]) -> str:
    """The legend of assists and penalties whose list isn't read yet (V1-R-09)."""
    return (f"— not read yet: football-data.org’s scorers list for "
            f"{listing(list(competitions))} isn’t read yet")
NAMED_OUTSIDE = ("football-data.org lists the matches a player was named for in La Liga and "
                 "the Champions League only, and his club plays in neither this season.")
NO_GOALS = "Wikipedia’s match reports name him for no goal this season yet."
NO_LIST_LINE = "The scorers lists this site reads don’t hold him this season."
MADRID_SOURCES = ("Appearances, goals, cards and clean sheets: Wikipedia’s season article. "
                  "Assists and penalties: football-data.org’s scorers lists, for La Liga and "
                  "the Champions League only.")
CARDS_SOURCES = "Wikipedia’s disciplinary and clean sheets tables."
SHEETS_SOURCES = "Wikipedia’s clean sheets table."
DISCIPLINE_SOURCES = "Wikipedia’s disciplinary table."
NO_CARDS = "Cards: Wikipedia’s disciplinary table lists no card for him this season."
OTHER_SOURCES = ("Goals, assists and penalties: football-data.org’s scorers list of each "
                 "competition.")

LINES: tuple[str, ...] = (
    *TAB_NAMES.values(), *GROUP_WORDS.values(), *GROUP_PLURALS.values(), NAMED_SUBTITLE,
    SEASON_ORDER, NAMED_ORDER, GOALS_ORDER, SQUAD_ORDER_MADRID, SQUAD_ORDER_OTHER,
    NOT_IN_SQUAD, NO_NAMED, NAMED_SCOPE, NO_NAMED_SCOPED, LEAGUE_NOT_LISTED, BARS_SCALE,
    NAMED_OUTSIDE, NO_GOALS, NO_LIST_LINE, MADRID_SOURCES, OTHER_SOURCES,
    CARDS_SOURCES, SHEETS_SOURCES, DISCIPLINE_SOURCES, NO_CARDS,
)
"""Every fixed string of this module, for the copy-guard test."""


@dataclass(frozen=True)
class Row:
    """One competition of a Real Madrid player's season (Wikipedia's tables); ``None`` where
    the article's cell can't be read."""

    competition: str
    appearances: int | None
    goals: int | None
    clean_sheets: int | None = None


@dataclass(frozen=True)
class Listed:
    """Another club's player on one competition's scorers list (football-data.org)."""

    competition: str
    goals: int
    assists: int | None


def count_words(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def apps_words(n: int) -> str:
    return count_words(n, "appearance", "appearances")


def goal_words(n: int) -> str:
    return count_words(n, "goal", "goals")


def possessive(name: str) -> str:
    """"A FC’s", "Nord Kickers’"."""
    return f"{name}’" if name.endswith("s") else f"{name}’s"


def _sum(values: Sequence[int | None]) -> int | None:
    """A sum where every part is known; ``None`` otherwise (R8: never a partial sum)."""
    if not values or any(v is None for v in values):
        return None
    return sum(v for v in values if v is not None)


_THE = frozenset({"copa-del-rey"})
"""A competition a sentence names with "the" where ``competitions_copy.named`` drops it (it
writes the possessive form): "3 in the Copa del Rey"."""


def _in(slug: str) -> str:
    """A competition as "<n> in …" names it: "La Liga", "the Champions League", "the Copa del
    Rey"."""
    config = BY_SLUG.get(slug)
    if config is None:
        return slug
    return f"the {config.name}" if slug in _THE else named(config)


def _split(parts: Sequence[tuple[str, int]], whole: int, *, colon: bool = True) -> str:
    """How ``whole`` splits by competition: ": 3 in La Liga and 2 in the Champions League"
    (", 3 in La Liga and …" where the sentence goes on, ``colon`` false), or, where one
    competition holds them all, ", both in La Liga" (", in La Liga" for one)."""
    if not parts:
        return ""
    if len(parts) == 1:
        slug, _ = parts[0]
        lead = {1: "", 2: "both "}.get(whole, "all ")
        return f", {lead}in {_in(slug)}"
    return (": " if colon else ", ") + listing([f"{n} in {_in(slug)}" for slug, n in parts])


def madrid_answer(name: str, rows: Sequence[Row], group: str | None) -> str:
    """The answer for a Real Madrid player, from his season rows (PP-2: every number is the
    sum of the rows the reply holds)."""
    if not rows:
        return (f"{name} is in Real Madrid’s squad; Wikipedia’s season table doesn’t list "
                "him yet.")
    apps = _sum([r.appearances for r in rows])
    goals = _sum([r.goals for r in rows])
    if apps == 0:
        return f"{name} is in Real Madrid’s squad and has made no appearance this season."
    if apps is None:
        return (f"{name} is in Real Madrid’s squad; part of Wikipedia’s season table can’t "
                "be read for him.")
    if goals:
        split = _split([(r.competition, r.goals) for r in rows if r.goals], goals)
        return f"{name} has scored {goal_words(goals)} in {apps_words(apps)} this season{split}."
    if group == "GK":
        sheets = _sum([r.clean_sheets for r in rows])
        if sheets is None:
            return f"{name} has made {apps_words(apps)} this season."
        said = "no clean sheet" if sheets == 0 else count_words(sheets, "clean sheet",
                                                                "clean sheets")
        return f"{name} has made {apps_words(apps)} this season, with {said}."
    split = _split([(r.competition, r.appearances) for r in rows if r.appearances], apps,
                   colon=False)
    if goals is None:
        return f"{name} has made {apps_words(apps)} this season{split}."
    return f"{name} has made {apps_words(apps)} this season{split}, without a goal."


def other_answer(name: str, club: str, lists: Sequence[Listed], *, group: str | None,
                 read: Sequence[str]) -> str:
    """The answer for another club's player: his goals on each scorers list that holds him,
    for ``club`` (its short name), with the assists where the source records every one;
    else the competitions whose lists ``read`` don't hold him."""
    if lists:
        parts = [f"{count_words(x.goals, config.name + ' goal', config.name + ' goals')}"
                 for x in lists if (config := BY_SLUG.get(x.competition)) is not None]
        assists = _sum([x.assists for x in lists])
        extra = (f", with {count_words(assists, 'assist', 'assists')}" if assists else "")
        return f"{name} has {listing(parts)} for {club} this season{extra}."
    role = _GROUP_ARTICLES.get(group or "")
    squad = f"{name} is in {possessive(club)} squad" + (f" as {role}" if role else "")
    names = [BY_SLUG[s].name for s in read if s in BY_SLUG]
    if not names:
        return f"{squad}."
    either = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
    return f"{squad}; no {either} goal is listed for him this season."


def no_squad_answer(name: str) -> str:
    return f"{name} isn’t in a squad this site reads now."


def loading_answer(name: str) -> str:
    """The answer while his club's squad, or Real Madrid's season article, is not read yet:
    never a claim that he is in no squad, or has made no appearance."""
    return f"{possessive(name)} club and season are still loading."


def goals_line(listed: int, table: int | None) -> str | None:
    """The Goals tab's coverage line, where the match reports and the season table differ."""
    if table is None or table == listed:
        return None
    return (f"Wikipedia’s season table lists {goal_words(table)} for him; its match reports "
            f"name him for {listed}.")


def named_line(count: int, competitions: Sequence[str]) -> str:
    """"Named for 4 matches in La Liga and the Champions League.\""""
    where = listing([_in(s) for s in competitions])
    unit = count_words(count, "match", "matches")
    return f"Named for {unit} in {where}." if where else f"Named for {unit}."
