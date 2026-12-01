"""Every sentence the lineup builder serves (PLAN L2-A, REC 5; R3, R8, R10).

The server writes every football sentence; the page inserts them. Each function here takes the
reply's own values (names, counts, days) and returns one sentence, so a test can extract every
number from a sentence and find it among the reply's values (R8). The hosted function cannot
import the copy guard, so ``tests/test_builder_copy.py`` runs every constant and every shape of
every function through ``scan_labels`` (R3).

**The words (REC 5.1, PR 6.9).** The page *picks*; a player is "first on this position's list",
"ahead of", "level with", "next". A missing fact is named as missing, with its reason, and
never written as zero. Players are named as Wikipedia's squad list names them (ADR-0035, D3),
by their short name; positions in words ("right central midfield"). "Start", "minute" and
"injury" appear only in the lines that say no free source records them (REC 10.8).

Non-claim: no sentence here says a pick is right, will play, or will win; the denials are
printed ("No rating", "Not a forecast"), and the opponent never chooses a formation (REC 4.1).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ..freshness import day_label
from ..studio import ROLE_NAMES
from . import criteria as c

__all__ = [
    "LINES", "NO_RATING", "NOT_FORECAST", "ABOUT_PICK", "CANNOT_KNOW", "AGREEMENT",
    "E14_SCOPE", "ROTATION_NO_FAULT", "AGREEMENT_SHOWN", "COPIED",
    "SQUAD_UNAVAILABLE", "SQUAD_EMPTY", "SCHEDULE_DOWN", "unavailable_line", "STATUS_METHOD",
    "HYPOTHETICAL", "NO_FIXTURE", "PRESET_RULE", "LISTED_UNREAD", "HISTORY_UNREAD",
    "HISTORY_UNREAD_LEVEL", "listing",
    "nth",
    "role_words",
    "competition_words", "venue_words", "count", "question", "answer", "fixture_label",
    "criteria_words", "answer_day",
    "opponent_note", "rule_label", "rule_sentence", "formation_sentence", "parted_sentence",
    "formation_unpicked",
    "lock_absent",
    "pick_sentence", "fact_text", "phrase", "versus_sentence", "versus_noun", "VERSUS_NOUNS",
    "versus_position", "CLASS_WORDS",
    "place_sentence", "ahead_clause", "some_names", "PLACE_NAMED",
    "changes_sentence", "moved_sentence", "not_named_sentence", "conflict_sentence",
    "ties_sentence",
    "check_sentence", "freshness_sentence", "unused_sentence", "left_out_line",
    "left_out_lines", "SQUAD_TODAY",
    "off_line",
    "MISSING", "REFUSALS",
]

# ------------------------------------------------------------------ fixed lines

NO_RATING = ("No rating: each position lists the squad by your criteria, in order, and the XI "
             "gives the most positions the first player on their list.")
NOT_FORECAST = "Not a forecast, and not a prediction of the XI Real Madrid will name."
ABOUT_PICK = ("This pick applies your criteria to the season’s recorded facts. It is not a "
              "prediction of the manager’s team, and there is no rating behind it.")
"""PR 6.9's About line, verbatim (LB-5)."""
CANNOT_KNOW: tuple[str, ...] = (
    "Starts and minutes: no free source records them for Real Madrid.",
    ("Injuries and fitness: no free source records them. Mark a player unavailable to leave "
     "him out."),
    "Formations: no free source records the formations either club has used this season.",
    ("Tactics, the opponent’s lineups and how well anyone played: no free source records "
     "them."),
)
"""REC 8.8's "What this cannot know", in plain words; the only lines that name starts,
minutes or injuries."""
AGREEMENT: tuple[str, ...] = (
    ("A registered check compares each preset’s picks with who appeared in Real Madrid’s "
     "matches, by a plan committed before any figure was worked out."),
    ("For each Real Madrid match from the 7th of the season on, the builder picked an XI in "
     "4-3-3 from the facts before that match’s day, with no one marked unavailable, and the "
     "count is how many of the 11 picks Wikipedia’s appearance table shows appearing in it."),
    ("Appearing includes coming on as a substitute, so the count is at least the number of "
     "picks who started; no free source says who started."),
    "Agreement with who played is not a measure of the picks, and it is not a prediction.",
    ("Season use: 8.83 of the 11 picks appeared, on average over 12 matches; an XI drawn at "
     "random from the same positions: 6.60."),
    ("Goals: 8.92 of the 11 picks appeared, on average over 12 matches; an XI drawn at random "
     "from the same positions: 6.60."),
    ("This competition: 8.92 of the 11 picks appeared, on average over 12 matches; an XI drawn "
     "at random from the same positions: 6.60."),
    ("1 match could not be counted: Wikipedia’s table does not attribute every appearance in "
     "it."),
    ("In a replay of 2017/18, where starters are known, the picks that appeared exceeded the "
     "picks that started by 1.34 per match on average."),
    ("Rotation is withdrawn while a fault is looked for: its picks appeared no more often than "
     "an XI drawn at random from the same positions."),
)
"""What the page says of E-14 (ADR-0039), run once at root step L4 (30 November 2026): what
the check is, then the About lines its committed results give (``about_lines`` over
``results.part_a.json`` and ``results.part_b.json``, in the pipeline's words), then the
withdrawal its consequence (2) made (``criteria.E14_WITHDRAWN``; the row it judged read
football-data.org's matchday squads, so its figures stay in the local results). A test ties
every line to the committed files; the product never imports the pipeline. The rows the
committed report holds are Season use, Goals and This competition: the others read
football-data.org's facts."""
E14_SCOPE = ("These figures are from the registered check on the real 2026/27 season (protocol "
             "E-14), not from the matches shown on this page.")
