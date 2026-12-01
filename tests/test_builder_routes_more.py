"""The lineup builder's further routes (PLAN L3-B; REC 9.3, 3.4, 8.7, 8.10; B12, R1a).

``/list`` (one position's whole list), ``/ties`` (who is in every XI that ties with the pick,
and who in some of them only), ``/facts`` (the fact table) and ``/replay`` (off until root step
L4). Each test targets one way these could mislead a reader or break a rule:

- a list whose levels are not the reader's criteria applied as REC 3.1 says, whose players
  within a level are ordered by anything but the declared tie key, or whose "deciding fact"
  is not the first criterion on which a level and the one before it differ;
- "in every XI that ties" or "in some of them" that is not what every tied XI holds: checked
  against the independent brute-force oracle (``tests/builder_oracle.py``) on small instances,
  and on the full invented squad against what the declarations themselves do (a player is in
  every tied XI exactly when marking him unavailable costs the pick a place on a list; in some
  exactly when locking him somewhere costs nothing);
- a fact table in any order but the squad list's, a value that is not the facts layer's, or a
  value a match on the fixture's day or after it changed (R9's poisoning test);
- the replay served before E-14 has run (B12), or, once on, a pick from facts after the match;
- a sentence the copy guard refuses, a number in a sentence that is not in the reply (R8), a
  key the key guard refuses, a float, or a per-player number that is not a fact, a shirt
  number or a level (R1a);
- a link in two spellings (a missing 308), a refusal that echoes the link, a cold read where a
  warm one is due.

Every club, player and count is invented (``season_v4``, ``season_wiki``, the facts tests'
season); nothing leaves the process.
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import parse_qsl, urlsplit

import builder_oracle as oracle
import pytest
from fastapi.testclient import TestClient
from test_builder_api import Wiki, app_for, offline, world
from test_builder_no_scalar import PER_PLAYER, dense, rank_key, walk

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.builder import assign as a
from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import facts as f
from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder import sentences as say

B = builder.PREFIX
LISTS = ("/list?slot=RCM", "/list?formation=4-4-2&slot=LM", "/list?preset=goals&slot=ST",
         "/list?preset=recent&formation=3-5-2&slot=CB",
         "/list?lists=MF:pos,last@3~2,goals&slot=DM", "/list?out=6&slot=LCM",
         "/list?lock=RCM.8&slot=RCM", "/list?allow=line&slot=GK")
TIES = ("/ties", "/ties?formation=4-4-2", "/ties?preset=goals&formation=3-5-2",
        "/ties?preset=recent", "/ties?lock=ST.19", "/ties?out=9")
FACTS = ("/facts", "/facts?opponent=90001-a-fc")


@pytest.fixture(scope="module")
def client():
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        with TestClient(app_for(world())) as found:
            # La Liga's squads first (the warm run reads them, PLAN 3.4), so every reply joins
            # Real Madrid's squad to football-data.org's the same way.
            found.portal.call(found.app.state.catalog.teams, "la-liga")
            yield found


def get(client: TestClient, path: str):
    return client.get(B + path, follow_redirects=False)


def guarded(reply) -> dict:
    assert reply.headers["x-robots-tag"] == "noindex"
    body = reply.json()
    assert banned_key_paths(body, parts=BANNED_KEY_PARTS) == []
    return body


@pytest.fixture(scope="module")
def replies(client):
    found = {}
    for path in LISTS + TIES + FACTS:
        reply = get(client, path)
        assert reply.status_code == 200, (path, reply.status_code, reply.text[:300])
        found[path] = guarded(reply)
    return found


def _query(path: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(path).query))


def worked_out(client, path: str, *, past: bool = False) -> builder.Pick:
    """The pick ``path`` names, worked out here from the same reads (the solver's objects, so
    the reply's lists can be set against them); ``past``: the earlier seasons read too, as
    ``/facts`` reads them."""
    params = {k: v for k, v in _query(path).items() if k != "slot"}
    catalog = client.app.state.catalog
    query = builder.parse_query(params, today=catalog.today())
    reads = client.portal.call(lambda: builder.read(catalog, past=past))
    return builder.Pick(reads, query, builder.resolve(query, reads))


# ------------------------------------------------------------------ /list


@pytest.mark.parametrize("path", LISTS)
def test_a_positions_list_is_every_eligible_player_by_the_readers_criteria(client, replies,
                                                                            path):
    reply = replies[path]
    pick = worked_out(client, path)
    slot = _query(path)["slot"]
    assert reply["slot"] == slot and reply["formation"] == pick.picked
    assert reply["family"] == c.family_of(slot)
    tokens = pick.query.criteria.lists[c.family_of(slot)]
    assert [t["token"] for t in reply["criteria"]] == [t.text for t in tokens]
    # REC 3.1, from its words (test_builder_no_scalar's reading, not the solver's): the
    # available players eligible here, compared criterion by criterion; dense levels.
    keys = {}
    for p in pick.asof.players:
        position = c.position_class(p.positions, p.group, slot, pick.query.allow)
        if position is None or p.id in pick.out:
            continue
        values = {t.key: pick.asof.fact(p.id, t.key).value for t in tokens if t.id != "pos"}
        keys[p.number] = tuple(rank_key(t, values, position) for t in tokens)
    levels = dense(keys)
    shown = {p["number"]: row["level"] for row in reply["levels"] for p in row["players"]}
    assert shown == levels, path
    assert [row["level"] for row in reply["levels"]] == list(range(1, len(reply["levels"]) + 1))
    for row in reply["levels"]:
        numbers = [p["number"] for p in row["players"]]
        assert numbers == sorted(numbers), (path, row["level"])     # the tie key, in a level
    # The deciding criterion: the first on which a level and the one before it differ (the
    # first level: the first on which it and the second differ).
    firsts = [keys[row["players"][0]["number"]] for row in reply["levels"]]
    for n, row in enumerate(reply["levels"]):
        other = firsts[n - 1] if n else (firsts[1] if len(firsts) > 1 else None)
        expected = None if other is None else next(
            (t.key for t, mine, theirs in zip(tokens, firsts[n], other, strict=True)
             if mine != theirs), None)
        assert row["criterion"] == expected, (path, row["level"])
        if n and expected is not None:
            above = [p["short"] for p in reply["levels"][n - 1]["players"]]
            assert row["sentence"].startswith("Behind " + above[0]), row["sentence"]
        else:
            assert row["sentence"] is None
    # Who takes it in this XI, and each player's facts as the facts layer has them (LB-2).
    taker = pick.shape.xi.placement[slot] if pick.shape.xi else None
    assert (reply["picked"] or {}).get("id") == taker
    here = [p["id"] for row in reply["levels"] for p in row["players"] if p["here"]]
    assert here == ([taker] if taker else [])
    for row in reply["levels"]:
        for p in row["players"]:
            for fact in p["facts"]:
                if fact["criterion"] == "pos":
                    continue
                known = pick.asof.fact(p["id"], fact["key"])
                assert (fact["value"], fact["out_of"], fact["unresolved"]) == (
                    known.value, known.out_of, known.unresolved), (path, p["short"], fact)


def test_the_lists_head_counts_its_own_rows_and_names_who_is_off_it(replies):
    for path in LISTS:
        reply = replies[path]
        players = sum(len(row["players"]) for row in reply["levels"])
        levels = len(reply["levels"])
        expected = builder.list_sentence(
            role=reply["slot"], players=players, levels=levels,
            taker=reply["picked"]["short"] if reply["picked"] else None,
            out=[p["short"] for p in reply["out"]])
        assert reply["sentence"] == expected, path
        assert reply["order"] == builder.LIST_ORDER
    reply = replies["/list?out=6&slot=LCM"]
    assert [p["number"] for p in reply["out"]] == [6]
    assert all(p["number"] != 6 for row in reply["levels"] for p in row["players"])
    assert reply["sentence"].endswith(f"{reply['out'][0]['short']} is marked unavailable, so "
                                      "off the list.")
    locked = replies["/list?lock=RCM.8&slot=RCM"]
    assert locked["picked"]["number"] == 8
    assert [p["locked"] for row in locked["levels"] for p in row["players"]
            if p["number"] == 8] == [True]


def test_a_behind_sentence_names_the_values_the_reply_holds(replies):
    """R8: "Behind Medio on appearances in all competitions: 0 to 5." Both numbers are the two
    levels' facts on the deciding criterion, as the reply's rows give them."""
    checked = 0
    for path in LISTS:
        reply = replies[path]
        for n, row in enumerate(reply["levels"]):
            if not n or row["criterion"] in (None, "pos"):
                continue
            mine = next(x for x in row["players"][0]["facts"] if x["key"] == row["criterion"])
            theirs = next(x for x in reply["levels"][n - 1]["players"][0]["facts"]
                          if x["key"] == row["criterion"])
            numbers = re.findall(r"\b\d+\b", row["sentence"].split(":", 1)[-1])
            token = next(t for t in reply["criteria"] if t["key"] == row["criterion"])
            if token["floor"] is not None or token["id"] in ("named_last", "age"):
                continue
            expected = [str(x["value"]) for x in (mine, theirs) if x["value"] is not None]
            assert numbers == expected, row["sentence"]
            checked += 1
    assert checked >= 3


def test_the_list_answers_one_position_of_the_shape_the_link_picks(client):
    moved = get(client, "/list?slot=rcm&preset=goals&x=1")
    assert moved.status_code == 308
    assert moved.headers["location"] == B + "/list?preset=goals&slot=RCM"
    for path, sentence in (("/list", builder.MORE_REFUSALS["slot_missing"]),
                           ("/list?slot=LM", say.REFUSALS["slot"]),
                           ("/list?slot=XYZ", say.REFUSALS["slot"]),
                           ("/list?slot=GK&lists=GK:nonsense", None)):
        reply = get(client, path)
        assert reply.status_code == 422, path
        body = guarded(reply)
        if sentence:
            assert body == {"detail": sentence}
        assert "XYZ" not in body["detail"] and "nonsense" not in body["detail"]
        assert "s-maxage=300" in reply.headers["vercel-cdn-cache-control"]


@pytest.mark.parametrize("slot", ["xyz", "%20zz%20", "rcm%3B", "a" * 40, "gk1", "<b>"])
def test_a_position_no_formation_has_is_refused_before_it_is_rewritten(client, slot):
    """N-G05 (V1-A2-08): a ``slot`` that names no position is the 422 sentence at once, never
    first a 308 to its upper-case spelling."""
    reply = get(client, f"/list?slot={slot}&x=1")
    assert reply.status_code == 422, (slot, reply.headers.get("location"))
    assert guarded(reply) == {"detail": say.REFUSALS["slot"]}


def test_an_empty_position_says_no_xi_is_picked(client):
    reply = guarded(get(client, "/list?formation=4-3-3&out=1,13&slot=GK"))
    assert reply["levels"] == [] and reply["picked"] is None
    assert [p["number"] for p in reply["out"]] == [1, 13]
    assert reply["sentence"].startswith("Goalkeeper has no player left on its list; no XI is "
                                        "picked.")


# ------------------------------------------------------------------ /ties


def test_who_is_in_every_tied_xi_and_in_some_is_the_oracles(client):
    """On small instances, against the brute-force oracle's every tied XI (written apart from
    the solver; L1-B): ``tie_sets`` is its ``necessary``, then ``possible`` less it, each in
    shirt order."""
    checked = some = 0
    for seed in range(800):
        inst = oracle.instance(seed)
        truth = oracle.solve(inst.slots, inst.levels, inst.shirts, inst.locks, inst.out,
                             oracle.GOAL_XI)
        result = a.pick([a.Slot(s.id, s.order) for s in inst.slots], inst.levels, inst.shirts,
                        dict(inst.locks), frozenset(inst.out))
        if not truth.feasible:
            assert isinstance(result, a.Conflict), seed
            continue
        every, others = builder.tie_sets(result)
        need = oracle.necessary(truth)
        assert set(every) == need, seed
        assert set(others) == oracle.possible(truth) - need, seed
        for found in (every, others):
            assert list(found) == sorted(found, key=inst.shirts.__getitem__), seed
        # The tied XIs the reply shows: the next sets in step 2's order, up to three.
        shown = [frozenset(alt.placement.values()) for alt in result.alternatives(3)]
        assert shown == list(truth.tied[1:4]), seed
        checked += 1
        some += bool(others)
    assert checked >= 400 and some >= 60, (checked, some)


def _vector(result) -> tuple[int, ...] | None:
    return tuple(result.vector) if isinstance(result, a.Pick) else None


@pytest.mark.parametrize("path", TIES)
def test_every_and_some_are_what_the_declarations_themselves_do(client, replies, path):
    """On the full squad, without the oracle: a player is in every XI that ties with the pick
    exactly when marking him unavailable gives no XI as good; in some of them exactly when
    locking him in some position he is eligible for still gives one as good."""
    reply = replies[path]
    pick = worked_out(client, path)
    shape = pick.shape
    xi = shape.xi
    slots, levels = shape.slots, shape.levels
    best = _vector(xi)
    every, some = set(), set()
    for p in pick.players:
        if p.id in pick.out or not any(p.id in levels[s.id] for s in slots):
            continue
        if p.id in pick.locks.values():
            every.add(p.id)
            continue
        without = a.pick(slots, levels, pick.shirts, dict(pick.locks), pick.out | {p.id})
        if _vector(without) != best:
            every.add(p.id)
            continue
        for s in slots:
            if p.id not in levels[s.id] or s.id in pick.locks:
                continue
            locked = a.pick(slots, levels, pick.shirts, {**pick.locks, s.id: p.id}, pick.out)
            if _vector(locked) == best:
                some.add(p.id)
                break
    by_number = {p.number: p.id for p in pick.players}
    assert {by_number[n["player"]["number"]] for n in reply["necessary"]} == every, path
    assert {by_number[n["player"]["number"]] for n in reply["possible"]} == some, path
    assert every <= set(xi.placement.values())
    # The board marks the same: each of the eleven "in every" exactly where he is necessary.
    assert {by_number[x["player"]["number"]] for x in reply["xi"] if x["every"]} == every
    for entry in reply["necessary"] + reply["possible"]:
        number = entry["player"]["number"]
        where = next((x["slot"] for x in reply["xi"] if x["player"]["number"] == number), None)
        assert entry["slot"] == where


def test_the_tied_xis_are_level_with_the_pick_and_say_who_differs(replies):
    shown = 0
    for path in TIES:
        reply = replies[path]
        assert reply["count"] == len(reply["alternatives"]) <= 3
        assert reply["sentence"] == say.ties_sentence(reply["count"], more=reply["more"])
        picked = {x["player"]["number"] for x in reply["xi"]}
        assert len(picked) == 11 and all(x["level"] >= 1 for x in reply["xi"])
        for alt in reply["alternatives"]:
            assert alt["levels"] == reply["levels"]
            numbers = {x["player"]["number"] for x in alt["xi"]}
            assert numbers != picked and len(numbers) == 11
            changed = {x["player"]["number"] for x in alt["xi"] if x["changed"]}
            assert changed == numbers - picked
            ins = [x["player"]["short"] for x in sorted(
                (x for x in alt["xi"] if x["changed"]), key=lambda x: x["player"]["number"])]
            assert alt["differs"] == ins
            assert alt["sentence"] == builder.alternative_sentence(alt["differs"], alt["left"])
            shown += 1
        names = [n["player"]["short"] for n in reply["necessary"]]
        assert reply["every"] == builder.every_sentence(names, slots=11,
                                                        alternatives=reply["count"])
        assert reply["some"] == builder.some_sentence(
            [n["player"]["short"] for n in reply["possible"]])
        if reply["necessary"]:
            assert str(len(names)) in reply["every"] or reply["count"] == 0
        assert reply["order"] == builder.TIES_ORDER
    assert shown >= 3
    # Not vacuous: some of these picks have players in some tied XIs and not all.
    assert any(replies[path]["possible"] for path in TIES)


def test_no_xi_means_no_tied_xi_and_says_so(client):
    reply = guarded(get(client, "/ties?formation=4-3-3&out=1,13"))
    assert reply["count"] == 0 and reply["alternatives"] == [] and reply["xi"] == []
    assert reply["necessary"] == [] and reply["possible"] == []
    assert reply["sentence"] == builder.NO_TIES


def test_the_ties_are_worked_out_on_demand_and_kept(client, monkeypatch):
    calls = []
    real = builder.ties

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(builder, "ties", counted)
    # Rotation's lists written out (root step L4: E-14 withdrew the preset, not its criteria).
    rotation = "lists=" + ";".join(f"{f}:pos,named_last,load-,apps" for f in c.FAMILIES)
    first = get(client, "/ties?" + rotation).json()
    assert get(client, "/ties?" + rotation).json() == first and len(calls) == 1
    get(client, "/ties?" + rotation + "&formation=4-4-2")
    assert len(calls) == 2
    # The pick itself never fills them (REC 9.2: ``necessary``/``possible`` only by /ties).
    pick = get(client, "/pick?" + rotation).json()
    assert pick["ties"]["necessary"] is None and pick["ties"]["possible"] is None


# ------------------------------------------------------------------ /facts


def test_the_fact_table_is_every_criterion_for_every_squad_player_in_squad_order(client,
                                                                                 replies):
    reply = replies["/facts"]
    pick = worked_out(client, "/pick", past=True)
    asof = pick.asof
    assert reply["fixture"]["key"] == "100008" and reply["as_of"] == "2026-11-28"
    assert reply["facts_through"] < reply["as_of"]                   # R9
    assert reply["order"] == builder.FACTS_ORDER
    # The squad list's order: by position, then shirt number; no other.
    rows = [(p["group"], p["number"]) for p in reply["players"]]
    assert [p.number for p in asof.players] == [n for _, n in rows]
    groups = {"GK": 0, "DF": 1, "MF": 2, "FW": 3}
    assert rows == sorted(rows, key=lambda row: (groups.get(row[0], 4), row[1]))
    # Every criterion of the catalogue but listed position, in its order; a "last N" one for
    # the last 6.
    expected = [i for i in c.CATALOGUE if i != "pos"]
    assert [col["id"] for col in reply["criteria"]] == expected
    for col in reply["criteria"]:
        item = c.CATALOGUE[col["id"]]
        assert col["key"] == (f"{item.id}@{c.DEFAULT_WINDOW}" if item.windows else item.id)
        assert col["definition"] == item.definition
        state = asof.availability(item.id)
        assert (col["available"], col["why"]) == (state.available, state.why)
    for player in reply["players"]:
        assert [r["key"] for r in player["facts"]] == [col["key"] for col in reply["criteria"]]
        for row in player["facts"]:
            known = asof.fact(player["id"], row["key"])
            assert (row["value"], row["out_of"], row["unresolved"], row["source"],
                    row["as_of"], row["missing"]) == (
                known.value, known.out_of, known.unresolved, known.source, known.as_of,
                known.missing), (player["short"], row["key"])
            # Missing stays missing, with its reason (R8).
            assert (row["value"] is None) == (row["missing"] is not None)


def test_the_fact_table_depends_on_the_fixture_alone(client):
    moved = get(client, "/facts?preset=goals&formation=4-4-2&out=7")
    assert moved.status_code == 308 and moved.headers["location"] == B + "/facts"
    moved = get(client, "/facts?fixture=100008-real-madrid-v-norte-2026-11-28")
    assert moved.status_code == 308 and moved.headers["location"] == B + "/facts?fixture=100008"
    other = guarded(get(client, "/facts?opponent=90001-a-fc"))
    assert other["fixture"]["hypothetical"] is True and other["as_of"] == "2026-11-27"
    columns = {col["id"]: col for col in other["criteria"]}
    assert columns["h2h_goals"]["for_fixture"] == "A FC"
    assert columns["venue_apps"]["for_fixture"] == say.venue_words("home")
    refused = get(client, "/facts?fixture=999999")
    assert refused.status_code == 422
    assert refused.json() == {"detail": say.REFUSALS["fixture"]}


def test_without_wikipedia_the_further_routes_are_the_designed_503():
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        with TestClient(app_for(world(), mediawiki=Wiki(down=True))) as down:
            for path in ("/list?slot=GK", "/ties", "/facts"):
                reply = get(down, path)
                assert reply.status_code == 503, path
                assert reply.json() == {"detail": say.SQUAD_UNAVAILABLE, "state": "unavailable"}
                assert "vercel-cdn-cache-control" not in reply.headers


def _reads(inputs: f.Inputs) -> builder.Reads:
    return builder.Reads(today=date(2026, 11, 27), fd_on=inputs.fd_on, madrid=inputs.madrid,
                         league=list(inputs.league), schedule=list(inputs.schedule),
                         named=inputs.named, scorers=dict(inputs.scorers), past=inputs.past)


def test_no_match_on_or_after_the_fixtures_day_changes_the_fact_table():
    """R9, on the facts tests' poisoned season (matches on the fixture's day and after it in
    every source): every value of the table is as before, or missing where no per-match
    source can take a later match back out (``test_builder_facts.NO_SPLIT``), and assists,
    which football-data.org counts "now", are off."""
    from test_builder_facts import NO_SPLIT, poisoned

    clean, fixture, dirty, fixture2 = poisoned()
    before = builder.fact_table(_reads(clean.inputs(past=[])), f.fixture_of(fixture))
    after = builder.fact_table(_reads(dirty.inputs(past=[])), f.fixture_of(fixture2))
    assert before["as_of"] == after["as_of"] == "2026-11-28"
    assert after["facts_through"] == before["facts_through"] < "2026-11-28"
    assert [p["number"] for p in before["players"]] == [p["number"] for p in after["players"]]
    for was, now in zip(before["players"], after["players"], strict=True):
        for x, y in zip(was["facts"], now["facts"], strict=True):
            name = x["criterion"]
            if name in NO_SPLIT:
                assert y["value"] is None and y["missing"] == NO_SPLIT[name]
            elif name == "assists":
                assert y["value"] is None
            else:
                assert (y["value"], y["out_of"], y["unresolved"], y["text"]) == (
                    x["value"], x["out_of"], x["unresolved"], x["text"]), (was["short"], name)


# ------------------------------------------------------------------ /replay (B12)


def test_the_replay_is_served_once_e14_has_run(client, monkeypatch):
    # Re-pinned at root step L4 (B12, ADR-0039): E-14 has run, so the replay is on and the
    # options list the played matches; an app built with the flag off still serves no replay.
    assert builder.REPLAY is True
    assert client.get(B + "/replay", follow_redirects=False).status_code == 422
    assert get(client, "/options").json()["past"]
    monkeypatch.setattr(builder, "REPLAY", False)
    with TestClient(app_for(world())) as off:
        assert off.get(B + "/replay?match=100001", follow_redirects=False).status_code == 404
        assert get(off, "/options").json()["past"] == []


@pytest.fixture(scope="module")
def replayed():
    """The app as root step L4 builds it, the replay on (synthetic data only)."""
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        patch.setattr(builder, "REPLAY", True)
        with TestClient(app_for(world())) as found:
            found.portal.call(found.app.state.catalog.teams, "la-liga")
            yield found


def test_once_on_the_replay_picks_from_the_facts_before_the_match(replayed):
    past = get(replayed, "/options").json()["past"]
    assert [p["day"] for p in past] == sorted((p["day"] for p in past), reverse=True)
    assert past and all(p["day"] < "2026-11-27" for p in past)
    for item in past[:3]:
        reply = get(replayed, "/replay?match=" + item["key"])
        assert reply.status_code == 200, (item, reply.text[:200])
        body = guarded(reply)
        assert body["as_of"] == item["day"]
        assert body["facts_through"] is None or body["facts_through"] < item["day"]   # R9
        label = body["replay"]["label"]
        assert body["question"] == builder.replay_question(label)
        marks = [x["appeared"] for x in body["xi"]]
        assert set(marks) <= {True, False, None}
        replay = body["replay"]
        assert (replay["appeared"], replay["not_appeared"], replay["unsettled"]) == (
            marks.count(True), marks.count(False), marks.count(None))
        assert replay["sentence"] == builder.replay_sentence(
            label=label, appeared=replay["appeared"], unsettled=replay["unsettled"],
            slots=len(marks), everyone=replay["everyone"], unread=replay["unread"])
        assert replay["sentence"].endswith(builder.REPLAY_DENIAL)
        assert body["share"]["path"] == "/lineup/builder?match=" + item["key"]


def test_a_replay_link_has_one_form_and_a_plain_refusal(replayed):
    moved = get(replayed, "/replay?preset=goals&match=100001&x=1")
    assert moved.status_code == 308
    assert moved.headers["location"] == B + "/replay?match=100001&preset=goals"
    for path, key in (("/replay", "match_missing"), ("/replay?match=100008", "match"),
                      ("/replay?match=100001&fixture=100008", "match_both"),
                      ("/replay?match=nowhere-v-nobody-2026-01-01", "match")):
        reply = get(replayed, path)
        assert reply.status_code == 422, path
        assert guarded(reply) == {"detail": builder.MORE_REFUSALS[key]}


# ------------------------------------------------------------------ the guards


def test_every_further_reply_passes_the_copy_and_key_guards_and_holds_no_float(replies,
                                                                              replayed):
    found = dict(replies)
    for item in get(replayed, "/options").json()["past"][:2]:
        found["replay " + item["key"]] = get(replayed, "/replay?match=" + item["key"]).json()
    for path, reply in found.items():
        assert banned_key_paths(reply, parts=BANNED_KEY_PARTS) == [], path
        assert [w for w, item in walk(reply) if isinstance(item, float)] == [], path
        assert scan_labels(reply) == [], path


def test_every_per_player_number_is_a_fact_a_shirt_number_or_a_level(replies):
    def objects(reply):
        for row in reply["levels"] if "slot" in reply else ():
            for p in row["players"]:
                yield p
                yield from p["facts"]
        yield from reply.get("out", [])
        for x in reply.get("xi", []):
            yield x
            yield x["player"]
        for alt in reply.get("alternatives", []):
            for x in alt["xi"]:
                yield x
                yield x["player"]
        for n in reply.get("necessary", []) + reply.get("possible", []):
            yield n["player"]
        for p in reply.get("players", []):
            yield p
            yield from p["facts"]

    for path, reply in replies.items():
        for item in objects(reply):
            for key, value in item.items():
                numeric = isinstance(value, int) and not isinstance(value, bool)
                listed = isinstance(value, list) and any(
                    isinstance(v, int) and not isinstance(v, bool) for v in value)
                if numeric or listed:
                    assert key in PER_PLAYER, (path, key, item)


def test_every_sentence_shape_passes_the_copy_guard():
    shapes = list(builder.MORE_LINES)
    for role in ("GK", "RCM", "LWB"):
        for players, levels in ((0, 0), (1, 1), (12, 5)):
            for taker in ("Medio", None):
                for out in ((), ("Pivote",), ("Pivote", "Enlace")):
                    shapes.append(builder.list_sentence(role=role, players=players,
                                                        levels=levels, taker=taker, out=out))
    for above in (["Medio"], ["Medio", "Volante"], ["A", "B", "C", "D", "E"]):
        for cls in "ABCD":
            shapes.append(builder.behind_sentence(above=above, noun=None, position=cls))
        for criterion in say.VERSUS_NOUNS:
            noun = say.versus_noun(criterion, window=6)
            shapes.append(builder.behind_sentence(above=above, noun=noun, mine="3",
                                                  theirs="5"))
            for order in ("fewer first", "older first", "younger first", "named first"):
                shapes.append(builder.behind_sentence(above=above, noun=noun, mine="1",
                                                      theirs="0", order=order))
            for mine in ("below it", "not known"):
                shapes.append(builder.behind_sentence(above=above, noun=noun, mine=mine,
                                                      theirs="meets it", floor=3))
    for names in ([], ["Portero"], ["Portero", "Lateral", "Zaga"]):
        for alternatives in (0, 1, 3):
            shapes.append(builder.every_sentence(names, alternatives=alternatives))
        shapes.append(builder.some_sentence(names))
    shapes.append(builder.alternative_sentence(["Medio"], ["Pivote"]))
    shapes.append(builder.alternative_sentence(["Medio", "Banda"], ["Pivote", "Muro"]))
    shapes.append(builder.replay_question("Real Madrid v Norte"))
    for adjusted in (False, True):
        for conflict in (None, "Goalkeeper has no player left on its list."):
            shapes.append(builder.replay_answer(
                label="Real Madrid v Norte", day=date(2026, 11, 24), today=date(2026, 11, 27),
                preset="Season use", adjusted=adjusted, formation="4-3-3", first=10,
                conflict=conflict))
    for everyone, unsettled in ((None, 0), (13, 0), (13, 2), (1, 0)):
        shapes.append(builder.replay_sentence(label="Real Madrid v Norte", appeared=9,
                                              unsettled=unsettled, slots=11,
                                              everyone=everyone))
    # Critic W3-01: the history refused this read.
    shapes.append(builder.replay_sentence(label="Real Madrid v Norte", appeared=0,
                                          unsettled=11, slots=11, everyone=None, unread=True))
    for text in shapes:
        assert scan_labels(text) == [], text
        # REC 10.8: no start, minute or injury outside the cannot-know lines.
        assert not re.search(r"\bstart|\bminute|injur", text, re.I), text


def test_a_cold_further_route_spends_within_the_cap_and_a_warm_one_nothing():
    w = world()
    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        with TestClient(app_for(w)) as fresh:
            before = len(w.calls)
            assert get(fresh, "/list?slot=GK").status_code == 200
            assert len(w.calls) - before <= builder.CAP
            before = len(w.calls)
            for path in ("/ties", "/facts", "/list?preset=goals&slot=ST", "/pick"):
                assert get(fresh, path).status_code == 200, path
            assert w.calls[before:] == []


def test_the_further_routes_carry_the_builders_lifetime_and_noindex(client):
    for path in ("/list?slot=GK", "/ties", "/facts"):
        reply = get(client, path)
        assert reply.status_code == 200
        assert reply.headers["x-robots-tag"] == "noindex"
        assert "s-maxage=" in reply.headers["vercel-cdn-cache-control"], path
        assert "stale-if-error=86400" in reply.headers["vercel-cdn-cache-control"], path



def _replay_of(article, squad=None, path="/replay?match=100001&out=6,8,10,14,20"):
    """The replay of the 22 August match on a world whose article is ``article()`` and whose
    squad list is ``squad`` (default: the invented one)."""
    import season_wiki as wiki

    with pytest.MonkeyPatch.context() as patch:
        offline(patch)
        patch.setattr(builder, "REPLAY", True)
        patch.setattr(wiki, "sample_article", article)
        if squad is not None:
            original = wiki.squad_html
            patch.setattr(wiki, "squad_html", lambda players=None: original(squad))
        with TestClient(app_for(world())) as found:
            found.portal.call(found.app.state.catalog.teams, "la-liga")
            reply = get(found, path)
            assert reply.status_code == 200, reply.text[:300]
            return guarded(reply)


def _shape(body: dict) -> tuple:
    return (body["formation"]["picked"],
            [(x["slot"], x["player"]["id"]) for x in body["xi"]],
            [b["id"] for b in body["bench"]],
            [(x["slot"], x["why"]["place"]) for x in body["xi"]])


def test_a_player_who_joined_after_the_replayed_match_changes_nothing_in_it():
    """R9 (V1-A1-01): a squad entry whose Transfers › In row is dated after the replayed day
    is on no list, so the replay's lists, bench and pick are those of a squad without him,
    and the reply says why he is left out."""
    import season_v4 as v4
    import season_wiki as wiki

    original = wiki.sample_article

    def later():
        text = original()
        moved = text.replace("6 August 2026", "1 September 2026")
        assert moved != text
        return moved

    poisoned = _replay_of(later)
    olcu = next(p for p in v4.SQUAD if p.name == "Kemal Olcu")
    without = _replay_of(later, squad=[p for p in v4.SQUAD if p is not olcu])
    assert _shape(poisoned) == _shape(without)
    names = {x["player"]["name"] for x in poisoned["xi"]} | {
        b["name"] for b in poisoned["bench"]}
    assert not any("Olcu" in n or "Ölçü" in n for n in names)
    lines = [m["why"] for m in poisoned["missing"] if m["what"] == "Players"]
    assert any("joining on" in line and "after this match’s day" in line for line in lines)
    for line in lines:
        assert scan_labels([line]) == [], line
    # On the article as it is (he joined on 6 August), the same replay may pick him.
    clean = _replay_of(original)
    assert any("Olcu" in b["name"] or "Ölçü" in b["name"] for b in clean["bench"]) or any(
        "Olcu" in x["player"]["name"] or "Ölçü" in x["player"]["name"] for x in clean["xi"])
