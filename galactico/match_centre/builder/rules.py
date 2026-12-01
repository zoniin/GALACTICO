"""The reader's own formation rules (PLAN L5-A, REC 4.5, ADR-0038 4 and 7): the only route by
which an opponent fact chooses a formation, and it is the reader's.

A rule is a declared opponent fact, a comparison and a threshold the reader sets, mapping to a
formation on the menu. The server reads the fact for the fixture's opponent before the fixture's
day (R9), tries the reader's rules in the order he wrote them, and the first that applies names
the formation; where none applies (or its fact can't be read, or the shape it names has no XI)
the formation is the default rule's, most first choices, and the page says so. Every rule is
labelled HEURISTIC: its threshold is the reader's, and nobody has measured it. **None ships by
default**: no preset, menu or reply carries a rule the reader did not write (REC 4.1).

**The link (PLAN 6, L5-A).** ``rule=mine:<fact>.<op>.<value>.<shape>``; up to three clauses,
separated by commas, tried in the order written::

    rule   := "mine:" clause ("," clause){0,2}
    clause := fact "." op "." value "." shape
    fact   := one of FACTS' ids
    op     := "ge" (at least) | "le" (at most)
    value  := a whole number in the fact's bounds (FACTS[fact].least .. .most)
    shape  := a formation on the menu ("4-3-3")

For ``place`` the number is a place in the table: ``le`` is "in the first N places", ``ge`` is
"Nth or lower". A clause that holds for every opponent (``ge`` at the fact's least, ``le`` at
the five-match facts' 5) is refused: it is no condition. Two clauses with one condition are
refused. ``parse`` reads a rule loosely (case and spaces) and gives the canonical text
(``Rule.text``) or a ``criteria.Refusal`` with one plain sentence that never echoes the link.

A form without script may send the four fields ``rule_fact``, ``rule_op``, ``rule_value`` and
``rule_shape`` (``FIELDS``) with ``rule=mine`` or with a rule already written:
``routes.parse_query`` appends that clause (``append``) and the 308 writes the canonical link.

**The facts (``FACTS``, in menu order).** Each is read from the fixture's competition's results
before the fixture's day, by the same derivations as the opponent card (``derive.table``,
``derive.record``, ``derive.form``), so a rule's number is the card's:

- ``place`` and ``points``: the opponent's row in the table worked out from those results;
- ``scored`` and ``conceded``: its goals for and against in them;
- ``scored_venue`` and ``conceded_venue``: the same in its away matches where it plays away in
  this fixture, its home matches where it plays at home;
- ``wins5`` and ``defeats5``: its last five results before the day, in every competition read.

A fact that can't be read is missing, with its reason (R8): no result counted before the day,
none of the opponent's, a competition without a table, a neutral ground, fewer than five
results. A rule on a missing fact neither applies nor fails: "can't be read", and the next rule
is tried.

**Evidence (ADR-0001).** A pick whose link carries a rule of the reader's is HEURISTIC
(``EVIDENCE``), whether or not the rule applied: composition takes the weakest class.

Claim: a rule's verdict is its fact's value against the reader's threshold, both in the reply.
Non-claim: no rule here says a formation suits an opponent; the page's only rules about
opponents are the reader's, and the line says the threshold is his (``HEURISTIC_LINE``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from ..freshness import day_label
from ..season import crosswalk, derive
from ..season.competitions import BY_SLUG
from ..season.model import Match
from . import criteria as c
from .facts import Fixture
from .sentences import competition_words, fixture_label, listing, nth, role_words

__all__ = [
    "PREFIX", "MAX_CLAUSES", "EVIDENCE", "FIELDS", "OPS", "PLACE_OPS", "OpponentFact", "FACTS",
    "Clause", "Rule", "Reading", "Check", "Outcome", "parse", "clause_of", "append", "without",
    "read", "evaluate", "menu", "clause_words", "check_sentence", "blocked_words", "rule_label",
    "rule_sentence", "opponent_note", "formation_sentence", "unpicked_named", "ruled_tail",
    "ahead", "ahead_sentence", "reading_json", "LABEL", "LABELS",
    "HEURISTIC_LINE", "HEURISTIC_LINES", "heuristic_line", "FALLBACK_LINE", "ORDER_LINE",
    "REFUSALS", "LINES", "ordinal",
]

PREFIX = "mine:"
MAX_CLAUSES = 3
EVIDENCE = "HEURISTIC"
FIELDS: dict[str, str] = {"fact": "rule_fact", "op": "rule_op", "value": "rule_value",
                          "shape": "rule_shape"}
"""The four fields a form without script sends one clause in (``append``)."""

OPS: dict[str, str] = {"ge": "at least", "le": "at most"}
"""The comparisons, in menu order."""
PLACE_OPS: dict[str, str] = {"le": "within the first", "ge": "at or below"}
"""The comparisons as a place reads them: "within the first 6 places", "at or below 10th"."""

LABEL = "Your rule"
LABELS = "Your rules"
HEURISTIC_LINE = ("Heuristic: you wrote this rule and set its threshold. No free source "
                  "records how any formation has done against any opponent, so nothing here "
                  "measures it.")
HEURISTIC_LINES = ("Heuristic: you wrote these rules and set their thresholds. No free source "
                   "records how any formation has done against any opponent, so nothing here "
                   "measures them.")
"""``HEURISTIC_LINE`` where several rules are in force (C20)."""


def heuristic_line(rules: int) -> str:
    """The heuristic line, plural with several rules (C20)."""
    return HEURISTIC_LINES if rules > 1 else HEURISTIC_LINE


FALLBACK_LINE = ("Where none of your rules applies, or its fact can’t be read, the formation "
                 "is the one with the most positions given the first player on their list.")
ORDER_LINE = "Your rules are tried in the order you wrote them; the first that applies picks."

REFUSALS: dict[str, str] = {
    "shape": ("A rule of your own is an opponent fact, at least or at most, a whole number and "
              "a formation."),
    "fact": "This link’s rule names an opponent fact this page doesn’t have.",
    "value": "This link’s rule names a number that fact can’t take.",
    "formation": "This link’s rule names a formation the board doesn’t have.",
    "many": "A link holds at most three rules of your own.",
    "twice": "Two rules in this link have the same condition.",
    "always": ("This link’s rule holds against every opponent, so it is no condition; choose "
               "the formation instead."),
    "empty": "A rule of your own needs an opponent fact, a number and a formation.",
}
"""Each 422's one plain sentence; none echoes the link's own text."""


@dataclass(frozen=True)
class OpponentFact:
    """One opponent fact a rule may compare (REC 4.5: table place, goals scored or conceded,
    at home or away, last five)."""

    id: str
    label: str           # the editor's label
    phrase: str          # the label as it reads after "If Norte’s": "goals conceded"
    definition: str
    unit: str            # what the number counts, in the plural ("goals", "places")
    least: int
    most: int
    kind: str            # "place", "count" or "five"


FACTS: dict[str, OpponentFact] = {f.id: f for f in (
    OpponentFact("place", "Place in the table", "place in the table",
                 "The opponent’s place in the competition’s table worked out from results "
                 "before the fixture’s day: points, then goal difference, then goals scored; "
                 "clubs level on all three share a place.", "places", 1, 40, "place"),
    OpponentFact("points", "Points in the table", "points in the table",
                 "The opponent’s points in that table: 3 for a win, 1 for a draw.",
                 "points", 0, 150, "count"),
    OpponentFact("scored", "Goals scored", "goals scored",
                 "The opponent’s goals in the competition’s matches before the fixture’s day.",
                 "goals", 0, 150, "count"),
    OpponentFact("conceded", "Goals conceded", "goals conceded",
                 "The goals against the opponent in the competition’s matches before the "
                 "fixture’s day.", "goals", 0, 150, "count"),
    OpponentFact("scored_venue", "Goals scored home or away, as in this match",
                 "goals scored home or away, as in this match",
                 "The opponent’s goals in the competition before the fixture’s day, in its away "
                 "matches where it plays away in this fixture, in its home matches where it "
                 "plays at home.", "goals", 0, 150, "count"),
    OpponentFact("conceded_venue", "Goals conceded home or away, as in this match",
                 "goals conceded home or away, as in this match",
                 "The goals against the opponent in the competition before the fixture’s day, "
                 "in its away matches where it plays away in this fixture, in its home matches "
                 "where it plays at home.", "goals", 0, 150, "count"),
    OpponentFact("wins5", "Wins in its last five matches", "wins in their last five matches",
                 "How many of the opponent’s last five results before the fixture’s day, in "
                 "every competition this site reads, it won.", "wins", 0, 5, "five"),
    OpponentFact("defeats5", "Defeats in its last five matches",
                 "defeats in their last five matches",
                 "How many of the opponent’s last five results before the fixture’s day, in "
                 "every competition this site reads, it lost.", "defeats", 0, 5, "five"),
)}
"""The facts a rule may compare, in menu order."""

_STAGES = frozenset({"REGULAR_SEASON", "LEAGUE_STAGE"})
"""The stages a table is worked out from: the opponent card's rule (``opponent._rows``)."""
_CLAUSE = re.compile(r"([a-z0-9_]+)\.([a-z]+)\.(\d{1,3})\.(\d(?:-\d){2,3})")


