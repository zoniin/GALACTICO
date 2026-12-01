"""The season key grammar: slugs, entity and match keys, legacy keys and club plates.

A key is a URL, so each test targets a way a URL could mislead or break: two spellings of one
name giving two keys, a letter lost in folding, a key the grammar should refuse accepted (an
upper-case letter, an accent, a path separator), a match key that does not parse back to its
id, or a legacy OpenFootball id read as something else.

This file also holds B5's guard on the keys of what the season pages serve: until the season
routes exist (P0), that is every model object's JSON (``test_season_model.py`` builds one of
each); P0-A extends it to every ``/api/season/*`` reply.
"""

from __future__ import annotations

from datetime import date

import pytest

from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.season import keys
from galactico.match_centre.season.keys import (
    KEY,
    MADRID_FD_ID,
    MADRID_KEY,
    Key,
    entity_key,
    fold,
    legacy,
    match_key,
    parse,
    plate,
    slugify,
)


@pytest.mark.parametrize(("name", "slug"), [
    ("Vinícius Júnior", "vinicius-junior"),
    ("Real Madrid CF", "real-madrid-cf"),
    ("Deportivo Alavés", "deportivo-alaves"),
    ("Atlético de Madrid", "atletico-de-madrid"),
    ("Brasileirão Série A", "brasileirao-serie-a"),
    ("Supercopa de España", "supercopa-de-espana"),
    ("1. FC Köln", "1-fc-koln"),
    ("Martin Ødegaard", "martin-odegaard"),
    ("Łukasz Ćwik", "lukasz-cwik"),
    ("Straße", "strasse"),
    ("Kemal Ölçü", "kemal-olcu"),
    ("St. Pauli", "st-pauli"),
    ("  A--B  ", "a-b"),
    ("N'Golo  O’Kanté", "n-golo-o-kante"),
    ("Real Madrid v Norte 2026-11-28", "real-madrid-v-norte-2026-11-28"),
])
def test_slugs_fold_accents_case_and_separators(name, slug):
    assert slugify(name) == slug
    assert KEY.fullmatch(slug)


def test_a_name_with_nothing_to_keep_has_no_slug():
    assert slugify("Борисов") == ""
    assert slugify("—") == ""
    with pytest.raises(ValueError):
        entity_key(None, "Борисов")
    with pytest.raises(ValueError):
        entity_key(86, "")


def test_fold_sets_accents_and_case_aside_and_keeps_the_words():
    assert fold("Vinícius  Júnior") == "vinicius junior"
    assert fold("ÁLVARO") == fold("alvaro")
    assert fold("Ødegaard") == "odegaard"


@pytest.mark.parametrize(("key", "fd_id", "slug"), [
    ("86-real-madrid", 86, "real-madrid"),
    ("real-madrid", None, "real-madrid"),
    ("564762-real-madrid-v-norte-2026-11-28", 564762, "real-madrid-v-norte-2026-11-28"),
    ("70017-kai-delantero", 70017, "kai-delantero"),
    ("1860-munchen", 1860, "munchen"),
    ("86", None, "86"),
    ("12345678901-x", None, "12345678901-x"),
])
def test_the_grammar_reads_an_id_and_a_slug(key, fd_id, slug):
    assert parse(key) == Key(fd_id=fd_id, slug=slug, whole=key)


@pytest.mark.parametrize("key", [
    "", "Real-Madrid", "real_madrid", "real--madrid", "-real", "real-", "86-", "86--x",
    "vinícius-junior", "real madrid", "86-real madrid", "../etc", "a/b", "a.b",
    "es.1-2026-0123456789abcdef", "real-madrid/", " real-madrid",
])
def test_the_grammar_refuses_what_is_not_a_key(key):
    assert KEY.fullmatch(key) is None
    assert parse(key) is None


def test_parse_refuses_what_is_not_text():
    assert parse(86) is None
    assert parse(None) is None


def test_the_madrid_key_is_the_one_the_rule_writes():
    assert entity_key(MADRID_FD_ID, "Real Madrid") == MADRID_KEY == "86-real-madrid"
    assert entity_key(None, "Real Madrid") == "real-madrid"


