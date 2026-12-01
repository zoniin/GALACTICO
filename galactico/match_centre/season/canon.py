"""One address per view: the season pages' permanent redirects (PLATFORM 5.3, PR 3.3).

Every redirect here is a 308: permanent, so the CDN and the browser may keep it, and keeping
the method. Each view has one canonical address, so a crowd of spellings never multiplies the
CDN's copies (and its request count) and a shared link always reads the same:

- ``/matches`` goes to ``/``; ``/teams`` to ``/search?type=club``; ``/players`` to
  ``/search?type=player`` (``FIXED``), each keeping the query it was asked with, and each
  only once its page is served;
- a season page's address with a trailing ``/`` goes to the address without it (``SLASHED``);
- a key spelled out of the grammar (upper case, accents, underscores, spaces) goes to its
  folded spelling (``spelling``); a key whose entity the catalogue resolved under another key
  (a numeric-only id, a slug-only key once the id is known, a stale slug) goes to the entity's
  key (``settle``);
- a legacy board id (``es.1-2026-<hash16>``) goes to the numeric match key once the crosswalk
  has joined it to a football-data.org match (``legacy_target``); without a key it stays the
  match's address;
- the search's ``q`` goes to its normal form: trimmed, its spaces collapsed, case-folded and
  60 characters at most, with ``type`` among four (``search_query``); an id list (the Following
  page's shared view, its panel) goes to its ids deduplicated, sorted and 30 at most
  (``id_list``), so the browser never sorts (R10).

The routes for the fixed and slashed addresses are ``router()``; the views call the rest. No
address here is an archive page's (``/match``, ``/player``, ``/xi``, ``/squad``,
``/transfer``), which keep every address they have (R13).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from .keys import KEY, legacy, parse, slugify
from .model import Match

__all__ = [
    "FIXED", "SLASHED", "ENTITY_PREFIXES", "SEARCH_TYPES", "SEARCH_ALIASES", "Q_LIMIT",
    "ID_LIMIT", "REDIRECT_LIFETIME", "PRIVATE_LIFETIME", "TEMPORARY_LIFETIME", "permanent",
    "temporary", "flips", "spelling", "settle",
    "legacy_target", "search_q", "search_type", "search_query", "id_list", "router",
]

FIXED: Mapping[str, tuple[str, Mapping[str, str]]] = {
    "/matches": ("/", {}),
    "/teams": ("/search", {"type": "club"}),
    "/players": ("/search", {"type": "player"}),
}
"""Index addresses with no page of their own -> (the page, the query it adds)."""

ENTITY_PREFIXES = ("/matches/", "/competitions/", "/teams/", "/players/")
"""The entity pages' namespaces: ``<prefix><key>``."""

SLASHED = ("/competitions", "/search", "/following", "/lineup/builder")
"""The season index pages: each answers ``<path>/`` with a 308 to ``<path>``."""

SEARCH_TYPES = ("all", "club", "player", "competition")
SEARCH_ALIASES = {"team": "club", "teams": "club", "clubs": "club", "players": "player",
                  "competitions": "competition"}
Q_LIMIT = 60
ID_LIMIT = 30

REDIRECT_LIFETIME = {"Cache-Control": "max-age=300",
                     "Vercel-CDN-Cache-Control": "s-maxage=3600, stale-if-error=86400"}
"""A redirect's lifetime: an hour on the CDN, five minutes in a browser (a 308 is permanent,
but a key's entity can be joined later, so it is not kept for good)."""
PRIVATE_LIFETIME = {"Cache-Control": "no-store"}
TEMPORARY_LIFETIME = {"Cache-Control": "no-store"}
"""A hop whose target depends on football-data.org's state: kept by no one (V1-A2-02)."""
"""A redirect where the private feed is mounted: nothing is kept, and no CDN header goes out
(PLAN 3.6, as ``http.lifetime`` with ``private``)."""


def _query(params: Iterable[tuple[str, str]]) -> str:
    pairs = list(params)
    return f"?{urlencode(pairs)}" if pairs else ""


def permanent(path: str, params: Iterable[tuple[str, str]] = (), *,
              private: bool = False) -> RedirectResponse:
    """A 308 to ``path`` with the query ``params`` (pairs, in order); never kept where the
    private feed is mounted (``private``)."""
    return RedirectResponse(path + _query(params), status_code=308,
                            headers=PRIVATE_LIFETIME if private else REDIRECT_LIFETIME)


def _asked(request: Request) -> list[tuple[str, str]]:
    return list(request.query_params.multi_items())


# ------------------------------------------------------------------ keys


def spelling(key: str) -> str | None:
    """The canonical spelling of a key asked for, where it differs: "Real_Madrid" is
    ``real-madrid``, "86-Real-Madrid" is ``86-real-madrid``, an upper-case board id is its
    lower-case form. ``None`` where the key is already spelled as the grammar writes it, or
    where folding leaves nothing the grammar accepts (the view then answers 404)."""
    if not isinstance(key, str) or KEY.fullmatch(key) or legacy(key):
        return None
    if "." in key:
        lowered = key.lower()
        return lowered if legacy(lowered) else None
    folded = slugify(key)
    return folded if folded and KEY.fullmatch(folded) and folded != key else None


def temporary(path: str, params: Iterable[tuple[str, str]] = ()) -> RedirectResponse:
    """A 307 to ``path`` that nothing keeps (``no-store``, no CDN header): a hop whose target
    depends on whether football-data.org answers, which may flip (V1-A2-02)."""
    return RedirectResponse(path + _query(params), status_code=307, headers=TEMPORARY_LIFETIME)


