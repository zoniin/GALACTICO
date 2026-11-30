"""No rating, hidden or shown (PLAN 6, REC 7: ``test_builder_no_scalar.py``; R1a, LB-2, LB-3).

R1a lets the builder pick an XI from criteria the reader orders, and nothing more. These tests
target the ways a rating could come back in:

- a float anywhere in a builder reply (a weight, a share, a normalised value);
- a per-player number that is not a fact's value or what it is out of, a shirt number or a
  level: a total, an index, a sum of two criteria;
- a level that is not the player's place on his position's list as the reader's criteria order
  it: worked out here again, from REC 3.1's words (compare on the first criterion, then the
  next where level; a missing value after every known one; a floor first; dense levels), from
  the facts the reply shows, without the solver's code;
- a fact shown for a player that is not the facts layer's value for him (LB-2).

Every club, player and count is invented (``season_v4``, ``season_wiki``).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_builder_api import app_for, offline, world

from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import facts as f
from galactico.match_centre.builder import routes as builder

PICKS = ("/pick", "/pick?formation=4-4-2", "/pick?formation=3-5-2&preset=goals",
         "/pick?preset=recent", "/pick?preset=competition&formation=4-2-3-1",
         "/pick?preset=band", "/pick?lists=MF:pos,last@3~2,goals;ST:pos,goals_last@10,apps",
         "/pick?lists=GK:pos,age-;CB:pos,rest,apps;W:pos,venue_apps,yellow",
         "/pick?out=9,7", "/pick?lock=RCM.8&formation=4-3-3", "/pick?allow=line&out=2,3,12",
         "/pick?opponent=90011-test-roma", "/pick?rule=most.last")
PER_PLAYER = frozenset({"number", "level", "value", "out_of", "unresolved", "floor", "window",
                        "out", "values", "parts", "x", "y"})
"""The numeric keys a per-player object may hold: a shirt number, a level, a fact's value,
what it is out of and the matches it could not settle (and an age's years and days,
``parts``); a token's window and floor (the reader's settings); the slot's drawn coordinates
(the board's, the same for any player)."""


@pytest.fixture(scope="module")
def client():
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        with TestClient(app_for(world())) as found:
            # La Liga's squads read first (the warm run reads them, PLAN 3.4), so every reply
            # below joins Real Madrid's squad to football-data.org's the same way.
            found.portal.call(found.app.state.catalog.teams, "la-liga")
            yield found


@pytest.fixture(scope="module")
def replies(client):
    found = {}
    for path in PICKS + ("/check?xi=1-2-3-4-5-6-8-10-7-9-11", "/options", "/opponent"):
        reply = client.get(builder.PREFIX + path)     # a 308 to the canonical form, followed
        assert reply.status_code == 200, (path, reply.status_code, reply.text)
        found[path] = reply.json()
    return found


def walk(node, path=""):
    if isinstance(node, dict):
        for key, item in node.items():
            yield from walk(item, f"{path}.{key}")
    elif isinstance(node, list):
        for item in node:
            yield from walk(item, f"{path}[]")
    else:
        yield path, node


def test_no_builder_reply_holds_a_float(replies):
    for path, reply in replies.items():
        floats = [where for where, item in walk(reply) if isinstance(item, float)]
        assert floats == [], (path, floats)


def per_player(reply: dict):
    """Every object in a pick that is about one player."""
    if "xi" not in reply:
        return
    for entry in reply["xi"]:
        yield entry
        yield entry["player"]
        why = entry["why"]
        yield from why["facts"]
        yield from why["next"]
        yield from (n["player"] for n in why["next"])
        if why["versus"]:
            yield why["versus"]
            yield why["versus"]["player"]
    yield from reply.get("bench", [])
    for item in reply.get("formation", {}).get("comparison", []):
        yield from item["xi"]
    for alt in reply.get("ties", {}).get("alternatives", []):
        yield from alt["xi"]
    yield from reply.get("unavailable", {}).get("by_reader", [])


def test_every_per_player_number_is_a_fact_a_shirt_number_or_a_level(replies):
    for path, reply in replies.items():
        for item in per_player(reply):
            for key, value in item.items():
                numeric = isinstance(value, int) and not isinstance(value, bool)
                listed = isinstance(value, list) and any(
                    isinstance(v, int) and not isinstance(v, bool) for v in value)
                if numeric or listed:
                    assert key in PER_PLAYER, (path, key, item)


def test_the_elevens_sums_are_one_criterion_each_over_the_eleven(replies):
    reply = replies["/pick?lists=MF:pos,last@3~2,goals;ST:pos,goals_last@10,apps"]
    for item in reply["formation"]["comparison"]:
        for key, found in item["sums"].items():
            assert key.partition("@")[0] in builder.SUMMED, key
            assert set(found) == {"value", "known", "of", "label"}
            assert found["of"] == 11


# ------------------------------------------------------------------ levels, worked out again


def rank_key(token: c.Token, values: dict, position: str) -> tuple[int, int]:
    """REC 3.1, from its words: listed position A, B, C, D in that order; a missing value
    after every known one, whatever the direction; a floor is yes or no, those who meet it
    first; a yes-or-no fact, yes first; more first, or fewer first."""
    if token.id == "pos":
        return (0, "ABCD".index(position))
    value = values.get(token.key)
    if value is None:
        return (1, 0)
    if token.floor is not None:
        return (0, 0 if value >= token.floor else 1)
    if token.direction == "yes":
        return (0, 0 if value else 1)
    return (0, -int(value)) if token.direction == "more" else (0, int(value))


def dense(keys: dict[str, tuple]) -> dict[str, int]:
    distinct = sorted(set(keys.values()))
    return {player: distinct.index(key) + 1 for player, key in keys.items()}


@pytest.mark.parametrize("path", PICKS)
def test_each_level_is_the_players_place_on_his_positions_list(client, replies, path):
    reply = replies[path]
    query = builder.parse_query(dict(_pairs(path)), today=client.app.state.catalog.today())
    reads = client.portal.call(builder.read, client.app.state.catalog)
    fixture = builder.resolve(query, reads)
    inputs = f.Inputs(madrid=reads.madrid, schedule=tuple(reads.schedule),
                      league=tuple(reads.league), named=reads.named, scorers=reads.scorers,
                      past=reads.past, fd_on=reads.fd_on, revisions=reads.madrid.grid is not None)
    asof = f.AsOf(inputs, fixture)
    out = {p.id for p in asof.players if p.number in query.out}
    # A player's id is football-data.org's once its squad is held, Wikipedia's before: the
    # reply and this read may differ there, so players are matched by shirt number.
    by_number = {p.number: p.id for p in asof.players}
    for entry in reply["xi"]:
        pid = by_number[entry["player"]["number"]]
        tokens = query.criteria.lists[entry["family"]]
        keys = {}
        for player in asof.players:
            if player.id in out:
                continue
            position = c.position_class(player.positions, player.group, entry["slot"],
                                        query.allow)
            if position is None:
                continue
            values = {t.key: asof.fact(player.id, t.key).value for t in tokens if t.id != "pos"}
            keys[player.id] = tuple(rank_key(t, values, position) for t in tokens)
        levels = dense(keys)
        assert entry["level"] == levels[pid], (path, entry["slot"])
        assert entry["position_class"] == c.position_class(
            asof.by_id[pid].positions, asof.by_id[pid].group, entry["slot"], query.allow)
        # LB-2: each reason is the facts layer's value for him.
        for row in entry["why"]["facts"]:
            if row["criterion"] == "pos":
                assert row["value"] == entry["position_class"]
                continue
            fact = asof.fact(pid, row["key"])
            assert (row["value"], row["out_of"], row["unresolved"]) == (
                fact.value, fact.out_of, fact.unresolved), (path, row)
            assert row["source"] == fact.source and row["as_of"] == fact.as_of


def _pairs(path: str) -> list[tuple[str, str]]:
    from urllib.parse import parse_qsl, urlsplit

    return parse_qsl(urlsplit(path).query)


def test_the_bench_keeps_the_squad_lists_order(replies):
    """The squad list's order (by position, then shirt number) is never re-ordered by a
    pick: the bench is the squad list less the eleven (REC 7)."""
    reply = replies["/pick"]
    squad = [b["number"] for b in reply["bench"]]
    groups = [b["group"] for b in reply["bench"]]
    order = {"GK": 0, "DF": 1, "MF": 2, "FW": 3}
    assert groups == sorted(groups, key=order.get)
    for group in order:
        numbers = [n for n, g in zip(squad, groups, strict=True) if g == group]
        assert numbers == sorted(numbers)
