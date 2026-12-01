"""The season router on both apps (PLAN P0-A): redirects, the designed 404s, lifetimes, the
warm run and the stub hosted app.

Each test targets one way the skeleton could mislead, leak or break an address:

- a redirect that loses the query, is not permanent, loops with the framework's own slash
  redirect, or sends a reader to a page no route answers;
- a season route that answers an archive address on the full app (R13);
- an unknown club, player, match or competition answered with the generic "not here" page,
  the framework's JSON, or a 200;
- a reply kept by the CDN while in play, kept when it is a 503, marked ``private``, kept where
  the private feed is mounted, or a ``/api/season/*`` reply without ``noindex``;
- the warm run reachable without its secret, or kept by a cache;
- a view reading another app's catalogue, or linking an entity page the app does not serve;
- the stub app reaching the network, or its gallery failing the copy guard.

No test reaches the network: every client has an injected transport, and the real transport
is refused for the whole module.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import season_v4 as v4
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from galactico import site_nav
from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
from galactico.match_centre.api_football import ApiFootball
from galactico.match_centre.public import create_centre
from galactico.match_centre.routes import make_router
from galactico.match_centre.season import canon, http, warm
from galactico.match_centre.season import routes as season_routes
from galactico.match_centre.season.budget import Budget
from galactico.match_centre.season.catalog import Catalog
from galactico.match_centre.season.football_data import FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.markup import Links
from galactico.match_centre.season.model import Match, Side, TeamRef
from galactico.match_centre.season.revisions import Revisions
from galactico.match_centre.season.views import Season, season
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata

ROOT = Path(__file__).resolve().parents[1]
BROWSER = {"accept": "text/html,application/xhtml+xml"}
SECRET = "a-long-random-test-secret"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Nothing leaves the process: the real transport fails the test."""
    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)


@pytest.fixture(scope="module")
def hosted():
    with TestClient(create_centre("Hosted")) as client:
        yield client


@pytest.fixture(scope="module")
def local():
    from galactico.api.player_lab import app

    with TestClient(app) as client:
        yield client


def get(client: TestClient, path: str, **kwargs):
    return client.get(path, follow_redirects=False, **kwargs)


# ------------------------------------------------------------------ redirects (PL 5.3)


@pytest.fixture(scope="module")
def every_page_served():
    """The redirects as they stand once every season page is served (P1 to P3)."""
    app = FastAPI()
    app.include_router(canon.router())
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize(("asked", "location"), [
    ("/matches", "/"),
    ("/matches?day=2026-11-28&comp=la-liga", "/?day=2026-11-28&comp=la-liga"),
    ("/matches/", "/"),
    ("/teams", "/search?type=club"),
    ("/teams/", "/search?type=club"),
    ("/teams?q=%20Real%20%20MADRID%20", "/search?q=real+madrid&type=club"),
    ("/players", "/search?type=player"),
    ("/players?q=Kai&type=competition", "/search?q=kai&type=player"),
])
def test_the_index_addresses_go_to_their_pages_for_good_with_the_query(every_page_served,
                                                                        asked, location):
    reply = get(every_page_served, asked)
    assert reply.status_code == 308, asked
    assert reply.headers["location"] == location
    assert reply.headers["cache-control"] == "max-age=300"
    assert "private" not in str(reply.headers).lower()


@pytest.mark.parametrize("app", ["hosted", "local"])
def test_an_index_address_goes_only_to_a_page_the_app_serves(app, request, offline_feeds):
    # P0 root step: "/" is both apps' front door, so /matches goes there now; /teams and
    # /players waited for Search, since a redirect to a page no route answers would only lead
    # to a 404. Re-pinned in wave P3 (PLAN P3-A, ADR-0037): Search is served on both apps, so
    # /teams and /players go to it with their type, and it answers (from what is held: the
    # free feeds answer an empty season here, offline_feeds).
    client = request.getfixturevalue(app)
    moved = get(client, "/matches?day=2026-11-28")
    assert moved.status_code == 308 and moved.headers["location"] == "/?day=2026-11-28"
    for path, location in (("/teams", "/search?type=club"), ("/teams/", "/search?type=club"),
                           ("/players", "/search?type=player"),
                           ("/players?q=kai", "/search?q=kai&type=player")):
        reply = get(client, path, headers=BROWSER)
        assert reply.status_code == 308 and reply.headers["location"] == location, path
        landed = client.get(location, headers=BROWSER)
        assert landed.status_code == 200 and "<h1>Search</h1>" in landed.text, path


