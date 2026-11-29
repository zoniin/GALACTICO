"""The season view of the Matches page (`/`, `/match-centre`), its day panel and its in-play
fragment (PR 6.1).

Owned by wave P1-A, which builds it; until then its router answers nothing, and an address
in its namespace gets the designed 404 of that namespace (``errors``).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
