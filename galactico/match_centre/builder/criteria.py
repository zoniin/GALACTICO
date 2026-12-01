"""The lineup builder's criteria (PLAN 6.1, REC 2 and 3.5): the catalogue, the presets, the
families and the slot table, the position vocabulary with its classes, and the token grammar
a link's ``lists`` is written in.

This is configuration in code, reviewed like ``CLUB_NAMES``. Every served string here (labels,
definitions, notes, refusal sentences) passes the copy guard; the hosted modules cannot import
it, so ``tests/test_builder_criteria.py`` runs every one through ``scan_labels`` (R3). Every id
is a reply key and a link token and passes ``banned_key_paths(parts=BANNED_KEY_PARTS)``.

**What a criterion is (REC 2.1, R1a).** One named, defined count or fact, never two combined:
a label that names what is counted, one sentence of definition, the providers it is read from,
what it is out of, a direction, and an evidence class. Nothing here, or anywhere in the builder,
combines criteria into one number per player.

**Families and slots (REC 2.3).** Each slot of ``studio.FORMATIONS`` belongs to one family
(GK, CB, FB, MF, W, ST); a family's slots share one list of criteria. A slot also has a side
(L, C, R), a depth for midfield (deep, central, advanced), and the squad group it takes its
player from in ``studio.FORMATIONS`` (GK, DF, MF, FW).

**Classes (REC 2.3; Phase W decision D02).** A player's class at a slot is read from the
positions his Wikipedia infobox lists. A listed position *fits the slot exactly* where it is the
slot's family, at the slot's depth for midfield, on a side that does not contradict the slot's
(an unknown side, or a central one, never contradicts). There are two readings of the list:

- **The product's** (``PRODUCT_READING``, "any"; every product path passes it): the list is read
  in any order.
  - A, "lists this position": ANY listed position fits the slot exactly;
  - B, "lists a position next to it": otherwise, a listed position is the slot's family on the
    other side or at another midfield depth, or names the slot's family as its second home (a
    "Forward" on a wing, an "Attacking midfielder" at left or right attacking midfield).
- **The registered one** (``REGISTERED_READING``, "first"; REC 2.3 as E-14's protocol froze
  it, and the default, so ``validation.builder_agreement`` and a rerun of part A read it with no
  argument): A where the FIRST listed position fits the slot exactly; B where a later listed
  position is the slot's family, or the first one is but on the other side or at another
  midfield depth, or a second home as above.

Under both:

- C, "same line": his squad group is the slot's, and no listed position matches;
- D, "another line", only where the reader allows other lines: an outfield player at any
  outfield slot. A goalkeeper is never placed outfield, and an outfield player never in goal.

On the real season (1 December 2026) the registered reading put a "Midfielder" with 1
appearance ahead of an "Attacking midfielder, Central midfielder" with 19 at left central
midfield, the generic word listed first beating the precise one listed second; infobox order is
a weak signal, so the product reads every listed position.

An unknown position string matches nothing, so a player whose article lists none the
vocabulary knows is class C in his own line (the caller passes the squad group, else
football-data.org's coarse position).

**Token grammar (PLAN 6.1).**

```
lists   := family ":" token ("," token){0,3} (";" family ":" ...)*
token   := id ["-"] ["@" window] ["~" floor]
```

``-`` orders fewer first, only where the criterion is reversible (a bare token orders more
first); ``@`` sets the window of a "last N" criterion (3, 6 or 10; 6 when left out); ``~`` makes
the token a floor: a yes-or-no criterion, "at least k", those who meet it first. A floor never
removes a player, so a position is never left empty by one. ``normalise`` gives the canonical
form (families in order, defaults dropped, a family's list equal to the preset's dropped) or a
``Refusal`` with one plain sentence (the API's 422).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ..studio import FORMATIONS, ROLE_NAMES

__all__ = [
    "FAMILIES", "FAMILY_LABELS", "FAMILY_WORDS", "SLOT_FAMILY", "SLOT_SIDE", "SLOT_DEPTH",
    "SLOT_GROUP", "Place", "PLACES", "family_of", "formation_families",
    "Listed", "VOCABULARY", "listed", "CLASSES", "CLASS_LABELS", "position_class",
    "READINGS", "REGISTERED_READING", "PRODUCT_READING",
    "ALLOW", "OTHER_LINES",
    "Criterion", "CATALOGUE", "WINDOWS", "DEFAULT_WINDOW", "MAX_TOKENS", "MAX_FLOOR",
    "Token", "token_label", "direction_words", "Preset", "PRESETS", "DEFAULT_PRESET",
    "E14_WITHDRAWN", "preset_withdrawn", "PRODUCT_AMENDED", "AMENDED_LINE", "offered",
    "WITHDRAWN_EXPERIENCE", "PRESET_RULE", "ORDER_RULE", "MISSING_RULE", "TIE_KEY",
    "MENU_ORDER", "Criteria", "Refusal", "normalise", "parse_token",
]

# --- Families and slots (REC 2.3) ---------------------------------------------------------

FAMILIES: tuple[str, ...] = ("GK", "CB", "FB", "MF", "W", "ST")
"""The families in their declared order: a link and every reply list them in it."""

FAMILY_LABELS: dict[str, str] = {
    "GK": "Goalkeeper", "CB": "Centre-backs", "FB": "Full-backs and wing-backs",
    "MF": "Midfielders", "W": "Wide players", "ST": "Strikers",
}
"""Each family's heading in Adjust criteria."""

