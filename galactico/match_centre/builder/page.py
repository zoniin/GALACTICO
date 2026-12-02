"""The lineup builder's page (``/lineup/builder``) and its fragment (PLAN L3-A; REC 8, PR 6.9;
granted at root step L2, L2-A R1).

**What the page is.** Against a chosen opponent, the formation and the XI the reader's
per-position criteria pick, why each player is picked, and how the pick changes when the
criteria, the opponent, a lock or an unavailable player change. It reads exactly the object the
JSON reads (M-02), only through ``routes``' public functions: ``read``, ``parse_query``,
``resolve``, ``settle_hypothetical``, ``clubs``, ``canonical_pairs``, ``query_text``,
``compose``, ``options``, ``check``, ``slot_list`` (a position's whole list) and ``ties`` (who
is in every tied XI); and the opponent card's ``read_card``. The server writes
every sentence, every order and every link (R10): each control is a link or a GET form whose
address the server wrote, so the page works with script off, and with script on
``web/season/builder.js`` asks this module's fragment (``/api/season/lineup/builder/panel``,
the page's ``<main>`` for the same address) and puts it in place, the browser never ordering
a player or picking anything.

**Top to bottom** (ADR-0034's template, REC 8.2):

- the scope, the question as the H1 ("Which XI do your criteria pick against Norte?"), the
  server's answer, then the actions: "Open on the lineup board" (LB-6, ``share.board``),
  "Copy link" (``share.path``, the fixture named), "Save on this device" and "Undo" (the
  browser's, in ``localStorage`` and the session's history);
- the controls: the opponent (Real Madrid's next five fixtures, then another club, home or
  away), the criteria presets and "Adjust criteria", one list per family with each criterion's
  Move up, Move down, direction, window, floor and Remove, and "Add a criterion";
- the board (``lineup.css``'s pitch and shirts, ``studio.FORMATIONS``' coordinates): each
  plate's number and name, its place on its position's list where he is not first, a ring
  where his article lists only a position next to it, or none in its line, a padlock where
  locked; gold on
  the selected plate only (LB-7). Beside it on a wide screen, under it on a narrow one (a sheet
  on a phone, with script), "Why he is picked" for each of the eleven: the server's sentence,
  each active criterion's value with its source and date (LB-2), the next two on the list,
  where else he is listed, and Lock here, Mark unavailable, Swap;
- the formations compared, each shape's XI as a mini board with its first choices, players
  in a position their article lists (any listed position, D02) and each active criterion's
  sum over its eleven (REC 4.2), one choice away;
  and the reader's own formation rules (PLAN L5-B, REC 4.5): a form that reads as the rule
  ("If Norte's goals conceded is at least …, pick …"), each fact's value for this opponent as
  the reply states it, and, with rules of his in force, the server's verdict, the rules in the
  order tried (Move up, Remove), the rules against Real Madrid's next fixtures and the
  Heuristic label (ADR-0001); none is written for him;
- the bench (by position, then shirt number: ``studio.ORDER``, never re-ordered by the pick)
  and availability (the reader's unavailable players, and the matchday-squad fact with its one
  button, never applied by default);
- the disclosures: the opponent's facts (``opponent.read_card``), the list for each position,
  the ties, what this cannot know; the freshness line; "About these numbers" (LB-5's line
  verbatim, the denials, the rules, the registered check's lines, every criterion's definition).

**States.** A link the grammar refuses, or that names a shirt number, a fixture or a club this
page does not list: a 422 with its one sentence and the default pick below (REC 8.6). No squad
list (Wikipedia down): the designed 503, never kept. No further fixture: the club picker alone.
A conflict: the board's positions drawn empty, with the sentence and its repairs. An edited
lineup (``xi=``, eleven shirt numbers in slot order, ``routes.check``): the board as the reader
set it, against the pick, position by position.

**Addresses.** One canonical address per view, as the API's (``canonical_pairs``), plus the
page's own extras in a fixed order: ``xi`` (an edited lineup), ``list`` (the position whose
whole list is open), ``ties`` (who is in every tied XI); anything else is a 308. Cache states
as the API's: ``builder``, ``degraded`` where the pick's reads were partial (the opponent's card
names what it has not read, line by line, and does not shorten the page's lifetime),
``missing`` for a 422; a 503 carries no lifetime.

Claim: every number on the page is a field of the pick's reply or of the card's, or a count of
its rows (a test recomputes them). Non-claim: nothing here combines criteria into one number
per player, orders a list the reply did not order, or says a pick will play (R1a).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import replace
from datetime import date
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ... import site_nav
from ..freshness import day_label
from ..season import canon, crosswalk, http
from ..season import markup as ui
from ..season.competitions import BY_SLUG
from ..season.model import TeamRef
from ..season.views import season
from ..season.views.following import covers, read_named
from ..studio import FORMATIONS, ROLE_NAMES
from . import assign as a
from . import criteria as c
from . import page_copy as copy
from . import routes as api
from . import rules as own
from . import sentences as say
from .opponent import read_card

__all__ = ["router", "PATH", "PANEL", "EXTRAS", "GROUP_NAMES", "compose_page"]

e = ui.e
PATH = "/lineup/builder"
PANEL = api.PREFIX + "/panel"
EXTRAS = ("xi", "list", "ties")
"""The page's own parameters, after the API's, in this order (never in the API's link)."""
PARTS = ("list", "ties")
"""The fragment's parts besides the page's ``<main>``: one position's whole list, the ties'
membership (each asked when its disclosure opens)."""
ROLE_ORDER = tuple(ROLE_NAMES)
GROUP_NAMES = {"GK": "Goalkeepers", "DF": "Defenders", "MF": "Midfielders", "FW": "Forwards"}
_GROUPS = ("GK", "DF", "MF", "FW")
_FD = "football_data_org"
_TEMPLATE = site_nav.WEB / "season" / "builder.html"
_FLOORS = (1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20)
"""The floors offered for a count with no window (a window's floors run 1 to its N)."""

router = APIRouter()


# ------------------------------------------------------------------ small parts


def _icon(path: str, cls: str = "bd-icon") -> str:
    return (f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true" focusable="false">'
            f"{path}</svg>")


_PITCH = _icon('<rect x="3" y="3.5" width="14" height="13" rx="1.6" fill="none" '
               'stroke="currentColor" stroke-width="1.6"/><path d="M3 10h14" '
               'stroke="currentColor" stroke-width="1.4"/><circle cx="10" cy="10" r="2.2" '
               'fill="none" stroke="currentColor" stroke-width="1.4"/>')
_LINK = _icon('<path d="M8.6 11.4a3 3 0 0 0 4.2 0l2.6-2.6a3 3 0 0 0-4.2-4.2l-.9.9M11.4 8.6a3 '
              '3 0 0 0-4.2 0L4.6 11.2a3 3 0 0 0 4.2 4.2l.9-.9" fill="none" '
              'stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>')
_SAVE = _icon('<path d="M5 3.5h8.2L16.5 7v9.5h-11.5z M7.5 3.5v4h5v-4 M7.5 16.5v-5h5v5" '
              'fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>')
_UNDO = _icon('<path d="M7.5 5.5 4 9l3.5 3.5M4.5 9h7a4 4 0 0 1 0 8H9" fill="none" '
              'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
              'stroke-linejoin="round"/>')
_LOCK = _icon('<rect x="4.5" y="9" width="11" height="8" rx="1.6" fill="currentColor"/>'
              '<path d="M7 9V6.6a3 3 0 0 1 6 0V9" fill="none" stroke="currentColor" '
              'stroke-width="1.8"/>', "bd-lock-icon")
_UP = _icon('<path d="M10 15V5M5.5 9.5 10 5l4.5 4.5" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
_DOWN = _icon('<path d="M10 5v10M5.5 10.5 10 15l4.5-4.5" fill="none" stroke="currentColor" '
              'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
_FLIP = _icon('<path d="M6.5 15V5M3.5 8 6.5 5l3 3M13.5 5v10M10.5 12l3 3 3-3" fill="none" '
              'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
              'stroke-linejoin="round"/>')
_CROSS = _icon('<path d="M5.5 5.5l9 9M14.5 5.5l-9 9" fill="none" stroke="currentColor" '
               'stroke-width="1.8" stroke-linecap="round"/>')
_PLUS = _icon('<path d="M10 4.5v11M4.5 10h11" fill="none" stroke="currentColor" '
              'stroke-width="1.8" stroke-linecap="round"/>')
_SWAP = _icon('<path d="M4 7h11.5M12.5 4l3 3-3 3M16 13H4.5M7.5 10l-3 3 3 3" fill="none" '
              'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
              'stroke-linejoin="round"/>')
_OUT = _icon('<circle cx="10" cy="10" r="6.5" fill="none" stroke="currentColor" '
             'stroke-width="1.7"/><path d="M5.6 14.4l8.8-8.8" stroke="currentColor" '
             'stroke-width="1.7"/>')

_TICK = _icon('<path d="M4.5 10.5 8.2 14l7.3-8" fill="none" stroke="currentColor" '
              'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>',
              "bd-seen-icon")
_NOT = _icon('<path d="M6 6l8 8M14 6l-8 8" fill="none" stroke="currentColor" '
             'stroke-width="2.2" stroke-linecap="round"/>', "bd-seen-icon")
_PAST = _icon('<path d="M4.2 10a5.8 5.8 0 1 0 1.7-4.1M4 3.5v3h3" fill="none" '
              'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
              'stroke-linejoin="round"/><path d="M10 7v3.2l2.2 1.4" fill="none" '
              'stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>')
_SEEN = {True: "yes", False: "no"}
_FOLD_CHEVRON = _icon('<path d="M5.5 8 10 12.5 14.5 8" fill="none" stroke="currentColor" '
                      'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
                      "bd-fold-chevron")
_SLIDERS = _icon('<path d="M4 6h7M15 6h1M4 14h1M9 14h7" fill="none" stroke="currentColor" '
                 'stroke-width="1.7" stroke-linecap="round"/><circle cx="13" cy="6" r="2" '
                 'fill="none" stroke="currentColor" stroke-width="1.7"/><circle cx="7" cy="14" '
                 'r="2" fill="none" stroke="currentColor" stroke-width="1.7"/>', "bd-fold-icon")

_MARKINGS = (
    '<svg class="ln-markings" viewBox="0 0 640 440" preserveAspectRatio="none" '
    'aria-hidden="true" focusable="false"><g fill="none"><rect x="17" y="16" width="606" '
    'height="408" rx="1"/><path d="M17 220H623 M194 16v62h252V16 M252 16v25h136V16 M194 '
    '424v-62h252v62 M252 424v-25h136v25"/><ellipse cx="320" cy="220" rx="59" ry="45"/><path '
    'd="M279 78q41 32 82 0 M279 362q41-32 82 0 M17 27q11 0 11-11 M612 16q0 11 11 11 M17 413q11 '
    '0 11 11 M612 424q0-11 11-11"/></g><g class="ln-spots"><circle cx="320" cy="220" r="2.8"/>'
    '<circle cx="320" cy="62" r="2.5"/><circle cx="320" cy="378" r="2.5"/></g></svg>')
_MINI_MARKINGS = _MARKINGS.replace('class="ln-markings"', 'class="bd-mini-lines"')
"""A mini board's markings: the board's own pitch, drawn small."""


_LAZY: ContextVar[str | None] = ContextVar("builder_adjust_lazy", default=None)
"""The fragment's address for Adjust criteria's body (C15): set while a ``/panel`` reply is
composed (the script swapped it in, so the script fetches the body when the reader opens it);
``None`` for the first HTML, which keeps the body for a reader without script."""

_ADJUST_BODY: ContextVar[list[str] | None] = ContextVar("builder_adjust_body", default=None)
"""Where ``part=adjust`` collects the body it returns (the page's own, composed the same way)."""

_MATCH: ContextVar[str | None] = ContextVar("builder_replay_match", default=None)
"""The played match a replay view is composed for (its link's ``match=`` token), else
``None``: every link and form of that view keeps it first, as ``routes.replay``'s link does,
except the ones that leave the replay (a fixture, another club)."""


def _with_match(pairs: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    token = _MATCH.get()
    if token is None or any(k in ("match", "fixture", "opponent") for k, _ in pairs):
        return list(pairs)
    return [("match", token), *pairs]


def _href(query: api.Query, extra: Sequence[tuple[str, str]] = (), *,
          keep: bool = True) -> str:
    pairs = api.canonical_pairs(query, extra=extra)
    if keep:
        pairs = _with_match(pairs)
    return PATH + (f"?{api.query_text(pairs)}" if pairs else "")


def _raw(text: str | None) -> str:
    """The page's address for a query the reply wrote (a repair, "Mark them unavailable"),
    the replay's match kept first."""
    token = _MATCH.get()
    if token is not None:
        text = f"match={token}" + (f"&{text}" if text else "")
    return f"{PATH}?{text}" if text else PATH


def _go(href: str, body: str, cls: str, *, key: str | None = None, said: str | None = None,
        label: str | None = None, current: bool = False, extra: str = "") -> str:
    """A link that changes the pick: an ordinary GET the page answers, which the page's
    script asks as a fragment instead (``data-bd-go``)."""
    attrs = [f'class="{cls}"', f'href="{e(href)}"', "data-bd-go"]
    if key:
        attrs.append(f'data-bd-key="{e(key)}"')
    if said:
        attrs.append(f'data-bd-said="{e(said)}"')
    if label:
        attrs.append(f'aria-label="{e(label)}"')
    if current:
        attrs.append('aria-current="true"')
    if extra:
        attrs.append(extra)
    return f"<a {' '.join(attrs)}>{body}</a>"


def _hidden(pairs: Iterable[tuple[str, str]], skip: Iterable[str] = ()) -> str:
    left_out = set(skip)
    return "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in pairs
                   if k not in left_out)


def _form(body: str, pairs: Iterable[tuple[str, str]], skip: Iterable[str], *, cls: str,
          label: str | None = None) -> str:
    """A GET form to the page whose one choice is a field; its other fields are the view's own
    (hidden), so the address it sends differs from this one by that choice alone. The page
    answers a spelling out of the canonical one with a 308 (the script follows it)."""
    named = f' aria-label="{e(label)}"' if label else ""
    pairs = _with_match(list(pairs))
    return (f'<form class="{cls}" method="get" action="{PATH}" data-bd-form{named}>'
            f"{_hidden(pairs, skip)}{body}"
            f'<button class="ui-btn bd-apply" type="submit">{copy.APPLY}</button></form>')


_SHAPE = re.compile(r"\b\d-\d-\d(?:-\d)?\b")


def _nobreak(text: str) -> str:
    """``text`` escaped, each formation in it ("4-2-3-1") kept on one line."""
    return _SHAPE.sub(lambda m: f'<span class="bd-nobreak">{m.group(0)}</span>', e(text))


def _family_words(family: str) -> str:
    return c.FAMILY_WORDS[family]


def _day(text: str | None, today: date) -> str | None:
    if not text:
        return None
    try:
        return day_label(date.fromisoformat(text[:10]), today)
    except ValueError:
        return None


def _source_name(provider: str | None) -> str:
    """A source as a fact's row names it ("Wikipedia", "football-data.org")."""
    if provider in copy.SOURCE_NAMES:
        return copy.SOURCE_NAMES[provider]
    if provider and provider in site_nav.SOURCES:
        return site_nav.SOURCES[provider].name
    return provider or ""


def _team(item: Mapping[str, Any]) -> TeamRef:
    return TeamRef(item["key"], item.get("fd_id"), item["name"], item["short"], item["plate"])


# ------------------------------------------------------------------ the link's changes


def _lists_with(query: api.Query, family: str, tokens: Sequence[c.Token]) -> api.Query | None:
    """The query with one family's list replaced (``None`` where the grammar refuses it)."""
    lists = dict(query.criteria.lists)
    lists[family] = tuple(tokens)
    if not lists[family]:
        return None
    text = ";".join(f"{f}:{','.join(t.text for t in lists[f])}" for f in c.FAMILIES)
    found = c.normalise(text, query.criteria.preset)
    if isinstance(found, c.Refusal):
        return None
    return replace(query, criteria=found)


def _every_family(query: api.Query, family: str) -> api.Query | None:
    """Every family takes this family's list, each keeping only the criteria offered for it
    (a family left with none keeps its own)."""
    source = query.criteria.lists[family]
    text = []
    for other in c.FAMILIES:
        tokens = [t for t in source if other in c.CATALOGUE[t.id].families] or list(
            query.criteria.lists[other])
        text.append(f"{other}:{','.join(t.text for t in tokens)}")
    found = c.normalise(";".join(text), query.criteria.preset)
    return None if isinstance(found, c.Refusal) else replace(query, criteria=found)


def _preset(query: api.Query, preset: str) -> api.Query:
    return replace(query, criteria=c.normalise("", preset))


def _fixture(query: api.Query, key: str | None) -> api.Query:
    return replace(query, fixture=key, opponent=None, venue=None, competition=None)


def _shape(query: api.Query, formation: str) -> api.Query:
    if formation == "auto":
        return replace(query, formation="auto", rule="first", most=None)
    return replace(query, formation=formation, rule="keep", most=None)


def _rule(query: api.Query, rule: str) -> api.Query | None:
    if rule.startswith("most."):
        token = c.parse_token(rule[5:])
        if isinstance(token, c.Refusal):
            return None
        return replace(query, formation="auto", rule=f"most.{token.text}", most=token)
    return replace(query, formation="auto", rule=rule, most=None)


def _sorted_locks(items: Iterable[tuple[str, int]]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted(items, key=lambda item: ROLE_ORDER.index(item[0])))


def _lock(query: api.Query, role: str, number: int) -> api.Query:
    kept = [(r, n) for r, n in query.locks if r != role and n != number]
    return replace(query, locks=_sorted_locks([*kept, (role, number)]),
                   out=tuple(n for n in query.out if n != number))


def _unlock(query: api.Query, role: str) -> api.Query:
    return replace(query, locks=tuple((r, n) for r, n in query.locks if r != role))


def _mark_out(query: api.Query, number: int) -> api.Query:
    return replace(query, out=tuple(sorted({*query.out, number})),
                   locks=tuple((r, n) for r, n in query.locks if n != number))


def _make_available(query: api.Query, number: int) -> api.Query:
    return replace(query, out=tuple(n for n in query.out if n != number))


# ------------------------------------------------------------------ the header


def _actions(reply: Mapping[str, Any] | None, board: str | None = None, *,
             share: tuple[str, str] | None = None, save: str | None = None) -> str:
    """The page's actions; ``board`` is "Open on the lineup board"'s address where it is not
    the pick's (an edited lineup's)."""
    parts = []
    board = board or (reply["share"]["board"] if reply is not None else None)
    if board:
        parts.append(f'<a class="ui-btn ui-btn-primary bd-board-link" '
                     f'href="{e(board)}">{_PITCH}{copy.OPEN_BOARD}</a>')
    if reply is not None:
        # Copy link is a link to the share address (with script off it opens it; with script
        # the kit copies it: V1-B2-08). Save keeps the criteria alone, never the fixture, so
        # a saved set always opens against the next fixture (V1-B2-07).
        path, copied = share or (reply["share"]["path"], reply["share"]["copied"])
        parts.append(f'<a class="ui-btn page-copy" href="{e(path)}" '
                     f'data-bd-copy="{e(path)}" data-bd-copied="{e(copied)}">'
                     f"{_LINK}{copy.COPY_LINK}</a>")
        parts.append(f'<button type="button" class="ui-btn" data-bd-save="{e(save or PATH)}" '
                     f'data-bd-saved="{e(copy.SAVED)}" data-bd-failed="{e(copy.SAVE_FAILED)}" '
                     f"hidden>{_SAVE}{copy.SAVE}</button>")
    parts.append(f'<button type="button" class="ui-btn" data-bd-undo hidden disabled>{_UNDO}'
                 f"{copy.UNDO}</button>")
    parts.append(f'<a class="ui-btn ui-btn-ghost" data-bd-open-saved hidden href="{PATH}">'
                 f"{copy.OPEN_SAVED}</a>")
    parts.append(f'<span class="bd-busy" role="status" data-bd-busy hidden>{copy.PICKING}'
                 "</span>")
    return "".join(parts)


def _fold(key: str, said: str, body: str, mark: str) -> str:
    """V4-05, X-02: one step (the opponent, the criteria) behind a summary line that says what
    is chosen, "Opponent: Norte, home · Change". On every width the two steps sit with the
    board, closed, so the board is on the first screen (beside it from 1100 px, above Why;
    under it below): each opens in place, with script or without (a ``details`` needs none). A
    ``details`` with an id: a view swapped in keeps the ones the reader had open."""
    name, _, value = said.partition(": ")
    return (f'<details class="bd-fold" id="bd-fold-{key}" data-bd-fold>'
            f'<summary class="bd-fold-summary">{mark}'
            f'<span class="bd-fold-text"><span class="bd-fold-name">{e(name)}:</span> '
            f'<span class="bd-fold-value">{e(value)}</span></span>'
            f'<span class="bd-fold-act"><span class="bd-fold-sep"> · </span>'
            f'<span class="bd-fold-change">{copy.FOLD_CHANGE}</span>'
            f'<span class="bd-fold-close">{copy.FOLD_CLOSE}</span>{_FOLD_CHEVRON}</span>'
            f"</summary>{body}</details>")


def _fold_opponent(fixture: Any | None, replay: Mapping[str, Any] | None, today: date) -> str:
    """The opponent's summary words and mark: the fixture's club and venue, a replay's club and
    day."""
    if replay is not None:
        return copy.fold_opponent(replay["opponent"], replay.get("day"))
    if fixture is None:
        return copy.fold_opponent(None, None)
    return copy.fold_opponent(fixture.opponent.short,
                              copy.FOLD_VENUES.get(fixture.venue, fixture.venue))


def _fold_criteria(reply: Mapping[str, Any], menus: Mapping[str, Any]) -> str:
    criteria = reply["criteria"]
    label = next((p["label"] for p in menus["presets"] if p["id"] == criteria["preset"]),
                 criteria["preset"])
    return copy.fold_criteria(label, bool(criteria["adjusted"]), len(criteria.get("off") or ()))


def _step(n: int, text: str, ident: str) -> str:
    return (f'<h2 class="bd-step" id="{ident}"><span class="bd-step-n" aria-hidden="true">{n}'
            f"</span>{e(text)}</h2>")


def _fixture_card(item: Mapping[str, Any], query: api.Query, *, href_key: str | None,
                  current: bool, today: date) -> str:
    team = _team(item["opponent"])
    mark = {"home": copy.HOME, "away": copy.AWAY, "neutral": "Neutral ground"}[item["venue"]]
    when = ui.time_tag(item["kickoff_utc"], "day") if item.get("kickoff_utc") else e(
        _day(item["day"], today) or "")
    clock = (ui.time_tag(item["kickoff_utc"], "time")
             if item.get("kickoff_utc") and item.get("status") == "TIMED" else "")
    body = (f'<span class="bd-fixture-when">{when}'
            + (f' <span class="bd-fixture-time">{clock}</span>' if clock else "")
            + "</span>"
            f'<span class="bd-fixture-club">{ui.club_plate(team, 32)}'
            f'<span class="bd-fixture-name">{e(team.short)}</span></span>'
            f'<span class="bd-fixture-meta">{e(mark)} · {e(item["competition"]["name"])}</span>')
    target = _fixture(query, href_key)
    label = f"{item['label']}"
    return _go(_href(target, keep=False), body, "bd-fixture", key=f"fixture-{item['key']}",
               current=current, label=label, said=label)


def _another_club(menus: Mapping[str, Any], query: api.Query, fixture: Any | None) -> str:
    """Another club: a GET form of the clubs Real Madrid meet in La Liga and the Champions
    League (``routes.clubs``' order), home or away."""
    chosen = fixture.opponent.key if fixture is not None and fixture.hypothetical else None
    venue = fixture.venue if fixture is not None and fixture.hypothetical else "home"
    groups: dict[str, list[str]] = {}
    for club in menus["clubs"]:
        name = BY_SLUG[club["competition"]].name
        selected = " selected" if club["key"] == chosen else ""
        groups.setdefault(name, []).append(
            f'<option value="{e(club["key"])}"{selected}>{e(club["name"])}</option>')
    options = "".join(f'<optgroup label="{e(name)}">{"".join(items)}</optgroup>'
                      for name, items in groups.items())
    pairs = [p for p in api.canonical_pairs(query)
             if p[0] not in ("fixture", "opponent", "venue", "competition")]
    venues = "".join(
        f'<label class="bd-venue"><input type="radio" name="venue" value="{v}"'
        f'{" checked" if v == venue else ""}><span>{label}</span></label>'
        for v, label in (("home", copy.HOME), ("away", copy.AWAY)))
    body = (f'<label class="bd-field"><span class="bd-field-label">{copy.CLUB}</span>'
            f'<select name="opponent" class="ui-select">{options}</select></label>'
            f'<fieldset class="bd-venues"><legend class="sr-only">Venue</legend>{venues}'
            "</fieldset>")
    form = (f'<form class="bd-club-form" method="get" action="{PATH}" data-bd-form '
            f'data-bd-key="another-club">{_hidden(pairs)}{body}'
            f'<button class="ui-btn ui-btn-primary" type="submit">{copy.PICK_AGAINST}</button>'
            "</form>")
    current = chosen is not None
    marked = ' aria-current="true"' if current else ""
    return (f'<details class="bd-another" data-bd-key="another">'
            f'<summary class="bd-fixture bd-fixture-another"{marked}>'
            f'<span class="bd-fixture-when">{copy.ANOTHER_CLUB}</span>'
            f'<span class="bd-fixture-club"><span class="bd-plus" aria-hidden="true">{_PLUS}'
            f'</span><span class="bd-fixture-name">'
            f'{e(fixture.opponent.short) if current else "Any club"}</span></span>'
            f'<span class="bd-fixture-meta">La Liga · Champions League</span></summary>'
            f'<div class="bd-another-body"><p class="bd-note">{copy.ANOTHER_CLUB_NOTE}</p>'
            f"{form}</div></details>")


def _past_matches(menus: Mapping[str, Any], query: api.Query,
                  replay: Mapping[str, Any] | None) -> str:
    """Past matches (REC 8.3, 8.10): a GET form of Real Madrid's played matches
    (``routes.options``' ``past``, newest first), which opens the replay of one."""
    past = menus.get("past") or []
    if not past:
        return ""
    chosen = _MATCH.get() if replay is not None else None
    options = "".join(
        f'<option value="{e(m["key"])}"{" selected" if m["key"] == chosen else ""}>'
        f'{e(m["label"])}</option>' for m in past)
    pairs = [p for p in api.canonical_pairs(query)
             if p[0] not in ("fixture", "opponent", "venue", "competition")]
    form = (f'<form class="bd-past-form" method="get" action="{PATH}" data-bd-form '
            f'data-bd-key="past-match"><label class="bd-field"><span class="bd-field-label">'
            f'{copy.MATCH}</span><select name="match" class="ui-select">{options}</select>'
            f"</label>{_hidden(pairs)}"
            f'<button class="ui-btn ui-btn-primary" type="submit">{copy.REPLAY_GO}</button>'
            "</form>")
    current = replay is not None
    marked = ' aria-current="true"' if current else ""
    name = e(replay["opponent"]) if current else "Any played match"
    meta = e(replay["meta"]) if current else copy.PAST_MATCHES_META
    return (f'<details class="bd-past" data-bd-key="past">'
            f'<summary class="bd-fixture bd-fixture-another"{marked}>'
            f'<span class="bd-fixture-when">{copy.PAST_MATCHES}</span>'
            f'<span class="bd-fixture-club"><span class="bd-plus" aria-hidden="true">{_PAST}'
            f'</span><span class="bd-fixture-name">{name}</span></span>'
            f'<span class="bd-fixture-meta">{meta}</span></summary>'
            f'<div class="bd-another-body"><p class="bd-note">{copy.PAST_MATCHES_NOTE}</p>'
            f"{form}</div></details>")


def _opponents(menus: Mapping[str, Any], query: api.Query, fixture: Any | None,
               today: date, replay: Mapping[str, Any] | None = None) -> str:
    cards = []
    for n, item in enumerate(menus["fixtures"]):
        current = (fixture is not None and not fixture.hypothetical
                   and fixture.key == item["key"])
        cards.append(_fixture_card(item, query, href_key=None if n == 0 else item["key"],
                                   current=current, today=today))
    cards.append(_another_club(menus, query, fixture))
    past = _past_matches(menus, query, replay)
    if past:
        cards.append(past)
    note = ""
    if fixture is not None and fixture.hypothetical:
        note = f'<p class="bd-note bd-note-hypothetical">{e(say.HYPOTHETICAL)}</p>'
    return (f'<section class="bd-control bd-opponents" aria-labelledby="bd-step-1">'
            f"{_step(1, copy.STEP_OPPONENT, 'bd-step-1')}"
            f'<div class="bd-control-body">'
            f'<div class="bd-fixtures" role="list" aria-label="{copy.OPPONENT}">'
            + "".join(f'<div role="listitem" class="bd-fixture-item">{card}</div>'
                      for card in cards)
            + f"</div>{note}</div></section>")


def _presets(reply: Mapping[str, Any], menus: Mapping[str, Any], query: api.Query) -> str:
    criteria = reply["criteria"]
    items = []
    for preset in menus["presets"]:
        if not preset["available"]:
            continue
        current = preset["id"] == criteria["preset"]
        target = _preset(query, preset["id"])
        marker = (f' <span class="bd-adjusted">{copy.ADJUSTED}</span>'
                  if current and criteria["adjusted"] else "")
        items.append(_go(_href(target), f"<span>{e(preset['label'])}</span>{marker}",
                         "bd-preset", key=f"preset-{preset['id']}", current=current,
                         said=f"{preset['label']}: {preset['note']}"))
    note = next(p["note"] for p in menus["presets"] if p["id"] == criteria["preset"])
    off = "".join(f'<li>{e(line)}</li>' for line in criteria["off"])
    off_html = f'<ul class="bd-off">{off}</ul>' if off else ""
    return (f'<section class="bd-control bd-criteria" aria-labelledby="bd-step-2">'
            f"{_step(2, copy.STEP_CRITERIA, 'bd-step-2')}"
            f'<div class="bd-control-body">'
            f'<nav class="bd-presets" aria-label="{copy.CRITERIA}">{"".join(items)}</nav>'
            f'<p class="bd-preset-note">{e(note)}</p>{off_html}'
            f"{_adjust(reply, menus, query)}</div></section>")


# ------------------------------------------------------------------ adjust criteria


def _chip(query: api.Query, family: str, tokens: tuple[c.Token, ...], at: int,
          row: Mapping[str, Any], definitions: Mapping[str, Mapping[str, Any]]) -> str:
    token = tokens[at]
    criterion = token.criterion
    label = row["label"]
    words = _family_words(family)
    tools = []

    def tool(target: api.Query | None, icon: str, name: str, said: str, key: str) -> str:
        if target is None:
            return (f'<span class="bd-tool" aria-hidden="true" data-off>{icon}</span>')
        return _go(_href(target), icon, "bd-tool", key=f"{family}-{key}", label=name,
                   said=said)

    up = _lists_with(query, family, tokens[:at - 1] + (token, tokens[at - 1]) + tokens[at + 1:]
                     ) if at > 0 else None
    down = _lists_with(query, family, tokens[:at] + (tokens[at + 1], token) + tokens[at + 2:]
                       ) if at < len(tokens) - 1 else None
    tools.append(tool(up, _UP, f"Move {label} up", copy.said_move(label, words, at, len(tokens)),
                      f"{token.text}-up"))
    tools.append(tool(down, _DOWN, f"Move {label} down",
                      copy.said_move(label, words, at + 2, len(tokens)), f"{token.text}-down"))
    if criterion.reversible and token.floor is None:
        flipped = replace(token, fewer=not token.fewer)
        target = _lists_with(query, family, tokens[:at] + (flipped,) + tokens[at + 1:])
        direction = c.direction_words(flipped)
        tools.append(tool(target, _FLIP, f"{label}: {direction.lower()}",
                          copy.said_reverse(label, words, direction), f"{token.text}-flip"))
    removed = (_lists_with(query, family, tokens[:at] + tokens[at + 1:])
               if len(tokens) > 1 else None)
    tools.append(tool(removed, _CROSS, f"Remove {label}", copy.said_remove(label, words),
                      f"{token.text}-remove"))
    options = []
    if criterion.windows:
        windows = []
        for n in criterion.windows:
            floor = min(token.floor, n) if token.floor is not None else None
            changed = replace(token, window=n, floor=floor)
            target = _lists_with(query, family, tokens[:at] + (changed,) + tokens[at + 1:])
            current = n == token.window
            windows.append(_go(_href(target), str(n), "bd-window", current=current,
                               key=f"{family}-{token.text}-w{n}",
                               label=f"Last {n} matches",
                               said=copy.said_window(c.token_label(changed), words))
                           if target is not None and not current else
                           f'<span class="bd-window" aria-current="true">{n}</span>')
        options.append(f'<span class="bd-windows" role="group" aria-label="{copy.WINDOW}">'
                       f'<span class="bd-option-label" aria-hidden="true">Last</span>'
                       f'{"".join(windows)}</span>')
    if criterion.floor is not None:
        steps = range(1, (token.window or 0) + 1) if criterion.windows else _FLOORS
        choices = []
        for k in (None, *steps):
            changed = replace(token, floor=k, fewer=False if k is not None else token.fewer)
            target = _lists_with(query, family, tokens[:at] + (changed,) + tokens[at + 1:])
            if target is None:
                continue
            text = copy.NO_FLOOR if k is None else copy.floor_option(
                k, token.window if criterion.windows else None)
            selected = " selected" if k == token.floor else ""
            choices.append(f'<option value="{e(target.criteria.query)}"{selected}>{e(text)}'
                           "</option>")
        pairs = api.canonical_pairs(query)
        select = (f'<label class="bd-floor-field"><span class="bd-option-label">{copy.FLOOR}'
                  f'</span><select name="lists" class="ui-select bd-floor-select" '
                  f'data-bd-key="{e(family)}-{e(token.text)}-floor" '
                  f'aria-label="{e(copy.FLOOR)}: {e(label)}">{"".join(choices)}</select></label>')
        options.append(_form(select, pairs, ("lists",), cls="bd-floor"))
    why = (f'<span class="bd-chip-off">{e(row["why"])}</span>'
           if not row["available"] and row["why"] else "")
    definition = definitions.get(token.id, {}).get("definition", "")
    option_html = (f'<div class="bd-chip-options">{"".join(options)}</div>' if options else "")
    return (f'<li class="bd-chip"{" data-off" if not row["available"] else ""}>'
            f'<span class="bd-chip-n" aria-hidden="true">{at + 1}</span>'
            f'<span class="bd-chip-body"><span class="bd-chip-label" title="{e(definition)}">'
            f'{e(label)}</span><span class="bd-chip-dir">{e(row["direction"])}</span>{why}'
            f'</span><span class="bd-chip-tools">{"".join(tools)}</span>{option_html}</li>')


def _add_menu(query: api.Query, family: str, tokens: tuple[c.Token, ...],
              definitions: Mapping[str, Mapping[str, Any]]) -> str:
    if len(tokens) >= c.MAX_TOKENS:
        return f'<p class="bd-add-full">{copy.ADD_FULL}</p>'
    used = {t.id for t in tokens}
    items = []
    for criterion in c.CATALOGUE.values():
        if criterion.withdrawn or family not in criterion.families or criterion.id in used:
            continue
        menu = definitions.get(criterion.id, {})
        token = c.parse_token(criterion.menu)
        if isinstance(token, c.Refusal):
            continue
        target = _lists_with(query, family, (*tokens, token))
        if target is None:
            continue
        label = c.token_label(token)
        detail = e(criterion.definition)
        if menu and not menu.get("available", True) and menu.get("why"):
            detail += f'<span class="bd-add-off">{e(menu["why"])}</span>'
        items.append("<li>" + _go(
            _href(target), f'<span class="bd-add-label">{e(label)}</span>'
            f'<span class="bd-add-def">{detail}</span>', "bd-add-item",
            key=f"{family}-add-{criterion.id}", said=copy.said_add(label, _family_words(family)))
            + "</li>")
    return (f'<details class="bd-add" data-bd-key="{family}-add"><summary class="bd-add-open">'
            f'{_PLUS}{copy.ADD_CRITERION}</summary><ul class="bd-add-list">{"".join(items)}</ul>'
            "</details>")


def _adjust(reply: Mapping[str, Any], menus: Mapping[str, Any], query: api.Query) -> str:
    rows_of = reply["criteria"]["lists"]
    definitions = {item["id"]: item for item in menus["criteria"]}
    picked = reply["formation"]["picked"]
    roles = [s["role"] for s in menus["formations"].get(picked, [])]
    cards = []
    for family in c.FAMILIES:
        tokens = query.criteria.lists[family]
        chips = "".join(_chip(query, family, tokens, at, rows_of[family][at], definitions)
                        for at in range(len(tokens)))
        slots = [r for r in roles if c.family_of(r) == family]
        every = _every_family(query, family)
        same = (_go(_href(every), copy.SAME_FOR_EVERY, "bd-family-link",
                    key=f"{family}-every",
                    said=f"{copy.SAME_FOR_EVERY}: {c.FAMILY_LABELS[family]}.")
                if every is not None and every.criteria.query != query.criteria.query else "")
        slot_line = (f'<span class="bd-family-slots">{e(copy.family_slots(slots))}</span>'
                     if slots else '<span class="bd-family-slots">Not in this formation</span>')
        cards.append(
            f'<section class="bd-family" aria-labelledby="bd-family-{family}">'
            f'<header class="bd-family-head"><h3 id="bd-family-{family}">'
            f"{e(c.FAMILY_LABELS[family])}</h3>{slot_line}</header>"
            f'<ol class="bd-chips">{chips}</ol><div class="bd-family-foot">'
            f"{_add_menu(query, family, tokens, definitions)}{same}</div></section>")
    back = ""
    if reply["criteria"]["adjusted"]:
        back = _go(_href(_preset(query, query.criteria.preset)), copy.BACK_TO_PRESET,
                   "ui-btn bd-back", key="back-to-preset",
                   said=f"{copy.BACK_TO_PRESET}: {reply['criteria']['preset_label']}.")
    rules = (f'<p class="bd-adjust-rules">{e(reply["criteria"]["order"])} '
             f'{e(say.FAMILY_NOTE)}</p>')
    count = sum(len(query.criteria.lists[f]) for f in c.FAMILIES)
    # The presets not offered, each with its line (B14's gate, E-14's consequence (2)).
    notes = "".join(f'<p class="bd-note">{e(p["why"])}</p>' for p in menus["presets"]
                    if not p["available"] and p["why"])
    body = (f'{rules}<div class="bd-families">{"".join(cards)}</div>'
            f'<div class="bd-adjust-foot">{back}{notes}</div>')
    kept = _ADJUST_BODY.get()
    if kept is not None:
        kept.append(body)
    # The script's swap leaves the body out (about 80 KB of a 190 KB reply) and names where to
    # fetch it when the reader opens it (C15); the first HTML keeps it, for a reader without
    # script.
    lazy = _LAZY.get()
    fetch = f' data-bd-lazy="{e(lazy)}"' if lazy else ""
    return (f'<details class="ui-disclosure bd-adjust" id="bd-adjust" '
            f'data-kit-persist="builder-adjust"{fetch}><summary>{copy.ADJUST}'
            f'<span class="bd-adjust-count">{count} criteria in 6 lists</span></summary>'
            f'<div class="ui-disclosure-body bd-adjust-body">{"" if lazy else body}</div>'
            "</details>")


# ------------------------------------------------------------------ the board


def _plate(entry: Mapping[str, Any], *, selected: bool, kit: str, edited: bool = False,
           changed: bool = False, replay: bool = False, unread: bool = False) -> str:
    slot = entry["slot"]
    player = entry["player"]
    level = entry.get("level")
    cls = entry.get("position_class") or "D"
    locked = bool(entry.get("locked"))
    keeper = " is-keeper" if c.family_of(slot) == "GK" else ""
    mark = ""
    if level is None:
        mark = '<span class="bd-level bd-level-off" aria-hidden="true">—</span>'
    elif level > 1:
        mark = f'<span class="bd-level" aria-hidden="true">{copy.level_mark(level)}</span>'
    lock = f'<span class="bd-lock" aria-hidden="true">{_LOCK}</span>' if locked else ""
    words = copy.plate_words(ROLE_NAMES[slot], player["short"], level,
                             entry.get("class_label"), locked, entry.get("appeared"), replay,
                             unread)
    seen = ""
    if replay:
        state = _SEEN.get(entry.get("appeared"), "unknown")
        icon = {"yes": _TICK, "no": _NOT}.get(state, "?")
        seen = f'<span class="bd-seen" data-seen="{state}" aria-hidden="true">{icon}</span>'
    attrs = (f'class="ln-slot bd-slot" href="#bd-why-{slot}" id="bd-slot-{slot}" '
             f'data-slot="{slot}" data-number="{player["number"]}" data-class="{cls}" '
             f'data-level="{level if level is not None else ""}" '
             f'style="--x:{entry["x"]};--y:{entry["y"]}" aria-label="{e(words)}" '
             f'data-bd-key="slot-{slot}"')
    if selected:
        attrs += ' data-selected aria-current="true"'
    if locked:
        attrs += " data-locked"
    if changed:
        attrs += " data-changed"
    if replay:
        attrs += f' data-appeared="{_SEEN.get(entry.get("appeared"), "unknown")}"'
    return (f"<li><a {attrs}><span class=\"ln-shirt{keeper}\"><img src=\"{kit}\" alt=\"\" "
            f'draggable="false"><b>{player["number"]}</b>{seen}</span>{lock}{mark}'
            f'<span class="ln-plate"><small>{slot}</small><span>{e(player["short"])}</span>'
            "</span></a></li>")


def _empty_plate(slot: Mapping[str, Any], empty: bool) -> str:
    role = slot["role"]
    state = " data-empty" if empty else ""
    return (f'<li><span class="ln-slot bd-slot bd-slot-open"{state} data-slot="{role}" '
            f'style="--x:{slot["x"]};--y:{slot["y"]}">'
            f'<span class="ln-shirt bd-shirt-open"><b aria-hidden="true">—</b></span>'
            f'<span class="ln-plate"><span>{role}</span><span class="sr-only">'
            f'{e(slot["name"])}</span></span></span></li>')


def _rule_short(rule: str) -> str | None:
    """The board's rule, short, for a narrow phone ("First choices"; V4-05), as the rule menu
    shows it closed there (N-W06); ``None`` for a rule of the reader's."""
    if rule in say.RULES_SHORT:
        return say.RULES_SHORT[rule]
    if rule.startswith("most."):
        token = c.parse_token(rule.removeprefix("most."))
        if not isinstance(token, c.Refusal):
            return say.rule_short(rule, c.token_label(token))
    return None


def _shape_form(reply: Mapping[str, Any], query: api.Query, menus: Mapping[str, Any]) -> str:
    formation = reply["formation"]
    options = [f'<option value="auto"{" selected" if not query.chosen else ""} '
               f'data-bd-short="{e(copy.FORMATION_AUTO_SHORT)}">{copy.FORMATION_AUTO}</option>']
    for shape in menus["formation_menu"]:
        selected = " selected" if query.chosen and shape == formation["picked"] else ""
        options.append(f'<option value="{shape}"{selected}>{shape}</option>')
    select = (f'<label class="ln-formation bd-shape-field"><span>{copy.FORMATION}</span>'
              f'<select name="formation" data-bd-key="formation">{"".join(options)}</select>'
              "</label>")
    pairs = api.canonical_pairs(query)
    return _form(select, pairs, ("formation", "rule"), cls="bd-shape-form")


def _board(reply: Mapping[str, Any], query: api.Query, menus: Mapping[str, Any],
           selected: str | None, edited: Mapping[str, Any] | None, kit: str,
           back: str | None) -> str:
    formation = reply["formation"]
    picked = formation["picked"]
    conflict = reply.get("conflict")
    replay = reply.get("replay")
    if edited is not None:
        by_slot = {x["slot"]: x for x in reply["xi"]}
        entries = []
        for row in edited["slots"]:
            base = by_slot.get(row["slot"], {})
            entries.append({"slot": row["slot"], "x": base.get("x"), "y": base.get("y"),
                            "player": row["player"], "level": row["level"],
                            "position_class": row["position_class"] or "D",
                            "class_label": (c.CLASS_LABELS.get(row["position_class"])
                                            if row["position_class"] else None),
                            "locked": False, "same": row["same"]})
        plates = "".join(_plate(x, selected=x["slot"] == selected, kit=kit, edited=True,
                                changed=not x["same"]) for x in entries)
        status = (f'<span class="ln-status bd-status" data-state="edited">{copy.EDITED}'
                  "</span>")
    elif reply["xi"]:
        plates = "".join(_plate(x, selected=x["slot"] == selected, kit=kit,
                                replay=replay is not None, unread=_unread(reply))
                         for x in reply["xi"])
        rule = ("Your formation" if query.chosen else formation["rule_label"])
        # The reader's own rule chose it (L5): the status is labelled as his, dashed.
        evidence = (' data-evidence="HEURISTIC"'
                    if formation.get("evidence") == "HEURISTIC" and not query.chosen else "")
        short = None if query.chosen else _rule_short(formation.get("rule") or "")
        shown = (f'<span class="bd-status-long">{e(rule)}</span><span class="bd-status-short" '
                 f'aria-hidden="true">{e(short)}</span>' if short else e(rule))
        status = (f'<span class="ln-status bd-status" data-state="proposed"{evidence}>'
                  f"{shown}</span>")
    else:
        empty = set(conflict["slots"]) if conflict else set()
        plates = "".join(_empty_plate(s, s["role"] in empty)
                         for s in menus["formations"].get(picked, []))
        status = (f'<span class="ln-status bd-status" data-state="conflict">'
                  f"{copy.CONFLICT_HEAD}</span>")
    note = ""
    if edited is not None:
        note = (f'<div class="bd-board-note" role="status"><p>{e(edited["sentence"])}</p>'
                + (_go(back, copy.BACK_TO_PICK, "ln-pitch-btn bd-back-pick",
                       key="back-to-pick") if back else "") + "</div>")
    elif conflict:
        repairs = "".join(
            _go(_raw(r["query"]), e(r["label"]),
                "ln-pitch-btn bd-repair", key=f"repair-{n}", said=r["label"])
            for n, r in enumerate(conflict["repairs"]))
        note = (f'<div class="bd-board-note bd-board-conflict" role="status">'
                f'<p>{e(conflict["sentence"])}</p><div class="bd-repairs">{repairs}</div></div>')
    if say.LISTED_UNREAD in ((reply.get("freshness") or {}).get("lines") or ()):
        # The players' articles unread (root step W2): every list goes by the squad group, so
        # the board says why, above the pitch, not only in the freshness line at the foot.
        note = (f'<div class="bd-board-note bd-board-unread" role="status">'
                f"<p>{e(say.LISTED_UNREAD)}</p></div>") + note
    declared = (reply.get("unavailable") or {}).get("sentence")
    if declared:
        # What the reader's locks and unavailable players moved (critic W3-04): on the board,
        # where a copied link opens, not only in the availability panel under it.
        note = (f'<div class="bd-board-note bd-board-declared" role="status">'
                f'<p class="bd-changes">{e(declared)}</p></div>') + note
    history = (reply.get("criteria") or {}).get("history_note")
    if history:
        # The revision history refused and listed position alone left (critic W3-02).
        note = (f'<div class="bd-board-note bd-board-unread bd-board-history" role="status">'
                f"<p>{e(history)}</p></div>") + note
    if replay is not None and replay.get("sentence"):
        counts = "".join(
            f'<span class="bd-replay-count" data-seen="{k}">{icon}<b>{n}</b></span>'
            for k, icon, n in (("yes", _TICK, replay["appeared"]),
                               ("no", _NOT, replay["not_appeared"])))
        # With nobody's appearance settled the marks would read "0 and 0" (critic W3-01's
        # state): the sentence says why, and no count is drawn.
        counts = ("" if replay.get("everyone") is None else
                  f'<span class="bd-replay-counts" aria-hidden="true">{counts}</span>')
        note += (f'<div class="bd-board-note bd-replay-note" role="status">'
                 f'<p class="bd-replay-head"><span class="bd-replay-tag">{copy.REPLAYING}'
                 f'</span>{counts}</p><p>{e(replay["sentence"])}</p></div>')
    if reply["xi"] and replay is None:
        note += (f'<div class="bd-board-note bd-swap-note" data-bd-swap-note role="status" '
                 f'hidden><p>{copy.SWAP_HINT}</p><button type="button" class="ln-pitch-btn" '
                 f"data-bd-swap-cancel>{copy.SWAP_CANCEL}</button></div>")
    first = next((x["first_choices"] for x in formation["comparison"]
                  if x["formation"] == picked), None)
    figure = ""
    if first is not None and edited is None:
        figure = (f'<p class="bd-figure"><b>{first}</b> of {len(reply["xi"])} positions get the '
                  "first player on their list</p>")
    marks = [*copy.LEGEND_LINES, *([copy.LEGEND_EDITED] if edited is not None else []),
             *(copy.LEGEND_REPLAY if replay is not None else [])]
    legend = "".join(f'<li data-mark="{k}">{e(text)}</li>' for k, text in marks)
    return (f'<section class="ln-board bd-board" aria-labelledby="bd-board-head" '
            f'data-formation="{e(picked)}">'
            f'<div class="ln-board-bar bd-board-bar"><div class="ln-board-title">'
            f'{_step(3, copy.STEP_XI, "bd-step-3")}'
            f'<p class="bd-shape-name" id="bd-board-head"><span class="sr-only">{copy.BOARD}: '
            f"</span>{e(picked)}</p>{status}</div>{_shape_form(reply, query, menus)}</div>"
            f"{note}"
            f'<div class="ln-field bd-pitch">{_MARKINGS}'
            f'<span class="ln-direction" aria-hidden="true">{copy.ATTACK}</span>'
            f'<ol class="ln-slots bd-slots" id="bd-xi" tabindex="-1" '
            f'aria-label="{e(reply.get("names") or picked)}">'
            f"{plates}</ol></div>"
            f'<div class="ln-board-foot bd-board-foot">{figure}'
            f'<details class="bd-legend"><summary>{copy.LEGEND}</summary><ul>{legend}</ul>'
            "</details></div></section>")


# ------------------------------------------------------------------ why he is picked


def _fact_value(row: Mapping[str, Any]) -> str:
    if row["criterion"] == "pos":
        return e(row["text"])
    if row["value"] is None:
        why = f'<span class="bd-fact-why">{e(row["missing"])}</span>' if row["missing"] else ""
        return f'<span class="bd-missing">—</span>{why}'
    text = e(row["text"])
    splits = [s for s in row.get("split") or [] if s["value"]]
    if splits:
        text += ('<span class="bd-split">' + " · ".join(
            f'{e(s["competition"])} {s["value"]}' for s in splits) + "</span>")
    if row.get("floor") is not None:
        text += (f'<span class="bd-floor-mark" data-meets="{str(bool(row["meets"])).lower()}">'
                 f'{"Meets the floor" if row["meets"] else "Below the floor"}</span>')
    return text


def _unread(reply: Mapping[str, Any]) -> bool:
    """A replay while Wikipedia refuses the revision history (``routes.replay``'s
    ``unread``): a pick nobody's appearance settles says so, not that the history doesn't say
    (critic W3-01)."""
    return bool((reply.get("replay") or {}).get("unread"))


def _why(entry: Mapping[str, Any], query: api.Query, *, shown: bool, today: date,
         can_lock: bool, unread: bool = False) -> str:
    slot = entry["slot"]
    why = entry["why"]
    player = entry["player"]
    role = ROLE_NAMES[slot]
    rows = []
    for n, row in enumerate(why["facts"], start=1):
        source = _source_name(row["source"])
        when = _day(row["as_of"], today)
        gone = row["value"] is None and row["criterion"] != "pos"
        rows.append(f'<tr{" data-missing" if gone else ""}>'
                    f'<th scope="row"><span class="bd-fact-n" aria-hidden="true">{n}</span>'
                    f'{e(row["label"])}</th><td>{_fact_value(row)}</td>'
                    f'<td class="bd-fact-source">{e(source)}'
                    + (f'<span class="bd-fact-date">{e(when)}</span>' if when else "")
                    + "</td></tr>")
    table = (f'<table class="ui-table bd-facts"><caption class="sr-only">{copy.WHY_FACTS}'
             f'</caption><thead><tr><th scope="col">Criterion</th><th scope="col">Value</th>'
             f'<th scope="col">Source</th></tr></thead><tbody>{"".join(rows)}</tbody></table>')
    nexts = []
    for item in why["next"]:
        where = (f"at {say.role_words(item['slot'])}" if item["slot"]
                 else "unavailable" if item["out"] else "on the bench")
        nexts.append(f'<li><span class="bd-next-level">{copy.level_mark(item["level"])}</span>'
                     f'<span class="bd-next-name">{item["player"]["number"]} '
                     f'{e(item["player"]["short"])}</span>'
                     f'<span class="bd-next-where">{e(where)}</span>'
                     f'<span class="bd-next-fact">{e(item["text"])}</span></li>')
    next_html = (f'<div class="bd-why-block"><h4>{copy.WHY_NEXT}</h4>'
                 f'<ol class="bd-next">{"".join(nexts)}</ol></div>' if nexts else "")
    also = [f'{e(ROLE_NAMES[item["slot"]])} <span>{copy.level_mark(item["level"])}</span>'
            for item in why["also"]]
    also_html = (f'<p class="bd-why-also"><span class="bd-why-also-head">{copy.WHY_ALSO}:</span> '
                 + " · ".join(also) + "</p>" if also else "")
    number = player["number"]
    actions = []
    if entry.get("locked"):
        actions.append(_go(_href(_unlock(query, slot)), f"{_LOCK}{copy.UNLOCK}",
                           "ui-btn bd-why-action", key=f"unlock-{slot}",
                           said=f"{player['short']} unlocked."))
    elif can_lock:
        actions.append(_go(_href(_lock(query, slot, number)), f"{_LOCK}{copy.LOCK_HERE}",
                           "ui-btn bd-why-action", key=f"lock-{slot}",
                           said=f"{player['short']} locked at {say.role_words(slot)}."))
    actions.append(_go(_href(_mark_out(query, number)), f"{_OUT}{copy.MARK_UNAVAILABLE}",
                       "ui-btn bd-why-action", key=f"out-{number}",
                       said=f"{player['short']} marked unavailable."))
    replaying = "appeared" in entry
    if not replaying:
        actions.append(f'<button type="button" class="ui-btn bd-why-action" '
                       f'data-bd-swap="{slot}" hidden>{_SWAP}{copy.SWAP}</button>')
    whole = ("" if replaying else
             f'<a class="bd-why-whole" href="{e(_href(query, [("list", slot)]))}#bd-lists" '
             f'data-bd-list="{slot}">{copy.WHY_WHOLE_LIST}</a>')
    seen = ""
    if replaying:
        state = _SEEN.get(entry["appeared"], "unknown")
        text = {"yes": copy.APPEARED, "no": copy.NOT_APPEARED}.get(
            state, copy.UNREAD if unread else copy.UNSETTLED)
        icon = {"yes": _TICK, "no": _NOT}.get(state, "")
        named = entry.get("named")
        squad = (copy.NAMED if named else copy.NOT_NAMED if named is False
                 else copy.NAMED_UNKNOWN)
        seen = (f'<p class="bd-why-seen"><span class="bd-pill bd-pill-seen" data-seen="{state}">'
                f'{icon}{text}</span><span class="bd-pill bd-pill-named">{squad}</span></p>')
    place = f'<span class="bd-pill" data-level="{entry["level"]}">{e(why["place"])}</span>'
    klass = (f'<span class="bd-pill bd-pill-class" data-class="{entry["position_class"]}">'
             f'{e(entry["class_label"])}</span>')
    lock = (f'<span class="bd-pill bd-pill-lock">{_LOCK}Locked by you</span>'
            if entry.get("locked") else "")
    return (f'<section class="bd-why" id="bd-why-{slot}" data-slot="{slot}" tabindex="-1" '
            f'aria-labelledby="bd-why-{slot}-name"{" data-shown" if shown else ""}>'
            f'<header class="bd-why-head"><span class="bd-why-number" aria-hidden="true">'
            f'{number}</span><div class="bd-why-who"><p class="bd-why-role">{e(role)} · {slot}'
            f'</p><h3 id="bd-why-{slot}-name">{e(player["name"])}</h3></div>'
            f'<button type="button" class="ui-btn ui-btn-icon bd-why-close" data-bd-close '
            f'aria-label="{copy.CLOSE}" hidden>{_CROSS}</button></header>'
            f'<p class="bd-why-pills">{place}{klass}{lock}</p>{seen}'
            f'<p class="bd-why-sentence">{e(why["sentence"])}</p>{table}{next_html}{also_html}'
            f'<div class="bd-why-actions">{"".join(actions)}</div>{whole}</section>')


def _edited_why(entry: Mapping[str, Any], row: Mapping[str, Any], *, shown: bool) -> str:
    slot = row["slot"]
    player = row["player"]
    picked = row["picked"]["short"] if row.get("picked") else None
    line = copy.edited_place(player["short"], ROLE_NAMES[slot], row["level"], picked)
    return (f'<section class="bd-why" id="bd-why-{slot}" data-slot="{slot}" tabindex="-1" '
            f'aria-labelledby="bd-why-{slot}-name"{" data-shown" if shown else ""}>'
            f'<header class="bd-why-head"><span class="bd-why-number" aria-hidden="true">'
            f'{player["number"]}</span><div class="bd-why-who"><p class="bd-why-role">'
            f'{e(ROLE_NAMES[slot])} · {slot}</p><h3 id="bd-why-{slot}-name">'
            f'{e(player["name"])}</h3></div><button type="button" '
            f'class="ui-btn ui-btn-icon bd-why-close" data-bd-close aria-label="{copy.CLOSE}" '
            f"hidden>{_CROSS}</button></header>"
            f'<p class="bd-why-sentence">{e(line)}</p>'
            f'<div class="bd-why-actions"><button type="button" class="ui-btn bd-why-action" '
            f'data-bd-swap="{slot}" hidden>{_SWAP}{copy.SWAP}</button></div></section>')


def _whys(reply: Mapping[str, Any], query: api.Query, selected: str | None,
          edited: Mapping[str, Any] | None, today: date) -> str:
    can_lock = len(query.locks) < api.MAX_LOCKS
    panels = []
    if edited is not None:
        by_slot = {x["slot"]: x for x in reply["xi"]}
        for row in edited["slots"]:
            entry = by_slot.get(row["slot"])
            if row["same"] and entry is not None:
                panels.append(_why(entry, query, shown=row["slot"] == selected, today=today,
                                   can_lock=False))
            else:
                panels.append(_edited_why(entry or {}, row, shown=row["slot"] == selected))
    else:
        for entry in reply["xi"]:
            free = can_lock or entry.get("locked")
            panels.append(_why(entry, query, shown=entry["slot"] == selected, today=today,
                               can_lock=bool(free), unread=_unread(reply)))
    if not panels:
        return ""
    return (f'<aside class="bd-whys" id="bd-whys" aria-label="{copy.WHY_LABEL}">'
            f'<p class="bd-whys-head" aria-hidden="true">{copy.WHY}</p>{"".join(panels)}'
            "</aside>")


# ------------------------------------------------------------------ formations compared


def _depth(comparison: Sequence[Mapping[str, Any]]) -> int:
    """How many levels the mini boards print: up to the last level any board fills (V4-06:
    twelve levels, mostly zeros, wrapped on a phone). The reply keeps the padded vector."""
    found = [n + 1 for item in comparison if item.get("xi")
             for n, count in enumerate(item.get("levels") or ()) if count]
    return max(found, default=1)


def _mini(item: Mapping[str, Any], query: api.Query, menus: Mapping[str, Any],
          depth: int | None = None) -> str:
    formation = item["formation"]
    coords = {s["role"]: s for s in menus["formations"].get(formation, [])}
    tag = ""
    if item.get("rule_names"):
        # The shape the reader's rule names: solid where it is the pick, dashed where it
        # couldn't be taken (the formation line says why).
        tag = (f'<span class="bd-mini-tag"{"" if item["picked"] else " data-mine"}>'
               f"{copy.MINE_TAG}</span>")
    elif item["picked"]:
        tag = f'<span class="bd-mini-tag">{copy.PICKED_TAG}</span>'
    head = (f'<span class="bd-mini-head"><span class="bd-mini-shape">{e(formation)}</span>'
            f"{tag}</span>")
    if not item["xi"]:
        body = (f'{head}<span class="bd-mini-pitch bd-mini-none">{_MINI_MARKINGS}</span>'
                f'<span class="bd-mini-text">{e(item["sentence"])}</span>')
        return f'<div class="bd-mini" data-none>{body}</div>'
    dots = []
    for spot in item["xi"]:
        where = coords.get(spot["slot"])
        if where is None:
            continue
        hollow = " data-hollow" if spot["level"] > 1 else ""
        dots.append(f'<span class="bd-dot"{hollow} style="--x:{where["x"]};--y:{where["y"]}" '
                    f'title="{e(spot["slot"])} {e(spot["short"])}">{spot["number"]}</span>')
    facts = [f'<div><dt>In a listed position</dt><dd>{item["listed"]}</dd></div>']
    if item["other_line"]:
        facts.append(f'<div><dt>From another line</dt><dd>{item["other_line"]}</dd></div>')
    for total in item["sums"].values():
        value = "—" if total["value"] is None else str(total["value"])
        facts.append(f'<div><dt>{e(total["label"])}</dt><dd>{value}</dd></div>')
    levels = " · ".join(f"{n}" for n in item["levels"][:depth])
    body = (f"{head}<span class=\"bd-mini-pitch\">{_MINI_MARKINGS}"
            f'<span class="bd-dots" aria-hidden="true">{"".join(dots)}</span></span>'
            f'<span class="bd-mini-figure"><b>{item["first_choices"]}</b> of 11 first choices'
            f'</span><span class="bd-mini-levels" title="Positions at each level of their '
            f'lists, first, second and on">By level: {levels}</span>'
            f'<dl class="bd-mini-facts">{"".join(facts)}</dl>'
            f'<span class="sr-only">{e(item["sentence"])}</span>')
    current = query.chosen and item["picked"]
    if current or (item["picked"] and not query.chosen):
        return f'<div class="bd-mini" data-picked aria-current="true">{body}</div>'
    return _go(_href(_shape(query, formation)), body, "bd-mini", key=f"mini-{formation}",
               said=f"{formation} kept: {copy.mini_words(formation, item['first_choices'], 11)}.")


def _rule_form(reply: Mapping[str, Any], query: api.Query, menus: Mapping[str, Any]) -> str:
    current = "keep" if query.chosen else query.rule
    options = []
    if query.chosen:
        options.append(f'<option value="keep" selected disabled>{e(say.RULES["keep"])}</option>')
    if query.rule.startswith(own.PREFIX) and not query.chosen:
        # The reader's rules in force: shown as chosen; any other entry leaves them.
        options.append(f'<option value="{e(query.rule)}" selected>'
                       f'{e(reply["formation"]["rule_label"])}</option>')
    for rule in menus["rules"]:
        if rule["id"] in ("keep", "mine"):
            continue
        if rule["id"] == "most":
            available = {item["id"]: item for item in menus["criteria"]}
            for criterion in rule["criteria"]:
                state = available.get(criterion, {})
                if not state.get("available", False):
                    continue
                token = c.parse_token(criterion)
                if isinstance(token, c.Refusal):
                    continue
                value = f"most.{token.text}"
                label = say.rule_label(value, c.token_label(token))
                short = say.rule_short(value, c.token_label(token))
                selected = " selected" if value == current else ""
                options.append(f'<option value="{e(value)}"{selected} data-bd-short="{e(short)}">'
                               f'{e(label)}</option>')
            continue
        selected = " selected" if rule["id"] == current else ""
        short = say.RULES_SHORT.get(rule["id"])
        data = f' data-bd-short="{e(short)}"' if short else ""
        options.append(f'<option value="{e(rule["id"])}"{selected}{data}>'
                       f'{e(rule["label"])}</option>')
    select = (f'<label class="bd-rule-field"><span class="bd-field-label">{copy.RULE}</span>'
              f'<select name="rule" class="ui-select" data-bd-key="rule">{"".join(options)}'
              "</select></label>")
    pairs = [p for p in api.canonical_pairs(query) if p[0] not in ("formation", "rule")]
    return _form(select, pairs, (), cls="bd-rule-form")


# ------------------------------------------------------------------ the reader's own rule (L5-B)
#
# REC 4.5 (PLAN L5): the one route by which a fact of the opponent's record may choose the
# formation, and only through rules the reader writes. ``rules`` (L5-A) reads the facts and tries
# the rules; ``routes.parse_query`` reads the form's four fields (``rules.FIELDS``) into the link's
# ``rule=mine:<fact>.<op>.<value>.<shape>`` (one more clause, at the end) and the page answers
# with a 308 to the canonical link. This page draws: the form, as the rule's own sentence ("If
# Norte's goals conceded is at least …, pick …"), with each fact's value for this opponent as the
# server wrote it; the rules in force, in the order tried, each with whether it applied; Move up
# and Remove for each; the rules against each of Real Madrid's next fixtures (one link each); and
# the Heuristic label. No rule is written for the reader: the number starts empty, the fact and
# the comparison start on the menu's first, and the shape on the one the board shows.

_IF = _icon('<path d="M5 4v5.5a3 3 0 0 0 3 3h7M12 9.5l3 3-3 3" fill="none" '
            'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            'stroke-linejoin="round"/><circle cx="5" cy="4" r="1.6" fill="currentColor"/>')
_APPLIES = _icon('<path d="M4.5 10.5 8.2 14l7.3-8" fill="none" stroke="currentColor" '
                 'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')
_NOT_APPLIES = _icon('<path d="M5.5 10h9" fill="none" stroke="currentColor" stroke-width="2.4" '
                     'stroke-linecap="round"/>')
_UNREAD = _icon('<path d="M10 5.5v5.5" stroke="currentColor" stroke-width="2.4" '
                'stroke-linecap="round"/><circle cx="10" cy="14.6" r="1.5" fill="currentColor"/>')
_CHECK_STATES = {True: "applies", False: "not", None: "unread"}


def _rungs(rung: int) -> str:
    """The evidence ladder's seven ticks, the class's rung solid (``api.about``'s drawing)."""
    on = ' class="on"'
    ticks = "".join(f'<rect x="{i * 4}" y="0" width="2" height="8"{on if i + 1 == rung else ""}/>'
                    for i in range(7))
    return f'<svg class="ui-rungs" viewBox="0 0 26 8" aria-hidden="true">{ticks}</svg>'


def _heuristic_badge(cls: str = "") -> str:
    """ADR-0001's badge for a heuristic (step 6 of 7), dashed as the component sheet draws it."""
    extra = f" {cls}" if cls else ""
    return (f'<span class="ui-badge{extra}" data-evidence="HEURISTIC">{_rungs(6)}'
            f"{copy.HEURISTIC}</span>")


def _query_with(query: api.Query, today: date, **changes: str | None) -> api.Query | None:
    """The query with link parameters changed (``None`` drops one), read back through the
    API's own parser, so the page never builds a query the link could not hold."""
    params = dict(api.canonical_pairs(query))
    for key, value in changes.items():
        if value is None:
            params.pop(key, None)
        else:
            params[key] = value
    try:
        return api.parse_query(params, today=today)
    except api.Refused:
        return None


def _mine_data(reply: Mapping[str, Any], query: api.Query,
              menus: Mapping[str, Any]) -> dict[str, Any] | None:
    """What the rule's card draws, all from the pick's reply and the menus (M-02): the menus
    (``/options``' ``mine``), the opponent's facts before the fixture's day (the reply's
    ``formation.readings``), and the reader's rules in force (``formation.mine``: each clause
    tried, and the rules against Real Madrid's next fixtures, ``ahead``). ``None`` where the
    server offers no rule of the reader's (a view without a fixture)."""
    menu = menus.get("mine")
    formation = reply.get("formation") or {}
    if not menu or "readings" not in formation:
        return None
    readings = {r["fact"]: r for r in formation.get("readings") or []}
    mine = formation.get("mine") if not query.chosen else None
    return {"menu": menu, "readings": readings, "mine": mine,
            "club": reply["fixture"]["opponent"]["short"],
            "fixtures": {item["key"]: (n, item) for n, item in enumerate(menus["fixtures"])},
            "formations": menus.get("formations") or {}}


def _rule_text(clauses: Sequence[Mapping[str, Any]]) -> str:
    """The link's ``rule`` for these clauses, in this order (``rules``' grammar)."""
    return own.PREFIX + ",".join(f'{k["fact"]}.{k["op"]}.{k["value"]}.{k["shape"]}'
                                 for k in clauses)


def _now(reading: Mapping[str, Any] | None) -> str:
    """A fact for this opponent, as the reply states it, or why it can't be read."""
    if not reading:
        return ""
    if reading.get("text"):
        return copy.mine_now(reading["text"], replay=_MATCH.get() is not None)
    return reading.get("why") or ""


def _mine_form(query: api.Query, data: Mapping[str, Any], picked: str) -> str:
    """The form: one rule as its sentence. Its fields are ``rules.FIELDS``; with rules already
    written, the link's ``rule`` goes with them, so the server adds this one at the end."""
    menu = data["menu"]
    readings = data["readings"]
    club = data["club"]
    facts = menu.get("facts") or []
    first = facts[0] if facts else {}
    options = []
    for fact in facts:
        attrs = [f'value="{e(fact["id"])}"', f'data-bd-min="{fact["least"]}"',
                 f'data-bd-max="{fact["most"]}"', f'title="{e(fact["definition"])}"']
        now = _now(readings.get(fact["id"]))
        if now:
            attrs.append(f'data-bd-now="{e(now)}"')
        if fact is first:
            attrs.append("selected")
        options.append(f'<option {" ".join(attrs)}>{e(fact.get("phrase") or fact["label"])}'
                       "</option>")
    # The comparisons, grouped by the facts that share their words ("is in the first" for the
    # place; "is at least" for a count), so they read right with script off; with script on,
    # only the chosen fact's group shows.
    groups: dict[tuple, list[str]] = {}
    for fact in facts:
        ops = tuple((o["id"], o["label"]) for o in fact.get("ops") or menu.get("ops") or [])
        groups.setdefault(ops, []).append(fact["id"])
    op_html = []
    for ops, ids in groups.items():
        names = [f["label"] for f in facts if f["id"] in ids]
        label = names[0] if len(names) == 1 else copy.MINE_OPS_OTHER
        lead = first.get("id") in ids
        items = "".join(f'<option value="{e(o)}"{" selected" if lead and n == 0 else ""}>'
                        f"{e(words)}</option>" for n, (o, words) in enumerate(ops))
        op_html.append(f'<optgroup label="{e(label)}" data-bd-facts="{e(" ".join(ids))}">'
                       f"{items}</optgroup>")
    shapes = "".join(f'<option value="{e(s)}"{" selected" if s == picked else ""}>{e(s)}'
                     "</option>" for s in menu.get("shapes") or api.MENU)
    keep = [p for p in api.canonical_pairs(query) if p[0] not in ("formation", "rule")]
    if data["mine"] is not None:
        keep.append(("rule", data["mine"]["rule"]))
    pairs = _with_match(keep)
    names = {**own.FIELDS, **(menu.get("fields") or {})}
    number = (f'<input class="ui-input" type="number" name="{names["value"]}" inputmode="numeric" '
              f'step="1" min="{first.get("least", 0)}" max="{first.get("most", 99)}" required '
              f'placeholder="{copy.MINE_VALUE}" data-bd-key="mine-value">')
    adding = data["mine"] is not None
    text = _now(readings.get(first.get("id")))
    now = (f'<span class="bd-mine-now" data-bd-mine-now aria-live="polite"'
           f'{"" if text else " hidden"}>{e(text)}</span>')
    form = (f'<form class="bd-mine-form" method="get" action="{PATH}" data-bd-form '
            f'data-bd-key="mine" data-bd-announce=".bd-mine-verdict" '
            f'aria-label="{copy.MINE_ADD if adding else copy.MINE_HEAD}">{_hidden(pairs)}'
            f'<span class="bd-mine-word">{e(copy.mine_if(club))}</span>'
            f'<label class="bd-mine-field bd-mine-fact"><span class="sr-only">{copy.MINE_FACT}'
            f'</span><select name="{names["fact"]}" class="ui-select" data-bd-key="mine-fact">'
            f'{"".join(options)}</select></label>{now}'
            f'<span class="bd-mine-word">{copy.MINE_IS}</span>'
            f'<label class="bd-mine-field bd-mine-op"><span class="sr-only">{copy.MINE_OP}'
            f'</span><select name="{names["op"]}" class="ui-select">{"".join(op_html)}</select>'
            "</label>"
            f'<label class="bd-mine-field bd-mine-value"><span class="sr-only">{copy.MINE_VALUE}'
            f"</span>{number}</label>"
            f'<span class="bd-mine-word">{copy.MINE_PICK}</span>'
            f'<label class="bd-mine-field bd-mine-shape"><span class="sr-only">{copy.MINE_SHAPE}'
            f'</span><select name="{names["shape"]}" class="ui-select">{shapes}</select></label>'
            f'<button class="ui-btn ui-btn-primary bd-mine-go" type="submit">'
            f"{copy.MINE_ADD_GO if adding else copy.MINE_GO}</button></form>")
    return form


def _clause_words(clause: Mapping[str, Any]) -> str:
    """A rule in the server's words, its shape set apart as a chip ("Where the opponent has
    conceded at least 4 goals in the competition" → 4-2-3-1); the words read whole."""
    words, shape = clause["words"], clause["shape"]
    tail = f": {shape}"
    if not words.endswith(tail):
        return _nobreak(words)
    return (f'<span class="bd-mine-cond">{e(words[:-len(tail)])}</span>'
            f'<span class="sr-only">: </span><span class="bd-mine-arrow" aria-hidden="true">'
            f'</span><span class="bd-mine-chip">{e(shape)}</span>')


def _mine_clauses(query: api.Query, mine: Mapping[str, Any], today: date) -> str:
    """The reader's rules, in the order tried: each in words (the reply's ``words``), whether it
    applied for this fixture, and its Move up and Remove (each a link the server wrote)."""
    clauses = list(mine["clauses"])
    several = len(clauses) > 1
    rows = []
    for n, clause in enumerate(clauses):
        state = _CHECK_STATES[clause["applies"]] if clause["tried"] else "untried"
        if state == "applies" and not mine.get("picked") and n == mine.get("applied"):
            state = "blocked"
        icon = {"applies": _APPLIES, "not": _NOT_APPLIES, "unread": _UNREAD,
                "blocked": _NOT_APPLIES}.get(state, "")
        tools = []
        if n > 0:
            order = list(clauses)
            order[n - 1], order[n] = order[n], order[n - 1]
            moved = _query_with(query, today, rule=_rule_text(order))
            if moved is not None:
                # Keyed by the rule's own clause, so focus follows the rule that moved (C19).
                tools.append(_go(_href(moved), _UP, "bd-tool",
                                 key=f"rule-{_clause_key(clause)}-up",
                                 label=copy.mine_move(n + 1), said=copy.mine_said_moved(n)))
        left = clause.get("without")
        removed = _query_with(query, today,
                              rule=None if not left or left == "first" else left)
        if removed is not None:
            tools.append(_go(_href(removed), _CROSS, "bd-tool",
                             key=f"rule-{_clause_key(clause)}-remove",
                             label=copy.mine_remove(n + 1, several),
                             said=copy.MINE_SAID_REMOVED))
        # With one rule the verdict above says whether it applied: the row doesn't repeat
        # it (C21).
        check = (f'<span class="bd-mine-check"><span class="bd-mine-mark" aria-hidden="true">'
                 f'{icon}</span>{e(copy.MINE_CHECKS[state])}</span>' if several else "")
        rows.append(
            f'<li class="bd-mine-clause" data-check="{state}">'
            f'<span class="bd-mine-n" aria-hidden="true">{n + 1}</span>'
            f'<span class="bd-mine-clause-body"><span class="bd-mine-clause-words">'
            f'{_clause_words(clause)}</span>{check}</span>'
            f'<span class="bd-mine-tools">{"".join(tools)}</span></li>')
    return f'<ol class="bd-mine-clauses" aria-label="{copy.MINE_YOURS}">{"".join(rows)}</ol>'


def _clause_key(clause: Mapping[str, Any]) -> str:
    """A rule's key for its buttons: its canonical clause, safe in an attribute (C19)."""
    text = f'{clause["fact"]}.{clause["op"]}.{clause["value"]}.{clause["shape"]}'
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")


def _shape_glyph(coords: Sequence[Mapping[str, Any]]) -> str:
    """A formation drawn as its eleven places on a small pitch (no player: the shape alone)."""
    dots = "".join(f'<i style="--x:{s["x"]};--y:{s["y"]}"></i>' for s in coords)
    return f'<span class="bd-mine-glyph" aria-hidden="true">{dots}</span>'


def _mine_runs(query: api.Query, mine: Mapping[str, Any], data: Mapping[str, Any],
               fixture: Any, today: date) -> str:
    """The reader's rules against each of Real Madrid's next fixtures (the reply's ``ahead``,
    each tried on the facts before its own day): a card each, a link to the builder against
    that fixture with the same rules; the fixture shown is marked, not linked."""
    ahead = mine.get("ahead") or []
    if not ahead:
        return ""
    several = len(mine["clauses"]) > 1
    items = []
    for run in ahead:
        n, item = data["fixtures"].get(run["fixture"], (None, None))
        shape = run.get("shape")
        applies = shape is not None
        blocked = run.get("blocked") if applies else None
        state = "blocked" if blocked else "yes" if applies else "no"
        venue = {"home": copy.HOME, "away": copy.AWAY}.get(run["venue"], "Neutral ground")
        competition = item["competition"]["name"] if item else ""
        when = " · ".join(p for p in (_day(run["day"], today), competition) if p)
        current = (fixture is not None and not fixture.hypothetical
                   and fixture.key == run["fixture"])
        tags = []
        if applies and several and run.get("applied") is not None:
            tags.append(f'<span class="bd-mine-run-tag">'
                        f'{copy.mine_clause_tag(run["applied"] + 1)}</span>')
        if current:
            # The fixture the page shows: said in words, not by the outline alone.
            tags.append(f'<span class="bd-mine-run-here">{copy.MINE_RUN_HERE}</span>')
        tag = f'<span class="bd-mine-run-tags">{"".join(tags)}</span>' if tags else ""
        glyph = _shape_glyph(data["formations"].get(shape) or []) if applies else ""
        body = (f'<span class="bd-mine-run-when">{e(when)}</span>'
                f'<span class="bd-mine-run-club">{e(run["opponent"])} · {venue}</span>'
                f'<span class="bd-mine-run-shape">{glyph}<span>{e(shape or copy.MINE_RUN_NO)}'
                f"</span></span>{tag}"
                + (f'<span class="bd-mine-run-why">{e(blocked or run.get("why"))}</span>'
                   if blocked or run.get("why") else ""))
        attrs = f'data-applies="{state}"'
        if current or n is None:
            marked = ' aria-current="true"' if current else ""
            items.append(f'<li><div class="bd-mine-run" {attrs}{marked} role="group" '
                         f'tabindex="-1" data-bd-key="mine-run-{e(run["fixture"])}" '
                         f'aria-label="{e(run["sentence"])}">{body}</div></li>')
            continue
        target = _fixture(query, None if n == 0 else run["fixture"])
        items.append("<li>" + _go(_href(target, keep=False), body, "bd-mine-run",
                                  key=f"mine-run-{run['fixture']}", label=run["sentence"],
                                  said=run["sentence"], extra=attrs) + "</li>")
    return (f'<div class="bd-mine-runs"><h4>{copy.MINE_RUNS}</h4>'
            f'<ol class="bd-mine-run-list">{"".join(items)}</ol>'
            f'<p class="ui-order">{copy.MINE_ORDER}</p></div>')


def _mine(reply: Mapping[str, Any], query: api.Query, data: Mapping[str, Any] | None,
          fixture: Any, today: date) -> str:
    """The reader's own rules: the form while none is written; once some are, the server's
    verdict, the rules in order with whether each applied, the way to add one more or remove
    them all, and the rules against the next fixtures."""
    if data is None:
        return ""
    menu = data["menu"]
    picked = reply["formation"]["picked"]
    form = _mine_form(query, data, picked)
    mine = data["mine"]
    title = copy.MINE_HEADS if mine is not None and len(mine["clauses"]) > 1 else copy.MINE_HEAD
    head = (f'<header class="bd-mine-head"><span class="bd-mine-icon" aria-hidden="true">{_IF}'
            f'</span><h3 id="bd-mine-head" tabindex="-1" data-bd-key="mine">{title}</h3>'
            f'{_heuristic_badge("bd-mine-badge")}</header>')
    line = f'<p class="bd-mine-note">{e((mine or menu).get("line") or "")}</p>'
    if mine is None:
        return (f'<section class="bd-mine" data-state="none" aria-labelledby="bd-mine-head" '
                f'>{head}<p class="bd-mine-lede">{copy.MINE_LEDE}</p>'
                f'<div class="bd-mine-edit">{form}</div>{line}</section>')
    clauses = mine["clauses"]
    state = "applies" if mine.get("picked") else "not"
    removed = _query_with(query, today, rule=None)
    remove = (_go(_href(removed), f"{_CROSS}{copy.mine_remove_all(len(clauses))}",
                  "ui-btn ui-btn-ghost bd-mine-remove", key="mine-remove",
                  said=copy.mine_said_removed(say.rule_label("first")))
              if removed is not None else "")
    if len(clauses) < (menu.get("max") or 3):
        more = (f'<details class="bd-mine-edit bd-mine-more" data-bd-key="mine-more">'
                f"<summary>{_PLUS}{copy.MINE_ADD}</summary>{form}</details>")
    else:
        more = f'<p class="bd-mine-full">{copy.MINE_FULL}</p>'
    order = " ".join(e(t) for t in (mine.get("order"), mine.get("fallback_line")) if t)
    mark = _APPLIES if mine.get("picked") else _NOT_APPLIES
    # In a replay the rules' runs against the coming fixtures would leave the replay: left
    # out, with one line (C18).
    runs = (f'<p class="bd-mine-note">{copy.MINE_RUNS_REPLAY}</p>' if _MATCH.get()
            else _mine_runs(query, mine, data, fixture, today))
    return (f'<section class="bd-mine" data-state="{state}" aria-labelledby="bd-mine-head" '
            f'>{head}'
            f'<p class="bd-mine-verdict"><span class="bd-mine-mark" aria-hidden="true">{mark}'
            f'</span><span>{_nobreak(reply["formation"]["sentence"])}</span></p>'
            f"{_mine_clauses(query, mine, today)}"
            + (f'<p class="bd-mine-order">{order}</p>' if order else "")
            + f'<div class="bd-mine-actions">{more}{remove}</div>'
            f"{runs}{line}</section>")


def _formations(reply: Mapping[str, Any], query: api.Query, menus: Mapping[str, Any],
                data: Mapping[str, Any] | None = None, today: date | None = None,
                fixture: Any = None) -> str:
    """Each shape's XI compared, the formation rule and its sentence, and the reader's own
    rules (with rules of his in force, their card says what the formation line says, and
    holds the rules stated, so neither line is repeated above it)."""
    formation = reply["formation"]
    depth = _depth(formation["comparison"])
    minis = "".join(f"<li>{_mini(item, query, menus, depth)}</li>"
                    for item in formation["comparison"])
    mine = (_mine(reply, query, data, fixture, today) if data is not None and today is not None
            else "")
    # Dense and calm (a Phase V decision, C25): the sentence, the strip of mini boards right
    # under it, then the reader's rule card, and the rule's definition behind a disclosure.
    if data is not None and data["mine"] is not None:
        sentence = ""
        why = copy.FORMATIONS_NOTE
    else:
        sentence = (f'<p class="bd-formation-sentence">{_nobreak(formation["sentence"])}'
                    "</p>")
        why = f'{e(formation["rule_sentence"])} {copy.FORMATIONS_NOTE}'
    strip = (f'<ol class="bd-minis">{minis}</ol>'
             f'<p class="bd-minis-key"><span><span class="bd-dot-key"></span>{copy.FILLED}'
             f'</span><span><span class="bd-dot-key" data-hollow></span>{copy.HOLLOW}</span></p>')
    rule_why = (f'<details class="ui-disclosure bd-rule-why"><summary>{copy.RULE_WHY}</summary>'
                f'<div class="ui-disclosure-body"><p class="bd-rule-sentence">{why}</p>'
                f'<p class="bd-opponent-note">{e(formation["opponent_note"])}</p></div>'
                "</details>")
    return (f'<section class="bd-formations" aria-labelledby="bd-formations-head">'
            f'<div class="bd-section-head"><h2 id="bd-formations-head">{copy.FORMATIONS}</h2>'
            f"{_rule_form(reply, query, menus)}</div>"
            f"{sentence}{strip}{mine}{rule_why}</section>")


# ------------------------------------------------------------------ bench and availability


def _bench(reply: Mapping[str, Any], query: api.Query, kit: str, *,
           replay: bool = False) -> str:
    """The bench in squad order; in a replay nobody is swapped in (the pick is as it stood
    before the match), so its chips are not choices."""
    groups: dict[str | None, list[str]] = {}
    chooses = "" if replay else " data-bd-reserve"
    for player in reply["bench"]:
        out = player["unavailable"]
        note = (f'<span class="bd-reserve-note">{copy.UNAVAILABLE}</span>' if out else "")
        chip = (f'<button type="button" class="ln-reserve bd-reserve"{chooses} '
                f'data-number="{player["number"]}"{" data-out" if out else ""} '
                f'aria-pressed="false" disabled>'
                f'<span class="ln-reserve-number">{player["number"]}</span>'
                f'<span class="ln-reserve-name">{e(player["short"])}</span>{note}</button>')
        if out:
            chip += _go(_href(_make_available(query, player["number"])), copy.MAKE_AVAILABLE,
                        "bd-reserve-undo", key=f"in-{player['number']}",
                        said=f"{player['short']} available again.")
        groups.setdefault(player["group"], []).append(f'<li class="bd-reserve-item">{chip}</li>')
    # One row of plates in squad order (C25); each plate's group is its own data, not a
    # heading per group.
    row = "".join(item for group in (*_GROUPS, None) for item in groups.get(group, ()))
    blocks = [f'<ul class="bd-bench-row">{row}</ul>'] if row else []
    count = copy.count_line(len(reply["bench"]), "player", "players")
    return (f'<section class="season-card bd-bench" aria-labelledby="bd-bench-head">'
            f'<div class="season-card-head"><h2 id="bd-bench-head">{copy.BENCH} '
            f'<span class="season-card-meta">{count}</span></h2></div>'
            f'<div class="season-card-body"><p class="ui-order">{e(reply["bench_order"])}</p>'
            + ("" if replay else
               f'<p class="bd-hint" data-bd-hint hidden>{copy.BENCH_HINT}</p>')
            + f'{"".join(blocks)}</div></section>')


def _availability(reply: Mapping[str, Any], query: api.Query) -> str:
    unavailable = reply["unavailable"]
    parts = []   # what the declarations moved is said on the board (``_board``, W3-04)
    if unavailable["by_reader"]:
        items = "".join(
            f'<li><span class="bd-out-number">{item["out"]}</span>'
            f'<span class="bd-out-name">{e(item["player"]["short"])}</span>'
            + _go(_href(_make_available(query, item["out"])), copy.MAKE_AVAILABLE,
                  "ui-btn bd-out-undo", key=f"in-{item['out']}",
                  said=f"{item['player']['short']} available again.")
            + "</li>" for item in unavailable["by_reader"])
        parts.append(f'<ul class="bd-out-list">{items}</ul>')
    else:
        parts.append(f'<p class="bd-muted">{copy.NONE_OUT}</p>')
    named = unavailable["not_named_last"]
    if named:
        parts.append(f'<div class="bd-not-named"><p>{e(named["sentence"])}</p>'
                     + _go(_raw(named["query"]),
                           e(named["action"]), "ui-btn bd-mark-them", key="mark-them",
                           said=named["sentence"])
                     + "</div>")
    for item in unavailable.get("unused") or ():
        # A picked player with no appearance (V1-R-06): the fact, and the same way out.
        parts.append(f'<div class="bd-not-named bd-unused"><p>{e(item["sentence"])}</p>'
                     + _go(_raw(item["query"]), copy.MARK_UNAVAILABLE, "ui-btn bd-mark-them",
                           key=f"unused-{item['player']['number']}", said=item["sentence"])
                     + "</div>")
    if query.allow == "line":
        parts.append(f'<div class="bd-allow"><p>{e(reply["lines"]["allow"] or "")}</p>'
                     + _go(_href(replace(query, allow="listed")), copy.OTHER_LINES_OFF,
                           "ui-btn", key="allow-off") + "</div>")
    else:
        parts.append('<div class="bd-allow">'
                     + _go(_href(replace(query, allow="line")), copy.OTHER_LINES_ON,
                           "ui-btn ui-btn-ghost", key="allow-on", said=c.OTHER_LINES)
                     + "</div>")
    return (f'<section class="season-card bd-availability" aria-labelledby="bd-avail-head">'
            f'<div class="season-card-head"><h2 id="bd-avail-head">{copy.AVAILABILITY}</h2>'
            f'</div><div class="season-card-body">{"".join(parts)}</div></section>')


# ------------------------------------------------------------------ the disclosures


def _opponent_card(card: Mapping[str, Any] | None, fixture: Any, links: ui.Links,
                   today: date) -> str:
    club = fixture.opponent
    title = copy.OPPONENT_FACTS.format(club=club.short)
    if card is None:
        return ""
    href = links.team(club, fixture.competition)
    name = (f'<a href="{e(href)}">{e(club.name)}</a>' if href else e(club.name))
    before = _day(card["before"], today)
    eyebrow = f'{card["competition"]["name"]} · before {before}' if before else card[
        "competition"]["name"]
    lines = []
    table = card.get("table")
    if table:
        link = links.competition(card["competition"]["slug"])
        more = (f' <a href="{e(link)}?club={club.fd_id}">Table</a>'
                if link and club.fd_id is not None else "")
        lines.append(f'<p class="bd-card-line">{e(table["sentence"])}{more}</p>')
    for key in ("venue_record", "other_record"):
        record = card.get(key)
        if record:
            lines.append(f'<p class="bd-card-line">{e(record["sentence"])}</p>')
    form = card.get("form")
    if form and form.get("results"):
        chips = []
        for result in reversed(form["results"]):
            words = {"W": "Won", "D": "Drew", "L": "Lost"}[result["outcome"]]
            said = (f'{words} {result["goals_for"]}–{result["goals_against"]} v '
                    f'{result["against"]["short"]}')
            chips.append(f'<li class="ui-form-chip" data-outcome="{e(result["outcome"])}">'
                         f'<span aria-hidden="true">{e(result["outcome"])}</span>'
                         f'<span class="sr-only">{e(said)}</span></li>')
        lines.append(f'<div class="bd-card-form"><ol class="ui-form" aria-label="'
                     f'{e(form["sentence"])}">{"".join(chips)}</ol>'
                     f'<p class="bd-card-line">{e(form["sentence"])}</p></div>')
    elif form:
        lines.append(f'<p class="bd-card-line">{e(form["sentence"])}</p>')
    scorers = card.get("scorers")
    if scorers:
        lines.append(f'<p class="bd-card-line">{e(scorers["sentence"] or scorers["why"] or "")}'
                     "</p>")
    quarter = card.get("goals_by_quarter")
    if quarter:
        cells = "".join(f'<tr><th scope="row">{e(p["label"])}</th><td>{p["goals_for"]}</td>'
                        f'<td>{p["goals_against"]}</td></tr>' for p in quarter["periods"])
        lines.append(f'<table class="ui-table bd-quarters"><caption>Goals by quarter-hour, '
                     f'{e(club.short)}</caption><thead><tr><th scope="col">Minutes</th>'
                     f'<th scope="col">For</th><th scope="col">Against</th></tr></thead>'
                     f'<tbody>{cells}</tbody></table>'
                     f'<p class="bd-card-meta">{e(quarter["coverage"])}</p>')
    elif card.get("goals_by_quarter_why"):
        lines.append(f'<p class="bd-card-meta">{e(card["goals_by_quarter_why"])}</p>')
    if card.get("coach"):
        lines.append(f'<p class="bd-card-line">Coach: {e(card["coach"]["name"])}</p>')
    elif card.get("coach_why"):
        lines.append(f'<p class="bd-card-meta">{e(card["coach_why"])}</p>')
    h2h = card.get("h2h")
    if h2h:
        lines.append(f'<p class="bd-card-line">{e(h2h["sentence"])}</p>'
                     f'<p class="bd-card-meta">{e(h2h["span"])}</p>'
                     + "".join(f'<p class="bd-card-meta">{e(line)}</p>'
                               for line in h2h.get("unread") or ()))
    elif card.get("h2h_why"):
        lines.append(f'<p class="bd-card-meta">{e(card["h2h_why"])}</p>')
    if card.get("attribution"):
        lines.append(f'<p class="ui-attribution">{e(card["attribution"])}</p>')
    partial = " data-partial" if card.get("partial") else ""
    return (f'<details class="ui-disclosure bd-more" id="bd-opponent" '
            f'data-kit-persist="builder-opponent"{partial}><summary>{e(title)}</summary>'
            f'<div class="ui-disclosure-body bd-card"><div class="bd-card-head">'
            f'{ui.club_plate(club, 48)}<div><p class="season-eyebrow">{e(eyebrow)}</p>'
            f'<p class="bd-card-name">{name}</p></div></div>{"".join(lines)}</div></details>')


def _lists_body(found: Mapping[str, Any] | None) -> str:
    """One position's whole list: ``routes.slot_list``'s reply (the shape the pick shows),
    level by level in its order (the level, then the lower shirt number within it), each
    level after the first with the server's line of what puts it behind the one before, each
    player with where he is and the fact that decided his level."""
    if found is None:
        return ""
    blocks = []
    for group in found["levels"]:
        rows = []
        for player in group["players"]:
            slot = player["slot"]
            where = (copy.LIST_HERE if player["here"] else
                     copy.LIST_IN_XI.format(role=say.role_words(slot)) if slot else
                     copy.LIST_BENCH)
            lock = (f'<span class="bd-list-lock" aria-label="{copy.LOCKED}">{_LOCK}</span>'
                    if player["locked"] else "")
            rows.append(f'<li{" data-here" if player["here"] else ""}'
                        f'{" data-in" if slot and not player["here"] else ""}>'
                        f'<span class="bd-list-name"><b>{player["number"]}</b> '
                        f'{e(player["short"])}{lock}</span>'
                        f'<span class="bd-list-where">{e(where)}</span>'
                        f'<span class="bd-list-facts">{e(player["facts_text"])}</span></li>')
        behind = (f'<p class="bd-list-behind">{e(group["sentence"])}</p>'
                  if group["sentence"] else "")
        blocks.append(f'<li class="bd-list-level" data-level="{group["level"]}">'
                      f'<span class="bd-list-mark">{copy.level_mark(group["level"])}</span>'
                      f'<div class="bd-list-group">{behind}<ol class="bd-list-players">'
                      f'{"".join(rows)}</ol></div></li>')
    out = ""
    if found["out"]:
        names = say.listing([f'{p["number"]} {p["short"]}' for p in found["out"]])
        out = f'<p class="bd-list-out">{e(copy.LIST_OUT.format(names=names))}</p>'
    return (f'<p class="bd-list-head">{e(found["sentence"])}</p>'
            f'<ol class="bd-list">{"".join(blocks)}</ol>{out}'
            f'<p class="ui-order">{e(found["order"])}</p>')


def _lists(reply: Mapping[str, Any], query: api.Query, chosen: str | None,
           found: Mapping[str, Any] | None, extras: Sequence[tuple[str, str]]) -> str:
    roles = [x["slot"] for x in reply["xi"]]
    if not roles:
        return ""
    options = "".join(f'<option value="{r}"{" selected" if r == chosen else ""}>'
                      f"{e(ROLE_NAMES[r])}</option>" for r in roles)
    pairs = [*api.canonical_pairs(query), *[(k, v) for k, v in extras if k == "xi"]]
    select = (f'<label class="bd-field"><span class="bd-field-label">{copy.LISTS_PICK}</span>'
              f'<select name="list" class="ui-select" data-bd-key="list">{options}</select>'
              "</label>")
    form = (f'<form class="bd-list-form" method="get" action="{PATH}#bd-lists" '
            f'data-bd-lazy-form="list">{_hidden(pairs)}{select}'
            f'<button class="ui-btn" type="submit">{copy.LISTS_SHOW}</button></form>')
    panel = f"{PANEL}?{api.query_text([*pairs, ('part', 'list')])}"
    return (f'<details class="ui-disclosure bd-more" id="bd-lists"'
            f'{" open" if found is not None else ""}><summary>{copy.LISTS}</summary>'
            f'<div class="ui-disclosure-body">{form}'
            f'<div class="bd-list-body" data-bd-panel="{e(panel)}" aria-live="polite">'
            f"{_lists_body(found)}</div></div></details>")


def _ties_body(membership: Mapping[str, Any] | None) -> str:
    """Who is in every XI that ties with the pick, and who in some of them only:
    ``routes.ties``' two sentences (worked out when the disclosure opens)."""
    if membership is None:
        return ""
    return (f'<div class="bd-ties-members"><p data-ties="every">{e(membership["every"])}</p>'
            f'<p data-ties="some">{e(membership["some"])}</p></div>')


def _ties(reply: Mapping[str, Any], query: api.Query, menus: Mapping[str, Any],
          membership: Mapping[str, Any] | None, extras: Sequence[tuple[str, str]]) -> str:
    ties = reply["ties"]
    if not reply["xi"]:
        return ""
    if not ties["count"]:
        body = f'<p>{copy.TIES_NONE}</p>'
    else:
        picked = reply["formation"]["picked"]
        coords = {s["role"]: s for s in menus["formations"].get(picked, [])}
        alts = []
        for n, alt in enumerate(ties["alternatives"], start=1):
            dots = "".join(
                f'<span class="bd-dot"{" data-differs" if spot["short"] in alt["differs"] else ""}'
                f' style="--x:{coords[spot["slot"]]["x"]};--y:{coords[spot["slot"]]["y"]}" '
                f'title="{e(spot["slot"])} {e(spot["short"])}">{spot["number"]}</span>'
                for spot in alt["xi"] if spot["slot"] in coords)
            names = say.listing(alt["differs"])
            alts.append(f'<li class="bd-alt"><span class="bd-mini-pitch">{_MINI_MARKINGS}'
                        f'<span class="bd-dots" aria-hidden="true">{dots}</span></span>'
                        f'<span class="bd-alt-text">XI {n}: in it, not in the pick: '
                        f"{e(names)}</span></li>")
        pairs = [*api.canonical_pairs(query), *[(k, v) for k, v in extras if k == "xi"]]
        panel = f"{PANEL}?{api.query_text([*pairs, ('part', 'ties')])}"
        work = (f'<form class="bd-ties-form" method="get" action="{PATH}#bd-ties" '
                f'data-bd-lazy-form="ties">{_hidden(pairs)}<input type="hidden" name="ties" '
                f'value="all"><button class="ui-btn" type="submit">{copy.TIES_WORK}</button>'
                "</form>")
        body = (f'<p>{e(ties["sentence"])}</p><ol class="bd-alts">{"".join(alts)}</ol>'
                f'<div class="bd-ties-body" data-bd-panel="{e(panel)}" aria-live="polite">'
                f'{_ties_body(membership) if membership is not None else work}</div>'
                f'<p class="ui-order">{e(a.ALTERNATIVES_RULE)}</p>')
    return (f'<details class="ui-disclosure bd-more" id="bd-ties"'
            f'{" open" if membership is not None else ""}><summary>{copy.TIES}'
            f'<span class="bd-more-count">{ties["count"]}{"+" if ties["more"] else ""}</span>'
            f'</summary><div class="ui-disclosure-body">{body}</div></details>')


def _cannot_know(reply: Mapping[str, Any]) -> str:
    items = "".join(f"<li>{e(line)}</li>" for line in reply["lines"]["cannot_know"])
    # Who is on no list and what a source could not give, once, muted (V1-A1-04): the
    # reply's own ``missing`` lines of players and sources (the criteria's are in Adjust).
    items += "".join(f'<li class="bd-cannot-missing">{e(item["why"])}</li>'
                     for item in reply.get("missing") or ()
                     if item["what"] in ("Players", "Sources"))
    return (f'<details class="ui-disclosure bd-more" id="bd-cannot"><summary>'
            f'{copy.CANNOT_KNOW}</summary><div class="ui-disclosure-body"><ul class="bd-cannot">'
            f"{items}</ul></div></details>")


# ------------------------------------------------------------------ freshness and about


def _freshness(reply: Mapping[str, Any]) -> str:
    fresh = reply["freshness"]
    parts = [e(fresh["sentence"].rstrip("."))] if fresh.get("sentence") else []
    if fresh.get("checked"):
        parts.append(f"{'as of' if parts else 'As of'} {ui.time_tag(fresh['checked'])}")
    parts += [e(line.rstrip(".")) for line in fresh.get("lines") or []]
    sep = '<span class="page-freshness-sep" aria-hidden="true"> · </span>'
    body = sep.join(f'<span class="page-freshness-part">{p}</span>' for p in parts)
    partial = " data-partial" if fresh.get("partial") else ""
    return f'<p class="page-freshness"{partial}>{body}</p>' if parts else ""


def _about(reply: Mapping[str, Any] | None, menus: Mapping[str, Any] | None) -> str:
    paragraphs: list[str] = []
    if reply is not None:
        lines = reply["lines"]
        status = reply["status"]
        paragraphs += [lines["about"], lines["denial"], lines["not_forecast"],
                       status["objective"], *status["tie_rules"], status["words"],
                       reply["criteria"]["order"], reply["criteria"]["missing"],
                       reply["criteria"]["tie_key"], say.PRESET_RULE,
                       reply["formation"]["rule_sentence"], reply["bench_order"],
                       c.WITHDRAWN_EXPERIENCE]
    else:
        paragraphs += [say.ABOUT_PICK, say.NO_RATING, say.NOT_FORECAST]
    body = "".join(f"<p>{e(line)}</p>" for line in paragraphs if line)
    if reply is not None and reply["lines"]["agreement"]:
        # E-14 (ADR-0039): what the registered check is, then its committed lines.
        body += (f'<h3 class="bd-about-head">{copy.E14_HEAD}</h3>'
                 + "".join(f"<p>{e(line)}</p>" for line in reply["lines"]["agreement"]))
    if menus is not None:
        rows = []
        for item in menus["criteria"]:
            if item["id"] in ("caps", "league_career"):
                continue
            sources = say.listing([_source_name(s) for s in item["sources"]])
            rows.append(f'<div><dt>{e(item["label"])}</dt><dd>{e(item["definition"])} '
                        f'<span class="bd-def-source">{e(sources)}</span></dd></div>')
        body += (f'<h3 class="bd-about-head">The criteria</h3>'
                 f'<dl class="bd-definitions">{"".join(rows)}</dl>'
                 f'<p class="ui-order">{e(menus["order"])}</p>')
    if reply is not None and reply["credits"]:
        body += f"<p>{e(copy.sources_line([_source_name(s) for s in reply['credits']]))}</p>"
    return (f'<details class="ui-disclosure page-about"><summary>{copy.ABOUT}</summary>'
            f'<div class="ui-disclosure-body">{body}</div></details>')


# ------------------------------------------------------------------ the list and the ties


def _slot_list(reads: api.Reads, query: api.Query, fixture: Any, slot: str
               ) -> Mapping[str, Any] | None:
    """``routes.slot_list`` for one position of the shape the pick shows (``None`` where that
    shape has no such position, or no list: a conflict)."""
    try:
        return api.slot_list(reads, query, fixture, slot)
    except api.Refused:
        return None


# ------------------------------------------------------------------ composing the view


class _View:
    """One composed view of the page: its slots, status, cache state, credits and address."""

    def __init__(self, slots: dict[str, str], *, status: int = 200, state: str = "builder",
                 credits: Sequence[str] = (), canonical: str = PATH,
                 description: str | None = None) -> None:
        self.slots, self.status, self.state = slots, status, state
        self.credits, self.canonical, self.description = list(credits), canonical, description


def _params(asked: Sequence[tuple[str, str]]) -> dict[str, str]:
    return {key: value for key, value in reversed(asked)}


def _canonical(asked: Sequence[tuple[str, str]], query: api.Query, fixture: Any,
               reads: api.Reads, extras: Sequence[tuple[str, str]]
               ) -> list[tuple[str, str]] | None:
    """The canonical parameters where the asked ones differ (a 308), else ``None``: the API's
    rule (``routes``: a fixture by its id, another club that is a listed fixture's opponent at
    that venue sent to the fixture, a competition the club is first listed in dropped), then
    the page's extras in ``EXTRAS``' order."""
    if fixture is not None and fixture.hypothetical and query.opponent != fixture.opponent.key:
        query = replace(query, opponent=fixture.opponent.key)
    if (fixture is not None and not fixture.hypothetical and query.fixture
            and query.fixture != fixture.key):
        query = replace(query, fixture=fixture.key)
    pairs = api.canonical_pairs(query)
    if fixture is not None and fixture.hypothetical:
        settled = api.settle_hypothetical(query, reads, fixture)
        if settled is not None:
            pairs = api.canonical_pairs(replace(query, fixture=settled, opponent=None,
                                                venue=None, competition=None))
        elif query.competition is not None:
            listed = [slug for team, slug in api.clubs(reads)
                      if crosswalk.same_club(team, fixture.opponent)]
            if listed and listed[0] == query.competition:
                pairs = api.canonical_pairs(replace(query, competition=None))
    pairs = pairs + list(extras)
    return pairs if list(asked) != pairs else None


def _extras(params: Mapping[str, str], fixture: Any) -> list[tuple[str, str]]:
    """The page's own parameters that are well formed, in ``EXTRAS``' order: ``xi`` (eleven
    shirt numbers), ``list`` (a position name), ``ties`` (``all``)."""
    found = []
    xi = (params.get("xi") or "").strip()
    if xi:
        found.append(("xi", xi))
    slot = (params.get("list") or "").strip().upper()
    if slot in ROLE_NAMES:
        found.append(("list", slot))
    if (params.get("ties") or "").strip().lower() == "all":
        found.append(("ties", "all"))
    return found


def _refusal(sentence: str) -> str:
    return (f'<div class="ui-callout bd-refused" role="alert" data-tone="caution">'
            f"<p>{e(sentence)}</p><p>{copy.REFUSED_BELOW}</p></div>")


def _kit_url() -> str:
    try:
        return site_nav.asset_url("assets/studio-kit.webp")
    except ValueError:
        return "/static/assets/studio-kit.webp"


async def compose_page(request: Request, asked: Sequence[tuple[str, str]], *,
                       panel: bool = False) -> _View | Response:
    """The page's view for the asked parameters, or a 308 to their canonical spelling."""
    context = season(request)
    catalog = context.catalog
    params = _params(asked)
    today = catalog.today()
    refusal: str | None = None
    # A replay (REC 8.10, from root step L4): ``match=`` names a played match; without the
    # flag the parameter is unknown and the canonical rule drops it (a 308).
    token = (params.get("match") or "").strip().lower() if api.REPLAY else ""
    if token and (params.get("fixture") or params.get("opponent")):
        refusal, token = api.MORE_REFUSALS["match_both"], ""
    try:
        query = api.parse_query({k: v for k, v in params.items() if k != "match"},
                                today=today)
    except api.Refused as refused:
        refusal, query, token = refused.sentence, api.Query(), ""
    wants_h2h = any(t.id == "h2h_goals" for tokens in query.criteria.lists.values()
                    for t in tokens)
    reads = await api.read(catalog, past=wants_h2h)
    if reads.madrid is None or not reads.madrid.squad:
        return _unavailable_view(reads)
    if token:
        try:
            played = api.played_match(reads, token)
        except api.Refused as refused:
            refusal = refused.sentence
        else:
            view = await _replay_view(request, asked, query, reads, played, panel=panel)
            if view is not None:
                return view
            refusal = say.REFUSALS["shirt"]
    notice = ""
    started = api.started_match(query, reads) if refusal is None else None
    if started is not None:
        # A saved or shared link whose fixture has kicked off: the same criteria against the
        # next fixture, said in one first line, with that match's replay (V1-B2-07). The page
        # answers at the old address (canonical without ``fixture``); ``/pick`` keeps its 422.
        query = replace(query, fixture=None)
        notice = _moved(started, query, reads)
    try:
        fixture = api.resolve(query, reads)
    except api.Refused as refused:
        refusal = refusal or refused.sentence
        query, notice = api.Query(), ""
        fixture = api.resolve(query, reads)
    extras = _extras(params, fixture) if refusal is None else []
    if refusal is None:
        if started is not None:
            spelled = [("fixture", _match_token(started)), *api.canonical_pairs(query), *extras]
            target = spelled if list(asked) != spelled else None
        else:
            target = _canonical(asked, query, fixture, reads, extras)
        if target is not None:
            return _redirect(PANEL if panel else PATH, target, context.private)
    menus = api.options(reads)
    if fixture is None:
        return _no_fixture_view(menus, query, today, reads)
    try:
        reply = api.compose(reads, query, fixture)
    except api.Refused as refused:
        refusal = refusal or refused.sentence
        query, extras, notice = api.Query(), [], ""
        fixture = api.resolve(query, reads)
        if fixture is None:
            return _no_fixture_view(menus, query, today, reads)
        reply = api.compose(reads, query, fixture)
    edited = None
    found = dict(extras)
    if "xi" in found and reply["xi"]:
        try:
            edited = api.check(reads, query, fixture, found["xi"])
        except api.Refused as refused:
            refusal = refused.sentence
            extras = [p for p in extras if p[0] != "xi"]
            found.pop("xi")
    if edited is not None and all(row["same"] for row in edited["slots"]):
        edited = None
    # The card's own reads (a scorers list, a squad, the earlier seasons) may wait for the warm
    # run; what it lacks it names, line by line, so it does not shorten the pick's lifetime.
    card, card_partial = await read_card(catalog, reads, fixture)
    if card is not None:
        # The card names what it hasn't read line by line; its partial flag is kept with it
        # (V1-R-04) and does not shorten the pick's lifetime (L3-A R3).
        card = {**card, "partial": card_partial}
    chosen = found.get("list")
    listed = _slot_list(reads, query, fixture, chosen) if chosen else None
    membership = api.ties(reads, query, fixture) if "ties" in found else None
    selected = chosen if chosen and any(x["slot"] == chosen for x in reply["xi"]) else (
        reply["xi"][0]["slot"] if reply["xi"] else None)
    mine = _mine_data(reply, query, menus)
    slots = _slots(request, reply, menus, query, fixture, today, edited=edited, card=card,
                   listed=listed, chosen=chosen, membership=membership, selected=selected,
                   extras=extras, refusal=refusal, mine=mine, notice=notice)
    used = {*reply["credits"], *(card or {}).get("credits", [])}
    credits = [p for p in api.CREDITS_SHOWN if p in used]
    pairs = api.canonical_pairs(query, extra=extras)
    canonical = PATH + (f"?{api.query_text(pairs)}" if pairs else "")
    if refusal is not None:
        state, status = "missing", 422
    else:
        state = "degraded" if reads.partial else "builder"
        status = 200
    return _View(slots, status=status, state=state, credits=credits, canonical=canonical,
                 description=reply["answer"])


def _match_token(match: Any) -> str:
    """A played match's token in a replay link: its football-data.org id, else its key (the
    API's rule, ``routes.replay``'s ``share.path``)."""
    return str(match.fd_id) if match.fd_id is not None else match.key


async def _replay_view(request: Request, asked: Sequence[tuple[str, str]], query: api.Query,
                       reads: api.Reads, played: Any, *, panel: bool
                       ) -> _View | Response | None:
    """The replay of a played match (REC 8.10): the pick from the facts recorded before it,
    each pick marked appeared or not (Wikipedia's revision history) and, in his reasons, named
    or not (football-data.org's matchday squad, where P-D7's checks pass). ``None`` where the
    link's criteria name a shirt the squad does not have (the caller refuses it)."""
    context = season(request)
    catalog = context.catalog
    today = catalog.today()
    token = _match_token(played)
    pairs = [("match", token), *api.canonical_pairs(query)]
    if list(asked) != pairs:
        return _redirect(PANEL if panel else PATH, pairs, context.private)
    if reads.fd_on and covers(played):
        reads.named = await read_named(catalog, reads.madrid, played) or {}
    try:
        reply = api.replay(reads, query, played)
    except api.Refused:
        return None
    menus = api.options(reads)
    marker = _MATCH.set(token)
    try:
        selected = reply["xi"][0]["slot"] if reply["xi"] else None
        fixture = reply["fixture"]
        info = {"opponent": fixture["opponent"]["short"],
                "meta": f'{_day(fixture["day"], today) or ""} · '
                        f'{fixture["competition"]["name"]}',
                "day": _day(fixture["day"], today)}
        slots = _slots(request, reply, menus, query, None, today, edited=None, card=None,
                       listed=None, chosen=None, membership=None, selected=selected,
                       extras=[], refusal=None, replay=info,
                       mine=_mine_data(reply, query, menus))
    finally:
        _MATCH.reset(marker)
    credits = [p for p in api.CREDITS_SHOWN if p in set(reply["credits"])]
    canonical = PATH + f"?{api.query_text(pairs)}"
    state = "degraded" if reads.partial else "builder"
    return _View(slots, state=state, credits=credits, canonical=canonical,
                 description=reply["answer"])


def _slots(request: Request, reply: Mapping[str, Any], menus: Mapping[str, Any],
           query: api.Query, fixture: Any, today: date, *, edited: Mapping[str, Any] | None,
           card: Mapping[str, Any] | None, listed: Mapping[str, Any] | None,
           chosen: str | None, membership: Mapping[str, Any] | None, selected: str | None,
           extras: Sequence[tuple[str, str]], refusal: str | None,
           replay: Mapping[str, Any] | None = None,
           mine: Mapping[str, Any] | None = None, notice: str = "") -> dict[str, str]:
    links = season(request).links
    kit = _kit_url()
    back = _href(query) if edited is not None else None
    scope = copy.SCOPE.format(season=menus["season_label"])
    rival = fixture.opponent if fixture is not None else None
    plate = (ui.club_plate(rival, 24) if rival is not None and replay is None
             else '<span class="bd-fold-icon-box" aria-hidden="true">'
                  f"{_PAST if replay is not None else _PLUS}</span>")
    folds = ('<div class="bd-controls" data-bd-controls>'
             + _fold("opponent", _fold_opponent(fixture, replay, today),
                     _opponents(menus, query, fixture, today, replay), plate)
             + _fold("criteria", _fold_criteria(reply, menus), _presets(reply, menus, query),
                     f'<span class="bd-fold-icon-box" aria-hidden="true">{_SLIDERS}</span>')
             # Another club: the opponent's note stays in sight under the two summaries, the
             # step closed (its copy inside the step is hidden while the step shows it).
             + (f'<p class="bd-note bd-fold-note">{e(say.HYPOTHETICAL)}'
                "</p>" if fixture is not None and fixture.hypothetical else "")
             + "</div>")
    # X-02: the answer, its buttons, then the board, on every width; the two steps sit with
    # the board, closed (beside it from 1100 px, above Why; under it below), so the eleven are
    # on a laptop's first screen as on a phone's.
    controls = notice + (_refusal(refusal) if refusal else "")
    stage = (f'<div class="bd-stage" data-bd-selected="{e(selected or "")}">'
             f"{_board(reply, query, menus, selected, edited, kit, back)}"
             f'<div class="bd-side">{folds}'
             f"{_whys(reply, query, selected, edited, today)}</div></div>")
    lower = (f'<div class="bd-lower">{_bench(reply, query, kit, replay=replay is not None)}'
             f"{_availability(reply, query)}</div>")
    primary = stage + _formations(reply, query, menus, mine, today, fixture) + lower
    if replay is not None:
        tabs = _cannot_know(reply)
    else:
        tabs = (_opponent_card(card, fixture, links, today)
                + _lists(reply, query, chosen, listed, extras)
                + _ties(reply, query, menus, membership, extras) + _cannot_know(reply))
    # X-02: the page's first stop for a keyboard goes to the board's first plate, and the
    # answer names the eleven (the reply's ``names``, line by line from the back) where the
    # board draws the pick (an edited lineup's board is the reader's, said on the board).
    skip = (f'<a class="bd-skip" href="#bd-xi">{copy.SKIP_XI}</a>'
            if reply["xi"] or edited is not None else "")
    named = (f' <span class="bd-answer-xi">{e(reply["names"])}</span>'
             if reply.get("names") and edited is None else "")
    return {
        "scope": f'{skip}<p class="page-scope">{e(scope)}</p>',
        "title": e(reply["question"]),
        "answer": f'<span class="bd-answer-text">{_nobreak(reply["answer"])}</span>{named}',
        "actions": _actions(reply, _edited_board(edited, menus),
                            share=_share(reply, edited, extras), save=_save_path(query)),
        "controls": controls,
        "primary": primary,
        "tabs": tabs,
        "freshness": _freshness(reply),
        "about": _about(reply, menus),
    }


def _share(reply: Mapping[str, Any], edited: Mapping[str, Any] | None,
           extras: Sequence[tuple[str, str]]) -> tuple[str, str]:
    """Copy link's address and toast: the pick's share link, and in an edited view the same
    link with the reader's lineup (``xi=``), said so (V1-B2-14)."""
    path, copied = reply["share"]["path"], reply["share"]["copied"]
    xi = dict(extras).get("xi")
    if edited is None or not xi:
        return path, copied
    return path + ("&" if "?" in path else "?") + api.query_text([("xi", xi)]), copy.COPIED_EDITED


def _save_path(query: api.Query) -> str:
    """What Save on this device keeps: the criteria pairs alone, without the fixture, another
    club or a replayed match, so a saved set opens against the next fixture (V1-B2-07)."""
    pairs = api.canonical_pairs(replace(query, fixture=None, opponent=None, venue=None,
                                        competition=None))
    return PATH + (f"?{api.query_text(pairs)}" if pairs else "")


def _moved(match: Any, query: api.Query, reads: api.Reads) -> str:
    """The first line of a link that named a fixture which has started: the same criteria
    against the next fixture, with the replay of that match where it is listed."""
    link = ""
    token = _match_token(match)
    if any(m.key == match.key for m in api.past_matches(reads)):
        href = PATH + "?" + api.query_text([("match", token), *api.canonical_pairs(query)])
        link = f' <a href="{e(href)}">{copy.REPLAY_STARTED}</a>'
    return (f'<div class="ui-callout bd-moved" role="status" data-tone="info">'
            f"<p>{e(copy.STARTED)}{link}</p></div>")


def _edited_board(edited: Mapping[str, Any] | None, menus: Mapping[str, Any]) -> str | None:
    """LB-6 for an edited lineup: ``/lineup`` with the reader's XI, its shirt numbers in the
    board's own slot order (``studio.FORMATIONS``, as ``routes``' link for the pick)."""
    if edited is None:
        return None
    by_slot = {row["slot"]: row["player"]["number"] for row in edited["slots"]}
    numbers = [str(by_slot[slot["role"]]) for slot in FORMATIONS[edited["formation"]]
               if slot["role"] in by_slot]
    if len(numbers) != len(by_slot):
        return None
    season_text = menus["season_label"].replace("/", "-")
    return "/lineup?" + urlencode({"formation": edited["formation"], "xi": "-".join(numbers),
                                   "season": season_text})


def _no_fixture_view(menus: Mapping[str, Any], query: api.Query, today: date,
                     reads: api.Reads) -> _View:
    line = api.no_fixture_line(reads)
    body = (f'<div class="bd-controls">{_opponents(menus, query, None, today)}</div>'
            f'<div class="ui-empty"><p>{e(line)}</p></div>')
    slots = {"scope": f'<p class="page-scope">{e(copy.SCOPE.format(season=menus["season_label"]))}'
                      "</p>",
             "title": e(copy.NO_FIXTURE_TITLE), "answer": e(line),
             "actions": _actions(None), "controls": body, "primary": "", "tabs": "",
             "freshness": "", "about": _about(None, menus)}
    state = "degraded" if reads.schedule_down or reads.partial else "builder"
    return _View(slots, state=state, credits=menus["credits"], description=line)


def _unavailable_view(reads: api.Reads | None = None) -> _View:
    sentence = say.unavailable_line(reads is not None and reads.madrid is not None)
    retry = (f'<a class="ui-btn ui-btn-primary" href="{PATH}">{copy.RETRY}</a>'
             if sentence == say.SQUAD_UNAVAILABLE else "")
    slots = {"scope": "", "title": e(copy.UNAVAILABLE_TITLE),
             "answer": e(sentence), "actions": retry, "controls": "",
             "primary": "", "tabs": "", "freshness": "", "about": _about(None, None)}
    return _View(slots, status=503, state="builder", description=sentence)


def _redirect(path: str, pairs: Sequence[tuple[str, str]], private: bool) -> RedirectResponse:
    target = path + (f"?{api.query_text(pairs)}" if pairs else "")
    return RedirectResponse(target, status_code=308,
                            headers=canon.PRIVATE_LIFETIME if private else canon.REDIRECT_LIFETIME)


# ------------------------------------------------------------------ the template's <main>


_MAIN: dict[str, tuple[tuple[int, int], str]] = {}


def _main_template() -> str:
    """The template's ``<main>`` content, its slots unfilled (read again when the file
    changes)."""
    stat = _TEMPLATE.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    known = _MAIN.get("main")
    if known is not None and known[0] == stamp:
        return known[1]
    text = _TEMPLATE.read_text(encoding="utf-8")
    start = text.index(">", text.index("<main")) + 1
    inner = text[start:text.index("</main>")]
    _MAIN["main"] = (stamp, inner)
    return inner


def main_markup(slots: Mapping[str, str]) -> str:
    """The page's ``<main>`` content for ``slots``: what the fragment answers."""
    inner = _main_template()
    for name, value in slots.items():
        inner = inner.replace(f"<!--slot:{name}-->", value)
    return inner


# ------------------------------------------------------------------ routes


@router.get(PATH, response_class=HTMLResponse, include_in_schema=False)
async def builder_page(request: Request) -> Response:
    private = season(request).private
    view = await compose_page(request, list(request.query_params.multi_items()))
    if isinstance(view, Response):
        return view
    page = site_nav.page(request, "builder", slots=view.slots, sources=view.credits,
                         canonical=view.canonical, description=view.description)
    return http.html(page, view.state, status=view.status, private=private)


@router.get(PATH + "/", include_in_schema=False)
async def builder_slashed(request: Request) -> Response:
    return _redirect(PATH, list(request.query_params.multi_items()), season(request).private)


@router.get(PANEL, response_class=HTMLResponse, include_in_schema=False)
async def builder_panel(request: Request) -> Response:
    """The page's ``<main>`` for the same parameters (the script's swap), or, with
    ``part=list`` or ``part=ties``, one disclosure's body; ``part=adjust`` is Adjust
    criteria's body, which the swap leaves for the script to fetch when it opens (C15)."""
    private = season(request).private
    asked = list(request.query_params.multi_items())
    part = _params(asked).get("part")
    rest = [(k, v) for k, v in asked if k != "part"]
    if part in PARTS:
        return await _part(request, rest, part)
    if part == "adjust":
        kept: list[str] = []
        token = _ADJUST_BODY.set(kept)
        try:
            view = await compose_page(request, rest, panel=True)
        finally:
            _ADJUST_BODY.reset(token)
        if isinstance(view, Response):
            return view
        return http.html(kept[0] if kept else "", view.state, status=view.status, api=True,
                         private=private)
    pairs = request.url.query if part is None else api.query_text(rest)
    token = _LAZY.set(PANEL + (f"?{pairs}&" if pairs else "?") + "part=adjust")
    try:
        view = await compose_page(request, rest, panel=True)
    finally:
        _LAZY.reset(token)
    if isinstance(view, Response):
        return view
    return http.html(main_markup(view.slots), view.state, status=view.status, api=True,
                     private=private)


async def _part(request: Request, asked: Sequence[tuple[str, str]], part: str) -> Response:
    context = season(request)
    params = _params(asked)
    try:
        query = api.parse_query(params, today=context.catalog.today())
    except api.Refused as refused:
        return http.html(f"<p>{e(refused.sentence)}</p>", "missing", status=422, api=True,
                         private=context.private)
    wants_h2h = any(t.id == "h2h_goals" for tokens in query.criteria.lists.values()
                    for t in tokens)
    reads = await api.read(context.catalog, past=wants_h2h)
    if reads.madrid is None or not reads.madrid.squad:
        return http.html(f"<p>{e(say.unavailable_line(reads.madrid is not None))}</p>",
                         "builder", status=503, api=True, private=context.private)
    try:
        fixture = api.resolve(query, reads)
        if fixture is None:
            raise api.Refused(api.no_fixture_line(reads))
        if part == "list":
            slot = (params.get("list") or "").strip().upper()
            if slot not in ROLE_NAMES:
                raise api.Refused(say.REFUSALS["slot"])
            body = _lists_body(api.slot_list(reads, query, fixture, slot))
        else:
            body = _ties_body(api.ties(reads, query, fixture))
    except api.Refused as refused:
        return http.html(f"<p>{e(refused.sentence)}</p>", "missing", status=422, api=True,
                         private=context.private)
    state = "degraded" if reads.partial else "builder"
    return http.html(body, state, api=True, private=context.private)
