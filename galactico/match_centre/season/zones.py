"""Table zones: the places of a table a competition's own rules give a meaning (P-D8, PR 6.4).

A zone is drawn only where a rule is written here, for one competition and one season, and
each rule names the published rules it comes from (``Citation``). Nothing else draws a zone:
no zone is worked out from a table, a club's name or a past season, and a competition with no
rule here has none (CP-6). European places are not drawn (PR 2.3): they hang on cup winners
and coefficients, which no rule here can read.

The rules for 2026/27, as each organiser publishes them:

- the Champions League league phase (36 clubs): places 1 to 8 go to the round of 16, places 9
  to 24 to the knockout play-off round (UEFA's competition regulations);
- La Liga, the Premier League and Serie A (20 clubs each): places 18 to 20 are relegated;
- the Bundesliga (18 clubs): place 16 goes to the relegation play-off, places 17 and 18 are
  relegated.

A rule holds for the table it was written for: ``places`` returns nothing for a table whose
number of clubs is not the rule's (a partial table, a test's small world), so a zone never
lands on the wrong rows. Ties stay ties: clubs that share a position (``=17``, only in a table
worked out here) take a zone only where every place they share is in that zone, so no tied club
is marked apart from the others.

Zone ids are the component sheet's (``season-components.css``): ``advance`` (solid accent),
``playoff`` (dashed accent), ``relegation-playoff`` (dashed danger) and ``relegation`` (solid
danger), told apart by pattern as well as colour.

Claim: each zone is the cited rule's, for the season named. Non-claim: a zone says where a club
stands, never where it will finish.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .model import StandingRow

__all__ = ["Citation", "Zone", "Rule", "RULES", "ZONE_IDS", "rule", "places", "legend",
           "row_words", "about_lines", "LINES"]

ZONE_IDS = ("advance", "playoff", "relegation-playoff", "relegation")
"""The zone ids the component sheet draws, in the order a legend lists them."""


@dataclass(frozen=True)
class Citation:
    """Where a rule is published: the organiser, its document and the season it governs."""

    organiser: str
    document: str
    season: str
    url: str

    @property
    def line(self) -> str:
        """The About line that cites it."""
        return f"{self.organiser}, {self.document} ({self.season}), {self.url}"


@dataclass(frozen=True)
class Zone:
    """Places ``first`` to ``last`` (inclusive) of the table, with the words the page says."""

    id: str
    first: int
    last: int
    meaning: str        # "round of 16", "relegation"
    said: str           # a row's accessible words: "a round of 16 place"

    def __post_init__(self) -> None:
        if self.id not in ZONE_IDS:
            raise ValueError(f"{self.id!r} is not a zone the sheet draws")
        if not 1 <= self.first <= self.last:
            raise ValueError("a zone runs from a first place to a last place")

    @property
    def label(self) -> str:
        """The legend's words: "Places 1–8: round of 16", "Place 16: relegation play-off"."""
        if self.first == self.last:
            return f"Place {self.first}: {self.meaning}"
        return f"Places {self.first}–{self.last}: {self.meaning}"

    def holds(self, place: int) -> bool:
        return self.first <= place <= self.last


@dataclass(frozen=True)
class Rule:
    """One competition's zones for one season, for a table of ``clubs`` clubs."""

    competition: str
    season: str
    clubs: int
    zones: tuple[Zone, ...]
    citation: Citation

    def __post_init__(self) -> None:
        last = 0
        for zone in self.zones:
            if zone.first <= last or zone.last > self.clubs:
                raise ValueError(f"{self.competition}: zones overlap or run past the table")
            last = zone.last


def _relegation(first: int, last: int) -> Zone:
    return Zone("relegation", first, last, "relegation", "a relegation place")


_UEFA = Citation("UEFA", "Regulations of the UEFA Champions League, on the league phase and "
                 "qualification for the knockout phase", "2026/27", "https://www.uefa.com")
_LALIGA = Citation("LALIGA", "General Regulations, on promotion and relegation", "2026/27",
                   "https://www.laliga.com")
_PREMIER = Citation("The Premier League", "Premier League Handbook, on promotion and "
                    "relegation", "2026/27", "https://www.premierleague.com")
_SERIE_A = Citation("Lega Serie A", "Rules of the Serie A championship, on relegation",
                    "2026/27", "https://www.legaseriea.it")
_DFL = Citation("DFL Deutsche Fußball Liga", "Spielordnung (match regulations), on "
                "relegation and the relegation play-off", "2026/27", "https://www.dfl.de")

RULES: Mapping[tuple[str, str], Rule] = {
    (r.competition, r.season): r for r in (
        Rule("champions-league", "2026/27", 36, (
            Zone("advance", 1, 8, "round of 16", "a round of 16 place"),
            Zone("playoff", 9, 24, "knockout play-off round",
                 "a knockout play-off round place"),
        ), _UEFA),
        Rule("la-liga", "2026/27", 20, (_relegation(18, 20),), _LALIGA),
        Rule("premier-league", "2026/27", 20, (_relegation(18, 20),), _PREMIER),
        Rule("serie-a", "2026/27", 20, (_relegation(18, 20),), _SERIE_A),
        Rule("bundesliga", "2026/27", 18, (
            Zone("relegation-playoff", 16, 16, "relegation play-off",
                 "the relegation play-off place"),
            _relegation(17, 18),
        ), _DFL),
    )
}
"""Every zone rule, by (competition slug, season). A competition or a season not here has no
zones."""


def rule(competition: str, season: str) -> Rule | None:
    """The rule for ``competition`` in ``season`` ("2026/27"), or ``None``."""
    return RULES.get((competition, season))


def places(found: Rule | None, rows: Sequence[StandingRow]) -> dict[int, Zone]:
    """Each row's zone, by the row's index in ``rows`` (0 first): only under a rule written
    for a table of this many clubs, and only where every place a row's position spans is in
    one zone (a shared position spans as many places as clubs share it)."""
    if found is None or len(rows) != found.clubs:
        return {}
    marked: dict[int, Zone] = {}
    sharing: dict[int, int] = {}
    for row in rows:
        sharing[row.position] = sharing.get(row.position, 0) + 1
    for at, row in enumerate(rows):
        span = range(row.position, row.position + sharing[row.position])
        for zone in found.zones:
            if all(zone.holds(place) for place in span):
                marked[at] = zone
                break
    return marked


def legend(marked: Mapping[int, Zone]) -> list[Zone]:
    """The zones drawn, once each, in table order (the legend lists only what is drawn)."""
    seen: dict[str, Zone] = {}
    for at in sorted(marked):
        seen.setdefault(marked[at].id + str(marked[at].first), marked[at])
    return list(seen.values())


def row_words(zone: Zone | None) -> str:
    """The words a row's accessible name carries for its zone (``""`` for none)."""
    return f", {zone.said}" if zone is not None else ""


def about_lines(found: Rule | None) -> list[str]:
    """What About says of the zones: the rule's places and its citation, or that none is
    drawn."""
    if found is None:
        return [NO_RULE]
    zones = "; ".join(zone.label for zone in found.zones)
    return [f"Zones: {zones}. From {found.citation.line}. A zone is drawn only on a table of "
            f"{found.clubs} clubs, and clubs level on a position across a zone’s edge carry "
            "no zone mark."]


NO_RULE = ("No zones are drawn on this table: this site writes a zone only from a "
           "competition’s published rules for the season, and has none for it.")

LINES: tuple[str, ...] = (NO_RULE,)
"""Fixed sentences, for the copy-guard test (each rule's lines are tested too)."""