FAMILY_WORDS: dict[str, str] = {
    "GK": "the goalkeeper", "CB": "centre-backs", "FB": "full-backs and wing-backs",
    "MF": "midfielders", "W": "wide players", "ST": "strikers",
}
"""Each family as a sentence names it."""

SLOT_FAMILY: dict[str, str] = {
    "GK": "GK",
    "LCB": "CB", "CB": "CB", "RCB": "CB",
    "LB": "FB", "RB": "FB", "LWB": "FB", "RWB": "FB",
    "DM": "MF", "LDM": "MF", "RDM": "MF", "LCM": "MF", "RCM": "MF", "AM": "MF",
    "LW": "W", "RW": "W", "LM": "W", "RM": "W", "LAM": "W", "RAM": "W",
    "ST": "ST", "LS": "ST", "RS": "ST",
}
"""Every slot ``studio`` names and the family whose list it takes (REC 2.3)."""

SLOT_SIDE: dict[str, str] = {role: role[0] if role[0] in "LR" else "C" for role in SLOT_FAMILY}
"""L, C or R: the side a slot's name puts it on ("LCB" left, "DM" central)."""

SLOT_DEPTH: dict[str, str] = {
    "DM": "deep", "LDM": "deep", "RDM": "deep", "LCM": "central", "RCM": "central",
    "AM": "advanced",
}
"""A midfield slot's depth; class A in midfield needs the player's listed depth to match."""

SLOT_GROUP: dict[str, str] = {
    "GK": "GK", "LCB": "DF", "CB": "DF", "RCB": "DF", "LB": "DF", "RB": "DF",
    "LWB": "MF", "RWB": "MF", "DM": "MF", "LDM": "MF", "RDM": "MF", "LCM": "MF", "RCM": "MF",
    "AM": "MF", "LM": "MF", "RM": "MF", "LAM": "MF", "RAM": "MF",
    "LW": "FW", "RW": "FW", "ST": "FW", "LS": "FW", "RS": "FW",
}
"""The squad group each slot takes its player from in ``studio.FORMATIONS`` (a test holds the
two equal), which class C reads: a 3-5-2's wing-backs come from the midfield, as on Lineup."""


@dataclass(frozen=True)
class Place:
    """One slot as the criteria read it."""

    role: str           # "LCB"
    name: str           # "Left centre-back", studio.ROLE_NAMES
    family: str         # "CB"
    side: str           # "L", "C" or "R"
    depth: str | None   # midfield only
    group: str          # the squad group it takes its player from


PLACES: dict[str, Place] = {
    role: Place(role, ROLE_NAMES[role], family, SLOT_SIDE[role], SLOT_DEPTH.get(role),
                SLOT_GROUP[role])
    for role, family in SLOT_FAMILY.items()
}


def family_of(role: str) -> str:
    """The family whose list a slot takes ("RCM" is MF); a slot no table names raises."""
    try:
        return SLOT_FAMILY[role]
    except KeyError:
        raise ValueError(f"no family for the slot {role!r}") from None


def formation_families(formation: str) -> dict[str, str]:
    """Each slot of one of ``studio.FORMATIONS`` and its family, in the formation's order."""
    return {slot["role"]: family_of(slot["role"]) for slot in FORMATIONS[formation]}


# --- The position vocabulary (REC 2.3) ----------------------------------------------------

@dataclass(frozen=True)
class Listed:
    """What one listed position string means: a family, a side where its words give one, a
    depth for midfield, and any family it is a second home in (class B there)."""

    family: str
    side: str | None = None            # "L", "R", "C" or None (not stated)
    depth: str | None = None           # midfield: "deep", "central" or "advanced"
    wing: bool = False                 # a wing-back
    also: tuple[tuple[str, frozenset[str] | None], ...] = ()
    """(family, slots) where this position is class B; ``None`` is every slot of the family."""


_WIDE_AM = frozenset({"LAM", "RAM"})
_ADVANCED = frozenset({"AM"})

