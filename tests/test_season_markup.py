"""The season pages' shared components (PLAN P0-A, ``season/markup.py``), on invented clubs.

Each test targets one way a component could mislead, leak or break a rule:

- an upstream string written into the page unescaped (three external APIs supply the names);
- a crest, an emblem or a photo drawn (football-data.org's terms 9.2), or a plate read out
  instead of the club's name;
- a status word the design does not use ("Live", "Half-time", a minute), or a status that
  loses its words to colour alone;
- a link to a page the app does not serve, or a club linked where it has no page;
- a list that is not in its declared order, a tie given two positions, a missing count shown
  as 0 (R8) or a form strip padded to five;
- gold on anything but the selected subject;
- a served word the copy guard refuses (R3).

Every club, player and number is invented here (R7); none is an example of the design text.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.match_centre.season import derive
from galactico.match_centre.season import markup as ui
from galactico.match_centre.season.markup import EVERY_LINK, NO_LINKS, Links, Markup
from galactico.match_centre.season.model import (
    Freshness,
    Match,
    PersonRef,
    ScorerLine,
    Side,
    SourceRef,
    StandingRow,
    Table,
    TeamRef,
)

PLANT = '<script>alert("x")</script>'
FD = SourceRef("football_data_org", "2026-11-27T18:00:00Z", None, None, None)

MADRID = TeamRef(key="86-real-madrid", fd_id=86, name="Real Madrid CF", short="Real Madrid",
                 plate="RMA")
NORTE = TeamRef(key="90002-norte", fd_id=90002, name="Norte CF", short="Norte", plate="NOR")
RIBERA = TeamRef(key="ribera", fd_id=None, name="Ribera Unión Deportiva", short="Ribera",
                 plate="RIB")
CUP_ONLY = TeamRef(key="atletico-prueba", fd_id=None, name="Atlético Prueba",
                   short="Atlético Prueba", plate="AP")
PLANTED = TeamRef(key="90009-planted", fd_id=90009, name=PLANT, short=PLANT, plate="<b>")


def game(status: str = "FINISHED", *, home: TeamRef = MADRID, away: TeamRef = NORTE,
         result: tuple[int | None, int | None] = (3, 1), kickoff: str = "2026-11-28T20:00:00Z",
         competition: str = "la-liga", duration: str | None = "REGULAR",
         key: str = "564001-real-madrid-v-norte-2026-11-28", fd_id: int | None = 564001,
         matchday: int | None = 14) -> Match:
    shown = status in ("FINISHED", "IN_PLAY", "PAUSED", "AWARDED")
    side = Side(*result) if shown else Side(None, None)
    winner = None
    if status in ("FINISHED", "AWARDED") and None not in result:
        winner = ("HOME_TEAM" if result[0] > result[1] else "AWAY_TEAM"
                  if result[1] > result[0] else "DRAW")
    return Match(key=key, fd_id=fd_id, legacy_keys=(), competition=competition,
                 season="2026/27", stage="REGULAR_SEASON", matchday=matchday, group=None,
                 kickoff_utc=kickoff, kickoff_confirmed=status == "TIMED", status=status,
                 home=home, away=away, result=side, half_time=Side(None, None),
                 duration=duration if status == "FINISHED" else None, winner=winner,
                 referee=None, ground=None, attendance=None, report_url=None,
                 source_updated=None, sources=(FD,))


def text(markup: str) -> str:
    """What a person reads: the copy guard's view (``aria-hidden`` text included)."""
    return visible_text(markup)


_HIDDEN = re.compile(r'<span[^>]*aria-hidden="true"[^>]*>[^<]*</span>')


def heard(markup: str) -> str:
    """What assistive technology reads: the text without the ``aria-hidden`` spans (a plate,
    a separator, a short status word whose full form is read instead)."""
    return visible_text(_HIDDEN.sub("", markup))


# ------------------------------------------------------------------ escaping and licence