"""Said before E-14's figures on every app (a Phase V decision, V1-B2-09): on the stub, and in
any capture taken from it, the page's own matches are invented; on the hosted app the figures
are still the check's, not this page's."""
ROTATION_NO_FAULT = ("The look found no fault in its facts: its definition picks players who "
                     "appeared less often. It returns only with a new registered check.")
"""The product's own line after Rotation's registered withdrawal (V1-B2-13, V1-R-16): root step
L4's investigation found no defect; the registered line stays as the pipeline writes it."""
AGREEMENT_SHOWN: tuple[str, ...] = (E14_SCOPE, *AGREEMENT, ROTATION_NO_FAULT, c.AMENDED_LINE)
"""What the page and every pick's ``lines.agreement`` print under "The registered check
(E-14)": the scope line first, the registered lines, then the product's line on Rotation."""
COPIED = "Link copied. It opens these criteria against this opponent."
SQUAD_UNAVAILABLE = ("The squad list is unavailable: Wikipedia can’t be read right now, so no "
                     "XI is picked. Try again in a minute.")
"""The designed 503 (REC 8.6, 9.4), where the season article itself can't be read."""
SQUAD_EMPTY = ("Wikipedia’s squad list was read, but it lists no player, so no XI is picked.")
"""Where the article was read and its squad list holds no player (V1-A1-09)."""
SCHEDULE_DOWN = "Real Madrid’s fixtures can’t be read right now, so no XI is picked."
"""Where no fixture is listed because a schedule couldn't be read (V1-A2-04)."""

LISTED_UNREAD = ("The players’ Wikipedia articles can’t be read right now, so no listed "
                 "position is known: each position’s list goes by the squad group until they "
                 "are read.")
"""Where no squad player has a listed position (Wikipedia refused the players' articles, as
on 1 December 2026, Phase W): the reply is partial, so it is kept half a minute and never in
the builder's own store."""

HISTORY_UNREAD = ("Wikipedia’s revision history can’t be read right now, so the criteria that "
                  "come from it have no value for any player: each position’s list goes by "
                  "listed position alone, and the lower shirt numbers decide between players "
                  "level on it.")
HISTORY_UNREAD_LEVEL = ("Wikipedia’s revision history can’t be read right now, so the criteria "
                        "that come from it have no value for any player: every player is level "
                        "on each position’s list, and the lower shirt numbers decide.")
"""The board's note where the refused revision history leaves no criterion but listed position
(``HISTORY_UNREAD``), or none at all (``_LEVEL``), parting the players (critic W3-02: Recent
appearances, and a replay's counts before the match, on 1 December 2026)."""


def unavailable_line(madrid_read: bool) -> str:
    """Why no XI is picked: the article unread, or read with an empty squad list."""
    return SQUAD_EMPTY if madrid_read else SQUAD_UNAVAILABLE
STATUS_METHOD = ("Worked out exactly, every XI the rules allow compared, in pure Python on "
                 "this server.")
PRESET_RULE = c.PRESET_RULE
"""The presets' rule, as the menus print it (one text with ``criteria.PRESET_RULE``, reworded at
root step L2 so that "start" is kept for the lines on what no source records, REC 10.8)."""
NO_FIXTURE = "No further Real Madrid fixture is listed this season; pick another club."
HYPOTHETICAL = ("Another club, not a listed fixture: the facts that depend on the date run to "
                "today.")
FAMILY_NOTE = "The positions of one group share one list of criteria."

MISSING: dict[str, str] = {
    "no_line": "Wikipedia’s season table has no row for him.",
    "blank": "Wikipedia’s season table leaves one of his counts blank.",
    "later": ("Wikipedia’s season table already counts a match on or after the fixture date, "
              "and his part in it can’t be told apart."),
    "later_all": ("Wikipedia’s tables already count a match on or after the fixture date, so "
                  "this count can’t be read as it stood before it."),
    "no_rows": "Wikipedia’s appearance table has no row for him in these matches.",
    "no_appearance": "He has no appearance this season before the fixture.",
    "rest_unsettled": ("A match after his last appearance is not attributable for him, so the "
                       "days since can’t be counted."),
    "load_unsettled": ("A match in the 14 days before kick-off is not attributable for him, so "
                       "the count can’t be given."),
    "not_joined": ("football-data.org’s record of him couldn’t be joined to Wikipedia’s, so "
                   "its facts are left out."),
    "named_unread": "football-data.org’s list of his matchday squads isn’t read yet.",
    "named_none": ("None of these matches has a matchday squad that passes the checks this "
                   "site makes."),
    "named_last_none": ("Real Madrid’s latest match has no matchday squad that passes the "
                        "checks this site makes."),
    "cards_unlisted": "Wikipedia’s disciplinary table doesn’t list him.",
    "sheets_unlisted": "Wikipedia’s clean sheets table doesn’t list him.",
    "assists_unlisted": ("football-data.org lists assists only for players who have scored in "
                         "that competition, and lists none for him."),
    "assists_none": "football-data.org lists him among the scorers and records no assist.",
    "no_birth": "Neither football-data.org nor his Wikipedia article gives his date of birth.",
    "h2h_unlisted": "Wikipedia’s match reports don’t name him as a scorer in these meetings.",
}
"""Each reason a player's fact is missing (R8: never read as 0)."""

