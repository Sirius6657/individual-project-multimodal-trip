"""Candidate journey generation and transfer feasibility."""

from __future__ import annotations

from .models import Scheme, Segment


def _usable(segment: Segment) -> bool:
    return (
        segment.duration_min is not None
        and segment.price_cny is not None
        and segment.depart_time is not None
        and segment.arrive_time is not None
    )


def required_transfer_minutes(prev_leg: Segment, next_leg: Segment) -> int:
    """Conservative minimum buffer before the next departure."""
    same_place = prev_leg.destination_code == next_leg.origin_code
    if prev_leg.mode == "flight" and next_leg.mode == "flight":
        return 90 if same_place else 180
    if prev_leg.mode == "train" and next_leg.mode == "train":
        return 45 if same_place else 90
    return 90 if same_place else 150


def transfer_wait_minutes(prev_leg: Segment, next_leg: Segment) -> int | None:
    if prev_leg.arrive_time is None or next_leg.depart_time is None:
        return None
    return int((next_leg.depart_time - prev_leg.arrive_time).total_seconds() // 60)


def generate_candidate_schemes(
    segments: list[Segment],
    hubs: list[str] | None = None,
    max_legs: int = 2,
    *,
    origin_city: str | None = None,
    destination_city: str | None = None,
) -> list[tuple[Segment, ...]]:
    """Enumerate direct and one-transfer journeys through route hubs.

    Segments without a known time/price/duration are excluded from candidates.
    Transfer feasibility is checked with a simple, inspectable city/code rule.
    """
    if origin_city is None or destination_city is None:
        raise ValueError("origin_city and destination_city are required")

    usable = [segment for segment in segments if _usable(segment)]
    hub_set = set(hubs or [])

    candidates: list[tuple[Segment, ...]] = [
        (segment,)
        for segment in usable
        if segment.origin == origin_city and segment.destination == destination_city
    ]

    if max_legs >= 2:
        first_legs = [
            segment
            for segment in usable
            if segment.origin == origin_city and segment.destination in hub_set
        ]
        second_legs = [
            segment
            for segment in usable
            if segment.destination == destination_city and segment.origin in hub_set
        ]
        for first in first_legs:
            for second in second_legs:
                if first.destination != second.origin:
                    continue
                wait = transfer_wait_minutes(first, second)
                if wait is None or wait < required_transfer_minutes(first, second):
                    continue
                candidates.append((first, second))

    deduplicated: list[tuple[Segment, ...]] = []
    seen: set[tuple[str, ...]] = set()
    for legs in candidates:
        key = tuple(leg.segment_id for leg in legs)
        if key in seen:
            continue
        seen.add(key)
        deduplicated.append(legs)
    return deduplicated


def build_schemes(route: dict, segments: list[Segment]) -> list[Scheme]:
    """Build :class:`Scheme` objects using the route pack configuration."""
    origin_city = route.get("origin", {}).get("city", "")
    destination_city = route.get("destination", {}).get("city", "")
    hubs = [
        hub.get("city", "")
        for hub in route.get("hubs", [])
        if isinstance(hub, dict) and hub.get("city")
    ]
    candidates = generate_candidate_schemes(
        segments,
        hubs,
        int(route.get("max_legs", 2)),
        origin_city=origin_city,
        destination_city=destination_city,
    )

    schemes: list[Scheme] = []
    for index, legs in enumerate(candidates, start=1):
        waits = [
            transfer_wait_minutes(first, second)
            for first, second in zip(legs, legs[1:])
        ]
        wait_total = sum(wait or 0 for wait in waits)
        schemes.append(
            Scheme(
                scheme_id=f"S{index:03d}",
                legs=tuple(legs),
                transfer_buffer_min=wait_total if len(legs) > 1 else None,
            )
        )
    return schemes
