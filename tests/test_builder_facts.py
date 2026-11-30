"""The lineup builder's facts as of a fixture's date (``builder/facts.py``, PLAN L2-A; REC 2.1,
2.2, 4.3, 6.2 and 10.3).

Each test targets one way a fact could mislead a reader or break a rule:

- a criterion's value that is not the count of the rows it names, against a hand-worked value
  on an invented season (REC 10.3), with what it is out of and the day it runs to;
- a match on the fixture's day or after it changing any value (R9's poisoning test, ADR-0014's
  pattern): each criterion is worked out again with such matches added to every source, and
  either keeps its value or is missing with the reason that says why;
- a missing fact read as 0 (R8): a blank cell, a player a table does not list, a match whose
  appearances or goals cannot be told apart;
- a criterion shown half-filled where its source is not read (REC 3.5, B14): no
  football-data.org, no revision history, a cup fixture's part of the table;
- football-data.org's matchday squads used for a match whose squad fails P-D7's checks.

Every club, player and count is invented here (``Season``): no recorded reply and none of the
design's example sentences (R7). The API tests reuse ``Season`` (``tests/test_builder_api.py``).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

import pytest

from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import facts as f
from galactico.match_centre.builder.sentences import MISSING, OFF
from galactico.match_centre.season.catalog import MadridFacts
from galactico.match_centre.season.keys import slugify
from galactico.match_centre.season.model import (
    Appearance,
    GoalEvent,
    Match,
    Person,
    PersonRef,
    ScorerLine,
    SeasonLine,
    Side,
    SourceRef,
    SquadEntry,
    TeamRef,
)
from galactico.match_centre.season.revisions import Grid
from galactico.match_centre.season.views.following import NamedList
from galactico.match_centre.season.wiki_season import (
    MADRID_REF,
    ArticleRef,
    MadridSeasonFacts,
    Stamps,
    person_key,
)

CHECKED = "2026-11-27T18:00:00+00:00"
WP = SourceRef("wikipedia", CHECKED, None, 4000001, None)
FD = SourceRef("football_data_org", CHECKED, None, None, None)
COMPETITIONS = ("la-liga", "copa-del-rey", "champions-league", "supercopa")
FIXTURE_DAY = date(2026, 11, 28)


def club(n: int, name: str, short: str | None = None) -> TeamRef:
    short = short or name
    return TeamRef(key=f"{91000 + n}-{slugify(short)}", fd_id=91000 + n, name=name,
                   short=short, plate=short[:3].upper())


ARCO, BRISA, CUMBRE, DUNA, ESTELA, FARO, GLACIAR, HORIZONTE = (
    club(1, "Arco FC", "Arco"), club(2, "Brisa CF", "Brisa"), club(3, "Cumbre UD", "Cumbre"),
    club(4, "Duna CF", "Duna"), club(5, "Estela FC", "Estela"), club(6, "Faro CF", "Faro"),
    club(7, "Glaciar SC", "Glaciar"), club(8, "Horizonte CF", "Horizonte"))
EUROPE = club(21, "Test Europa", "Europa")
LEAGUE = (ARCO, BRISA, CUMBRE, DUNA, ESTELA, FARO, GLACIAR, HORIZONTE)


@dataclass(frozen=True)
class Man:
    """An invented squad player: Wikipedia's squad list's name and shirt, his infobox's
    positions, his date of birth and his football-data.org id (``None``: not joined)."""

    key: str
    name: str
    shirt: int
    group: str
    positions: tuple[str, ...]
    born: str
    fd_id: int | None
    title: str


def man(n: int, name: str, shirt: int, group: str, positions: tuple[str, ...], born: str, *,
        fd: bool = True) -> Man:
    title = name.replace(" ", "_")
    key = f"{70100 + n}-{slugify(name)}" if fd else person_key(title)
    return Man(key, name, shirt, group, positions, born, 70100 + n if fd else None, title)


SQUAD: tuple[Man, ...] = (
    man(1, "Iker Guarda", 1, "GK", ("Goalkeeper",), "1994-03-10"),
    man(2, "Rubén Reserva", 13, "GK", ("Goalkeeper",), "2001-07-21"),
    man(3, "Lio Izquierdo", 3, "DF", ("Left-back",), "1999-01-05"),
    man(4, "Dani Derecho", 2, "DF", ("Right-back",), "1998-09-12"),
    man(5, "Mario Muralla", 4, "DF", ("Centre-back",), "1997-04-02"),
    man(6, "Toni Torre", 5, "DF", ("Centre-back", "Right-back"), "2000-11-30"),
    man(7, "Pau Pared", 15, "DF", ("Centre-back",), "2003-02-14"),
    man(8, "Saúl Sustituto", 23, "DF", ("Left-back", "Centre-back"), "2004-06-06"),
    man(9, "Alex Ancla", 6, "MF", ("Defensive midfielder",), "1996-05-19"),
    man(10, "Bruno Bisagra", 8, "MF", ("Central midfielder",), "1998-12-01"),
    man(11, "Ciro Creador", 10, "MF", ("Attacking midfielder", "Central midfielder"),
        "2002-08-08"),
    man(12, "Diego Motor", 14, "MF", ("Central midfielder", "Defensive midfielder"),
        "2001-03-03"),
    man(13, "Eloy Enganche", 18, "MF", ("Midfielder",), "2005-10-10"),
    man(14, "Fede Flecha", 7, "FW", ("Left winger",), "2000-01-20"),
    man(15, "Gael Galgo", 11, "FW", ("Right winger",), "2003-04-04"),
    man(16, "Hugo Remate", 9, "FW", ("Striker",), "1995-07-07"),
    man(17, "Iván Ariete", 19, "FW", ("Forward",), "2004-02-29"),
    man(18, "Jon Joven", 21, "FW", ("Winger",), "2007-05-05", fd=False),
)
"""Eighteen invented players; Jon Joven is not joined to football-data.org."""
BY_NAME = {m.name: m for m in SQUAD}
REGULARS = frozenset(m.key for m in SQUAD[:1] + SQUAD[2:6] + SQUAD[8:12] + SQUAD[13:16])
"""The thirteen who appear in most matches (one keeper, five defenders, four midfielders,
three forwards)."""


def key_of(name: str) -> str:
    return BY_NAME[name].key


class Season:
    """An invented Real Madrid season, as ``Catalog.madrid`` would give it: the article's
    matches, its season table (appearances and goals per competition, through ``stamp``),
    its cards and clean sheets, its goals, the revision grid's appearances, and the people.
    ``others`` are La Liga's other matches (the tables before each match)."""

    def __init__(self, squad: tuple[Man, ...] = SQUAD) -> None:
        self.squad = squad
        self.matches: list[Match] = []
        self.appeared: dict[str, set[str]] = {}
        self.unsettled: set[tuple[str, str]] = set()
        self.goals: list[GoalEvent] = []
        self.cards: dict[str, dict[str, tuple[int, int, int]]] = {}
        self.sheets: dict[str, dict[str, int]] = {}
        self.others: list[Match] = []
        self.rowless: set[str] = set()
        self.lineless: set[str] = set()
        self.blank: set[tuple[str, str]] = set()
        self.named: dict[str, set[str]] = {}
        self._n = 0

    def _match(self, day: date, home: TeamRef, away: TeamRef, competition: str, *,
               result: tuple[int, int] | None, fd: bool = True, time: str = "19:00") -> Match:
        self._n += 1
        fd_id = 600000 + self._n if fd and competition in ("la-liga", "champions-league") \
            else None
        hh, mm = time.split(":")
        kickoff = f"{day.isoformat()}T{hh}:{mm}:00Z"
        slug = f"{slugify(home.short)}-v-{slugify(away.short)}-{day.isoformat()}"
        key = f"{fd_id}-{slug}" if fd_id else slug
        status = "FINISHED" if result is not None else "TIMED"
        return Match(
            key=key, fd_id=fd_id, legacy_keys=(), competition=competition, season="2026/27",
            stage="LEAGUE_STAGE" if competition == "champions-league" else (
                "REGULAR_SEASON" if competition == "la-liga" else None),
            matchday=None, group=None, kickoff_utc=kickoff, kickoff_confirmed=True,
            status=status, home=home, away=away,
            result=Side(*result) if result is not None else Side(None, None),
            half_time=Side(None, None), duration="REGULAR" if result else None,
            winner=None, referee=None, ground=None, attendance=None, report_url=None,
            source_updated=None, sources=(FD if fd_id else WP,))

    def play(self, day: date, opponent: TeamRef, *, competition: str = "la-liga",
             home: bool = True, result: tuple[int, int] = (2, 0),
             appeared: set[str] | None = None, scorers: tuple[str | None, ...] = (),
             time: str = "19:00") -> Match:
        """A finished Real Madrid match. ``result`` is (Real Madrid, opponent); ``scorers``
        Real Madrid's goals in order (``None``: an opponent's own goal), as many as its
        goals, unless a test wants a box that doesn't add up."""
        mine, theirs = result
        home_team, away_team = (MADRID_REF, opponent) if home else (opponent, MADRID_REF)
        score = (mine, theirs) if home else (theirs, mine)
        match = self._match(day, home_team, away_team, competition, result=score, time=time)
        self.matches.append(match)
        self.appeared[match.key] = set(REGULARS if appeared is None else appeared)
        side = "home" if home else "away"
        for n, scorer in enumerate(scorers):
            self.goals.append(GoalEvent(
                match=match.key, side=side, minute=10 + n, added=None,
                scorer=scorer or "Rival", scorer_key=scorer, penalty=False,
                own_goal=scorer is None, running=None, sources=(WP,)))
        return match

    def fixture(self, day: date, opponent: TeamRef, *, competition: str = "la-liga",
                home: bool = True) -> Match:
        home_team, away_team = (MADRID_REF, opponent) if home else (opponent, MADRID_REF)
        match = self._match(day, home_team, away_team, competition, result=None, time="20:00")
        self.matches.append(match)
        return match

    def other(self, day: date, home: TeamRef, away: TeamRef, result: tuple[int, int]) -> Match:
        match = self._match(day, home, away, "la-liga", result=result)
        self.others.append(match)
        return match

    def facts(self, *, stamp: date | None = None, grid: bool = True,
              article_matches: list[Match] | None = None) -> MadridFacts:
        played = [m for m in self.matches if m.status == "FINISHED"]
        stamp = stamp or max((date.fromisoformat(m.kickoff_utc[:10]) for m in played),
                             default=None)
        tabled = [m for m in played if date.fromisoformat(m.kickoff_utc[:10]) <= stamp]
        refs = {m.key: PersonRef(m.key, m.name) for m in self.squad}
        lines = []
        for m in self.squad:
            if m.key in self.lineless:
                continue
            for slug in COMPETITIONS:
                here = [x for x in tabled if x.competition == slug]
                apps = sum(m.key in self.appeared[x.key] for x in here)
                goals = sum(1 for g in self.goals if g.scorer_key == m.key and not g.own_goal
                            and g.match in {x.key for x in here})
                yellow, second, red = self.cards.get(m.key, {}).get(slug, (None, None, None))
                sheets = self.sheets.get(m.key, {}).get(slug)
                lines.append(SeasonLine(
                    person=refs[m.key], competition=slug,
                    appearances=None if (m.key, slug) in self.blank else apps, goals=goals,
                    yellow=yellow, second_yellow=second, red=red, clean_sheets=sheets,
                    sources=(WP,)))
        appearances = []
        for match in played:
            for m in self.squad:
                if m.key in self.rowless:
                    continue
                if (m.key, match.key) in self.unsettled:
                    state = "not_attributable"
                elif m.key in self.appeared[match.key]:
                    state = "appeared"
                else:
                    state = "did_not_appear"
                appearances.append(Appearance(refs[m.key], match.key, state, (WP,)))
        squad = tuple(SquadEntry(refs[m.key], m.group, m.shirt, m.born, "ESP")
                      for m in self.squad)
        people = tuple(Person(
            ref=refs[m.key], fd_id=m.fd_id, wp_title=m.title.replace("_", " "), qid=None,
            born=m.born, nationality="Spain", group=m.group, positions=m.positions,
            shirt=m.shirt, height_cm=None, birthplace=None,
            sources=(FD, WP) if m.fd_id else (WP,)) for m in self.squad)
        article = MadridSeasonFacts(
            title="2026–27 Real Madrid CF season", season="2026/27", squad=squad,
            articles=tuple(ArticleRef(refs[m.key], m.title.replace("_", " "))
                           for m in self.squad),
            lines=tuple(lines),
            matches=tuple(article_matches if article_matches is not None else self.matches),
            goals=tuple(self.goals), transfers=(),
            stamps=Stamps(statistics=stamp.isoformat() if stamp else None,
                          discipline=stamp.isoformat() if stamp else None, updated=(),
                          revision=4000001, revised=None),
            failures=(), sources=(WP,), warning=None)
        found_grid = Grid(tuple(appearances), (), (), {}) if grid else None
        return MadridFacts(article=article, squad=squad, people=people,
                           appearances=tuple(appearances) if grid else (), grid=found_grid,
                           mismatches=())

    def named_lists(self, *, checked: str = CHECKED) -> dict[int, NamedList]:
        """football-data.org's lists of the matches each joined player was named for: every
        player who appeared, and the second keeper, named in each La Liga and Champions
        League match (P-D7's checks hold), unless ``self.named`` says otherwise."""
        found = {}
        for m in self.squad:
            if m.fd_id is None:
                continue
            ids = set()
            for match in self.matches:
                if match.status != "FINISHED" or match.fd_id is None:
                    continue
                named = self.named.get(match.key)
                if named is None:
                    named = self.appeared[match.key] | {key_of("Rubén Reserva")}
                if m.key in named:
                    ids.add(match.fd_id)
            found[m.fd_id] = NamedList(PersonRef(m.key, m.name), m.fd_id, frozenset(ids),
                                       len(ids), checked)
        return found

    def inputs(self, *, stamp: date | None = None, grid: bool = True, named: bool = True,
               fd: bool = True, scorers: dict | None = None, past=None,
               schedule: list[Match] | None = None) -> f.Inputs:
        facts = self.facts(stamp=stamp, grid=grid)
        league = [m for m in self.matches if m.competition == "la-liga"] + self.others
        return f.Inputs(
            madrid=facts, schedule=tuple(schedule if schedule is not None else self.matches),
            league=tuple(league), named=self.named_lists() if named and fd else (
                None if not fd else {}),
            scorers=scorers if scorers is not None else {}, past=past, fd_on=fd,
            revisions=grid)


