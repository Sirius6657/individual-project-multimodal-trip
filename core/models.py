"""Domain models shared by loading, candidate generation, and scoring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class Segment:
    """One transport leg, for example one flight or one train ride."""

    segment_id: str
    origin: str
    origin_code: str
    origin_type: str
    origin_name: str = ""
    origin_term: str = ""
    destination: str = ""
    destination_code: str = ""
    destination_type: str = ""
    destination_name: str = ""
    destination_term: str = ""
    mode: str = ""
    carrier: str = ""
    service_no: str = ""
    travel_date: str = ""
    depart_time: Optional[datetime] = None
    arrive_time: Optional[datetime] = None
    duration_min: Optional[int] = None
    price_cny: Optional[float] = None
    source: str = ""
    source_url: str = ""
    collected_at: Optional[datetime] = None
    notes: str = ""
    journey_type: str = ""

    @property
    def price_known(self) -> bool:
        return self.price_cny is not None


@dataclass(frozen=True)
class Scheme:
    """A candidate journey made of one or more segments."""

    scheme_id: str
    legs: tuple[Segment, ...]
    transfer_buffer_min: Optional[int] = None

    @property
    def total_price_cny(self) -> Optional[float]:
        if not self.legs or any(leg.price_cny is None for leg in self.legs):
            return None
        return sum(leg.price_cny for leg in self.legs if leg.price_cny is not None)

    @property
    def total_duration_min(self) -> Optional[int]:
        if not self.legs or any(leg.duration_min is None for leg in self.legs):
            return None
        total = sum(leg.duration_min for leg in self.legs if leg.duration_min is not None)
        return total + (self.transfer_buffer_min or 0)


@dataclass(frozen=True)
class UserProfile:
    """User constraints used by the decision layer."""

    travel_date: str
    budget_cny: Optional[float] = None
    time_value_cny_per_hour: Optional[float] = None
    max_transfers: int = 1
