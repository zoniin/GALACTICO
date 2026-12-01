"""The season view of Search (``/search``) and its suggestions panel (PR 6.7).
Built by wave P3-A.

**The page** (ADR-0034's template): the H1 "Search", the answer (how many clubs, players and
competitions match, or how to start), then the search field, prefilled, and the type filter
strip ("All", "Clubs", "Players", "Leagues", each with its count); then the results grouped
as Clubs, Players and Leagues, ten rows each and "Show all N" (the type's own address, which
shows them all), the printed order and the coverage line. With no search, the page lists every
competition this site reads, and Real Madrid.

- **Club row**: its plate, its name, its country and competition.
- **Player row**: his shirt number (Real Madrid, Wikipedia's squad list) or his position mark,
  his name, his club with its plate, his position.
- **Competition row**: its name and area.

**The matching rule** (declared, tested): accents and case are set aside; hyphens, apostrophes
and full stops count as spaces; a search matches the start of any word of a name (a club is
also found by its short name). The rule matches only: nothing is ranked by popularity or by
any player's figure (R1). The order is ``search_copy.ORDER_LINE``: exact matches, then names
that start with the search, then the rest; Real Madrid's first within each class; then A to Z
(the folded name), the key keeping two of one name apart.

**Reads.** Only what the catalogue holds: ``Catalog.search_entries`` and each competition's
clubs and squads where held, under a cap of no football-data.org request (PLAN 3.6, SR-4);
the coverage line says how many competitions' squads aren't held yet (SR-6).

**Addresses.** ``q`` (trimmed, its spaces collapsed, case-folded, 60 characters at most) and
``type`` (``all``, ``club``, ``player``, ``competition``) in that order; any other spelling
gets a 308 (SR-5), the suggestions panel's too. ``/teams`` and ``/players`` go here (``canon``).

**Suggestions** (``/api/season/search/panel?q=``): up to eight results in the declared order,
as a list of options the page's script makes a listbox (``search.js``), with the count the
page reads out politely (SR-7). The browser never filters or sorts.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from .... import site_nav
from ...feed import FeedError
from .. import canon, http
from .. import markup as ui
from ..adapters import FREE_SLUGS
from ..budget import RequestBudget
from ..catalog import CATALOG_GATES, CREDIT_ORDER, Catalog, Entry
from ..competitions import BY_SLUG, COMPETITIONS, CompetitionConfig
from ..football_data import madrid_day
from ..keys import MADRID_KEY, fold
from ..model import Freshness, PersonRef, SquadEntry, TeamRef, View
from ..wiki_season import MADRID_REF
from . import search_copy as copy
from . import season
from .player_copy import GROUP_WORDS

router = APIRouter()

__all__ = ["router", "CAP", "GROUP_SHOWN", "SUGGESTED", "KINDS", "search_fold",
           "match_class", "Hit", "ordered", "squad_order", "search", "LINES"]

CAP = 0
"""Search's cold cap (PLAN 3.6): it asks football-data.org nothing (SR-4)."""
GROUP_SHOWN = 10
SUGGESTED = 8
KINDS = ("club", "player", "competition")
"""The result groups, in PR 6.7's order."""
INPUT_ID = "search-q"
LINES: tuple[str, ...] = copy.LINES
_PUNCT = re.compile(r"[\-‐-―'‘’ʼ.]")
_MAGNIFIER = ('<svg class="ui-search-icon" viewBox="0 0 20 20" aria-hidden="true" '
              'focusable="false"><circle cx="8.6" cy="8.6" r="5.6"/><path d="M12.8 12.8 '
              '17 17"/></svg>')
_KIND_ICON = ('<svg class="search-row-icon" viewBox="0 0 24 24" aria-hidden="true" '
              'focusable="false">{}</svg>')
_LEAGUE_SHAPE = ('<rect x="3.5" y="4.5" width="17" height="15" rx="2"/>'
                 '<path d="M3.5 9.5h17M3.5 14.5h17M9 4.5v15"/>')
_CUP_SHAPE = ('<path d="M7.5 4.5h9v4.2a4.5 4.5 0 0 1-9 0z"/><path d="M7.5 6.5H5a2.5 2.5 0 0 0 '
              '2.5 3.2M16.5 6.5H19a2.5 2.5 0 0 1-2.5 3.2M12 13.2v3.3M8.5 19.5h7M9.5 16.5h5"/>')
