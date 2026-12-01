"""The lineup builder's API (``builder/routes.py``, PLAN L2-A; REC 9 and 10.12, LB-1 to LB-9).

Each test targets one way a reply could mislead a reader, break a rule or cost too much:

- a menu or a pick that is not the server's (R10), or whose answer is not about the fixture
  the link names;
- a link in two spellings kept twice by the CDN (a missing 308), a 308 that loops, a refused
  link without its plain sentence (REC 9.4), or a refusal that echoes the link;
- a reply without its lifetime or ``noindex`` (PLAN 3.6, B16), a 503 kept by the CDN;
- a page that fails without football-data.org instead of saying which criteria are off, or
  that picks without Wikipedia's squad list;
- a cold pick spending more than two football-data.org requests, a warm one spending any
  (LB-9; ``httpx.MockTransport`` counts them), or a kept reply served for other data;
- an edited lineup, a conflict, another club's fixture or the opponent card answered with a
  shape REC 9 does not give;
- a reply key the key guard refuses (B5).

Every club, player and count is invented (``season_v4``, ``season_wiki``); nothing leaves the
process.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import httpx
import pytest
import season_v4 as v4
import season_wiki as wiki
from fastapi.testclient import TestClient

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.builder import criteria as c
from galactico.match_centre.builder import opponent as card
from galactico.match_centre.builder import routes as builder
from galactico.match_centre.builder import sentences as say
from galactico.match_centre.feed import Snapshot
from galactico.match_centre.openfootball import OpenFootball
from galactico.match_centre.openligadb import OpenLigaDB
from galactico.match_centre.public import create_centre
from galactico.match_centre.season.budget import Budget
from galactico.match_centre.season.catalog import PASSED_GATES
from galactico.match_centre.season.football_data import FootballData
from galactico.match_centre.season.infobox import Infoboxes
from galactico.match_centre.season.revisions import Revisions
from galactico.match_centre.season.wiki_season import MadridSeason
from galactico.match_centre.season.wikidata import Wikidata

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
B = builder.PREFIX
POSITIONS = {
    "Inaki Portero": "Goalkeeper", "Bruno Guante": "Goalkeeper",
    "Dario Lateral": "Left-back", "Hugo Central": "Centre-back", "Tomas Muro": "Centre-back",
    "Leon Zaga": "Right-back", "Ali Carril": "[[Full-back|Left-back]], Centre-back",
    "Rui Banda": "Centre-back", "Pablo Medio": "Central midfielder",
    "Santi Pivote": "Defensive midfielder", "Nico Enlace": "Attacking midfielder",
    "Oscar Volante": "Central midfielder", "Kemal Olcu": "Midfielder",
    "Ruben Banda": "Defensive midfielder", "Joan Interior": "Central midfielder",
    "Vinicio Ala": "Left winger", "Kai Delantero": "Striker", "Rafa Extremo": "Right winger",
    "Carlos Punta": "Forward", "Ferrito": "Forward",
}
"""The invented squad's infobox positions, with sides and depths, so lists differ by slot."""


def _player(title: str) -> v4.Player | None:
    return next((p for p in v4.SQUAD if p.wp_title and p.wp_title.replace("_", " ") == title),
                None)


class Wiki:
    """MediaWiki for the season article, its revisions and the squad's infoboxes (Wikidata
    answers no item). ``down`` answers every request 503."""

    def __init__(self, *, down: bool = False, born: dict[str, str] | None = None) -> None:
        self.down = down
        self.born = born or {}
        self.history = wiki.sample_history()
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if self.down:
            return httpx.Response(503)
        params = request.url.params
        if request.url.host == "www.wikidata.org":
            return httpx.Response(200, json=wiki.entities_claims({}))
        if params.get("action") == "parse":
            return httpx.Response(200, json=wiki.parse_reply(wiki.sample_article(),
                                                             wiki.squad_html()))
        if params.get("prop") == "pageprops":
            return httpx.Response(200, json=wiki.pageprops_reply(
                {t: None for t in params["titles"].split("|")}))
        if params.get("rvprop") == "ids|timestamp":
            floor = params.get("rvend") or ""
            return httpx.Response(200, json=wiki.revision_list(
                [(r, t) for r, t, _ in self.history if t >= floor]))
        if params.get("rvprop") == "ids|timestamp|content":
            wanted = {int(x) for x in params["revids"].split("|")}
            return httpx.Response(200, json=wiki.revision_contents(
                [r for r in self.history if r[0] in wanted]))
        if params.get("rvprop") in ("timestamp|ids", "ids"):
            return httpx.Response(200, json=wiki.revision_stamp(1000020,
                                                                "2026-11-25T22:52:44Z"))
        if params.get("rvprop") == "content":
            found = {}
            for title in params["titles"].split("|"):
                player = _player(title)
                born = self.born.get(player.name, player.born) if player else None
                found[title] = None if player is None else wiki.infobox(
                    name=player.wp_name, position=POSITIONS[player.name],
                    born=tuple(int(x) for x in born.split("-")))
            return httpx.Response(200, json=wiki.articles_reply(found))
        return httpx.Response(404)


def app_for(world: v4.World | None, *, mediawiki: Wiki | None = None, budget: int = 1000):
    football = None
    if world is not None:
        football = FootballData("test-only", transport=world.transport(), now=lambda: NOW,
                                recheck=0, budget=Budget(per_minute=budget, reserve=0))
    app = create_centre("Test", football=football)
    transport = httpx.MockTransport(mediawiki or Wiki())
    app.state.catalog.__init__(
        football=football, openfootball=app.state.catalog.openfootball,
        studio=app.state.catalog.studio,
        madrid=MadridSeason(transport=transport, clock=lambda: NOW),
        wikidata=Wikidata(transport=transport, clock=lambda: NOW),
        infoboxes=Infoboxes(transport=transport),
        revisions=Revisions(transport=transport, clock=lambda: NOW), gates=PASSED_GATES,
        clock=lambda: NOW)
    return app


