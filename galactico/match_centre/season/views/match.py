"""The season view of Match (`/matches/{key}`), its JSON, panel and in-play fragment (PR 6.2).

Owned by wave P2-A, which builds it; until then its router answers nothing, and an address
in its namespace gets the designed 404 of that namespace (``errors``).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