"""A competition's mark (PR 4.1: no logo): a table for a league or a league phase, a cup for a
cup or a tournament; never the competition's emblem."""

e = ui.e


# ------------------------------------------------------------------ the matching rule


def search_fold(text: str) -> str:
    """A name or a search as the rule compares them: accents and case set aside, hyphens,
    apostrophes and full stops as spaces, spaces collapsed."""
    return fold(_PUNCT.sub(" ", text or ""))


def match_class(names: Iterable[str], q: str) -> int | None:
    """How a name matches the folded search ``q``: 0, the whole name; 1, its start; 2, the
    start of a later word; ``None``, not at all. Of several names, the closest class."""
    found = None
    for name in names:
        folded = search_fold(name)
        if not folded or not q:
            continue
        if folded == q:
            klass = 0
        elif folded.startswith(q):
            klass = 1
        elif f" {q}" in f" {folded}":
            klass = 2
        else:
            continue
        found = klass if found is None else min(found, klass)
    return found


@dataclass(frozen=True)
class Hit:
    """One result: an entry the catalogue holds, how it matched, and what its row shows."""

    kind: str
    key: str
    name: str
    klass: int
    madrid: bool
    context: str | None = None
    area: str | None = None
    club: TeamRef | None = None
    mark: str | None = None
    mark_said: str | None = None
    position: str | None = None
    plate: TeamRef | None = None


def ordered(hits: Iterable[Hit]) -> list[Hit]:
    """``search_copy.ORDER_LINE``: the class, Real Madrid's first, then A to Z (the folded
    name); the kind and the key keep two of one name apart."""
    return sorted(hits, key=lambda h: (h.klass, not h.madrid, search_fold(h.name),
                                       KINDS.index(h.kind), h.key))


# ------------------------------------------------------------------ what the catalogue holds


@dataclass
class Index:
    entries: list[Entry] = field(default_factory=list)
    clubs: dict[str, tuple[TeamRef, str | None]] = field(default_factory=dict)
    players: dict[str, tuple[SquadEntry, TeamRef]] = field(default_factory=dict)
    covered: int = 0
    loading: int = 0
    keyless: bool = False
    views: list[View] = field(default_factory=list)


def _listed(catalog: Catalog, config: CompetitionConfig) -> bool:
    gate = config.gate or CATALOG_GATES.get(config.slug)
    return gate is None or gate in catalog.gates


async def _index(catalog: Catalog) -> Index:
    """The entries the catalogue holds and what their rows show, with no football-data.org
    request (the whole read runs under a cap of none)."""
    found = Index()
    fd = catalog.football is not None and catalog.football.enabled
    with RequestBudget(CAP):
        try:
            view = await catalog.search_entries()
        except FeedError:
            view = None
        if view is not None:
            found.views.append(view)
            found.entries = list(view.value)
        if not fd:
            found.keyless = True
            try:
                madrid = await catalog.team(MADRID_KEY)
            except FeedError:
                madrid = None
            if madrid is not None:
                for entry in madrid.value.squad:
                    found.players[entry.person.key] = (entry, MADRID_REF)
            # The free feeds' clubs (V1-B1-24): keyed as their Team pages are linked.
            have = {x.key for x in found.entries if x.kind == "club"}
            for config in COMPETITIONS:
                if config.slug not in FREE_SLUGS or not _listed(catalog, config):
                    continue
                try:
                    view = await catalog.season_matches(config.slug)
                except FeedError:
                    found.loading += 1
                    continue
                for match in view.value:
                    for club in (match.home, match.away):
                        if club.key in have or club.key == MADRID_KEY:
                            continue
                        have.add(club.key)
                        found.clubs.setdefault(club.key, (club, None))
                        found.entries.append(Entry("club", club.key, club.name, config.name,
                                                   False))
            return found
        # The competitions the catalogue lists (the page's "every competition"), where it
        # answered: the coverage line counts the same ones the page shows.
        shown = {x.key for x in found.entries if x.kind == "competition"}
        for config in COMPETITIONS:
            if config.fd_code is None or config.madrid_only or not _listed(catalog, config):
                continue
            if shown and config.slug not in shown:
                continue
            found.covered += 1
            try:
                teams = await catalog.teams(config.slug)
            except FeedError:
                found.loading += 1
                continue
            if teams.freshness.partial and not teams.value:
                found.loading += 1
                continue
            for team in teams.value:
                found.clubs.setdefault(team.ref.key, (team.ref, team.area))
                madrid = team.ref.key == MADRID_KEY or team.ref.fd_id == MADRID_REF.fd_id
                for entry in team.squad:
                    if madrid or entry.person.key not in found.players:
                        found.players[entry.person.key] = (entry, team.ref)
    return found


