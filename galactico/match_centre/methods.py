"""How this season's numbers are gathered: the "About the numbers" sections of the
current-season pages, for both apps.

Claim: every sentence here describes a rule the code applies (``openfootball``, ``openligadb``,
``freshness``, ``goal_scout``, ``scouting.opponent_groups``, ``studio`` and the season data
layer, ``season``) in plain words; it names no club, no player and no number the data or the
code does not fix. The hosted app hands these sections to the shell (``app.state.about_
sections``); the full local app lists them after the archive's.

The season sections (wave P4, ADR-0037; PR 6.10): which source covers each competition (PR
2.1's coverage table, built from ``season.competitions`` and the catalogue's gates, so a
competition the site does not list is not in it), football-data.org's section where the app
reads it (its credit verbatim, the terms read, how fresh its data is and what it does not
carry: the lifetimes are ``season.football_data``'s own), Wikidata's two facts, and the line
that says the site is independent of the club (PR 2.2).

Non-claim: it says nothing about why a feed lags or when a result will arrive. The hosted app
cannot import the copy guard (``galactico.domain``); a test reads the section through
``scan_labels``.
"""

from __future__ import annotations

import html
from collections.abc import Callable
from typing import Any

from ..site_nav import FD_ATTRIBUTION, Section
from .season.competitions import COMPETITIONS, CompetitionConfig
from .season.football_data import DAY_TTL, TTL

__all__ = ["CURRENT_ANSWERS", "POINTS", "POINTS_KEYED", "BUILDER_POINT", "COVERAGE_ANSWERS",
           "FD_ANSWERS", "INDEPENDENT", "FD_POINTS", "current_season", "coverage",
           "coverage_groups", "football_data", "season_sections", "season_sources"]

CURRENT_ANSWERS = "how this season’s results, tables and goals are gathered"
"""The clause of the page's opening sentence that this section answers."""

_RESULTS_FREE = (
    "Results and tables",
    "Fixtures, results and league tables come from OpenFootball’s free files, which "
    "volunteers update after play, so results can arrive days or weeks late. Each page says "
    "how far a competition’s results reach (\"Results through Sun 20 Sep\"): the latest date "
    "with a reported result. A later fixture without a result is counted as missing, never "
    "guessed, and a table whose results stop early says which matchday it is after.")
_FILLED = (
    "Filled-in results",
    "Bundesliga and Premier League results missing from OpenFootball are filled in from "
    "OpenLigaDB, a community feed, once both clubs and the matchday match. A result "
    "OpenFootball already has is never replaced, and a filled-in result takes the date "
    "OpenLigaDB gives the match.")
_EUROPE_FREE = (
    "Champions League",
    "Champions League fixtures, results and scorers come from OpenLigaDB alone. Its table is "
    "the league phase, ordered by points, goal difference and goals scored. Clubs take the "
    "name OpenFootball gives them, or the English form.")
_SCORERS_FREE = (
    "Scorers",
    "Scorers and minutes are OpenLigaDB’s, for the Champions League, the Premier League and "
    "the Bundesliga. The free La Liga, Serie A and Ligue 1 feeds don’t name scorers. Where "
    "the feed lists one player under two forms of his name (\"N. Jackson\" and \"Nicolas "
    "Jackson\"), his goals are counted once; different initials are never joined.")
_RESULTS_KEYED = (
    "Results and tables",
    "Fixtures, results and league tables come from football-data.org for the competitions "
    "the table below names it for. Where it can’t be read, the pages fall back to "
    "OpenFootball’s free files and OpenLigaDB for the six competitions they carry, and say "
    "so in their freshness line. Each page says how far a competition’s results reach "
    "(\"Results through Sun 20 Sep\"): the latest date with a reported result. A later "
    "fixture without a result is counted as missing, never guessed.")
_EUROPE_KEYED = (
    "Champions League",
    "Champions League fixtures, results and the league-phase table come from "
    "football-data.org. OpenLigaDB’s goal reports name the scorers and the minutes of their "
    "goals on its match pages.")
_SCORERS_KEYED = (
    "Scorers",
    "Lists of scorers are football-data.org’s: goals, assists among scorers, and penalties. "
    "Scorers with the minutes of their goals come from OpenLigaDB (the Champions League and "
    "the Bundesliga) and, for Real Madrid’s matches, from Wikipedia. Where a feed lists one "
    "player under two forms of his name (\"N. Jackson\" and \"Nicolas Jackson\"), his goals "
    "are counted once; different initials are never joined.")