def test_a_trailing_slash_goes_to_the_address_without_it_where_a_view_answers_it():
    views = APIRouter()

    @views.get("/teams/{key}")
    def team(key: str):
        return PlainTextResponse(key)

    @views.get("/competitions")
    def leagues():
        return PlainTextResponse("leagues")

    app = FastAPI()
    app.include_router(views)
    app.include_router(canon.router(lambda path: path in ("/teams/{key}", "/competitions")))
    with TestClient(app) as client:
        moved = get(client, "/teams/86-real-madrid/?tab=squad&comp=la-liga")
        assert moved.status_code == 308
        assert moved.headers["location"] == "/teams/86-real-madrid?tab=squad&comp=la-liga"
        assert get(client, "/competitions/").headers["location"] == "/competitions"
        assert client.get("/teams/86-real-madrid/").text == "86-real-madrid"
        # Where no view answers the address, no slash redirect exists: never a loop.
        for path in ("/players/x/", "/search/", "/following/", "/lineup/builder/"):
            assert get(client, path).status_code == 404, path


@pytest.mark.parametrize("app", ["hosted", "local"])
def test_no_redirect_loops_where_the_season_pages_are_not_served_yet(app, request,
                                                                     offline_feeds):
    client = request.getfixturevalue(app)
    # Re-pinned in wave P1 (PLAN P1-B, ADR-0037): /competitions is served, so "/competitions/"
    # is its one redirect and "/competitions/xyz" the view's designed 404 (no loop either way).
    # Re-pinned in wave P2 (PLAN P2-A, P2-B, ADR-0037): Match's and Team's views are served
    # too, and look their key up (Match reads its day; Team, with no key, the free feeds), so
    # the free feeds answer an empty season (offline_feeds): "/teams/nope" is the view's
    # designed 404 and "/teams/nope/" its one slash redirect.
    # Re-pinned in wave P3 (PLAN P3-A, P3-B, ADR-0037): Player's, Search's and Following's
    # views are served, so "/players/x/" is one slash redirect to the view's designed 404, and
    # "/search/" and "/following/" one each to their page.
    for path in ("/teams/nope", "/teams/nope/", "/competitions/xyz",
                 "/players/x/", "/matches/a-v-b-2026-01-01/"):
        reply = client.get(path, headers=BROWSER)
        assert reply.status_code == 404, path
        assert len(reply.history) <= 1, (path, [r.status_code for r in reply.history])
    reply = client.get("/search/", headers=BROWSER)
    assert reply.status_code == 200 and [r.status_code for r in reply.history] == [308]
    moved = client.get("/following/", headers=BROWSER, follow_redirects=False)
    assert moved.status_code == 308 and moved.headers["location"] == "/following"


@pytest.mark.parametrize(("asked", "canonical"), [
    ("Real_Madrid", "real-madrid"),
    ("86-Real-Madrid", "86-real-madrid"),
    ("86-real madrid", "86-real-madrid"),
    ("Vinícius-Júnior", "vinicius-junior"),
    ("ES.1-2026-0123456789ABCDEF", "es.1-2026-0123456789abcdef"),
    ("real-madrid", None),
    ("es.1-2026-0123456789abcdef", None),
    ("—", None),
    ("x.y", None),
])
def test_a_key_spelled_out_of_the_grammar_has_one_canonical_spelling(asked, canonical):
    assert canon.spelling(asked) == canonical


def test_an_entity_asked_under_another_key_goes_to_its_own_key():
    request = SimpleNamespace(query_params=SimpleNamespace(
        multi_items=lambda: [("tab", "squad")]))
    moved = canon.settle(request, "/teams/", "86", "86-real-madrid")
    assert moved.status_code == 308 and moved.headers["location"] == (
        "/teams/86-real-madrid?tab=squad")
    assert canon.settle(request, "/teams/", "86-real-madrid", "86-real-madrid") is None
    with pytest.raises(ValueError):
        canon.settle(request, "/player/", "x", "y")


def _match(**changes) -> Match:
    base = dict(key="564001-real-madrid-v-norte-2026-11-28", fd_id=564001,
                legacy_keys=("es.1-2026-0123456789abcdef",), competition="la-liga",
                season="2026/27", stage=None, matchday=4, group=None,
                kickoff_utc="2026-11-28T20:00:00Z", kickoff_confirmed=True, status="TIMED",
                home=TeamRef("86-real-madrid", 86, "Real Madrid CF", "Real Madrid", "RMA"),
                away=TeamRef("90002-norte", 90002, "Norte CF", "Norte", "NOR"),
                result=Side(None, None), half_time=Side(None, None), duration=None,
                winner=None, referee=None, ground=None, attendance=None, report_url=None,
                source_updated=None, sources=())
    return Match(**(base | changes))


