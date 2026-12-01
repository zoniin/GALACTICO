"""A player's infobox: every listed position in order, his date of birth, his caps (gated).

Each test targets one way the infobox facts could mislead:

- positions out of the order listed, or a first position other than the one the Lineup
  already reads (``studio.first_position``);
- a blank or unreadable caps field served as 0 (R8), a loan not marked, a stamp misread;
- a batched reply's normalised or redirected title not followed back to the one asked for;
- a request without the agent or ``maxlag``, a rate-limited batch that is not retried article
  by article, or a second request for what is kept a day.

Every article here is built by ``season_wiki.infobox`` (invented players, R7).
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
import season_wiki as wiki

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.match_centre.season import infobox as ib
from galactico.match_centre.season.model import to_json
from galactico.match_centre.studio import AGENT, first_position

BACK = ("[[Defender (association football)#Full-back|Left-back]], "
        "[[Defender (association football)#Centre-back|centre-back]]")


def article(position=BACK, **kwargs) -> str:
    return wiki.infobox(name="Test Lateral", position=position, born=(1999, 1, 21), **kwargs)


@pytest.mark.parametrize("position, listed", [
    (BACK, ("Left-back", "Centre-back")),
    ("[[Winger (association football)|Winger]] / [[Forward (association football)|forward]]",
     ("Winger", "Forward")),
    ("[[Midfielder#Defensive|Defensive midfielder]]<ref>{{cite web|title=x}}</ref> or "
     "[[Midfielder#Central|central midfielder]]", ("Defensive midfielder", "Central midfielder")),
    ("{{hlist|[[Centre-back]]|[[Right-back]]}}", ("Centre-back", "Right-back")),
    ("{{plainlist|\n* [[Striker]]\n* [[Winger]]\n}}", ("Striker", "Winger")),
    ("[[Goalkeeper (association football)|Goalkeeper]]", ("Goalkeeper",)),
])
def test_every_listed_position_in_order_the_first_as_the_lineup_reads_it(position, listed):
    text = article(position)
    assert ib.positions(text) == listed
    first = first_position(text)
    if "{{hlist" not in position and "{{plainlist" not in position:
        assert ib.positions(text)[0] == first
    else:
        # The Lineup's reader takes one line and drops templates: a list template gives it
        # nothing, or over several lines the template's opening, which is no position. This
        # reads the list.
        assert first in (None, "{{plainlist|")


def test_no_position_field_is_no_position():
    assert ib.positions(wiki.infobox(name="X", position=None, born=None)) == ()
    assert ib.positions("no infobox at all") == ()


def test_birth_date_caps_and_stamps_are_read_as_listed_and_missing_stays_missing():
    text = article(clubs=[("2016–2018", "[[Ribera UD|Ribera]]", 41, 2),
                          ("2018–", "[[Real Madrid CF|Real Madrid]]", 120, "?"),
                          ("2019–2020", "→ [[Norte CF|Norte]] (loan)", None, None)],
                   national=[("2019–", "[[Testland national football team|Testland]]", 33, 1)],
                   club_update="24 November 2026", nationalteam_update="18 November 2026")
    box = ib.parse_infobox("Test_Lateral", text)
    assert box.title == "Test Lateral" and box.born == "1999-01-21"
    assert box.positions == ("Left-back", "Centre-back")
    assert [(s.years, s.team, s.caps, s.goals, s.loan) for s in box.clubs] == [
        ("2016–2018", "Ribera", 41, 2, False),
        ("2018–", "Real Madrid", 120, None, False),    # "?" is not a count
        ("2019–2020", "Norte (loan)", None, None, True)]  # blank caps stay blank
    assert [(s.team, s.caps, s.goals) for s in box.national] == [("Testland", 33, 1)]
    assert (box.club_update, box.nationalteam_update) == ("2026-11-24", "2026-11-18")
    bare = ib.parse_infobox("X", wiki.infobox(name="X", position=None, born=None))
    assert (bare.born, bare.clubs, bare.national, bare.club_update) == (None, (), (), None)
    assert ib.parse_infobox("X", "no infobox") is None
    assert ib.birth_date("{{Infobox football biography\n| birth_date = 14 March 1996\n}}") == (
        "1996-03-14")
    data = to_json(box)
    assert banned_key_paths(data, parts=BANNED_KEY_PARTS) == []
    assert scan_labels(data, keys=False) == []


def test_both_spellings_of_the_parameters_read_the_same_and_a_signed_stamp_its_day():
    # Current articles write national_team1, national_caps1 and club_update, and stamp the
    # counts with a signature ("22:03, 21 November 2026 (UTC)"); older ones nationalteam1
    # and club-update with a date. Both read alike (D4-B probe 6).
    rows = dict(clubs=[("2016–", "[[Ribera UD|Ribera]]", 41, 2)],
                national=[("2019–", "[[Testland national football team|Testland]]", 33, 1)])
    old = ib.parse_infobox("Test_Lateral", article(
        **rows, club_update="21 November 2026", nationalteam_update="18 November 2026"))
    new = ib.parse_infobox("Test_Lateral", article(
        **rows, underscores=True, club_update="22:03, 21 November 2026 (UTC)",
        nationalteam_update="09:15, 18 November 2026 (UTC)"))
    assert "national_team1" in article(**rows, underscores=True)
    assert new == old
    assert [(s.team, s.caps, s.goals) for s in new.national] == [("Testland", 33, 1)]
    assert (new.club_update, new.nationalteam_update) == ("2026-11-21", "2026-11-18")
    # A signature that is not a stamp of a day, or a time alone, is no date (R8).
    for text in ("22:03 (UTC)", "22:03, sometime (UTC)", "22:03, 21 November 2026"):
        assert ib.parse_infobox("X", wiki.infobox(name="X", position=None, born=None,
                                                  club_update=text)).club_update is None, text
    # Where one infobox writes a parameter under both spellings, the first non-blank reads.
    both = ("{{Infobox football biography\n| club-update = \n| club_update = 3 May 2026\n"
            "| clubupdate = 4 May 2026\n}}")
    assert ib.parse_infobox("X", both).club_update == "2026-05-03"


class Upstream:
    def __init__(self, texts: dict[str, str | None], *, status: int = 200, **reply):
        self.texts, self.status, self.reply = texts, status, reply
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/w/index.php":
            text = self.texts.get(request.url.params["title"])
            return httpx.Response(200, text=text) if text else httpx.Response(404)
        if self.status != 200:
            return httpx.Response(self.status, text=wiki.RATE_LIMITED)
        titles = request.url.params["titles"].split("|")
        normalized = dict(self.reply.get("normalized", ()))
        redirects = dict(self.reply.get("redirects", ()))
        pages = {}
        for title in titles:
            shown = redirects.get(normalized.get(title, title), normalized.get(title, title))
            pages[shown] = self.texts.get(title)
        return httpx.Response(200, json=wiki.articles_reply(
            pages, normalized=[(a, b) for a, b in normalized.items() if a in titles],
            redirects=[(a, b) for a, b in redirects.items()]))


def test_one_batched_request_followed_back_to_the_titles_asked_and_kept_a_day():
    texts = {"Test Lateral": article(), "Kai Delantero": article("[[Striker]]"),
             "Missing Player": None}
    upstream = Upstream(texts, redirects=[("Kai Delantero", "Kai Delantero (footballer)")])
    boxes = ib.Infoboxes(transport=httpx.MockTransport(upstream))
    found = asyncio.run(boxes.read(["Test_Lateral", "Kai Delantero", "Missing Player"]))
    assert set(found) == {"Test Lateral", "Kai Delantero"}
    assert found["Kai Delantero"].positions == ("Striker",)
    (request,) = upstream.requests
    assert dict(request.url.params) == {
        "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
        "format": "json", "formatversion": "2", "redirects": "1",
        "titles": "Kai Delantero|Missing Player|Test Lateral", "maxlag": "5"}
    assert request.headers["user-agent"] == AGENT["User-Agent"]
    asyncio.run(boxes.read(["Kai Delantero", "Test Lateral", "Missing Player"]))
    assert len(upstream.requests) == 1


@pytest.mark.parametrize("status", [429, 503])
def test_a_rate_limited_batch_is_not_read_article_by_article(status):
    """Re-pinned in wave V2 (N-G07, V1-A2-10, V1-R-11): a 429 or a 5xx is Wikipedia asking
    this site to wait, so the batch is not asked again article by article through
    ``index.php?action=raw``: no article is read this time, and the batch is held."""
    texts = {"Test Lateral": article(), "Kai Delantero": article("[[Striker]]")}
    upstream = Upstream(texts, status=status)
    boxes = ib.Infoboxes(transport=httpx.MockTransport(upstream))
    found = asyncio.run(boxes.read(["Test Lateral", "Kai Delantero"]))
    assert found == {}
    assert [r.url.path for r in upstream.requests] == ["/w/api.php"]
    assert all(r.headers["user-agent"] == AGENT["User-Agent"] for r in upstream.requests)
    asyncio.run(boxes.read(["Test Lateral", "Kai Delantero"]))
    assert len(upstream.requests) == 1, "held, not asked again at once"


def test_an_unusable_batch_reply_is_read_article_by_article():
    """The raw fallback stays for a 200 whose body can't be used."""
    texts = {"Test Lateral": article(), "Kai Delantero": article("[[Striker]]")}
    upstream = Upstream(texts)

    def broken(request):
        if request.url.path == "/w/index.php":
            return upstream(request)
        upstream.requests.append(request)
        return httpx.Response(200, text="not json")

    found = asyncio.run(ib.Infoboxes(transport=httpx.MockTransport(broken)).read(
        ["Test Lateral", "Kai Delantero"]))
    assert set(found) == {"Test Lateral", "Kai Delantero"}
    raw = [r for r in upstream.requests if r.url.path == "/w/index.php"]
    assert sorted(r.url.params["title"] for r in raw) == ["Kai Delantero", "Test Lateral"]