_TABLE: tuple[tuple[tuple[str, ...], Listed], ...] = (
    (("Goalkeeper",), Listed("GK", "C")),
    (("Centre-back", "Center-back", "Central defender", "Sweeper"), Listed("CB", "C")),
    (("Defender",), Listed("CB", None, also=(("FB", None),))),
    (("Left-back",), Listed("FB", "L")),
    (("Right-back",), Listed("FB", "R")),
    (("Full-back",), Listed("FB", None)),
    (("Wing-back",), Listed("FB", None, wing=True)),
    (("Left wing-back",), Listed("FB", "L", wing=True)),
    (("Right wing-back",), Listed("FB", "R", wing=True)),
    (("Defensive midfielder", "Holding midfielder", "Defensive midfield"),
     Listed("MF", "C", "deep")),
    (("Central midfielder", "Centre midfielder", "Midfielder", "Box-to-box",
      "Box-to-box midfielder"), Listed("MF", "C", "central")),
    (("Attacking midfielder", "Playmaker"),
     Listed("MF", "C", "advanced", also=(("W", _WIDE_AM),))),
    (("Winger", "Wide midfielder"), Listed("W", None)),
    (("Left winger", "Left midfielder"), Listed("W", "L")),
    (("Right winger", "Right midfielder"), Listed("W", "R")),
    (("Forward",), Listed("ST", None, also=(("W", None),))),
    (("Striker", "Centre-forward", "Center-forward"), Listed("ST", "C")),
    (("Second striker",), Listed("ST", "C", also=(("MF", _ADVANCED),))),
)


def _fold(text: str) -> str:
    """A listed position as the vocabulary keys it: lower case, "center" read as "centre",
    and every character that is not a letter dropped ("Centre-back" and "centre back" agree)."""
    return re.sub(r"[^a-z]", "", text.casefold().replace("center", "centre"))


VOCABULARY: dict[str, Listed] = {_fold(word): meaning for words, meaning in _TABLE
                                 for word in words}
"""The declared reading of each listed position string, keyed by its folded form."""


def listed(position: str | None) -> Listed | None:
    """What a listed position means, or ``None`` for a string the vocabulary does not know."""
    return VOCABULARY.get(_fold(position)) if position else None


CLASSES: tuple[str, ...] = ("A", "B", "C", "D")
"""The position classes in list order: the ``pos`` criterion puts A first."""

CLASS_LABELS: dict[str, str] = {
    "A": "Lists this position", "B": "Lists a position next to it", "C": "Same line",
    "D": "Another line",
}
"""The served labels, the product reading's (D02): A may be listed anywhere in the article's
list; B lists the slot's family on the other side, at another midfield depth, or as a second
home."""

READINGS: tuple[str, ...] = ("first", "any")
"""How the article's list of positions is read for class A: its first position only, or any."""

REGISTERED_READING = "first"
"""REC 2.3 as E-14's protocol registered it: class A where the FIRST listed position fits the
slot exactly. The default of ``position_class``, ``assign.lists`` and ``assign.levels_for``, so
E-14's pipeline reads it with no argument and a rerun of part A reproduces."""

PRODUCT_READING = "any"
"""The product's reading (Phase W decision D02, ADR-0038's Phase W note): class A where ANY
listed position fits the slot exactly. Every product path passes it (``routes`` and the page
through it); a test spies on every class the API works out."""

ALLOW: tuple[str, ...] = ("listed", "line")
"""``listed`` (the default): classes A, B and C are eligible. ``line``: class D as well."""

OTHER_LINES = ("Other lines allowed: any outfield player may take any outfield position, after "
               "those whose articles list it and those from its own line. A goalkeeper stays "
               "in goal.")


def _contradicts(player_side: str | None, slot_side: str) -> bool:
    return player_side in ("L", "R") and slot_side in ("L", "R") and player_side != slot_side


def _goalkeeper(group: str | None, read: Sequence[Listed | None]) -> bool | None:
    """Whether the player is a goalkeeper (his squad group, else his first known listed
    position); ``None`` where neither is known."""
    if group is not None:
        return group == "GK"
    known = [item for item in read if item is not None]
    return known[0].family == "GK" if known else None


def _fits(item: Listed | None, place: Place) -> bool:
    """Whether one listed position fits the slot exactly: its family, its depth for
    midfield, and a side that does not contradict the slot's."""
    return (item is not None and item.family == place.family
            and (place.family != "MF" or item.depth == place.depth)
            and not _contradicts(item.side, place.side))


def position_class(positions: Sequence[str], group: str | None, role: str,
                   allow: str = "listed", reading: str = REGISTERED_READING) -> str | None:
    """The player's class at a slot (A, B, C, or D where other lines are allowed), or ``None``
    where he is not on that slot's list. ``positions`` are his infobox's, in listed order;
    ``group`` is his squad group (GK, DF, MF, FW), else football-data.org's coarse one;
    ``reading`` is ``REGISTERED_READING`` (the default, E-14's) or ``PRODUCT_READING``."""
    if allow not in ALLOW:
        raise ValueError(f"allow must be one of {ALLOW}")
    if reading not in READINGS:
        raise ValueError(f"reading must be one of {READINGS}")
    place = PLACES[role]
    read = [listed(position) for position in positions]
    if reading == PRODUCT_READING:
        if any(_fits(item, place) for item in read):
            return "A"
        if any(item is not None and item.family == place.family for item in read):
            return "B"
    else:
        first = read[0] if read else None
        if first is not None and first.family == place.family:
            return "A" if _fits(first, place) else "B"
        if any(item is not None and item.family == place.family for item in read[1:]):
            return "B"
    for item in read:
        if item is not None and any(family == place.family and (roles is None or role in roles)
                                    for family, roles in item.also):
            return "B"
    if group is not None and group == place.group:
        return "C"
    if allow == "line" and place.family != "GK" and _goalkeeper(group, read) is False:
        return "D"
    return None


