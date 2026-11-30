"""R13 pins for the lineup builder (PLAN L3-B; REC 10.13, 8.1).

The builder adds pages and replies; it must change nothing that answered before it, apart from
the one named way in. These tests target the ways it could:

- Lineup's page (``web/studio.html``, ``web/studio.js``) changed beyond the named link: the
  header's "Build against an opponent" and the next match's "Pick an XI for <opponent>". Both
  files, with that link taken out, are held byte for byte to what they were before wave L3
  (commit 1ecd031), by digest;
- the link computing anything: it writes two addresses, carries the board's formation only
  where the board's own link does (the reader changed the board), orders nothing and asks
  only the builder's menus;
- a builder route answering, or changing, an address that answered before: ``/lineup``,
  ``/api/studio/*`` and every archive route (``/player``, ``/match``, ``/xi``, ``/squad``,
  ``/transfer`` and their APIs) give the same status, headers and bytes with the builder's
  router registered as without it, on the hosted app and on the local one. Without the
  builder's page as well, only the shell's navigation differs (ADR-0037, B6: Lineup opens the
  builder first, pinned in ``test_site_nav``); everything from ``<main`` on is the same bytes.

Every upstream is stubbed (``test_lineup_studio``'s invented squad article, empty free feeds);
nothing leaves the process.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from galactico.match_centre.builder import routes as builder
from galactico.match_centre.openfootball import OpenFootball
from galactico.match_centre.public import create_centre
from galactico.match_centre.season import routes as season_routes

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
LAB = ROOT / "galactico" / "api" / "player_lab.py"

BEFORE = {
    "studio.html": "e1ccd61f6ae0e8b55353bd9465c3265ea2811671c422718c96c5b22cae9c4c0e",
    "studio.js": "a85c26108534e5a2689312129bb9700f665567c13f036737ccbc8d54ca1b2a75",
}
"""The digests of ``web/studio.html`` and ``web/studio.js`` before wave L3 (commit 1ecd031)."""

LINK = re.compile(r'\n[ ]*<a [^>]*\bid="build"[^>]*>.*?</a\s*>', re.S)
"""The header's link to the builder, the one element wave L3 adds to ``studio.html``."""
WAY_IN = re.compile(r"// -+ the way into the builder\n.*?(?=// -+ start\n)", re.S)
"""The builder's section of ``studio.js``, the one block wave L3 adds there."""

STUDIO = ("/lineup", "/lineup?formation=4-3-3&xi=9-7-11-6-8-10-2-3-4-5-1",
          "/api/studio/squad", "/api/studio/scorers", "/api/studio/next",
          "/api/studio/lineup?formation=4-3-3&xi=9-7-11-6-8-10-2-3-4-5-1&season=2026-27",
          "/api/studio/activity/Unknown")
ARCHIVE = ("/player", "/match", "/xi", "/squad", "/transfer", "/about", "/api/health",
           "/api/meta", "/api/constructs", "/api/players?q=ma", "/api/scatter",
           "/api/matches", "/api/squad/clubs", "/api/transfer/clubs", "/api/xi/scenarios",
           "/api/answers/matches", "/api/evidence/verdicts", "/no-such-page")


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ Lineup's own files


def test_lineup_is_byte_for_byte_what_it_was_apart_from_the_named_link():
    html = (WEB / "studio.html").read_text(encoding="utf-8")
    link = LINK.search(html)
    assert link is not None and len(LINK.findall(html)) == 1
    assert 'href="/lineup/builder"' in link.group(0)
    assert "Build against an opponent" in link.group(0)
    assert _digest(LINK.sub("", html, count=1)) == BEFORE["studio.html"]

    script = (WEB / "studio.js").read_text(encoding="utf-8")
    block = WAY_IN.search(script)
    assert block is not None
    assert script.count("  syncBuilder();\n") == 1 and script.count(
        "  builderLink(game, links);\n") == 1
    without = WAY_IN.sub("", script, count=1).replace("  syncBuilder();\n", "", 1).replace(
        "  builderLink(game, links);\n", "", 1)
    assert _digest(without) == BEFORE["studio.js"]


def test_the_way_in_writes_two_addresses_and_computes_nothing():
    script = (WEB / "studio.js").read_text(encoding="utf-8")
    block = WAY_IN.search(script).group(0)
    code = re.sub(r"//[^\n]*", "", block)
    # It orders nothing and picks nothing (R10): no sort, no comparison of players.
    assert ".sort(" not in code and "localeCompare" not in code and "level" not in code
    # It asks the builder's menus only, and writes builder addresses only.
    assert re.findall(r"get\('([^']+)'\)", code) == [builder.PREFIX + "/options"]
    assert "const BUILDER = '/lineup/builder';" in code
    # The fixture it names is the builder's own, on the card's day; the opponent's name in
    # the link's words is the builder's too.
    assert "f.day === game.day" in code and "fixture.opponent.short" in code
    # The board's formation goes with it only where the board's own link carries it: once
    # the reader has changed the board (``syncUrl``'s "clean" rule).
    assert "isProposed() && state.formation === data.default" in code
    assert "params.set('formation', state.formation)" in code


