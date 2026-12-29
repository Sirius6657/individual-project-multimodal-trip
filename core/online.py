"""Online route query orchestration.

The online flow is:
    Streamlit input -> QueryService.get_segments(date)
        -> versioned route pack (existing snapshot)
        -> local cache
        -> provider (FlyAI CLI) -> raw JSON + normalized CSV + manifest

Generation, metrics, charts and explanations stay deterministic and separate
from this data-access layer.  A provider can later be replaced by an HTTP
client without changing the web page or the analysis code.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from .loader import DEFAULT_ROUTE_DIR, load_route_pack, load_segments
from .models import Segment

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE_DIR = ROOT / "data" / "cache"
_DEFAULT_RUN_SH = "/c/Users/genshin impact/.dsh/preset-assets/travel-planner/run.sh"
_DEFAULT_BASH_EXE = r"C:\Program Files\Git\bin\bash.exe"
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


class QueryError(RuntimeError):
    """An online query failed or could not be completed."""


class QueryUnavailable(QueryError):
    """No snapshot is cached and the online provider is unavailable."""


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _parse_float(value: Any) -> float | None:
    if value is None or not str(value).strip():
        return None
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def _parse_int(value: Any) -> int | None:
    if value is None or not str(value).strip():
        return None
    try:
        return int(float(str(value).strip()))
    except ValueError:
        return None


def _clean_label(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", value or "").strip("_")
    return cleaned or "leg"


def parse_flyai_payload(
    payload: dict[str, Any],
    kind: str,
    travel_date: str,
    *,
    label: str = "",
    source: str = "飞猪 FlyAI CLI",
    collected_at: datetime | None = None,
) -> list[Segment]:
    """Convert a FlyAI search response into usable Segment rows.

    Flights keep only direct single-segment journeys.  Trains keep direct
    journeys and also store multi-segment rail transfers as one combined leg
    with the internal segments recorded in ``notes``. Missing prices are kept
    as ``None`` and never replaced with a synthetic number.
    """
    if kind not in {"flight", "train"}:
        raise ValueError(f"unsupported transport kind: {kind}")
    mode = kind
    collected_at = collected_at or datetime.now().astimezone()
    items = (payload.get("data") or {}).get("itemList") or []
    segments: list[Segment] = []
    prefix = _clean_label(label)
    for item in items:
        journeys = item.get("journeys") or []
        if not journeys:
            continue
        journey = journeys[0]
        legs = journey.get("segments") or []
        journey_type = str(journey.get("journeyType") or "")
        if mode == "flight":
            if journey_type != "直达" or len(legs) != 1:
                continue
            leg = legs[0]
            first, last = leg, leg
        elif journey_type == "直达" and len(legs) == 1:
            first = last = legs[0]
        elif journey_type == "中转" and len(legs) >= 2:
            first, last = legs[0], legs[-1]
        else:
            continue
        segment_date = str(first.get("depDateTime", ""))[:10] or travel_date
        if travel_date and segment_date != travel_date:
            continue
        price = _parse_float(item.get("ticketPrice", item.get("price")))
        segment_id = (
            f"{'F' if mode == 'flight' else 'T'}-"
            f"{segment_date.replace('-', '') or 'undated'}-{prefix}-{len(segments) + 1:03d}"
        )
        if journey_type == "中转":
            service_no = " + ".join(
                str(leg.get("marketingTransportNo", "")) for leg in legs
            )
            carrier = " → ".join(
                str(leg.get("marketingTransportName", "")) for leg in legs
            )
            duration_min = _parse_int(item.get("totalDuration")) or _parse_int(
                journey.get("totalDuration")
            )
            detail = "；".join(
                f"{leg.get('marketingTransportNo', '')} "
                f"{leg.get('depStationName', '')} "
                f"{str(leg.get('depDateTime', ''))[5:16]} → "
                f"{leg.get('arrStationName', '')} "
                f"{str(leg.get('arrDateTime', ''))[5:16]}"
                for leg in legs
            )
            notes = (
                f"内部换乘：{detail}；"
                f"座位：{first.get('seatClassName', '')}"
            )
        else:
            service_no = str(first.get("marketingTransportNo", ""))
            carrier = str(first.get("marketingTransportName", ""))
            duration_min = _parse_int(first.get("duration"))
            notes = f"seat={first.get('seatClassName', '')}; query={prefix}"
        segments.append(
            Segment(
                segment_id=segment_id,
                origin=str(first.get("depCityName", "")),
                origin_code=str(first.get("depStationCode", "")),
                origin_type="airport" if mode == "flight" else "station",
                origin_name=str(first.get("depStationName", "") or ""),
                origin_term=str(first.get("depTerm", "") or ""),
                destination=str(last.get("arrCityName", "")),
                destination_code=str(last.get("arrStationCode", "")),
                destination_type="airport" if mode == "flight" else "station",
                destination_name=str(last.get("arrStationName", "") or ""),
                destination_term=str(last.get("arrTerm", "") or ""),
                mode=mode,
                carrier=carrier,
                service_no=service_no,
                travel_date=segment_date,
                depart_time=_parse_datetime(first.get("depDateTime")),
                arrive_time=_parse_datetime(last.get("arrDateTime")),
                duration_min=duration_min,
                price_cny=price,
                source=source,
                source_url=str(item.get("jumpUrl", "")),
                collected_at=collected_at,
                notes=notes,
                journey_type=journey_type,
            )
        )
    return segments


@dataclass(frozen=True)
class ProviderResponse:
    """Raw response plus normalized segments from one provider call."""

    segments: tuple[Segment, ...]
    raw: dict[str, Any]
    source: str
    collected_at: datetime = field(default_factory=lambda: datetime.now().astimezone())


class TravelProvider(Protocol):
    """Data-access boundary used by :class:`QueryService`."""

    name: str

    def available(self) -> bool:
        """Return whether this provider can be called in this environment."""

    def fetch(
        self,
        kind: str,
        origin: str,
        destination: str,
        travel_date: str,
        *,
        label: str = "",
    ) -> ProviderResponse:
        """Fetch one OD (flight or train) for one future date."""


class FlyAICliProvider:
    """Call the locally installed FlyAI CLI through travel-planner's run.sh."""

    name = "flyai-cli"
    source = "飞猪 FlyAI CLI"

    def __init__(
        self,
        *,
        run_sh: str | None = None,
        bash_exe: str | Path | None = None,
        timeout_sec: int = 180,
    ) -> None:
        self.run_sh = (
            run_sh
            or os.environ.get("TRAVEL_PLANNER_RUN_SH")
            or _DEFAULT_RUN_SH
        )
        self.bash_exe = Path(
            bash_exe
            or os.environ.get("FLYAI_BASH_EXE")
            or _DEFAULT_BASH_EXE
        )
        self.timeout_sec = timeout_sec

    def _run_sh_path(self) -> Path:
        if self.run_sh.startswith("/c/"):
            return Path("C:/" + self.run_sh[3:])
        return Path(self.run_sh)

    def available(self) -> bool:
        return self.bash_exe.exists() and self._run_sh_path().exists()

    def fetch(
        self,
        kind: str,
        origin: str,
        destination: str,
        travel_date: str,
        *,
        label: str = "",
    ) -> ProviderResponse:
        if kind not in {"flight", "train"}:
            raise QueryError(f"unsupported transport kind: {kind}")
        subcommand = "search-flight" if kind == "flight" else "search-train"
        parts = [
            "bash",
            shlex.quote(self.run_sh),
            "flyai",
            subcommand,
            "--origin",
            shlex.quote(origin),
            "--destination",
            shlex.quote(destination),
            "--dep-date",
            shlex.quote(travel_date),
        ]
        if kind == "flight":
            parts.extend(["--journey-type", "1"])
        command = " ".join(parts)
        try:
            result = subprocess.run(
                [str(self.bash_exe), "-lc", command],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_sec,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise QueryError(f"FlyAI CLI call failed: {exc}") from exc

        output = result.stdout or ""
        start = output.find("{")
        end = output.rfind("}")
        if result.returncode != 0 or start < 0 or end < start:
            raise QueryError(
                f"FlyAI {kind} {origin}->{destination} {travel_date} failed "
                f"(exit {result.returncode}): {output[-500:]!r} "
                f"stderr={result.stderr[-500:]!r}"
            )
        try:
            payload = json.loads(output[start : end + 1])
        except json.JSONDecodeError as exc:
            raise QueryError(f"FlyAI returned invalid JSON: {exc}") from exc
        now = datetime.now().astimezone()
        segments = parse_flyai_payload(
            payload,
            kind,
            travel_date,
            label=label,
            source=self.source,
            collected_at=now,
        )
        return ProviderResponse(
            segments=tuple(segments),
            raw=payload,
            source=self.source,
            collected_at=now,
        )


class FlyAINodeProvider:
    """Call the FlyAI CLI through Node/npx for cloud deployment.

    Streamlit Cloud does not provide the Windows Git Bash + run.sh setup used
    by :class:`FlyAICliProvider`.  This provider runs the same FlyAI CLI from a
    Node runtime, injects the API key into the child process environment only,
    and reuses the shared FlyAI response parser and cache layer.
    """

    name = "flyai-node"
    source = "飞猪 FlyAI CLI（云端 Node）"
    default_package = "@fly-ai/flyai-cli@1.0.16"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        npx_exe: str | Path | None = None,
        flyai_exe: str | Path | None = None,
        package_spec: str | None = None,
        timeout_sec: int = 180,
    ) -> None:
        self.api_key = (
            api_key
            or os.environ.get("FLYAI_API_KEY")
            or ""
        ).strip()
        self.npx_exe = self._resolve_executable(
            npx_exe
            if npx_exe is not None
            else os.environ.get("FLYAI_NPX_EXE"),
            "npx",
        )
        self.flyai_exe = self._resolve_executable(
            flyai_exe
            if flyai_exe is not None
            else os.environ.get("FLYAI_CLI_EXE"),
            "flyai",
        )
        self.package_spec = (
            package_spec
            or os.environ.get("FLYAI_NODE_PACKAGE")
            or self.default_package
        )
        self.timeout_sec = timeout_sec

    @staticmethod
    def _resolve_executable(value: str | Path | None, fallback: str) -> str:
        candidate = str(value) if value is not None else fallback
        if not candidate:
            return ""
        found = shutil.which(candidate)
        return str(found or candidate)

    @staticmethod
    def _executable_exists(value: str) -> bool:
        return bool(value) and (Path(value).exists() or shutil.which(value) is not None)

    def available(self) -> bool:
        return bool(
            self.api_key
            and (
                self._executable_exists(self.flyai_exe)
                or self._executable_exists(self.npx_exe)
            )
        )

    def _command_prefix(self) -> list[str]:
        if self._executable_exists(self.flyai_exe):
            return [self.flyai_exe]
        if self._executable_exists(self.npx_exe):
            return [self.npx_exe, "--yes", self.package_spec]
        raise QueryError("云端 FlyAI Node provider 不可用：找不到 flyai 或 npx。")

    @staticmethod
    def _shell_safe_command(executable: str, args: list[str]) -> list[str]:
        # .cmd/.bat CLI shims on Windows need cmd.exe when called from Python.
        if os.name == "nt" and Path(executable).suffix.lower() in {".cmd", ".bat"}:
            return ["cmd.exe", "/c", executable, *args]
        return [executable, *args]

    def fetch(
        self,
        kind: str,
        origin: str,
        destination: str,
        travel_date: str,
        *,
        label: str = "",
    ) -> ProviderResponse:
        if kind not in {"flight", "train"}:
            raise QueryError(f"unsupported transport kind: {kind}")
        if not self.api_key:
            raise QueryError("FLYAI_API_KEY 未配置，无法调用云端 FlyAI CLI。")
        subcommand = "search-flight" if kind == "flight" else "search-train"
        args = [
            subcommand,
            "--origin",
            origin,
            "--destination",
            destination,
            "--dep-date",
            travel_date,
        ]
        if kind == "flight":
            args.extend(["--journey-type", "1"])
        prefix = self._command_prefix()
        command = self._shell_safe_command(prefix[0], prefix[1:] + args)
        env = os.environ.copy()
        env["FLYAI_API_KEY"] = self.api_key
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_sec,
                env=env,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise QueryError(f"FlyAI Node CLI call failed: {exc}") from exc

        output = result.stdout or ""
        start = output.find("{")
        end = output.rfind("}")
        if result.returncode != 0 or start < 0 or end < start:
            raise QueryError(
                f"FlyAI {kind} {origin}->{destination} {travel_date} failed "
                f"(exit {result.returncode}): {output[-500:]!r} "
                f"stderr={result.stderr[-500:]!r}"
            )
        try:
            payload = json.loads(output[start : end + 1])
        except json.JSONDecodeError as exc:
            raise QueryError(f"FlyAI returned invalid JSON: {exc}") from exc
        now = datetime.now().astimezone()
        segments = parse_flyai_payload(
            payload,
            kind,
            travel_date,
            label=label,
            source=self.source,
            collected_at=now,
        )
        return ProviderResponse(
            segments=tuple(segments),
            raw=payload,
            source=self.source,
            collected_at=now,
        )


