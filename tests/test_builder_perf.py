"""The lineup builder's cost (PLAN L2-A, REC 10.14; PLAN 1.6's CPU risk on Vercel Hobby).

``/pick`` with the four formations compared, on a 30-player invented squad, in under 1.5 s cold
(every fact worked out, every shape solved, its alternatives and every pick's sentence) and
under 300 ms warm (the kept reply of the same canonical query). The hosted function has no
OR-Tools: the solver is pure Python, so this is the gate that keeps a cold pick within a
function's time.

Every player is invented (``test_builder_facts.Season``).
"""

from __future__ import annotations

import time
from datetime import date

from fastapi.testclient import TestClient
from test_builder_api import app_for, offline, world
from test_builder_facts import ARCO, BRISA, CUMBRE, DUNA, EUROPE, FARO, SQUAD, Season, man

from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder.facts import fixture_of

EXTRA = tuple(man(30 + n, f"Extra Jugador{chr(65 + n)}", 30 + n,
                  ("DF", "MF", "FW")[n % 3],
                  (("Centre-back",), ("Central midfielder", "Winger"), ("Forward",))[n % 3],
                  f"200{n % 8}-0{1 + n % 9}-1{n % 9}") for n in range(12))
"""Twelve more invented players: 30 in all."""


def big_season():
    season = Season(SQUAD + EXTRA)
    everyone = {m.key for m in season.squad}
    opponents = (ARCO, BRISA, CUMBRE, FARO)
    for n in range(14):
        appeared = {m.key for i, m in enumerate(season.squad) if (i + n) % 3 != 0} & everyone
        season.play(date(2026, 8, 22 + (n % 8)).replace(month=8 + n // 4), opponents[n % 4],
                    competition="champions-league" if n % 5 == 4 else "la-liga",
                    home=n % 2 == 0, result=(1, 0),
                    scorers=(season.squad[13 + n % 4].key,), appeared=appeared)
    fixture = season.fixture(date(2026, 11, 28), DUNA)
    season.play(date(2026, 11, 20), EUROPE, competition="champions-league", result=(0, 0))
    return season, fixture


def reads_of(season: Season) -> builder.Reads:
    inputs = season.inputs()
    league = [m for m in season.matches if m.competition == "la-liga"] + season.others
    europe = [m for m in season.matches if m.competition == "champions-league"]
    return builder.Reads(today=date(2026, 11, 27), fd_on=True, madrid=inputs.madrid,
                         league=league, europe=europe, schedule=list(season.matches),
                         named=inputs.named, scorers={})


def test_a_cold_pick_of_four_formations_on_thirty_players_is_under_one_and_a_half_seconds():
    season, fixture = big_season()
    assert len(season.squad) == 30
    query = builder.parse_query({"preset": "recent"}, today=date(2026, 11, 27))
    started = time.perf_counter()
    reply = builder.compose(reads_of(season), query, fixture_of(fixture))
    took = time.perf_counter() - started
    assert len(reply["formation"]["comparison"]) == 4 and len(reply["xi"]) == 11
    assert took < 1.5, took
    # With locks and unavailable players the shape is solved again without them, for "what
    # moved": still within the gate.
    query = builder.parse_query({"out": "9,7", "lock": "ST.19"}, today=date(2026, 11, 27))
    started = time.perf_counter()
    builder.compose(reads_of(season), query, fixture_of(fixture))
    assert time.perf_counter() - started < 1.5


def test_a_warm_pick_is_under_three_hundred_milliseconds():
    import pytest

    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        with TestClient(app_for(world())) as client:
            path = builder.PREFIX + "/pick?preset=goals"
            assert client.get(path).status_code == 200
            started = time.perf_counter()
            for _ in range(3):
                assert client.get(path).status_code == 200
            took = (time.perf_counter() - started) / 3
            assert took < 0.3, took
