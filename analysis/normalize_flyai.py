"""Normalize FlyAI raw JSON snapshots into one route-pack CSV.

Only direct journeys are kept. Missing prices stay empty; no value is invented.
"""

from __future__ import annotations

import csv
import json
import os
import re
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
    "destination",
    "destination_code",
    "destination_type",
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
        collected_at = _collected_at(path)
        kept = 0
        for item in items:
            journeys = item.get("journeys") or []
            if not journeys:
                continue
            journey = journeys[0]
            segments = journey.get("segments") or []
            if journey.get("journeyType") != "直达" or len(segments) != 1:
                continue
            seg = segments[0]
            mode = "flight" if kind == "flight" else "train"
            price = item.get("ticketPrice", item.get("price"))
            if price is None:
                price = ""
            rows.append(
                {
                    "segment_id": f"{'F' if mode == 'flight' else 'T'}-20270110-{len(rows) + 1:03d}",
                    "travel_date": str(seg.get("depDateTime", ""))[:10],
                    "origin": seg.get("depCityName", ""),
                    "origin_code": seg.get("depStationCode", ""),
                    "origin_type": "airport" if mode == "flight" else "station",
                    "destination": seg.get("arrCityName", ""),
                    "destination_code": seg.get("arrStationCode", ""),
                    "destination_type": "airport" if mode == "flight" else "station",
                    "mode": mode,
                    "carrier": seg.get("marketingTransportName", ""),
                    "service_no": seg.get("marketingTransportNo", ""),
                    "depart_time": seg.get("depDateTime", ""),
                    "arrive_time": seg.get("arrDateTime", ""),
                    "duration_min": str(seg.get("duration", "")).strip(),
                    "price_cny": _number(price),
                    "source": "飞猪 FlyAI CLI",
                    "source_url": item.get("jumpUrl", ""),
                    "collected_at": collected_at,
                    "notes": (
                        f"seat={seg.get('seatClassName', '')}; "
                        f"raw_file={path.name}"
                    ),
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
                "kept_direct": kept,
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
        "travel_date": "2027-01-10",
        "source": "飞猪 FlyAI CLI",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "direct_rows": len(rows),
        "queries": manifest_queries,
        "notes": [
            "只保留 journeys[0].journeyType == 直达 的单段行程。",
            "XIY_CTU 航班查询 status=1、无票源，未生成航线记录；已补充 XIY_CD 火车直达。",
            "价格为查询时点参考价，非库存/出票承诺。",
        ],
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(rows)


if __name__ == "__main__":
    count = normalize()
    print(f"Wrote {count} direct rows to {SEGMENTS_PATH}")