def offline(monkeypatch) -> None:
    """Nothing leaves the process; the free feeds answer an empty season."""
    async def refused(self, request):
        raise AssertionError(f"a request left the process: {request.url.host}")

    async def empty(self, *args):
        return Snapshot([], NOW.isoformat())

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refused)
    monkeypatch.setattr(OpenFootball, "season", empty)
    monkeypatch.setattr(OpenLigaDB, "season", empty)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    offline(monkeypatch)


def world() -> v4.World:
    found = v4.sample_world()
    found.available = 1000
    return found


@pytest.fixture
def site():
    w = world()
    with TestClient(app_for(w)) as client:
        client.world = w
        yield client


@pytest.fixture
def keyless():
    with TestClient(app_for(None)) as client:
        yield client


def get(client: TestClient, path: str, **kwargs) -> httpx.Response:
    return client.get(B + path, follow_redirects=False, **kwargs)


def guarded(reply: httpx.Response) -> dict:
    assert reply.headers["x-robots-tag"] == "noindex"
    body = reply.json()
    assert banned_key_paths(body, parts=BANNED_KEY_PARTS) == []
    return body


# ------------------------------------------------------------------ the menus


def test_options_are_the_next_fixtures_clubs_formations_rules_presets_and_criteria(site):
    reply = get(site, "/options")
    assert reply.status_code == 200
    body = guarded(reply)
    # Re-pinned in wave V2 (G11, V1-B2-12): while a scorers list the criteria menu needs is
    # unread, the reply is degraded (half a minute, no stale-while-revalidate); else the
    # builder's hour.
    unread = any(x["why"] == say.OFF["scorers_unread"] for x in body["criteria"])
    cdn = reply.headers["vercel-cdn-cache-control"]
    assert cdn.startswith("s-maxage=30,") if unread else "s-maxage=3600" in cdn
    labels = [f["label"] for f in body["fixtures"]]
    assert labels[0] == "Sat 28 Nov · Norte (H) · La Liga"
    assert body["fixtures"][0]["selected"] is True and body["fixtures"][0]["key"] == "100008"
    assert [f["selected"] for f in body["fixtures"]].count(True) == 1
    assert len(body["fixtures"]) <= builder.FIXTURES
    # Re-pinned at root step L4 (B12, ADR-0039): E-14 has run and the replay is on, so the
    # past matches are Real Madrid's played ones, newest first (was [] before L4).
    past = body["past"]
    assert past and [p["day"] for p in past] == sorted((p["day"] for p in past), reverse=True)
    assert all(p["day"] < body["as_of"] for p in past)
    assert body["formation_menu"] == ["4-3-3", "4-2-3-1", "4-4-2", "3-5-2"]
    assert [s["role"] for s in body["formations"]["4-3-3"]] == [
        "GK", "LB", "LCB", "RCB", "RB", "LCM", "DM", "RCM", "LW", "ST", "RW"]
    assert [p["id"] for p in body["presets"]] == [
        "season", "recent", "goals", "experience", "rotation", "competition", "band"]
    experience = next(p for p in body["presets"] if p["id"] == "experience")
    assert experience["available"] is False and experience["why"]
    clubs = [(c["short"], c["competition"]) for c in body["clubs"]]
    assert ("Norte", "la-liga") in clubs and ("Test Roma", "champions-league") in clubs
    assert not any(c["fd_id"] == 86 if "fd_id" in c else c["key"].startswith("86-")
                   for c in body["clubs"])
    criteria = {c["id"]: c for c in body["criteria"]}
    assert criteria["caps"]["available"] is False
    assert body["attribution"] == "Football data provided by the Football-Data.org API"


def test_options_take_no_query(site):
    reply = get(site, "/options?x=1")
    assert reply.status_code == 308 and reply.headers["location"] == B + "/options"


# ------------------------------------------------------------------ the pick


def test_the_default_pick_is_against_the_next_fixture_with_a_sentence_per_player(site):
    reply = get(site, "/pick")
    assert reply.status_code == 200
    body = guarded(reply)
    assert body["question"] == "Which XI do your criteria pick against Norte?"
    # Re-pinned in wave V2 (N-G23): the answer quotes the preset.
    assert body["answer"].startswith("Against Norte at home on Sat 28 Nov, the criteria of "
                                     "“Season use” pick this ")
    assert body["fixture"]["key"] == "100008" and body["as_of"] == "2026-11-28"
    assert len(body["xi"]) == 11
    assert len({x["player"]["id"] for x in body["xi"]}) == 11
    for entry in body["xi"]:
        why = entry["why"]
        assert why["sentence"].startswith(f"{entry['player']['short']} at ")
        assert [row["criterion"] for row in why["facts"]] == [
            t["id"] for t in body["criteria"]["lists"][entry["family"]]]
    assert [c["formation"] for c in body["formation"]["comparison"]] == list(builder.MENU)
    assert sum(c["picked"] for c in body["formation"]["comparison"]) == 1
    assert body["formation"]["opponent_note"].startswith("Nothing on this page connects Norte")
    assert body["status"] == {"method": "exact", "objective": body["status"]["objective"],
                              "evidence": "OPTIMIZED", "tie_rules": body["status"]["tie_rules"],
                              "words": say.STATUS_METHOD}
    assert body["share"]["path"].startswith("/lineup/builder?fixture=100008")
    assert body["share"]["board"].startswith(f"/lineup?formation={body['formation']['picked']}")
    assert body["lines"]["about"] == say.ABOUT_PICK
    in_xi = {x["player"]["id"] for x in body["xi"]}
    assert not in_xi & {b["id"] for b in body["bench"]}


def test_the_board_link_lists_the_xi_in_the_boards_own_slot_order(site):
    from galactico.match_centre.studio import FORMATIONS

    body = get(site, "/pick?formation=4-4-2").json()
    numbers = {x["slot"]: x["player"]["number"] for x in body["xi"]}
    expected = "-".join(str(numbers[s["role"]]) for s in FORMATIONS["4-4-2"])
    assert body["share"]["board"] == f"/lineup?formation=4-4-2&xi={expected}&season=2026-27"


