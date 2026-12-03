"""Wikipedia and Wikidata etiquette (Phase X, X-08): Retry-After honoured, each step of the
Wikidata chain kept on its own, Search asking nothing, and a hung Wikipedia never holding a page.

Each test targets one way this site could ask Wikipedia or Wikidata more than it should, or keep
a reader waiting on them:

- a 429's ``Retry-After``, or a ``maxlag`` reply's, dropped, so the next view asks again before
  the time it was told (X0-real-08: asked again 39 s into a 54 s wait);
- the title-to-item step (Wikipedia's ``pageprops``) thrown away with the claims when only the
  claims fail, so every retry asks Wikipedia again;
- Search, which says "It asks no source anything new", asking for Real Madrid's people;
- a Wikipedia that accepts the connection and never answers holding a page 12 s and then 12 s
  more on the ``action=raw`` fallback (X0-perf-03: 24 s on every page), and its failure held
  only 30 s however often it repeats.

Every reply is built by ``season_wiki``; every club and player is invented (R7). Nothing leaves
the process. The cache's clock is moved by hand (``feed.monotonic``).
"""

from __future__ import annotations

import asyncio
import html
import re
from datetime import UTC, date, datetime

import httpx
import pytest
import season_v4 as v4
import season_wiki as wiki
from fastapi.testclient import TestClient
from test_season_player import BROWSER, QIDS, Wiki, app_for, no_network  # noqa: F401

from galactico.match_centre import feed as feed_module
from galactico.match_centre.feed import FeedCache
from galactico.match_centre.season import infobox as ib
from galactico.match_centre.season import revisions as rv
from galactico.match_centre.season import wiki_season as ws
from galactico.match_centre.season import wikidata as wd
from galactico.match_centre.season.catalog import held_people

DAY = date(2026, 11, 27)
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
TITLES = ["Kai Delantero", "Test Lateral"]
ITEMS = {"Kai Delantero": "Q900101", "Test Lateral": "Q900102"}
WIKI_TIMEOUT = {"connect": 3.0, "read": 5.0, "write": 5.0, "pool": 3.0}


class Clock:
    """``FeedCache``'s monotonic clock, moved by the test."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch) -> Clock:
    found = Clock()
    monkeypatch.setattr(feed_module, "monotonic", found)
    return found


class Upstream:
    """Wikipedia's ``pageprops`` and Wikidata's ``wbgetentities``, each answering what the test
    sets: a status (with its ``Retry-After``), a ``maxlag`` reply, or the invented items."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.titles: tuple[int, dict] | None = None      # (status, headers) when failing
        self.claims: tuple[int, dict] | None = None
        self.lagged = False

    def steps(self) -> list[str]:
        return ["pageprops" if r.url.host == "en.wikipedia.org" else r.url.params["props"]
                for r in self.requests]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        params = request.url.params
        if request.url.host == "en.wikipedia.org":
            if self.titles is not None:
                status, headers = self.titles
                return httpx.Response(status, headers=headers, text=wiki.RATE_LIMITED)
            return httpx.Response(200, json=wiki.pageprops_reply(
                {t: ITEMS.get(t) for t in params["titles"].split("|")}))
        if params["props"] == "claims":
            if self.lagged:
                return httpx.Response(200, json=wiki.maxlag_reply(), headers={"Retry-After": "5"})
            if self.claims is not None:
                status, headers = self.claims
                return httpx.Response(status, headers=headers, text="Service unavailable.")
            return httpx.Response(200, json=wiki.entities_claims({
                q: {"P2048": [wiki.height("+181")], "P19": [wiki.birthplace("Q900201")]}
                for q in params["ids"].split("|")}))
        return httpx.Response(200, json=wiki.entities_labels({"Q900201": "Villa Inventada"}))


def people(service: wd.Wikidata) -> dict[str, wd.WikidataPerson]:
    return asyncio.run(service.people(TITLES))


# ------------------------------------------------------------------ Retry-After (X-08, 1)