OFF: dict[str, str] = {
    "fd": ("Matchday squads and assists come from football-data.org, which this site can’t "
           "read right now."),
    "named_unread": ("football-data.org’s lists of matchday squads aren’t read yet; this site "
                     "reads them on a schedule."),
    "scorers_unread": "football-data.org’s scorers lists aren’t read yet.",
    "revisions": ("Appearances by match come from Wikipedia’s revision history, which isn’t "
                  "read here."),
    "revisions_down": ("Appearances by match come from Wikipedia’s revision history, which "
                       "can’t be read right now."),
    "no_matches": "Real Madrid have no match before the fixture date in the sources read.",
    "band_cup": "This competition has no table, so the opponent has no part of one.",
    "band_unplaced": ("The La Liga table before the fixture date doesn’t place the opponent "
                      "yet."),
    "band_table": "The La Liga schedule can’t be read right now, so no table is worked out.",
    "venue_neutral": "This fixture is at a neutral ground, so neither venue matches it.",
    "h2h_unread": "Earlier seasons’ Wikipedia articles can’t be read right now.",
    "later_fd": ("football-data.org’s list already counts a match on or after the fixture "
                 "date, so it can’t be read as it stood before it."),
}
"""Each reason a criterion is off for this pick (REC 3.5: the preset keeps the others)."""

REFUSALS: dict[str, str] = {
    "fixture": "This link names a fixture this page doesn’t list.",
    "played": "This link names a match already played; this page picks against a coming one.",
    "opponent": "This link names a club this page doesn’t list as an opponent.",
    "venue": "A venue is home or away.",
    "competition": "This link names a competition Real Madrid don’t meet that club in.",
    "both": "A link names a fixture or another club, not both.",
    "formation": "This link names a formation the board doesn’t have.",
    "rule": "This link names a formation rule this page doesn’t have.",
    "keep": "Keep my formation needs a formation in the link.",
    "allow": "This link allows positions in a way this page doesn’t have.",
    "season": "This link is from another season.",
    "lock_shape": "A lock is a position and a shirt number, such as RCM.8.",
    "lock_slot": "This link locks a position no formation on the menu has.",
    "lock_twice": "This link locks two players in one position.",
    "lock_player": "This link locks one player in two positions.",
    "lock_many": "A link holds at most five locks.",
    "lock_shapes": "The locks in this link name positions no one formation has.",
    "lock_ineligible": "This link locks a player in a position his list doesn’t include.",
    "out_shape": "Unavailable players are shirt numbers, separated by commas.",
    "shirt": "This link names a shirt number the squad list doesn’t have.",
    "xi_shape": "This link doesn’t hold 11 shirt numbers.",
    "xi_twice": "This link names a player twice.",
    "slot": "This link names a position this formation doesn’t have.",
}
"""Each 422's one plain sentence (REC 9.4). None echoes the link's own text."""

RULES: dict[str, str] = {
    "first": "Most positions with the first player on their list",
    "listed": "Most players in a position their article lists",
    "keep": "Keep my formation",
}
RULE_STATED: dict[str, str] = {
    "first": ("Formation rule: the shape in which the most positions get the first player on "
              "their list, then the most their second, and so on; a level count goes to the "
              "earlier shape in the menu."),
    "listed": ("Formation rule: the shape with the most players in a position their Wikipedia "
               "article lists, in any order; a level count goes to the earlier shape in the "
               "menu."),
    "keep": "Formation rule: none. The formation is the one you chose.",
}

LINES: tuple[str, ...] = (
    NO_RATING, NOT_FORECAST, ABOUT_PICK, *CANNOT_KNOW, *AGREEMENT_SHOWN, COPIED, SQUAD_UNAVAILABLE,
    STATUS_METHOD, HYPOTHETICAL, NO_FIXTURE, SQUAD_EMPTY, SCHEDULE_DOWN, LISTED_UNREAD,
    HISTORY_UNREAD, HISTORY_UNREAD_LEVEL, PRESET_RULE,
    FAMILY_NOTE, *MISSING.values(),
    *OFF.values(), *REFUSALS.values(), *RULES.values(), *RULE_STATED.values(),
)
"""Every fixed sentence here, for the copy guard's test."""


# ------------------------------------------------------------------ words


def listing(names: Sequence[str]) -> str:
    """"A", "A and B", "A, B and C"."""
    items = list(names)
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


_NTH = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
        "tenth")


def nth(n: int) -> str:
    """"first" to "tenth", then "11th", "12th", "21st"."""
    if 1 <= n <= len(_NTH):
        return _NTH[n - 1]
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def role_words(role: str) -> str:
    """A slot in words, as a sentence writes it: "right central midfield", "left-back"."""
    name = ROLE_NAMES[role]
    return name[0].lower() + name[1:]


_NO_ARTICLE = {"La Liga"}


def competition_words(name: str) -> str:
    """"La Liga", "the Champions League", "the Copa del Rey"."""
    return name if name in _NO_ARTICLE else f"the {name}"


def venue_words(venue: str) -> str:
    return {"home": "at home", "away": "away", "neutral": "at a neutral ground"}[venue]