def test_listed_positions_with_sides_put_each_player_where_his_article_lists_him(site):
    body = get(site, "/pick?formation=4-3-3").json()
    shorts = {x["slot"]: (x["player"]["short"], x["position_class"]) for x in body["xi"]}
    assert shorts["GK"] == ("Portero", "A")
    assert shorts["LB"][1] == "A" and shorts["RB"] == ("Zaga", "A")
    assert shorts["DM"][1] == "A" and shorts["ST"] == ("Delantero", "A")
    assert shorts["LW"] == ("Ala", "A")


@pytest.mark.parametrize("asked, canonical", [
    ("?preset=season", ""),
    ("?formation=auto&rule=first&allow=listed", ""),
    ("?preset=Goals", "?preset=goals"),
    # Re-pinned at root step V3 (D01): Season use as offered leads each list with apps~1.
    ("?lists=ST:pos,goals;MF:apps~1,pos,apps,last", "?lists=ST:pos,goals"),
    ("?out=11,7,7", "?out=7,11"),
    ("?lock=st.9,lw.7", "?lock=LW.7,ST.9"),
    ("?formation=4-4-2&rule=listed", "?formation=4-4-2"),
    ("?opponent=90002-norte&venue=home", "?fixture=100008"),
    ("?opponent=90002-norte-cf&venue=away", "?fixture=100009"),
    ("?opponent=90001-a-fc&venue=home&competition=la-liga", "?opponent=90001-a-fc"),
    ("?season=2026/27", "?season=2026-27"),
    ("?fixture=100008-real-madrid-v-norte-2026-11-28", "?fixture=100008"),
])
def test_a_query_in_another_form_is_sent_to_its_canonical_form(site, asked, canonical):
    reply = get(site, "/pick" + asked)
    assert reply.status_code == 308, reply.text
    assert reply.headers["location"] == B + "/pick" + canonical
    again = get(site, "/pick" + canonical)
    assert again.status_code == 200, again.text


@pytest.mark.parametrize("asked, sentence", [
    ("?lists=XX:pos", "The criteria in this link name a group of positions this page does "
                      "not have."),
    ("?lists=ST:pos,nonsense", "The criteria in this link name one this page does not offer "
                               "for strikers."),
    ("?preset=experience", c.WITHDRAWN_EXPERIENCE),
    ("?preset=unknown", "This link names a preset this page does not offer."),
    ("?formation=5-4-1", say.REFUSALS["formation"]),
    ("?rule=keep", say.REFUSALS["keep"]),
    ("?rule=most.age", say.REFUSALS["rule"]),
    ("?lock=RCM.99", say.REFUSALS["shirt"]),
    ("?lock=XYZ.9", say.REFUSALS["lock_slot"]),
    ("?lock=LW.7,LAM.9", say.REFUSALS["lock_shapes"]),
    ("?lock=ST.9,LS.9", say.REFUSALS["lock_player"]),
    ("?formation=4-4-2&lock=LW.7", say.REFUSALS["slot"]),
    ("?lock=GK.9", say.REFUSALS["lock_ineligible"]),
    ("?out=a,b", say.REFUSALS["out_shape"]),
    ("?fixture=100001", say.REFUSALS["played"]),
    ("?fixture=999999", say.REFUSALS["fixture"]),
    ("?opponent=90099-nobody", say.REFUSALS["opponent"]),
    ("?opponent=90011-test-roma&competition=la-liga", say.REFUSALS["competition"]),
    ("?fixture=100008&opponent=90001-a-fc", say.REFUSALS["both"]),
    ("?season=2025-26", say.REFUSALS["season"]),
])
def test_a_link_this_page_refuses_is_a_422_with_one_plain_sentence(site, asked, sentence):
    reply = get(site, "/pick" + asked)
    assert reply.status_code == 422, reply.text
    body = guarded(reply)
    if sentence:
        assert body == {"detail": sentence}
    assert "nonsense" not in body["detail"] and "XYZ" not in body["detail"]
    assert "s-maxage=300" in reply.headers["vercel-cdn-cache-control"]


ROTATION = ";".join(f"{f}:pos,named_last,load-,apps" for f in c.FAMILIES)
"""Rotation's lists written out (root step L4: E-14's consequence (2) withdrew the preset, and
its criteria stay in the catalogue, so a reader may still list them)."""


def test_every_criterion_of_a_preset_shows_with_whether_it_is_read(site):
    body = get(site, "/pick?lists=" + ROTATION).json()
    rows = body["criteria"]["lists"]["MF"]
    assert [r["id"] for r in rows] == ["pos", "named_last", "load", "apps"]
    assert rows[2]["direction"] == "Fewer first"
    off = {r["id"]: r for r in rows if not r["available"]}
    # The warm run has not read the named lists: the criterion is off, and said once.
    assert set(off) == {"named_last"}
    assert body["criteria"]["off"] == [say.off_line("Named in the last matchday squad",
                                                    say.OFF["named_unread"])]
    for entry in body["xi"]:
        assert "Not known: Named" not in entry["why"]["sentence"]


def test_locks_and_unavailable_players_re_pick_and_say_what_moved(site):
    plain = get(site, "/pick?formation=4-3-3").json()
    striker = next(x for x in plain["xi"] if x["slot"] == "ST")["player"]
    out = get(site, f"/pick?formation=4-3-3&out={striker['number']}").json()
    assert striker["id"] not in {x["player"]["id"] for x in out["xi"]}
    sentence = out["unavailable"]["sentence"]
    assert sentence.startswith(f"With {striker['short']} marked unavailable, ")
    assert out["unavailable"]["by_reader"] == [{"player": striker, "out": striker["number"]}]
    bench = {b["id"]: b for b in out["bench"]}
    assert bench[striker["id"]]["unavailable"] is True
    locked = get(site, f"/pick?formation=4-3-3&lock=RW.{striker['number']}").json()
    rw = next(x for x in locked["xi"] if x["slot"] == "RW")
    assert rw["player"]["id"] == striker["id"] and rw["locked"] is True
    assert locked["unavailable"]["sentence"].startswith(
        f"With {striker['short']} locked at right wing, ")