def standard() -> tuple[Season, Match]:
    """Six La Liga matches, two in the Champions League and a Copa del Rey tie, then the
    fixture: Real Madrid v Duna on Saturday 28 November."""
    season = Season()
    k = key_of
    season.play(date(2026, 8, 22), ARCO, scorers=(k("Hugo Remate"), k("Fede Flecha")))
    season.play(date(2026, 8, 29), BRISA, home=False, result=(1, 1), scorers=(k("Hugo Remate"),))
    season.play(date(2026, 9, 16), EUROPE, competition="champions-league", result=(3, 0),
                scorers=(k("Hugo Remate"), k("Ciro Creador"), None))
    season.play(date(2026, 9, 26), CUMBRE, result=(0, 1), scorers=(),
                appeared=REGULARS - {k("Hugo Remate")} | {k("Iván Ariete")})
    season.play(date(2026, 10, 28), GLACIAR, competition="copa-del-rey", home=False,
                result=(4, 0), scorers=(k("Iván Ariete"), k("Iván Ariete"), k("Jon Joven"),
                                        k("Eloy Enganche")),
                appeared={k("Rubén Reserva"), k("Saúl Sustituto"), k("Pau Pared"),
                          k("Toni Torre"), k("Lio Izquierdo"), k("Eloy Enganche"),
                          k("Diego Motor"), k("Ciro Creador"), k("Jon Joven"),
                          k("Iván Ariete"), k("Gael Galgo")})
    season.play(date(2026, 11, 7), ESTELA, home=False, result=(2, 2),
                scorers=(k("Gael Galgo"), k("Hugo Remate")))
    season.play(date(2026, 11, 14), FARO, result=(3, 1),
                scorers=(k("Hugo Remate"), k("Fede Flecha"), k("Fede Flecha")))
    season.play(date(2026, 11, 18), EUROPE, competition="champions-league", home=False,
                result=(1, 0), scorers=(k("Ciro Creador"),))
    season.play(date(2026, 11, 22), HORIZONTE, home=False, result=(2, 0),
                scorers=(k("Hugo Remate"), k("Bruno Bisagra")),
                appeared=REGULARS - {k("Fede Flecha")} | {k("Iván Ariete")})
    fixture = season.fixture(FIXTURE_DAY, DUNA)
    # La Liga's other results: Duna top of the table, Arco bottom.
    season.other(date(2026, 8, 23), DUNA, CUMBRE, (3, 0))
    season.other(date(2026, 8, 30), DUNA, GLACIAR, (2, 0))
    season.other(date(2026, 9, 20), FARO, DUNA, (0, 1))
    season.other(date(2026, 9, 20), ARCO, ESTELA, (0, 4))
    season.other(date(2026, 10, 4), BRISA, ARCO, (2, 0))
    season.cards[k("Mario Muralla")] = {"la-liga": (2, 1, 0), "copa-del-rey": (0, 0, 0),
                                        "champions-league": (1, 0, 1), "supercopa": (0, 0, 0)}
    season.sheets[k("Iker Guarda")] = {"la-liga": 2, "copa-del-rey": 0,
                                       "champions-league": 2, "supercopa": 0}
    return season, fixture