_COMMON = (
    ("Goals by opponent",
     "Each match goes in a group by the opponent’s place before kick-off, from a table of "
     "that competition’s results dated before the match: places 1–6, places 7 and below, or "
     "not classified. A match is not classified while any club has played fewer than five "
     "games, or when the opponent is level on sixth place."),
    ("Squad, appearances and goals",
     "The squad, each player’s appearances and his goals come from the Wikipedia article on "
     "Real Madrid’s season, in all competitions, as of the article’s last edit; each page gives "
     "that date."),
    ("Lineup board",
     "The Lineup board’s proposed lineup puts each player where the first position in his own "
     "Wikipedia article places him, else by shirt number."),
    ("One name per player",
     "Where OpenLigaDB writes a Real Madrid scorer differently from the Wikipedia squad list "
     "(\"F. Valverde\" and \"Federico Valverde\"), the pages use the squad list’s name: the "
     "two are joined when the surname and the first initial match one player of the squad and "
     "no other. A name that matches no one, or more than one, stays as the feed writes it."),
    ("Kick-off times",
     "Each source publishes kick-off in its own local time: OpenFootball the Premier League in "
     "UK time and its other leagues in Central European time, and OpenLigaDB in UTC beside its "
     "German time. The server turns each into one instant and the pages show it in your time "
     "zone. Dates in sentences are Madrid’s. A time whose zone is not known is shown as "
     "published, and says so."),
)
POINTS: tuple[tuple[str, str], ...] = (_RESULTS_FREE, _FILLED, _EUROPE_FREE, _SCORERS_FREE,
                                       *_COMMON)
"""Each rule as the section states it, for an app that reads the free feeds alone: a short
heading and one paragraph."""
POINTS_KEYED: tuple[tuple[str, str], ...] = (_RESULTS_KEYED, _EUROPE_KEYED, _SCORERS_KEYED,
                                             *_COMMON)
"""The same, for an app that reads football-data.org (V1-B1-07): football-data.org first, the
free feeds as the fallback (PLAN 3.5)."""
BUILDER_POINT = (
    "Lineup builder",
    "The lineup builder lists the squad for each position by the criteria you put in order, "
    "compares players one criterion at a time, and picks the XI that gives the most positions "
    "the first player on their list, worked out exactly; nothing is added up into one number "
    "per player. A formation rule you write is yours and is labelled a heuristic. A check "
    "registered before any figure was worked out (E-14) compares its presets’ picks with who "
    "appeared; the builder’s own About gives its figures.")
"""The builder's point (V1-B1-07): R1a's terms, E-14 by name only, and its address."""
BUILDER_LINK = "Open the lineup builder"


def current_season(keyed: bool = False) -> Section:
    """The section, its body escaped markup the server wrote; ``keyed``: the app reads
    football-data.org."""
    points = POINTS_KEYED if keyed else POINTS
    items = "".join(f"<li><strong>{html.escape(head)}.</strong> {html.escape(text)}</li>"
                    for head, text in (*points, WIKIDATA_POINT))
    head, text = BUILDER_POINT
    items += (f"<li><strong>{html.escape(head)}.</strong> {html.escape(text)} "
              f'<a href="/lineup/builder">{html.escape(BUILDER_LINK)}</a>.</li>')
    body = f'<ul class="about-list">{items}</ul>'
    return Section("this-season", "This season’s results, tables and goals", body,
                   answers=CURRENT_ANSWERS)


# ------------------------------------------------------------------ the season pages

INDEPENDENT = "Galáctico is an independent site, not affiliated with Real Madrid CF."
"""PR 2.2: the club's name describes the subject; no crest, no club typeface, no "official"."""

COVERAGE_ANSWERS = "which source covers each competition"
FD_ANSWERS = "what football-data.org supplies and what it leaves out"

_NONE = "Not named"
_WP_MADRID = "Wikipedia, Real Madrid’s matches"
_GOALS: dict[str, str] = {
    "la-liga": _WP_MADRID, "champions-league": "OpenLigaDB", "copa-del-rey": "Wikipedia",
    "supercopa": "Wikipedia", "bundesliga": "OpenLigaDB", "europa-league": "OpenLigaDB",
}
"""Where a match page names scorers with minutes (B11): OpenLigaDB's goal reports and Real
Madrid's season article; every other competition's match pages name none."""
_FREE_RESULTS = frozenset({"la-liga", "champions-league", "premier-league", "bundesliga",
                           "serie-a", "ligue-1"})