def count(n: int, one: str, many: str | None = None) -> str:
    """"1 appearance", "17 appearances", "0 goals"."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


# ------------------------------------------------------------------ the answer


def question(opponent: str) -> str:
    """The H1 (ADR-0034's question form, PLAN C6)."""
    return f"Which XI do your criteria pick against {opponent}?"


def fixture_label(day: date, today: date, opponent: str, venue: str, competition: str,
                  hypothetical: bool = False) -> str:
    """"Sat 28 Nov · Norte (H) · La Liga"; another club's: "Norte (H) · La Liga"."""
    mark = {"home": "H", "away": "A", "neutral": "N"}[venue]
    parts = [] if hypothetical else [day_label(day, today)]
    return " · ".join([*parts, f"{opponent} ({mark})", competition])


def criteria_words(preset: str, adjusted: bool) -> str:
    """The criteria as the answer names them, the preset quoted so its name reads as a name
    (N-G23): "the criteria of “This competition”"."""
    return (f"the criteria of “{preset}”, as you adjusted them," if adjusted
            else f"the criteria of “{preset}”")


def answer_day(day: date, today: date) -> str:
    """The fixture's day in the answer: with its year when that isn't today's (N-G29)."""
    text = day_label(day, today)
    return text if day.year == today.year or text.endswith(str(day.year)) \
        else f"{text} {day.year}"


def answer(*, opponent: str, venue: str, day: date | None, today: date, competition: str,
           preset: str, adjusted: bool, formation: str, chosen: bool, first: int,
           slots: int = 11, conflict: str | None = None, ruled: bool = False) -> str:
    """REC 5.4's answer: "Against Norte at home on Sat 28 Nov, the criteria of “Season use” pick
    this 4-3-3. 10 of the 11 positions get the first player on their list." ``day`` is
    ``None`` for another club (a hypothetical fixture); ``chosen`` where the reader chose the
    formation; ``ruled`` where a rule of the reader's own named it (PLAN L5: "pick this XI in
    the 4-3-3 your rule names"); ``conflict`` is the conflict's own sentence where no XI is
    possible."""
    when = (f" on {answer_day(day, today)}" if day is not None
            else f" in {competition_words(competition)}")
    lead = f"Against {opponent} {venue_words(venue)}{when}, {criteria_words(preset, adjusted)}"
    if conflict is not None:
        return f"{lead} can’t pick a {formation}. {conflict}"
    shape = (f"this XI in your {formation}" if chosen else
             f"this XI in the {formation} your rule names" if ruled else f"this {formation}")
    if first == slots:
        tail = f"All {slots} positions get the first player on their list."
    else:
        tail = (f"{first} of the {slots} positions get the first player on their list."
                if first != 1 else
                f"1 of the {slots} positions gets the first player on its list.")
    return f"{lead} pick {shape}. {tail}"


def opponent_note(opponent: str) -> str:
    """REC 4.1's line: the opponent never chooses a formation."""
    return (f"Nothing on this page connects {opponent}’s record to a formation: no free source "
            "records the formations either club has used this season.")


def rule_label(rule: str, criterion_label: str | None = None) -> str:
    """The rule menu's label; ``most.<key>`` names its criterion."""
    if rule.startswith("most."):
        return f"Most of one criterion among the eleven: {criterion_label}"
    return RULES[rule]


RULES_SHORT: dict[str, str] = {
    "first": "First choices",
    "listed": "Listed positions",
    "keep": "Keep my formation",
}


def rule_short(rule: str, criterion_label: str | None = None) -> str:
    """The rule menu's closed label on a narrow phone (N-W06): the option keeps the whole
    label; ``most.<key>`` names its criterion after "Most:"."""
    if rule.startswith("most."):
        return f"Most: {criterion_label}"
    return RULES_SHORT[rule]


def rule_sentence(rule: str, criterion_label: str | None = None) -> str:
    """The formation rule, stated (REC 5.4)."""
    if rule.startswith("most."):
        return (f"Formation rule: the shape whose eleven hold the most of one criterion, "
                f"{criterion_label}, added up over the eleven; a shape with a value missing "
                "comes after those with every value known, and a level count goes to the "
                "earlier shape in the menu.")
    return RULE_STATED[rule]


def _others(shapes: Sequence[tuple[str, int | None]]) -> str:
    return ", ".join(f"{shape}: {'—' if n is None else n}" for shape, n in shapes)


def _as_many(level: int) -> str:
    """The levels before ``level`` that two shapes hold as many of: "first choices", "first
    and second choices", "first, second and third choices"; past that, "choices at each level
    from the first to the fifth"."""
    if level <= 4:
        return f"{listing([nth(n) for n in range(1, level)])} choices"
    return f"choices at each level from the first to the {nth(level - 1)}"


def parted_sentence(shapes: Sequence[str], level: int, theirs: int, mine: int) -> str:
    """One or more shapes as level on first choices as the picked one, and the level that
    parts them from it (V4-06, N-G20): "4-2-3-1 has as many first choices, and fewer second
    choices: 1 to 2." Their count comes first, then the picked shape's."""
    if theirs >= mine:
        raise ValueError("the picked shape holds more at the level that parts them")
    verb = "has" if len(shapes) == 1 else "have"
    return (f"{listing(list(shapes))} {verb} as many {_as_many(level)}, and fewer "
            f"{nth(level)} choices: {theirs} to {mine}.")


def formation_sentence(*, rule: str, picked: str, value: int | None, chosen: bool,
                       others: Sequence[tuple[str, int | None]], tie: bool = False,
                       parted: Sequence[tuple[str, int, int, int]] = (),
                       criterion_label: str | None = None, slots: int = 11,
                       tied: Sequence[str] = ()) -> str:
    """REC 5.4's formation line: "4-3-3 gives the most positions the first player on their
    list: 10 of 11 (4-2-3-1: 9, 4-4-2: 8, 3-5-2: 6)." ``value`` is the picked shape's figure
    under the rule, ``others`` every other shape's (in menu order, ``None`` where it has no
    XI); ``tie`` where another shape has the same figure and the rule's next count, or the
    menu, decides, and ``tied`` the shapes it is level with (named where given: "Level with
    4-2-3-1 on every count, it comes earlier in the menu.").

    Under the first-choice rule, ``parted`` names each other shape that gives as many
    positions their first choice and is parted from the picked shape by a later level, as
    (shape, that level, its count there, the picked shape's), in menu order (V4-06, N-G20):
    "4-2-3-1 has as many first choices, and fewer second choices: 1 to 2." Shapes parted at the
    same level with the same counts share one sentence. Where shapes level on every count
    follow, the menu sentence names the picked shape, since "it" would no longer be clear."""
    level = f" with {listing(list(tied))}" if tied else ""
    rest = f" ({_others(others)})" if others else ""
    shown = "—" if value is None else str(value)
    if chosen:
        what = {"first": "positions get the first player on their list",
                "listed": "players are in a position their article lists"}
        if rule.startswith("most."):
            return f"You chose {picked}: its eleven hold {shown} for {criterion_label}{rest}."
        noun = what.get(rule, what["first"])
        return f"You chose {picked}: {shown} of its {slots} {noun}{rest}."
    if rule == "first":
        head = f"{picked} gives the most positions the first player on their list: {shown} " \
               f"of {slots}{rest}."
        groups: dict[tuple[int, int, int], list[str]] = {}
        for shape, step, theirs, mine in parted:
            groups.setdefault((step, theirs, mine), []).append(shape)
        for (step, theirs, mine), shapes in groups.items():
            head += " " + parted_sentence(shapes, step, theirs, mine)
        if tie:
            who = picked if groups else "it"
            head += f" Level{level} on every count, {who} comes earlier in the menu."
        return head
    if rule == "listed":
        head = (f"{picked} has the most players in a position their article lists: "
                f"{shown} of {slots}{rest}.")
        return head + (f" Level{level} on that, it comes earlier in the menu." if tie else "")
    head = f"{picked}’s eleven hold the most for {criterion_label}: {shown}{rest}."
    return head + (f" Level{level} on that, it comes earlier in the menu." if tie else "")


def formation_unpicked(picked: str, *, locked: bool) -> str:
    """The formation line where no shape on the menu has an XI (every one a conflict): the page
    shows the first shape the rule may take, and says so (root step L2)."""
    which = ("the first in the menu with every position you locked" if locked
             else "the first in the menu")
    return (f"No formation on the menu has an XI with what you declared, so this shows "
            f"{picked}, {which}.")


def lock_absent(formation: str, roles: Sequence[str]) -> str:
    """A shape the rule can't take: it lacks a locked position."""
    words = listing([role_words(role) for role in roles])
    return f"{formation} has no {words}, where you locked a player, so the rule leaves it out."


# ------------------------------------------------------------------ one pick


def phrase(criterion: str, *, value: int | bool | None, out_of: int | None = None,
           window: int | None = None, unresolved: int = 0, floor: int | None = None,
           split: Sequence[tuple[str, int | None]] = (), extra: str | None = None,
           position: str | None = None, age: tuple[int, int] | None = None,
           asked: int | None = None) -> str | None:
    """One criterion's fact as a sentence clause: "17 appearances in all competitions (12 in
    La Liga, 5 in the Champions League)", "appeared in 5 of the last 6 matches". ``None``
    where the value is missing (the sentence names it apart). ``split`` is (competition name,
    count); ``extra`` the clause's own words (an opponent's name, a band, a venue);
    ``position`` the class letter for ``pos``; ``age`` (years, days) for ``age``; ``asked``
    the N a "last N" criterion asks for, where fewer matches (``window``) were played."""
    if criterion == "pos":
        return {"A": "his Wikipedia article lists this position",
                "B": "his Wikipedia article lists a position next to this one",
                "C": "from the same line in the squad list",
                "D": "from another line, which you allowed"}.get(position or "")
    if value is None:
        return None
    if floor is not None:
        inner = phrase(criterion, value=value, out_of=out_of, window=window,
                       unresolved=unresolved, extra=extra, age=age, asked=asked)
        meets = int(value) >= floor
        return (f"meets your floor of {floor}: {inner}" if meets
                else f"below your floor of {floor}: {inner}")
    n = int(value)
    unsettled = f", {unresolved} not attributable" if unresolved else ""
    last = (f"the {window} matches played so far" if asked is not None and window is not None
            and window < asked else f"the last {window} matches")
    shares = ""
    if split and len([s for s in split if s[1]]) > 1:
        shares = " (" + ", ".join(f"{c} in {competition_words(name)}" for name, c in split
                                  if c) + ")"
    if criterion == "apps":
        return f"{count(n, 'appearance')} in all competitions{shares}"
    if criterion == "apps_comp":
        return f"{count(n, 'appearance')} in {competition_words(extra or '')}"
    if criterion == "last":
        return f"appeared in {n} of {last}{unsettled}"
    if criterion == "named":
        return f"named in {n} of the matchday squads of {last}{unsettled}"
    if criterion == "named_last":
        return ("named in the last matchday squad" if value
                else "not named in the last matchday squad")
    if criterion == "load":
        return f"{count(n, 'appearance')} in the 14 days before kick-off"
    if criterion == "rest":
        return f"{count(n, 'day')} since his last appearance"
    if criterion == "goals":
        return f"{count(n, 'goal')} in all competitions{shares}"
    if criterion == "goals_comp":
        return f"{count(n, 'goal')} in {competition_words(extra or '')}"
    if criterion == "goals_last":
        return f"{count(n, 'goal')} in {last}{unsettled}"
    if criterion == "band_apps":
        return f"{count(n, 'appearance')} against {extra}{unsettled}"
    if criterion == "band_goals":
        return f"{count(n, 'goal')} against {extra}{unsettled}"
    if criterion == "h2h_goals":
        return (f"{count(n, 'goal')} in {count(out_of or 0, 'meeting')} with {extra} since "
                "2023/24")
    if criterion == "venue_apps":
        return f"{count(n, 'appearance')} {extra}{unsettled}"
    if criterion == "yellow":
        return count(n, "yellow card")
    if criterion == "red":
        return count(n, "red card")
    if criterion == "clean_sheets":
        return f"{count(n, 'clean sheet')} (Wikipedia’s count)"
    if criterion == "assists":
        return f"{count(n, 'assist')} recorded{shares}"
    if criterion == "age" and age is not None:
        return f"{count(age[0], 'year')} and {count(age[1], 'day')} old on match day"
    raise ValueError(f"no clause for {criterion!r}")


def floor_clause(criterion: str, *, value: int | bool | None, floor: int,
                 window: int | None = None) -> str | None:
    """A floor's clause where a later criterion of the same list states the same fact (root
    step V3: Season use and Recent appearances lead with a floor on the fact their next
    criteria count): "meets your floor of 1 on appearances in all competitions", so the count
    is said once, by the later clause. ``None`` where the value is missing."""
    if value is None:
        return None
    meets = int(value) >= floor
    return (f"{'meets' if meets else 'below'} "
            f"{versus_noun(criterion, window=window, floor=floor)}")


def fact_text(criterion: str, *, value: int | bool | str | None, out_of: int | None = None,
              window: int | None = None, unresolved: int = 0, extra: str | None = None,
              missing: str | None = None, age: tuple[int, int] | None = None) -> str:
    """A fact row's short text in the Why panel: "17 of 18 matches", "5 of the last 6",
    "Named", "27 years, 143 days"; "Not known" where missing."""
    if value is None:
        return "Not known"
    unsettled = f" ({unresolved} not attributable)" if unresolved else ""
    if criterion == "pos":
        return str(value)
    if criterion == "named_last":
        return "Named" if value else "Not named"
    if criterion == "age" and age is not None:
        return f"{count(age[0], 'year')}, {count(age[1], 'day')}"
    if criterion == "rest":
        return count(int(value), "day")
    n = int(value)
    if criterion in ("last", "named", "goals_last") and window is not None:
        noun = {"last": "", "named": " matchday squads", "goals_last": " matches"}[criterion]
        if criterion == "goals_last":
            return f"{count(n, 'goal')} in the last {window}{noun}{unsettled}"
        return f"{n} of the last {window}{noun}{unsettled}"
    if criterion in ("goals", "goals_comp", "band_goals", "h2h_goals"):
        tail = f" in {count(out_of, 'appearance')}" if (
            out_of is not None and criterion in ("goals", "goals_comp")) else (
            f" in {count(out_of, 'meeting')}" if out_of is not None and criterion == "h2h_goals"
            else f" in {count(out_of, 'match', 'matches')}" if out_of is not None else "")
        return f"{count(n, 'goal')}{tail}{unsettled}"
    if criterion in ("yellow", "red", "clean_sheets", "assists"):
        return str(n)
    if out_of is not None:
        return f"{n} of {count(out_of, 'match', 'matches')}{unsettled}"
    return str(n)


def place_sentence(*, level: int, shared: Sequence[str] = (), ahead: Sequence[str] = ()
                   ) -> str:
    """Where he stands: "First on this position's list"; "Second on this position's list:
    Ala, first here, takes right wing". ``shared`` names the others at his level; ``ahead``
    says, for each player before him on this list, where he is ("Ala, first here, takes
    right wing")."""
    head = f"{nth(level).capitalize()} on this position’s list"
    if shared:
        head += f", level with {some_names(shared)}"
    if ahead:
        shown = list(ahead[:PLACE_NAMED])
        rest = len(ahead) - len(shown)
        if rest:
            shown.append(f"and {count(rest, 'other')} before him")
        head += ": " + "; ".join(shown)
    return head


PLACE_NAMED = 3
"""At most this many names in a place sentence; the rest are counted (R1: a tie of five reads
as five, V1-A1-03)."""


def some_names(names: Sequence[str], most: int = PLACE_NAMED) -> str:
    """"Valverde", "Valverde and Medio", "A, B, C and 2 others": every name counted."""
    if len(names) <= most:
        return listing(names)
    return listing([*names[:most], count(len(names) - most, "other")])


def ahead_clause(name: str, level: int, *, role: str | None = None, out: bool = False,
                 locked: str | None = None) -> str:
    """One player before him on the list, and where he is: "Ala, first here, takes right
    wing"; "Delantero, first here, is marked unavailable"."""
    here = f"{name}, {nth(level)} here,"
    if out:
        return f"{here} is marked unavailable"
    if locked is not None:
        return f"{here} is locked at {role_words(locked)}"
    return f"{here} takes {role_words(role or 'GK')}"


VERSUS_NOUNS: dict[str, str] = {
    "pos": "listed position", "apps": "appearances in all competitions",
    "apps_comp": "appearances in this competition",
    "last": "appearances in the last {n} matches",
    "named": "matchday squads of the last {n} matches",
    "named_last": "the last matchday squad",
    "load": "appearances in the 14 days before kick-off",
    "rest": "days since his last appearance", "goals": "goals in all competitions",
    "goals_comp": "goals in this competition", "goals_last": "goals in the last {n} matches",
    "band_apps": "appearances against this part of the table",
    "band_goals": "goals against this part of the table",
    "h2h_goals": "goals against this club since 2023/24",
    "venue_apps": "appearances at this venue", "yellow": "yellow cards", "red": "red cards",
    "clean_sheets": "clean sheets", "assists": "assists recorded", "age": "age on match day",
}
"""What "ahead of <next> on …" names for each criterion."""


def versus_noun(criterion: str, *, window: int | None = None, floor: int | None = None
                ) -> str:
    """The criterion as "ahead of <next> on <it>" names it; a floor is "your floor"."""
    noun = VERSUS_NOUNS[criterion].format(n=window)
    return f"your floor of {floor} on {noun}" if floor is not None else noun


CLASS_WORDS = {"A": "whose Wikipedia article lists this position",
               "B": "whose Wikipedia article lists a position next to this one",
               "C": "who is from the same line in the squad list",
               "D": "who is from another line"}
"""Where the next player stands on listed position, as "ahead of <him>, …" says it: the
product reading's classes (``criteria.PRODUCT_READING``, D02), the article's list read in any
order."""


def versus_position(*, other: str, theirs: str) -> str:
    """What decided it where listed position did: "ahead of Carril, whose Wikipedia article
    lists a position next to this one"."""
    return f"ahead of {other}, {CLASS_WORDS[theirs]}"


def versus_sentence(*, other: str, noun: str | None, mine: str | None = None,
                    theirs: str | None = None, floor: int | None = None,
                    theirs_meets: bool | None = None) -> str:
    """What decided it (REC 5.2): "ahead of Medio on appearances in all competitions: 17 to
    15"; "level with Medio on every criterion you set; the declared tie rule (the XI holding
    the lower shirt numbers) decides". ``noun`` is ``None`` for a level pair.

    Where a floor decided (``floor`` set, ``noun`` its "your floor of 1 on …"), the floor is a
    yes or no, so no two counts are compared (V4-01; ``behind_sentence``'s form): the pick
    meets it, and the other player is below it ("ahead of Extremo, who is below your floor of
    1 on appearances in all competitions", ``theirs_meets=False``) or his count is not known
    (``theirs_meets=None``). A floor never decides for a player the other one also meets."""
    if noun is None:
        return (f"level with {other} on every criterion you set; the declared tie rule (the "
                "XI holding the lower shirt numbers) decides")
    if floor is not None:
        if theirs_meets is None:
            return f"ahead of {other}, whose count for {noun} is not known"
        if theirs_meets:
            raise ValueError("a floor decides only against a player below it or not known")
        return f"ahead of {other}, who is below {noun}"
    return f"ahead of {other} on {noun}: {mine} to {theirs}"


def pick_sentence(*, short: str, role: str, clauses: Sequence[str],
                  place: str, versus: str | None, missing: Sequence[str] = ()) -> str:
    """REC 5.2's per-pick sentence: "<Name> at <position>: <facts>. <Where he stands>.
    <What decided it>." Missing facts are named after the facts ("Assists: not known")."""
    facts = "; ".join(clauses) if clauses else "no fact of your criteria is known for him"
    text = f"{short} at {role_words(role)}: {facts}. {place}."
    if versus:
        text += f" {versus[0].upper()}{versus[1:]}."
    if missing:
        text += " Not known: " + listing(missing) + "."
    return text


def changes_sentence(*, declared: str, moves: Sequence[tuple[str, str, int]]) -> str:
    """What a reader's locks and unavailable players moved (REC 3.3, 5.4): "With Delantero
    marked unavailable, Punta takes striker, second on that list; no other position
    changes." ``moves`` is (name, role, level) for each position whose player changed."""
    if not moves:
        return f"{declared}, the XI is the same."
    return f"{declared}, {_moves([(name, role, level) for name, role, level in moves])}; " \
           "no other position changes."


def moved_sentence(*, declared: str, shape: str, before: str) -> str:
    """Where the reader's locks and unavailable players move the formation rule's pick (root
    step W2): "With Ala marked unavailable, the formation rule picks 3-5-2 rather than 4-3-3."
    The board shows the new shape's XI; no position is compared across two shapes."""
    return f"{declared}, the formation rule picks {shape} rather than {before}."


def _moves(moves: Sequence[tuple[str, str, int | None]]) -> str:
    """"Punta takes striker, second on that list"; with several, each place in brackets so the
    list reads: "Ala takes striker (first on that list) and Punta takes left wing (second on
    that list)" (root step L2)."""
    def place(level: int | None) -> str:
        return (f"{nth(level)} on that list" if level is not None
                else "not on that position’s list")

    if len(moves) == 1:
        name, role, level = moves[0]
        return f"{name} takes {role_words(role)}, {place(level)}"
    return listing([f"{name} takes {role_words(role)} ({place(level)})"
                    for name, role, level in moves])


def not_named_sentence(names: Sequence[str]) -> str:
    """REC 5.4's availability fact (football-data.org's list, P-D7's checks passed)."""
    return ("Not named in Real Madrid’s last matchday squad (football-data.org): "
            f"{listing(names)}.")


def unused_sentence(name: str, matches: int, *, last: int | None = None) -> str:
    """A picked player with no appearance this season (or, ``last``, none in the last N):
    a fact, said as the availability lines say theirs (V1-R-06); the pick is unchanged."""
    if last is not None:
        return (f"{name} hasn’t appeared in any of Real Madrid’s last "
                f"{count(last, 'match', 'matches')}.")
    return (f"{name} hasn’t appeared in any of Real Madrid’s "
            f"{count(matches, 'match', 'matches')} this season.")


def conflict_sentence(*, empty: Sequence[str], declared: Sequence[str],
                      short: Sequence[str] = (), pool: Sequence[str] = (),
                      undo: Sequence[str] = (), other_lines: bool = False) -> str:
    """REC 5.4's conflict, as the L1 root step reads ``Conflict``: the positions with no
    player left on their lists and the reader's declarations that emptied them (``declared``,
    whole clauses: "Portero is marked unavailable"); where no position is empty, the positions
    that can take only ``pool`` between them. Then the repair: ``undo`` (the declarations whose
    removal picks an XI again: "make Portero available"), and allowing other lines where that
    picks one (``other_lines``)."""
    if empty:
        where = listing([role_words(r) for r in empty])
        where = where[0].upper() + where[1:]
        verb, its = ("has", "its") if len(empty) == 1 else ("have", "their")
        head = f"{where} {verb} no player left on {its} list"
    else:
        where = listing([role_words(r) for r in short])
        players = listing(pool) if pool else "no one"
        head = (f"{where[0].upper()}{where[1:]} can take only {players} between them, fewer "
                "players than positions")
    head += f": {listing(declared)}." if declared else "."
    if undo and other_lines:
        fix = f" {listing(undo)[0].upper()}{listing(undo)[1:]}, or allow players from other lines."
    elif undo:
        fix = f" {listing(undo)[0].upper()}{listing(undo)[1:]} to pick an XI again."
    elif other_lines:
        fix = " The squad has too few players for these positions; allow players from other lines."
    else:
        fix = " The squad has too few players for these positions."
    return head + fix


def ties_sentence(alternatives: int, *, more: bool = False) -> str:
    """REC 5.4's ties line, for the alternatives the pick carries (``more``: there may be
    more than those shown)."""
    if alternatives == 0:
        return ("No other XI gives every position as high a place on its list: this XI is the "
                "only one.")
    lead = f"At least {alternatives} other XIs give" if more else (
        "1 other XI gives" if alternatives == 1 else f"{alternatives} other XIs give")
    return (f"{lead} every position as high a place on its list; the tie rule (the lower "
            "shirt numbers) shows this one.")


def check_sentence(*, formation: str, kept: int, ins: Sequence[tuple[str, str, int | None]],
                   outs: Sequence[str], moved: Sequence[tuple[str, str]], slots: int = 11
                   ) -> str:
    """An edited lineup against the pick (REC 5.4, studio's ``lineup_answer`` grammar, and no
    "start"): "This 4-3-3 keeps 10 of the 11 picks; Medio takes defensive midfield, second
    on that list, in place of Pivote." ``ins`` is (name, role, level or None) for each player
    not in the pick; ``outs`` the picks left out; ``moved`` (name, role) for a pick placed
    elsewhere."""
    if not ins and not moved:
        return f"This {formation} is the XI your criteria pick."
    segments = [f"This {formation} keeps {kept} of the {slots} picks"]
    if ins:
        said = _moves(ins)
        if outs:
            said += f", in place of {listing(outs)}"
        segments.append(said)
    if moved:
        segments.append(listing([f"{name} moves to {role_words(role)}"
                                 for name, role in moved]))
    return "; ".join(segments) + "."


def freshness_sentence(*, through: str | None, through_day: date | None, today: date,
                       stamp: date | None, fd: bool) -> str:
    """REC 5.4's freshness line: "Facts through Real Madrid v Norte, Sat 28 Nov: Wikipedia’s
    tables updated Sun 29 Nov; football-data.org’s matchday squads as read." """
    if through is None or through_day is None:
        head = "No Real Madrid match is counted yet"
    else:
        head = f"Facts through {through}, {day_label(through_day, today)}"
    tail = (f": Wikipedia’s tables updated {day_label(stamp, today)}" if stamp is not None
            else ": Wikipedia’s tables carry no update date")
    if fd:
        tail += "; football-data.org’s matchday squads and scorers as read"
    return head + tail + "."


def left_out_line(names: Sequence[str]) -> str:
    """Players football-data.org's squad lists and Wikipedia's squad list doesn't, or lists
    without a shirt number: on no position's list (REC 1.4.4)."""
    return (f"On no position’s list: {listing(names)}. Every list is drawn from Wikipedia’s "
            "squad list, which doesn’t list them with a shirt number.")


def left_out_lines(items: Sequence, today: date) -> list[str]:
    """Each squad player no list takes, with his own true reason (V1-A1-04, V1-A1-01):
    ``items`` are ``facts.LeftOut`` (name, reason, shirt, other, day)."""
    found: list[str] = []
    for reason in ("not_listed", "no_shirt"):
        names = [item.name for item in items if item.reason == reason]
        if not names:
            continue
        them = "them" if len(names) > 1 else "him"
        if reason == "not_listed":
            found.append(f"On no position’s list: {listing(names)}. Every list is drawn from "
                         f"Wikipedia’s squad list, which doesn’t list {them}.")
        else:
            found.append(f"On no position’s list: {listing(names)}. Wikipedia’s squad list "
                         f"gives {them} no shirt number, and every list is drawn from it.")
    for item in items:
        if item.reason == "shared_shirt":
            found.append(f"On no position’s list: {item.name}. Wikipedia’s squad list gives him "
                         f"shirt number {item.shirt}, which it also gives {item.other}.")
        elif item.reason == "joined":
            found.append(f"On no position’s list: {item.name}. Wikipedia’s transfers table has "
                         f"him joining on {day_label(item.day, today)}, after this match’s day.")
        elif item.reason == "left":
            found.append(f"On no position’s list: {item.name}. Wikipedia’s transfers table has "
                         f"him leaving on {day_label(item.day, today)}, after this match’s day, "
                         "and today’s squad list no longer lists him.")
    return found


SQUAD_TODAY = ("The squad is today’s list: Wikipedia’s transfers tables couldn’t be read, so a "
               "player who joined or left since isn’t told apart.")
"""A replay's line where the article's transfers tables were not read (V1-A1-01)."""


def off_line(label: str, why: str) -> str:
    """A criterion that is off for this pick (REC 3.5)."""
    return f"{label} is off for this pick: {why}"