def asof(season: Season, fixture: Match, **kwargs) -> f.AsOf:
    return f.AsOf(season.inputs(**kwargs), f.fixture_of(fixture))


def value(found: f.AsOf, name: str, key: str):
    return found.fact(key_of(name), key).value


# ------------------------------------------------------------------ each criterion, by hand


def test_appearances_and_goals_are_the_season_tables_counts_out_of_the_matches_before():
    season, fixture = standard()
    found = asof(season, fixture)
    # Remate: every match but Cumbre and the cup tie: 5 La Liga, 2 Champions League.
    fact = found.fact(key_of("Hugo Remate"), "apps")
    assert (fact.value, fact.out_of) == (7, 9)
    assert dict(fact.split) == {"La Liga": 5, "Copa del Rey": 0, "Champions League": 2,
                                "Supercopa de España": 0}
    assert fact.as_of == "2026-11-22" and fact.source == "wikipedia"
    assert fact.evidence == "OBSERVED"
    comp = found.fact(key_of("Hugo Remate"), "apps_comp")
    assert (comp.value, comp.out_of) == (5, 6)
    # Goals out of his appearances; own goals are no one's.
    assert (value(found, "Hugo Remate", "goals"), found.fact(key_of("Hugo Remate"),
                                                             "goals").out_of) == (6, 7)
    assert value(found, "Hugo Remate", "goals_comp") == 5
    assert value(found, "Ciro Creador", "goals") == 2
    assert value(found, "Ciro Creador", "goals_comp") == 0
    assert value(found, "Iván Ariete", "apps") == 3 and value(found, "Iván Ariete", "goals") == 2