def every_component(team: TeamRef = PLANTED) -> list[str]:
    """One of each component, with ``team`` (and a planted player and fact) in it."""
    m = game(home=team)
    live = game("IN_PLAY", home=team)
    row = StandingRow(position=1, shared=False, team=team, played=3, won=2, drawn=1, lost=0,
                      goals_for=6, goals_against=2, goal_difference=4, points=7,
                      form=("W", "D", "W"))
    table = Table(competition="la-liga", view="all", after=None, rows=(row,),
                  order=f"Order {PLANT}", derived=False, sources=(FD,))
    line = ScorerLine(person=PersonRef("70017-" + "planted", PLANT), team=team,
                      competition="la-liga", goals=3, assists=None, penalties=1, listed=1,
                      cut=False)
    form = derive.form(team, [m], datetime(2026, 12, 1, tzinfo=UTC))
    fresh = Freshness(through="2026-11-26", checked="2026-11-27T18:00:00Z",
                      lines=("Results through Thu 26 Nov.", PLANT), partial=True)
    return [
        ui.club_plate(team, 48), ui.club_name(team, EVERY_LINK), ui.status(live, PLANT),
        ui.match_row(m, links=EVERY_LINK), ui.match_list([m, live]), ui.match_card(live),
        ui.form_strip(form), ui.standings(table, links=EVERY_LINK, caption=PLANT),
        ui.fact_list([(PLANT, PLANT)]), ui.follow_button("team", PLANT, PLANT),
        ui.freshness_line(fresh), ui.next_match(m, team=team), ui.leader_list([line]),
        ui.order_line(PLANT), ui.unavailable(PLANT), ui.empty(PLANT, href="/", action=PLANT),
        ui.about([PLANT]),
    ]


def test_every_component_escapes_an_upstream_string():
    for markup in every_component():
        assert "<script>" not in markup and "<b>" not in markup, markup[:200]
    # A planted name is shown as text, escaped once (not twice).
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in ui.match_row(game(
        home=PLANTED))
    assert "&amp;lt;" not in ui.match_row(game(home=PLANTED))


def test_markup_passes_through_only_what_is_marked_as_markup():
    assert ui.e(PLANT) != PLANT
    assert ui.e(Markup("<em>x</em>")) == "<em>x</em>"
    assert "<em>x</em>" in ui.fact_list([("Ground", Markup("<em>x</em>"))])


def test_no_component_draws_an_image_a_crest_or_a_club_colour():
    clean = every_component(MADRID)
    for markup in clean:
        assert "<img" not in markup and "crests." not in markup and "style=" not in markup
        assert "clubColors" not in markup and "background" not in markup
    source = Path(ui.__file__).read_text(encoding="utf-8")
    assert "<img" not in source and "crests." not in source and "url(" not in source


def test_a_plate_is_hidden_and_the_name_is_always_in_text_beside_it():
    plate = ui.club_plate(MADRID, 72)
    assert plate == '<span class="ui-club ui-club-72" aria-hidden="true">RMA</span>'
    assert 'ui-club-hero' in ui.club_plate(MADRID, 96, hero=True)
    with pytest.raises(ValueError):
        ui.club_plate(MADRID, 40)
    row = ui.match_row(game())
    assert row.count('aria-hidden="true">RMA</span>') == 1
    assert "Real Madrid" in text(row) and "Norte" in text(row)
    assert heard(row) == "Full time Real Madrid 3 Norte 1 Follow Real Madrid v Norte"


# ------------------------------------------------------------------ status words (PR 4.4)


@pytest.mark.parametrize(("status", "row", "header"), [
    ("SCHEDULED", "TBC Time to be confirmed", "Time to be confirmed, Sat 28 Nov"),
    ("IN_PLAY", "In play as of 19:00", "In play · as of 19:00"),
    ("PAUSED", "Paused as of 19:00", "Paused · as of 19:00"),
    ("FINISHED", "FT Full time", "Full time"),
    ("POSTPONED", "Postponed", "Postponed, as the source reports"),
    ("SUSPENDED", "Suspended", "Suspended, as the source reports"),
    ("CANCELLED", "Cancelled", "Cancelled, as the source reports"),
    ("AWARDED", "Awarded", "Awarded, as the source reports"),
])
def test_status_words_follow_the_design_and_never_a_minute(status, row, header):
    m = game(status)
    checked = "2026-11-27T18:00:00Z"
    short = ui.status(m, checked)
    long = ui.status(m, checked, header=True)
    assert text(short) == row
    assert text(long) == header
    for markup in (short, long):
        assert f'data-status="{status}"' in markup
        assert not re.search(r"\d+'|minute|Live|Half-time|half time", text(markup), re.I)
        assert scan_labels(text(markup)) == []
    # The dot only in play and paused, always with the words.
    assert ("ui-status-dot" in short) == (status in ("IN_PLAY", "PAUSED"))


