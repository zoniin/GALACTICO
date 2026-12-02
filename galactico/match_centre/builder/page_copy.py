"""The lineup builder page's own words (PLAN L3-A, REC 8; R3): headings, control labels, notes
and the lines a control reads out when it changes the page.

Every football sentence of a pick (the answer, the formation line, each pick's reasons, the
conflict, the availability lines) is ``sentences``'; this module holds only the page's
furniture, written once here so that the copy guard reads every word of it
(``tests/test_builder_page.py`` runs ``LINES`` and every function's shapes through
``scan_labels``). The page *picks*; it never rates, ranks or recommends, and the words "start",
"minute" and "injury" are left to the lines that say no free source records them (REC 10.8).
"""

from __future__ import annotations

from collections.abc import Sequence

from . import sentences as say

__all__ = [
    "LINES", "SCOPE", "OPEN_BOARD", "COPY_LINK", "SAVE", "SAVED", "SAVE_FAILED", "OPEN_SAVED",
    "UNDO", "PICKING", "OPPONENT", "ANOTHER_CLUB", "ANOTHER_CLUB_NOTE", "PICK_AGAINST", "HOME",
    "AWAY", "CLUB", "CRITERIA", "ADJUST", "ADJUSTED", "BACK_TO_PRESET", "SAME_FOR_EVERY",
    "ADD_CRITERION", "ADD_FULL", "NO_FLOOR", "FLOOR", "WINDOW", "APPLY", "FORMATION",
    "FORMATION_AUTO", "RULE", "BOARD", "ATTACK", "LEGEND", "LEGEND_LINES", "WHY",
    "WHY_LABEL", "WHY_NEXT", "WHY_ALSO", "WHY_FACTS", "WHY_WHOLE_LIST", "LOCK_HERE", "UNLOCK",
    "MARK_UNAVAILABLE", "SWAP", "CLOSE", "SWAP_HINT", "BENCH", "BENCH_HINT", "AVAILABILITY",
    "NONE_OUT", "MAKE_AVAILABLE", "OTHER_LINES_ON", "OTHER_LINES_OFF", "FORMATIONS",
    "FORMATIONS_NOTE", "PICKED_TAG", "FILLED", "HOLLOW", "OPPONENT_FACTS", "LISTS",
    "LISTS_PICK", "LISTS_SHOW", "TIES", "TIES_NONE", "TIES_EVERY", "TIES_SOME", "TIES_WORK",
    "CANNOT_KNOW", "ABOUT", "REFUSED_BELOW", "EDITED", "BACK_TO_PICK", "EDITED_NOT_LISTED",
    "CONFLICT_HEAD", "NO_FIXTURE_TITLE", "UNAVAILABLE_TITLE", "RETRY", "CREDITS",
    "STEP_OPPONENT", "STEP_CRITERIA", "STEP_XI", "FAMILY_NOTE", "SOURCE_NAMES", "SWAP_CANCEL",
    "LEGEND_EDITED", "PAST_MATCHES", "PAST_MATCHES_NOTE", "PAST_MATCHES_META", "REPLAY_GO",
    "MATCH", "REPLAYING", "APPEARED", "NOT_APPEARED", "UNSETTLED", "UNREAD", "NAMED",
    "NOT_NAMED", "NAMED_UNKNOWN", "LEGEND_REPLAY", "E14_HEAD", "MINE_HEAD", "MINE_LEDE", "MINE_IS",
    "MINE_PICK", "MINE_GO", "MINE_ADD", "MINE_ADD_GO", "MINE_FULL", "MINE_FACT", "MINE_OP",
    "MINE_VALUE", "MINE_SHAPE", "MINE_OPS_OTHER", "MINE_YOURS", "MINE_CHECKS",
    "MINE_SAID_REMOVED", "MINE_RUNS", "MINE_RUN_NO", "MINE_RUN_HERE", "MINE_HEADS", "MINE_TAG",
    "MINE_ORDER", "HEURISTIC", "mine_if", "mine_now", "mine_move", "mine_said_moved",
    "mine_remove", "mine_remove_all", "mine_said_removed",
    "mine_clause_tag", "FORMATION_AUTO_SHORT", "FOLD_OPPONENT", "FOLD_CRITERIA", "FOLD_CHANGE",
    "FOLD_CLOSE",
    "FOLD_VENUES", "FOLD_ADJUSTED", "fold_opponent", "fold_criteria", "SKIP_XI",
    "LIST_HERE", "LIST_IN_XI", "LIST_BENCH", "LIST_OUT", "LOCKED", "UNAVAILABLE",
    "level_words", "level_mark", "said_move", "said_remove", "said_add", "said_reverse",
    "said_window", "said_floor", "floor_option", "plate_words", "edited_place", "sources_line",
    "family_slots", "mini_words", "count_line", "COPIED_EDITED", "STARTED", "REPLAY_STARTED",
    "MINE_RUNS_REPLAY", "RULE_WHY",
]