def flips(asked: str, canonical: str) -> bool:
    """Whether a hop between two keys of one entity goes between a football-data.org key and
    a slug key (or between two football-data.org ids): its direction depends on the source's
    state, so it is never permanent. A spelling fix keeps its id and never flips."""
    return _fd_of(asked) != _fd_of(canonical) or parse(asked) is None or (
        parse(canonical) is None)


def _fd_of(key: str) -> int | None:
    """A key's football-data.org id: its leading digits, or the key itself when digits alone
    (``/teams/86``, which the views read as that id)."""
    found = parse(key)
    if found is None:
        return None
    if found.fd_id is None and found.slug.isdigit():
        return int(found.slug)
    return found.fd_id


def settle(request: Request, prefix: str, asked: str, canonical: str, *,
           private: bool = False) -> RedirectResponse | None:
    """The redirect to the entity's own key ``canonical`` where the address asked for another
    (``prefix`` is the page's namespace, ``/teams/``), keeping the query; ``None`` where the
    address is the canonical one. A hop between a football-data.org key and a slug key is a
    307 no one keeps (``temporary``); a spelling fix stays a 308."""
    if prefix not in ENTITY_PREFIXES:
        raise ValueError(f"{prefix!r} is not an entity namespace")
    if asked == canonical:
        return None
    if flips(asked, canonical):
        return temporary(prefix + canonical, _asked(request))
    return permanent(prefix + canonical, _asked(request), private=private)


def legacy_target(asked: str, match: Match) -> str | None:
    """The numeric key a legacy board id goes to, once the crosswalk joined it to a
    football-data.org match (the catalogue adds the board id to that match's
    ``legacy_keys``); ``None`` otherwise, where the board id stays the match's address."""
    if legacy(asked) is None or match.fd_id is None or asked not in match.legacy_keys:
        return None
    return match.key if match.key != asked else None


# ------------------------------------------------------------------ queries


def search_q(q: str | None) -> str:
    """The search's normal form of ``q``: spaces collapsed, case-folded, trimmed, at most
    ``Q_LIMIT`` characters."""
    return " ".join((q or "").split()).casefold()[:Q_LIMIT].strip()


def search_type(value: str | None) -> str:
    """One of ``SEARCH_TYPES``: an alias (``team``) becomes its type, anything else ``all``."""
    found = (value or "all").strip().casefold()
    found = SEARCH_ALIASES.get(found, found)
    return found if found in SEARCH_TYPES else "all"


def search_query(params: Mapping[str, str]) -> list[tuple[str, str]]:
    """The search address's canonical query: ``q`` (where not empty), then ``type`` (where not
    ``all``); any other parameter is dropped."""
    pairs = []
    q = search_q(params.get("q"))
    if q:
        pairs.append(("q", q))
    kind = search_type(params.get("type"))
    if kind != "all":
        pairs.append(("type", kind))
    return pairs


def id_list(values: Iterable[str], *, limit: int = ID_LIMIT) -> list[str]:
    """Ids from query values (each may hold several, comma-separated): those the key grammar
    accepts, each once, numbers first in numeric order, then the rest in text order, at most
    ``limit``. The Following page's shared view and its panel canonicalise to this."""
    seen: dict[str, None] = {}
    for value in values:
        for item in str(value).split(","):
            item = item.strip()
            if item and KEY.fullmatch(item):
                seen.setdefault(item, None)
    ordered = sorted(seen, key=lambda item: (0, int(item), "") if item.isdigit()
                     else (1, 0, item))
    return ordered[:limit]


# ------------------------------------------------------------------ the routes


def router(served: Callable[[str], bool] = lambda path: True, *,
           private: bool = False) -> APIRouter:
    """The fixed redirects and the slashed ones, each only to a page ``served`` says the app
    answers (``served(path)`` for an index path, ``served(prefix + "{key}")`` for an entity
    namespace); ``/matches`` always, since ``/`` is the front door of both apps. A redirect to
    a page no route answers would only lead to a 404 (``/teams`` before Search is served), or
    loop with Starlette's own slash redirect (``/teams/x`` to ``/teams/x/`` and back), so none
    is registered. ``private``: the private feed is mounted, and no redirect is kept."""
    routes = APIRouter()

    def fixed(path: str):
        target, adds = FIXED[path]

        async def redirect(request: Request) -> RedirectResponse:
            asked = _asked(request)
            if target == "/search":
                merged = dict(asked) | dict(adds)
                return permanent(target, search_query(merged), private=private)
            return permanent(target, asked, private=private)

        return redirect

    for path, (target, _) in FIXED.items():
        if target != "/" and not served(target):
            continue
        routes.add_api_route(path, fixed(path), methods=["GET", "HEAD"],
                             include_in_schema=False)
        routes.add_api_route(path + "/", fixed(path), methods=["GET", "HEAD"],
                             include_in_schema=False)

    def slashed(path: str):
        async def redirect(request: Request) -> RedirectResponse:
            return permanent(path, _asked(request), private=private)

        return redirect

    for path in SLASHED:
        if served(path):
            routes.add_api_route(path + "/", slashed(path), methods=["GET", "HEAD"],
                                 include_in_schema=False)

    async def entity_slash(request: Request) -> RedirectResponse:
        # "/teams/86-real-madrid/" -> "/teams/86-real-madrid"; the view canonicalises the key.
        return permanent(request.url.path.rstrip("/"), _asked(request), private=private)

    for prefix in ENTITY_PREFIXES:
        if served(prefix + "{key}"):
            routes.add_api_route(prefix + "{key}/", entity_slash, methods=["GET", "HEAD"],
                                 include_in_schema=False)
    return routes