def test_a_legacy_board_id_goes_to_the_numeric_key_only_once_the_crosswalk_joined_it():
    joined = _match()
    assert canon.legacy_target("es.1-2026-0123456789abcdef", joined) == joined.key
    keyless = _match(key="real-madrid-v-norte-cf-2026-11-28", fd_id=None)
    assert canon.legacy_target("es.1-2026-0123456789abcdef", keyless) is None
    other = _match(legacy_keys=())
    assert canon.legacy_target("es.1-2026-0123456789abcdef", other) is None
    assert canon.legacy_target(joined.key, joined) is None


def test_the_search_query_and_an_id_list_have_one_normal_form():
    assert canon.search_q("  Vinícius   JÚNIOR ") == "vinícius júnior"
    assert len(canon.search_q("x" * 200)) == canon.Q_LIMIT
    assert canon.search_type("Team") == "club" and canon.search_type("nonsense") == "all"
    assert canon.search_query({"type": "all", "q": " ", "page": "2"}) == []
    assert canon.search_query({"q": "Norte", "type": "clubs"}) == [("q", "norte"),
                                                                     ("type", "club")]
    assert canon.id_list(["86,81", "81", "x-y", "bad key", "1000"]) == ["81", "86", "1000",
                                                                       "x-y"]
    assert canon.id_list([",".join(str(n) for n in range(50))]) == [str(n) for n in range(30)]


# ------------------------------------------------------------------ no archive address (R13)

ARCHIVE_PATHS = ("/match", "/player", "/xi", "/squad", "/transfer", "/api/matches",
                 "/api/matches/2565907", "/api/matches/2565907/events", "/api/players",
                 "/api/players/3359", "/api/compare", "/api/scatter", "/api/meta",
                 "/api/explore/ball_progression", "/api/xi/check", "/api/squad/depth",
                 "/api/transfer/candidates", "/api/answers/player", "/")


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x1", path)


def _leaves(routes, seen=None):
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from _leaves(inner.routes)
        elif getattr(route, "path", None) is not None:
            yield route


def test_no_season_route_answers_an_archive_address_on_the_full_app(local):
    router = season_routes.season_router(local.app.state.catalog)
    season_paths = {route.path for route in _leaves(router.routes)}
    archive = [route.path for route in _leaves(local.app.routes)
               if route.path not in season_paths]
    for path in [*ARCHIVE_PATHS, *(_concrete(p) for p in archive)]:
        assert not season_routes._answers(router, path), path
    # And every archive page still answers as before. (Re-pinned in wave P1, PLAN P1-A: "/"
    # is the season Matches page, which reads its day; its own tests are test_season_matches.)
    for path in ("/match", "/player", "/xi", "/squad", "/transfer", "/lineup"):
        assert local.get(path).status_code == 200, path


# ------------------------------------------------------------------ the designed 404s (PR 5.2)


def _views_that_find_nothing() -> APIRouter:
    """The entity views as P1 to P3 write them, for a key no source lists."""
    views = APIRouter()
    for pattern, kind in (("/teams/{key}", "club"), ("/players/{key}", "player"),
                          ("/matches/{key}", "match"), ("/competitions/{key}", "competition")):
        def missing(key: str, _kind: str = kind):
            raise http.Missing(_kind)

        views.add_api_route(pattern, missing, methods=["GET"])
    return views


@pytest.fixture
def with_entity_views(request):
    """``app`` ("hosted" or "local") with the entity views added for one test, then removed."""
    added = []

    def add(name: str) -> TestClient:
        client = request.getfixturevalue(name)
        routes = client.app.router.routes
        added.append((routes, list(routes)))
        client.app.include_router(_views_that_find_nothing())
        return client

    yield add
    for routes, before in added:
        routes[:] = before


