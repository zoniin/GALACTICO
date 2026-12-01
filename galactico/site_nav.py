"""The site shell, written once and filled into every page by the app that serves it.

Claim: the skip link, the header (wordmark, navigation, search, season chip, theme switch), the
phone
tab bar and the footer ("About the numbers" and the data credits of the page) of every HTML
page have one definition, here. A page file carries three placeholders, ``<!--shell:head-->``,
``<!--shell:header-->`` and ``<!--shell:footer-->``; ``page`` reads the file and fills them.
Both apps serve their pages through it: the full local app (``galactico.api.player_lab``)
and the hosted one (``galactico.match_centre.public``).

The navigation is deployment-aware. It lists a destination only when the serving app
registers one of its routes, and links to the first of them that it registers, so a link to
a page that does not exist is never drawn (it would be a 404). Five destinations, in this
order everywhere (PR 3.1, ADR-0037): Matches, Leagues, Real Madrid, Lineup, Following. Exactly
one carries ``aria-current``: ``page`` when its link is the page shown, ``true`` when the page
shown is another page of that destination.

A destination with more than one page the app serves (Matches: the season page and the
archive match reports; Leagues: the competitions and the table worked out from results; Real
Madrid: the club page, Goals by opponent and, locally, the archive's Player profiles, Squad
depth and Signings; Lineup) gets a second row under the header, the sub-navigation: every such
page, named and labelled with its season, the one shown marked ``aria-current="page"``. So
every page the app serves is one or two links from any other.

The season chip says which season every number on the page comes from: the current season
("2026/27") on the current-season pages, "2017/18 archive · La Liga" on the archive pages. A
panel of a current-season page that draws from the archive carries its own chip (the lineup
studio's activity map); the page's chip speaks for the rest.

Every page's ``<title>`` is written here, in one pattern: "<page> · <destination> ·
Galáctico", or "<destination> · Galáctico" where the page is named as its destination.

Every served page loads the shell's sheets and scripts at content-versioned addresses
(``/static/tokens.css?v=<sha8>``), and a page file names its own as ``<!--asset:name-->``,
which ``page`` fills the same way; the version is the file's content hash, computed once per
content, so the address changes exactly when the file does and ``assets.Assets`` may let
browsers keep it for a year. ``page`` keeps each page file's text and ``served_paths`` keeps
the app's answer (on ``app.state``), each until the file or the routes change.

Non-claim: the shell writes no football sentence and reads no data. The "About the numbers"
page is assembled here from sections the serving app hands over (``app.state.about_sections``)
and from the data credits below; the shell writes none of their content.

Dependency-free on purpose: standard library only, importing nothing from ``galactico``, so
the hosted function can ship this one file (``vercel.json`` ``includeFiles``).
"""

from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

__all__ = [
    "ARCHIVE_SEASON",
    "BRAND",
    "NAV",
    "PAGES",
    "PLACEHOLDERS",
    "SOURCES",
    "THEME_COLOURS",
    "NavItem",
    "Page",
    "Section",
    "Source",
    "MISSING",
    "ENTITY_MISSING",
    "FD_ATTRIBUTION",
    "about",
    "asset_url",
    "asset_version",
    "current_season",
    "footer_markup",
    "head_markup",
    "header_markup",
    "search_markup",
    "SEARCH_LABEL",
    "SEARCH_PATH",
    "SEARCH_SCRIPT",
    "nav_markup",
    "not_found",
    "page",
    "render",
    "served_paths",
    "sources_section",
    "subnav_markup",
    "title",
]

WEB = Path(__file__).resolve().parent.parent / "web"
BRAND = "Galáctico"
ARCHIVE_SEASON = "2017/18 archive · La Liga"
ARCHIVE_SHORT = "2017/18 archive"
"""The archive's season where the league goes without saying: the sub-navigation."""

PLACEHOLDERS = ("<!--shell:head-->", "<!--shell:header-->", "<!--shell:footer-->")
"""Each page file holds each of these exactly once."""

THEME_COLOURS = {"light": "#151937", "dark": "#161a2e"}
"""The browser chrome colour per theme: tokens.css's --header-bg, which a test holds equal."""

_ICON = ('<svg class="site-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
         'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
         'aria-hidden="true" focusable="false">{}</svg>')


@dataclass(frozen=True)
class NavItem:
    """One destination. ``hrefs`` in preference order: the first the app serves is the link.
    ``short`` is the label the phone tab bar shows where the full one would wrap."""

    key: str
    label: str
    hrefs: tuple[str, ...]
    icon: str
    short: str | None = None


NAV: tuple[NavItem, ...] = (
    NavItem("matches", "Matches", ("/match-centre", "/"),
            '<circle cx="12" cy="12" r="9"/><path d="M12 7.5l4 2.9-1.5 4.6h-5L8 10.4z"/>'),
    NavItem("leagues", "Leagues", ("/competitions", "/match-centre/leagues"),
            '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M9 4v16"/>'),
    # A plate outline with "RM" drawn as strokes: never a crest (PR 3.1, 4.1).
    NavItem("madrid", "Real Madrid", ("/teams/86-real-madrid", "/match-centre/scouting",
                                      "/player"),
            '<rect x="3" y="3" width="18" height="18" rx="5"/><g stroke-width="1.5">'
            '<path d="M6.6 15.5V8.5h2.3a2 2 0 0 1 0 4H6.6M8.9 12.5l2 3"/>'
            '<path d="M12.9 15.5V8.5l2.4 3.6 2.4-3.6v7"/></g>', "Madrid"),
    NavItem("lineup", "Lineup", ("/lineup/builder", "/lineup", "/xi"),
            '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 12h18"/>'
            '<circle cx="12" cy="12" r="3"/>'),
    NavItem("following", "Following", ("/following",),
            '<path d="M12 3.6l2.55 5.17 5.7.83-4.13 4.02.98 5.68L12 16.62l-5.1 2.68.98-5.68'
            '-4.13-4.02 5.7-.83z"/>'),
)
"""The five destinations, in the one order every page shows them (PR 3.1; switched once, in
wave P4, under ADR-0037: Table became Leagues, Players became Real Madrid, Squad & signings left
the bar for Real Madrid's sub-navigation, and Following joined it)."""