SCOPE = "Real Madrid · {season}"
OPEN_BOARD = "Open on the lineup board"
COPY_LINK = "Copy link"
SAVE = "Save on this device"
SAVED = ("Saved on this device. This page opens these criteria again from here, against Real "
         "Madrid’s next fixture.")
COPIED_EDITED = "Link copied. It opens your lineup against these criteria."
STARTED = ("The match this link named has kicked off; these are the same criteria against Real "
           "Madrid’s next fixture.")
REPLAY_STARTED = "Replay that match with these criteria"
RULE_WHY = "How the formation is chosen"
MINE_RUNS_REPLAY = ("Your rules against Real Madrid’s next fixtures aren’t shown in a replay: "
                    "open the builder for a coming fixture to see them.")
SAVE_FAILED = "This browser couldn’t save them."
OPEN_SAVED = "Open your saved criteria"
UNDO = "Undo"
PICKING = "Picking…"

PAST_MATCHES = "Past matches"
PAST_MATCHES_NOTE = ("Real Madrid’s played matches this season: the pick from the facts "
                     "recorded before each one, with who appeared in it.")
PAST_MATCHES_META = "Replay a played match"
REPLAY_GO = "Replay this match"
MATCH = "Match"
REPLAYING = "Replay"
APPEARED = "Appeared in the match"
NOT_APPEARED = "Did not appear in the match"
UNSETTLED = "Wikipedia’s history doesn’t say whether he appeared"
UNREAD = "Wikipedia’s history can’t be read right now"
"""A replay's pick while Wikipedia refuses the revision history (critic W3-01): ``UNSETTLED``
is for a history read that does not say."""
NAMED = "Named in the matchday squad"
NOT_NAMED = "Not named in the matchday squad"
NAMED_UNKNOWN = "Matchday squad not shown for this match"
LEGEND_REPLAY = (("appeared", "Tick: appeared in the match (Wikipedia’s revision history)"),
                 ("not-appeared", "Cross: did not appear in it"))
E14_HEAD = "The registered check (E-14)"

STEP_OPPONENT = "Opponent"
STEP_CRITERIA = "Criteria"
STEP_XI = "The XI"
OPPONENT = "Real Madrid’s next fixtures"
ANOTHER_CLUB = "Another club"
ANOTHER_CLUB_NOTE = ("Any club Real Madrid meet in La Liga or the Champions League this "
                     "season, at home or away.")
PICK_AGAINST = "Pick against them"
HOME = "Home"
AWAY = "Away"
CLUB = "Club"

CRITERIA = "Criteria presets"
ADJUST = "Adjust criteria"
ADJUSTED = "Adjusted by you"
BACK_TO_PRESET = "Back to the preset"
SAME_FOR_EVERY = "Use this list for every position"
ADD_CRITERION = "Add a criterion"
ADD_FULL = "Four criteria at most: remove one to add another."
NO_FLOOR = "No floor"
FLOOR = "Floor"
WINDOW = "Matches counted"
APPLY = "Apply"
FAMILY_NOTE = say.FAMILY_NOTE