@pytest.mark.parametrize("app", ["hosted", "local"])
@pytest.mark.parametrize(("path", "heading", "sentence"), [
    ("/teams/90009-nowhere", "Club not found",
     "We can’t find this club in the sources this site reads."),
    ("/players/x", "Player not found",
     "We can’t find this player in the sources this site reads."),
    # A slug key: a football-data.org key on an app that doesn't read it is the degraded 503
    # (V1-R-20, V2), never "not found".
    ("/matches/a-v-b-2026-01-01", "Match not found",
     "We can’t find this match in the sources this site reads."),
    ("/competitions/nowhere", "Competition not found",
     "We can’t find this competition in the sources this site reads."),
])
def test_an_unknown_entity_gets_its_designed_404_on_both_apps(app, path, heading, sentence,
                                                              request, with_entity_views,
                                                              offline_feeds):
    # Before its view is served, an address under an entity's namespace is the generic page:
    # nothing has looked the key up, so nothing may say the sources lack it (P0 root step;
    # Real Madrid's own address must never read "Club not found").
    before = html.unescape(request.getfixturevalue(app).get(path, headers=BROWSER).text)
    # Re-pinned in wave P3 (PLAN P3-A, ADR-0037): and Player's (its key isn't the grammar's
    # here, so the view answers its own variant).
    if not path.startswith(("/competitions/", "/matches/", "/teams/", "/players/")):
        # Re-pinned in wave P1 (PLAN P1-B, ADR-0037): Competition's view is served, so its
        # namespace answers with the view's own variant before the stand-in views are added.
        # Re-pinned in wave P2 (PLAN P2-A, P2-B, ADR-0037): so are Match's and Team's (no key
        # here: the free feeds, offline, list no such club, and the view answers itself).
        assert "<h1>That page isn’t here</h1>" in before and heading not in before
    client = with_entity_views(app)
    reply = client.get(path, headers=BROWSER)
    assert reply.status_code == 404 and reply.headers["content-type"].startswith("text/html")
    page = html.unescape(reply.text)
    assert f"<h1>{heading}</h1>" in page and f'<p class="page-answer">{sentence}</p>' in page
    assert "<title>Page not found · Galáctico</title>" in page
    assert page.count("ui-btn-primary") == 1 and '"detail"' not in page
    # The designed 404 is kept five minutes on the CDN and a minute in a browser (a view where
    # the private feed is mounted passes ``private`` and sends no-store, tested below).
    assert reply.headers.get("cache-control") == "max-age=60"
    assert reply.headers["vercel-cdn-cache-control"] == "s-maxage=300, stale-if-error=86400"
    assert scan_labels(visible_text(reply.text)) == []
    # Re-pinned in wave V2 (N-G06, V1-A2-09): a client that does not ask for HTML gets the
    # same page (only ``/api/`` answers JSON), so a cache never keeps the JSON for a browser.
    plain = client.get(path)
    assert plain.status_code == 404 and plain.headers["content-type"].startswith("text/html")
    assert f'<p class="page-answer">{sentence}</p>' in html.unescape(plain.text)


def test_a_view_that_cannot_find_its_entity_answers_the_variant_and_the_json_sentence(
        offline_feeds):
    # Re-pinned in wave P2 (PLAN P2-B, ADR-0037): the Team view, served before the stand-ins
    # below, answers /teams/{key} itself; with no key and the free feeds offline it finds no
    # such club and raises the same designed 404.
    app = create_centre("Hosted")

    @app.get("/teams/{key}")
    def team(key: str):
        raise http.Missing("club")

    @app.get("/competitions/{slug}")
    def competition(slug: str):
        raise http.Missing("not_covered")

    @app.get("/api/season/teams/{key}")
    def team_json(key: str):
        raise http.Missing("club", api=True)

    @app.get("/search")
    def search():
        return PlainTextResponse("search")

    with TestClient(app) as client:
        page = client.get("/teams/90009-nowhere", headers=BROWSER)
        assert page.status_code == 404
        text = html.unescape(page.text)
        assert "<h1>Club not found</h1>" in text
        # Search answers: it is the first way on, the navigation after it.
        ways = re.findall(r'<a class="ui-btn[^"]*" href="([^"]+)">([^<]+)</a>', text)
        assert ways[0] == ("/search?type=club", "Search clubs and players")
        # Re-pinned in wave P4 (the nav switch, ADR-0037): PR 3.1's destinations.
        # Re-pinned in wave L3 (PLAN L3-A, ADR-0038): Lineup opens the builder (B6, P-D13),
        # which the app now serves.
        assert [href for href, _ in ways[1:]] == ["/match-centre", "/competitions",
                                                  "/teams/86-real-madrid", "/lineup/builder",
                                                  "/following"]
        assert page.headers["vercel-cdn-cache-control"] == "s-maxage=300, stale-if-error=86400"
        covered = html.unescape(client.get("/competitions/europa-league", headers=BROWSER).text)
        assert "<h1>Competition not covered</h1>" in covered
        assert "This competition isn’t in the sources this site reads." in covered
        api = client.get("/api/season/teams/x", headers=BROWSER)
        assert api.status_code == 404
        assert api.json() == {"detail": "We can’t find this club in the sources this site reads."}
        assert api.headers["x-robots-tag"] == "noindex"
        # Re-pinned in wave V2 (N-G06, V1-A2-09): a page path answers its 404 in HTML to every
        # client, so a cache in front never keeps the JSON for a browser.
        plain = client.get("/teams/x")
        assert plain.headers["content-type"].startswith("text/html")
        assert "We can’t find this club" in html.unescape(plain.text)
    with pytest.raises(ValueError):
        http.Missing("referee")
    for heading, sentence in site_nav.ENTITY_MISSING.values():
        assert scan_labels([heading, sentence]) == []