def test_a_429_on_the_titles_holds_every_request_for_its_retry_after(clock):
    upstream = Upstream()
    upstream.titles = (429, {"Retry-After": "54"})
    service = wd.Wikidata(transport=httpx.MockTransport(upstream))
    assert people(service) == {}
    assert upstream.steps() == ["pageprops"]
    # Asked again 39 s into a 54 s wait on 2 December (X0-real-08): never before the 54 s.
    for later in (1, 30, 39, 53.9):
        clock.now = 1000 + later
        assert people(service) == {}
        assert upstream.steps() == ["pageprops"], f"asked again {later} s into a 54 s wait"
    upstream.titles = None
    clock.now = 1000 + 54.1
    found = people(service)
    assert upstream.steps() == ["pageprops", "pageprops", "claims", "labels"]
    assert {t: (p.qid, p.height_cm, p.birthplace) for t, p in found.items()} == {
        "Kai Delantero": ("Q900101", 181, "Villa Inventada"),
        "Test Lateral": ("Q900102", 181, "Villa Inventada")}


def test_a_maxlag_reply_holds_the_claims_for_its_retry_after_and_keeps_the_items(clock):
    upstream = Upstream()
    upstream.lagged = True
    service = wd.Wikidata(transport=httpx.MockTransport(upstream))
    assert people(service) == {}
    assert upstream.steps() == ["pageprops", "claims"]
    clock.now = 1000 + 4.9
    assert people(service) == {}
    assert upstream.steps() == ["pageprops", "claims"], "held its 5 s"
    upstream.lagged = False
    clock.now = 1000 + 5.1
    found = people(service)
    # Wikidata is asked again once its 5 s have passed; Wikipedia is not asked again at all.
    assert upstream.steps() == ["pageprops", "claims", "claims", "labels"]
    assert found["Kai Delantero"].height_cm == 181


def test_the_items_are_kept_a_month_when_the_claims_fail(clock):
    upstream = Upstream()
    upstream.claims = (503, {"Retry-After": "20"})
    service = wd.Wikidata(transport=httpx.MockTransport(upstream))
    # A batch whose claims can't be read is left out, as before: never a height of "—" for a
    # player whose item was found but not read (R8).
    assert people(service) == {}
    clock.now = 1000 + 10
    assert people(service) == {}
    assert upstream.steps() == ["pageprops", "claims"]
    for later in (21, 400, 3600):
        clock.now = 1000 + later
        assert people(service) == {}
    assert upstream.steps().count("pageprops") == 1
    assert upstream.steps().count("claims") == 4
    upstream.claims = None
    clock.now = 1000 + 3 * 3600
    assert people(service)["Test Lateral"].qid == "Q900102"
    clock.now = 1000 + 8 * 24 * 3600     # the facts' week over; the items still kept
    people(service)
    assert upstream.steps().count("pageprops") == 1
    assert upstream.steps()[-2:] == ["claims", "labels"]


# ------------------------------------------------------------------ a hung Wikipedia (X-08, 4, 5)