@pytest.mark.parametrize("bad", [True, -1, 10**10, 1.5, "86"])
def test_an_id_outside_the_grammar_writes_no_key(bad):
    with pytest.raises(ValueError):
        entity_key(bad, "Real Madrid")


def test_a_match_key_names_both_clubs_and_the_day_and_parses_back():
    key = match_key(564762, "Real Madrid", "Alavés", date(2026, 11, 28))
    assert key == "564762-real-madrid-v-alaves-2026-11-28"
    assert parse(key) == Key(564762, "real-madrid-v-alaves-2026-11-28", key)
    assert match_key(564762, "Real Madrid", "Alavés", "2026-11-28") == key
    cup = match_key(None, "Atlético Prueba", "Real Madrid", date(2027, 1, 15))
    assert cup == "atletico-prueba-v-real-madrid-2027-01-15"
    assert parse(cup).fd_id is None
    with pytest.raises(ValueError):
        match_key(1, "Real Madrid", "Norte", "28 November 2026")


def test_a_slug_that_begins_with_digits_keeps_its_whole_reading():
    """Without an id from football-data.org, ``1860-munchen`` is a slug; ``whole`` keeps it."""
    read = parse("1860-munchen")
    assert (read.fd_id, read.slug, read.whole) == (1860, "munchen", "1860-munchen")


def test_legacy_keys_are_read_by_openfootballs_rule():
    assert legacy("es.1-2026-0123456789abcdef") == ("es.1", 2026)
    assert legacy("ucl-2026-fedcba9876543210") == ("ucl", 2026)
    assert legacy("es.1-2026-0123456789ABCDEF") is None
    assert legacy("xx.1-2026-0123456789abcdef") is None
    assert legacy("86-real-madrid") is None
    assert legacy(None) is None
    assert parse("es.1-2026-0123456789abcdef") is None


@pytest.mark.parametrize(("short", "tla", "expected"), [
    ("Real Madrid", "RMA", "RMA"),
    ("Real Madrid", " rma ", "RMA"),
    ("Real Madrid", None, "RM"),
    ("Real Madrid", "", "RM"),
    ("Norte CF", None, "NOR"),
    ("Ribera Alta", None, "RA"),
    ("FC Test City", None, "TC"),
    ("Atlético Prueba de la Sierra", None, "APD"),
    ("Ölçü", None, "OLC"),
])
def test_a_plate_is_the_sources_tla_else_the_declared_initials(short, tla, expected):
    assert plate(short, tla) == expected


def test_a_plate_alias_is_the_only_departure_from_the_rule(monkeypatch):
    assert keys.PLATE_ALIASES == {}
    monkeypatch.setitem(keys.PLATE_ALIASES, "Ribera Alta", "RIA")
    assert plate("Ribera Alta") == "RIA"
    assert plate("Ribera Alta", "RAL") == "RAL"
    with pytest.raises(ValueError):
        plate("FC")


def test_model_keys_pass_the_reply_key_guard():
    """B5, until the season routes exist: every model object's JSON (the full and the sparse
    sample of each class) carries no key ``banned_key_paths`` refuses with
    ``BANNED_KEY_PARTS``."""
    from test_season_model import SAMPLES

    from galactico.match_centre.season.model import to_json

    for samples in SAMPLES.values():
        for cls, obj in samples.items():
            assert banned_key_paths(to_json(obj), parts=BANNED_KEY_PARTS) == [], cls.__name__


# ------------------------------------------------------------------ every /api/season/* reply

