"""The site shell: one navigation, drawn for the app that serves the page.

Corpus-free. Each test targets one way the shell could drift: a destination linked on an app
that does not serve it, two current marks, a page served without the shell, a route that used
to work and no longer does, a credit whose licence differs from the provider registry, or a
module the hosted function cannot import.
"""

from __future__ import annotations

import ast
import html
import json
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galactico import site_nav
from galactico.api import shell
from galactico.domain.labels import scan_labels
from galactico.match_centre.openfootball import season_start
from galactico.match_centre.public import create_centre
from galactico.providers.base import PROVIDERS, DataTier

ROOT = Path(__file__).resolve().parents[1]
# Re-pinned in wave P0 (PLAN P0-A, ADR-0037): an entity page has no address of its own
# (path "").
ALL_ROUTES = frozenset({href for item in site_nav.NAV for href in item.hrefs}
                       | {spec.path for spec in site_nav.PAGES.values() if spec.path})
HOSTED_ROUTES = frozenset({"/", "/match-centre", "/match-centre/leagues",
                           "/match-centre/scouting", "/lineup", "/about"})
NAV_LINK = re.compile(r'<a href="([^"]+)" data-nav="(\w+)"((?: aria-current="\w+")?)>')


@pytest.fixture(autouse=True)
def free_feeds_answer_empty(offline_feeds):
    """No request leaves the process (``conftest.offline_feeds``), so a season page the
    server composes (wave P1 on) reads no network in this module."""


@pytest.fixture(scope="module")
def hosted():
    with TestClient(create_centre("Hosted")) as client:
        yield client


@pytest.fixture(scope="module")
def local():
    from galactico.api.player_lab import app

    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------- the module


def test_the_module_is_dependency_free_and_ships_with_the_hosted_function():
    tree = ast.parse((ROOT / "galactico" / "site_nav.py").read_text(encoding="utf-8"))
    imported = {alias.name.split(".")[0] for node in ast.walk(tree)
                if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module and not node.level}
    assert not any(isinstance(node, ast.ImportFrom) and node.level for node in ast.walk(tree))
    # Re-pinned in wave D4 (PLAN 4, D4-A): hashlib, for the content-versioned asset addresses.
    assert imported <= {"__future__", "hashlib", "html", "re", "collections", "dataclasses",
                        "datetime", "pathlib", "typing"}, imported
    include = json.loads((ROOT / "vercel.json").read_text())["builds"][0]["config"][
        "includeFiles"]
    assert "galactico/site_nav.py" in include
    # Everything the hosted centre imports from the package ships with it. Re-pinned in wave
    # D4 (PLAN 4, D4-A): every module under match_centre/, its subpackages (season/, builder/)
    # included, each relative import resolved to the module it names, at any level
    # (``from ..feed import X`` in season/ is galactico.match_centre.feed).
    def package_imports(module: Path) -> list[str]:
        package = module.relative_to(ROOT).with_suffix("").parts[:-1]
        found = []
        for node in ast.walk(ast.parse(module.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found += [a.name for a in node.names if a.name.split(".")[0] == "galactico"]
            elif isinstance(node, ast.ImportFrom) and node.level:
                base = package[:len(package) - node.level + 1]
                assert base[:1] == ("galactico",), (module.name, node.level)
                found += ([".".join([*base, node.module])] if node.module
                          else [".".join([*base, alias.name]) for alias in node.names])
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                    "galactico"):
                found.append(node.module)
        return found

    shipped = ("galactico.match_centre", "galactico.providers", "galactico.site_nav")
    centre = ROOT / "galactico" / "match_centre"
    seen = set()
    for module in sorted(centre.rglob("*.py")):
        seen.add(module.parent.relative_to(centre).as_posix())
        for name in package_imports(module):
            assert any(name == ok or name.startswith(f"{ok}.") for ok in shipped), (
                module.relative_to(ROOT).as_posix(), name)
    assert {".", "season"} <= seen
    # The season data layer and the lineup builder import only what PLAN 3.1 allows: the
    # standard library, httpx, FastAPI and Starlette (and vercel, optionally, in store.py),
    # these siblings, each other, the licence registry and the shell; never galactico.domain,
    # galactico.api, galactico.optimization or OR-Tools.
    import sys

    allowed = tuple(f"galactico.match_centre.{name}" for name in (
        "feed", "kickoff", "names", "openfootball", "openligadb", "freshness", "studio",
        "season", "builder")) + ("galactico.providers", "galactico.site_nav")
    layer = [module for folder in ("season", "builder") if (centre / folder).exists()
             for module in sorted((centre / folder).rglob("*.py"))]
    assert any(module.name == "catalog.py" for module in layer)
    for module in layer:
        where = module.relative_to(ROOT).as_posix()
        for name in package_imports(module):
            assert any(name == ok or name.startswith(f"{ok}.") for ok in allowed), (
                where, name)
        tree = ast.parse(module.read_text(encoding="utf-8"))
        outside = {alias.name.split(".")[0] for node in ast.walk(tree)
                   if isinstance(node, ast.Import) for alias in node.names}
        outside |= {node.module.split(".")[0] for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom) and not node.level and node.module}
        outside -= {"galactico", *sys.stdlib_module_names}
        assert outside <= {"httpx", "fastapi", "starlette", "vercel"}, (where, outside)