@dataclass(frozen=True)
class Source:
    """A data source a page reads, as its credit line prints it."""

    key: str
    name: str
    used_for: str
    licence: str
    licence_url: str
    url: str


SOURCES: dict[str, Source] = {source.key: source for source in (
    Source("openfootball", "OpenFootball", "Fixtures, results and league tables, 2026/27",
           "CC0 1.0", "https://github.com/openfootball/football.json/blob/master/LICENSE.md",
           "https://github.com/openfootball/football.json"),
    Source("openligadb", "OpenLigaDB",
           "Champions League fixtures and results, missing Bundesliga and Premier League "
           "results, and goal reports, 2026/27",
           "ODbL 1.0", "https://opendatacommons.org/licenses/odbl/1-0/",
           "https://www.openligadb.de/"),
    Source("wikipedia", "Wikipedia contributors", "Squad, appearances and goals, 2026/27",
           "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/",
           "https://en.wikipedia.org/"),
    Source("pappalardo", "Pappalardo et al. / Wyscout", "Match events, 2017/18 archive",
           "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/",
           "https://doi.org/10.6084/m9.figshare.c.4415000"),
    Source("football_data_org", "football-data.org",
           "Fixtures, results, tables, squads and scorers, 2026/27", "football-data.org terms",
           "https://www.football-data.org/client/register", "https://www.football-data.org/"),
    Source("wikidata", "Wikidata", "Height and place of birth of Real Madrid players",
           "CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/",
           "https://www.wikidata.org/"),
)}
"""The hostable sources the pages read. Their licences are the provider registry's
(``galactico.providers.base.PROVIDERS``); a test holds the two equal. A source here is
credited only where a page names it in ``Page.sources``, so an entry no page names yet is
printed nowhere."""

FD_ATTRIBUTION = "Football data provided by the Football-Data.org API"
"""football-data.org's terms (7.1): its credit, verbatim, in the footer of every page whose
reply used its data (PR 5.1 item 7). A test holds it equal to the provider registry's."""

FONTS = (("DM Sans", "/static/assets/type/dmsans-OFL.txt"),
         ("Barlow Condensed", "/static/assets/type/barlowcondensed-OFL.txt"))


@dataclass(frozen=True)
class Page:
    """One HTML page: its file, the routes that serve it, its destination, its season and its
    name, which its title and the sub-navigation print."""

    key: str
    file: str
    path: str
    nav: str | None
    season: str | None
    name: str
    sources: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    description: str = ""
    pattern: str | None = None
    """An entity page's route ("/teams/{key}"), where one page file serves many addresses;
    ``path`` stays its landing or index path. ``None`` for a page at one address."""
    article: tuple[str, str, str | None] | None = None
    """Where the page credits Wikipedia and the season article was read: its title, its link
    (the revision's permanent link where known) and the Madrid day of its last edit, which the
    footer's credit names (CC BY-SA; PLAN 1.5 #6, V1-A2-07)."""


