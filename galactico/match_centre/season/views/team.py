"""The season view of Team (`/teams/{key}`) and the Real Madrid club page, their JSON and panels
(PR 6.5).

Owned by wave P2-B, which builds it; until then its router answers nothing, and an address
in its namespace gets the designed 404 of that namespace (``errors``).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
