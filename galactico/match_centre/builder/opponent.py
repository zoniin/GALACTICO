"""The opponent card (PLAN L2-A, REC 4.4): the facts the free sources hold about the club Real
Madrid meet, each as a server sentence, and nothing about what to do with them.

The card shows, for the fixture's competition and before its day (R9):

- the table line: the club's place, points, matches, goals for and against, in the table worked
  out from that competition's results before the day (``derive.table``; its order line says so);
- its home and away records (``derive.record``), the venue it has in this fixture first;
- its last five results (``derive.form``, every competition read), newest first;
- its most goals: football-data.org's scorers list for the competition, the club's players, with
  assists and penalties where listed (B2's list, held only);
- goals by quarter-hour where its goals are named with their minutes (OpenLigaDB, the Champions
  League); otherwise ``None`` with the reason (no free source names La Liga's minutes yet);
- its coach (football-data.org's squad list, held only);
- the meetings with Real Madrid before the day and the span they were looked for in
  (``Catalog.h2h``, held only: never the provider's aggregates);
- the freshness and the credits.

**Reads.** Within the request's cap of two football-data.org requests (PLAN 3.6), less what the
schedule read spent: the scorers list, then the squad list; the meetings and the goals only where
held. What is not held is left out with its line, and the reply takes the degraded lifetime.

Non-claim: nothing here connects the club's record to a formation or to a pick (REC 4.1); the
card states what the sources hold, in a declared order.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ... import site_nav
from ..feed import FeedError
from ..freshness import day_label
from ..openfootball import NoSeason
from ..season import crosswalk, derive
from ..season.budget import RequestBudget
from ..season.catalog import CREDIT_ORDER, SCORERS_ORDER, Catalog
from ..season.competitions import BY_SLUG
from ..season.football_data import Unknown
from ..season.keys import MADRID_KEY
from ..season.model import GoalEvent, Match, StandingRow, TeamRef
from .facts import Fixture
from .sentences import competition_words, count

__all__ = ["read_card", "card", "LINES", "NO_MINUTES", "NO_SCORERS", "NO_COACH", "NO_MEETINGS",
           "table_sentence", "record_sentence", "form_sentence", "scorers_sentence",
           "meetings_sentence"]

NO_SCORERS = "football-data.org’s scorers list for this competition isn’t read yet."
NO_COACH = "football-data.org’s squad list for this club isn’t read yet, so no coach is named."
NO_MEETINGS = "The earlier seasons the meetings are read from aren’t read yet."
SCORERS_LATER = ("football-data.org’s scorers list may already count a match on or after this "
                 "fixture’s day, so it isn’t shown.")
"""R9 (V1-A1-02): the club has a match of this competition on or after the fixture's day in
play or played, and the source's list is "now", so it is withheld."""
_STARTED = frozenset({"IN_PLAY", "PAUSED", "FINISHED", "AWARDED"})
NO_GOALS = "No goal is reported in these matches, so no quarter-hour count is drawn."
NO_TABLE = "No result of this competition is counted before the fixture’s day yet."
FORM_ORDER = "Newest first."
LINES = (NO_SCORERS, NO_COACH, NO_MEETINGS, NO_TABLE, NO_GOALS, FORM_ORDER, SCORERS_ORDER,
         derive.DERIVED_ORDER, SCORERS_LATER)
_FD = "football_data_org"
_STAGES = frozenset({"REGULAR_SEASON", "LEAGUE_STAGE"})


def NO_MINUTES(club: str, competition: str) -> str:  # noqa: N802 - a sentence, like a constant
    return (f"No free source this site reads says when {club}’s goals in "
            f"{competition_words(competition)} were scored.")


def _place(row: StandingRow) -> str:
    n = row.position
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{'joint ' if row.shared else ''}{n}{suffix}"