def _hit(entry: Entry, klass: int, index: Index) -> Hit:
    if entry.kind == "competition":
        return Hit("competition", entry.key, entry.name, klass, entry.madrid,
                   context=entry.context)
    if entry.kind == "club":
        ref, area = index.clubs.get(entry.key, (None, None))
        if ref is None and entry.key == MADRID_KEY:
            ref = MADRID_REF
        return Hit("club", entry.key, entry.name, klass, entry.madrid, context=entry.context,
                   area=area, plate=ref, club=ref)
    squad, club = index.players.get(entry.key, (None, None))
    group = squad.group if squad is not None else None
    if entry.madrid and squad is not None and squad.shirt is not None:
        mark, said = str(squad.shirt), f"Shirt number {squad.shirt}"
    else:
        mark, said = (group or "—"), GROUP_WORDS[group]
    return Hit("player", entry.key, entry.name, klass, entry.madrid, context=entry.context,
               club=club, mark=mark, mark_said=said, position=GROUP_WORDS[group])


def _names(entry: Entry, index: Index) -> list[str]:
    if entry.kind == "club":
        ref = index.clubs.get(entry.key, (None, None))[0]
        short = ref.short if ref is not None else (MADRID_REF.short if entry.key == MADRID_KEY
                                                   else None)
        return [entry.name] + ([short] if short and short != entry.name else [])
    return [entry.name]


def search(index: Index, q: str) -> list[Hit]:
    """Every entry the folded search ``q`` matches, in the declared order."""
    folded = search_fold(q)
    if not folded:
        return []
    hits = []
    for entry in index.entries:
        klass = match_class(_names(entry, index), folded)
        if klass is not None:
            hits.append(_hit(entry, klass, index))
    return ordered(hits)


# ------------------------------------------------------------------ markup


def _query(pairs: Sequence[tuple[str, str]]) -> str:
    return ("?" + urlencode(list(pairs))) if pairs else ""


def _href(q: str, kind: str = "all") -> str:
    return "/search" + _query(canon.search_query({"q": q, "type": kind}))


def _link(hit: Hit, links: ui.Links) -> str | None:
    if hit.kind == "competition":
        return links.competition(hit.key)
    if hit.kind == "club":
        return links.team(hit.club) if hit.club is not None else (
            f"/teams/{hit.key}" if links.teams else None)
    return links.player(PersonRef(key=hit.key, name=hit.name),
                        hit.club if hit.club is not None else (MADRID_REF if hit.madrid
                                                               else None))