PAGES: dict[str, Page] = {item.key: item for item in (
    # The season pages (PLAN P0-A), each served by its group's wave (P1 to P3, the builder in
    # L3), under the destinations of PR 3.1 since the navigation switch (P4, ADR-0037). An
    # entity page (``pattern``) has no landing path of its own (``""``): it is never a
    # sub-navigation item, and its view hands over its name, its sources, its canonical
    # address and, where it depends on the entity, its destination (a Real Madrid player is
    # Real Madrid's, another club's player Leagues'). The season Matches page is served at /
    # and /match-centre (P1-A).
    Page("matches", "season/matches.html", "/match-centre", "matches", "current", "Matches",
         ("openfootball", "openligadb"), aliases=("/",),
         description="Each day’s fixtures and results in every competition this site reads, "
                     "Real Madrid’s first."),
    # The old board (match-centre.html): kept for its old links (``?match=``) and, with the
    # private feed mounted, ``?source=api_football`` (B9). It has no address of its own.
    Page("board", "match-centre.html", "", "matches", "current", "Matches",
         ("openfootball", "openligadb"),
         description="Real Madrid’s latest result and next match, and each day’s fixtures "
                     "and results in six competitions this season."),
    Page("season_match", "season/match.html", "", "matches", "current", "Match",
         pattern="/matches/{key}",
         description="One match: its result or kick-off, the goals the sources name, the "
                     "table and the head-to-head."),
    Page("leagues", "season/competitions.html", "/competitions", "leagues", "current",
         "Leagues",
         description="Every competition this site reads this season, Real Madrid’s first."),
    Page("competition", "season/competition.html", "", "leagues", "current", "Competition",
         pattern="/competitions/{slug}",
         description="A competition this season: its table, matches, goals and clubs."),
    Page("team", "season/team.html", "", "leagues", "current", "Club", pattern="/teams/{key}",
         description="A club this season: its matches, squad and season, from the sources "
                     "this site reads."),
    # The table worked out from the free feeds' results: it answers as before, with "Open La
    # Liga" in its actions, until its own ADR moves it (P-D3).
    Page("table", "leagues.html", "/match-centre/leagues", "leagues", "current", "Table",
         ("openfootball", "openligadb"),
         description="This season’s league tables, worked out from the reported results: "
                     "La Liga, the Champions League, the Premier League, the Bundesliga, "
                     "Serie A and Ligue 1."),
    # Real Madrid's club page is the team page at its one address (B6: the Real Madrid
    # destination's first link), so the navigation marks it as the page shown.
    Page("madrid", "season/team.html", "/teams/86-real-madrid", "madrid", "current",
         "Real Madrid",
         description="Real Madrid this season: matches, squad, goals, appearances and "
                     "transfers."),
    Page("season_player", "season/player.html", "", "madrid", "current", "Player",
         pattern="/players/{key}",
         description="A player this season: his club, position, goals and the matches he "
                     "was named for."),
    Page("scouting", "scouting.html", "/match-centre/scouting", "madrid", "current",
         "Goals by opponent", ("openligadb", "openfootball", "wikipedia"),
         description="Who scores for Real Madrid this season, and against which opponents."),
    Page("builder", "season/builder.html", "/lineup/builder", "lineup", "current",
         "Lineup builder",
         description="Real Madrid’s XI against an opponent, picked by criteria you set and "
                     "can change."),
    Page("lineup", "studio.html", "/lineup", "lineup", "current", "Lineup board",
         ("wikipedia", "openligadb", "openfootball", "pappalardo"),
         description="Real Madrid’s XI by most appearances this season, on a board you can "
                     "change and share."),
    Page("player", "index.html", "/player", "madrid", "archive", "Player profiles",
         ("pappalardo",),
         description="Player profiles from the 2017/18 La Liga archive: each measure as a "
                     "percentile among players in the same position."),
    Page("match", "match.html", "/match", "matches", "archive", "Match reports",
         ("pappalardo",),
         description="Match reports from the 2017/18 La Liga archive: lineups, goals and key "
                     "moments."),
    Page("xi", "xi.html", "/xi", "lineup", "archive", "Check against targets", ("pappalardo",),
         description="Check a Real Madrid XI against targets you set, from the 2017/18 La Liga "
                     "archive."),
    Page("squad", "squad.html", "/squad", "madrid", "archive", "Squad depth", ("pappalardo",),
         description="Where is Real Madrid’s cover thin? Squad depth by position, from the "
                     "2017/18 La Liga archive."),
    Page("transfer", "transfer.html", "/transfer", "madrid", "archive", "Signings",
         ("pappalardo",),
         description="Who could fill a position in Real Madrid’s squad, from the 2017/18 La "
                     "Liga archive."),
    Page("search", "season/search.html", "/search", None, "current", "Search",
         description="Search the clubs, players and competitions this site reads."),
    Page("following", "season/following.html", "/following", "following", "current",
         "Following",
         description="The clubs, players and matches you follow, kept on this device."),
    Page("about", "about.html", "/about", None, None, "About the numbers",
         description="How every number on this site is gathered, and where it comes from."),
)}
"""Every page the apps serve through the shell, the current season's first within a
destination (the sub-navigation's order). ``/`` serves the Matches page."""

_NAV_KEYS = frozenset(item.key for item in NAV)
_SEASONS = frozenset({"current", "archive"})
for _page in PAGES.values():
    if _page.nav is not None and _page.nav not in _NAV_KEYS:
        raise ValueError(f"{_page.key}: {_page.nav!r} is not a destination")
    if _page.season is not None and _page.season not in _SEASONS:
        raise ValueError(f"{_page.key}: {_page.season!r} is not a season kind")
    if not set(_page.sources) <= set(SOURCES):
        raise ValueError(f"{_page.key}: an unknown source in {_page.sources}")
del _page

_PAGE_AT: dict[str, str] = {path: spec.key for spec in PAGES.values()
                            for path in (spec.path, *spec.aliases)}


def _e(value: str) -> str:
    return html.escape(value, quote=True)


def _serves(app: Any, path: str) -> bool:
    # Asked the way a request asks: each route of the app matches a GET scope for the path.
    # An included router is matched through, whatever form the framework keeps it in.
    scope = {"type": "http", "method": "GET", "path": path, "root_path": "",
             "query_string": b"", "headers": []}
    for route in getattr(app, "routes", ()):
        matches = getattr(route, "matches", None)
        if matches is not None and getattr(matches(scope)[0], "name", None) == "FULL":
            return True
    return False


_SERVED = "shell_served_paths"
"""Where ``served_paths`` keeps its answer on ``app.state``."""


def served_paths(app: Any) -> frozenset[str]:
    """The paths of the shell's pages and links that ``app`` answers a GET for.

    Asked once per set of routes: the answer is kept on ``app.state`` with the routes it was
    worked out from, and worked out again only when a route is added or removed."""
    routes = tuple(getattr(app, "routes", ()))
    state = getattr(app, "state", None)
    stamp = tuple(id(route) for route in routes)
    known = getattr(state, _SERVED, None) if state is not None else None
    if known is not None and known[0] == stamp:
        return known[1]
    wanted = {href for item in NAV for href in item.hrefs} | set(_PAGE_AT)
    found = frozenset(path for path in wanted if _serves(app, path))
    if state is not None:
        setattr(state, _SERVED, (stamp, found))
    return found