def test_five_destinations_in_one_order():
    # Re-pinned in wave P4 (the nav switch, PLAN B6, PR 3.1, ADR-0037): was Matches, Table,
    # Players, Lineup, Squad & signings. Table became Leagues, Players became Real Madrid,
    # Squad & signings left the bar for Real Madrid's sub-navigation, Following joined it.
    assert [item.label for item in site_nav.NAV] == [
        "Matches", "Leagues", "Real Madrid", "Lineup", "Following"]
    assert [item.key for item in site_nav.NAV] == [
        "matches", "leagues", "madrid", "lineup", "following"]
    # Re-pinned (D1): every destination opens its current-season page first where one exists,
    # on both apps; Players was ("/player", "/match-centre/scouting"). Re-pinned in wave P4
    # (B6, ADR-0037): Lineup's are ("/lineup/builder", "/lineup", "/xi") and Real Madrid's
    # ("/teams/86-real-madrid", "/match-centre/scouting", "/player").
    assert [item.hrefs for item in site_nav.NAV] == [
        ("/match-centre", "/"), ("/competitions", "/match-centre/leagues"),
        ("/teams/86-real-madrid", "/match-centre/scouting", "/player"),
        ("/lineup/builder", "/lineup", "/xi"), ("/following",)]
    for item in site_nav.NAV:
        current = [href for href in item.hrefs
                   if site_nav._PAGE_AT.get(href) and site_nav.PAGES[
                       site_nav._PAGE_AT[href]].season == "current"]
        if current:
            assert item.hrefs[0] == current[0], item.key
    # The phone tab bar's short label, the only one: the link is still named in full (H30).
    # Re-pinned in wave P4 (PR 3.1's phone labels, ADR-0037): was ("squad", "Squad").
    assert [(item.key, item.short) for item in site_nav.NAV if item.short] == [
        ("madrid", "Madrid")]
    nav = site_nav.nav_markup(None, ALL_ROUTES)
    assert '<span class="site-nav-label" data-short="Madrid">Real Madrid</span>' in nav
    assert scan_labels([item.short for item in site_nav.NAV if item.short]) == []
    assert "opponent" not in str(site_nav.NAV) and "desk" not in str(site_nav.NAV)
    assert scan_labels([item.label for item in site_nav.NAV]) == []
    # Every icon is drawn in strokes, none a crest or an image (PR 3.1, 4.1).
    for item in site_nav.NAV:
        assert "<image" not in item.icon and "<text" not in item.icon and "href" not in \
            item.icon, item.key


def test_the_nav_lists_only_what_the_app_serves_and_links_its_first_route():
    # Re-pinned in wave P4 (the nav switch, ADR-0037): the five destinations of PR 3.1. The
    # builder (/lineup/builder) is in ALL_ROUTES, so the full set's Lineup opens it; until L4
    # serves it, both apps' Lineup opens the board (/lineup).
    full = NAV_LINK.findall(site_nav.nav_markup(None, ALL_ROUTES))
    assert [(href, key) for href, key, _ in full] == [
        ("/match-centre", "matches"), ("/competitions", "leagues"),
        ("/teams/86-real-madrid", "madrid"), ("/lineup/builder", "lineup"),
        ("/following", "following")]
    served = HOSTED_ROUTES | {"/competitions", "/teams/86-real-madrid", "/following"}
    hosted = NAV_LINK.findall(site_nav.nav_markup(None, served))
    assert [(href, key) for href, key, _ in hosted] == [
        ("/match-centre", "matches"), ("/competitions", "leagues"),
        ("/teams/86-real-madrid", "madrid"), ("/lineup", "lineup"),
        ("/following", "following")]
    # Before the season pages are served, each destination falls back to its next route.
    old = NAV_LINK.findall(site_nav.nav_markup(None, HOSTED_ROUTES))
    assert [(href, key) for href, key, _ in old] == [
        ("/match-centre", "matches"), ("/match-centre/leagues", "leagues"),
        ("/match-centre/scouting", "madrid"), ("/lineup", "lineup")]
    archive_only = NAV_LINK.findall(site_nav.nav_markup(None, {"/xi", "/player", "/"}))
    assert [(href, key) for href, key, _ in archive_only] == [
        ("/", "matches"), ("/player", "madrid"), ("/xi", "lineup")]
    assert NAV_LINK.findall(site_nav.nav_markup(None, set())) == []
    assert "aria-current" not in site_nav.nav_markup(None, ALL_ROUTES)


@pytest.mark.parametrize("key", sorted(k for k, s in site_nav.PAGES.items() if s.nav))
def test_one_destination_is_current_and_says_whether_its_link_is_this_page(key):
    spec = site_nav.PAGES[key]
    nav = site_nav.nav_markup(spec.nav, ALL_ROUTES, spec.key)
    marks = [(href, k, mark) for href, k, mark in NAV_LINK.findall(nav) if mark]
    assert len(marks) == 1 and marks[0][1] == spec.nav
    href = marks[0][0]
    opens_this_page = href in (spec.path, *spec.aliases)
    assert marks[0][2] == (' aria-current="page"' if opens_this_page else ' aria-current="true"')
    assert nav.replace(marks[0][2], "") == site_nav.nav_markup(None, ALL_ROUTES)


@pytest.mark.parametrize("missing", ["opponent", "desk", "", "Matches"])
def test_a_destination_that_does_not_exist_has_no_nav_position(missing):
    with pytest.raises(ValueError, match="not a destination"):
        site_nav.nav_markup(missing, ALL_ROUTES)


def test_the_season_chip_names_the_season_of_every_number():
    for day, label in ((date(2026, 11, 26), "2026/27"), (date(2026, 7, 1), "2026/27"),
                       (date(2026, 6, 30), "2025/26"), (date(2030, 1, 1), "2029/30")):
        assert site_nav.current_season(day) == label
    for month in range(1, 13):
        day = date(2026, month, 15)
        start = season_start(day)
        assert site_nav.current_season(day) == f"{start}/{str(start + 1)[-2:]}"
    today = date(2026, 11, 26)
    # Re-pinned in wave P4 (ADR-0037): the archive chip's league is a span of its own, which a
    # narrow phone hides (the header's search link needs its room at 320 px).
    chip = re.compile(r'<span class="season-chip" data-season="(\w+)"><span class="sr-only">'
                      r'Season </span>((?:[^<]|<span class="season-chip-more">[^<]*</span>)+)'
                      r'</span>')
    for spec in site_nav.PAGES.values():
        found = [(kind, re.sub(r"<[^>]+>", "", label)) for kind, label in chip.findall(
            site_nav.header_markup(spec, ALL_ROUTES, today=today))]
        expected = {"current": [("current", "2026/27")],
                    "archive": [("archive", "2017/18 archive · La Liga")], None: []}
        assert found == expected[spec.season], spec.key
    # A panel of a current-season page that draws from the archive says so itself: the lineup
    # studio's activity map, whose samples are archive matches. Its chip shows while one is
    # drawn and hides for a drawn role zone or the reader's own file.
    studio = (ROOT / "web" / "studio.html").read_text(encoding="utf-8")
    assert re.search(r'<span class="season-chip" data-season="archive" id="map-season" hidden'
                     r'\s*><span class="sr-only">Season </span>2017/18 archive</span', studio)
    script = (ROOT / "web" / "studio.js").read_text(encoding="utf-8")
    assert "$('map-season').hidden = role || !sample || Boolean(sample.imported);" in script


