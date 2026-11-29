"""The season view of Following (`/following`) and its panel, and the matchday squad (PR 6.8,
6.2).

Owned by wave P3-B, which builds it; until then its router answers nothing, and an address
in its namespace gets the designed 404 of that namespace (``errors``).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
