"""The season pages' views: one module per page group (PLAN 3.1), each with its ``router``.

A view never reads a source: it asks the catalogue the season routes were built with
(``season(request).catalog``), composes one object that feeds both its JSON reply and its
markup (the sentence, the numbers and the order are one object, M-02), and answers through
``http`` (the lifetime of its state) and ``markup`` (the shared components). A view routes
only its own namespace (PLAN 3.7) and never an archive address.

The modules and the waves that build them:

- ``matches``: the Matches page and its fragments (P1-A);
- ``competitions``: Leagues and Competition (P1-B);
- ``match``: Match (P2-A);
- ``team``: Team and the Real Madrid page (P2-B);
- ``player``: Player (P3-A);
- ``search``: Search (P3-A);
- ``following``: Following and the matchday squad (P3-B).

``season_router`` includes each module's ``router`` with a dependency that binds this app's
season context to the request (``request.state.season``), so a view module keeps one
``router`` at module level and still reads the catalogue of the app that serves it.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from ..catalog import Catalog
from ..markup import NO_LINKS, Links

__all__ = ["Season", "season", "links", "GROUPS"]

GROUPS = ("matches", "competitions", "match", "team", "player", "search", "following")
"""The view modules, in the order the season router includes them."""


@dataclass(frozen=True)
class Season:
    """What a view reads besides the request: the app's catalogue, whether the private feed
    is mounted (then nothing is kept by a CDN), and which entity pages the app serves."""

    catalog: Catalog
    private: bool
    links: Links = NO_LINKS


def season(request: Request) -> Season:
    """The season context the router bound to ``request``."""
    found = getattr(request.state, "season", None)
    if not isinstance(found, Season):
        raise RuntimeError("a season view was reached outside the season router")
    return found


def links(request: Request) -> Links:
    """The entity pages the app serving ``request`` answers (``season(request).links``)."""
    return season(request).links