def test_appeared_in_the_last_n_is_the_revision_grids_count_of_the_last_n_matches():
    season, fixture = standard()
    found = asof(season, fixture)
    # The last six: Cumbre, the cup tie, Estela, Faro, Europa away, Horizonte.
    assert [m.key[-10:] for m in found.played[-6:]] == [
        "2026-09-26", "2026-10-28", "2026-11-07", "2026-11-14", "2026-11-18", "2026-11-22"]
    last = found.fact(key_of("Hugo Remate"), "last@6")
    assert (last.value, last.out_of, last.unresolved) == (4, 6, 0)
    assert last.evidence == "DERIVED"
    assert value(found, "Fede Flecha", "last@3") == 2
    assert value(found, "Jon Joven", "last@6") == 1
    assert value(found, "Rubén Reserva", "last@10") == 1


def test_a_match_not_attributable_is_left_out_of_the_count_and_said():
    season, fixture = standard()
    cup = next(m for m in season.matches if m.competition == "copa-del-rey")
    season.unsettled.add((key_of("Iván Ariete"), cup.key))
    found = asof(season, fixture)
    last = found.fact(key_of("Iván Ariete"), "last@6")
    assert (last.value, last.out_of, last.unresolved) == (2, 5, 1)   # not the tie
    # load needs every match in its window; rest stops at a match it can't settle.
    season2, fixture2 = standard()
    latest = season2.matches[8]
    season2.unsettled.add((key_of("Hugo Remate"), latest.key))
    found2 = asof(season2, fixture2)
    load = found2.fact(key_of("Hugo Remate"), "load")
    assert load.value is None and load.missing == MISSING["load_unsettled"]
    rest = found2.fact(key_of("Hugo Remate"), "rest")
    assert rest.value is None and rest.missing == MISSING["rest_unsettled"]