@dataclass(frozen=True)
class QueryOutcome:
    """Segments for one date plus where they came from."""

    segments: list[Segment]
    source_kind: str
    source_label: str
    route_id: str
    travel_date: str
    manifest: dict[str, Any] | None = None


class QueryService:
    """Resolve one travel date against static snapshots, cache, then provider."""

    def __init__(
        self,
        route_dir: Path | str = DEFAULT_ROUTE_DIR,
        cache_root: Path | str = DEFAULT_CACHE_DIR,
        provider: TravelProvider | None = None,
        *,
        route: dict[str, Any] | None = None,
        static_segments: list[Segment] | None = None,
    ) -> None:
        self.route_dir = Path(route_dir)
        self.cache_root = Path(cache_root)
        self.provider = provider
        if route is not None:
            self.route = route
            self._static_segments = list(static_segments or [])
        else:
            self._pack = load_route_pack(self.route_dir)
            self.route = self._pack.route
            self._static_segments = self._pack.segments
        self._static_dates = (
            list(self.route.get("travel_dates") or [])
            or sorted({s.travel_date for s in self._static_segments if s.travel_date})
        )

    @property
    def route_id(self) -> str:
        return str(self.route.get("route_id", "route"))

    @property
    def static_dates(self) -> list[str]:
        return list(self._static_dates)

    @property
    def static_segments(self) -> list[Segment]:
        return list(self._static_segments)

    def cache_dir_for(self, travel_date: str) -> Path:
        return self.cache_root / self.route_id / travel_date

    @staticmethod
    def _normalize_date(travel_date: str) -> str:
        text = str(travel_date).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError(f"travel_date must be YYYY-MM-DD: {travel_date!r}")
        return text

    @staticmethod
    def _segments_for_date(segments: list[Segment], travel_date: str) -> list[Segment]:
        return [segment for segment in segments if segment.travel_date == travel_date]

    def _cache_manifest(self, cache_dir: Path) -> dict[str, Any] | None:
        path = cache_dir / "collection_manifest.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def get_segments(self, travel_date: str | datetime, *, refresh: bool = False) -> QueryOutcome:
        """Return segments for a date, using snapshot, cache, or online provider."""
        date_text = self._normalize_date(
            travel_date.isoformat() if isinstance(travel_date, datetime) else travel_date
        )
        if not refresh and date_text in self._static_dates:
            return QueryOutcome(
                segments=self._segments_for_date(self._static_segments, date_text),
                source_kind="static",
                source_label="已有快照",
                route_id=self.route_id,
                travel_date=date_text,
            )

        cache_dir = self.cache_dir_for(date_text)
        cache_csv = cache_dir / "segments.csv"
        if not refresh and cache_csv.exists():
            cached = self._segments_for_date(load_segments(cache_csv), date_text)
            return QueryOutcome(
                segments=cached,
                source_kind="cache",
                source_label="本地查询缓存",
                route_id=self.route_id,
                travel_date=date_text,
                manifest=self._cache_manifest(cache_dir),
            )

        return self._fetch_online(date_text)

    def _fetch_online(self, travel_date: str) -> QueryOutcome:
        if self.provider is None:
            raise QueryUnavailable("该日期没有快照或缓存，且未配置在线查询 provider。")
        if not self.provider.available():
            raise QueryUnavailable(
                f"该日期没有快照或缓存，且在线查询 provider（{getattr(self.provider, 'name', 'unknown')}）"
                "不可用；请检查 FlyAI CLI/Node/npx 环境，以及 FLYAI_API_KEY 是否配置。"
            )
        legs = [
            leg
            for leg in (self.route.get("query_legs") or [])
            if isinstance(leg, dict)
            and leg.get("kind") in {"flight", "train"}
            and leg.get("origin")
            and leg.get("destination")
        ]
        if not legs:
            raise QueryError("route.json 缺少 query_legs 配置，无法在线查询。")

        cache_dir = self.cache_dir_for(travel_date)
        raw_dir = cache_dir / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        all_segments: list[Segment] = []
        queries: list[dict[str, Any]] = []
        try:
            for index, leg in enumerate(legs, start=1):
                kind = str(leg["kind"])
                label = str(leg.get("label") or f"{kind}_{index}")
                response = self.provider.fetch(
                    kind,
                    str(leg["origin"]),
                    str(leg["destination"]),
                    travel_date,
                    label=label,
                )
                items = (response.raw.get("data") or {}).get("itemList") or []
                raw_path = raw_dir / f"{self.provider.name}_{kind}_{label}_{travel_date}.json"
                raw_path.write_text(
                    json.dumps(response.raw, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                all_segments.extend(response.segments)
                queries.append(
                    {
                        "raw_file": raw_path.name,
                        "kind": kind,
                        "label": label,
                        "origin": leg["origin"],
                        "destination": leg["destination"],
                        "raw_status": response.raw.get("status"),
                        "raw_message": response.raw.get("message"),
                        "items": len(items),
                        "kept_rows": len(response.segments),
                        "collected_at": response.collected_at.isoformat(timespec="seconds"),
                    }
                )
        except QueryError:
            raise
        except Exception as exc:
            raise QueryError(f"在线查询失败：{exc}") from exc

        self._write_segments(cache_dir / "segments.csv", all_segments)
        manifest = {
            "route_id": self.route_id,
            "travel_date": travel_date,
            "source": "在线查询",
            "provider": self.provider.name,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "direct_rows": len(all_segments),
            "queries": queries,
            "notes": [
                "航班只保留 journeys[0].journeyType == 直达 的单段行程；铁路保留直达及中转行程。",
                "铁路中转行程作为一条整体铁路段保存，价格/时长为整段参考，notes 保留内部车次明细。",
                "价格均为查询时点参考价，不是库存或出票承诺。",
                "原始响应保存在 data/cache/<route_id>/<date>/raw/。",
            ],
        }
        (cache_dir / "collection_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return QueryOutcome(
            segments=all_segments,
            source_kind="online",
            source_label="在线查询（已缓存）",
            route_id=self.route_id,
            travel_date=travel_date,
            manifest=manifest,
        )

    @staticmethod
    def _write_segments(path: Path, segments: list[Segment]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            for segment in segments:
                writer.writerow(
                    {
                        "segment_id": segment.segment_id,
                        "travel_date": segment.travel_date,
                        "origin": segment.origin,
                        "origin_code": segment.origin_code,
                        "origin_type": segment.origin_type,
                        "origin_name": segment.origin_name,
                        "origin_term": segment.origin_term,
                        "destination": segment.destination,
                        "destination_code": segment.destination_code,
                        "destination_type": segment.destination_type,
                        "destination_name": segment.destination_name,
                        "destination_term": segment.destination_term,
                        "mode": segment.mode,
                        "carrier": segment.carrier,
                        "service_no": segment.service_no,
                        "depart_time": segment.depart_time.isoformat(sep=" ", timespec="seconds") if segment.depart_time else "",
                        "arrive_time": segment.arrive_time.isoformat(sep=" ", timespec="seconds") if segment.arrive_time else "",
                        "duration_min": "" if segment.duration_min is None else str(segment.duration_min),
                        "price_cny": "" if segment.price_cny is None else f"{segment.price_cny:.2f}",
                        "source": segment.source,
                        "source_url": segment.source_url,
                        "collected_at": segment.collected_at.isoformat(timespec="seconds") if segment.collected_at else "",
                        "notes": segment.notes,
                        "journey_type": segment.journey_type,
                    }
                )
