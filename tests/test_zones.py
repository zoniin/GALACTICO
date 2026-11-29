"""Table zones (P-D8, PLAN P1-B): one test per rule, and the rules that keep a zone honest.

Each test targets a way a zone could mislead: a zone on places the competition's rules do not
name, a rule without its citation, a zone drawn on a table of the wrong size (a partial table, a
small test world), a tied club marked apart from the club it is level with, a European place
claimed, or a zone with no words for a screen reader.
"""

from __future__ import annotations

import pytest

from galactico.domain.labels import scan_labels
from galactico.match_centre.season import zones
from galactico.match_centre.season.competitions import BY_SLUG
from galactico.match_centre.season.model import StandingRow, TeamRef


def rows(count: int, *, shared: dict[int, int] | None = None) -> list[StandingRow]:
    """``count`` invented rows, positions 1..count; ``shared`` maps a first position to how
    many clubs share it (as a table worked out here writes "=17")."""
    shared = shared or {}
    found, place = [], 1
    while place <= count:
        size = shared.get(place, 1)
        for _ in range(size):
            n = len(found) + 1
            ref = TeamRef(key=f"{n}-club-{n}", fd_id=n, name=f"Club {n}", short=f"Club {n}",
                          plate=f"C{n:02}")
            found.append(StandingRow(position=place, shared=size > 1, team=ref, played=10,
                                     won=0, drawn=0, lost=0, goals_for=0, goals_against=0,
                                     goal_difference=0, points=0, form=()))
        place += size
    return found


def marked(slug: str, table: list[StandingRow]) -> dict[int, str]:
    found = zones.places(zones.rule(slug, "2026/27"), table)
    return {table[n].position: zone.id for n, zone in found.items()}


def test_the_champions_league_league_phase_rule():
    found = marked("champions-league", rows(36))
    assert {p: z for p, z in found.items() if z == "advance"} == {p: "advance" for p in range(1, 9)}
    assert {p for p, z in found.items() if z == "playoff"} == set(range(9, 25))
    assert all(p not in found for p in range(25, 37))
    rule = zones.rule("champions-league", "2026/27")
    assert [z.label for z in rule.zones] == ["Places 1–8: round of 16",
                                             "Places 9–24: knockout play-off round"]


@pytest.mark.parametrize("slug", ["la-liga", "premier-league", "serie-a"])
def test_a_twenty_club_league_relegates_places_18_to_20(slug):
    found = marked(slug, rows(20))
    assert found == {18: "relegation", 19: "relegation", 20: "relegation"}
    rule = zones.rule(slug, "2026/27")
    assert [z.label for z in rule.zones] == ["Places 18–20: relegation"]


def test_the_bundesliga_has_a_relegation_play_off_place_and_two_relegation_places():
    found = marked("bundesliga", rows(18))
    assert found == {16: "relegation-playoff", 17: "relegation", 18: "relegation"}
    rule = zones.rule("bundesliga", "2026/27")
    assert [z.label for z in rule.zones] == ["Place 16: relegation play-off",
                                             "Places 17–18: relegation"]


def test_every_rule_cites_its_organisers_published_rules_for_the_season():
    assert set(zones.RULES) == {("champions-league", "2026/27"), ("la-liga", "2026/27"),
                                ("premier-league", "2026/27"), ("serie-a", "2026/27"),
                                ("bundesliga", "2026/27")}
    for (slug, season), rule in zones.RULES.items():
        assert slug in BY_SLUG and BY_SLUG[slug].zones == slug
        cite = rule.citation
        assert cite.season == season == "2026/27"
        assert cite.organiser and cite.document and cite.url.startswith("https://")
        assert cite.line in zones.about_lines(rule)[0]
        assert scan_labels([*zones.about_lines(rule), *(z.label for z in rule.zones),
                            *(z.said for z in rule.zones)]) == []


def test_no_european_place_and_no_zone_without_a_rule():
    for rule in zones.RULES.values():
        for zone in rule.zones:
            assert "Europa" not in zone.label and "Conference" not in zone.label
            if rule.competition != "champions-league":
                assert zone.id in ("relegation", "relegation-playoff")
    for slug in ("ligue-1", "eredivisie", "championship", "world-cup", "copa-del-rey"):
        assert zones.rule(slug, "2026/27") is None
        assert zones.places(zones.rule(slug, "2026/27"), rows(20)) == {}
    assert zones.rule("la-liga", "2027/28") is None
    assert zones.about_lines(None) == [zones.NO_RULE] and scan_labels([zones.NO_RULE]) == []


@pytest.mark.parametrize(("slug", "size"), [("la-liga", 4), ("la-liga", 19),
                                            ("champions-league", 4), ("bundesliga", 20)])
def test_a_table_not_of_the_rules_size_draws_no_zone(slug, size):
    assert zones.places(zones.rule(slug, "2026/27"), rows(size)) == {}


def test_clubs_level_across_a_zones_edge_take_no_zone_and_level_within_one_do():
    # Three clubs share 17th (places 17 to 19): two of those places are relegation, one is
    # not, so none of the three is marked; 20th is.
    table = rows(20, shared={17: 3})
    found = zones.places(zones.rule("la-liga", "2026/27"), table)
    assert {table[n].team.fd_id for n in found} == {20}
    # Two share 18th (places 18 and 19): both relegation places, both marked.
    table = rows(20, shared={18: 2})
    found = zones.places(zones.rule("la-liga", "2026/27"), table)
    assert sorted(table[n].team.fd_id for n in found) == [18, 19, 20]


def test_the_legend_lists_what_is_drawn_once_in_table_order_and_each_row_has_words():
    table = rows(36)
    found = zones.places(zones.rule("champions-league", "2026/27"), table)
    assert [z.id for z in zones.legend(found)] == ["advance", "playoff"]
    assert zones.row_words(found[0]) == ", a round of 16 place"
    assert zones.row_words(found[10]) == ", a knockout play-off round place"
    assert zones.row_words(None) == ""
    assert zones.legend({}) == []


def test_a_rule_refuses_zones_that_overlap_or_run_past_its_table():
    with pytest.raises(ValueError):
        zones.Zone("gold", 1, 2, "x", "x")
    with pytest.raises(ValueError):
        zones.Rule("la-liga", "2026/27", 20, (zones.Zone("relegation", 18, 21, "r", "r"),),
                   zones.RULES[("la-liga", "2026/27")].citation)
    with pytest.raises(ValueError):
        zones.Rule("x", "2026/27", 20, (zones.Zone("advance", 1, 8, "a", "a"),
                                        zones.Zone("playoff", 8, 10, "b", "b")),
                   zones.RULES[("la-liga", "2026/27")].citation)
