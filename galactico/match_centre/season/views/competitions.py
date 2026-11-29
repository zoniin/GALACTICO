"""The season view of Leagues (`/competitions`) and Competition (`/competitions/{slug}`), their
JSON and panels (PR 6.3, 6.4).

Owned by wave P1-B, which builds it; until then its router answers nothing, and an address
in its namespace gets the designed 404 of that namespace (``errors``).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