def test_a_kick_off_is_the_madrid_clock_in_the_html_and_the_readers_after_the_kit():
    timed = game("TIMED", kickoff="2026-11-28T20:00:00Z")
    short = ui.status(timed)
    assert text(short) == "Kick-off 21:00"
    assert '<time class="ui-status-time" datetime="2026-11-28T20:00:00Z" data-local="time">' \
           "21:00</time>" in short
    long = ui.status(timed, header=True)
    assert "Sat 28 Nov · 21:00" in long and "data-relative" in long
    # Summer time: Madrid is two hours ahead.
    summer = game("TIMED", kickoff="2026-08-22T19:00:00Z")
    assert text(ui.status(summer)) == "Kick-off 21:00"
    assert ui.time_tag(None) == "" and ui.madrid_clock("not a time") is None
    with pytest.raises(ValueError):
        ui.time_tag("2026-11-28T20:00:00Z", "minute")


@pytest.mark.parametrize(("duration", "short", "long"), [
    ("EXTRA_TIME", "AET After extra time", "After extra time"),
    ("PENALTY_SHOOTOUT", "Pens On penalties", "On penalties"),
])
def test_a_match_decided_after_ninety_minutes_says_how(duration, short, long):
    m = game(duration=duration)
    assert text(ui.status(m)) == short
    assert text(ui.status(m, header=True)) == long


# ------------------------------------------------------------------ the match row and card


def test_a_row_is_one_link_to_its_match_and_its_clubs_are_text_inside_it():
    row = ui.match_row(game(), links=EVERY_LINK)
    assert re.findall(r'href="([^"]+)"', row) == ["/matches/564001-real-madrid-v-norte-2026-11-28"]
    assert row.count("<a ") == 1 and "<button" in row
    assert 'data-home="86-real-madrid"' in row and 'data-away="90002-norte"' in row
    # The app serves no match page: the row is not a link at all (never a 404).
    bare = ui.match_row(game())
    assert "<a " not in bare and "href" not in bare


def test_a_row_shows_the_result_it_holds_and_marks_the_winner_in_words_and_weight():
    row = ui.match_row(game(result=(1, 2), home=NORTE, away=MADRID))
    goals = re.findall(r'class="ui-match-row-goals"[^>]*>(\d+)<', row)
    assert goals == ["1", "2"]
    # Each count carries the kit's key, so a result a poll changes fades in (P1 root step).
    key = re.findall(r'data-kit-key="([^"]+)"', row)
    assert key == [f"{game().key}:home", f"{game().key}:away"]
    assert re.search(r'data-side="away" data-won', row)
    assert 'data-side="home" data-won' not in row
    draw = ui.match_row(game(result=(2, 2)))
    assert "data-won" not in draw
    # No result shown before kick-off, and no zero invented for it (R8).
    timed = ui.match_row(game("TIMED"))
    assert "ui-match-row-goals" not in timed and ">v<" in timed
    assert "ui-match-row-goals" not in ui.match_row(game("POSTPONED"))


def test_a_row_carries_a_clubs_result_letter_only_where_asked_and_counted():
    # P2 root step (P2-B R6): the letter is written where the row is written.
    lost = ui.match_row(game(result=(1, 2), home=NORTE, away=MADRID), outcome_for=NORTE)
    assert ('<span class="ui-match-row-when"><span class="ui-outcome" data-outcome="L">'
            '<span aria-hidden="true">L</span><span class="sr-only">Lost, </span></span>'
            in lost)
    won = ui.match_row(game(result=(1, 2), home=NORTE, away=MADRID), outcome_for=MADRID)
    assert 'data-outcome="W"' in won and "Won, " in won
    assert 'data-outcome="D"' in ui.match_row(game(result=(2, 2)), outcome_for=MADRID)
    assert "ui-outcome" not in ui.match_row(game(result=(1, 2)))
    assert "ui-outcome" not in ui.match_row(game("TIMED"), outcome_for=MADRID)