def test_load_rest_and_venue_count_the_days_before_kick_off():
    season, fixture = standard()
    found = asof(season, fixture)
    # 14 days before 28 November: 14, 18 and 22 November.
    load = found.fact(key_of("Hugo Remate"), "load")
    assert (load.value, load.out_of) == (3, 3)
    assert value(found, "Fede Flecha", "load") == 2
    assert value(found, "Rubén Reserva", "load") == 0
    assert value(found, "Hugo Remate", "rest") == 6
    assert value(found, "Fede Flecha", "rest") == 10
    assert value(found, "Rubén Reserva", "rest") == 31
    never = found.fact(key_of("Pau Pared"), "rest")
    assert never.value == 31   # the cup tie
    fresh = Season()
    fresh.play(date(2026, 8, 22), ARCO, appeared={key_of("Iker Guarda")})
    fixture2 = fresh.fixture(FIXTURE_DAY, DUNA)
    none = asof(fresh, fixture2).fact(key_of("Pau Pared"), "rest")
    assert none.value is None and none.missing == MISSING["no_appearance"]
    # At home, this fixture: Arco, Europa, Cumbre, Faro (the cup tie and four others away).
    venue = found.fact(key_of("Hugo Remate"), "venue_apps")
    assert (venue.value, venue.out_of) == (3, 4)


def test_goals_in_the_last_n_count_only_boxes_that_name_every_goal():
    season, fixture = standard()
    found = asof(season, fixture)
    assert value(found, "Hugo Remate", "goals_last@6") == 3
    assert value(found, "Fede Flecha", "goals_last@3") == 2
    # A box that names fewer goals than the result is not counted for anyone.
    broken = Season()
    k = key_of
    broken.play(date(2026, 11, 1), ARCO, result=(3, 0), scorers=(k("Hugo Remate"),))
    broken.play(date(2026, 11, 8), BRISA, result=(1, 0), scorers=(k("Hugo Remate"),))
    fixture2 = broken.fixture(FIXTURE_DAY, DUNA)
    fact = asof(broken, fixture2).fact(k("Hugo Remate"), "goals_last@6")
    assert (fact.value, fact.out_of, fact.unresolved) == (1, 1, 1)