"""The six competitions the free feeds carry (``season.adapters.FREE``)."""
_OL_SCORERS = frozenset({"champions-league", "bundesliga", "europa-league"})
"""Where the free feeds' goal reports are counted into a list of scorers."""

COVERAGE_COLUMNS = ("Matches and results", "Table", "Scorers with minutes", "Most goals",
                    "Squads")


def _row(config: CompetitionConfig, keyed: bool) -> tuple[str, ...] | None:
    """One competition's sources, or ``None`` where no source this app reads covers it."""
    fd = keyed and config.fd_code is not None
    if config.madrid_only:
        ties = "ties" if config.slug == "copa-del-rey" else "matches"
        return (f"Wikipedia, Real Madrid’s {ties} only", "None: a cup", "Wikipedia",
                "Not shown", "Not shown")
    if fd:
        table = {"champions-league": "football-data.org, the league phase",
                 "world-cup": "football-data.org, by group"}.get(config.slug,
                                                                  "football-data.org")
        squads = ("football-data.org, and Wikipedia for Real Madrid"
                  if config.slug == "la-liga" else "football-data.org")
        return ("football-data.org", table, _GOALS.get(config.slug, _NONE),
                "football-data.org", squads)
    if config.slug in _FREE_RESULTS:
        results = "OpenFootball" if config.of_file else "OpenLigaDB"
        if config.of_file and config.ol_shortcut and config.slug != "champions-league":
            results = "OpenFootball, with missing results from OpenLigaDB"
        if config.slug == "champions-league":
            results = "OpenLigaDB"
        squads = "Real Madrid’s, from Wikipedia" if config.slug == "la-liga" else "Not shown"
        return (results, "Worked out from the results", _GOALS.get(config.slug, _NONE),
                "Counted from OpenLigaDB’s goals" if config.slug in _OL_SCORERS
                else "Not shown", squads)
    if config.ol_shortcut and config.fd_code is None:
        return ("OpenLigaDB", "Worked out from the results", _GOALS.get(config.slug, _NONE),
                "Counted from OpenLigaDB’s goals", "Not shown")
    return None


def coverage_rows(*, keyed: bool, gates: frozenset[str] | set[str] | tuple[str, ...],
                  catalog_gates: dict[str, str] | None = None
                  ) -> list[tuple[str, tuple[str, ...]]]:
    """PR 2.1's coverage table, in its order: each competition this app lists, with the
    source of each column. ``keyed``: football-data.org is read; ``gates``: the root decisions
    passed (a competition behind another gate is not listed)."""
    held = catalog_gates or {}
    rows = []
    for config in COMPETITIONS:
        gate = config.gate or held.get(config.slug)
        if gate is not None and gate not in gates:
            continue
        found = _row(config, keyed)
        if found is not None:
            rows.append((config.name, found))
    return rows


def coverage_groups(rows: list[tuple[str, tuple[str, ...]]]
                    ) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    """The coverage rows with the same sources in every column as one row, at the place of
    the first of them (a Phase V decision: a source named once per group, C05)."""
    groups: dict[tuple[str, ...], list[str]] = {}
    for name, cells in rows:
        groups.setdefault(cells, []).append(name)
    return [(tuple(names), cells) for cells, names in groups.items()]