# ------------------------------------------------------------------ the grammar


@dataclass(frozen=True)
class Clause:
    fact: str
    op: str
    value: int
    shape: str

    @property
    def text(self) -> str:
        return f"{self.fact}.{self.op}.{self.value}.{self.shape}"

    @property
    def condition(self) -> tuple[str, str, int]:
        return (self.fact, self.op, self.value)


@dataclass(frozen=True)
class Rule:
    """The reader's rules in the order he wrote them."""

    clauses: tuple[Clause, ...]

    @property
    def text(self) -> str:
        """The canonical link value: ``mine:`` and the clauses, comma-separated."""
        return PREFIX + ",".join(clause.text for clause in self.clauses)


def clause_of(fact: str, op: str, value: str | int, shape: str, *,
              shapes: Sequence[str]) -> Clause | c.Refusal:
    """One clause from its four parts, checked (``Refusal`` with its sentence)."""
    fact = str(fact).strip().lower()
    op = str(op).strip().lower()
    shape = str(shape).strip()
    text = str(value).strip()
    if not fact or not op or not text or not shape:
        return c.Refusal(REFUSALS["empty"])
    if fact not in FACTS:
        return c.Refusal(REFUSALS["fact"])
    if op not in OPS:
        return c.Refusal(REFUSALS["shape"])
    if not re.fullmatch(r"\d{1,3}", text):
        return c.Refusal(REFUSALS["value"])
    number = int(text)
    item = FACTS[fact]
    if not item.least <= number <= item.most:
        return c.Refusal(REFUSALS["value"])
    if (op == "ge" and number == item.least) or (
            op == "le" and item.kind == "five" and number == item.most):
        return c.Refusal(REFUSALS["always"])
    if shape not in shapes:
        return c.Refusal(REFUSALS["formation"])
    return Clause(fact, op, number, shape)