def test_a_row_carries_its_follow_star_and_the_default_follow_mark():
    row = ui.match_row(game(), followed=True)
    assert "data-followed" in row
    assert 'aria-pressed="false"' in row and 'data-follow="match"' in row
    assert "Follow Real Madrid v Norte" in text(row)
    listed = ui.match_list([game(), game(home=NORTE, away=RIBERA, key="1-norte-v-ribera")],
                           followed=["86-real-madrid"], label="La Liga")
    assert listed.count("data-followed") == 1 and 'aria-label="La Liga"' in listed
    assert listed.startswith('<ol class="ui-match-list"')


def test_a_list_keeps_the_order_it_is_given():
    first = game(key="1-a", home=RIBERA, away=NORTE)
    second = game(key="2-b")
    keys = re.findall(r'data-match="([^"]+)"', ui.match_list([second, first]))
    assert keys == ["2-b", "1-a"]


def test_a_card_shows_both_clubs_their_goals_and_the_status_with_its_time():
    card = ui.match_card(game("IN_PLAY", result=(1, 0)), checked="2026-11-27T18:00:00Z",
                         links=EVERY_LINK)
    assert card.startswith('<a class="ui-match-card" href="/matches/')
    assert heard(card) == "Real Madrid 1 Norte 0 In play as of 19:00"
    assert text(card) == "RMA Real Madrid 1 NOR Norte 0 In play as of 19:00"


# ------------------------------------------------------------------ links


def test_a_club_links_only_where_it_has_a_page():
    assert ui.club_name(NORTE, EVERY_LINK).startswith('<a class="ui-club-name" href="/teams/')
    assert ui.club_name(NORTE, NO_LINKS) == '<span class="ui-club-name">Norte</span>'
    # A free-feed club with no football-data.org id has a page in a competition the free feeds
    # carry; a cup opponent known only from Real Madrid's article has none (MH-8).
    assert EVERY_LINK.team(RIBERA, "la-liga") == "/teams/ribera"
    assert EVERY_LINK.team(CUP_ONLY, "copa-del-rey") is None
    assert EVERY_LINK.team(CUP_ONLY) is None
    assert EVERY_LINK.team(MADRID, "copa-del-rey") == "/teams/86-real-madrid"
    madrid_wp = replace(MADRID, key="real-madrid", fd_id=None, name="Real Madrid")
    assert EVERY_LINK.team(madrid_wp, "copa-del-rey") == "/teams/real-madrid"


def test_a_player_links_only_where_he_has_a_page():
    fd_player = PersonRef("71013-ciro-arco", "Ciro Arco")
    wp_player = PersonRef("kai-delantero", "Kai Delantero")
    assert EVERY_LINK.player(fd_player) == "/players/71013-ciro-arco"
    assert EVERY_LINK.player(wp_player, MADRID) == "/players/kai-delantero"
    assert EVERY_LINK.player(wp_player, NORTE) is None
    assert EVERY_LINK.player(PersonRef("Not A Key", "x"), MADRID) is None
    assert Links(players=False).player(fd_player) is None
    assert EVERY_LINK.competition("la-liga") == "/competitions/la-liga"
    assert EVERY_LINK.competition("nowhere") is None and NO_LINKS.competition("la-liga") is None


# ------------------------------------------------------------------ form


def test_a_form_strip_is_oldest_first_with_a_sentence_per_result_and_never_padded():
    rows = [game(key="1-a", kickoff="2026-09-01T19:00:00Z", result=(3, 1)),
            game(key="2-b", kickoff="2026-09-08T19:00:00Z", home=NORTE, away=MADRID,
                 result=(2, 2)),
            game(key="3-c", kickoff="2026-09-15T19:00:00Z", result=(0, 1))]
    form = derive.form(MADRID, rows, datetime(2026, 12, 1, tzinfo=UTC))
    strip = ui.form_strip(form)
    assert re.findall(r'data-outcome="(\w)"', strip) == ["W", "D", "L"]
    assert text(strip) == ("Last 3 results, oldest first W Won 3–1 v Norte D Drew 2–2 v Norte "
                           "L Lost 0–1 v Norte")
    assert strip.count("ui-form-chip") == 3, "three results found, three chips: never five"
    none = derive.form(MADRID, rows, datetime(2026, 8, 1, tzinfo=UTC))
    assert ui.form_strip(none) == '<p class="ui-form-none">No earlier result in the sources.</p>'
    assert ui.form_mini(()) == '<span class="ui-form-mini-none">—</span>'
    assert ui.form_mini(("L", "W")).count("ui-form-mini") == 2