def test_a_lock_leaves_the_shapes_without_its_position_out_of_the_rule(site):
    body = get(site, "/pick?lock=LW.7").json()
    assert body["formation"]["picked"] == "4-3-3"
    for item in body["formation"]["comparison"]:
        if item["formation"] != "4-3-3":
            assert item["xi"] == [] and "where you locked a player" in item["sentence"]
    assert "4-2-3-1" not in body["formation"]["sentence"]


def test_a_conflict_is_a_200_naming_the_empty_position_and_the_repairs(site):
    body = guarded(get(site, "/pick?formation=4-3-3&out=1,13"))
    assert body["xi"] == [] and body["names"] is None
    conflict = body["conflict"]
    assert conflict["slots"] == ["GK"]
    assert conflict["sentence"].startswith("Goalkeeper has no player left on its list: "
                                           "Portero and Guante are marked unavailable.")
    assert [r["label"] for r in conflict["repairs"]] == ["Make Portero available"]
    assert conflict["repairs"][0]["query"] == "fixture=100008&formation=4-3-3&out=13" or \
        conflict["repairs"][0]["query"] == "formation=4-3-3&out=13"
    assert body["answer"].endswith(conflict["sentence"])
    # Six defenders out: four of them must come back, or other lines be allowed.
    wide = get(site, "/pick?formation=4-3-3&out=2,3,4,5,12,22").json()["conflict"]
    labels = [r["label"] for r in wide["repairs"]]
    assert labels[-1] == "Allow players from other lines"
    assert wide["repairs"][-1]["query"].endswith("allow=line")
    assert len(labels) == 5


def test_another_club_is_a_fixture_on_todays_facts(site):
    reply = get(site, "/pick?opponent=90001-a-fc")
    assert reply.status_code == 200
    body = guarded(reply)
    assert body["fixture"]["hypothetical"] is True
    assert body["fixture"]["day"] == "2026-11-27" and body["fixture"]["note"] == say.HYPOTHETICAL
    assert body["answer"].startswith("Against A FC at home in La Liga, ")
    assert body["share"]["query"] == "opponent=90001-a-fc"


def test_the_formation_comparison_is_each_shapes_own_pick(site):
    auto = get(site, "/pick").json()
    for item in auto["formation"]["comparison"]:
        own = get(site, f"/pick?formation={item['formation']}").json()
        assert [x["player"]["id"] for x in own["xi"]] == [x["player"] for x in item["xi"]]
        first = sum(1 for x in own["xi"] if x["level"] == 1)
        assert item["first_choices"] == first


@pytest.mark.parametrize("rule", ["first", "listed", "most.apps", "most.goals"])
def test_each_formation_rule_takes_the_shape_its_sentence_names(site, rule):
    body = get(site, "/pick" if rule == "first" else f"/pick?rule={rule}").json()
    picked = body["formation"]["picked"]
    assert body["formation"]["sentence"].startswith(picked)
    items = {i["formation"]: i for i in body["formation"]["comparison"]}

    def figure(item):
        if rule == "first":
            return tuple(item["levels"] + [0] * (16 - len(item["levels"])))
        if rule == "listed":
            return (item["listed"],)
        return (item["sums"][rule[5:]]["value"],)

    best = max(figure(i) for i in items.values() if i["xi"])
    winners = [f for f in builder.MENU if items[f]["xi"] and figure(items[f]) == best]
    assert picked == winners[0]     # a level count goes to the earlier shape in the menu


# ------------------------------------------------------------------ states


def test_the_formation_line_names_each_shape_level_on_first_choices_and_what_parts_it(site):
    """V4-06's sentence (N-G20, Phase W): where other shapes give as many positions their first
    choice, the line names each one and the level that parts it from the picked shape, theirs
    to the pick's; shapes level on every count keep the menu line, naming the pick."""
    body = get(site, "/pick?out=6,14").json()
    levels = {c["formation"]: c["levels"] for c in body["formation"]["comparison"]}
    assert levels["4-3-3"][:3] == [10, 1, 0] and levels["3-5-2"][:3] == [10, 1, 0]
    assert levels["4-2-3-1"][:3] == levels["4-4-2"][:3] == [10, 0, 1]
    assert body["formation"]["sentence"] == (
        "4-3-3 gives the most positions the first player on their list: 10 of 11 (4-2-3-1: 10, "
        "4-4-2: 10, 3-5-2: 10). 4-2-3-1 and 4-4-2 have as many first choices, and fewer "
        "second choices: 0 to 1. Level with 3-5-2 on every count, 4-3-3 comes earlier in the "
        "menu.")
    # One shape parted by a later level: named, with its count and the pick's.
    other = get(site, "/pick?out=19").json()["formation"]
    assert other["picked"] == "3-5-2"
    assert other["sentence"].endswith(
        "(4-3-3: 10, 4-2-3-1: 9, 4-4-2: 9). 4-3-3 has as many first choices, and fewer second "
        "choices: 0 to 1.")
    # Level on every count only: the line is today's.
    tied = get(site, "/pick").json()["formation"]["sentence"]
    assert tied.endswith(". Level with 3-5-2 on every count, it comes earlier in the menu.")
    for query in ("", "?out=6", "?out=8,10", "?out=6,14", "?out=19", "?preset=band"):
        reply = get(site, "/pick" + query).json()["formation"]
        picked = reply["picked"]
        rows = {c["formation"]: c["levels"] for c in reply["comparison"] if c["levels"]}
        for shape, row in rows.items():
            if shape != picked and row[:1] == rows[picked][:1]:
                assert shape in reply["sentence"].split(": ", 1)[1].split(").", 1)[1], (
                    query, shape, reply["sentence"])


