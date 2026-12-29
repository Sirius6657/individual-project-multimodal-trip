"""Normalize FlyAI raw JSON snapshots into one route-pack CSV.

Flights keep direct journeys only.  Trains keep both direct and transfer
journeys; a transfer rail journey is stored as one rail leg with its internal
segments described in ``notes``. Missing prices stay empty; no value is
invented.
"""

from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTE_DIR = ROOT / "data" / "routes" / "shenyang_chengdu"
RAW_DIR = ROUTE_DIR / "raw"
SEGMENTS_PATH = ROUTE_DIR / "segments.csv"
MANIFEST_PATH = ROUTE_DIR / "collection_manifest.json"

FIELDS = [
    "segment_id",
    "travel_date",
    "origin",
    "origin_code",
    "origin_type",
    "origin_name",
    "origin_term",
    "destination",
    "destination_code",
    "destination_type",
    "destination_name",
    "destination_term",
    "mode",
    "carrier",
    "service_no",
    "depart_time",
    "arrive_time",
    "duration_min",
    "price_cny",
    "source",
    "source_url",
    "collected_at",
    "notes",
    "journey_type",
]


def _number(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    try:
        return f"{float(text):.2f}"
    except ValueError:
        return text


def _collected_at(path: Path) -> str:
    return datetime.fromtimestamp(os.path.getmtime(path)).astimezone().isoformat(timespec="seconds")


def _direct_segment(data: dict) -> dict | None:
    for item in (data.get("data") or {}).get("itemList") or []:
        journeys = item.get("journeys") or []
        if not journeys:
            continue
        journey = journeys[0]
        segments = journey.get("segments") or []
        if journey.get("journeyType") != "直达" or len(segments) != 1:
            continue
        price = item.get("ticketPrice", item.get("price"))
        return {
            "segment": segments[0],
            "price": price,
            "jump_url": item.get("jumpUrl", ""),
            "raw_item": item,
        }
    return None


def normalize() -> int:
    rows: list[dict[str, str]] = []
    manifest_queries: list[dict] = []

    for path in sorted(RAW_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        kind = "flight" if "_flight_" in path.name else "train"
        items = (data.get("data") or {}).get("itemList") or []
        raw_matches = re.findall(r"([A-Z]{3})_([A-Z]{3})", path.name)
        route_code = raw_matches[0] if raw_matches else ("", "")
        date_match = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
        file_travel_date = date_match.group(1) if date_match else ""
        collected_at = _collected_at(path)
        kept = 0
        for item in items:
            journeys = item.get("journeys") or []
            if not journeys:
                continue
            journey = journeys[0]
            segments = journey.get("segments") or []
            journey_type = str(journey.get("journeyType") or "")
            mode = "flight" if kind == "flight" else "train"
            if mode == "flight":
                if journey_type != "直达" or len(segments) != 1:
                    continue
                seg = segments[0]
                first = last = seg
            elif journey_type == "直达" and len(segments) == 1:
                first = last = segments[0]
            elif journey_type == "中转" and len(segments) >= 2:
                first, last = segments[0], segments[-1]
            else:
                continue
            travel_date = str(first.get("depDateTime", ""))[:10] or file_travel_date
            price = item.get("ticketPrice", item.get("price"))
            if price is None:
                price = ""
            if journey_type == "中转":
                service_no = " + ".join(
                    str(seg.get("marketingTransportNo", "")) for seg in segments
                )
                carrier = " → ".join(
                    str(seg.get("marketingTransportName", "")) for seg in segments
                )
                duration_min = str(
                    item.get("totalDuration", journey.get("totalDuration", ""))
                ).strip()
                detail = "；".join(
                    f"{seg.get('marketingTransportNo', '')} "
                    f"{seg.get('depStationName', '')} "
                    f"{str(seg.get('depDateTime', ''))[5:16]} → "
                    f"{seg.get('arrStationName', '')} "
                    f"{str(seg.get('arrDateTime', ''))[5:16]}"
                    for seg in segments
                )
                notes = (
                    f"内部换乘：{detail}；"
                    f"座位：{first.get('seatClassName', '')}"
                )
            else:
                service_no = str(first.get("marketingTransportNo", ""))
                carrier = str(first.get("marketingTransportName", ""))
                duration_min = str(first.get("duration", "")).strip()
                notes = (
                    f"seat={first.get('seatClassName', '')}; "
                    f"raw_file={path.name}"
                )
            rows.append(
                {
                    "segment_id": f"{'F' if mode == 'flight' else 'T'}-{travel_date.replace('-', '') or 'undated'}-{len(rows) + 1:03d}",
                    "travel_date": travel_date,
                    "origin": first.get("depCityName", ""),
                    "origin_code": first.get("depStationCode", ""),
                    "origin_type": "airport" if mode == "flight" else "station",
                    "origin_name": first.get("depStationName", "") or "",
                    "origin_term": first.get("depTerm", "") or "",
                    "destination": last.get("arrCityName", ""),
                    "destination_code": last.get("arrStationCode", ""),
                    "destination_type": "airport" if mode == "flight" else "station",
                    "destination_name": last.get("arrStationName", "") or "",
                    "destination_term": last.get("arrTerm", "") or "",
                    "mode": mode,
                    "carrier": carrier,
                    "service_no": service_no,
                    "depart_time": first.get("depDateTime", ""),
                    "arrive_time": last.get("arrDateTime", ""),
                    "duration_min": duration_min,
                    "price_cny": _number(price),
                    "source": "飞猪 FlyAI CLI",
                    "source_url": item.get("jumpUrl", ""),
                    "collected_at": collected_at,
                    "notes": notes,
                    "journey_type": journey_type,
                }
            )
            kept += 1
        manifest_queries.append(
            {
                "raw_file": path.name,
                "kind": kind,
                "origin_code": route_code[0],
                "destination_code": route_code[1],
                "raw_status": data.get("status"),
                "raw_message": data.get("message"),
                "items": len(items),
                "kept_rows": kept,
                "collected_at": collected_at,
            }
        )

    SEGMENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SEGMENTS_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    manifest = {
        "route_id": "shenyang_chengdu",
        "travel_dates": sorted({row["travel_date"] for row in rows if row["travel_date"]}),
        "source": "飞猪 FlyAI CLI",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "direct_rows": len(rows),
        "direct_rows_by_date": dict(sorted(Counter(row["travel_date"] for row in rows).items())),
        "queries": manifest_queries,
        "notes": [
            "航班只保留 journeys[0].journeyType == 直达 的单段行程。",
            "铁路保留直达与中转行程；中转行程合并为一条铁路段，notes 记录内部车次与换乘。",
            "价格均为查询时点参考价，不是库存或出票承诺；个别日期/航线的直达航班可能缺失。",
        ],
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(rows)


if __name__ == "__main__":
    count = normalize()
    print(f"Wrote {count} direct rows to {SEGMENTS_PATH}")