SEARCH_FORM = re.compile(
    r'<form class="site-search" role="search" action="/search" method="get" '
    r'data-search-suggest><label class="sr-only" for="site-search-q">([^<]+)</label>'
    r'<span class="site-search-field"><svg class="site-search-icon" [^>]*aria-hidden="true"'
    r'[^>]*>.*?</svg><input class="site-search-input" id="site-search-q" type="search" '
    r'name="q" maxlength="60" [^>]*></span></form>'
    r'<a href="/search" class="site-search-link"><svg class="site-search-icon" [^>]*'
    r'aria-hidden="true"[^>]*>.*?</svg><span class="sr-only">([^<]+)</span></a>'
    r'<script src="(/static/season/search\.js\?v=[0-9a-f]{8})" defer></script>')


def test_the_header_search_is_a_get_form_with_a_magnifier_and_a_hidden_label():
    # PR 3.2 (wave P3-A, ADR-0037): on every page but Search's own, where the app serves
    # /search: a GET form (it works without script) whose accessible name is a visually
    # hidden label, never a placeholder alone, beside a visible magnifier; the 44 px icon link
    # that opens /search where the header has no room for the field (a plain link, so the
    # crawl gate reaches Search from every page: G-10); and the suggestions' script, which
    # needs no other.
    today = date(2026, 11, 26)
    served = ALL_ROUTES | {"/search"}
    for spec in site_nav.PAGES.values():
        header = site_nav.header_markup(spec, served, today=today)
        found = SEARCH_FORM.findall(header)
        if spec.path == "/search":
            assert found == [] and "site-search" not in header, spec.key
            continue
        assert len(found) == 1, spec.key
        label, link, script = found[0]
        assert label == link == site_nav.SEARCH_LABEL == "Search clubs, players and leagues"
        assert script == site_nav.asset_url(site_nav.SEARCH_SCRIPT)
        # In the tools, before the season chip and the theme switch (PR 3.2's order).
        tools = header[header.index('<div class="site-tools">'):]
        order = [tools.index(part) for part in ("site-search", "season-chip", "theme-toggle")
                 if part in tools]
        assert order == sorted(order) and tools.startswith('<div class="site-tools"><form '
                                                           'class="site-search"'), spec.key
        # Without /search served, no field and no link that would lead to a 404.
        assert "site-search" not in site_nav.header_markup(spec, ALL_ROUTES - {"/search"},
                                                           today=today)
    assert scan_labels([site_nav.SEARCH_LABEL]) == []
    # The sheet shows the field from 1100 px (and between 641 and 960), the icon link from 961
    # to 1099 px and on a phone, the link 44 px square. Re-pinned in Phase V (C10, "Phase V
    # decisions"): the 961-1279 block keeps the icon; a later 1100-1279 block shows the field.
    sheet = (ROOT / "web" / "components.css").read_text(encoding="utf-8")
    for query in ("@media (min-width: 961px) and (max-width: 1279px) {",
                  "@media (max-width: 640px) {"):
        narrow = sheet.index(query)
        rules = sheet[narrow:sheet.index("}\n  }", narrow)]
        assert ".site-search {\n      display: none;" in rules, query
        assert ".site-search-link {\n      display: inline-grid;" in sheet[narrow:], query
    wide = sheet.index("@media (min-width: 1100px) and (max-width: 1279px) {")
    assert wide > sheet.index("@media (min-width: 961px) and (max-width: 1279px) {")
    rules = sheet[wide:sheet.index("}\n  }", wide)]
    assert ".site-search {\n      display: flex;" in rules
    link = sheet[sheet.index("  .site-search-link {"):]
    assert "width: var(--target-touch);" in link[:400] and "height: var(--target-touch);" in \
        link[:400]


