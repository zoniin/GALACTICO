"""About the numbers, the season sections (wave P4, PR 6.10, ADR-0037).

What the page says about the season pages' sources is held to the code that reads them: the
coverage table follows ``season.competitions``' order and the catalogue's gates, so a
competition the site does not list (the Europa League, until P5-B) is not in it;
football-data.org's section shows only on an app that reads it, with its credit verbatim and
the lifetimes ``season.football_data`` applies; the independence line is PR 2.2's. Every
visible string passes the copy guard, and none names a key, a token, a plan or a quota (G-9).
Invented data only (``tests/season_v4.py``): no recorded reply.
"""

from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient

from galactico import site_nav
from galactico.api import shell
from galactico.domain.labels import scan_labels
from galactico.match_centre import methods
from galactico.match_centre.public import create_centre
from galactico.match_centre.season.catalog import CATALOG_GATES, PASSED_GATES
from galactico.match_centre.season.competitions import COMPETITIONS
from galactico.match_centre.season.football_data import DAY_TTL, TTL, FootballData
from tests import season_v4 as v4

SECTION = re.compile(r'<section class="page-section about-section" id="([\w-]+)"')
ROW = re.compile(r'<tr><th scope="row" data-label="Competition">([^<]+)</th>')
SOURCE_ROW = re.compile(r'<tr><th scope="row" data-label="Source"><a href="[^"]+">([^<]+)</a>')
G9 = re.compile(r"\b(key|keys|token|plan|plans|quota)\b", re.I)


@pytest.fixture(autouse=True)
def free_feeds_answer_empty(offline_feeds):
    """No request leaves the process: the About page reads no data."""


def _keyed():
    football = FootballData("test-only", transport=v4.sample_world().transport())
    return create_centre("Keyed", football=football)


def _grouped(*, keyed: bool) -> list[str]:
    """The table's row heads: the competitions with the same sources as one row (C05)."""
    rows = methods.coverage_rows(keyed=keyed, gates=PASSED_GATES, catalog_gates=CATALOG_GATES)
    return [names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
            for names, _ in methods.coverage_groups(rows)]


def _about(app) -> str:
    with TestClient(app) as client:
        reply = client.get("/about")
    assert reply.status_code == 200
    return reply.text


def test_the_coverage_table_lists_what_the_catalogue_lists_in_its_order():
    names = [c.name for c in COMPETITIONS]
    keyed = [name for name, _ in methods.coverage_rows(keyed=True, gates=PASSED_GATES,
                                                       catalog_gates=CATALOG_GATES)]
    keyless = [name for name, _ in methods.coverage_rows(keyed=False, gates=PASSED_GATES,
                                                         catalog_gates=CATALOG_GATES)]
    # PR 2.1's order, nothing reordered.
    for listed in (keyed, keyless):
        assert listed == sorted(listed, key=names.index)
    # The Europa League waits on P5-B, which is not passed: in neither table.
    assert "Europa League" not in keyed and "Europa League" not in keyless
    with_uel = methods.coverage_rows(keyed=False, gates=(*PASSED_GATES, "P5-B"),
                                     catalog_gates=CATALOG_GATES)
    assert "Europa League" in [name for name, _ in with_uel]
    # The Copa Libertadores is listed once P-D9 is passed, and only where football-data.org is
    # read; without the gate it is not.
    assert "Copa Libertadores" in keyed and "Copa Libertadores" not in keyless
    assert "Copa Libertadores" not in [name for name, _ in methods.coverage_rows(
        keyed=True, gates=(), catalog_gates=CATALOG_GATES)]
    # With no key, the free feeds' six and Real Madrid's two cups (G-9: indexes list only what
    # the free feeds cover).
    assert keyless == ["La Liga", "Champions League", "Copa del Rey", "Supercopa de España",
                       "Premier League", "Bundesliga", "Serie A", "Ligue 1"]
    # Every competition football-data.org carries is in the keyed table.
    assert set(keyed) >= {c.name for c in COMPETITIONS if c.fd_code and c.gate in (None, "P-D9")}
    # A keyless row never names football-data.org; the cups never claim a table or a list.
    for _, cells in methods.coverage_rows(keyed=False, gates=PASSED_GATES,
                                          catalog_gates=CATALOG_GATES):
        assert "football-data.org" not in " ".join(cells)
    cups = dict(methods.coverage_rows(keyed=True, gates=PASSED_GATES,
                                      catalog_gates=CATALOG_GATES))
    for cup in ("Copa del Rey", "Supercopa de España"):
        assert cups[cup][1] == "None: a cup" and cups[cup][3:] == ("Not shown", "Not shown")


def test_the_keyless_page_says_nothing_of_football_data_org_and_lists_wikidata():
    page = _about(create_centre("Keyless"))
    ids = SECTION.findall(page)
    assert ids == ["this-season", "competitions", "sources"]
    text = html.unescape(page)
    assert "football-data.org" not in shell.visible_text(page)
    assert site_nav.FD_ATTRIBUTION not in text
    assert ROW.findall(text) == _grouped(keyed=False)
    # Wikidata's two facts are said, and it is in the sources table (its licence linked).
    assert "height and place of birth come from Wikidata (CC0)" in text
    assert "Wikidata" in SOURCE_ROW.findall(text)
    assert methods.INDEPENDENT in text
    visible = shell.visible_text(page)
    assert scan_labels(visible) == []
    assert G9.findall(visible) == []


