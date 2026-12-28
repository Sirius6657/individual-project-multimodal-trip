"""Candidate journey generation.

The first implementation will enumerate direct journeys and one-transfer
journeys through the hubs declared in ``route.json``.
"""

from __future__ import annotations

from .models import Segment


def generate_candidate_schemes(
    segments: list[Segment],
    hubs: list[str] | None = None,
    max_legs: int = 2,
) -> list[tuple[Segment, ...]]:
    """Generate candidate leg sequences for the route pack.

    TODO: connect legs by city/airport/station, enforce time ordering and
    transfer buffers, and prune duplicate or implausible candidates.
    """
    raise NotImplementedError("Candidate generation will be implemented after data ingestion.")