def test_every_page_has_one_title_in_one_pattern():
    titles = {key: site_nav.title(spec) for key, spec in site_nav.PAGES.items()}
    # Re-pinned in wave P4 (the nav switch, ADR-0037): each page under its PR 3.1 destination.
    # Was: Table, Players and Squad & signings; "Lineup" is the board's name in its row
    # ("Lineup board", PR 3.1) now that the builder joins Lineup.
    assert titles == {
        "matches": "Matches · Galáctico", "table": "Table · Leagues · Galáctico",
        "scouting": "Goals by opponent · Real Madrid · Galáctico",
        "lineup": "Lineup board · Lineup · Galáctico",
        "player": "Player profiles · Real Madrid · Galáctico",
        "match": "Match reports · Matches · Galáctico",
        "xi": "Check against targets · Lineup · Galáctico",
        "squad": "Squad depth · Real Madrid · Galáctico",
        "transfer": "Signings · Real Madrid · Galáctico",
        "about": "About the numbers · Galáctico",
        # Re-pinned in wave P0 (PLAN P0-A, ADR-0037): the season pages. An entity page's view
        # hands over its own name ("Real Madrid").
        # Re-pinned in wave P1 (P1 root step, P0-A R4, ADR-0037): "matches" is the season
        # Matches page; the old board, kept for its old links, is "board".
        "board": "Matches · Galáctico", "season_match": "Match · Matches · Galáctico",
        "leagues": "Leagues · Galáctico",
        "competition": "Competition · Leagues · Galáctico", "team": "Club · Leagues · Galáctico",
        "madrid": "Real Madrid · Galáctico",
        "season_player": "Player · Real Madrid · Galáctico",
        "builder": "Lineup builder · Lineup · Galáctico", "search": "Search · Galáctico",
        "following": "Following · Galáctico"}
    assert scan_labels(list(titles.values())) == []
    for spec in site_nav.PAGES.values():
        head = site_nav.head_markup(spec)
        assert head.startswith(f"<title>{site_nav._e(titles[spec.key])}</title>")
        # The type above the fold: the text, the upright headings and the wordmark.
        assert re.findall(r'<link rel="preload" href="/static/assets/type/([\w-]+\.woff2)"',
                          head) == ["dm-sans.woff2", "barlow.woff2", "barlow-italic.woff2"]
        assert '<script src="/static/site.js"></script>' in head
        markup = (ROOT / "web" / spec.file).read_text(encoding="utf-8")
        assert "<title>" not in markup[:markup.index("</head>")], spec.file
    for name in site_nav.PRELOADED_FONTS:
        assert (ROOT / "web" / "assets" / "type" / name).exists()
    with pytest.raises(ValueError, match="writes the <title>"):
        site_nav.render("<head><title>x</title></head>" + "".join(site_nav.PLACEHOLDERS),
                        site_nav.PAGES["about"], ALL_ROUTES)


SUBNAV = re.compile(r'<a href="([^"]+)" data-page="(\w+)"((?: aria-current="page")?)>'
                    r'<span class="site-subnav-name">([^<]+)</span> '
                    r'<span class="site-subnav-season">([^<]+)</span></a>')


def test_a_destination_with_two_pages_lists_both_under_the_header():
    today = date(2026, 11, 26)
    # Re-pinned in wave P0 (PLAN P0-A, ADR-0037): Leagues, the Real Madrid page and the
    # builder join their destinations' rows once served; an entity page (no path) is never in
    # a row.
    # Re-pinned in wave P4 (the nav switch, PLAN B6, PR 3.1, ADR-0037): Matches: Matches and
    # Match reports; Leagues: the competitions and the table worked out from results (until
    # its 308, P-D3); Real Madrid: the club page, Goals by opponent and, locally, Player
    # profiles, Squad depth and Signings; Lineup: the builder (served from L4), the board and,
    # locally, Check against targets. Following has one page.
    expected = {
        "matches": [("/match-centre", "Matches", "2026/27"),
                    ("/match", "Match reports", "2017/18 archive")],
        "leagues": [("/competitions", "Leagues", "2026/27"),
                    ("/match-centre/leagues", "Table", "2026/27")],
        "madrid": [("/teams/86-real-madrid", "Real Madrid", "2026/27"),
                   ("/match-centre/scouting", "Goals by opponent", "2026/27"),
                   ("/player", "Player profiles", "2017/18 archive"),
                   ("/squad", "Squad depth", "2017/18 archive"),
                   ("/transfer", "Signings", "2017/18 archive")],
        "lineup": [("/lineup/builder", "Lineup builder", "2026/27"),
                   ("/lineup", "Lineup board", "2026/27"),
                   ("/xi", "Check against targets", "2017/18 archive")],
    }
    for spec in site_nav.PAGES.values():
        sub = site_nav.subnav_markup(spec, ALL_ROUTES, today=today)
        assert (sub in site_nav.header_markup(spec, ALL_ROUTES, today=today)) and (
            sub == "" or sub.endswith("</nav>"))
        if spec.nav not in expected:
            assert sub == "", spec.key
            continue
        links = SUBNAV.findall(sub)
        assert [(href, name, season) for href, _, _, name, season in links] == expected[spec.nav]
        assert [key for _, key, mark, _, _ in links if mark] == ([spec.key] if spec.path
                                                                 else [])
        label = next(item.label for item in site_nav.NAV if item.key == spec.nav)
        assert f'aria-label="{site_nav._e(label)} pages"' in sub
        assert scan_labels([name for *_, name, _ in links]) == []
    # A destination with one page the app serves has no second row: the hosted app.
    for spec in site_nav.PAGES.values():
        assert site_nav.subnav_markup(spec, HOSTED_ROUTES, today=today) == ""


def test_the_credits_are_the_provider_registrys():
    # Re-pinned in wave D1 (PLAN 4, D1-A): a credited source is PUBLIC or HOSTED_DISPLAY. A
    # hosted-display source is shown under its provider's own terms, which name no licence, so
    # its credit links the terms the posture was read from.
    hosted_tiers = (DataTier.PUBLIC, DataTier.HOSTED_DISPLAY)
    for key, source in site_nav.SOURCES.items():
        posture = PROVIDERS[key]
        assert posture.tier in hosted_tiers and posture.may_host_derived, key
        if posture.tier is DataTier.PUBLIC:
            assert source.licence in f"{posture.attribution} {posture.notes}", key
        else:
            assert source.licence_url == posture.terms_url, key
            assert not posture.may_redistribute and not posture.may_commit, key
        assert scan_labels([source.name, source.used_for, source.licence]) == [], key
    for spec in site_nav.PAGES.values():
        footer = site_nav.footer_markup(spec, ALL_ROUTES)
        for key in spec.sources:
            assert site_nav.SOURCES[key].licence in footer
        assert "SIL Open Font License" in footer
        assert footer.count('href="/about"') == (0 if spec.key == "about" else 1)
    for _, path in site_nav.FONTS:
        assert (ROOT / "web" / path.removeprefix("/static/")).exists()