FORMATION = "Formation"
FORMATION_AUTO = "Chosen by the formation rule"
FORMATION_AUTO_SHORT = "By the rule"
"""The shape menu's first entry, closed, on a narrow phone (V4-05; ``data-bd-short``)."""
RULE = "Formation rule"
BOARD = "The XI your criteria pick"
ATTACK = "↑ Attack"
LEGEND = "Reading the board"
LEGEND_LINES: tuple[tuple[str, str], ...] = (
    ("level", "2nd, 3rd: his place on that position’s list, where he is not first"),
    ("ring-b", "Dashed ring: his Wikipedia article lists a position next to this one"),
    ("ring-c", "Dotted ring: from the same line; his article lists another position"),
    ("lock", "Padlock: locked here by you"),
)
LEGEND_EDITED = ("changed", "Bright ring: a position you changed from the pick")

WHY = "Why he is picked"
WHY_LABEL = "Why each player is picked"
WHY_FACTS = "His facts, in your list’s order"
WHY_NEXT = "Next on this position’s list"
WHY_ALSO = "Also on the list at"
WHY_WHOLE_LIST = "The whole list for this position"
LOCK_HERE = "Lock here"
UNLOCK = "Unlock"
MARK_UNAVAILABLE = "Mark unavailable"
SWAP = "Swap with another player"
SWAP_HINT = "Choose the player to swap with: a position on the board, or a player on the bench."
SWAP_CANCEL = "Cancel the swap"
CLOSE = "Close"

BENCH = "Bench"
BENCH_HINT = "Choose a bench player, then the position he takes: the page sets your lineup "\
             "against the pick."
AVAILABILITY = "Availability"
NONE_OUT = ("No player is marked unavailable. Mark one from his panel on the board to leave "
            "him out of every list.")
MAKE_AVAILABLE = "Make available"
UNAVAILABLE = "Unavailable"
OTHER_LINES_ON = "Allow players from other lines"
OTHER_LINES_OFF = "Only the positions their lists include"

FORMATIONS = "Formations compared"
FORMATIONS_NOTE = ("Each shape’s XI under the same criteria, locks and unavailable players. "
                   "Choose one to keep it.")
PICKED_TAG = "Picked"
FILLED = "Filled: first on that position’s list"
HOLLOW = "Hollow: further down it"

OPPONENT_FACTS = "{club}’s facts"
"""The opponent card's disclosure ("Norte’s facts"; it was "Opponent: Norte" until the phone's
summary "Opponent: Norte, home · Change" came to sit near it, V4-05)."""
LISTS = "The list for each position"
LISTS_PICK = "Position"
LISTS_SHOW = "Show its list"
LIST_HERE = "Takes this position"
LIST_IN_XI = "In the XI at {role}"
LIST_BENCH = "On the bench"
LIST_OUT = "Marked unavailable, so off this list: {names}."
LOCKED = "Locked by you"
TIES = "Ties"
TIES_NONE = "No other XI gives every position as high a place on its list."
TIES_EVERY = "In every XI that ties"
TIES_SOME = "In some of them"
TIES_WORK = "Work out who is in every tied XI"
CANNOT_KNOW = "What this cannot know"
ABOUT = "About these numbers"
REFUSED_BELOW = "Below is the pick with the default criteria."
EDITED = "Your lineup"
BACK_TO_PICK = "Back to the pick"
EDITED_NOT_LISTED = "Not on this position’s list"
CONFLICT_HEAD = "No XI with what you declared"
NO_FIXTURE_TITLE = "Which XI do your criteria pick?"
UNAVAILABLE_TITLE = "Lineup builder"
RETRY = "Try again"
CREDITS = "Sources used on this page: {names}."
MINE_HEAD = "Your own formation rule"
MINE_HEADS = "Your own formation rules"
MINE_LEDE = ("Write a rule that picks the formation from one fact of the opponent’s record "
             "before the match. This page ships no rule of its own.")