def current_season(today: date) -> str:
    """"2026/27" for any day from 1 July 2026 to 30 June 2027.

    The rule of ``galactico.match_centre.openfootball.season_start``; a test holds them equal.
    """
    start = today.year if today.month >= 7 else today.year - 1
    return f"{start}/{(start + 1) % 100:02d}"


def _season_label(kind: str | None, today: date, *, short: bool = False) -> str | None:
    if kind == "current":
        return current_season(today)
    if kind == "archive":
        return ARCHIVE_SHORT if short else ARCHIVE_SEASON
    return None


def title(spec: Page) -> str:
    """The page's ``<title>``: "<page> · <destination> · Galáctico"."""
    destination = next((item.label for item in NAV if item.key == spec.nav), None)
    parts = [spec.name] if destination in (None, spec.name) else [spec.name, destination]
    return " · ".join([*parts, BRAND])


def _link(item: NavItem, routes: Collection[str]) -> str | None:
    return next((href for href in item.hrefs if href in routes), None)


def nav_markup(current: str | None, routes: Collection[str], shown: str | None = None) -> str:
    """The ``<nav>`` of the header, which is the tab bar on a phone.

    ``current`` is a destination key or ``None``. ``shown`` is the key of the page shown: the
    current destination is marked ``aria-current="page"`` when its link opens that page, and
    ``"true"`` when it opens another page of the destination. A destination the app does not
    serve is left out, and an unknown ``current`` raises.
    """
    if current is not None and current not in _NAV_KEYS:
        raise ValueError(f"{current!r} is not a destination; destinations are "
                         f"{[item.key for item in NAV]}")
    links: list[str] = []
    for item in NAV:
        href = _link(item, routes)
        if href is None:
            continue
        mark = ""
        # The tab bar's short label is drawn by the sheet; the link is still named in full.
        short = f' data-short="{_e(item.short)}"' if item.short else ""
        if item.key == current:
            here = shown is not None and _PAGE_AT.get(href) == shown
            mark = ' aria-current="page"' if here else ' aria-current="true"'
        links.append(f'<a href="{_e(href)}" data-nav="{item.key}"{mark}>'
                     f'{_ICON.format(item.icon)}<span class="site-nav-label"{short}>'
                     f'{_e(item.label)}</span></a>')
    return f'<nav class="site-nav" aria-label="Main">{"".join(links)}</nav>'


_THEME_ICON = ('<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">'
               '<circle cx="10" cy="10" r="7.2" fill="none" stroke="currentColor" '
               'stroke-width="1.6"/><path class="theme-toggle-half" '
               'd="M10 2.8a7.2 7.2 0 0 1 0 14.4z" fill="currentColor"/></svg>')


_CURRENT = ' aria-current="page"'


def subnav_markup(spec: Page, routes: Collection[str], *, today: date | None = None) -> str:
    """The pages of the shown page's destination that the app serves, when there are two or
    more: each named, with its season, the one shown marked ``aria-current="page"``."""
    if spec.nav is None:
        return ""
    pages = [other for other in PAGES.values() if other.nav == spec.nav and other.path in routes]
    if len(pages) < 2:
        return ""
    today = today or datetime.now(UTC).date()
    label = next(item.label for item in NAV if item.key == spec.nav)
    links = "".join(
        f'<a href="{_e(other.path)}" data-page="{other.key}"'
        f'{_CURRENT if other.key == spec.key else ""}>'
        f'<span class="site-subnav-name">{_e(other.name)}</span> <span class="site-subnav-season">'
        f'{_e(_season_label(other.season, today, short=True) or "")}</span></a>'
        for other in pages)
    return (f'<nav class="site-subnav" aria-label="{_e(label)} pages" data-shell>'
            f'<div class="site-frame site-subnav-inner ui-strip">{links}</div></nav>')


SEARCH_PATH = "/search"
SEARCH_LABEL = "Search clubs, players and leagues"
"""The header search's accessible name (PR 3.2), a visually hidden label, never a placeholder
alone; the Search page's field has the same (a test holds them equal)."""
SEARCH_LIMIT = 60
"""The longest search the Search page reads (its address keeps 60 characters at most)."""
_MAGNIFIER = ('<svg class="site-search-icon" viewBox="0 0 20 20" aria-hidden="true" '
              'focusable="false"><circle cx="8.6" cy="8.6" r="5.6"/><path d="M12.8 12.8 17 17"/>'
              '</svg>')


SEARCH_SCRIPT = "season/search.js"
"""The suggestions under a search field (PR 3.2, 6.7): the header loads it on every page whose
header holds the field; it needs no other script."""