def _checked(clauses: Sequence[Clause]) -> Rule | c.Refusal:
    if not clauses:
        return c.Refusal(REFUSALS["empty"])
    if len(clauses) > MAX_CLAUSES:
        return c.Refusal(REFUSALS["many"])
    conditions = [clause.condition for clause in clauses]
    if len(set(conditions)) != len(conditions):
        return c.Refusal(REFUSALS["twice"])
    return Rule(tuple(clauses))


def parse(text: str, *, shapes: Sequence[str]) -> Rule | c.Refusal:
    """The rule a link's ``rule`` value writes (``mine:...``), or a ``Refusal``."""
    body = (text or "").strip().lower()
    if not body.startswith(PREFIX):
        return c.Refusal(REFUSALS["shape"])
    clauses: list[Clause] = []
    for part in body[len(PREFIX):].split(","):
        part = part.strip()
        if not part:
            continue
        found = _CLAUSE.fullmatch(part)
        if found is None:
            return c.Refusal(REFUSALS["fact"] if part.split(".")[0] not in FACTS
                             else REFUSALS["shape"])
        clause = clause_of(found[1], found[2], found[3], found[4], shapes=shapes)
        if isinstance(clause, c.Refusal):
            return clause
        clauses.append(clause)
        if len(clauses) > MAX_CLAUSES:
            return c.Refusal(REFUSALS["many"])
    return _checked(clauses)


def append(rule: Rule | None, clause: Clause) -> Rule | c.Refusal:
    """The rule with one more clause at its end (a form's four fields)."""
    return _checked([*(rule.clauses if rule else ()), clause])


def without(rule: Rule, index: int) -> Rule | None:
    """The rule with its ``index``-th clause taken out; ``None`` where none is left (the
    default rule then decides: the link's ``rule`` is dropped)."""
    left = tuple(clause for n, clause in enumerate(rule.clauses) if n != index)
    return Rule(left) if left else None