def test_no_readable_article_is_an_empty_answer_and_batches_hold_fifty():
    upstream = Upstream({}, status=503)
    assert asyncio.run(ib.Infoboxes(transport=httpx.MockTransport(upstream)).read(["A"])) == {}
    texts = {f"Player {n}": article() for n in range(60)}
    upstream = Upstream(texts)
    found = asyncio.run(ib.Infoboxes(transport=httpx.MockTransport(upstream)).read(list(texts)))
    assert len(found) == 60
    assert [len(r.url.params["titles"].split("|")) for r in upstream.requests] == [50, 10]


def test_the_hosted_guard_runs_before_any_request(monkeypatch):
    asked = []
    monkeypatch.setattr(ib, "assert_may_host", lambda provider: asked.append(provider))
    upstream = Upstream({"Test Lateral": article()})
    asyncio.run(ib.Infoboxes(transport=httpx.MockTransport(upstream)).read(["Test Lateral"]))
    assert asked == ["wikipedia"]
    assert "crests.football-data.org" not in json.dumps([r.url.params.get("titles")
                                                         for r in upstream.requests])


def test_a_warm_read_parses_no_article_again(monkeypatch):
    """V1-R-01: 26 squad articles of about 150 KB each; the first read parses each once, a
    warm read parses none and answers in well under a tenth of a second."""
    import time

    filler = "\n".join(f"Paragraph {n}: " + "text of the article " * 40 for n in range(190))
    texts = {f"Player {n:02d}": article("[[Striker]]") + "\n" + filler for n in range(26)}
    assert all(len(t) > 150_000 for t in texts.values())
    upstream = Upstream(texts)
    boxes = ib.Infoboxes(transport=httpx.MockTransport(upstream))
    ib._parsed.cache_clear()
    calls = []
    original = ib.parse_infobox
    monkeypatch.setattr(ib, "parse_infobox", lambda *a: (calls.append(a[0]), original(*a))[1])
    first = asyncio.run(boxes.read(list(texts)))
    assert len(first) == 26 and len(calls) == 26
    calls.clear()
    started = time.perf_counter()
    again = asyncio.run(boxes.read(list(texts)))
    took = time.perf_counter() - started
    assert again == first and calls == []
    assert took < 0.1, took
    assert len(upstream.requests) == 1