def test_an_app_that_reads_football_data_org_says_what_it_supplies_and_leaves_out():
    page = _about(_keyed())
    ids = SECTION.findall(page)
    assert ids == ["this-season", "competitions", "football-data", "sources"]
    text = html.unescape(page)
    section = text[text.index('id="football-data"'):text.index('id="sources"')]
    # Its credit, verbatim (FD terms 7.1), once in the section.
    assert section.count(site_nav.FD_ATTRIBUTION) == 1
    assert site_nav.FD_ATTRIBUTION == "Football data provided by the Football-Data.org API"
    # The terms read, and what follows from them.
    assert "last updated 1 June 2018, were read on 27 November 2026" in section
    assert "nothing from football-data.org is offered as a download" in section
    assert "Crests and photos belong to their owners and are not shown." in section
    # The lifetimes are the client's own (season.football_data.TTL and DAY_TTL).
    assert DAY_TTL["live"] == 60 and "in play is read again after 1 minute" in section
    assert DAY_TTL["today"] == 15 * 60 and "the rest of today after 15 minutes" in section
    assert TTL["season_matches"] == 6 * 3600 and "fixtures after 6 hours" in section
    assert TTL["standings"] == 12 * 3600 and "tables after 12 hours" in section
    assert TTL["scorers"] == TTL["teams"] == 86400 and "scorers after a day" in section
    # What it leaves out, said plainly (R8, PR 2.3).
    for lack in ("no goal minutes", "no bookings", "no substitutions", "no line-ups",
                 "no formations", "no match statistics", "before the 2023/24 season"):
        assert lack in section, lack
    # The coverage table is the keyed one, and the sources table names football-data.org.
    assert ROW.findall(text) == _grouped(keyed=True)
    assert "football-data.org" in SOURCE_ROW.findall(text)
    assert "Wikidata" in SOURCE_ROW.findall(text)
    assert methods.INDEPENDENT in text
    visible = shell.visible_text(page)
    assert scan_labels(visible) == []
    assert G9.findall(visible) == []


def test_every_season_sentence_passes_the_copy_guard():
    points = (*methods.POINTS, *methods.POINTS_KEYED, methods.WIKIDATA_POINT,
              methods.BUILDER_POINT, *methods.FD_POINTS)
    sentences = [text for _, text in points] + [head for head, _ in points]
    sentences += [methods.INDEPENDENT, methods.COVERAGE_ANSWERS, methods.FD_ANSWERS,
                  *methods.COVERAGE_COLUMNS]
    for keyed in (True, False):
        for name, cells in methods.coverage_rows(keyed=keyed, gates=(*PASSED_GATES, "P5-B"),
                                                 catalog_gates=CATALOG_GATES):
            sentences += [name, *cells]
    assert scan_labels(sentences) == []
    assert all(G9.findall(sentence) == [] for sentence in sentences)
    # PR 2.2's line, word for word.
    assert methods.INDEPENDENT == ("Galáctico is an independent site, not affiliated with Real "
                                   "Madrid CF.")


def test_the_keyed_page_names_football_data_org_first_and_the_builder():
    """V1-B1-07: with football-data.org read, About names it first for results and tables and
    the free feeds as the fallback, never OpenFootball as La Liga's results source; it says
    what the lineup builder does and links it, on both apps."""
    keyed = html.unescape(_about(_keyed()))
    section = keyed[keyed.index('id="this-season"'):keyed.index('id="competitions"')]
    assert "Fixtures, results and league tables come from OpenFootball" not in section
    assert "come from OpenLigaDB alone" not in section
    assert "Fixtures, results and league tables come from football-data.org" in section
    assert "fall back to OpenFootball" in section
    assert "The proposed lineup puts" not in section.replace("Lineup board’s proposed", "")
    for page in (section, html.unescape(_about(create_centre("Keyless")))):
        assert "Lineup builder." in page and 'href="/lineup/builder"' in page
    keyless = html.unescape(_about(create_centre("Keyless")))
    assert "Fixtures, results and league tables come from OpenFootball" in keyless


def test_a_source_is_named_once_per_group_of_competitions():
    """C05: competitions with the same sources in every column share one row."""
    for keyed in (True, False):
        rows = methods.coverage_rows(keyed=keyed, gates=PASSED_GATES,
                                     catalog_gates=CATALOG_GATES)
        groups = methods.coverage_groups(rows)
        cells = [c for _, c in groups]
        assert len(cells) == len(set(cells))
        assert sorted(n for names, _ in groups for n in names) == sorted(n for n, _ in rows)
        firsts = [names[0] for names, _ in groups]
        order = [n for n, _ in rows]
        assert firsts == sorted(firsts, key=order.index)
        assert len(groups) < len(rows)