def table_sentence(club: str, row: StandingRow, competition: str) -> str:
    """"Norte are 3rd in La Liga with 4 points from 3 matches: 2 scored, 2 conceded." """
    return (f"{club} are {_place(row)} in {competition_words(competition)} with "
            f"{count(row.points, 'point')} from {count(row.played, 'match', 'matches')}: "
            f"{row.goals_for} scored, {row.goals_against} conceded.")


def record_sentence(split: str, record: derive.Record, competition: str) -> str:
    """"Away from home in La Liga: 0 wins, 3 draws and 3 defeats in 6 matches; 4 scored, 11
    conceded." """
    where = "At home" if split == "home" else "Away from home"
    if record.played == 0:
        return f"{where} in {competition_words(competition)}: no match yet."
    return (f"{where} in {competition_words(competition)}: {count(record.won, 'win')}, "
            f"{count(record.drawn, 'draw')} and {count(record.lost, 'defeat')} in "
            f"{count(record.played, 'match', 'matches')}; {record.goals_for} scored, "
            f"{record.goals_against} conceded.")


def form_sentence(club: str, form: derive.Form, day: date, today: date) -> str:
    """The form's caption: how many results were found, before which day (never padded)."""
    if not form.results:
        return f"No result of {club}’s in the sources before {day_label(day, today)}."
    letters = " ".join(form.outcomes)
    return (f"{club}’s last {count(form.count, 'result')} before {day_label(day, today)}, "
            f"oldest first: {letters}.")


def scorers_sentence(club: str, lines: Sequence, competition: str) -> str:
    """"Most Norte goals in La Liga: Ciro Brisa 3 (1 penalty, 1 assist), …" (three at most,
    in ``SCORERS_ORDER``)."""
    if not lines:
        return (f"No {club} player is on the source’s scorers list in "
                f"{competition_words(competition)}.")
    parts = []
    for line in lines[:3]:
        extra = []
        if line.penalties:
            extra.append(count(line.penalties, "penalty", "penalties"))
        if line.assists:
            extra.append(count(line.assists, "assist"))
        parts.append(f"{line.person.name} {line.goals}" + (f" ({', '.join(extra)})"
                                                            if extra else ""))
    return f"Most {club} goals in {competition_words(competition)}: {', '.join(parts)}."


def meetings_sentence(club: str, h2h: derive.H2H, day: date, today: date, *,
                      partial: bool = False) -> str:
    """The meetings' count; ``partial``: a season is not read yet, so the count is said as of
    the seasons read (V1-R-04)."""
    if not h2h.meetings:
        return h2h.empty or f"No meeting with {club} in the free sources."
    scope = " in the seasons read" if partial else ""
    return (f"Real Madrid and {club} before {day_label(day, today)}{scope}: "
            f"{count(h2h.meetings, 'meeting')}; Real Madrid won {h2h.wins}, drew {h2h.draws} "
            f"and lost {h2h.losses}.")


def _rows(matches: Sequence[Match], slug: str) -> list[Match]:
    return [m for m in matches if m.competition == slug and (m.stage is None
                                                            or m.stage in _STAGES)]


def _team_json(team: TeamRef) -> dict:
    return {"key": team.key, "name": team.name, "short": team.short, "plate": team.plate,
            "fd_id": team.fd_id}


def _match_json(match: Match, club: TeamRef) -> dict:
    side = "home" if crosswalk.same_club(club, match.home) else "away"
    other = match.away if side == "home" else match.home
    return {"key": match.key, "day": (derive.day_of(match) or date.min).isoformat(),
            "competition": match.competition, "venue": side,
            "against": _team_json(other),
            "result": {"home": match.result.home, "away": match.result.away}}