def _hung(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("no answer", request=request)


class Recorder:
    """A transport that records every request and answers with ``answer``."""

    def __init__(self, answer) -> None:
        self.answer = answer
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answer(request)


def test_every_wikipedia_reader_waits_five_seconds_for_an_answer():
    seen = Recorder(lambda request: httpx.Response(503, headers={"Retry-After": "9"}))
    transport = httpx.MockTransport(seen)

    async def run():
        for call in (ws.MadridSeason(transport=transport).facts(DAY),
                     ib.Infoboxes(transport=transport).read(TITLES),
                     wd.Wikidata(transport=transport).people(TITLES),
                     rv.Revisions(transport=transport).stubs(wiki.TITLE, "2026-07-01T00:00:00Z"),
                     rv.Revisions(transport=transport).snapshots(
                         wiki.TITLE, [rv.RevisionStub(1000001, "2026-08-22T22:00:00Z")]),
                     ws.MadridSeason(transport=transport).check(DAY)):
            try:
                await call
            except ws.FeedError:
                pass

    asyncio.run(run())
    assert len(seen.requests) >= 6
    for request in seen.requests:
        # Connect in 3 s and an answer within 5 (X0-perf-03: 12 s, then 12 s more on raw).
        assert request.extensions["timeout"] == WIKI_TIMEOUT, request.url


def test_a_season_article_that_never_answers_is_not_asked_again_raw():
    upstream = Recorder(_hung)
    with pytest.raises(ws.FeedError):
        asyncio.run(ws.MadridSeason(transport=httpx.MockTransport(upstream)).facts(DAY))
    assert [(r.url.path, r.url.params.get("action")) for r in upstream.requests] == [
        ("/w/api.php", "parse")]


def test_a_4xx_on_the_parse_api_still_falls_back_to_the_raw_wikitext():
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/w/index.php":
            return httpx.Response(200, text=wiki.sample_article())
        return httpx.Response(404)

    upstream = Recorder(answer)
    found = asyncio.run(ws.MadridSeason(transport=httpx.MockTransport(upstream)).facts(DAY))
    assert found.matches
    assert [r.url.path for r in upstream.requests] == ["/w/api.php", "/w/index.php"]


def test_a_batch_of_infoboxes_that_never_answers_is_not_read_article_by_article():
    upstream = Recorder(_hung)
    assert asyncio.run(ib.Infoboxes(transport=httpx.MockTransport(upstream)).read(TITLES)) == {}
    assert [r.url.path for r in upstream.requests] == ["/w/api.php"]


def test_revisions_that_never_answer_are_not_read_one_by_one():
    upstream = Recorder(_hung)
    service = rv.Revisions(transport=httpx.MockTransport(upstream))
    wanted = [rv.RevisionStub(1000001 + n, f"2026-08-{22 + n}T22:00:00Z") for n in range(4)]
    assert asyncio.run(service.snapshots(wiki.TITLE, wanted)) == []
    assert [r.url.path for r in upstream.requests] == ["/w/api.php"]


def test_repeated_timeouts_back_off_past_thirty_seconds_to_five_minutes(clock):
    upstream = Recorder(_hung)
    season = ws.MadridSeason(transport=httpx.MockTransport(upstream))
    asked_at: list[float] = []
    for second in range(0, 1500):
        clock.now = 1000 + second
        before = len(upstream.requests)
        with pytest.raises(ws.FeedError):
            asyncio.run(season.facts(DAY))
        if len(upstream.requests) > before:
            asked_at.append(second)
    gaps = [b - a for a, b in zip(asked_at, asked_at[1:], strict=False)]
    # 30 s, then doubled while it keeps timing out, never past five minutes.
    assert gaps[:6] == [30, 60, 120, 240, 300, 300]


def test_other_feeds_keep_their_thirty_second_hold(clock):
    # The backoff is the Wikipedia readers' own (``max_retry``): a cache built without it keeps
    # retrying every 30 s, as every other feed does.
    async def failing() -> list:
        raise httpx.ReadTimeout("no answer")

    cache = FeedCache(4)
    asked: list[float] = []

    async def counted() -> list:
        asked.append(clock.now)
        return await failing()

    for second in range(0, 200):
        clock.now = 1000 + second
        with pytest.raises(ws.FeedError):
            asyncio.run(cache.get("k", 60, counted))
    assert [b - a for a, b in zip(asked, asked[1:], strict=False)] == [30] * 6


def test_a_held_snapshot_is_read_without_a_request_at_any_age(clock):
    cache = FeedCache(4)
    assert cache.peek("k") is None
    calls = []

    async def fetch() -> list:
        calls.append(1)
        return [{"a": 1}]

    asyncio.run(cache.get("k", 60, fetch))
    clock.now += 10_000
    assert cache.peek("k").rows == [{"a": 1}] and calls == [1]


# ------------------------------------------------------------------ Search asks nothing (X-08, 3)


class Counting(Wiki):
    """The players' Wiki of ``test_season_player``, every request to Wikipedia or Wikidata
    counted."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[httpx.URL] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url)
        return super().__call__(request)


def _people_not_held(app) -> None:
    """Real Madrid's season article held (another page read it), his players' articles and
    items not: the reads Search must not make."""
    catalog = app.state.catalog
    catalog.infoboxes.cache = FeedCache(32)
    catalog.wikidata.cache = FeedCache(32)


def _warm(client: TestClient) -> None:
    for slug in ("la-liga", "champions-league", "premier-league"):
        for _ in range(3):
            client.get(f"/competitions/{slug}?tab=clubs", headers=BROWSER)
    for _ in range(2):
        client.get("/teams/86-real-madrid", headers=BROWSER)


def _madrid_names() -> set[str]:
    return {p.wp_name for p in v4.SQUAD if p.wp_title and p.group is not None}


def test_search_entries_read_only_the_people_held():
    world = v4.sample_world()
    world.available = 1000
    mediawiki = Counting()
    app = app_for(world, mediawiki=mediawiki)
    with TestClient(app) as client:
        _warm(client)
        _people_not_held(app)
        mediawiki.asked.clear()
        calls = len(world.calls)
        view = asyncio.run(app.state.catalog.search_entries())
    assert mediawiki.asked == [] and len(world.calls) == calls
    names = {e.name for e in view.value if e.kind == "player" and e.madrid}
    # Real Madrid's squad is still listed, from the season article held.
    assert names and names <= _madrid_names() | {p.name for p in v4.SQUAD}
    assert len(names) >= 15


def test_held_people_without_the_season_article_list_no_madrid_player_and_ask_nothing():
    world = v4.sample_world()
    world.available = 1000
    mediawiki = Counting()
    app = app_for(world, mediawiki=mediawiki)
    with TestClient(app):
        view = asyncio.run(app.state.catalog.search_entries())
    assert mediawiki.asked == []
    assert not [e for e in view.value if e.kind == "player" and e.madrid]


def test_held_people_is_a_scope_not_a_switch():
    async def run():
        from galactico.match_centre.season import catalog as catalog_module
        inside = []
        with held_people():
            inside.append(catalog_module._HELD_PEOPLE.get())
        return inside, catalog_module._HELD_PEOPLE.get()

    inside, after = asyncio.run(run())
    assert inside == [True] and after is False


@pytest.mark.xfail(strict=True, reason="needs X1-B's views/search.py to read under "
                   "catalog.held_people() (requests/X1-A2.md R1); the root removes this mark")
def test_the_search_page_and_its_suggestions_ask_no_source_for_people():
    world = v4.sample_world()
    world.available = 1000
    mediawiki = Counting()
    app = app_for(world, mediawiki=mediawiki)
    with TestClient(app) as client:
        _warm(client)
        _people_not_held(app)
        mediawiki.asked.clear()
        calls = len(world.calls)
        page = client.get("/search?q=a", headers=BROWSER)
        panel = client.get("/api/season/search/panel?q=a", headers=BROWSER)
        keyless = TestClient(app_for(None, mediawiki=mediawiki))
        with keyless:
            for _ in range(2):
                keyless.get("/teams/86-real-madrid", headers=BROWSER)
            _people_not_held(keyless.app)
            mediawiki.asked.clear()
            bare = keyless.get("/search?q=a", headers=BROWSER)
    assert page.status_code == panel.status_code == bare.status_code == 200
    assert mediawiki.asked == [], [str(u) for u in mediawiki.asked]
    assert len(world.calls) == calls
    shown = set(re.findall(r'data-key="([^"]+)"', html.unescape(page.text)))
    assert any(key.startswith("700") for key in shown), "Real Madrid's squad still listed"
    assert QIDS  # the items exist upstream; Search never asked for them
