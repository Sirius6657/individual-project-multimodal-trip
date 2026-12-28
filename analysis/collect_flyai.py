"""Collect FlyAI direct flight/train snapshots for the Shenyang-Chengdu route pack.

The FlyAI CLI is invoked through the travel-planner run.sh wrapper so the
FLYAI_API_KEY is loaded from the local .env instead of silently falling back to
experience mode. Existing raw files are skipped unless --force is passed.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTE_DIR = ROOT / "data" / "routes" / "shenyang_chengdu"
RAW_DIR = ROUTE_DIR / "raw"
ROUTE_CONFIG = ROUTE_DIR / "route.json"
RUN_SH = "/c/Users/genshin impact/.dsh/preset-assets/travel-planner/run.sh"
BASH_EXE = Path(r"C:\Program Files\Git\bin\bash.exe")

DEFAULT_DATES = [
    "2027-01-01",
    "2027-01-02",
    "2027-01-04",
    "2027-01-08",
    "2027-01-10",
]


def load_query_legs() -> list[dict[str, str]]:
    """Read query legs from route.json so collection and online query agree."""
    route = json.loads(ROUTE_CONFIG.read_text(encoding="utf-8"))
    return [
        leg
        for leg in route.get("query_legs", [])
        if isinstance(leg, dict)
        and leg.get("kind") in {"flight", "train"}
        and leg.get("label")
        and leg.get("origin")
        and leg.get("destination")
    ]


def _query(kind: str, origin: str, destination: str, travel_date: str) -> dict:
    subcommand = "search-flight" if kind == "flight" else "search-train"
    parts = [
        "bash",
        shlex.quote(RUN_SH),
        "flyai",
        subcommand,
        "--origin",
        shlex.quote(origin),
        "--destination",
        shlex.quote(destination),
        "--dep-date",
        travel_date,
    ]
    if kind == "flight":
        parts.extend(["--journey-type", "1"])
    command = " ".join(parts)
    result = subprocess.run(
        [str(BASH_EXE), "-lc", command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    output = result.stdout or ""
    start = output.find("{")
    end = output.rfind("}")
    if result.returncode != 0 or start < 0 or end < start:
        raise RuntimeError(
            f"{kind} {origin}->{destination} {travel_date} failed "
            f"(exit {result.returncode}): {output[-500:]!r} stderr={result.stderr[-500:]!r}"
        )
    return json.loads(output[start : end + 1])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dates", nargs="+", default=DEFAULT_DATES)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    legs = load_query_legs()
    written = skipped = 0
    for travel_date in args.dates:
        for leg in legs:
            kind = leg["kind"]
            label = leg["label"]
            origin = leg["origin"]
            destination = leg["destination"]
            path = RAW_DIR / f"flyai_{kind}_{label}_{travel_date}.json"
            if path.exists() and not args.force:
                skipped += 1
                continue
            payload = _query(kind, origin, destination, travel_date)
            items = (payload.get("data") or {}).get("itemList") or []
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            written += 1
            print(
                f"{travel_date} {kind:5s} {label}: "
                f"status={payload.get('status')} items={len(items)}"
            )
    print(f"done: written={written}, skipped={skipped}, raw_dir={RAW_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