def search_markup(spec: Page, routes: Collection[str]) -> str:
    """The header's search (PR 3.2), where the app serves the Search page and the page shown
    is not it (its own field is the page's): a GET form to ``/search`` (it works without
    script) with a visible magnifier and a visually hidden label, the suggestions script
    (``SEARCH_SCRIPT``, deferred), and the icon button that opens ``/search`` where the header
    has no room for the field (960 to 1279 px, and a phone). The sheet shows one or the other
    by width."""
    if SEARCH_PATH not in routes or spec.path == SEARCH_PATH:
        return ""
    try:
        script = f'<script src="{_e(asset_url(SEARCH_SCRIPT))}" defer></script>'
    except ValueError:
        script = ""
    return (
        f'<form class="site-search" role="search" action="{SEARCH_PATH}" method="get" '
        'data-search-suggest><label class="sr-only" for="site-search-q">'
        f'{_e(SEARCH_LABEL)}</label><span class="site-search-field">{_MAGNIFIER}'
        '<input class="site-search-input" id="site-search-q" type="search" name="q" '
        f'maxlength="{SEARCH_LIMIT}" autocomplete="off" spellcheck="false" '
        'enterkeyhint="search" placeholder="Search"></span></form>'
        f'<a href="{SEARCH_PATH}" class="site-search-link">{_MAGNIFIER}'
        f'<span class="sr-only">{_e(SEARCH_LABEL)}</span></a>{script}'
    )


def header_markup(spec: Page, routes: Collection[str], *, today: date | None = None) -> str:
    """The skip link, the header (wordmark, navigation, search, season chip and theme switch)
    and, under it, the sub-navigation of the destination shown."""
    today = today or datetime.now(UTC).date()
    home = "/" if "/" in routes else next(
        (href for item in NAV if (href := _link(item, routes))), "/")
    season = _season_label(spec.season, today)
    chip = ""
    if season is not None:
        label = _e(season)
        if spec.season == "archive" and season.startswith(ARCHIVE_SHORT):
            # The league after the archive's season gives way on a narrow phone, where the
            # header holds the mark, the search, the chip and the theme switch on one line.
            label = (f'{_e(ARCHIVE_SHORT)}<span class="season-chip-more">'
                     f'{_e(season[len(ARCHIVE_SHORT):])}</span>')
        chip = (f'<span class="season-chip" data-season="{spec.season}">'
                f'<span class="sr-only">Season </span>{label}</span>')
    return (
        '<a class="skip-link" href="#main" data-shell>Skip to content</a>'
        '<header class="site-header" data-shell><div class="site-frame site-header-inner">'
        f'<a class="wordmark" href="{_e(home)}"><span class="wordmark-g" aria-hidden="true">G'
        f'</span><span class="wordmark-text">{_e(BRAND)}</span></a>'
        f'{nav_markup(spec.nav, routes, spec.key)}'
        f'<div class="site-tools">{search_markup(spec, routes)}{chip}'
        '<button type="button" class="theme-toggle" data-theme-toggle aria-pressed="false" '
        f'title="Dark theme" hidden>{_THEME_ICON}<span class="sr-only">Dark theme</span>'
        '</button></div></div></header>'
        f'{subnav_markup(spec, routes, today=today)}'
    )


def _credit(source: Source, article: tuple[str, str, str | None] | None = None) -> str:
    licence = f'(<a href="{_e(source.licence_url)}">{_e(source.licence)}</a>)'
    if source.key == "wikipedia" and article is not None:
        title, url, edited = article
        when = f", last edited {_e(edited)}" if edited else ""
        return (f'<a href="{_e(source.url)}">{_e(source.name)}</a>: <a href="{_e(url)}">'
                f"{_e(title)}</a> (tables sourced from FBref){when} {licence}")
    return f'<a href="{_e(source.url)}">{_e(source.name)}</a> {licence}'


def article_credit(request: Any) -> tuple[str, str, str | None] | None:
    """The season article the app's catalogue last read, as the footer credits it (title,
    link, the Madrid day of its edit): the catalogue's ``article_credit``, where it has one."""
    catalog = getattr(getattr(getattr(request, "app", None), "state", None), "catalog", None)
    found = getattr(catalog, "article_credit", None)
    return found() if callable(found) else None


def footer_markup(spec: Page, routes: Collection[str]) -> str:
    """The footer: "About the numbers", the page's data credits (with football-data.org's
    attribution where it is one of them) and the type credit."""
    about = PAGES["about"].path
    links = (f'<ul class="site-footer-links"><li><a href="{about}">About the numbers</a></li></ul>'
             if about in routes and spec.key != "about" else "")
    credits = ""
    if spec.sources:
        credits = ("<p>Data: " + " · ".join(_credit(SOURCES[key], spec.article)
                                             for key in spec.sources) + ".</p>")
        if "football_data_org" in spec.sources:
            credits += f'<p class="site-footer-attribution">{FD_ATTRIBUTION}</p>'
    fonts = " and ".join(f'{_e(name)} (<a href="{_e(url)}">SIL Open Font License</a>)'
                         for name, url in FONTS)
    return ('<footer class="site-footer" data-shell><div class="site-frame site-footer-inner">'
            f'{links}{credits}<p>Type: {fonts}.</p></div></footer>')


PRELOADED_FONTS = ("dm-sans.woff2", "barlow.woff2", "barlow-italic.woff2")
"""The type above the fold of every page: the text, the headings and the wordmark. Preloaded
at the plain address base.css's ``@font-face`` rules load them from, so each is fetched once."""

SHELL_SHEETS = ("tokens.css", "base.css", "components.css")
"""The shell's sheets, in layer order, before any sheet of the page."""
SHELL_SCRIPTS = ("theme.js", "site.js")

_VERSIONS: dict[Path, tuple[tuple[int, int], str]] = {}