# --- The catalogue (REC 2.2) --------------------------------------------------------------

WINDOWS: tuple[int, ...] = (3, 6, 10)
DEFAULT_WINDOW = 6
MAX_TOKENS = 4
"""At most four criteria a family, listed position included."""
MAX_FLOOR = 99

WITHDRAWN_EXPERIENCE = ("Caps and league games is not offered: some squad players’ Wikipedia "
                        "infoboxes list no senior national team, so the counts cannot be shown "
                        "for every player.")
"""B14's one served line: the gate failed (D4-B probe 6), so the preset and its two criteria
are withdrawn, never shown half-filled."""

_ALL = FAMILIES
_OUTFIELD = ("CB", "FB", "MF", "W", "ST")
_ATTACK = ("MF", "W", "ST")


@dataclass(frozen=True)
class Criterion:
    """One catalogue entry. ``label`` and ``floor`` hold ``{n}`` for a window."""

    id: str
    template: str
    definition: str
    sources: tuple[str, ...]           # provider ids (providers/base.py)
    out_of: str | None                 # what the count is out of, in words
    direction: str                     # what a bare token puts first: more, fewer, yes, class
    evidence: str                      # OBSERVED or DERIVED (ADR-0001)
    families: tuple[str, ...]          # where Add criterion offers it
    reversible: bool = False           # "-" puts fewer first
    windows: tuple[int, ...] = ()      # a "last N" criterion's windows
    floor: str | None = None           # the floor's label, where a floor is offered
    menu: str = ""                     # the token Add criterion inserts (its id by default)
    withdrawn: str | None = None       # B14's line where the gate withdrew it

    def __post_init__(self) -> None:
        if not self.menu:
            object.__setattr__(self, "menu", self.id)

    @property
    def label(self) -> str:
        """The served label, a window written N ("Appeared in the last N matches")."""
        return self.template.format(n="N")


