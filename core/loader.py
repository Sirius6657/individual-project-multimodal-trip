"""Load a versioned route pack from the data directory."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .models import Segment

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROUTE_DIR = ROOT / "data" / "routes" / "shenyang_chengdu"


@dataclass(frozen=True)
class RoutePack:
    route: dict[str, Any]
    segments: list[Segment]
    price_reference: list[dict[str, str]]
    forum_notes: list[dict[str, str]]


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _parse_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_float(value: Optional[str]) -> Optional[float]:
    if value is None or not value.strip():
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _parse_int(value: Optional[str]) -> Optional[int]:
    if value is None or not value.strip():
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def load_segments(path: Path) -> list[Segment]:
    segments: list[Segment] = []
    for row in _read_csv(path):
        if not row.get("segment_id"):
            continue
        segments.append(
            Segment(
                segment_id=row["segment_id"].strip(),
                origin=row.get("origin", "").strip(),
                origin_code=row.get("origin_code", "").strip(),
                origin_type=row.get("origin_type", "").strip(),
                origin_name=row.get("origin_name", "").strip(),
                origin_term=row.get("origin_term", "").strip(),
                destination=row.get("destination", "").strip(),
                destination_code=row.get("destination_code", "").strip(),
                destination_type=row.get("destination_type", "").strip(),
                destination_name=row.get("destination_name", "").strip(),
                destination_term=row.get("destination_term", "").strip(),
                mode=row.get("mode", "").strip(),
                carrier=row.get("carrier", "").strip(),
                service_no=row.get("service_no", "").strip(),
                travel_date=row.get("travel_date", "").strip(),
                depart_time=_parse_datetime(row.get("depart_time")),
                arrive_time=_parse_datetime(row.get("arrive_time")),
                duration_min=_parse_int(row.get("duration_min")),
                price_cny=_parse_float(row.get("price_cny")),
                source=row.get("source", "").strip(),
                source_url=row.get("source_url", "").strip(),
                collected_at=_parse_datetime(row.get("collected_at")),
                notes=row.get("notes", "").strip(),
                journey_type=row.get("journey_type", "").strip(),
            )
        )
    return segments


def load_route_pack(route_dir: Path = DEFAULT_ROUTE_DIR) -> RoutePack:
    route_dir = Path(route_dir)
    route_path = route_dir / "route.json"
    if not route_path.exists():
        raise FileNotFoundError(f"Route metadata not found: {route_path}")
    with route_path.open("r", encoding="utf-8") as handle:
        route = json.load(handle)
    return RoutePack(
        route=route,
        segments=load_segments(route_dir / "segments.csv"),
        price_reference=_read_csv(route_dir / "price_reference.csv"),
        forum_notes=_read_csv(route_dir / "forum_notes.csv"),
    )