# ------------------------------------------------------------------ reading the facts


@dataclass(frozen=True)
class Reading:
    """One opponent fact as of the fixture's day: its value, what it counts over, the
    sentence that states it, or why it is missing (``value`` ``None``, R8)."""

    fact: str
    value: int | None
    played: int | None      # the matches it counts over (the table's for place and points)
    clubs: int | None       # the table's clubs, for place
    shared: bool | None     # a shared place, for place
    text: str | None        # "Norte have conceded 11 goals in 6 away matches in La Liga"
    why: str | None


def ordinal(n: int) -> str:
    """"1st", "2nd", "3rd", "11th", "22nd"."""
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _rows(matches: Sequence[Match], slug: str) -> list[Match]:
    return [m for m in matches if m.competition == slug and (m.stage is None
                                                            or m.stage in _STAGES)]


def read(fixture: Fixture, *, league: Sequence[Match], europe: Sequence[Match],
         today: date) -> dict[str, Reading]:
    """Every fact of ``FACTS`` for the fixture's opponent, from the results before the
    fixture's day (R9), in menu order."""
    club = fixture.opponent.short
    team = fixture.opponent
    slug = fixture.competition
    day = fixture.day
    when = day_label(day, today)
    where = competition_words(BY_SLUG[slug].name)
    found: dict[str, Reading] = {}

    def missing(fact: str, why: str) -> None:
        found[fact] = Reading(fact, None, None, None, None, None, why)

    source = league if slug == "la-liga" else europe if slug == "champions-league" else []
    counted = _rows(source, slug)
    row = None
    clubs = 0
    table_why = None
    if not counted:
        table_why = (f"This site works out no table for {where}, so {club}’s place, points "
                     "and goals in it aren’t read." if slug not in ("la-liga",
                                                                   "champions-league")
                     else f"No {BY_SLUG[slug].name} result is counted before {when} yet.")
    else:
        worked = derive.table(counted, view="all", before=day, competition=slug)
        clubs = len(worked.rows)
        row = next((r for r in worked.rows if crosswalk.same_club(r.team, team)), None)
        if not any(r.played for r in worked.rows):
            table_why = f"No {BY_SLUG[slug].name} result is counted before {when} yet."
            row = None
        elif row is None or row.played == 0:
            table_why = f"{club} have no {BY_SLUG[slug].name} result before {when} yet."
            row = None
    if row is None:
        for fact in ("place", "points", "scored", "conceded"):
            missing(fact, table_why or "")
    else:
        played = _count(row.played, "match", "matches")
        place = f"{'joint ' if row.shared else ''}{ordinal(row.position)}"
        found["place"] = Reading("place", row.position, row.played, clubs, row.shared,
                                 f"{club} are {place} in {where}", None)
        found["points"] = Reading("points", row.points, row.played, None, None,
                                  f"{club} have {_count(row.points, 'point')} from {played} "
                                  f"in {where}", None)
        found["scored"] = Reading("scored", row.goals_for, row.played, None, None,
                                  f"{club} have scored {_count(row.goals_for, 'goal')} in "
                                  f"{played} in {where}", None)
        found["conceded"] = Reading("conceded", row.goals_against, row.played, None, None,
                                    f"{club} have conceded {_count(row.goals_against, 'goal')} "
                                    f"in {played} in {where}", None)
    their = {"home": "away", "away": "home"}.get(fixture.venue)
    for fact, side in (("scored_venue", "for"), ("conceded_venue", "against")):
        if their is None:
            missing(fact, (f"This fixture is at a neutral ground, so neither {club}’s home "
                           "record nor their away record matches it."))
            continue
        if not counted:
            missing(fact, table_why or "")
            continue
        record = derive.record(team, counted, split=their, competition=slug, before=day)
        if record.played == 0:
            missing(fact, f"{club} have no {their} match in {where} before {when} yet.")
            continue
        value = record.goals_for if side == "for" else record.goals_against
        verb = "scored" if side == "for" else "conceded"
        found[fact] = Reading(fact, value, record.played, None, None,
                              f"{club} have {verb} {_count(value, 'goal')} in "
                              f"{_count(record.played, f'{their} match', f'{their} matches')} "
                              f"in {where}", None)
    form = derive.form(team, list(league) + list(europe), day, 5)
    for fact, letter, verb in (("wins5", "W", "won"), ("defeats5", "L", "lost")):
        if form.count < 5:
            # The results found are the reading's ``played``: its sentence names them (R8).
            found[fact] = Reading(fact, None, form.count, None, None, None,
                                  f"Only {_count(form.count, 'result')} of {club}’s "
                                  f"{'is' if form.count == 1 else 'are'} in the sources before "
                                  f"{when}, not five.")
            continue
        value = sum(1 for outcome in form.outcomes if outcome == letter)
        found[fact] = Reading(fact, value, form.count, None, None,
                              f"{club} have {verb} {value} of their last 5 matches", None)
    return {fact: found[fact] for fact in FACTS}


