"""The season view of Search (`/search`) and its suggestions panel (PR 6.7).

Owned by wave P3-A, which builds it; until then its router answers nothing, and an address
in its namespace gets the designed 404 of that namespace (``errors``).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