async def read_card(catalog: Catalog, reads, fixture: Fixture) -> tuple[dict, bool]:
    """The card's reads and its reply; ``True`` where something it needs was not held."""
    club = fixture.opponent
    slug = fixture.competition
    rows = reads.league if slug == "la-liga" else reads.europe if slug == (
        "champions-league") else []
    partial = False
    scorers = coach = h2h = None
    scorers_why = None
    h2h_unread: tuple[str, ...] = ()
    events: list[GoalEvent] = []
    used: set[str] = {p for v in reads.views for p in v.credits}
    left = max(0, 2 - getattr(reads, "spent", 0))
    # R9 (V1-A1-02): the scorers list counts "now"; where the club has a match of this
    # competition on or after the fixture's day in play or played, it is withheld.
    later = any(m.status in _STARTED and (d := derive.day_of(m)) is not None and d >= fixture.day
                and (crosswalk.same_club(club, m.home) or crosswalk.same_club(club, m.away))
                for m in rows)
    with RequestBudget(left) as budget:
        if later:
            scorers_why = SCORERS_LATER
        elif BY_SLUG[slug].fd_code is not None and not BY_SLUG[slug].madrid_only:
            try:
                view = await catalog.scorers(slug)
                if view.freshness.partial:
                    partial = True
                else:
                    scorers = [line for line in view.value
                               if crosswalk.same_club(line.team, club)]
                    used |= set(view.credits)
            except (Unknown, NoSeason, FeedError):
                partial = True
        try:
            view = await catalog.team(club.key, competition=slug)
            if not view.freshness.partial:
                coach = view.value.coach
                used |= set(view.credits) if coach else set()
        except (Unknown, NoSeason, FeedError):
            partial = True
        spare = max(0, min(1, left - budget.spent))
    # The view's unspent cold request (at most one) goes to one past season, as Match does
    # (V1-R-04); the seasons still not read are named and the count said as of the others.
    with RequestBudget(spare):
        try:
            view = await catalog.h2h(MADRID_KEY, club.key, fixture.day)
            if view.freshness.partial:
                partial = True
                h2h_unread = tuple(view.missing)
            h2h = view.value
            used |= set(view.credits)
        except (Unknown, NoSeason, FeedError):
            partial = True
    with RequestBudget(0):
        if slug == "champions-league":
            for match in rows:
                if match.status != "FINISHED" or not (
                        crosswalk.same_club(club, match.home)
                        or crosswalk.same_club(club, match.away)):
                    continue
                day = derive.day_of(match)
                if day is None or day >= fixture.day:
                    continue
                try:
                    view = await catalog.goals(match.key)
                except (Unknown, NoSeason, FeedError):
                    continue
                events += view.value
                used |= set(view.credits)
    return card(fixture, rows=rows, every=list(reads.league) + list(reads.europe),
                scorers=scorers, coach=coach, h2h=h2h, events=events, today=reads.today,
                credits=tuple(p for p in CREDIT_ORDER if p in used),
                views=reads.views, scorers_why=scorers_why, h2h_unread=h2h_unread), partial