def test_a_declaration_that_moves_the_formation_says_so_not_that_the_xi_is_the_same(site):
    """Root step W2's walk: marking Ala (7) unavailable moved the rule's pick from 4-3-3 to
    3-5-2, and the availability line said "With Ala marked unavailable, the XI is the same."
    (true only of 3-5-2 with and without him, a shape the reader hadn't seen). Where the
    reader's declarations move the formation rule's pick, the line says which shape it picks
    rather than which; where they don't, the line is as before."""
    plain = get(site, "/pick").json()["formation"]["picked"]
    moved = 0
    for number in (2, 5, 6, 7, 9, 14, 19):
        body = get(site, f"/pick?out={number}").json()
        picked, sentence = body["formation"]["picked"], body["unavailable"]["sentence"]
        name = next(p["player"]["short"] for p in body["unavailable"]["by_reader"])
        assert sentence.startswith(f"With {name} marked unavailable, "), sentence
        if picked != plain:
            moved += 1
            assert sentence == (f"With {name} marked unavailable, the formation rule picks "
                                f"{picked} rather than {plain}."), sentence
        else:
            assert "rather than" not in sentence, sentence
        assert scan_labels([sentence]) == []
    assert moved, "no declaration moved the formation: the test is vacuous"
    # A formation the reader chose is never "picked by the rule".
    chosen = get(site, f"/pick?formation={plain}&out=7").json()["unavailable"]["sentence"]
    assert "formation rule" not in chosen


def test_without_football_data_the_pick_is_a_200_with_its_criteria_off(keyless):
    reply = get(keyless, "/pick?preset=recent")
    assert reply.status_code == 200
    body = guarded(reply)
    off = {r["id"] for r in body["criteria"]["lists"]["GK"] if not r["available"]}
    assert off == {"named"}
    assert body["criteria"]["off"] == [say.off_line("Named in the last 6 matchday squads",
                                                    say.OFF["fd"])]
    assert "football_data_org" not in body["credits"] and body["attribution"] is None


def test_without_wikipedia_the_pick_is_the_designed_503_and_is_never_kept():
    with TestClient(app_for(world(), mediawiki=Wiki(down=True))) as client:
        for path in ("/pick", "/check?xi=1-2-3-4-5-6-8-10-7-9-11"):
            reply = get(client, path)
            assert reply.status_code == 503, path
            assert reply.json() == {"detail": say.SQUAD_UNAVAILABLE, "state": "unavailable"}
            assert "vercel-cdn-cache-control" not in reply.headers
            assert "cache-control" not in reply.headers
            assert reply.headers["x-robots-tag"] == "noindex"
        # The menus still answer: the fixtures come from football-data.org's schedule.
        options = get(client, "/options")
        assert options.status_code == 200
        assert options.json()["fixtures"][0]["key"] == "100008"


def test_a_cold_pick_spends_at_most_two_football_data_requests_and_a_warm_one_none():
    w = world()
    with TestClient(app_for(w)) as client:
        before = len(w.calls)
        assert get(client, "/pick").status_code == 200
        cold = w.calls[before:]
        assert len(cold) <= builder.CAP, cold
        before = len(w.calls)
        assert get(client, "/pick?preset=goals&formation=4-4-2").status_code == 200
        assert get(client, "/options").status_code == 200
        assert get(client, "/check?xi=1-2-3-4-5-6-8-10-7-9-11").status_code == 200
        assert w.calls[before:] == []


def test_a_kept_reply_is_served_for_the_same_query_and_data_only(site, monkeypatch):
    calls = []
    real = builder.compose

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(builder, "compose", counted)
    first = get(site, "/pick?preset=goals").json()
    second = get(site, "/pick?preset=goals").json()
    assert first == second and len(calls) == 1
    get(site, "/pick?preset=recent")
    assert len(calls) == 2


def test_the_hosted_app_serves_the_builders_api_and_its_page(site):
    # Re-pinned in wave L3 (PLAN L3-A, ADR-0038): the page is served (builder/page.py); its
    # own tests are tests/test_builder_page.py.
    assert get(site, "/pick").status_code == 200
    assert site.get("/lineup/builder", follow_redirects=False).status_code == 200


# ------------------------------------------------------------------ check and the card


def test_an_edited_lineup_is_set_against_the_pick_position_by_position(site):
    pick = get(site, "/pick?formation=4-3-3").json()
    numbers = [x["player"]["number"] for x in pick["xi"]]
    same = get(site, "/check?formation=4-3-3&xi=" + "-".join(map(str, numbers))).json()
    assert same["sentence"] == "This 4-3-3 is the XI your criteria pick."
    assert all(row["same"] for row in same["slots"])
    bench = next(b for b in pick["bench"] if b["group"] == "MF")
    edited = list(numbers)
    rcm = [x["slot"] for x in pick["xi"]].index("RCM")
    left = pick["xi"][rcm]["player"]["short"]
    edited[rcm] = bench["number"]
    body = guarded(get(site, "/check?formation=4-3-3&xi=" + "-".join(map(str, edited))))
    assert body["kept"] == 10
    assert body["sentence"].startswith("This 4-3-3 keeps 10 of the 11 picks; "
                                       f"{bench['short']} takes right central midfield, ")
    assert body["sentence"].endswith(f"in place of {left}.")


@pytest.mark.parametrize("xi, sentence", [
    ("1-2-3", say.REFUSALS["xi_shape"]),
    ("1-2-3-4-5-6-8-10-7-9-9", say.REFUSALS["xi_twice"]),
    ("1-2-3-4-5-6-8-10-7-9-77", say.REFUSALS["shirt"]),
])
def test_an_edited_lineup_the_page_cannot_read_is_a_422(site, xi, sentence):
    reply = get(site, f"/check?xi={xi}")
    assert reply.status_code == 422 and reply.json() == {"detail": sentence}


def test_the_opponent_card_states_the_facts_before_the_fixtures_day(site):
    reply = get(site, "/opponent")
    assert reply.status_code == 200
    body = guarded(reply)
    assert body["opponent"]["short"] == "Norte" and body["before"] == "2026-11-28"
    assert body["table"]["derived"] is True
    assert body["table"]["sentence"].startswith("Norte are ")
    # Norte play away in this fixture: their away record comes first.
    assert body["venue_record"]["split"] == "away" and body["other_record"]["split"] == "home"
    # R9: the 27 November La Liga match in play and anything later are not in the form.
    days = [r["day"] for r in body["form"]["results"]]
    assert all(d < "2026-11-28" for d in days) and days == sorted(days, reverse=True)
    assert body["goals_by_quarter"] is None
    assert body["goals_by_quarter_why"] == card.NO_MINUTES("Norte", "La Liga")
    assert body["sentences"] and all(isinstance(s, str) for s in body["sentences"])