MINE_IS = "is"
MINE_PICK = "pick"
MINE_GO = "Use my rule"
MINE_ADD = "Add another rule"
MINE_ADD_GO = "Add this rule"
MINE_FULL = "Three rules at most: remove one to add another."
MINE_FACT = "Opponent fact"
MINE_OP = "Comparison"
MINE_VALUE = "Number"
MINE_SHAPE = "Formation your rule picks"
MINE_OPS_OTHER = "Every other fact"
MINE_YOURS = "Your rules, in the order they are tried"
MINE_CHECKS: dict[str, str] = {
    "applies": "Applies to this fixture",
    "not": "Doesn’t apply to this fixture",
    "unread": "Can’t be read for this fixture",
    "blocked": "Applies, but its formation can’t be taken here",
    "untried": "Not tried: an earlier rule applies",
}
"""Each rule's state for the fixture shown, beside it (the formation line says why)."""
MINE_SAID_REMOVED = "Rule removed."
MINE_RUNS = "Your rules against Real Madrid’s next fixtures"
MINE_RUN_NO = "No rule applies"
MINE_RUN_HERE = "Shown above"
MINE_TAG = "Your rule"
MINE_ORDER = "In the order they are played. Choose one to pick against it."
HEURISTIC = "Heuristic"
FOLD_OPPONENT = "Opponent"
FOLD_CRITERIA = "Criteria"
FOLD_CHANGE = "Change"
FOLD_CLOSE = "Close"
FOLD_VENUES = {"home": "home", "away": "away", "neutral": "neutral ground"}
FOLD_ADJUSTED = "adjusted"
"""V4-05: the two steps fold behind one summary line each that says what is chosen
("Opponent: Norte, home · Change"); ``fold_opponent`` and ``fold_criteria`` write the part
before the "·". X-02 (Phase X): on every width, beside the board from 1100 px (above Why) and
under it below, closed until the reader opens one."""
SKIP_XI = "Skip to the XI"
"""X-02 (X0-builder-11): the page's first stop for a keyboard, to the board's first plate."""

SOURCE_NAMES: dict[str, str] = {
    "wikipedia": "Wikipedia", "football_data_org": "football-data.org", "wikidata": "Wikidata",
}
"""A source as a fact's row names it (the footer and About give the full credit)."""