def test_the_archive_and_the_generic_404_are_unchanged(hosted):
    for path, heading in (("/nope", "That page isn’t here"),
                          ("/player", "The 2017/18 archive isn’t on this site"),
                          ("/teams/86-real-madrid/squad", "That page isn’t here")):
        reply = hosted.get(path, headers=BROWSER, follow_redirects=False)
        assert reply.status_code == 404, path
        assert f"<h1>{heading}</h1>" in html.unescape(reply.text), path
    # The 404 page loads the shell's sheets at their versioned addresses.
    assert "/static/tokens.css?v=" in hosted.get("/nope", headers=BROWSER).text


# ------------------------------------------------------------------ lifetimes (PL 3.6)


def test_every_state_has_its_lifetime_with_stale_if_error_and_none_is_private():
    for state, (cdn, browser) in http.LIFETIMES.items():
        found = http.lifetime(state)
        assert found == {"Cache-Control": browser,
                         "Vercel-CDN-Cache-Control": f"{cdn}, stale-if-error=86400"}, state
        assert "private" not in json.dumps(found)
    assert http.lifetime("today_live")["Vercel-CDN-Cache-Control"].startswith("s-maxage=20,")
    assert http.lifetime("match_finished") == {
        "Cache-Control": "max-age=300",
        "Vercel-CDN-Cache-Control": "s-maxage=86400, stale-while-revalidate=604800, "
                                    "stale-if-error=86400"}
    assert http.lifetime("degraded")["Vercel-CDN-Cache-Control"] == (
        "s-maxage=30, stale-if-error=86400"), "degraded: no stale-while-revalidate"
    assert http.lifetime("live_fragment")["Cache-Control"] == "no-cache"
    assert http.lifetime("missing") == {"Cache-Control": "max-age=60",
                                        "Vercel-CDN-Cache-Control":
                                            "s-maxage=300, stale-if-error=86400"}
    with pytest.raises(ValueError):
        http.lifetime("fresh")


def test_a_503_carries_no_lifetime_and_the_private_feed_none_on_the_cdn():
    assert http.lifetime("today", status=503) == {}
    assert http.headers("today", api=True, status=503) == {"X-Robots-Tag": "noindex"}
    failed = http.html("<p>x</p>", "competition", status=503)
    assert "cache-control" not in failed.headers
    assert "vercel-cdn-cache-control" not in failed.headers
    assert http.lifetime("today", private=True) == {"Cache-Control": "no-store"}
    assert http.lifetime("never") == {"Cache-Control": "no-store"}
    reply = http.json({"a": 1}, "player")
    assert reply.headers["x-robots-tag"] == "noindex"
    assert reply.headers["vercel-cdn-cache-control"].startswith("s-maxage=3600")
    # A redirect and the designed 404 are not kept either where the private feed is mounted.
    private = FastAPI()
    private.include_router(canon.router(private=True))
    with TestClient(private) as client:
        moved = get(client, "/teams?q=Kai")
        assert moved.status_code == 308 and moved.headers["location"] == (
            "/search?q=kai&type=club")
        assert moved.headers["cache-control"] == "no-store"
        assert "vercel-cdn-cache-control" not in moved.headers
    assert http.Missing("club", private=True).headers == {"Cache-Control": "no-store"}
    page = http.html("<p>x</p>", "team")
    assert "x-robots-tag" not in page.headers
    again = http.apply(page, "degraded")
    assert again.headers["vercel-cdn-cache-control"] == "s-maxage=30, stale-if-error=86400"


NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)