def asset_version(path: Path) -> str | None:
    """The first eight hex digits of the SHA-256 of the file's bytes, or ``None`` where there
    is no such file. Worked out once per content: the file is read again only when its size or
    modification time changes."""
    try:
        stat = path.stat()
    except OSError:
        return None
    stamp = (stat.st_mtime_ns, stat.st_size)
    known = _VERSIONS.get(path)
    if known is not None and known[0] == stamp:
        return known[1]
    try:
        version = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
    except OSError:
        return None
    _VERSIONS[path] = (stamp, version)
    return version


_ASSET_NAME = re.compile(r"[A-Za-z0-9_-]+(?:[./][A-Za-z0-9_-]+)*")


def asset_url(name: str, *, web: Path = WEB) -> str:
    """The address a page loads ``name`` (a path under ``web/``) at: ``/static/<name>?v=<sha8>``.

    Raises ``ValueError`` for a name that is not a plain relative path, or a file that is not
    there: a page that names a missing sheet is a mistake to catch, not to serve."""
    if not _ASSET_NAME.fullmatch(name) or ".." in name.split("/"):
        raise ValueError(f"{name!r} is not a plain path under web/")
    version = asset_version(web / name)
    if version is None:
        raise ValueError(f"web/{name} does not exist")
    return f"/static/{name}?v={version}"


def _static(name: str, versioned: bool) -> str:
    return asset_url(name) if versioned else f"/static/{name}"


def head_markup(spec: Page, *, description: str | None = None, url: str | None = None,
                canonical: str | None = None, versioned: bool = False) -> str:
    """What every page loads before its own sheets: its title, its description and the card a
    shared link shows (Open Graph), the type above the fold, the three sheets in layer order,
    the theme switch and the site script, the icon and the chrome colour per theme.

    ``description`` is the page's own (``Page.description``) unless the route hands over the
    server's sentence for the view a link opens (a shared lineup, a match); ``url`` is the
    address asked for. ``canonical`` is the page's one address where several reach it: it is
    written as ``<link rel="canonical">`` and is the card's ``og:url``. ``versioned`` writes
    the sheets, the scripts and the icon at their content-versioned addresses (``asset_url``),
    as every served page does; the type stays at the address its sheet loads it from."""
    fonts = "".join(f'<link rel="preload" href="/static/assets/type/{name}" as="font" '
                    'type="font/woff2" crossorigin>' for name in PRELOADED_FONTS)
    said = description or spec.description
    shared = canonical or url
    card = ""
    if said:
        card = (f'<meta name="description" content="{_e(said)}">'
                '<meta property="og:type" content="website">'
                f'<meta property="og:site_name" content="{_e(BRAND)}">'
                f'<meta property="og:title" content="{_e(title(spec))}">'
                f'<meta property="og:description" content="{_e(said)}">')
        if shared:
            card += f'<meta property="og:url" content="{_e(shared)}">'
    link = f'<link rel="canonical" href="{_e(canonical)}">' if canonical else ""
    sheets = "".join(f'<link rel="stylesheet" href="{_e(_static(name, versioned))}">'
                     for name in SHELL_SHEETS)
    scripts = "".join(f'<script src="{_e(_static(name, versioned))}"></script>'
                      for name in SHELL_SCRIPTS)
    return (
        f'<title>{_e(title(spec))}</title>{card}{link}{fonts}'
        f'<link rel="icon" href="{_e(_static("assets/favicon.svg", versioned))}" '
        'type="image/svg+xml">'
        '<meta name="color-scheme" content="light dark">'
        f'<meta name="theme-color" media="(prefers-color-scheme: light)" '
        f'content="{THEME_COLOURS["light"]}">'
        f'<meta name="theme-color" media="(prefers-color-scheme: dark)" '
        f'content="{THEME_COLOURS["dark"]}">'
        f'{sheets}{scripts}'
    )


def render(markup: str, spec: Page, routes: Collection[str], *, today: date | None = None,
           slots: dict[str, str] | None = None, description: str | None = None,
           url: str | None = None, canonical: str | None = None,
           versioned: bool = False) -> str:
    """``markup`` with the shell filled in. Each placeholder must occur exactly once.

    ``slots`` fills further ``<!--slot:name-->`` placeholders of the page with server markup;
    ``description``, ``url``, ``canonical`` and ``versioned`` go to the head (``head_markup``).
    """
    for placeholder in PLACEHOLDERS:
        found = markup.count(placeholder)
        if found != 1:
            raise ValueError(f"{spec.file}: {placeholder} occurs {found} times, not once")
    if "<title>" in markup[:markup.find("</head>")]:
        raise ValueError(f"{spec.file}: the shell writes the <title>; the page’s head holds none")
    # The skip link's target takes focus, so a keyboard reader goes on from there.
    if markup.count('<main id="main"') == 1:
        markup = markup.replace('<main id="main"', '<main id="main" tabindex="-1"')
    filled = (markup.replace(PLACEHOLDERS[0], head_markup(spec, description=description,
                                                          url=url, canonical=canonical,
                                                          versioned=versioned))
              .replace(PLACEHOLDERS[1], header_markup(spec, routes, today=today))
              .replace(PLACEHOLDERS[2], footer_markup(spec, routes)))
    for name, value in (slots or {}).items():
        slot = f"<!--slot:{name}-->"
        if filled.count(slot) != 1:
            raise ValueError(f"{spec.file}: {slot} must occur exactly once")
        filled = filled.replace(slot, value)
    return filled


_TEMPLATES: dict[Path, tuple[tuple[int, int], str]] = {}
_ASSET = re.compile(r"<!--asset:([^>]*?)-->")