LINES: tuple[str, ...] = (
    OPEN_BOARD, COPY_LINK, SAVE, SAVED, SAVE_FAILED, OPEN_SAVED, UNDO, PICKING, COPIED_EDITED,
    STARTED, REPLAY_STARTED, MINE_RUNS_REPLAY, RULE_WHY, STEP_OPPONENT, SKIP_XI,
    STEP_CRITERIA, STEP_XI, OPPONENT, ANOTHER_CLUB, ANOTHER_CLUB_NOTE, PICK_AGAINST, HOME, AWAY,
    CLUB, CRITERIA, ADJUST, ADJUSTED, BACK_TO_PRESET, SAME_FOR_EVERY, ADD_CRITERION, ADD_FULL,
    NO_FLOOR, FLOOR, WINDOW, APPLY, FAMILY_NOTE, FORMATION, FORMATION_AUTO, RULE, BOARD,
    ATTACK, LEGEND, *(text for _, text in LEGEND_LINES), LEGEND_EDITED[1], WHY, WHY_LABEL,
    WHY_FACTS, WHY_NEXT,
    WHY_ALSO, WHY_WHOLE_LIST, LOCK_HERE, UNLOCK, MARK_UNAVAILABLE, SWAP, SWAP_HINT,
    SWAP_CANCEL, CLOSE, LIST_HERE, LIST_IN_XI, LIST_BENCH, LIST_OUT, LOCKED, UNAVAILABLE,
    BENCH, BENCH_HINT, AVAILABILITY, NONE_OUT, MAKE_AVAILABLE, OTHER_LINES_ON, OTHER_LINES_OFF,
    FORMATIONS, FORMATIONS_NOTE, PICKED_TAG, FILLED, HOLLOW, LISTS, LISTS_PICK, LISTS_SHOW,
    TIES, TIES_NONE, TIES_EVERY, TIES_SOME, TIES_WORK, CANNOT_KNOW, ABOUT, REFUSED_BELOW,
    EDITED, BACK_TO_PICK, EDITED_NOT_LISTED, CONFLICT_HEAD, NO_FIXTURE_TITLE,
    UNAVAILABLE_TITLE, RETRY, PAST_MATCHES, PAST_MATCHES_NOTE, PAST_MATCHES_META, REPLAY_GO,
    MATCH, REPLAYING, APPEARED, NOT_APPEARED, UNSETTLED, UNREAD, NAMED, NOT_NAMED,
    NAMED_UNKNOWN,
    *(text for _, text in LEGEND_REPLAY), E14_HEAD, MINE_HEAD, MINE_LEDE, MINE_IS, MINE_PICK,
    MINE_GO, MINE_ADD, MINE_ADD_GO, MINE_FULL, MINE_FACT, MINE_OP, MINE_VALUE, MINE_SHAPE,
    MINE_OPS_OTHER, MINE_YOURS, *MINE_CHECKS.values(), MINE_SAID_REMOVED, MINE_RUNS,
    MINE_RUN_NO, MINE_RUN_HERE, MINE_HEADS, MINE_TAG, MINE_ORDER, HEURISTIC, FOLD_OPPONENT,
    FOLD_CRITERIA, FOLD_CHANGE, FOLD_CLOSE, *FOLD_VENUES.values(), FOLD_ADJUSTED,
    FORMATION_AUTO_SHORT,
)
"""Every fixed line of the page, for the copy guard's test."""


# ------------------------------------------------------------------ shapes


def level_words(level: int) -> str:
    """"First on this position’s list", "Third on this position’s list"."""
    word = say.nth(level)
    return f"{word[0].upper()}{word[1:]} on this position’s list"


def level_mark(level: int) -> str:
    """The board's mark of a level past the first: "2nd", "3rd", "11th"."""
    if 10 <= level % 100 <= 20:
        return f"{level}th"
    return f"{level}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(level % 10, 'th')}"


def plate_words(role_name: str, name: str, level: int | None, class_label: str | None,
                locked: bool, appeared: bool | None = None, replay: bool = False,
                unread: bool = False) -> str:
    """What a screen reader hears for a plate: "Right-back: Zaga, first on this position’s
    list; lists this position; locked here"."""
    parts = [f"{role_name}: {name}"]
    if level is not None:
        parts.append(level_words(level).lower())
    else:
        parts.append(EDITED_NOT_LISTED.lower())
    if class_label:
        parts.append(class_label.lower())
    if locked:
        parts.append("locked here")
    if replay:
        # Wikipedia's name keeps its capital (the two "not known" lines start with it).
        parts.append(APPEARED.lower() if appeared else NOT_APPEARED.lower()
                     if appeared is False else UNREAD if unread else UNSETTLED)
    return "; ".join([", ".join(parts[:2]), *parts[2:]])


def said_move(label: str, family: str, place: int, of: int) -> str:
    """The live line after a move: "Appearances, all competitions is now 1st of 3 for
    midfielders."""
    return f"{label} is now {level_mark(place)} of {of} for {family}."


def said_remove(label: str, family: str) -> str:
    return f"{label} removed for {family}."


def said_add(label: str, family: str) -> str:
    return f"{label} added for {family}, last in the list."


def said_reverse(label: str, family: str, direction: str) -> str:
    return f"{label} for {family}: {direction.lower()}."