SEASON_SECRET = "a-long-random-test-secret"
SEASON_REPLIES: dict[str, tuple[str, dict[str, str]]] = {
    "/api/season/warm": ("/api/season/warm", {"authorization": f"Bearer {SEASON_SECRET}"}),
    # The Matches page's JSON, Following panel and in-play fragment (PLAN P1-A).
    "/api/season/day": ("/api/season/day?day=2026-11-27", {}),
    "/api/season/day/panel": ("/api/season/day/panel?day=2026-11-27&teams=86,90003", {}),
    "/api/season/day/live": ("/api/season/day/live?day=2026-11-27", {}),
    # Leagues and Competition (PLAN P1-B, ADR-0037).
    "/api/season/competitions": ("/api/season/competitions", {}),
    # Match (PLAN P2-A, ADR-0037): the invented world's Real Madrid v A FC, which the keyless
    # app with nothing held answers with the designed 404 (``ENTITY_REPLIES``).
    "/api/season/matches/{key}": (
        "/api/season/matches/100001-real-madrid-v-a-fc-2026-08-22?tab=h2h", {}),
    "/api/season/matches/{key}/panel": (
        "/api/season/matches/100001-real-madrid-v-a-fc-2026-08-22/panel?tab=table", {}),
    "/api/season/matches/{key}/live": (
        "/api/season/matches/100001-real-madrid-v-a-fc-2026-08-22/live?part=head&seen=1-0", {}),
    "/api/season/competitions/{slug}": ("/api/season/competitions/la-liga?tab=goals", {}),
    "/api/season/competitions/{slug}/panel": (
        "/api/season/competitions/la-liga/panel?tab=matches", {}),
    # Team and the Real Madrid page (PLAN P2-B, ADR-0037).
    "/api/season/teams/{key}": ("/api/season/teams/86-real-madrid?tab=squad", {}),
    "/api/season/teams/{key}/panel": ("/api/season/teams/86-real-madrid/panel?tab=season", {}),
    # Player and Search (PLAN P3-A, ADR-0037): the keyless app with nothing held (Wikipedia
    # answers nothing) lists no such player and answers the designed 404 (``ENTITY_REPLIES``).
    "/api/season/players/{key}": ("/api/season/players/70017-kai-delantero?tab=matches", {}),
    "/api/season/players/{key}/panel": (
        "/api/season/players/70017-kai-delantero/panel?tab=goals", {}),
    "/api/season/search/panel": ("/api/season/search/panel?q=ka", {}),
    # Following's panel (PLAN P3-B, ADR-0037): a reader's own list, an HTML fragment.
    "/api/season/following/panel": (
        "/api/season/following/panel?teams=86,90001&players=70017", {}),
    # The lineup builder's API (PLAN L2-A, ADR-0038): the menus and the opponent card answer
    # from the schedules; a pick and an edited lineup need Wikipedia's squad list, which this
    # test's Wikipedia does not give, so they answer the designed 503 (``UNAVAILABLE``).
    "/api/season/lineup/builder/options": ("/api/season/lineup/builder/options", {}),
    "/api/season/lineup/builder/pick": ("/api/season/lineup/builder/pick?preset=goals", {}),
    "/api/season/lineup/builder/check": (
        "/api/season/lineup/builder/check?xi=1-2-3-4-5-6-8-10-7-9-11", {}),
    "/api/season/lineup/builder/opponent": ("/api/season/lineup/builder/opponent", {}),
    # Its further routes (PLAN L3-B): one position's list, the ties and the fact table read
    # Wikipedia's squad list too, so they answer the designed 503 here (``UNAVAILABLE``); the
    # replay is not served until root step L4 (B12).
    "/api/season/lineup/builder/list": ("/api/season/lineup/builder/list?slot=GK", {}),
    "/api/season/lineup/builder/ties": ("/api/season/lineup/builder/ties", {}),
    "/api/season/lineup/builder/facts": ("/api/season/lineup/builder/facts", {}),
    # The replay (root step L4, B12): served once E-14 has run; it picks from Wikipedia's
    # squad list too, so it answers the designed 503 here (``UNAVAILABLE``).
    "/api/season/lineup/builder/replay": ("/api/season/lineup/builder/replay?match=100001", {}),
    # The builder's page fragment (PLAN L3-A, ADR-0038): its <main> for the same address, an
    # HTML fragment; it picks from Wikipedia's squad list, so here it answers the designed 503
    # (``UNAVAILABLE``).
    "/api/season/lineup/builder/panel": ("/api/season/lineup/builder/panel?preset=goals", {}),
}
"""Each ``/api/season/*`` GET route -> (an address of it, the headers it needs). A wave that
adds a season API adds its route here, or the test below fails and says which."""
ENTITY_REPLIES = frozenset({"/api/season/matches/{key}", "/api/season/matches/{key}/panel",
                            "/api/season/matches/{key}/live", "/api/season/players/{key}",
                            "/api/season/players/{key}/panel"})