def test_every_builder_reply_passes_the_key_guard(site, keyless):
    paths = ["/options", "/pick", "/pick?preset=goals&formation=3-5-2", "/pick?out=1,13",
             "/pick?opponent=90011-test-roma", "/check?xi=1-2-3-4-5-6-8-10-7-9-11",
             "/opponent", "/opponent?opponent=90011-test-roma", "/pick?rule=most.last",
             "/pick?lists=ST:pos,h2h_goals,goals_last@3~1"]
    for client in (site, keyless):
        for path in paths:
            reply = get(client, path)
            # Without a key and with the free feeds empty, no club is listed to pick against.
            allowed = (200, 308, 422) if client is keyless and "opponent=" in path else (
                200, 308)
            assert reply.status_code in allowed, (path, reply.status_code, reply.text)
            if reply.status_code in (200, 422):
                guarded(reply)


def test_held_matchday_squads_feed_the_named_criteria_and_the_availability_line():
    """Once the warm run has read La Liga's squads and every player's named list (PLAN 3.4),
    the named criteria read them, through P-D7's checks, and the availability fact names who
    the last matchday squad left out, with one button's link that marks them (never applied
    by default)."""
    from dataclasses import replace

    w = world()
    extremo = next(p for p in v4.SQUAD if p.name == "Rafa Extremo")
    w.named[extremo.fd_id] = []              # named for no match (he appeared in none)
    # The sample's two Bandas share a date of birth and a folded surname, so neither joins
    # and P-D7 withholds every squad (check 4); here they are told apart.
    w.squads[v4.MADRID.id] = tuple(replace(p, born="2000-05-06") if p.name == "Ruben Banda"
                                   else p for p in w.squads[v4.MADRID.id])
    with TestClient(app_for(w, mediawiki=Wiki(born={"Ruben Banda": "2000-05-06"}))) as client:
        catalog = client.app.state.catalog
        client.portal.call(catalog.teams, "la-liga")
        madrid = client.portal.call(catalog.madrid).value
        for person in madrid.people:
            if person.fd_id is not None:
                client.portal.call(catalog.named, person.ref.key)
        # Re-pinned at root step V3 (D01): Recent as offered leads with a floor that puts
        # Extremo (no appearance in the last 6) behind; its registered lists, written out,
        # keep this test's point (the named fact is never applied by default).
        registered = ";".join(f"{f}:pos,last,named,apps" for f in c.FAMILIES)
        body = guarded(get(client, f"/pick?preset=recent&lists={registered}"))
        assert all(r["available"] for rows in body["criteria"]["lists"].values()
                   for r in rows)
        for entry in body["xi"]:
            row = next(r for r in entry["why"]["facts"] if r["criterion"] == "named")
            assert row["source"] == "football_data_org"
            assert isinstance(row["value"], int) and row["value"] <= row["out_of"], row
        line = body["unavailable"]["not_named_last"]
        assert line is not None, body["unavailable"]
        assert line["sentence"].startswith("Not named in Real Madrid’s last matchday squad "
                                           "(football-data.org): ")
        assert "Extremo" in line["sentence"]
        # Never applied by default: the only right winger his article lists first stays on
        # the board, his named count 0 shown as a fact.
        rw = next(x for x in body["xi"] if x["slot"] == "RW")
        assert rw["player"]["short"] == "Extremo"
        assert next(r for r in rw["why"]["facts"] if r["criterion"] == "named")["value"] == 0
        assert line["action"] == "Mark them unavailable"
        assert f"out={extremo.shirt}" in line["query"] or f",{extremo.shirt}" in line["query"]
        assert body["unavailable"]["by_reader"] == []
        assert "football_data_org" in body["credits"]


# ------------------------------------------------------------------ the card, by hand (REC 10.10)


def test_the_cards_records_form_and_quarter_hours_are_counts_of_the_rows_before_the_day():
    from datetime import date

    from test_builder_facts import ARCO, BRISA, DUNA, Season

    from galactico.match_centre.builder.facts import Fixture
    from galactico.match_centre.season.model import GoalEvent

    season = Season()
    season.other(date(2026, 9, 1), DUNA, ARCO, (2, 0))          # home win
    season.other(date(2026, 9, 8), BRISA, DUNA, (1, 1))         # away draw
    season.other(date(2026, 9, 15), ARCO, DUNA, (3, 1))         # away defeat
    season.other(date(2026, 11, 28), DUNA, BRISA, (9, 0))       # the fixture's day: not read
    fixture = Fixture("1", None, DUNA, "home", "la-liga", date(2026, 11, 28), None)
    found = card.card(fixture, rows=season.others, every=season.others, scorers=None,
                      coach=None, h2h=None, events=[], today=date(2026, 11, 27), credits=())
    # Duna play away in this fixture: their away record first.
    away, home = found["venue_record"], found["other_record"]
    assert (away["split"], away["played"], away["won"], away["drawn"], away["lost"]) == (
        "away", 2, 0, 1, 1)
    assert (away["goals_for"], away["goals_against"]) == (2, 4)
    assert (home["split"], home["played"], home["won"]) == ("home", 1, 1)
    assert [r["outcome"] for r in found["form"]["results"]] == ["L", "D", "W"]  # newest first
    assert found["table"]["played"] == 3 and found["table"]["points"] == 4
    # La Liga's goal times: no free source names them, so no quarter-hours, with the reason.
    assert found["goals_by_quarter"] is None
    assert found["goals_by_quarter_why"] == card.NO_MINUTES("Duna", "La Liga")
    assert found["h2h"] is None and found["h2h_why"] == card.NO_MEETINGS
    # A Champions League club's goals with their times give the six periods.
    europe = Fixture("2", None, DUNA, "away", "champions-league", date(2026, 11, 28), None)
    rows = [season._match(date(2026, 10, 1), DUNA, ARCO, "champions-league", result=(2, 1))]
    events = [GoalEvent(rows[0].key, "home", 5, None, "x", None, False, False, None, ()),
              GoalEvent(rows[0].key, "home", 80, None, "y", None, False, False, None, ()),
              GoalEvent(rows[0].key, "away", 50, None, "z", None, False, False, None, ())]
    found = card.card(europe, rows=rows, every=rows, scorers=None, coach=None, h2h=None,
                      events=events, today=date(2026, 11, 27), credits=())
    periods = {p["label"]: (p["goals_for"], p["goals_against"])
               for p in found["goals_by_quarter"]["periods"]}
    assert periods["0–15"] == (1, 0) and periods["76–90+"] == (1, 0)
    assert periods["46–60"] == (0, 1)