def said_window(label: str, family: str) -> str:
    return f"Now counting {label[0].lower()}{label[1:]} for {family}."


def said_floor(label: str, family: str) -> str:
    return f"Floor for {family}: {label[0].lower()}{label[1:]}."


def floor_option(k: int, window: int | None) -> str:
    """A floor's menu entry: "At least 3 of 6", "At least 4"."""
    return f"At least {k} of {window}" if window is not None else f"At least {k}"


def edited_place(name: str, role_name: str, level: int | None, picked: str | None) -> str:
    """An edited position's line: "Banda at right centre-back: third on this position’s list;
    the pick has Muro here."""
    where = (level_words(level).lower() if level is not None else EDITED_NOT_LISTED.lower())
    head = f"{name} at {role_name[0].lower()}{role_name[1:]}: {where}"
    return f"{head}; the pick has {picked} here." if picked else f"{head}."


def sources_line(names: Sequence[str]) -> str:
    return CREDITS.format(names=say.listing(list(names)))


def family_slots(roles: Sequence[str]) -> str:
    """The family's positions in this formation: "LCM · DM · RCM"."""
    return " · ".join(roles)


def mini_words(formation: str, first: int | None, slots: int) -> str:
    """A mini board's figure in words: "4-3-3: 11 of 11 positions get the first player on
    their list"."""
    if first is None:
        return f"{formation}: no XI"
    return f"{formation}: {first} of {slots} first choices"


def count_line(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def mine_if(club: str) -> str:
    """The rule form's first words: "If Norte’s"."""
    return f"If {club}’s"


def mine_now(text: str, *, replay: bool = False) -> str:
    """The chosen fact for this opponent, under the form: "Now: Norte have conceded 5 goals in
    3 matches in La Liga." (the reply's reading, as the server wrote it). In a replay the fact
    is read before the match's day, so it says so: "Before the match: …" (root step V3, N-G24)."""
    return f"{'Before the match' if replay else 'Now'}: {text.rstrip('.')}."


def mine_move(n: int) -> str:
    """Move up's name for the n-th rule (n ≥ 2)."""
    return f"Move rule {n} up"


def mine_said_moved(n: int) -> str:
    """The live line after a rule moved up to place ``n`` (1-based)."""
    return f"Rule moved up: it is now tried {say.nth(n)}."


def mine_remove(n: int, several: bool) -> str:
    return f"Remove rule {n}" if several else "Remove your rule"


def mine_remove_all(count: int) -> str:
    return "Remove your rules" if count > 1 else "Remove your rule"


def mine_said_removed(rule: str) -> str:
    """The line read out when the reader's rules are removed."""
    return f"Your rules removed. The formation rule is {rule[0].lower()}{rule[1:]} again."


def mine_clause_tag(n: int) -> str:
    """Which of several rules applied to a fixture: "Rule 2"."""
    return f"Rule {n}"


def fold_opponent(club: str | None, where: str | None) -> str:
    """The opponent's summary on a phone (V4-05): "Opponent: Norte, home"; a replay's
    "Opponent: Test Roma, Tue 24 Nov"; with no fixture chosen, "Opponent: none chosen"."""
    if not club:
        return f"{FOLD_OPPONENT}: none chosen"
    return f"{FOLD_OPPONENT}: {club}, {where}" if where else f"{FOLD_OPPONENT}: {club}"


def fold_criteria(preset: str, adjusted: bool, off: int = 0) -> str:
    """The criteria's summary on a phone (V4-05): "Criteria: Season use", "Criteria: Goals,
    adjusted"; with criteria off for this pick, how many, since their lines sit inside the
    closed fold (root step W2): "Criteria: Recent appearances, 3 off"."""
    said = f"{FOLD_CRITERIA}: {preset}{f', {FOLD_ADJUSTED}' if adjusted else ''}"
    return f"{said}, {off} off" if off else said