def _template(path: Path) -> str:
    """A page file's text, read once per content (again only when its size or modification
    time changes), with each ``<!--asset:name-->`` filled with ``asset_url(name)``: filled on
    every call, so a sheet that changes gets its new address in a page file that did not."""
    stat = path.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    known = _TEMPLATES.get(path)
    if known is None or known[0] != stamp:
        known = (stamp, path.read_text(encoding="utf-8"))
        _TEMPLATES[path] = known
    return _ASSET.sub(lambda found: asset_url(found.group(1)), known[1])


def page(request: Any, key: str, *, slots: dict[str, str] | None = None,
         description: str | None = None, name: str | None = None,
         sources: Sequence[str] | None = None, canonical: str | None = None,
         nav: str | None = None) -> str:
    """The page ``key`` as the app serving ``request`` shows it. Routes return it as HTML.

    ``description`` is the server's sentence for the view the address opens, where the route
    has one (a shared lineup, a match); else the page's own. An entity page (one file, many
    addresses: ``Page.pattern``) hands over the rest: ``name``, what its title calls the view
    ("Real Madrid", in "<name> · <destination> · Galáctico"); ``sources``, the keys of
    ``SOURCES`` the reply used, which the footer credits in place of the page's own (none is
    credited that the reply did not use); ``canonical``, the view's one address (a path, or a
    full URL), written as the canonical link and the card's ``og:url``; ``nav``, the
    destination of this view where it depends on the entity (PR 3.3: a Real Madrid player is
    Real Madrid's, another club's player Leagues'), a key of ``NAV``."""
    spec = PAGES[key]
    if nav is not None:
        if nav not in _NAV_KEYS:
            raise ValueError(f"{key}: unknown destination {nav!r}")
        spec = replace(spec, nav=nav)
    if name is not None:
        spec = replace(spec, name=name)
    if sources is not None:
        unknown = [source for source in sources if source not in SOURCES]
        if unknown:
            raise ValueError(f"{key}: unknown sources {unknown}")
        spec = replace(spec, sources=tuple(dict.fromkeys(sources)))
        if "wikipedia" in spec.sources:
            spec = replace(spec, article=article_credit(request))
    markup = _template(WEB / spec.file)
    return render(markup, spec, served_paths(request.app), slots=slots,
                  description=description, url=_address(request),
                  canonical=_absolute(request, canonical), versioned=True)


def _address(request: Any) -> str | None:
    url = getattr(request, "url", None)
    return str(url) if url is not None else None


def _absolute(request: Any, address: str | None) -> str | None:
    # A path is written against the address the request came to, so a shared card's og:url
    # is a full URL; a full URL is kept as given.
    if not address or not address.startswith("/") or address.startswith("//"):
        return address or None
    base = getattr(request, "base_url", None)
    return str(base).rstrip("/") + address if base is not None else address


# ------------------------------------------------------------------ a page that isn't here


MISSING = Page("missing", "missing.html", "", None, None, "Page not found")
"""The page a request for an address the app does not serve is answered with (status 404)."""

ENTITY_MISSING: dict[str, tuple[str, str]] = {
    "club": ("Club not found", "We can’t find this club in the sources this site reads."),
    "player": ("Player not found", "We can’t find this player in the sources this site reads."),
    "match": ("Match not found", "We can’t find this match in the sources this site reads."),
    "competition": ("Competition not found",
                    "We can’t find this competition in the sources this site reads."),
    "not_covered": ("Competition not covered",
                    "This competition isn’t in the sources this site reads."),
}
"""The designed 404's entity variants (PR 5.2): kind -> (heading, sentence). Only a season
view that looked its key up raises one (``season.http.Missing``): an address no route answers
(``/teams/…`` before the Team page is served, or a path under an entity's) is "That page isn’t
here", which says nothing about whether the club is in the sources."""

_ENTITY_WAYS: dict[str, tuple[str, str]] = {
    "club": ("Search clubs and players", "/search?type=club"),
    "player": ("Search clubs and players", "/search?type=player"),
    "competition": ("Go to Leagues", "/competitions"),
    "not_covered": ("Go to Leagues", "/competitions"),
}
"""The first way on from an entity 404, where the app serves its page (a match's is the
navigation's first, Matches)."""


def not_found(request: Any, *, today: date | None = None, entity: str | None = None) -> str:
    """The designed page for an address the serving app does not answer: one heading, one
    sentence and the ways on, with the site's header and footer. An archive page asked of an
    app that serves no archive (the hosted one) says where the archive runs. ``entity`` is the
    variant (``ENTITY_MISSING``) of an entity page whose view could not find its key."""
    routes = served_paths(request.app)
    path = str(request.url.path).rstrip("/") or "/"
    archive = path in {spec.path for spec in PAGES.values() if spec.season == "archive"}
    if entity is not None and entity not in ENTITY_MISSING:
        raise ValueError(f"{entity!r} is not an entity 404; kinds are {sorted(ENTITY_MISSING)}")
    if archive:
        heading = "The 2017/18 archive isn’t on this site"
        answer = ("The 2017/18 archive runs only on a local install. This site shows the "
                  "current season.")
    elif entity is not None:
        heading, answer = ENTITY_MISSING[entity]
    else:
        heading = "That page isn’t here"
        answer = "The address may be mistyped, or the page has moved."
    # The ways on are the navigation's destinations the app serves, in its order: the first as
    # the primary action. An entity 404 leads with the way to find another, where served.
    ways = [(item.label, href) for item in NAV if (href := _link(item, routes)) is not None]
    first = _ENTITY_WAYS.get(entity or "")
    if first is not None and first[1].split("?")[0] in routes:
        ways = [first, *[(label, href) for label, href in ways if href != first[1]]]
        labels = [label for label, _ in ways]
    else:
        labels = [("Go to " + label) if i == 0 else label for i, (label, _) in enumerate(ways)]
    actions = "".join(
        f'<a class="ui-btn{" ui-btn-primary" if i == 0 else ""}" href="{_e(href)}">'
        f'{_e(label)}</a>'
        for i, (label, (_, href)) in enumerate(zip(labels, ways, strict=True)))
    markup = _template(WEB / MISSING.file)
    return render(markup, MISSING, routes, today=today, versioned=True,
                  slots={"heading": _e(heading), "answer": _e(answer), "actions": actions})