# ------------------------------------------------------------------ licence (REC 10.11)


def test_no_reply_carries_a_crest_and_fds_attribution_goes_with_its_facts(site, keyless):
    for client in (site, keyless):
        for path in ("/options", "/pick", "/opponent", "/check?xi=1-2-3-4-5-6-8-10-7-9-11"):
            reply = get(client, path)
            text = reply.text
            assert "crests." not in text and "crest" not in text.lower(), path
            body = reply.json()
            if "credits" in body:
                fd = "football_data_org" in body["credits"]
                assert (body.get("attribution") is not None) == fd, (path, body["credits"])
                if fd:
                    assert body["attribution"] == "Football data provided by the " \
                                                  "Football-Data.org API"


def test_the_builder_writes_nothing_outside_the_process(site, tmp_path, monkeypatch):
    import builtins

    opened = []
    real = builtins.open

    def watch(file, mode="r", *args, **kwargs):
        if any(flag in mode for flag in "wax+"):
            opened.append(str(file))
        return real(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", watch)
    for path in ("/pick", "/pick?preset=recent", "/opponent", "/options"):
        assert get(site, path).status_code == 200
    assert opened == []


def _place_count(place: str) -> int:
    """How many players a place sentence's "level with …" counts (names and "N others")."""
    found = re.search(r"level with (.*?)(?::|$)", place)
    if found is None:
        return 0
    text = found.group(1)
    others = re.search(r"(\d+) others?$", text)
    names = re.split(r", | and ", re.sub(r"(,| and) \d+ others?$", "", text))
    return len([n for n in names if n]) + (int(others.group(1)) if others else 0)


def test_a_tie_counts_every_player_level_with_him(site):
    """R1, V1-A1-03: a tie of five is said as five (three named, the rest counted), equal to
    the position's list."""
    lists = "lists=CB:apps;FB:apps;MF:apps;W:apps;ST:apps"
    body = guarded(get(site, f"/pick?{lists}"))
    checked = 0
    for entry in body["xi"]:
        listed = guarded(get(site, f"/list?{lists}&formation={body['formation']['picked']}"
                                   f"&slot={entry['slot']}"))
        level = next(lv for lv in listed["levels"]
                     if any(p["id"] == entry["player"]["id"] for p in lv["players"]))
        others = len(level["players"]) - 1
        assert _place_count(entry["why"]["place"]) == others, (entry["slot"],
                                                               entry["why"]["place"])
        checked += others > 3
    assert checked, "no tie of more than four on the board"


def test_a_player_marked_unavailable_is_never_level_with_the_pick(site):
    """V1-B2-01: mark the first choice unavailable; no place sentence calls him level, and
    the out clause says where he stood."""
    plain = get(site, "/pick?formation=4-3-3").json()
    lb = next(x for x in plain["xi"] if x["slot"] == "LB")["player"]
    body = guarded(get(site, f"/pick?formation=4-3-3&out={lb['number']}"))
    for entry in body["xi"]:
        place = entry["why"]["place"]
        assert not re.search(rf"level with[^:]*\b{lb['short']}\b", place), place
    taker = next(x for x in body["xi"] if x["slot"] == "LB")
    assert f"{lb['short']}, first here, is marked unavailable" in taker["why"]["place"]


def test_with_the_free_feeds_down_and_wikipedia_up_the_builder_never_blames_wikipedia(
        monkeypatch):
    """V1-A2-04: no key and the free feeds refusing; Wikipedia answers. The article's facts
    stand, so the builder picks against the article's next fixture, or says the fixtures can't
    be read, never "Wikipedia can't be read"."""
    from galactico.match_centre.feed import FeedError

    async def down(self, *args):
        raise FeedError("No league schedules could be loaded for this season.")

    monkeypatch.setattr(OpenFootball, "season", down)
    monkeypatch.setattr(OpenLigaDB, "season", down)
    with TestClient(app_for(None)) as client:
        reply = get(client, "/pick")
        body = reply.json()
        assert say.SQUAD_UNAVAILABLE not in str(body)
        assert reply.status_code == 200 or body["detail"] == say.SCHEDULE_DOWN, body
        if reply.status_code == 200:
            assert body["xi"] and body["fixture"]["opponent"]["short"]
        text = client.get("/lineup/builder", follow_redirects=False).text
        assert "Wikipedia can’t be read" not in text


def test_an_empty_squad_list_has_its_own_sentence(monkeypatch):
    """V1-A1-09: a squad list read with no player is not "Wikipedia can't be read", and the
    page offers no "try again in a minute"."""
    original = wiki.squad_html
    monkeypatch.setattr(wiki, "squad_html", lambda players=None: original([]))
    with TestClient(app_for(world())) as client:
        reply = get(client, "/pick")
        assert reply.status_code == 503
        assert reply.json() == {"detail": say.SQUAD_EMPTY, "state": "unavailable"}
        assert "minute" not in say.SQUAD_EMPTY
        page = client.get("/lineup/builder", follow_redirects=False)
        assert page.status_code == 503 and say.SQUAD_EMPTY in page.text.replace("&#x27;", "’")


def test_the_cards_scorers_line_never_counts_a_match_on_or_after_the_fixtures_day():
    """R9 (V1-A1-02): Ribera are in play today (the invented world's 27 November), and
    another club's fixture is on today's facts: football-data.org's scorers list may already
    count today's goal, so a scorer line added for it changes nothing on the card."""
    def opponent(extra: bool) -> dict:
        w = world()
        if extra:
            ribera = w.squads[v4.RIBERA.id]
            forward = next(p for p in ribera if p.position == "Offence")
            w.scorer_lines["PD"].append(v4.scorer(forward, v4.RIBERA, 2))
        with TestClient(app_for(w)) as client:
            client.portal.call(client.app.state.catalog.teams, "la-liga")
            for _ in range(3):      # the card's reads, warm
                reply = get(client, "/opponent?opponent=90003-ribera")
            assert reply.status_code == 200, reply.text[:200]
            return guarded(reply)

    clean, poisoned = opponent(False), opponent(True)
    assert poisoned["sentences"] == clean["sentences"]
    assert poisoned["scorers"] == clean["scorers"]
    assert clean["scorers"]["why"] == card.SCORERS_LATER
    assert not any(line.startswith("Most Ribera goals") for line in poisoned["sentences"])


def test_read_card_takes_no_goal_event_or_scorer_of_the_fixtures_day():
    """R9 through ``read_card`` itself: a Champions League goal event of a match on the
    fixture's day is never read, and a scorers list is withheld where the club plays on or
    after the day; the card's partial flag is returned."""
    import asyncio
    from dataclasses import replace as changed
    from datetime import date as day_

    from test_builder_facts import ARCO, DUNA, Season

    from galactico.match_centre.builder.facts import Fixture
    from galactico.match_centre.feed import FeedError
    from galactico.match_centre.season.model import Freshness, GoalEvent, View

    season = Season()
    before = season._match(day_(2026, 10, 1), DUNA, ARCO, "champions-league", result=(2, 1))
    later = changed(season._match(day_(2026, 11, 28), DUNA, ARCO, "champions-league",
                                  result=(1, 0)), status="IN_PLAY")
    fixture = Fixture("1", None, DUNA, "home", "champions-league", day_(2026, 11, 28), None)

    def view(value):
        return View(value=value, credits=("football_data_org",),
                    freshness=Freshness(through=None, checked="2026-11-28T10:00:00Z",
                                        lines=(), partial=False), coverage=(), missing=())

    asked: list[str] = []

    class Catalog:
        async def scorers(self, slug):
            asked.append("scorers")
            return view([])

        async def team(self, key, competition=None):
            raise FeedError("not held")

        async def h2h(self, a, b, before):
            raise FeedError("not held")

        async def goals(self, key):
            asked.append(key)
            return view([GoalEvent(key, "home", 10, None, "x", None, False, False, None, ())])

    reads = builder.Reads(today=day_(2026, 11, 28), fd_on=True, europe=[before, later])
    found, partial = asyncio.run(card.read_card(Catalog(), reads, fixture))
    assert later.key not in asked and before.key in asked
    assert "scorers" not in asked        # Duna play on the fixture's day: withheld
    assert found["scorers"]["why"] == card.SCORERS_LATER
    assert partial is True               # the head-to-head and the coach weren't read


def test_the_cards_head_to_head_names_the_seasons_not_read_and_counts_the_rest(site):
    """V1-R-04: where a past season of the meetings is not held, the card names it and says
    its count is of the seasons read; the view's spare cold request reads one past season."""
    first = guarded(get(site, "/opponent"))
    h2h = first["h2h"]
    if h2h is None:
        pytest.skip("no meeting card in this world")
    assert h2h["unread"], h2h
    assert all(line.endswith("aren’t read yet.") for line in h2h["unread"])
    if h2h["meetings"]:
        assert " in the seasons read: " in h2h["sentence"]
    for line in h2h["unread"]:
        assert line in first["sentences"] and scan_labels([line]) == []
    # Each view spends its spare request on one more past season, until all are held.
    for _ in range(4):
        h2h = guarded(get(site, "/opponent"))["h2h"]
        if not h2h["unread"]:
            break
    assert h2h["unread"] == [] and " in the seasons read" not in h2h["sentence"]


def test_a_floor_on_the_fact_a_later_criterion_counts_says_the_count_once(site):
    """Root step V3 (D01): Season use leads with apps~1, then apps. The pick's sentence says
    the floor is met and the count once, never the same count twice."""
    body = get(site, "/pick").json()
    for entry in body["xi"]:
        sentence = entry["why"]["sentence"]
        assert "meets your floor of 1 on appearances in all competitions" in sentence, sentence
        clause = sentence.split(": ", 1)[1].split(". ", 1)[0]
        parts = clause.split("; ")
        assert len(parts) == len(set(parts)), sentence
        assert sum("appearances in all competitions" in part for part in parts) <= 2, sentence


def test_a_floor_that_decides_says_where_the_next_player_stands_on_it(site):
    """V4-01: where a floor decides between the pick and the next player (Season use and
    Recent appearances lead with one, D01), Why says that player is below it, or that his
    count is not known; a floor is a yes or no, so it never compares "meets it to below it"."""
    floors = 0
    for query in ("", "?preset=recent"):
        body = guarded(get(site, "/pick" + query))
        for entry in body["xi"]:
            versus = entry["why"]["versus"]
            sentence = entry["why"]["sentence"]
            assert not re.search(r": (meets it|below it|not known) to ", sentence), sentence
            if versus is None or versus["criterion"] is None:
                continue
            text = versus["sentence"]
            assert not re.search(r"(meets it|below it)", text), text
            if "your floor of" in text:
                floors += 1
                other = versus["player"]["short"]
                assert (text.startswith(f"ahead of {other}, who is below your floor of ")
                        or text.startswith(f"ahead of {other}, whose count for your floor of ")
                        ), text
                assert ":" not in text, text
                assert scan_labels([text]) == []
    assert floors, "no floor decided a pick in this world: the test would guard nothing"