_CATALOGUE: tuple[Criterion, ...] = (
    Criterion(
        "pos", "Listed position",
        "Whether his Wikipedia article lists this position, reading every position it lists "
        "in any order; else whether it lists one next to it (the other side, another "
        "midfield depth, or a forward on a wing); else whether he is from the same line, by "
        "his squad group where it lists none this page knows.",
        ("wikipedia", "football_data_org"), None, "class", "OBSERVED", _ALL),
    Criterion(
        "apps", "Appearances, all competitions",
        "Matches he appeared in for Real Madrid this season, starting or as a substitute, in "
        "all competitions.",
        ("wikipedia",), "Real Madrid’s matches before the fixture date", "more", "OBSERVED",
        _ALL, floor="At least {k} {appearance}, all competitions"),
    Criterion(
        "apps_comp", "Appearances in this competition",
        "Matches he appeared in for Real Madrid this season in the fixture’s competition.",
        ("wikipedia",), "Real Madrid’s matches in this competition before the fixture date",
        "more", "OBSERVED", _ALL, floor="At least {k} {appearance} in this competition"),
    Criterion(
        "last", "Appeared in the last {n} matches",
        "Of Real Madrid’s last N matches in all competitions, those he appeared in, read from "
        "the change in Wikipedia’s appearance table across each match.",
        ("wikipedia",), "N, less the matches not attributable for him", "more", "DERIVED",
        _ALL, windows=WINDOWS, floor="Appeared in at least {k} of the last {n} matches"),
    Criterion(
        "named", "Named in the last {n} matchday squads",
        "Of Real Madrid’s last N matches, those whose matchday squad named him.",
        ("football_data_org",), "N", "more", "DERIVED", _ALL, windows=WINDOWS,
        floor="Named in at least {k} of the last {n} matchday squads"),
    Criterion(
        "named_last", "Named in the last matchday squad",
        "Whether the matchday squad of Real Madrid’s latest match named him.",
        ("football_data_org",), None, "yes", "DERIVED", _ALL),
    Criterion(
        "load", "Appearances in the 14 days before kick-off",
        "His appearances in Real Madrid’s matches in the 14 calendar days before the fixture.",
        ("wikipedia",), "Real Madrid’s matches in those 14 days", "more", "DERIVED", _ALL,
        reversible=True, menu="load-",
        floor="At least {k} {appearance} in the 14 days before kick-off"),
    Criterion(
        "rest", "Days since his last appearance",
        "Calendar days from his latest appearance to the fixture.",
        ("wikipedia",), None, "more", "DERIVED", _ALL, reversible=True,
        floor="At least {k} {day} since his last appearance"),
    Criterion(
        "goals", "Goals, all competitions",
        "Goals credited to him this season in all competitions, own goals excluded.",
        ("wikipedia",), "his appearances", "more", "OBSERVED", ("FB", "MF", "W", "ST"),
        floor="At least {k} {goal}, all competitions"),
    Criterion(
        "goals_comp", "Goals in this competition",
        "Goals credited to him this season in the fixture’s competition, own goals excluded.",
        ("wikipedia",), "his appearances in this competition", "more", "OBSERVED", _ATTACK,
        floor="At least {k} {goal} in this competition"),
    Criterion(
        "goals_last", "Goals in the last {n} matches",
        "Goals credited to him in Real Madrid’s last N matches, from Wikipedia’s match reports.",
        ("wikipedia",), "N", "more", "OBSERVED", _ATTACK, windows=WINDOWS,
        floor="At least {k} {goal} in the last {n} matches"),
    Criterion(
        "band_apps", "Appearances against this part of the table",
        "His appearances in Real Madrid’s league matches against clubs in the opponent’s part "
        "of the table (places 1–6, or 7 and below), each club placed by the table before that "
        "match.",
        ("wikipedia", "football_data_org"), "Real Madrid’s matches against that part of the "
        "table", "more", "DERIVED", _ALL,
        floor="At least {k} {appearance} against this part of the table"),
    Criterion(
        "band_goals", "Goals against this part of the table",
        "His goals in Real Madrid’s league matches against clubs in the opponent’s part of the "
        "table, each club placed by the table before that match.",
        ("wikipedia", "football_data_org"), "Real Madrid’s matches against that part of the "
        "table", "more", "DERIVED", _ATTACK,
        floor="At least {k} {goal} against this part of the table"),
    Criterion(
        "h2h_goals", "Goals against this club since 2023/24",
        "His goals in competitive meetings with this opponent from the 2023/24 season on, from "
        "Wikipedia’s match reports.",
        ("wikipedia",), "the meetings since 2023/24", "more", "OBSERVED", _ATTACK,
        floor="At least {k} {goal} against this club since 2023/24"),
    Criterion(
        "venue_apps", "Appearances at home, or away, matching this fixture",
        "His appearances in Real Madrid’s home matches where the fixture is at home, or in its "
        "away matches where it is away.",
        ("wikipedia", "football_data_org"), "Real Madrid’s matches at that venue", "more",
        "DERIVED", _ALL,
        floor="At least {k} {appearance} at home, or away, matching this fixture"),
    Criterion(
        "yellow", "Yellow cards, all competitions",
        "Yellow cards shown to him this season in all competitions, second yellows included.",
        ("wikipedia",), "his appearances", "fewer", "OBSERVED", _OUTFIELD),
    Criterion(
        "red", "Red cards, all competitions",
        "His dismissals this season in all competitions, straight red or second yellow.",
        ("wikipedia",), "his appearances", "fewer", "OBSERVED", _OUTFIELD),
    Criterion(
        "clean_sheets", "Clean sheets (Wikipedia’s count)",
        "Wikipedia’s count of his clean sheets this season, shared with the defence in front of "
        "him.",
        ("wikipedia",), "his appearances", "more", "OBSERVED", ("GK",),
        floor="At least {k} {clean_sheet} (Wikipedia’s count)"),
    Criterion(
        "assists", "Assists recorded (La Liga and Champions League, scorers only)",
        "football-data.org’s assists, which it lists only for players who have scored in that "
        "competition.",
        ("football_data_org",), None, "more", "OBSERVED", ("FB", "MF", "W", "ST")),
    Criterion(
        "caps", "International caps",
        "Senior international appearances, as his Wikipedia infobox gives them, with its "
        "update date.",
        ("wikipedia",), None, "more", "OBSERVED", _ALL,
        floor="At least {k} international {cap}", withdrawn=WITHDRAWN_EXPERIENCE),
    Criterion(
        "league_career", "Senior league appearances",
        "His senior club league appearances, the sum of his Wikipedia infobox’s rows, with its "
        "update date.",
        ("wikipedia",), None, "more", "DERIVED", _ALL,
        floor="At least {k} senior league {appearance}", withdrawn=WITHDRAWN_EXPERIENCE),
    Criterion(
        "age", "Age on match day",
        "His age in years and days on the fixture date.",
        ("football_data_org",), None, "more", "OBSERVED", _ALL, reversible=True),
)

CATALOGUE: dict[str, Criterion] = {criterion.id: criterion for criterion in _CATALOGUE}
"""Every criterion by id, in catalogue order (the order the menus print)."""