# ------------------------------------------------------------------ evaluating


@dataclass(frozen=True)
class Check:
    """One clause tried: ``applies`` ``True``, ``False``, or ``None`` where its fact can't be
    read; ``tried`` ``False`` for a clause after the one that applied."""

    clause: Clause
    reading: Reading
    applies: bool | None
    tried: bool


@dataclass(frozen=True)
class Outcome:
    """The rule tried for one fixture: each clause's check in written order, and the index of
    the one that applies (``None`` where none does)."""

    rule: Rule
    checks: tuple[Check, ...]
    applied: int | None

    @property
    def shape(self) -> str | None:
        return None if self.applied is None else self.rule.clauses[self.applied].shape


def _holds(clause: Clause, value: int) -> bool:
    return value >= clause.value if clause.op == "ge" else value <= clause.value


def evaluate(rule: Rule, readings: Mapping[str, Reading]) -> Outcome:
    """Each clause in the order written, until one applies (R10: the server's verdict)."""
    checks = []
    applied = None
    for n, clause in enumerate(rule.clauses):
        reading = readings[clause.fact]
        if applied is not None:
            checks.append(Check(clause, reading, None, False))
            continue
        result = None if reading.value is None else _holds(clause, reading.value)
        checks.append(Check(clause, reading, result, True))
        if result:
            applied = n
    return Outcome(rule, tuple(checks), applied)


# ------------------------------------------------------------------ the words


def clause_words(clause: Clause) -> str:
    """A clause in words, about any opponent: "Where the opponent has conceded at least 10
    goals home or away, as in this match: 4-3-3"."""
    v = clause.value
    least = OPS[clause.op]
    if clause.fact == "place":
        where = ("is first in the table" if clause.op == "le" and v == 1 else
                 f"is in the first {v} places of the table" if clause.op == "le" else
                 f"is {ordinal(v)} or lower in the table")
    elif clause.fact == "points":
        where = f"has {least} {_count(v, 'point')} in the table"
    elif clause.fact in ("scored", "conceded"):
        where = f"has {clause.fact} {least} {_count(v, 'goal')} in the competition"
    elif clause.fact in ("scored_venue", "conceded_venue"):
        verb = clause.fact.partition("_")[0]
        where = f"has {verb} {least} {_count(v, 'goal')} home or away, as in this match"
    else:
        verb = "won" if clause.fact == "wins5" else "lost"
        where = f"has {verb} {least} {v} of its last 5 matches"
    return f"Where the opponent {where}: {clause.shape}"


def _condition(clause: Clause, holds: bool) -> str:
    """The comparison as a sentence states it, against the reading."""
    v = clause.value
    if clause.fact == "place":
        if clause.op == "le":
            if v == 1:
                return ("first, as your rule names" if holds
                        else "not first, which your rule names")
            return (f"within the first {v} places your rule names" if holds
                    else f"outside the first {v} places your rule names")
        return (f"{ordinal(v)} or lower, as your rule names" if holds
                else f"above the {ordinal(v)} place your rule names")
    if clause.op == "ge":
        return (f"at least the {v} your rule names" if holds
                else f"fewer than the {v} your rule names")
    return (f"at most the {v} your rule names" if holds
            else f"more than the {v} your rule names")


def _whose(index: int, several: bool) -> str:
    return f"Your {nth(index + 1)} rule" if several else "Your rule"