# ------------------------------------------------------------------ the served bytes


@pytest.fixture
def upstream(monkeypatch, offline_feeds):
    """The invented squad article for every Wikipedia read, a fixed next match, a fixed
    clock: two apps built one after the other give the same bytes."""
    from datetime import UTC
    from datetime import datetime as real

    import test_lineup_studio as studio_tests

    from galactico.match_centre import feed

    class Fixed(real):
        @classmethod
        def now(cls, tz=None):
            return real(2026, 11, 26, 12, tzinfo=UTC)

    monkeypatch.setattr(feed, "datetime", Fixed)
    studio_tests._upstream(monkeypatch)

    async def summary(self, today):
        return {"next": {"id": "es.1-2026-f27c047388ef136d", "code": "es.1",
                         "competition": "La Liga", "home": "Real Madrid CF",
                         "away": "Deportivo Prueba", "day": "2026-11-29", "kickoff": "21:00",
                         "round": "Matchday 14"}, "unavailable": None, "warnings": []}

    monkeypatch.setattr(OpenFootball, "summary", summary)


def _replies(app, paths) -> dict[str, tuple]:
    with TestClient(app) as client:
        found = {}
        for path in paths:
            reply = client.get(path, follow_redirects=False)
            headers = sorted((k, v) for k, v in reply.headers.items()
                             if k not in ("date", "content-length"))
            found[path] = (reply.status_code, headers, reply.content)
        return found


def _without(monkeypatch, *, page: bool) -> None:
    """The season router as it stood before the builder: its API's router empty, and its
    page's too where ``page``."""
    monkeypatch.setattr(season_routes.builder, "router", lambda: APIRouter())
    if page:
        monkeypatch.setattr(season_routes.builder_page, "router", APIRouter())


def _main(content: bytes) -> bytes:
    """A page from its ``<main`` on: everything but the shell's head and navigation."""
    start = content.find(b"<main")
    assert start >= 0
    return content[start:]


def _same_but_the_navigation(shipped: dict, before: dict) -> int:
    """Each reply the same but a page's shell; the number of pages whose shell differs."""
    assert shipped.keys() == before.keys()
    shells = 0
    for path, (status, headers, content) in shipped.items():
        was = before[path]
        assert (status, headers) == was[:2], path
        if content.lstrip().lower().startswith(b"<!doctype html"):
            assert _main(content) == _main(was[2]), path
            shells += content != was[2]
        else:
            assert content == was[2], path
    return shells


def test_lineup_and_the_studio_replies_keep_their_bytes_on_the_hosted_app(upstream,
                                                                          monkeypatch):
    shipped = _replies(create_centre("Test"), STUDIO)
    assert shipped["/api/studio/squad"][0] == 200 and shipped["/lineup"][0] == 200
    assert shipped["/api/studio/next"][0] == 200
    with monkeypatch.context() as patch:
        _without(patch, page=False)
        assert _replies(create_centre("Test"), STUDIO) == shipped
    with monkeypatch.context() as patch:
        _without(patch, page=True)
        # Not vacuous: without the builder's page, Lineup's navigation opens the board.
        assert _same_but_the_navigation(shipped, _replies(create_centre("Test"), STUDIO))


def _local(name: str):
    """A fresh copy of the local app (``galactico.api.player_lab``), built now, so that the
    season router it includes is the one patched in at the time."""
    spec = importlib.util.spec_from_file_location(f"galactico.api._r13_{name}", LAB)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app


def test_every_archive_route_keeps_its_bytes_on_the_local_app(upstream, monkeypatch):
    paths = ARCHIVE + STUDIO
    shipped = _replies(_local("shipped"), paths)
    assert shipped["/xi"][0] == 200 and shipped["/no-such-page"][0] == 404
    with monkeypatch.context() as patch:
        _without(patch, page=False)
        assert _replies(_local("without_api"), paths) == shipped
    with monkeypatch.context() as patch:
        _without(patch, page=True)
        assert _same_but_the_navigation(shipped, _replies(_local("without_builder"), paths))


def test_no_builder_route_answers_an_address_outside_its_own(upstream):
    """The builder's addresses are ``/lineup/builder`` and ``/api/season/lineup/builder/*``;
    nothing else it registers can answer, so nothing that answered before is shadowed."""
    with TestClient(create_centre("Test")) as client:
        for path in ("/lineup/builderx", "/api/season/lineup/builderx",
                     "/api/season/lineup/builder", "/lineup/builder/list"):
            assert client.get(path, follow_redirects=False).status_code in (404, 308), path
    routes = builder.router().routes
    assert routes and all(r.path.startswith(builder.PREFIX + "/") for r in routes)