def test_football_data_orgs_attribution_is_in_the_footer_exactly_where_its_data_is():
    # Wave P0 root step (PLAN P0-A R2, ADR-0037): PR 5.1 item 7 and football-data.org's terms
    # (7.1) want its credit verbatim in the footer of a page that shows its data; a reply's
    # sources narrow the page's credits, so the line follows them.
    assert PROVIDERS["football_data_org"].attribution == site_nav.FD_ATTRIBUTION
    line = f'<p class="site-footer-attribution">{site_nav.FD_ATTRIBUTION}</p>'
    spec = site_nav.PAGES["team"]
    with_fd = replace(spec, sources=("football_data_org", "wikipedia"))
    without = replace(spec, sources=("openfootball", "openligadb"))
    assert site_nav.footer_markup(with_fd, ALL_ROUTES).count(line) == 1
    assert site_nav.FD_ATTRIBUTION not in site_nav.footer_markup(without, ALL_ROUTES)
    assert scan_labels([site_nav.FD_ATTRIBUTION]) == []


def test_the_chrome_colour_is_the_header_token():
    tokens = (ROOT / "web" / "tokens.css").read_text(encoding="utf-8")
    primitive = dict(re.findall(r"(--c-[\w-]+): (#[0-9a-f]{6});", tokens))
    headers = re.findall(r"--header-bg: var\((--c-[\w-]+)\);", tokens)
    assert [primitive[name] for name in headers] == [
        site_nav.THEME_COLOURS["light"], site_nav.THEME_COLOURS["dark"],
        site_nav.THEME_COLOURS["dark"]]


def test_a_page_without_its_placeholders_is_refused():
    spec = site_nav.PAGES["about"]
    whole = "".join(site_nav.PLACEHOLDERS)
    assert "site-header" in site_nav.render(whole, spec, ALL_ROUTES)
    for placeholder in site_nav.PLACEHOLDERS:
        with pytest.raises(ValueError, match="not once"):
            site_nav.render(whole.replace(placeholder, ""), spec, ALL_ROUTES)
        with pytest.raises(ValueError, match="not once"):
            site_nav.render(whole + placeholder, spec, ALL_ROUTES)
    with pytest.raises(ValueError, match="exactly once"):
        site_nav.render(whole, spec, ALL_ROUTES, slots={"sections": "x"})


# ---------------------------------------------------------------- both apps


def _shell_of(html: str) -> dict:
    return {
        "skip": html.count('<a class="skip-link" href="#main"'),
        "header": html.count('<header class="site-header"'),
        "nav": re.findall(r'<nav class="site-nav" aria-label="Main">(.*?)</nav>', html, re.S),
        "footer": html.count('<footer class="site-footer"'),
        "main": html.count('<main id="main"'),
    }


def _pages_served(client) -> list[str]:
    served = site_nav.served_paths(client.app)
    return sorted(spec.path for spec in site_nav.PAGES.values() if spec.path in served)


@pytest.mark.parametrize("app", ["hosted", "local"])
def test_every_page_is_served_inside_the_shell_with_links_the_app_serves(app, request):
    client = request.getfixturevalue(app)
    served = site_nav.served_paths(client.app)
    pages = _pages_served(client)
    # Re-pinned in wave P0 (PLAN P0-A, ADR-0037): the season pages (web/season/) are served
    # from their own waves; each wave adds its paths here.
    # Re-pinned in wave P1 (PLAN P1-B, ADR-0037): Leagues (/competitions) is served on both;
    # Matches (/match-centre) is the season page (P1 root step, P0-A R4).
    # Re-pinned in wave P2 (PLAN P2-B, ADR-0037): Real Madrid's page (/teams/86-real-madrid)
    # is served on both.
    # Re-pinned in wave P3 (PLAN P3-A, P3-B, ADR-0037): Search (/search) and Following
    # (/following) are served on both.
    # Re-pinned in wave L3 (PLAN L3-A, ADR-0038): the lineup builder (/lineup/builder) is
    # served on both.
    assert set(pages) == ({"/match-centre", "/match-centre/leagues", "/match-centre/scouting",
                           "/lineup", "/about", "/competitions", "/teams/86-real-madrid",
                           "/search", "/following", "/lineup/builder"}
                          if app == "hosted"
                          else {spec.path for spec in site_nav.PAGES.values()
                                if spec.path and not spec.file.startswith("season/")}
                          | {"/match-centre", "/competitions", "/teams/86-real-madrid",
                             "/search", "/following", "/lineup/builder"})
    for path in [*pages, "/"]:
        reply = client.get(path)
        # Re-pinned in wave L3 (PLAN L3-A, ADR-0038): the builder picks from Wikipedia's squad
        # list, which this test's apps do not read, so it answers its designed 503 (REC 8.6),
        # inside the shell like every page.
        assert reply.status_code == (503 if path == "/lineup/builder" else 200), path
        assert reply.headers["content-type"].startswith("text/html")
        html = reply.text
        assert "<!--shell:" not in html and "<!--slot:" not in html, path
        parts = _shell_of(html)
        assert {k: v for k, v in parts.items() if k != "nav"} == {
            "skip": 1, "header": 1, "footer": 1, "main": 1}, path
        (nav,) = parts["nav"]
        links = NAV_LINK.findall(nav)
        assert [href for href, _, _ in links] == [
            next(h for h in item.hrefs if h in served) for item in site_nav.NAV
            if any(h in served for h in item.hrefs)]
        for href, _, _ in links:
            # Lineup opens the builder: its designed 503 here, as above (wave L3).
            assert client.get(href).status_code == (
                503 if href == "/lineup/builder" else 200), href
        current = [key for _, key, mark in links if mark]
        # Re-pinned in wave P3 (PLAN P3-A, PR 3.3, ADR-0037): Search is under no destination
        # (the header's form shows it), as About is.
        assert len(current) == (0 if path in ("/about", "/search") else 1), path
        # The new sheets load first, in layer order, before any sheet of the page.
        order = [html.index(f"/static/{name}") for name in ("tokens.css", "base.css",
                                                            "components.css")]
        assert order == sorted(order)
        first_old = min((m.start() for m in re.finditer(
            r'<link rel="stylesheet" href="/static/(?!tokens|base|components)|<style', html)),
            default=len(html))
        assert order[-1] < first_old, path
        assert scan_labels(shell.visible_text(html[:html.index("<main")])) == [], path
        assert scan_labels(shell.visible_text(html[html.rindex("</main>"):])) == [], path
    assert client.get("/static/tokens.css").status_code == 200
    assert client.get("/static/theme.js").status_code == 200
    assert client.get("/static/assets/favicon.svg").status_code == 200