def check_sentence(check: Check, index: int, *, several: bool,
                   blocked: str | None = None) -> str:
    """One clause's sentence (REC 4.5): "Your rule applies: Norte have conceded 11 goals in 6
    away matches in La Liga, at least the 10 your rule names, so it picks 4-3-3." ``blocked``
    is why the shape it names can't be taken (no XI, a locked position it lacks)."""
    who = _whose(index, several)
    if not check.tried:
        return f"{who} isn’t tried: an earlier one applies."
    clause = check.clause
    if check.applies is None:
        why = check.reading.why or ""
        if why.startswith(("This ", "No ", "Only ")):
            why = why[0].lower() + why[1:]      # a fixed word, never a club's name
        return f"{who} can’t be read: {why}" if why else f"{who} can’t be read."
    condition = _condition(clause, check.applies)
    if not check.applies:
        return f"{who} doesn’t apply: {check.reading.text}, {condition}."
    if blocked is not None:
        return (f"{who} applies: {check.reading.text}, {condition}, so it names "
                f"{clause.shape}; {blocked}")
    return f"{who} applies: {check.reading.text}, {condition}, so it picks {clause.shape}."


def blocked_words(shape: str, *, absent: Sequence[str] = ()) -> str:
    """Why the shape a rule names can't be taken."""
    if absent:
        words = listing([role_words(role) for role in absent])
        return f"{shape} has no {words}, where you locked a player."
    return f"{shape} has no XI with what you declared."


def formation_sentence(outcome: Outcome, *, picked: bool, blocked: str | None,
                       fallback: str | None) -> str:
    """The formation line under the reader's rules: each clause tried, in order, then, where
    none picked, the default rule's line after "Without it," ("Without them," for several).
    ``picked`` where the shape the applying clause names is the pick; ``fallback`` the default
    rule's own sentence."""
    several = len(outcome.rule.clauses) > 1
    parts = [check_sentence(check, n, several=several,
                            blocked=blocked if n == outcome.applied else None)
             for n, check in enumerate(outcome.checks) if check.tried]
    if not picked and fallback:
        if fallback[:1].isdigit():          # the default rule's line opens with its shape
            lead = "Without them, " if several else "Without it, "
            parts.append(lead + fallback)
        else:
            parts.append(fallback)
    return " ".join(parts)


def unpicked_named(shape: str) -> str:
    """Where no formation on the menu has an XI and the reader's rule names one, the board
    shows that one's conflict."""
    return (f"No formation on the menu has an XI with what you declared, so the board shows "
            f"the {shape} your rule names.")


def ruled_tail(picked: str, value: int | None, slots: int,
               others: Sequence[tuple[str, int | None]]) -> str:
    """After "so it picks 4-3-3.": what the default rule's figure is for the shape the rule
    picked, beside the others' ("Its XI gives 9 of the 11 positions the first player on their
    list (4-2-3-1: 10, 4-4-2: 8, 3-5-2: 6).")."""
    shown = ("—" if value is None else f"all {slots}" if value == slots
             else f"{value} of the {slots}")
    rest = ", ".join(f"{shape}: {'—' if n is None else n}" for shape, n in others)
    return (f"Its XI gives {shown} positions the first player on their list"
            + (f" ({rest})." if rest else "."))


def rule_label(rule: Rule) -> str:
    """The rule menu's label, and the board's status chip."""
    return LABELS if len(rule.clauses) > 1 else LABEL


def rule_sentence(rule: Rule) -> str:
    """The reader's rule, stated, about any opponent."""
    words = [clause_words(clause) for clause in rule.clauses]
    clauses = "; ".join([words[0], *(w[0].lower() + w[1:] for w in words[1:])])
    order = f" {ORDER_LINE}" if len(rule.clauses) > 1 else ""
    return (f"Formation rule: yours, a heuristic. {clauses}.{order} Otherwise, the shape with "
            "the most positions given the first player on their list.")


def opponent_note(opponent: str, *, applied: bool = True) -> str:
    """REC 4.1's line where the reader wrote a rule: only his rule connects the opponent's
    record to a formation, and where it doesn't apply, nothing does."""
    if not applied:
        return (f"Only your rule could connect {opponent}’s record to a formation, and here "
                "it doesn’t: no free source records the formations either club has used this "
                "season, or how any has done.")
    return (f"Only your rule connects {opponent}’s record to a formation: no free source "
            "records the formations either club has used this season, or how any has done.")