def test_the_state_follows_the_matches_and_the_clock():
    soon = _match(kickoff_utc=(NOW + timedelta(minutes=90)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    later = _match(kickoff_utc=(NOW + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    live = _match(status="IN_PLAY", result=Side(1, 0))
    paused = _match(status="PAUSED", result=Side(1, 0))
    assert http.day_state([later, live], NOW) == "today_live"
    assert http.day_state([later, paused], NOW) == "today_live"
    assert http.day_state([later, soon], NOW) == "today_soon"
    assert http.day_state([later], NOW) == "today"
    assert http.day_state([], NOW) == "today"
    assert http.match_state(live, NOW) == "match_live"
    assert http.match_state(soon, NOW) == "match_soon"
    assert http.match_state(later, NOW) == "match_scheduled"
    finished = _match(status="FINISHED", result=Side(2, 0),
                      kickoff_utc=(NOW - timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    assert http.match_state(finished, NOW) == "match_recent"
    assert http.match_state(finished, NOW + timedelta(hours=1)) == "match_finished"
    assert http.match_state(_match(status="POSTPONED"), NOW) == "match_scheduled"
    assert http.listing_state("team", [later, live]) == "team_live"
    assert http.listing_state("competition", [later]) == "competition"
    with pytest.raises(ValueError):
        http.listing_state("player", [])
    partial = SimpleNamespace(freshness=SimpleNamespace(partial=True))
    whole = SimpleNamespace(freshness=SimpleNamespace(partial=False))
    assert http.settled(partial, "team") == "degraded" and http.settled(whole, "team") == "team"


# ------------------------------------------------------------------ the warm run


def keyed_app() -> FastAPI:
    world = v4.sample_world()
    world.available = 1000
    football = FootballData("test-only", transport=world.transport(),
                            budget=Budget(per_minute=1000, reserve=0))
    app = create_centre("Stub", football=football)
    # Wikipedia and Wikidata answer nothing: the warm run reads football-data.org only.
    nothing = httpx.MockTransport(lambda request: httpx.Response(404))
    catalog: Catalog = app.state.catalog
    catalog.madrid_season = MadridSeason(transport=nothing)
    catalog.wikidata = Wikidata(transport=nothing)
    catalog.infoboxes = Infoboxes(transport=nothing)
    catalog.revisions = Revisions(transport=nothing)
    app.state.world = world
    return app


def test_the_warm_run_is_not_there_without_its_secret(monkeypatch):
    app = keyed_app()
    with TestClient(app) as client:
        monkeypatch.delenv(season_routes.WARM_SECRET, raising=False)
        for headers in ({}, {"authorization": f"Bearer {SECRET}"}):
            reply = client.get("/api/season/warm", headers=headers)
            assert reply.status_code == 404 and reply.json() == {"detail": "Not Found"}
            assert reply.headers["cache-control"] == "no-store"
        monkeypatch.setenv(season_routes.WARM_SECRET, SECRET)
        for headers in ({}, {"authorization": "Bearer wrong"}, {"authorization": SECRET},
                        {season_routes.WARM_HEADER: SECRET + "x"}):
            assert client.get("/api/season/warm", headers=headers).status_code == 404, headers
        assert app.state.world.calls == [], "a refused run makes no request"


def test_the_warm_run_with_its_secret_reads_within_its_cap_and_is_never_kept(monkeypatch):
    monkeypatch.setenv(season_routes.WARM_SECRET, SECRET)
    app = keyed_app()
    with TestClient(app) as client:
        reply = client.get("/api/season/warm", headers={"authorization": f"Bearer {SECRET}"})
        assert reply.status_code == 200
        assert reply.headers["cache-control"] == "no-store"
        assert "vercel-cdn-cache-control" not in reply.headers
        assert reply.headers["x-robots-tag"] == "noindex"
        body = reply.json()
        assert body["enabled"] is True
        assert 0 < body["requests"] <= warm.WARM_REQUESTS + warm.SEARCH_REQUESTS
        assert len(app.state.world.calls) == body["requests"]
        other = client.get("/api/season/warm", headers={season_routes.WARM_HEADER: SECRET})
        assert other.status_code == 200
    keyless = create_centre("Hosted")
    with TestClient(keyless) as client:
        reply = client.get("/api/season/warm", headers={season_routes.WARM_HEADER: SECRET})
        assert reply.json() == {"enabled": False, "requests": 0, "planned": 0, "read": 0,
                                "held": 0, "deferred": 0, "failed": 0, "steps": []}


# ------------------------------------------------------------------ the season context


def test_each_view_reads_the_catalogue_of_the_app_that_serves_it(monkeypatch):
    probe = APIRouter()

    @probe.get("/teams/{key}")
    def team(key: str, request: Request):
        found: Season = season(request)
        return {"catalog": id(found.catalog), "private": found.private,
                "teams": found.links.teams, "players": found.links.players}

    fake = SimpleNamespace(__name__="galactico.match_centre.season.views.team", router=probe)
    views = list(season_routes._VIEWS)
    views[season_routes.GROUPS.index("team")] = fake
    monkeypatch.setattr(season_routes, "_VIEWS", tuple(views))
    hosted, private = create_centre("Hosted"), create_centre("Local", ApiFootball("test-only"))
    for app, mounted in ((hosted, False), (private, True)):
        with TestClient(app) as client:
            reply = client.get("/teams/86-real-madrid").json()
            # Re-pinned in wave P3 (PLAN P3-A, ADR-0037): Player's pages are served.
            assert reply == {"catalog": id(app.state.catalog), "private": mounted,
                             "teams": True, "players": True}
            # The view answers its namespace, so its slashed address redirects to it now.
            moved = get(client, "/teams/86-real-madrid/")
            assert moved.status_code == 308
    with pytest.raises(RuntimeError, match="outside the season router"):
        season(SimpleNamespace(state=SimpleNamespace()))


def test_links_follow_what_the_app_serves(hosted):
    # Re-pinned in wave P1 (PLAN P1-B, ADR-0037): Competition's pages are served.
    # Re-pinned in wave P2 (PLAN P2-A, P2-B, ADR-0037): and Match's and Team's.
    # Re-pinned in wave P3 (PLAN P3-A, ADR-0037): and Player's.
    assert season_routes.links_of(hosted.app) == Links(matches=True, teams=True,
                                                       players=True, competitions=True)
    app = FastAPI()

    @app.get("/matches/{key}")
    def match(key: str):
        return key

    assert season_routes.links_of(app) == Links(matches=True)

    @app.get("/players/{key}")
    def player(key: str):
        return key

    assert season_routes.links_of(app) == Links(matches=True, players=True)


def test_both_apps_include_the_season_router_once(hosted, local):
    for client in (hosted, local):
        warm_routes = [route for route in _leaves(client.app.routes)
                       if route.path == season_routes.WARM_PATH]
        assert len(warm_routes) == 1
    assert isinstance(make_router(), APIRouter)


# ------------------------------------------------------------------ the stub hosted app


def test_the_stub_app_serves_the_hosted_app_on_invented_data_and_reaches_nothing():
    """Run in its own process: the stub replaces the free feeds' readers for the whole
    process, which must not leak into this one."""
    script = r'''
import importlib.util, json, re, sys
spec = importlib.util.spec_from_file_location("stub", "e2e/season_stub_app.py")
stub = importlib.util.module_from_spec(spec); spec.loader.exec_module(stub)
from fastapi.testclient import TestClient
from galactico.api.shell import visible_text
from galactico.domain.labels import scan_labels
out = {}
with TestClient(stub.app) as client:
    for path in ("/__stub/health", "/__gallery", "/__skeleton/", "/", "/lineup",
                 "/match-centre/leagues", "/api/match-centre/summary", "/about"):
        out[path] = client.get(path).status_code
    gallery = client.get("/__gallery").text
    out["guard"] = scan_labels(visible_text(gallery))
    out["img"] = "<img" in gallery or "crests." in gallery
    out["rows"] = gallery.count('class="ui-match-row"')
    out["attribution"] = "Football data provided by the Football-Data.org API" in gallery
    out["world"] = len(stub.WORLD.calls)
    # An entity namespace is not given a skeleton: an address under an entity's page is the
    # generic 404 the hosted app ships (re-pinned in wave P2, PLAN P2-B, ADR-0037: the Team
    # view answers /teams/{key} itself, Real Madrid's page on the invented season).
    club = client.get("/teams/86-real-madrid/squad", headers={"accept": "text/html"})
    out["club"] = [club.status_code, "That page isn’t here</h1>" in club.text]
    madrid = client.get("/teams/86-real-madrid", headers={"accept": "text/html"})
    out["madrid"] = [madrid.status_code, "<h1>Real Madrid</h1>" in madrid.text]
    # No skeleton at a page's own address (wave P4, ADR-0037). Re-pinned in wave L3 (PLAN
    # L3-A, ADR-0038): the builder's view answers its address, so the stub's Lineup opens it.
    out["builder"] = client.get("/lineup/builder", headers={"accept": "text/html"}).status_code
    out["lineup"] = re.findall(r'<a href="([^"]+)" data-nav="lineup"', client.get("/").text)
print(json.dumps(out))
'''
    env = {**os.environ, "PYTHONPATH": str(ROOT), "GALACTICO_STUB_MODE": "keyed"}
    env.pop("PYTEST_CURRENT_TEST", None)
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    found = json.loads(done.stdout.strip().splitlines()[-1])
    for path in ("/__stub/health", "/__gallery", "/__skeleton/", "/", "/lineup",
                 "/match-centre/leagues", "/api/match-centre/summary", "/about"):
        assert found[path] == 200, path
    assert found["guard"] == [] and found["img"] is False
    assert found["rows"] >= 9 and found["attribution"] is True
    assert found["world"] > 0, "football-data.org's invented world answered the catalogue"
    assert found["club"] == [404, True] and found["madrid"] == [200, True]
    assert found["builder"] == 200 and found["lineup"] == ["/lineup/builder"]
    stub = (ROOT / "e2e" / "season_stub_app.py").read_text(encoding="utf-8")
    assert "handle_async_request = _refused" in stub, "the stub refuses the network"
    include = json.loads((ROOT / "vercel.json").read_text())["builds"][0]["config"][
        "includeFiles"]
    assert "e2e" not in include and "tests/" not in include


def test_dates_in_this_module_are_the_sample_worlds():
    # The stub's clock and this module's are the sample world's today (season_v4).
    assert NOW.date() == date(2026, 11, 27)


def test_each_view_module_names_its_wave_and_routes_nothing_yet():
    import importlib

    from galactico.match_centre.season.views import GROUPS

    waves = {"matches": "P1-A", "competitions": "P1-B", "match": "P2-A", "team": "P2-B",
             "player": "P3-A", "search": "P3-A", "following": "P3-B"}
    # Re-pinned in wave P1 (PLAN P1-A, P1-B, ADR-0037): a view its wave has built routes.
    # Re-pinned in wave P2 (PLAN P2-A, P2-B, ADR-0037): Match and Team.
    # Re-pinned in wave P3 (PLAN P3-A, P3-B, ADR-0037): Player, Search and Following.
    built = {"matches", "competitions", "match", "team", "player", "search", "following"}
    assert tuple(waves) == GROUPS
    for group, wave in waves.items():
        module = importlib.import_module(f"galactico.match_centre.season.views.{group}")
        assert isinstance(module.router, APIRouter), group
        assert (module.router.routes != []) == (group in built), group
        assert f"wave {wave}" in (module.__doc__ or ""), group


# ------------------------------------------------------------------ N-G09 and N-G10


@pytest.mark.parametrize("path", [
    "/api/season/teams/86",                      # a 308 to the key's own spelling
    "/api/season/matches?day=not-a-day",         # a refusal
    "/api/season/no-such-reply",                 # no route
    "/api/season/",                              # no route, under the prefix itself
])
@pytest.mark.parametrize("app", ["hosted", "local"])
def test_every_season_api_reply_says_noindex_whatever_its_status(path, app, request):
    """N-G09 (V1-A2-12): a crawler never indexes a reply under ``/api/season/``, a redirect
    or a 404 included."""
    client = request.getfixturevalue(app)
    reply = get(client, path)
    assert reply.headers.get("x-robots-tag") == "noindex", (path, reply.status_code)


def test_a_page_is_not_marked_noindex_by_the_api_rule(hosted):
    assert "x-robots-tag" not in get(hosted, "/no-such-page", headers=BROWSER).headers


def test_the_hosted_app_serves_robots_and_no_schema_pages(hosted):
    """N-G10 (V1-A2-16, V1-A2-19): ``/robots.txt`` keeps crawlers off the JSON and the
    builder's many addresses; the framework's schema pages are not served."""
    robots = get(hosted, "/robots.txt")
    assert robots.status_code == 200 and robots.headers["content-type"].startswith("text/plain")
    lines = robots.text.splitlines()
    assert "User-agent: *" in lines and "Disallow: /api/" in lines
    assert "Disallow: /lineup/builder?" in lines
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert get(hosted, path).status_code == 404, path


@pytest.mark.parametrize("path", ["/teams/x", "/players/x", "/matches/x", "/competitions/x"])
def test_a_page_path_answers_its_404_in_html_to_every_client(hosted, path, offline_feeds):
    """N-G06 (V1-A2-09): only ``/api/`` answers JSON; a season page's 404 is the page."""
    for headers in ({}, {"accept": "application/json"}, BROWSER):
        reply = get(hosted, path, headers=headers)
        assert reply.status_code == 404 and reply.headers["content-type"].startswith(
            "text/html"), (path, headers)


def test_a_negotiated_404_says_it_varies_by_accept(hosted):
    """The generic address keeps its JSON for a client that does not ask for HTML; both
    replies say ``Vary: Accept`` so a cache keeps them apart."""
    plain = get(hosted, "/no-such-page")
    page = get(hosted, "/no-such-page", headers=BROWSER)
    assert plain.headers["content-type"].startswith("application/json")
    assert page.headers["content-type"].startswith("text/html")
    for reply in (plain, page):
        assert "accept" in reply.headers.get("vary", "").lower()