def test_slash_is_matches_on_both_apps_and_old_links_keep_working(hosted, local):
    for client in (hosted, local):
        home = client.get("/")
        assert "<title>Matches · Galáctico</title>" in home.text
        assert 'data-nav="matches" aria-current="page"' in home.text
        # An old shared fixture link still opens the board, which reads its own query.
        assert "<title>Matches · Galáctico" in client.get("/?day=2026-09-01&match=x").text
        # Both moves are for good: permanent redirects that keep the method.
        demo = client.get("/match-centre/demo", follow_redirects=False)
        assert (demo.status_code, demo.headers["location"]) == (308, "/match-centre")
        for path in ("/match-centre", "/match-centre/leagues", "/match-centre/scouting",
                     "/lineup", "/about", "/match-centre?day=2026-09-01"):
            assert client.get(path).status_code == 200, path
    assert client.get("/static/matchroom-demo.html").status_code == 404
    # Player Lab moved to /player; an old link to / with a player or a view follows it there.
    moved = local.get("/?player=3359&view=compare", follow_redirects=False)
    assert moved.status_code == 308
    assert moved.headers["location"] == "/player?player=3359&view=compare"
    # Re-pinned in wave P4 (the nav switch, ADR-0037): Player profiles is Real Madrid's.
    assert "<title>Player profiles · Real Madrid · Galáctico</title>" in local.get(
        "/player").text
    for path in ("/match", "/xi", "/squad", "/transfer", "/match?id=2565907"):
        assert local.get(path).status_code == 200, path
    # The hosted app has no Player Lab: the same link opens Matches there, never a 404.
    # Re-pinned in wave P1 (PLAN P1-A): the Matches page sends a query it does not read to its
    # canonical address (308), where Matches opens.
    stays = hosted.get("/?player=3359", follow_redirects=False)
    assert (stays.status_code, stays.headers["location"]) == (308, "/")
    assert "<title>Matches · Galáctico" in hosted.get("/?player=3359").text
    assert hosted.get("/player").status_code == 404


def test_a_missing_page_is_the_sites_own_page_and_an_api_keeps_its_json(hosted):
    # S2 (ADR-0034): a browser gets a designed page with the shell and the ways on, never the
    # framework's JSON; an archive page on the hosted app says where the archive runs.
    browser = {"accept": "text/html,application/xhtml+xml"}
    for path, heading in (("/nope", "That page isn’t here"),
                          ("/player", "The 2017/18 archive isn’t on this site"),
                          ("/match?id=1", "The 2017/18 archive isn’t on this site")):
        reply = hosted.get(path, headers=browser)
        assert reply.status_code == 404 and reply.headers["content-type"].startswith("text/html")
        page = html.unescape(reply.text)
        assert f"<h1>{heading}</h1>" in page and '<header class="site-header"' in page
        assert "<title>Page not found · Galáctico</title>" in page
        # Re-pinned (H23): the ways on are the navigation the app serves, Players included
        # (was Matches, Table and Lineup only). Re-pinned in wave P4 (the nav switch,
        # ADR-0037): PR 3.1's five destinations. Re-pinned in wave L3 (PLAN L3-A, ADR-0038):
        # Lineup opens the builder, which the app now serves (B6, P-D13).
        assert re.findall(r'<a class="ui-btn[^"]*" href="([^"]+)"', page) == [
            "/match-centre", "/competitions", "/teams/86-real-madrid", "/lineup/builder",
            "/following"]
        assert page.count("ui-btn-primary") == 1
        assert '"detail"' not in page
        assert scan_labels(shell.visible_text(reply.text)) == []
    assert "runs only on a local install" in hosted.get("/squad", headers=browser).text
    # An API path, a static file or a client that does not ask for HTML keeps the JSON reply.
    for path, headers in (("/api/nope", browser), ("/static/nope.css", browser), ("/nope", {})):
        reply = hosted.get(path, headers=headers)
        assert reply.status_code == 404 and reply.json() == {"detail": "Not Found"}
    unknown = hosted.get("/api/match-centre/goal-scout/es", headers=browser)
    assert unknown.status_code == 404 and "La Liga" in unknown.json()["detail"]


def test_the_local_app_answers_a_missing_page_with_the_same_designed_page(local):
    # ADR-0034: the local app installs the hosted app's handler, so a mistyped address is the
    # site's page there too; its archive pages are served, so none of them is "not here".
    browser = {"accept": "text/html,application/xhtml+xml"}
    reply = local.get("/nope", headers=browser)
    assert reply.status_code == 404 and reply.headers["content-type"].startswith("text/html")
    page = html.unescape(reply.text)
    assert "<h1>That page isn’t here</h1>" in page and '<header class="site-header"' in page
    # Re-pinned in wave P4 (the nav switch, ADR-0037): PR 3.1's five destinations; the
    # archive's Squad depth is under Real Madrid now, not a destination of its own.
    # Re-pinned in wave L3 (PLAN L3-A, ADR-0038): Lineup opens the builder (B6, P-D13).
    assert re.findall(r'<a class="ui-btn[^"]*" href="([^"]+)"', page) == [
        "/match-centre", "/competitions", "/teams/86-real-madrid", "/lineup/builder",
        "/following"]
    assert scan_labels(shell.visible_text(reply.text)) == []
    for path, headers in (("/api/nope", browser), ("/static/nope.css", browser), ("/nope", {})):
        reply = local.get(path, headers=headers)
        assert reply.status_code == 404 and reply.json() == {"detail": "Not Found"}
    # A JSON 404 an API route raises keeps its own detail.
    assert local.get("/api/players/0", headers=browser).headers["content-type"].startswith(
        "application/json")