_TOKEN = re.compile(r"([a-z][a-z0-9_]*)(-)?(?:@(\d{1,3}))?(?:~(\d{1,3}))?")
"""``id ["-"] ["@" window] ["~" floor]``, on lower-cased text."""
_NOUNS = {"appearance": "appearances", "day": "days", "goal": "goals", "cap": "caps",
          "clean_sheet": "clean sheets"}
_DIRECTION = {"more": "More first", "fewer": "Fewer first", "yes": "Yes first",
              "class": "Lists this position, then one next to it, then the same line"}
_DIRECTION_OF = {"age": {"more": "Older first", "fewer": "Younger first"},
                 "rest": {"more": "More days first", "fewer": "Fewer days first"}}


@dataclass(frozen=True)
class Token:
    """One criterion in one family's list: the criterion, its direction where reversible, its
    window where it has one (always set, 6 when the link leaves it out), and a floor."""

    id: str
    fewer: bool = False
    window: int | None = None
    floor: int | None = None

    def __post_init__(self) -> None:
        criterion = CATALOGUE[self.id]
        if criterion.windows and self.window is None:
            object.__setattr__(self, "window", DEFAULT_WINDOW)

    @property
    def criterion(self) -> Criterion:
        return CATALOGUE[self.id]

    @property
    def key(self) -> str:
        """The fact this token reads: the id, with the window for a "last N" criterion
        ("last@6"). Direction and floor read the same fact."""
        return f"{self.id}@{self.window}" if self.window is not None else self.id

    @property
    def text(self) -> str:
        """The token in canonical form: the default window dropped."""
        window = f"@{self.window}" if self.window not in (None, DEFAULT_WINDOW) else ""
        floor = f"~{self.floor}" if self.floor is not None else ""
        return f"{self.id}{'-' if self.fewer else ''}{window}{floor}"

    @property
    def direction(self) -> str:
        """What the token puts first: ``class``, ``yes`` (a yes-or-no fact or a floor),
        ``more`` or ``fewer``."""
        if self.floor is not None:
            return "yes"
        if self.fewer:
            return "fewer"
        return self.criterion.direction


def token_label(token: Token) -> str:
    """The token's served label: the criterion's, its window written in, or the floor's
    ("Appeared in at least 3 of the last 6 matches")."""
    criterion = token.criterion
    if token.floor is None:
        return criterion.template.format(n=token.window)
    nouns = {one: (one if token.floor == 1 else many).replace("_", " ")
             for one, many in _NOUNS.items()}
    return criterion.floor.format(k=token.floor, n=token.window, **nouns)


def direction_words(token: Token) -> str:
    """What the token puts first, in words ("Fewer first", "Older first")."""
    if token.floor is not None:
        return "Those who meet it first"
    words = _DIRECTION_OF.get(token.id, {})
    return words.get(token.direction, _DIRECTION[token.direction])


# --- Presets (REC 3.5) --------------------------------------------------------------------

def _tokens(*texts: str) -> tuple[Token, ...]:
    """A preset's tokens, written in the grammar (a withdrawn preset's are kept as written)."""
    found = []
    for text in texts:
        name, dash, window, floor = _TOKEN.fullmatch(text).groups()
        found.append(Token(name, bool(dash), int(window) if window else None,
                           int(floor) if floor else None))
    return tuple(found)


@dataclass(frozen=True)
class Preset:
    id: str
    label: str
    note: str
    lists: Mapping[str, tuple[Token, ...]] = field(repr=False)
    withdrawn: str | None = None


PRESET_RULE = ("Every preset puts listed position first in each position’s list, after one "
               "floor in Season use and Recent appearances: the players who have appeared, "
               "this season or in the last 6 matches, come first. Listed position reads every "
               "position a player’s Wikipedia article lists, in any order.")
ORDER_RULE = ("Each position’s list compares players on its first criterion and, where they "
              "are level, on the next, in the order you set. No criteria are added together.")
MISSING_RULE = ("A missing value comes after every known one, in either direction; it is never "
                "read as 0.")
TIE_KEY = ("Players level on every criterion share a level; within it the lower shirt number "
           "is shown first. The shirt number is a tie rule, not a criterion.")
MENU_ORDER = "Presets in menu order; criteria in catalogue order."


def _every(*texts: str) -> dict[str, tuple[Token, ...]]:
    return {family: _tokens(*texts) for family in FAMILIES}


def _split(back: Sequence[str], middle: Sequence[str], front: Sequence[str],
           wide: Sequence[str] | None = None) -> dict[str, tuple[Token, ...]]:
    """GK, CB and FB take ``back``, MF ``middle``, W ``wide`` (else ``front``), ST ``front``."""
    return {"GK": _tokens(*back), "CB": _tokens(*back), "FB": _tokens(*back),
            "MF": _tokens(*middle), "W": _tokens(*(wide or front)), "ST": _tokens(*front)}


_SEASON = ("pos", "apps", "last")