def _row(hit: Hit, links: ui.Links) -> str:
    """One result row: its mark (a plate, a number or a position, or the competition's
    initial), its name and its context line. The row is one link where the page exists."""
    if hit.kind == "club":
        lead = (ui.club_plate(hit.plate, 32) if hit.plate is not None
                else '<span class="search-row-mark" aria-hidden="true">—</span>')
        context = " · ".join(p for p in (hit.area, hit.context) if p)
    elif hit.kind == "player":
        lead = (f'<span class="search-row-mark" data-kind="'
                f'{"number" if hit.mark and hit.mark.isdigit() else "position"}" '
                f'aria-hidden="true">{e(hit.mark or "—")}</span>')
        club = ""
        if hit.club is not None:
            club = (f'<span class="search-row-club">{ui.club_plate(hit.club, 24)}'
                    f"{e(hit.club.short)}</span>")
        elif hit.context:
            club = f'<span class="search-row-club">{e(hit.context)}</span>'
        position = f'<span class="search-row-pos">{e(hit.position)}</span>' if hit.position else ""
        context = None
        meta = f'<span class="search-row-meta">{club}{position}</span>'
        said = f'<span class="sr-only">, {e(hit.mark_said)}</span>' if hit.mark_said else ""
        body = (f'{lead}<span class="search-row-text"><span class="search-row-name">{e(hit.name)}'
                f"</span>{said}{meta}</span>")
        return _wrap(hit, body, links)
    else:
        config = BY_SLUG.get(hit.key)
        cup = config is not None and config.kind in ("cup", "tournament")
        shape = _CUP_SHAPE if cup else _LEAGUE_SHAPE
        lead = (f'<span class="search-row-mark" data-kind="{"cup" if cup else "league"}" '
                f'aria-hidden="true">{_KIND_ICON.format(shape)}</span>')
        context = hit.context
    meta = f'<span class="search-row-meta">{e(context)}</span>' if context else ""
    body = (f'{lead}<span class="search-row-text"><span class="search-row-name">'
            f"{e(hit.name)}</span>{meta}</span>")
    return _wrap(hit, body, links)


def _wrap(hit: Hit, body: str, links: ui.Links) -> str:
    href = _link(hit, links)
    madrid = " data-madrid" if hit.madrid else ""
    inner = (f'<a class="search-row-link" href="{e(href)}">{body}</a>' if href
             else f'<span class="search-row-link">{body}</span>')
    return (f'<li class="search-row" data-kind="{hit.kind}" data-key="{e(hit.key)}"'
            f"{madrid}>{inner}</li>")


def _field(q: str, kind: str, *, autofocus: bool = False) -> str:
    """The page's search field: a GET form to ``/search`` (SR-1), the type kept where one is
    chosen; ``search.js`` adds the suggestions."""
    kept = (f'<input type="hidden" name="type" value="{e(kind)}">' if kind != "all" else "")
    focus = " autofocus" if autofocus else ""
    return (f'<form class="ui-search search-form" role="search" action="/search" method="get" '
            f'data-search-suggest><label class="sr-only" for="{INPUT_ID}">{e(copy.LABEL)}'
            f'</label><span class="ui-search-field">{_MAGNIFIER}<input class="ui-search-input"'
            f' id="{INPUT_ID}" type="search" name="q" value="{e(q)}" maxlength="'
            f'{canon.Q_LIMIT}" autocomplete="off" spellcheck="false" enterkeyhint="search" '
            f'placeholder="{e(copy.PLACEHOLDER)}"{focus}></span>{kept}'
            f'<button class="ui-btn ui-btn-primary ui-search-submit" type="submit">'
            f'{e(copy.SUBMIT)}</button></form>')


def _strip(q: str, kind: str, counts: dict[str, int]) -> str:
    every = sum(counts.values())
    items = []
    for value, label in copy.TYPE_NAMES.items():
        count = every if value == "all" else counts.get(value, 0)
        on = ' aria-current="true"' if value == kind else ""
        empty = " data-empty" if not count else ""
        items.append(f'<a href="{e(_href(q, value))}"{on}{empty}>{e(label)}'
                     f'<span class="search-count">{count}</span></a>')
    return f'<nav class="search-types" aria-label="Kinds of result">{"".join(items)}</nav>'


def _group(kind: str, hits: Sequence[Hit], q: str, *, every: bool, links: ui.Links) -> str:
    shown = hits if every else hits[:GROUP_SHOWN]
    rows = "".join(_row(h, links) for h in shown)
    more = ""
    if len(hits) > len(shown):
        more = (f'<div class="season-card-foot search-more"><a class="ui-btn ui-btn-ghost" href="'
                f'{e(_href(q, kind))}">{e(copy.show_all(len(hits)))}</a></div>')
    head_id = f"search-{kind}"
    return (f'<section class="season-card search-group" data-kind="{kind}" aria-labelledby="'
            f'{head_id}"><div class="season-card-head"><h2 id="{head_id}">'
            f'{e(copy.GROUP_TITLES[kind])} <span class="season-card-meta">{len(hits)}</span>'
            f'</h2></div><ol class="search-list">{rows}</ol>{more}</section>')