# ------------------------------------------------------------------ About the numbers


@dataclass(frozen=True)
class Section:
    """One section of "About the numbers". ``body`` is markup the server wrote, with every
    served string in it escaped. ``key`` is a plain word: the section's anchor. ``answers`` is
    the clause the page's opening sentence gives it ("what this site does not measure"), so the
    sentence promises only the sections the page holds."""

    key: str
    heading: str
    body: str
    answers: str = ""

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9-]*", self.key):
            raise ValueError(f"{self.key!r} is not a plain anchor")


def sources_section(routes: Collection[str], extra: Sequence[str] = ()) -> Section:
    """The data sources of the pages this app serves, with their licences, and the type.
    ``extra``: the sources the app's season views may read beyond the pages' own credits
    (their footers credit each view's own), keys of ``SOURCES``."""
    used: list[str] = []
    for spec in PAGES.values():
        if spec.path in routes:
            used += [key for key in spec.sources if key not in used]
    used += [key for key in extra if key in SOURCES and key not in used]
    rows = "".join(
        f'<tr><th scope="row" data-label="Source"><a href="{_e(s.url)}">{_e(s.name)}</a></th>'
        f'<td data-label="Used for">{_e(s.used_for)}</td>'
        f'<td data-label="Licence"><a href="{_e(s.licence_url)}">{_e(s.licence)}</a></td></tr>'
        for s in (SOURCES[key] for key in used))
    rows += "".join(
        f'<tr><th scope="row" data-label="Source">{_e(name)}</th>'
        '<td data-label="Used for">Typeface</td>'
        f'<td data-label="Licence"><a href="{_e(url)}">SIL Open Font License 1.1</a></td></tr>'
        for name, url in FONTS)
    said = ('The numbers on these pages come from these sources, and each page names its own '
            'in the footer.')
    if PAGES["player"].path in routes:
        said += (' The research analysis under Why only five? on the Player profiles page '
                 'comes from elsewhere: it is formed from StatsBomb data, shown only on a local '
                 "install, and credited there with the provider’s logo.")
    body = (f'<p>{_e(said)}</p>'
            '<div class="ui-table-wrap"><table class="ui-table ui-table-stack">'
            '<caption>Data sources and licences, in the order the pages use them</caption>'
            '<thead><tr><th scope="col">Source</th><th scope="col">Used for</th>'
            f'<th scope="col">Licence</th></tr></thead><tbody>{rows}</tbody></table></div>')
    return Section("sources", "Data sources and licences", body,
                   answers="where every number comes from")


AboutBuilder = Callable[[], "Section | None"]


def about(request: Any) -> str:
    """"About the numbers": the sections the serving app hands over, then the sources.

    ``app.state.about_sections`` is a sequence of callables, each returning a ``Section`` or
    ``None``; ``app.state.about_sources``, where set, a callable giving the sources the app's
    season views may read beyond the pages' own credits (football-data.org where the app
    reads it, Wikidata), which the sources table lists too.
    """
    routes = served_paths(request.app)
    state = getattr(request.app, "state", None)
    builders: Sequence[AboutBuilder] = getattr(state, "about_sections", ()) or ()
    sections = [section for build in builders if (section := build()) is not None]
    extra = getattr(state, "about_sources", None)
    sections.append(sources_section(routes, tuple(extra()) if callable(extra) else ()))
    answer = _answer(sections)
    return page(request, "about", description=answer or None, slots={
        "answer": _e(answer),
        "contents": _contents(sections),
        "sections": "".join(_section(section) for section in sections),
    })


def _answer(sections: Sequence[Section]) -> str:
    """The page's opening sentence, from the sections it holds and nothing more."""
    clauses = [section.answers for section in sections if section.answers]
    if not clauses:
        return ""
    joined = clauses[0] if len(clauses) == 1 else ", ".join(clauses[:-1]) + " and " + clauses[-1]
    return joined[0].upper() + joined[1:] + "."


def _contents(sections: Sequence[Section]) -> str:
    # One section needs no list of contents.
    if len(sections) < 2:
        return ""
    items = "".join(f'<li><a href="#{s.key}">{_e(s.heading)}</a></li>' for s in sections)
    return f'<nav class="about-contents" aria-label="On this page"><ul>{items}</ul></nav>'


def _section(section: Section) -> str:
    return (f'<section class="page-section about-section" id="{section.key}" '
            f'aria-labelledby="{section.key}-title"><h2 id="{section.key}-title">'
            f'{_e(section.heading)}</h2>{section.body}</section>')
