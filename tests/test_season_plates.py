"""One plate per club (N-05, V4): where the crosswalk joins a club of Wikipedia's season
article (the Supercopa's and the Copa del Rey's boxes, the only rows Wikipedia alone builds
with football-data.org on) to one football-data.org club, every page draws that club's
football-data.org plate (its TLA), as its football-data.org rows draw it; a club no
football-data.org club joins keeps the declared initials rule's.

On the real season the Supercopa page drew Real Sociedad as "RS" (the initials of Wikipedia's
"Real Sociedad") while the builder, the club and Matches drew "RSO". Here the invented La Liga
club "Rio Claro" (football-data.org's TLA "RIO", the initials rule's "RC") stands in for it.
Every club and number is invented (R7).
"""

from __future__ import annotations

import html
import re

import season_wiki as wiki
from fastapi.testclient import TestClient
from test_season_competitions import app_for, no_network, page, rich_world  # noqa: F401

from galactico.match_centre.season.keys import plate

SUPERCOPA = "===Supercopa de España==="
PLATE = re.compile(r'<span class="ui-club[^"]*" aria-hidden="true">([^<]*)</span>')


def _with_rio_claro(monkeypatch) -> None:
    """The invented article with its Supercopa semi-final against Rio Claro, a La Liga club
    football-data.org lists (the other boxes are unchanged)."""
    article = wiki.sample_article()
    head, cups = article.split(SUPERCOPA, 1)
    assert "[[Norte CF|Norte]]" in cups
    changed = head + SUPERCOPA + cups.replace("[[Norte CF|Norte]]", "[[Rio Claro FC|Rio Claro]]", 1)
    monkeypatch.setattr(wiki, "sample_article", lambda: changed)


def plates_of(text: str) -> list[str]:
    return [html.unescape(p) for p in PLATE.findall(text)]


def test_the_rule_and_the_source_disagree_on_the_invented_club():
    """The case is real: the initials rule gives Rio Claro a plate football-data.org doesn't."""
    assert plate("Rio Claro") == "RC"
    assert plate("Rio Claro", "RIO") == "RIO"


def test_a_wikipedia_club_joined_to_a_football_data_club_wears_its_plate_everywhere(
        monkeypatch):
    _with_rio_claro(monkeypatch)
    world = rich_world()
    with TestClient(app_for(world)) as client:
        for _ in range(12):  # each view reads one more resource; La Liga's season among them
            page(client, "/competitions")
            page(client, "/competitions/la-liga")
        league = page(client, "/competitions/la-liga?tab=matches")
        cup = page(client, "/competitions/supercopa")
        day = page(client, "/?day=2027-01-08")
        madrid = page(client, "/teams/86-real-madrid?tab=matches")
        data = client.get("/api/season/competitions/supercopa?tab=matches").json()
    assert "RIO" in plates_of(league)  # football-data.org's own rows
    for text in (cup, day, madrid):
        assert "Rio Claro" in html.unescape(text)
        drawn = plates_of(text)
        assert "RIO" in drawn and "RC" not in drawn
    # The article's other cup's club joins no football-data.org club: the rule's plate stays.
    with TestClient(app_for(world)) as client:
        for _ in range(12):
            page(client, "/competitions/la-liga")
        copa = page(client, "/competitions/copa-del-rey")
    assert "AP" in plates_of(copa)
    # Only the plate changes: the article's own key and names stay (no link is invented).
    found = re.findall(r'"key": ?"(rio-claro[^"]*)"', html.unescape(str(data)).replace("'", '"'))
    assert found and all(not k[0].isdigit() for k in found)


def test_with_no_football_data_club_read_the_rule_s_plate_is_drawn(monkeypatch):
    """No key (the hosted app without football-data.org): no club to join, so the initials
    rule's plate, as before."""
    _with_rio_claro(monkeypatch)
    with TestClient(app_for(None)) as client:
        cup = page(client, "/competitions/supercopa")
    drawn = plates_of(cup)
    assert "RC" in drawn and "RIO" not in drawn