# ------------------------------------------------------------------ standings


def standing(position: int, team: TeamRef, *, shared: bool = False, points: int = 10,
             gd: int = 0, form=("W",)) -> StandingRow:
    return StandingRow(position=position, shared=shared, team=team, played=5, won=3,
                       drawn=1, lost=1, goals_for=8, goals_against=8 - gd,
                       goal_difference=gd, points=points, form=form)


def clubs(n: int) -> list[TeamRef]:
    return [TeamRef(key=f"9{i:04}-club-{i}", fd_id=90000 + i, name=f"Club {i}",
                    short=f"Club {i}", plate=f"C{i:02}") for i in range(n)]


def test_a_table_keeps_the_sources_positions_and_shares_a_tie():
    teams = clubs(4)
    rows = (standing(1, teams[0], points=12, gd=5), standing(2, teams[1], shared=True, gd=-2),
            standing(2, teams[2], shared=True, gd=-3), standing(4, teams[3], points=3))
    table = Table(competition="la-liga", view="all", after=None, rows=rows,
                  order="Positions as the source publishes them.", derived=False, sources=(FD,))
    html = ui.standings(table, links=EVERY_LINK)
    assert re.findall(r'<td data-col="pos">([^<]+)</td>', html) == ["1", "=2", "=2", "4"]
    assert re.findall(r'<td data-col="gd">([^<]+)</td>', html) == ["+5", "−2", "−3", "0"]
    assert re.findall(r'<td data-col="pts">([^<]+)</td>', html) == ["12", "10", "10", "3"]
    assert '<p class="ui-order">Positions as the source publishes them.</p>' in html
    assert html.count('href="/teams/') == 4
    cols = re.findall(r'<th scope="col" data-col="(\w+)">', html)
    assert cols == ["pos", "club", "p", "w", "d", "l", "gf", "ga", "gd", "pts", "form"]
    assert scan_labels(text(html)) == []


def test_gold_is_the_selected_row_alone_and_the_highlight_is_not_gold():
    teams = clubs(3)
    table = Table(competition="la-liga", view="all", after=None,
                  rows=tuple(standing(i + 1, t) for i, t in enumerate(teams)), order="x",
                  derived=False, sources=())
    html = ui.standings(table, highlight=(teams[0].key,), selected=teams[2].key)
    assert html.count("data-selected") == 1 and html.count('aria-current="true"') == 1
    assert re.search(rf'data-club="{teams[2].key}" data-selected', html)
    assert re.search(rf'data-club="{teams[0].key}" data-highlight>', html)
    assert "data-selected" not in ui.standings(table, highlight=(teams[0].key,))


def test_a_snippet_shows_the_club_and_two_places_either_side_with_the_short_columns():
    teams = clubs(10)
    table = Table(competition="la-liga", view="all", after=None,
                  rows=tuple(standing(i + 1, t) for i, t in enumerate(teams)), order="x",
                  derived=False, sources=())
    html = ui.standings(table, mode="snippet", highlight=(teams[5].key,))
    assert re.findall(r'<td data-col="pos">(\d+)</td>', html) == ["4", "5", "6", "7", "8"]
    assert re.findall(r'<th scope="col" data-col="(\w+)">', html) == ["pos", "club", "p",
                                                                       "gd", "pts"]
    edge = ui.standings(table, mode="snippet", highlight=(teams[0].key,))
    assert re.findall(r'<td data-col="pos">(\d+)</td>', edge) == ["1", "2", "3", "4", "5"]
    end = ui.standings(table, mode="snippet", highlight=(teams[9].key,))
    assert re.findall(r'<td data-col="pos">(\d+)</td>', end) == ["6", "7", "8", "9", "10"]
    with pytest.raises(ValueError):
        ui.standings(table, mode="compact")