def test_the_part_of_the_table_places_the_opponent_and_each_earlier_match_before_its_day():
    season, fixture = standard()
    found = asof(season, fixture)
    band = found.band()
    # Duna, three wins from three, are second before 28 November, behind Real Madrid.
    assert band == ("top", 2)
    assert found.band_words() == "clubs in places 1–6"
    # Earlier league matches against a club in places 1–6 before their own day: Brisa (29
    # Aug: after one result each), Cumbre (26 Sep), Estela, Faro, Horizonte; Arco on 22 Aug
    # had no result before it, so is in neither part.
    keys = [m.key[-10:] for m in found.band_matches()]
    assert "2026-08-22" not in keys
    apps = found.fact(key_of("Hugo Remate"), "band_apps")
    assert apps.value == sum(key_of("Hugo Remate") in season.appeared[m.key]
                             for m in found.band_matches())
    assert apps.out_of == len(found.band_matches())
    goals = found.fact(key_of("Hugo Remate"), "band_goals")
    assert goals.value == sum(1 for g in season.goals if g.scorer_key == key_of("Hugo Remate")
                              and g.match in {m.key for m in found.band_matches()})
    # A Champions League fixture's part is Real Madrid's Champions League matches.
    europe = season.fixture(date(2026, 12, 9), EUROPE, competition="champions-league")
    away = asof(season, europe)
    assert away.band() == ("europe", None)
    assert away.band_words() == "Champions League opponents"
    assert value(away, "Ciro Creador", "band_goals") == 2


def test_a_cup_fixture_has_no_part_of_the_table_and_a_neutral_one_no_venue():
    season, _ = standard()
    cup = season.fixture(date(2027, 1, 8), BRISA, competition="supercopa")
    found = asof(season, cup)
    assert found.fixture.venue == "neutral"
    for name, why in (("band_apps", OFF["band_cup"]), ("band_goals", OFF["band_cup"]),
                      ("venue_apps", OFF["venue_neutral"])):
        state = found.availability(name)
        assert (state.available, state.why) == (False, why), name
        assert all(fact.value is None and fact.missing == why
                   for fact in found.facts(name).values())


def test_cards_and_clean_sheets_read_the_tables_and_an_unlisted_player_is_missing():
    season, fixture = standard()
    found = asof(season, fixture)
    assert value(found, "Mario Muralla", "yellow") == 4    # 2 + 1 second yellow + 1
    assert value(found, "Mario Muralla", "red") == 2       # 1 red + 1 second yellow
    unlisted = found.fact(key_of("Bruno Bisagra"), "yellow")
    assert unlisted.value is None and unlisted.missing == MISSING["cards_unlisted"]
    assert value(found, "Iker Guarda", "clean_sheets") == 4
    assert found.fact(key_of("Rubén Reserva"), "clean_sheets").missing == MISSING[
        "sheets_unlisted"]


def test_named_counts_only_matches_whose_squad_passes_the_checks():
    season, fixture = standard()
    found = asof(season, fixture)
    named = found.fact(key_of("Rubén Reserva"), "named@6")
    # The cup tie is not one football-data.org lists squads for: 5 of the last 6 covered.
    assert (named.value, named.out_of, named.unresolved) == (5, 5, 1)
    assert named.source == "football_data_org" and named.evidence == "DERIVED"
    assert value(found, "Pau Pared", "named@6") == 0
    assert value(found, "Fede Flecha", "named_last") is False
    assert value(found, "Jon Joven", "named_last") is None  # not joined
    assert found.fact(key_of("Jon Joven"), "named@6").missing == MISSING["not_joined"]
    # A squad of 24 fails check 2 (11 to 23 named): that match is not counted for anyone.
    crowded = standard()[0]
    latest = crowded.matches[8]
    crowded.named[latest.key] = {m.key for m in crowded.squad} | {"x"}
    found2 = asof(crowded, crowded.matches[9])
    assert found2.squad_of(latest) is not None   # 17 joined players, 11 to 23: passes
    crowded.named[latest.key] = set(REGULARS) - {key_of("Hugo Remate")}
    found3 = asof(crowded, crowded.matches[9])
    assert found3.squad_of(latest) is None       # an appearing player not named: check 5
    assert found3.fact(key_of("Hugo Remate"), "named_last").missing == MISSING[
        "named_last_none"]


def test_assists_come_from_the_scorers_lists_and_are_missing_where_none_is_listed():
    season, fixture = standard()
    remate, creador = BY_NAME["Hugo Remate"], BY_NAME["Ciro Creador"]
    madrid = MADRID_REF

    def line(m: Man, slug: str, goals: int, assists: int | None) -> ScorerLine:
        return ScorerLine(PersonRef(m.key, m.name), madrid, slug, goals, assists, None, 9, False)

    scorers = {"la-liga": [line(remate, "la-liga", 5, 2)],
               "champions-league": [line(remate, "champions-league", 1, None),
                                    line(creador, "champions-league", 2, 1)]}
    found = asof(season, fixture, scorers=scorers)
    fact = found.fact(remate.key, "assists")
    assert (fact.value, dict(fact.split)) == (2, {"La Liga": 2})
    assert value(found, "Ciro Creador", "assists") == 1
    assert found.fact(key_of("Bruno Bisagra"), "assists").missing == MISSING[
        "assists_unlisted"]
    only_none = {"la-liga": [], "champions-league": [line(remate, "champions-league", 1, None)]}
    assert asof(season, fixture, scorers=only_none).fact(remate.key, "assists").missing == (
        MISSING["assists_none"])