PRESETS: dict[str, Preset] = {preset.id: preset for preset in (
    Preset("season", "Season use",
           "Listed position, then appearances in all competitions, then the last 6 matches, "
           "for every position.",
           _every(*_SEASON)),
    Preset("recent", "Recent appearances",
           "After listed position, the last 6 matches and the last 6 matchday squads, then "
           "appearances in all competitions.",
           _every("pos", "last", "named", "apps")),
    Preset("goals", "Goals",
           "After listed position, goals before appearances for midfielders, wide players and "
           "strikers; the goalkeeper and the defence as in Season use: appearances in all "
           "competitions, then the last 6 matches.",
           _split(_SEASON, ("pos", "goals", "apps"), ("pos", "goals", "goals_last", "apps"))),
    Preset("experience", "Caps and league games",
           "International caps and senior league appearances come first, then appearances in "
           "all competitions.",
           _every("pos", "caps", "league_career", "apps"), withdrawn=WITHDRAWN_EXPERIENCE),
    Preset("rotation", "Rotation",
           "Players named in the last matchday squad first, then fewer appearances in the 14 "
           "days before kick-off, then appearances in all competitions.",
           _every("pos", "named_last", "load-", "apps")),
    Preset("competition", "This competition",
           "After listed position, appearances in this fixture’s competition; further forward, "
           "goals in it next.",
           _split(("pos", "apps_comp", "apps"), ("pos", "apps_comp", "goals_comp", "apps"),
                  ("pos", "apps_comp", "goals_comp", "apps"))),
    Preset("band", "Against this part of the table",
           "After listed position, appearances and goals against clubs in the opponent’s part "
           "of the table.",
           _split(("pos", "band_apps", "apps"), ("pos", "band_apps", "band_goals", "apps"),
                  ("pos", "band_goals", "band_apps", "apps"))),
)}
"""The presets in menu order (REC 3.5, with P-D12's label for Experience), as E-14's protocol
registered them (its frozen config holds each one, ``withdrawn`` included)."""

E14_WITHDRAWN: dict[str, str] = {
    "rotation": ("Rotation is withdrawn while a fault is looked for: its picks appeared no "
                 "more often than an XI drawn at random from the same positions."),
}
"""Presets E-14's consequence (2) withdrew at root step L4 (ADR-0038, ADR-0039): fixed in
advance, a preset whose picks appeared, on average, no more often than its paired random draw
in the arms with no one unavailable is withdrawn pending a defect investigation. Each line is
the pipeline's ``ABOUT_WITHDRAWN`` (a test holds them equal). Kept apart from ``PRESETS`` so
the registered presets, which the protocol's config freezes, stay as registered; the product
reads a preset's withdrawal through ``preset_withdrawn``. Its criteria stay in the catalogue,
so a reader may still order a list by them."""


PRODUCT_AMENDED: dict[str, Preset] = {preset.id: preset for preset in (
    Preset("season", "Season use",
           "Players who have appeared this season first, then listed position, then "
           "appearances in all competitions, then the last 6 matches, for every position.",
           _every("apps~1", *_SEASON)),
    Preset("recent", "Recent appearances",
           "Players who appeared in the last 6 matches first, then listed position, then the "
           "last 6 matches and the last 6 matchday squads.",
           _every("last~1", "pos", "last", "named")),
)}
"""The product's amendment to two registered presets (root step V3, D01; ADR-0038's Phase V
note, in the form of Rotation's withdrawal). On the real season Season use put a forward with no
appearance in 19 matches at left wing, because listed position led every list; these two now
lead with a floor ("at least 1 appearance this season", "appeared in at least 1 of the last
6"), then listed position. The registered presets stay as E-14's frozen config holds them
(``PRESETS``, read by the pipeline); the product offers ``offered(id)``, and About says that
E-14 checked the presets as registered. Each list keeps at most ``MAX_TOKENS``; Recent's last
tie-break (appearances in all competitions) gives way to the floor."""

AMENDED_LINE = ("Since that check, Season use and Recent appearances first put the players who "
                "have appeared (this season, or in the last 6 matches), then listed position, "
                "and listed position reads every position a player’s article lists, not only "
                "the first; the figures above are for the presets as registered.")
"""Printed after E-14's lines wherever they are (About, ``lines.agreement``). Phase W (D02)
added its middle clause: the product's ``PRODUCT_READING``."""


def offered(preset_id: str) -> Preset:
    """The preset as the product offers it: the registered one, or its amendment."""
    return PRODUCT_AMENDED.get(preset_id) or PRESETS[preset_id]


def preset_withdrawn(preset_id: str) -> str | None:
    """Why a preset is not offered (B14's gate, or E-14's consequence (2)), else ``None``."""
    preset = PRESETS[preset_id]
    return preset.withdrawn or E14_WITHDRAWN.get(preset_id)


DEFAULT_PRESET = "season"


# --- The grammar (PLAN 6.1) ---------------------------------------------------------------

@dataclass(frozen=True)
class Refusal:
    """A link the grammar cannot read: one plain sentence (the API answers 422 with it)."""

    sentence: str