def ahead_sentence(outcome: Outcome, label: str, blocked: str | None = None) -> str:
    """The rule against one coming fixture, in one line, after the fixture's label: "Sat 28
    Nov · Norte (H) · La Liga: your rule names 4-3-3."; "…: your second rule names 4-3-3.";
    "…: none of your rules applies."; "…: your rule can’t be read." (its fact is missing).
    ``blocked`` is why the shape it names can't be taken there ("…, but 3-5-2 has no left
    wing, where you locked a player.")."""
    several = len(outcome.rule.clauses) > 1
    if outcome.applied is not None:
        who = f"your {nth(outcome.applied + 1)} rule" if several else "your rule"
        if blocked:
            return f"{label}: {who} names {outcome.shape}, but {blocked}"
        return f"{label}: {who} names {outcome.shape}."
    if all(check.applies is None for check in outcome.checks):
        who = "none of your rules can be read" if several else "your rule can’t be read"
        return f"{label}: {who}."
    who = "none of your rules applies" if several else "your rule doesn’t apply"
    return f"{label}: {who}."


def ahead(rule: Rule, fixtures: Sequence[Fixture], *, league: Sequence[Match],
          europe: Sequence[Match], today: date, blocked: Mapping[str, str] | None = None,
          here: tuple[str | None, str] | None = None) -> list[dict]:
    """The rule tried against each fixture given (the page passes Madrid's next ones), each
    from the facts before its own day (R9): the shape it names (``None`` where none applies),
    which clause applied, and its line. Nothing is picked here, so a shape is said to be out of
    reach only where that is known without a pick: ``blocked`` maps a shape to why no fixture
    can take it (it lacks a locked position), ``here`` is (the pick's own fixture, why its
    shape can't be taken there)."""
    found = []
    for fixture in fixtures:
        outcome = evaluate(rule, read(fixture, league=league, europe=europe, today=today))
        out = None
        if outcome.shape is not None:
            out = (blocked or {}).get(outcome.shape)
            if out is None and here is not None and here[0] == fixture.key:
                out = here[1]
        label = fixture_label(fixture.day, today, fixture.opponent.short, fixture.venue,
                              BY_SLUG[fixture.competition].name, fixture.hypothetical)
        # Why it can't be read, only where no rule of his applies (one line, the first).
        unread = [check.reading.why for check in outcome.checks
                  if outcome.applied is None and check.applies is None and check.reading.why]
        found.append({"fixture": fixture.key, "opponent": fixture.opponent.short,
                      "venue": fixture.venue, "day": fixture.day.isoformat(),
                      "label": label, "shape": outcome.shape, "applied": outcome.applied,
                      "blocked": out, "sentence": ahead_sentence(outcome, label, out),
                      "why": unread[0] if unread else None})
    return found


def reading_json(reading: Reading) -> dict:
    """A reading as a reply holds it: the fact, its label, its value and what it counts over,
    the sentence that states it, or why it is missing."""
    return {"fact": reading.fact, "label": FACTS[reading.fact].label, "value": reading.value,
            "played": reading.played, "clubs": reading.clubs, "shared": reading.shared,
            "text": (reading.text + ".") if reading.text else None, "why": reading.why}


def menu(shapes: Sequence[str]) -> dict:
    """``/options``' ``mine``: what a rule may say (the editor's menus), and its lines. It
    holds no rule: none ships by default."""
    facts = []
    for item in FACTS.values():
        if item.kind == "place":
            ops = [{"id": "le", "label": PLACE_OPS["le"]}, {"id": "ge", "label": PLACE_OPS["ge"]}]
        else:
            ops = [{"id": op, "label": words} for op, words in OPS.items()]
        facts.append({"id": item.id, "label": item.label, "phrase": item.phrase,
                      "definition": item.definition, "unit": item.unit, "least": item.least,
                      "most": item.most, "ops": ops})
    return {"prefix": PREFIX, "max": MAX_CLAUSES, "facts": facts,
            "ops": [{"id": op, "label": words} for op, words in OPS.items()],
            "shapes": list(shapes), "fields": dict(FIELDS), "evidence": EVIDENCE,
            "label": LABEL, "line": HEURISTIC_LINE, "fallback": FALLBACK_LINE,
            "order": ORDER_LINE}


LINES: tuple[str, ...] = (LABEL, LABELS, HEURISTIC_LINE, HEURISTIC_LINES, FALLBACK_LINE, ORDER_LINE,
                          *REFUSALS.values(), *(f.label for f in FACTS.values()),
                          *(f.definition for f in FACTS.values()),
                          *(f.phrase for f in FACTS.values()), *OPS.values(),
                          *PLACE_OPS.values())
"""Every fixed sentence here, for the copy guard's test."""