def test_age_is_whole_days_on_the_fixtures_day_with_its_years_and_days():
    season, fixture = standard()
    found = asof(season, fixture)
    guarda = BY_NAME["Iker Guarda"]
    assert value(found, "Iker Guarda", "age") == (FIXTURE_DAY - date(1994, 3, 10)).days
    assert found.age_of(guarda.key) == (32, (FIXTURE_DAY - date(2026, 3, 10)).days)
    # Born on 29 February: his birthday in a common year is taken as 1 March.
    assert f.age_parts(date(2004, 2, 29), date(2026, 3, 1)) == (22, 0)


def test_h2h_goals_read_the_earlier_seasons_boxes_by_article():
    season, fixture = standard()
    remate = BY_NAME["Hugo Remate"]
    past = Season()
    old = past.play(date(2025, 2, 1), DUNA, result=(2, 1), scorers=(remate.key, remate.key))
    earlier = past.facts().article
    # The earlier article keys its scorers by their article titles.
    earlier = replace(earlier, goals=tuple(replace(g, scorer_key=person_key(remate.title))
                                           for g in earlier.goals))
    found = asof(season, fixture, past=[earlier])
    fact = found.fact(remate.key, "h2h_goals")
    assert (fact.value, fact.out_of) == (2, 1)
    assert fact.as_of == old.kickoff_utc[:10]
    assert value(found, "Fede Flecha", "h2h_goals") == 0
    off = asof(season, fixture, past=None)
    assert off.availability("h2h_goals").why == OFF["h2h_unread"]


# ------------------------------------------------------------------ R8: missing stays missing


def test_a_blank_cell_or_no_row_is_missing_never_zero():
    season, fixture = standard()
    season.blank.add((key_of("Diego Motor"), "copa-del-rey"))
    season.lineless.add(key_of("Pau Pared"))
    season.rowless.add(key_of("Saúl Sustituto"))
    found = asof(season, fixture)
    assert found.fact(key_of("Diego Motor"), "apps").missing == MISSING["blank"]
    assert value(found, "Diego Motor", "apps_comp") == 6     # La Liga's cell is known
    assert found.fact(key_of("Pau Pared"), "apps").missing == MISSING["no_line"]
    assert found.fact(key_of("Saúl Sustituto"), "last@6").missing == MISSING["no_rows"]


def test_a_criterion_whose_source_is_not_read_is_off_with_its_line():
    season, fixture = standard()
    keyless = asof(season, fixture, fd=False)
    for name in ("named", "named_last", "assists"):
        assert keyless.availability(name) == f.Availability(False, OFF["fd"]), name
    unread = asof(season, fixture, named=False)
    assert unread.availability("named").why == OFF["named_unread"]
    no_grid = asof(season, fixture, grid=False)
    for name in ("last", "load", "rest", "venue_apps", "band_apps"):
        assert no_grid.availability(name).why == OFF["revisions"], name
        assert all(x.value is None for x in no_grid.facts(f"{name}@6" if name == "last"
                                                         else name).values())
    for name in ("caps", "league_career"):
        assert keyless.availability(name).why == c.WITHDRAWN_EXPERIENCE


def test_wikipedias_list_takes_the_players_and_the_others_are_said():
    season, fixture = standard()
    inputs = season.inputs()
    extra = SquadEntry(PersonRef("70999-only-fd", "Only Fd"), "MF", None, "2002-01-01", "Spain")
    madrid = replace(inputs.madrid, squad=inputs.madrid.squad + (extra,))
    found = f.AsOf(replace(inputs, madrid=madrid), f.fixture_of(fixture))
    assert [p.number for p in found.players] == [m.shirt for m in SQUAD]
    assert found.left_out == ("Only Fd",)
    assert found.by_id[key_of("Jon Joven")].born_source == "wikipedia"
    assert found.by_id[key_of("Hugo Remate")].born_source == "football_data_org"


# ------------------------------------------------------------------ R9: the poisoning test