def test_zones_and_their_legend_and_no_column_of_dashes():
    teams = clubs(4)
    table = Table(competition="la-liga", view="all", after=None,
                  rows=tuple(standing(i + 1, t, form=()) for i, t in enumerate(teams)),
                  order="x", derived=False, sources=())
    html = ui.standings(table, zones={1: "advance", 4: "relegation"},
                        legend=(("advance", "Places 1–1"), ("playoff", "Unused"),
                                ("relegation", "Relegation")))
    assert re.findall(r'data-zone="([\w-]+)"', html) == ["advance", "relegation", "advance",
                                                         "relegation"]
    assert "Unused" not in html, "a legend item no row carries is not printed"
    assert 'data-col="form"' not in html, "no row's form is known: no column of dashes"


# ------------------------------------------------------------------ leaders


def scorer(name: str, goals: int, assists: int | None = None, *, team: TeamRef = NORTE,
           key: str | None = None) -> ScorerLine:
    return ScorerLine(person=PersonRef(key or f"7{goals}{len(name)}-x", name), team=team,
                      competition="la-liga", goals=goals, assists=assists, penalties=None,
                      listed=4, cut=False)


def test_leaders_share_a_position_on_equal_values_and_show_a_missing_count_as_a_dash():
    lines = [scorer("Ana Uno", 5, 2), scorer("Bea Dos", 5, None, team=MADRID),
             scorer("Cris Tres", 3, 0)]
    html = ui.leader_list(lines, highlight=(MADRID.key,))
    assert re.findall(r'ui-leader-pos">([^<]+)<', html) == ["=1", "=1", "3"]
    assert re.findall(r'ui-leader-num">([^<]+)<', html) == ["5", "5", "3"]
    assert "assists —" in text(html) and "0 assists" in text(html)
    assert ui.NONE_RECORDED in text(html)
    assert html.count("data-highlight") == 1
    assists = ui.leader_list([scorer("Ana Uno", 5, 2), scorer("Cris Tres", 3, 1),
                              scorer("Bea Dos", 5, None)], value="assists")
    assert re.findall(r'ui-leader-pos">([^<]+)<', assists) == ["1", "2", "—"]


def test_leaders_refuse_a_list_out_of_its_declared_order():
    with pytest.raises(ValueError, match="declared order"):
        ui.leader_list([scorer("A", 1), scorer("B", 4)])
    with pytest.raises(ValueError, match="declared order"):
        ui.leader_list([scorer("A", 5, None), scorer("B", 4, 2)], value="assists")
    with pytest.raises(ValueError):
        ui.leader_list([], value="minutes")


def test_leaders_show_the_first_lines_and_a_way_to_the_rest():
    lines = [scorer(f"P {n}", 10 - n) for n in range(6)]
    html = ui.leader_list(lines, limit=3, show_all="/competitions/la-liga?tab=goals")
    assert html.count('class="ui-leader"') == 3
    assert 'href="/competitions/la-liga?tab=goals">Show all 6</a>' in html
    assert "Show all" not in ui.leader_list(lines, limit=10, show_all="/x")


# ------------------------------------------------------------------ facts, follow, freshness


def test_a_fact_list_keeps_its_order_and_leaves_out_what_is_unknown():
    html = ui.fact_list([("Ground", "Campo A"), ("Founded", None), ("Coach", ""),
                         ("Area", "Spain")])
    assert re.findall(r"<dt>([^<]+)</dt>", html) == ["Ground", "Area"]
    assert ui.fact_list([("Founded", None)]) == ""


def test_the_follow_star_is_a_pressed_button_with_its_words():
    on = ui.follow_button("team", 86, "Real Madrid", pressed=True)
    assert 'aria-pressed="true"' in on and 'data-follow-id="86"' in on
    assert text(on) == "Following Real Madrid"
    assert 'data-on="Following" data-off="Follow"' in on
    off = ui.follow_button("player", "70017-kai-delantero", "Kai Delantero")
    assert text(off) == "Follow Kai Delantero" and 'aria-pressed="false"' in off
    icon = ui.follow_button("match", "1-a", "Norte v Ribera", icon=True)
    assert "ui-follow-icon" in icon and text(icon) == "Follow Norte v Ribera"
    with pytest.raises(ValueError):
        ui.follow_button("referee", 1, "x")