def card(fixture: Fixture, *, rows: Sequence[Match], every: Sequence[Match], scorers,
         coach, h2h, events: Sequence[GoalEvent], today: date, credits: Sequence[str],
         views: Sequence = (), scorers_why: str | None = None,
         h2h_unread: Sequence[str] = ()) -> dict:
    """The card's reply (REC 9.3: ``table``, ``venue_record``, ``form``, ``scorers``,
    ``goals_by_quarter``, ``coach``, ``h2h``, ``sentences``, ``credits``)."""
    club = fixture.opponent
    slug = fixture.competition
    name = BY_SLUG[slug].name
    day = fixture.day
    sentences: list[str] = []
    counted = _rows(rows, slug)
    table = None
    if counted:
        worked = derive.table(counted, view="all", before=day, competition=slug)
        row = next((r for r in worked.rows if crosswalk.same_club(r.team, club)), None)
        if row is not None and any(r.played for r in worked.rows):
            sentence = table_sentence(club.short, row, name)
            sentences.append(sentence)
            table = {"position": row.position, "shared": row.shared, "played": row.played,
                     "won": row.won, "drawn": row.drawn, "lost": row.lost,
                     "goals_for": row.goals_for, "goals_against": row.goals_against,
                     "points": row.points, "before": day.isoformat(), "derived": True,
                     "order": worked.order, "sentence": sentence}
    if table is None:
        sentences.append(NO_TABLE)
    their = {"home": "away", "away": "home"}.get(fixture.venue, "home")
    splits = [their, "away" if their == "home" else "home"]
    records = []
    for split in splits:
        record = derive.record(club, counted, split=split, competition=slug, before=day)
        sentence = record_sentence(split, record, name)
        sentences.append(sentence)
        records.append({"split": split, "played": record.played, "won": record.won,
                        "drawn": record.drawn, "lost": record.lost,
                        "goals_for": record.goals_for, "goals_against": record.goals_against,
                        "matches": list(record.matches), "sentence": sentence})
    form = derive.form(club, list(every), day, 5)
    form_line = form_sentence(club.short, form, day, today)
    sentences.append(form_line)
    form_json = {"results": [{**_match_json(r.match, club), "outcome": r.outcome,
                              "goals_for": r.goals_for, "goals_against": r.goals_against}
                             for r in form.results],
                 "outcomes": list(form.outcomes), "count": form.count, "asked": form.asked,
                 "order": FORM_ORDER, "sentence": form_line}
    if scorers is None:
        scorers_json = {"lines": [], "sentence": None, "why": scorers_why or NO_SCORERS}
    else:
        line = scorers_sentence(club.short, scorers, name)
        sentences.append(line)
        scorers_json = {"lines": [{"player": {"key": s.person.key, "name": s.person.name},
                                   "goals": s.goals, "assists": s.assists,
                                   "penalties": s.penalties} for s in scorers[:3]],
                        "order": SCORERS_ORDER, "sentence": line, "why": None}
    quarter = None
    quarter_why = NO_MINUTES(club.short, name)
    if slug == "champions-league" and events:
        goals, coverage = derive.team_goals(club, counted, events, before=day, competition=slug)
        periods = derive.goal_periods(goals, coverage)
        if periods.periods is not None:
            quarter = {"periods": [{"label": p.label, "goals_for": p.goals_for,
                                    "goals_against": p.goals_against} for p in periods.periods],
                       "known": coverage.known, "of": coverage.of,
                       "coverage": f"Goal times known: {coverage.known} of {coverage.of}."}
            quarter_why = None
        elif coverage.of == 0:
            quarter_why = NO_GOALS
        else:
            quarter_why = (f"Goal times are known for {coverage.known} of "
                           f"{count(coverage.of, 'goal')}, under four in five, so no "
                           "quarter-hour count is drawn.")
    if coach is not None:
        sentences.append(f"Coach: {coach.name}.")
    h2h_json = None
    if h2h is not None:
        line = meetings_sentence(club.short, h2h, day, today, partial=bool(h2h_unread))
        sentences += [line, h2h.span, *h2h_unread]
        h2h_json = {"meetings": h2h.meetings, "won": h2h.wins, "drawn": h2h.draws,
                    "lost": h2h.losses,
                    "matches": [_match_json(m, club) for m in h2h.matches[:6]],
                    "span": h2h.span, "sentence": line, "unread": list(h2h_unread)}
    lines = list(dict.fromkeys(line for v in views for line in v.freshness.lines))
    return {
        "opponent": _team_json(club), "competition": {"slug": slug, "name": name},
        "venue": fixture.venue, "before": day.isoformat(), "table": table,
        "venue_record": records[0], "other_record": records[1], "form": form_json,
        "scorers": scorers_json, "goals_by_quarter": quarter,
        "goals_by_quarter_why": quarter_why,
        "coach": {"name": coach.name} if coach is not None else None,
        "coach_why": None if coach is not None else NO_COACH,
        "h2h": h2h_json, "h2h_why": None if h2h is not None else NO_MEETINGS,
        "sentences": sentences, "credits": list(credits),
        "attribution": site_nav.FD_ATTRIBUTION if _FD in credits else None,
        "freshness": {"lines": lines},
    }