def _start(index: Index, links: ui.Links) -> str:
    """No search yet: every competition this site reads, and Real Madrid."""
    comps = [x for x in index.entries if x.kind == "competition"]
    items = "".join(_row(Hit("competition", x.key, x.name, 0, x.madrid, context=x.context),
                         links) for x in comps)
    leagues = (f'<section class="season-card search-group" data-kind="competition" '
               f'aria-labelledby="search-start"><div class="season-card-head">'
               f'<h2 id="search-start">'
               f'{e(copy.START_TITLE)} <span class="season-card-meta">{len(comps)}</span></h2>'
               f'</div><ol class="search-list search-list-grid">{items}</ol></section>')
    madrid = next((x for x in index.entries if x.kind == "club" and x.key == MADRID_KEY), None)
    club = ""
    if madrid is not None:
        club = (f'<section class="season-card search-group search-start-madrid" data-kind="club"'
                f' aria-labelledby="search-start-madrid"><div class="season-card-head">'
                f'<h2 id="search-start-madrid">{e(MADRID_REF.name)}</h2></div>'
                f'<ol class="search-list">{_row(_hit(madrid, 0, index), links)}</ol>'
                f'{_squad(index, links)}</section>')
    return f'<div class="search-start">{club}{leagues}</div>'


def squad_order(hits: Iterable[Hit]) -> list[Hit]:
    """``search_copy.SQUAD_ORDER``: by shirt number (Wikipedia's squad list), a player with
    none after, then A to Z (the folded name); the key keeps two of one name apart."""
    return sorted(hits, key=lambda h: (not (h.mark or "").isdigit(),
                                       int(h.mark) if (h.mark or "").isdigit() else 0,
                                       search_fold(h.name), h.key))


def _squad(index: Index, links: ui.Links) -> str:
    """No search yet: Real Madrid's squad as the search holds it, a chip a player (his shirt
    number and his name), each to his page."""
    hits = squad_order(_hit(x, 0, index) for x in index.entries
                       if x.kind == "player" and x.madrid)
    chips = []
    for hit in hits:
        href = _link(hit, links)
        body = (f'<span class="search-chip-mark" aria-hidden="true">{e(hit.mark or "—")}</span>'
                f'<span class="search-chip-name">{e(hit.name)}</span>'
                + (f'<span class="sr-only">, {e(hit.mark_said)}</span>' if hit.mark_said else ""))
        inner = (f'<a class="search-chip" href="{e(href)}">{body}</a>' if href
                 else f'<span class="search-chip">{body}</span>')
        chips.append(f'<li>{inner}</li>')
    if not chips:
        return ""
    return (f'<div class="search-squad"><h3 class="search-squad-head">{e(copy.SQUAD_TITLE)} '
            f'<span class="season-card-meta">{len(chips)}</span></h3>'
            f'<ul class="search-chips">{"".join(chips)}</ul>'
            f'<p class="ui-order">{e(copy.SQUAD_ORDER)}</p></div>')


def _coverage(index: Index) -> str:
    return copy.coverage_line(index.covered, index.loading, keyless=index.keyless,
                              squad=bool(index.players))


def _freshness(index: Index, now: datetime) -> Freshness:
    checked = min((v.freshness.checked for v in index.views), default=now.isoformat())
    # The coverage line under the results says what isn't held yet: the catalogue's own
    # partial lines would say it twice.
    return Freshness(through=None, checked=checked, lines=(), partial=bool(index.loading))


def _shown(freshness: Freshness) -> Freshness:
    """The freshness line as the page prints it: the coverage line already says what is
    still loading, so the line isn't marked partial a second time (the reply's lifetime is
    still the degraded one)."""
    return Freshness(through=freshness.through, checked=freshness.checked,
                     lines=freshness.lines, partial=False)


def _credits(index: Index) -> list[str]:
    used = {c for v in index.views for c in v.credits}
    return [c for c in CREDIT_ORDER if c in used and c in site_nav.SOURCES]


# ------------------------------------------------------------------ routes


def _canonical(request: Request) -> list[tuple[str, str]] | None:
    """The canonical query where the address asked differs; ``None`` where it is canonical."""
    asked = list(request.query_params.multi_items())
    pairs = canon.search_query(dict(request.query_params))
    return None if asked == pairs else pairs


