"""The Real Madrid lineup builder (PLAN Phase L, REC): an XI picked from criteria the reader
orders, explained per pick, with no score, rating or combined number per player (R1a).

- ``criteria``: the catalogue, the presets, the families, the position vocabulary and the
  token grammar of a link's ``lists`` (configuration, reviewed like ``CLUB_NAMES``).
- ``assign``: each position's list and levels, the exact assignment, its tie rules, the tied
  alternatives, membership across them, and conflicts.

Hosted-safe: these modules import only the standard library, ``..studio`` and each other
(PLAN 3.1).
"""