def _names(names: tuple[str, ...]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def coverage(catalog: Any) -> Section:
    """Which source covers each competition (PR 2.1), as this app reads them, and the
    independence line (PR 2.2)."""
    from .season.catalog import CATALOG_GATES

    keyed = getattr(catalog, "football", None) is not None
    rows = coverage_rows(keyed=keyed, gates=getattr(catalog, "gates", frozenset()),
                         catalog_gates=CATALOG_GATES)
    head = "".join(f'<th scope="col">{html.escape(name)}</th>' for name in COVERAGE_COLUMNS)
    body = "".join(
        f'<tr><th scope="row" data-label="Competition">{html.escape(_names(names))}</th>'
        + "".join(f'<td data-label="{html.escape(col)}">{html.escape(cell)}</td>'
                  for col, cell in zip(COVERAGE_COLUMNS, cells, strict=True))
        + "</tr>" for names, cells in coverage_groups(rows))
    lead = ("Real Madrid’s competitions come first, then a fixed order by country; every list "
            "of competitions on these pages uses this order. Competitions with the same "
            "sources share a row, at the place of the first of them. A column a "
            "competition’s sources don’t carry says so, and the page says so too: nothing is "
            "filled in.")
    markup = (f"<p>{html.escape(lead)}</p>"
              '<div class="ui-table-wrap"><table class="ui-table ui-table-stack about-coverage">'
              "<caption>Competitions and the source of each part, in the order the pages "
              f"list them</caption><thead><tr><th scope=\"col\">Competition</th>{head}</tr>"
              f"</thead><tbody>{body}</tbody></table></div>"
              f'<p class="about-independent">{html.escape(INDEPENDENT)}</p>')
    return Section("competitions", "Competitions and their sources", markup,
                   answers=COVERAGE_ANSWERS)


def _hours(seconds: int) -> str:
    if seconds < 3600:
        minutes = seconds // 60
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    if seconds < 86400:
        hours = seconds // 3600
        return f"{hours} hour{'s' if hours != 1 else ''}"
    days = seconds // 86400
    return "a day" if days == 1 else f"{days} days"


FD_POINTS: tuple[tuple[str, str], ...] = (
    ("What it supplies",
     "Where this site reads football-data.org, the season pages take their fixtures, "
     "results, tables, squads and lists of scorers from it, for the competitions the table "
     "above names it for."),
    ("Terms",
     "Its General Terms and Conditions, last updated 1 June 2018, were read on 27 November "
     "2026 on its registration page, the one place they are published. They ask for its "
     "credit wherever its data shows, so every page that shows it carries the line above in "
     "its footer. They grant no redistribution: nothing from football-data.org is offered as "
     "a download, and its replies are kept only in the server’s memory and cache, never "
     "stored. Crests and photos belong to their owners and are not shown."),
    ("How fresh",
     "Its results reach it with a delay. A match in play shows the last result it reports "
     "and the time that result was read (“In play · as of 18:04”), never a minute. A day "
     f"with a match in play is read again after {_hours(DAY_TTL['live'])}, the rest of "
     f"today after {_hours(DAY_TTL['today'])}, a season’s fixtures after "
     f"{_hours(TTL['season_matches'])}, tables after {_hours(TTL['standings'])}, and squads "
     f"and scorers after {_hours(TTL['scorers'])}. Each page says when its data was read."),
    ("What it leaves out",
     "It carries no goal minutes, no scorer of each goal, no assists by goal, no bookings, "
     "no substitutions, no line-ups, no formations and no match statistics, and nothing "
     "before the 2023/24 season, so a head-to-head goes back to 2023/24. Its lists of "
     "scorers give assists among scorers only, and the matches a player was named for, never "
     "the minutes he played. Scorers and minutes on a match page come from the free feeds "
     "and Wikipedia instead, where they name them."),
)
"""football-data.org's section, one paragraph per heading, after its credit."""


def football_data(catalog: Any) -> Section | None:
    """football-data.org's section, where the app reads it (``catalog.football``); else
    none: an app that does not read it says nothing about it."""
    if getattr(catalog, "football", None) is None:
        return None
    items = "".join(f"<li><strong>{html.escape(head)}.</strong> {html.escape(text)}</li>"
                    for head, text in FD_POINTS)
    body = (f'<p class="about-credit">{html.escape(FD_ATTRIBUTION)}</p>'
            f'<ul class="about-list">{items}</ul>')
    return Section("football-data", "football-data.org", body, answers=FD_ANSWERS)


WIKIDATA_POINT = (
    "Height and place of birth",
    "A Real Madrid player’s height and place of birth come from Wikidata (CC0), read from the "
    "item his own Wikipedia article names, and from nowhere else; a player whose item states "
    "neither shows neither. Nothing else on these pages comes from Wikidata.")
"""Wikidata's two facts (PR 2.3, DC 2.2), a point of the season section."""


def season_sections(catalog: Any) -> tuple[Callable[[], Section | None], ...]:
    """The current season's sections, in page order, as the shell's ``about`` calls them:
    how the results, tables and goals are gathered, which source covers each competition,
    and football-data.org's, where the app reads it."""
    keyed = getattr(catalog, "football", None) is not None
    return (lambda: current_season(keyed), lambda: coverage(catalog),
            lambda: football_data(catalog))


def season_sources(catalog: Any) -> tuple[str, ...]:
    """The sources the season pages may read beyond the pages' own credits, for the About
    page's table: football-data.org where the app reads it, and Wikidata."""
    found = ("football_data_org",) if getattr(catalog, "football", None) is not None else ()
    return (*found, "wikidata")