def test_the_freshness_line_says_through_when_as_of_and_the_delay_and_the_partial_state():
    fresh = Freshness(through="2026-11-26", checked="2026-11-27T19:41:00Z",
                      lines=("Results through Thu 26 Nov.",
                             "Part of this page is still loading. Reload in a minute to see "
                             "the rest."), partial=True)
    html = ui.freshness_line(fresh)
    assert text(html) == ("Results through Thu 26 Nov · as of 20:41 · Part of this page is "
                          "still loading. Reload in a minute to see the rest · Results can "
                          "take an hour or more to appear after full time")
    assert "data-partial" in html and 'datetime="2026-11-27T19:41:00Z"' in html
    calm = ui.freshness_line(replace(fresh, lines=(), partial=False), delay=False)
    assert text(calm) == "As of 20:41" and "data-partial" not in calm


def test_about_these_numbers_is_closed_and_keeps_its_lines_in_order():
    html = ui.about(["Results are reported by the source.", "", "Positions as the source "
                     "publishes them."])
    assert html.startswith('<details class="ui-disclosure page-about"><summary>')
    assert " open" not in html.split(">", 1)[0]
    # The summary is the disclosure's own heading, not the small note inside one.
    assert "ui-disclosure-summary" not in html
    assert re.findall(r"<p>([^<]*)</p>", html) == ["Results are reported by the source.",
                                                   "Positions as the source publishes them."]


def test_the_football_data_credit_is_verbatim_and_only_where_its_data_shows():
    assert ui.attribution(("football_data_org", "wikipedia")) == (
        '<p class="ui-attribution">Football data provided by the Football-Data.org API</p>')
    assert ui.attribution(("openfootball", "openligadb")) == ""


def test_the_next_match_card_says_home_or_away_and_leaves_the_countdown_to_the_browser():
    card = ui.next_match(game("TIMED"), team=MADRID, links=EVERY_LINK)
    assert card.startswith('<a class="ui-next-match" href="/matches/')
    assert heard(card) == "La Liga · Matchday 14 Real Madrid Norte Sat 28 Nov · 21:00 Home"
    away = ui.next_match(game("TIMED", home=NORTE, away=MADRID), team=MADRID)
    assert text(away).endswith("Away") and "<a " not in away
    tbc = ui.next_match(game("SCHEDULED"))
    assert "Time to be confirmed" in text(tbc)
    # P4 root step: a match in play shows the last result the source reports where the "v"
    # stands, and "In play" as of its read time, never a minute (P-D4).
    live = ui.next_match(game("IN_PLAY", result=(1, 0)), team=MADRID)
    assert 'class="ui-next-match-result"' in live and 'ui-next-match-v"' not in live
    assert "Real Madrid 1 to 0 Norte" in heard(live) and "In play" in text(live)
    assert "as of" in text(live) and "'" not in text(live)
    assert scan_labels(text(live)) == []
    paused = ui.next_match(game("PAUSED", result=(None, None)), team=MADRID)
    assert 'ui-next-match-v"' in paused and "Paused" in text(paused)


def test_every_served_word_passes_the_copy_guard():
    fixed = [*ui.STATUS_WORDS.values(), *ui.HEADER_WORDS.values(),
             *ui.ACCESSIBLE_WORDS.values(), ui.FD_ATTRIBUTION, ui.DELAY_LINE,
             ui.NONE_RECORDED, ui.UNAVAILABLE]
    assert scan_labels(fixed) == []
    for markup in every_component(MADRID):
        assert scan_labels(text(markup)) == [], text(markup)
    states = [ui.status(game(s), "2026-11-27T18:00:00Z", header=h) for s in (
        "TIMED", "SCHEDULED", "IN_PLAY", "PAUSED", "FINISHED", "POSTPONED", "SUSPENDED",
        "CANCELLED", "AWARDED") for h in (False, True)]
    assert scan_labels(text("".join(states))) == []