"""An entity's routes: the keyless app with nothing held (an empty season) lists no such
entity, and answers its designed 404 (``{"detail": ...}``, ``noindex``), whose keys are
guarded too (re-pinned in wave P2, PLAN P2-A, ADR-0037)."""
UNAVAILABLE = frozenset({"/api/season/lineup/builder/pick", "/api/season/lineup/builder/check",
                         "/api/season/lineup/builder/list", "/api/season/lineup/builder/ties",
                         "/api/season/lineup/builder/facts", "/api/season/lineup/builder/panel",
                         "/api/season/lineup/builder/replay"})
"""The builder's routes that pick from Wikipedia's squad list: with Wikipedia answering
nothing they answer the designed 503 (``{"detail": ..., "state": "unavailable"}``, never kept,
``noindex``), whose keys are guarded too (re-pinned in wave L2, PLAN L2-A; the further routes
in wave L3, PLAN L3-A and L3-B; the replay at root step L4)."""


def test_every_season_api_reply_passes_the_reply_key_guard(monkeypatch):
    """B5 (PLAN P0-A): every ``/api/season/*`` route the apps register answers JSON whose keys
    ``banned_key_paths`` with ``BANNED_KEY_PARTS`` accepts, on a keyed app (football-data.org's
    invented world) and a keyless one. A route with no sample fails the test."""
    import httpx
    import season_v4 as v4
    from fastapi.testclient import TestClient

    from galactico.match_centre.public import create_centre
    from galactico.match_centre.season.budget import Budget
    from galactico.match_centre.season.football_data import FootballData
    from galactico.match_centre.season.infobox import Infoboxes
    from galactico.match_centre.season.revisions import Revisions
    from galactico.match_centre.season.wiki_season import MadridSeason
    from galactico.match_centre.season.wikidata import Wikidata

    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    monkeypatch.setenv("SEASON_WARM_SECRET", SEASON_SECRET)
    # The keyless app reads the free feeds for its season pages (wave P1): none of their
    # rows here (an empty season).
    from galactico.match_centre.feed import Snapshot
    from galactico.match_centre.openfootball import OpenFootball
    from galactico.match_centre.openligadb import OpenLigaDB

    async def nothing_held(self, *args):
        return Snapshot([], "2026-11-27T18:00:00+00:00")

    monkeypatch.setattr(OpenFootball, "season", nothing_held)
    monkeypatch.setattr(OpenLigaDB, "season", nothing_held)
    world = v4.sample_world()
    world.available = 1000
    nothing = httpx.MockTransport(lambda request: httpx.Response(404))
    keyed = create_centre("Stub", football=FootballData(
        "test-only", transport=world.transport(), budget=Budget(per_minute=1000, reserve=0)))
    for app in (keyed, create_centre("Hosted")):
        catalog = app.state.catalog
        catalog.madrid_season = MadridSeason(transport=nothing)
        catalog.wikidata = Wikidata(transport=nothing)
        catalog.infoboxes = Infoboxes(transport=nothing)
        catalog.revisions = Revisions(transport=nothing)

        def leaves(routes):
            for route in routes:
                inner = getattr(route, "original_router", None)
                if inner is not None:
                    yield from leaves(inner.routes)
                elif getattr(route, "path", "").startswith("/api/season/"):
                    yield route

        found = sorted({route.path for route in leaves(app.routes)
                        if "GET" in getattr(route, "methods", ())})
        assert found, "the season router is included"
        missing = [path for path in found if path not in SEASON_REPLIES]
        assert missing == [], f"add a sample address for {missing} to SEASON_REPLIES"
        with TestClient(app) as client:
            for path in found:
                address, headers = SEASON_REPLIES[path]
                reply = client.get(address, headers=headers)
                keyless = app is not keyed
                # Re-pinned in V2 (V1-R-20): a football-data.org key with the source off
                # can't be read right now (the designed 503), never "not found".
                assert reply.status_code == (503 if keyless and path in ENTITY_REPLIES
                                             else 503 if path in UNAVAILABLE
                                             else 200), (path, reply.status_code)
                assert reply.headers["x-robots-tag"] == "noindex", path
                if reply.headers["content-type"].startswith("application/json"):
                    assert banned_key_paths(reply.json(), parts=BANNED_KEY_PARTS) == [], path