def test_about_the_numbers_lists_what_this_app_serves(hosted, local, monkeypatch):
    # The "Why only five?" section reads the construct registry, which reads only the built
    # bundle's regime; naming it lets the section render where no bundle is built (CI), as
    # test_docs_consistency does. Without it the section reads as unavailable, which is right
    # for a server without the archive but not what this test checks.
    from galactico.api import player_lab as api

    monkeypatch.setattr(api, "bundle", lambda: {"regime": "wyscout_event"})
    sections = re.compile(r'<section class="page-section about-section" id="([\w-]+)"')
    answer = re.compile(r'<p class="page-answer">([^<]*)</p>')
    hosted_page = hosted.get("/about").text
    # Re-pinned under ADR-0034 (S4): both apps explain how this season's numbers are gathered.
    # Re-pinned in wave P4 (PR 6.10, ADR-0037): and which source covers each competition
    # (PR 2.1's table, with PR 2.2's independence line); football-data.org's section shows
    # only on an app that reads it (tests/test_about_season.py), and these two read none.
    assert sections.findall(hosted_page) == ["this-season", "competitions", "sources"]
    # The hosted site serves no archive and no StatsBomb-derived analysis (R7).
    assert "StatsBomb" not in hosted_page and "Pappalardo" in hosted_page
    # It promises what it holds.
    said = ("How this season’s results, tables and goals are gathered, which source covers "
            "each competition and where every number comes from.")
    assert answer.findall(html.unescape(hosted_page)) == [said]
    assert "Results through" in hosted_page and "five games" in hosted_page
    assert "not affiliated with Real Madrid CF" in hosted_page
    local_page = local.get("/about").text
    assert sections.findall(local_page) == [
        "why-only-five", "evidence-classes", "verdicts", "not-measured", "this-season",
        "competitions", "sources"]
    assert answer.findall(html.unescape(local_page)) == [
        "Why only five measures are shown, what kind of number each one is, which claims have "
        "been tested and how they stand, what this site does not measure, how this season’s "
        "results, tables and goals are gathered, which source covers each competition and "
        "where every number comes from."]
    contents = re.search(r'<nav class="about-contents".*?</nav>', local_page, re.S).group(0)
    assert re.findall(r'href="#([\w-]+)"', contents) == sections.findall(local_page)
    # The sources table names every source the pages read; the one analysis formed from
    # another provider's data is named beside it, on the app that serves its page only.
    assert "formed from StatsBomb data" in local_page
    assert "A source that is not listed here is not used" not in local_page
    for page in (hosted_page, local_page):
        assert scan_labels(shell.visible_text(page)) == []
        assert page.count("<h1>") == 1
    # The archive sections are read where they are defined.
    for item in shell.NOT_MEASURED:
        assert item.reason in local_page
    for member in ("Observed", "Derived", "Estimated", "Predictive", "Optimized", "Heuristic",
                   "Experimental"):
        assert f"{member}</span>" in local_page
    assert local_page.count('data-verdict="RECORD_ONLY"') == 2
    assert 'href="/player"' in local_page
    # D5 (ADR-0035): each measure has the one plain name the pages print, from the served map;
    # the registry's label, which the research notes use, follows it where the two differ.
    from galactico.api.player_answers import MEASURE_NAMES

    shown = re.search(r'<section class="page-section about-section" id="why-only-five".*?'
                      r'</ul>', html.unescape(local_page), re.S).group(0)
    names = re.findall(r"<li><strong>([^<]+)\.</strong>", shown)
    assert names == list(MEASURE_NAMES.values())
    assert "<strong>Ball progression.</strong> “Progression” in the research notes." in shown
    assert "<strong>Chance creation.</strong> Creating" in shown


def _links(html: str) -> set[str]:
    return {href.split("#")[0] for href in re.findall(r'<a href="(/[^"?#]*)', html)}


@pytest.mark.parametrize("app", ["hosted", "local"])
def test_every_page_the_app_serves_is_reached_by_its_links_from_the_front_door(app, request):
    """A crawl of the served pages' own links, from ``/``: none is an island. Match reports and
    the XI check (the archive pages of Matches and Lineup) were reachable only from each other
    before the sub-navigation."""
    client = request.getfixturevalue(app)
    served = site_nav.served_paths(client.app)
    pages = {spec.path for spec in site_nav.PAGES.values() if spec.path in served}
    seen, queue = set(), ["/"]
    while queue:
        path = queue.pop()
        if path in seen or path not in served:
            continue
        seen.add(path)
        queue += sorted(_links(client.get(path).text) - seen)
    assert pages <= seen, sorted(pages - seen)
    # And each is at most two links from any other: its destination, then its row.
    for spec in site_nav.PAGES.values():
        if spec.path not in served or spec.nav is None:
            continue
        html = client.get(spec.path).text
        hop = _links(html)
        for other in pages - {spec.path}:
            if other in hop:
                continue
            assert any(other in _links(client.get(via).text) for via in hop if via in pages), (
                spec.path, other)


def test_about_says_so_when_the_archive_is_missing(monkeypatch, local):
    from fastapi import HTTPException

    from galactico.api import about, player_lab

    def missing():
        raise HTTPException(503, "profile artifacts not built")

    monkeypatch.setattr(player_lab.app.state, "about_sections",
                        about.sections(missing, note_base="https://example.org/"))
    page = local.get("/about").text
    assert about.UNAVAILABLE in page and "profile artifacts" not in page
    assert scan_labels(shell.visible_text(page)) == []