def poisoned() -> tuple[Season, Match, Season, Match]:
    """The standard season, and the same season with matches on the fixture's day and after
    it in every source: the article (counted in its tables, its stamp moved on), the
    revision grid, the boxes' goals, the cards, the schedule and the named lists."""
    clean, fixture = standard()
    dirty, fixture2 = standard()
    k = key_of
    # Everyone joined to football-data.org appears (an unjoined player appearing in La Liga
    # would withhold every squad by P-D7's fourth check, a check of the source as read).
    everyone = {m.key for m in SQUAD if m.fd_id is not None}
    # The fixture's own day: an earlier kick-off the same day (a replayed tie, say), and the
    # days after it.
    for day, opponent, competition in ((FIXTURE_DAY, BRISA, "copa-del-rey"),
                                       (FIXTURE_DAY + timedelta(days=3), ARCO, "la-liga"),
                                       (FIXTURE_DAY + timedelta(days=7), EUROPE,
                                        "champions-league")):
        dirty.play(day, opponent, competition=competition, result=(5, 0), appeared=everyone,
                   scorers=(k("Pau Pared"),) * 5, time="12:00")
        dirty.other(day, ARCO, DUNA, (5, 0))
    for slug in COMPETITIONS:
        card = dirty.cards[k("Mario Muralla")].get(slug, (0, 0, 0))
        dirty.cards[k("Mario Muralla")][slug] = (card[0] + 3, card[1] + 1, card[2] + 1)
    return clean, fixture, dirty, fixture2


KEYS = ("apps", "apps_comp", "last@3", "last@6", "last@10", "named@6", "named_last", "load",
        "rest", "goals", "goals_comp", "goals_last@6", "band_apps", "band_goals", "h2h_goals",
        "venue_apps", "yellow", "red", "clean_sheets", "assists", "age")
NO_SPLIT = {"yellow": MISSING["later_all"], "red": MISSING["later_all"],
            "clean_sheets": MISSING["later_all"]}
"""The facts with no per-match source: missing where a later match is counted, never changed."""


@pytest.mark.parametrize("key", KEYS)
def test_no_match_on_or_after_the_fixtures_day_changes_any_value(key):
    clean, fixture, dirty, fixture2 = poisoned()
    madrid = MADRID_REF

    def scorers(season: Season) -> dict:
        remate = BY_NAME["Hugo Remate"]
        return {"la-liga": [ScorerLine(PersonRef(remate.key, remate.name), madrid, "la-liga",
                                       5, 2, None, 9, False)], "champions-league": []}

    past = Season()
    past.play(date(2025, 2, 1), DUNA, scorers=(key_of("Hugo Remate"),))
    articles = [past.facts().article]
    before = f.AsOf(clean.inputs(scorers=scorers(clean), past=articles), f.fixture_of(fixture))
    after = f.AsOf(dirty.inputs(scorers=scorers(dirty), past=articles), f.fixture_of(fixture2))
    assert dirty.facts().article.stamps.statistics > FIXTURE_DAY.isoformat()
    name = key.partition("@")[0]
    if name == "assists":
        # football-data.org's list is "now": it may count a later match, so it is off.
        assert after.availability("assists").why == OFF["later_fd"]
        return
    for m in SQUAD:
        was, now = before.fact(m.key, key), after.fact(m.key, key)
        if name in NO_SPLIT:
            assert now.value is None and now.missing == NO_SPLIT[name], (key, m.name)
            continue
        assert (now.value, now.out_of, now.unresolved) == (
            was.value, was.out_of, was.unresolved), (key, m.name)
    # A season count that a later match changed, and that the grid can't take back, is
    # missing rather than wrong.
    if name == "apps":
        unsettled, fixture3 = poisoned()[2:]
        later = [m for m in unsettled.matches if m.kickoff_utc[:10] >= FIXTURE_DAY.isoformat()
                 and m.status == "FINISHED"][0]
        unsettled.unsettled.add((key_of("Hugo Remate"), later.key))
        found = f.AsOf(unsettled.inputs(), f.fixture_of(fixture3))
        assert found.fact(key_of("Hugo Remate"), "apps").missing == MISSING["later"]


def test_the_fixtures_day_is_its_madrid_day_and_a_same_day_match_is_after_it():
    season = Season()
    season.play(date(2026, 11, 28), ARCO, time="11:00")
    late = season.fixture(date(2026, 11, 28), DUNA)
    found = asof(season, late)
    assert found.day == date(2026, 11, 28)
    assert found.played == ()
    assert value(found, "Hugo Remate", "apps") == 0
    assert found.fact(key_of("Hugo Remate"), "apps").out_of == 0
    when = datetime.fromisoformat(late.kickoff_utc.replace("Z", "+00:00"))
    assert when.hour == 20


def test_every_criterion_of_the_catalogue_is_read_and_keyed_by_its_token():
    season, fixture = standard()
    found = asof(season, fixture, past=[])
    for item in c.CATALOGUE.values():
        if item.id == "pos":
            continue
        key = f"{item.id}@{c.DEFAULT_WINDOW}" if item.windows else item.id
        facts = found.facts(key)
        assert set(facts) == {m.key for m in SQUAD}, item.id
        for fact in facts.values():
            assert fact.key == key
            assert fact.evidence == item.evidence, item.id
            assert fact.value is None or isinstance(fact.value, int), item.id
            assert (fact.value is None) == (fact.missing is not None), (item.id, fact)