@dataclass(frozen=True)
class Criteria:
    """A link's criteria in canonical form: the preset, every family's list in family order,
    and the canonical ``lists`` value (empty where every list is the preset's)."""

    preset: str
    lists: Mapping[str, tuple[Token, ...]]
    query: str


_MAX_QUERY = 600

BAD_SHAPE = "The criteria in this link could not be read."
UNKNOWN_FAMILY = "The criteria in this link name a group of positions this page does not have."
UNKNOWN_PRESET = "This link names a preset this page does not offer."
BAD_FLOOR = f"A floor is a whole number from 1 to {MAX_FLOOR}."
FLOOR_DIRECTION = "A floor reads “at least”, so it takes no direction."


def _refuse_token(criterion: Criterion, fewer: bool, window: str | None,
                  floor: str | None) -> str | None:
    label = f"“{criterion.label}”"
    if criterion.withdrawn:
        return criterion.withdrawn
    if fewer and not criterion.reversible:
        return f"{label} has one direction, so it cannot be reversed."
    if fewer and floor is not None:
        return FLOOR_DIRECTION
    if window is not None and not criterion.windows:
        return f"{label} takes no number of matches."
    if window is not None and int(window) not in criterion.windows:
        return f"{label} counts the last 3, 6 or 10 matches."
    if floor is not None and criterion.floor is None:
        return f"{label} takes no floor."
    if floor is not None and not 1 <= int(floor) <= MAX_FLOOR:
        return BAD_FLOOR
    if floor is not None and criterion.windows:
        n = int(window) if window is not None else DEFAULT_WINDOW
        if int(floor) > n:
            return f"A floor on the last {n} matches can be at most {n}."
    return None


def parse_token(text: str, family: str | None = None) -> Token | Refusal:
    """One token, or the sentence that refuses it. Case and surrounding spaces are read
    loosely (the canonical form is lower case); a token's input is never echoed back."""
    where = f" for {FAMILY_WORDS[family]}" if family else ""
    found = _TOKEN.fullmatch(text.strip().lower())
    if found is None:
        return Refusal(BAD_SHAPE)
    name, dash, window, floor = found.groups()
    criterion = CATALOGUE.get(name)
    if criterion is None:
        return Refusal(f"The criteria in this link name one this page does not offer{where}.")
    refused = _refuse_token(criterion, bool(dash), window, floor)
    if refused is not None:
        return Refusal(refused)
    return Token(name, bool(dash), int(window) if window is not None else None,
                 int(floor) if floor is not None else None)


def normalise(query: str | None, preset: str | None = None) -> Criteria | Refusal:
    """A link's ``lists`` (and ``preset``) in canonical form, or the sentence that refuses
    them. A family the link leaves out takes the preset's list; a family whose list equals the
    preset's is dropped from the canonical ``query``."""
    preset_id = (preset or DEFAULT_PRESET).strip().lower()
    chosen = PRESETS.get(preset_id)
    if chosen is None:
        return Refusal(UNKNOWN_PRESET)
    withdrawn = preset_withdrawn(preset_id)
    if withdrawn:
        return Refusal(withdrawn)
    text = (query or "").strip()
    if len(text) > _MAX_QUERY:
        return Refusal(BAD_SHAPE)
    given: dict[str, tuple[Token, ...]] = {}
    for part in text.split(";"):
        if not part.strip():
            continue
        name, colon, rest = part.partition(":")
        if not colon:
            return Refusal(BAD_SHAPE)
        family = name.strip().upper()
        if family not in FAMILIES:
            return Refusal(UNKNOWN_FAMILY)
        if family in given:
            return Refusal(f"The criteria in this link list {FAMILY_WORDS[family]} twice.")
        words = [word.strip() for word in rest.split(",")]
        if words == [""]:
            return Refusal(f"The criteria in this link give {FAMILY_WORDS[family]} no "
                           "criterion.")
        if any(not word for word in words):
            return Refusal(BAD_SHAPE)
        if len(words) > MAX_TOKENS:
            return Refusal(f"The criteria in this link give {FAMILY_WORDS[family]} more than "
                           f"{MAX_TOKENS}; each position takes at most {MAX_TOKENS}.")
        tokens: list[Token] = []
        for word in words:
            token = parse_token(word, family)
            if isinstance(token, Refusal):
                return token
            if any(t.key == token.key and t.floor == token.floor for t in tokens):
                return Refusal(f"The criteria in this link list “{token_label(token)}” twice "
                               f"for {FAMILY_WORDS[family]}.")
            tokens.append(token)
        given[family] = tuple(tokens)
    chosen = offered(preset_id)
    lists = {family: given.get(family, chosen.lists[family]) for family in FAMILIES}
    query_out = ";".join(f"{family}:{','.join(token.text for token in lists[family])}"
                         for family in FAMILIES if lists[family] != chosen.lists[family])
    return Criteria(preset_id, lists, query_out)