# ---------------------------------------------------------------- what a link shows, and /static


def test_every_page_carries_a_description_and_the_card_a_shared_link_shows(hosted):
    # H22: a shared table, lineup or match link previews with the page's own words.
    for spec in site_nav.PAGES.values():
        assert spec.description and scan_labels([spec.description]) == [], spec.key
        head = site_nav.head_markup(spec, url="https://example.test/x")
        assert f'<meta name="description" content="{site_nav._e(spec.description)}">' in head
        for prop in ("og:title", "og:description", "og:type", "og:site_name", "og:url"):
            assert f'<meta property="{prop}"' in head, (spec.key, prop)
    page = hosted.get("/match-centre/leagues").text
    assert page.count('<meta name="description"') == 1
    assert '<meta property="og:url" content="http://testserver/match-centre/leagues">' in page
    about = hosted.get("/about").text
    assert about.count('<meta name="description"') == 1
    # A route that has the server's sentence for the view hands it over.
    said = site_nav.head_markup(site_nav.PAGES["lineup"], description="This 4-3-3 keeps 10.")
    assert '<meta property="og:description" content="This 4-3-3 keeps 10.">' in said


HOSTED_STATIC_GONE = ("index.html", "xi.html", "match.html", "squad.html", "transfer.html",
                      "match-centre.html", "missing.html", "assets/statsbomb-logo.png",
                      "planning.js", "xi-extensions.js", "labs-shared.js", "labs.css")


def test_the_hosted_app_serves_under_static_only_what_its_pages_load(hosted, local):
    # R7-1, H32: no page template and no file of the archive pages under /static on the hosted
    # app; the shell serves every page.
    for path in HOSTED_STATIC_GONE:
        assert hosted.get(f"/static/{path}").status_code == 404, path
    loaded: set[str] = set()
    for path in ("/", "/match-centre/leagues", "/match-centre/scouting", "/lineup", "/about",
                 "/nope"):
        page = hosted.get(path, headers={"accept": "text/html"}).text
        loaded |= set(re.findall(r'(?:href|src)="/static/([^"#?]+)"', page))
    for script in [name for name in loaded if name.endswith(".js")]:
        text = (ROOT / "web" / script).read_text(encoding="utf-8")
        loaded |= {name for name in re.findall(r"from '\./([\w.-]+\.js)'", text)}
        loaded |= set(re.findall(r"/static/([\w./-]+\.\w+)", text))
    for name in sorted(loaded):
        assert hosted.get(f"/static/{name}").status_code == 200, name
    assert "assets/studio-kit.webp" in loaded and "goal-links.js" in loaded


def _shipped(path: str, patterns: list[str]) -> bool:
    return any(path == pattern or (pattern.endswith("/**") and path.startswith(pattern[:-2]))
               for pattern in patterns)


def test_the_hosted_bundle_ships_what_the_hosted_app_reads_and_no_archive_page(hosted):
    # R7-1 (ADR-0035): vercel.json ships the hosted pages, the files under /static they load
    # (assets.HOSTED) and the hosted package, and no archive page, archive script or the
    # StatsBomb logo. One brace list of plain paths and ``dir/**`` patterns, no nested braces.
    from galactico.match_centre.assets import HOSTED

    include = json.loads((ROOT / "vercel.json").read_text())["builds"][0]["config"][
        "includeFiles"]
    assert include.startswith("{") and include.endswith("}") and include.count("{") == 1
    patterns = include[1:-1].split(",")
    hosted_pages = {spec.file for spec in site_nav.PAGES.values()
                    if spec.path in site_nav.served_paths(hosted.app)}
    # Re-pinned in wave P1 (PLAN P1-B, ADR-0037): Leagues' page, shipped by web/season/**;
    # Matches is the season page, and the old board (its old links) still ships (P0-A R4).
    # Re-pinned in wave P2 (PLAN P2-B, ADR-0037): Real Madrid's page, shipped by web/season/**.
    # Re-pinned in wave P3 (PLAN P3-A, P3-B, ADR-0037): Search's and Following's pages.
    # Re-pinned in wave L3 (PLAN L3-A, ADR-0038): the lineup builder's page.
    assert hosted_pages == {"season/matches.html", "leagues.html", "scouting.html",
                            "studio.html", "about.html", "season/competitions.html",
                            "season/team.html", "season/search.html", "season/following.html",
                            "season/builder.html"}
    board = site_nav.PAGES["board"].file
    for name in sorted(hosted_pages | {board, site_nav.MISSING.file} | set(HOSTED)):
        assert _shipped(f"web/{name}", patterns), name
    for module in [*(ROOT / "galactico" / "match_centre").rglob("*.py"),
                   *(ROOT / "galactico" / "providers").rglob("*.py"),
                   ROOT / "galactico" / "__init__.py", ROOT / "galactico" / "site_nav.py"]:
        assert _shipped(module.relative_to(ROOT).as_posix(), patterns), module
    for name in ("index.html", "xi.html", "match.html", "squad.html", "transfer.html",
                 "assets/statsbomb-logo.png", "planning.js", "xi-extensions.js",
                 "labs-shared.js", "labs.css", "player-lab.css"):
        assert not _shipped(f"web/{name}", patterns), name


def test_the_local_app_serves_no_page_template_under_static(local):
    # H32 on the full app (ADR-0035): every page is served through the shell, so a template
    # asked for under /static is a 404 there too; the sheets, scripts and images still load.
    for path in ("index.html", "xi.html", "match.html", "squad.html", "transfer.html",
                 "match-centre.html", "studio.html", "missing.html", "about.html", "INDEX.HTML"):
        assert local.get(f"/static/{path}").status_code == 404, path
    for path in ("tokens.css", "labs.css", "planning.js", "xi-extensions.js", "site.js",
                 "assets/statsbomb-logo.png", "assets/favicon.svg"):
        assert local.get(f"/static/{path}").status_code == 200, path