@router.get("/search", response_class=HTMLResponse)
async def search_page(request: Request) -> Response:
    found = season(request)
    pairs = _canonical(request)
    if pairs is not None:
        return canon.permanent("/search", pairs, private=found.private)
    q = canon.search_q(request.query_params.get("q"))
    kind = canon.search_type(request.query_params.get("type"))
    catalog, links = found.catalog, found.links
    now = catalog.now()
    index = await _index(catalog)
    hits = search(index, q)
    counts = {k: sum(1 for h in hits if h.kind == k) for k in KINDS}
    answer = copy.answer(q, counts)
    if q and not hits:
        # Never an absence claim while a covered list is unread, or for a kind this mode
        # doesn't index (V1-A2-06, V1-B1-24).
        if index.loading:
            answer = copy.not_read_yet(q, index.loading)
        elif index.keyless:
            answer = copy.keyless_none(q)
    if q:
        groups = [_group(k, [h for h in hits if h.kind == k], q, every=kind != "all",
                         links=links)
                  for k in KINDS if (kind in ("all", k)) and any(h.kind == k for h in hits)]
        if not hits:
            primary = ui.empty(answer, href="/search", action=copy.CLEAR)
        elif not groups:
            primary = ui.empty(copy.none_of_kind(kind, q), href=_href(q),
                               action=copy.TYPE_NAMES["all"])
        else:
            primary = f'<div class="search-results">{"".join(groups)}</div>'
        controls = _field(q, kind) + (_strip(q, kind, counts) if hits else "")
    else:
        primary = _start(index, links)
        controls = _field(q, kind, autofocus=False)
    primary += (ui.order_line(copy.ORDER_LINE) if hits else "") + \
        f'<p class="search-coverage">{e(_coverage(index))}</p>'
    freshness = _freshness(index, now)
    credits = _credits(index)
    about = [copy.RULE_LINE, copy.ORDER_LINE, copy.SOURCE_LINE, _coverage(index)]
    if credits:
        about.append("Sources used on this page: "
                     + ", ".join(site_nav.SOURCES[c].name for c in credits) + ".")
    slots = {"scope": f'<p class="page-scope">{e(site_nav.current_season(madrid_day(now)))}'
                      "</p>",
             "title": e(copy.TITLE), "answer": e(answer), "actions": "",
             "controls": controls, "primary": primary, "tabs": "",
             "freshness": ui.freshness_line(_shown(freshness), delay=False),
             "about": ui.about(about)}
    canonical = "/search" + _query(canon.search_query({"q": q, "type": kind}))
    page = site_nav.page(request, "search", slots=slots, sources=credits, canonical=canonical)
    state = "degraded" if freshness.partial else "search"
    return http.html(page, state, private=found.private)


@router.get("/api/season/search/panel", response_class=HTMLResponse)
async def search_panel(request: Request) -> Response:
    """The suggestions for a search (PR 6.7): up to eight results in the declared order, the
    count to read out, and the way to every result. Cacheable for an hour (PLATFORM 3.6)."""
    found = season(request)
    pairs = _canonical(request)
    if pairs is not None:
        return canon.permanent("/api/season/search/panel", pairs, private=found.private)
    q = canon.search_q(request.query_params.get("q"))
    index = await _index(found.catalog)
    hits = search(index, q) if len(search_fold(q)) >= 2 else []
    shown = hits[:SUGGESTED]
    options = "".join(
        _row(h, found.links).replace('<li class="search-row"',
                                     '<li class="search-row search-option"', 1)
        for h in shown)
    said = copy.suggestion_count(len(shown), len(hits))
    every = (f'<a class="search-suggest-all" href="{e(_href(q))}">'
             f"{e(copy.show_all(len(hits)))}</a>" if len(hits) > len(shown) else "")
    body = (f'<div class="search-suggest" data-count="{e(said)}" data-found="{len(hits)}">'
            f'<ol class="search-list search-suggest-list">{options}</ol>{every}</div>') if q else ""
    state = "degraded" if index.loading else "search"
    return http.html(body, state, api=True, private=found.private)
