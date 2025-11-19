"""Backend utilities for the live replay dashboard.

This module centralises data access (lap summaries, telemetry statistics) and
process management for replaying telemetry streams. The UI layer can call into
these helpers to compute duration estimates, surface vehicle metadata, and
control the lifecycle of the replay subprocess.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from tools.replay_stream import DEFAULT_SPEED

REPO_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_ROOT = REPO_ROOT / "processed"
REPLAY_FILENAME = "replay/live_report.json"
STATUS_FILENAME = "replay/status.json"

LAP_SUMMARY_CACHE: Dict[str, pd.DataFrame] = {}
SPEED_STATS_CACHE: Dict[str, pd.DataFrame] = {}


@dataclass
class DurationEstimate:
    total_rows: int
    duration_seconds: float
    formatted_duration: str
    lap_count: int
    speed_min: Optional[float]
    speed_max: Optional[float]
    avg_speed: Optional[float]

    def to_dict(self) -> dict:
        return {
            "total_rows": self.total_rows,
            "duration_seconds": self.duration_seconds,
            "formatted_duration": self.formatted_duration,
            "lap_count": self.lap_count,
            "speed_min": self.speed_min,
            "speed_max": self.speed_max,
            "avg_speed": self.avg_speed,
        }


@dataclass
class VehicleReplayMetadata:
    vehicle_id: str
    row_count: int
    lap_count: int
    is_sparse: bool

    def to_dict(self) -> dict:
        return {
            "vehicle_id": self.vehicle_id,
            "row_count": self.row_count,
            "lap_count": self.lap_count,
            "is_sparse": self.is_sparse,
        }


@dataclass
class ReplayProcessInfo:
    session: str
    command: List[str]
    process: subprocess.Popen
    vehicle: Optional[str]
    start_lap: Optional[int]
    speed: float
    limit: Optional[int]
    max_sleep: Optional[float]
    total_rows: int
    expected_duration_s: float
    started_at: float = field(default_factory=time.time)
    accumulated_runtime: float = 0.0
    paused_at: Optional[float] = None
    state: str = "running"


class ReplayManager:
    """Manage replay subprocess lifecycle and publish status snapshots."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._processes: Dict[str, ReplayProcessInfo] = {}

    # Public API ---------------------------------------------------------

    def start(
        self,
        session: str,
        *,
        speed: Optional[float] = None,
        vehicle: Optional[str] = None,
        start_lap: Optional[int] = None,
        limit: Optional[int] = None,
        max_sleep: Optional[float] = None,
        include_all_vehicles: bool = False,
    ) -> dict:
        """Launch a replay subprocess for the given session."""
        session = session.strip()
        if not session:
            raise ValueError("Session name is required to start a replay.")

        speed = speed or DEFAULT_SPEED
        if speed <= 0:
            raise ValueError("Replay speed must be positive.")

        duration = calculate_replay_duration(
            session_value=session,
            vehicle_id=None if include_all_vehicles else vehicle,
            start_lap=start_lap,
            speed_multiplier=speed,
            limit=limit,
        )
        if duration.total_rows == 0:
            raise RuntimeError("Replay dataset is empty after applying filters.")

        source_path = _get_telemetry_path(session)
        if source_path is None:
            raise FileNotFoundError(f"Telemetry source not found for session '{session}'.")

        summary_path = PROCESSED_ROOT / session / "lap_summary.csv"
        output_path = PROCESSED_ROOT / session / REPLAY_FILENAME
        command = [
            sys.executable,
            str(REPO_ROOT / "tools" / "replay_stream.py"),
            "--source",
            str(source_path),
            "--output",
            str(output_path),
            "--speed",
            str(speed),
        ]

        if summary_path.exists():
            command.extend(["--summary", str(summary_path)])
        if limit is not None:
            command.extend(["--limit", str(int(limit))])
        if max_sleep is not None and max_sleep >= 0:
            command.extend(["--max-sleep", str(float(max_sleep))])
        if start_lap is not None and start_lap > 1:
            command.extend(["--start-lap", str(int(start_lap))])
        if vehicle and not include_all_vehicles:
            command.extend(["--vehicle", vehicle])

        with self._lock:
            existing = self._processes.get(session)
            if existing and existing.state in {"running", "paused"}:
                raise RuntimeError(f"A replay is already running for session '{session}'.")
            process = subprocess.Popen(command, cwd=REPO_ROOT)
            info = ReplayProcessInfo(
                session=session,
                command=command,
                process=process,
                vehicle=None if include_all_vehicles else vehicle,
                start_lap=start_lap,
                speed=speed,
                limit=limit,
                max_sleep=max_sleep,
                total_rows=duration.total_rows,
                expected_duration_s=duration.duration_seconds,
                started_at=time.time(),
                accumulated_runtime=0.0,
                paused_at=None,
                state="running",
            )
            self._processes[session] = info
        status = self._build_status(info, duration_estimate=duration)
        _write_status_snapshot(session, status)
        return status

    def pause(self, session: str) -> dict:
        info = self._get_process(session)
        if info.state != "running":
            return self.status(session)
        if os.name != "posix":
            raise RuntimeError("Pause/resume is only supported on POSIX systems.")
        os.kill(info.process.pid, signal.SIGSTOP)
        now = time.time()
        info.accumulated_runtime += now - info.started_at
        info.paused_at = now
        info.state = "paused"
        status = self._build_status(info)
        _write_status_snapshot(session, status)
        return status

    def resume(self, session: str) -> dict:
        info = self._get_process(session)
        if info.state != "paused":
            return self.status(session)
        if os.name != "posix":
            raise RuntimeError("Pause/resume is only supported on POSIX systems.")
        os.kill(info.process.pid, signal.SIGCONT)
        info.started_at = time.time()
        info.paused_at = None
        info.state = "running"
        status = self._build_status(info)
        _write_status_snapshot(session, status)
        return status

    def stop(self, session: str, *, force: bool = False) -> dict:
        info = self._get_process(session)
        if info.state in {"completed", "stopped", "error"}:
            return self.status(session)
        info.process.terminate()
        try:
            info.process.wait(timeout=5 if not force else 1)
        except subprocess.TimeoutExpired:
            info.process.kill()
        now = time.time()
        if info.state == "running":
            info.accumulated_runtime += now - info.started_at
        info.state = "stopped"
        status = self._build_status(info)
        _write_status_snapshot(session, status)
        with self._lock:
            self._processes.pop(session, None)
        return status

    def status(self, session: str) -> dict:
        with self._lock:
            info = self._processes.get(session)
        if info is None:
            return _read_status_snapshot(session)
        status = self._build_status(info)
        _write_status_snapshot(session, status)
        if status["state"] in {"completed", "stopped", "error"}:
            with self._lock:
                self._processes.pop(session, None)
        return status

    def list_active_sessions(self) -> List[str]:
        with self._lock:
            return list(self._processes.keys())

    # Internal helpers ---------------------------------------------------

    def _get_process(self, session: str) -> ReplayProcessInfo:
        with self._lock:
            info = self._processes.get(session)
        if info is None:
            raise RuntimeError(f"No replay running for session '{session}'.")
        return info

    def _build_status(
        self,
        info: ReplayProcessInfo,
        *,
        duration_estimate: Optional[DurationEstimate] = None,
    ) -> dict:
        """Compose a status dictionary for UI/state persistence."""
        exit_code = info.process.poll()
        now = time.time()
        if exit_code is not None and info.state not in {"completed", "stopped", "error"}:
            if info.state == "running":
                info.accumulated_runtime += now - info.started_at
            info.state = "completed" if exit_code == 0 else "error"

        elapsed = info.accumulated_runtime
        if info.state == "running":
            elapsed += now - info.started_at
        elif info.state == "paused" and info.paused_at is not None:
            elapsed += info.paused_at - info.started_at

        rows_processed = _estimate_rows_processed(info.session)
        total_rows = info.total_rows
        progress_pct = (
            float(rows_processed) / total_rows * 100 if total_rows and rows_processed is not None else None
        )
        duration_seconds = info.expected_duration_s
        if duration_estimate is not None:
            duration_seconds = duration_estimate.duration_seconds
        remaining = None
        if elapsed and duration_seconds:
            remaining = max(duration_seconds - elapsed, 0.0)

        status = {
            "session": info.session,
            "state": info.state,
            "pid": info.process.pid,
            "command": info.command,
            "vehicle": info.vehicle,
            "start_lap": info.start_lap,
            "speed": info.speed,
            "limit": info.limit,
            "max_sleep": info.max_sleep,
            "total_rows": total_rows,
            "rows_processed": rows_processed,
            "progress_pct": progress_pct,
            "elapsed_seconds": elapsed,
            "expected_duration_seconds": duration_seconds,
            "remaining_seconds": remaining,
            "updated_at": now,
        }
        latest_signals = _read_latest_signals(info.session)
        if latest_signals:
            status["latest_signals"] = latest_signals
            status["latest_signal_count"] = len(latest_signals)
        if duration_estimate is not None:
            status["duration_estimate"] = duration_estimate.to_dict()
        return status


# ---------------------------------------------------------------------------
# Data utilities


def load_vehicle_metadata(session_value: str, *, sparse_threshold: int = 100) -> List[VehicleReplayMetadata]:
    summary = _load_lap_summary(session_value)
    if summary.empty:
        return []
    grouped = (
        summary.groupby("vehicle_id", as_index=False)
        .agg(row_count=("sample_count", "sum"), lap_count=("lap", "nunique"))
        .sort_values("vehicle_id")
    )
    return [
        VehicleReplayMetadata(
            vehicle_id=row["vehicle_id"],
            row_count=int(row["row_count"]),
            lap_count=int(row["lap_count"]),
            is_sparse=int(row["row_count"]) < sparse_threshold,
        )
        for _, row in grouped.iterrows()
    ]


def calculate_replay_duration(
    *,
    session_value: str,
    vehicle_id: Optional[str],
    start_lap: Optional[int],
    speed_multiplier: float,
    limit: Optional[int] = None,
) -> DurationEstimate:
    summary = _load_lap_summary(session_value)
    if vehicle_id:
        summary = summary[summary["vehicle_id"] == vehicle_id]
    if start_lap is not None:
        summary = summary[summary["lap"] >= int(start_lap)]
    if summary.empty:
        return DurationEstimate(
            total_rows=0,
            duration_seconds=0.0,
            formatted_duration="0s",
            lap_count=0,
            speed_min=None,
            speed_max=None,
            avg_speed=None,
        )

    total_rows_source = int(summary["sample_count"].sum())
    if total_rows_source <= 0:
        return DurationEstimate(
            total_rows=0,
            duration_seconds=0.0,
            formatted_duration="0s",
            lap_count=int(summary["lap"].nunique()),
            speed_min=None,
            speed_max=None,
            avg_speed=None,
        )
    total_rows = total_rows_source
    if limit is not None:
        total_rows = min(total_rows, int(limit))

    lap_count = int(summary["lap"].nunique())

    total_duration = float(summary["lap_duration_s"].sum())
    if limit is not None and total_rows < total_rows_source:
        fraction = total_rows / total_rows_source
        total_duration *= fraction

    speed_multiplier = speed_multiplier or DEFAULT_SPEED
    if speed_multiplier <= 0:
        speed_multiplier = DEFAULT_SPEED
    duration_seconds = total_duration / speed_multiplier
    formatted_duration = _format_duration(duration_seconds)

    avg_speed = None
    if "speed_mean" in summary.columns and total_rows > 0:
        weights = summary["sample_count"].clip(lower=1)
        weight_sum = float(weights.sum())
        if weight_sum > 0:
            avg_speed = float((summary["speed_mean"] * weights).sum() / weight_sum)
        else:
            avg_speed = None

    vehicle_ids = summary["vehicle_id"].unique().tolist()
    speed_min, speed_max = _get_speed_bounds(session_value, vehicle_ids, start_lap)

    return DurationEstimate(
        total_rows=total_rows,
        duration_seconds=duration_seconds,
        formatted_duration=formatted_duration,
        lap_count=lap_count,
        speed_min=speed_min,
        speed_max=speed_max,
        avg_speed=avg_speed,
    )


# ---------------------------------------------------------------------------
# Internal helpers


def _get_telemetry_path(session_value: str) -> Optional[Path]:
    sorted_path = PROCESSED_ROOT / session_value / "telemetry_wide_sorted.parquet"
    if sorted_path.exists():
        return sorted_path
    default_path = PROCESSED_ROOT / session_value / "telemetry_wide.parquet"
    if default_path.exists():
        return default_path
    csv_path = PROCESSED_ROOT / session_value / "telemetry_wide.csv"
    if csv_path.exists():
        return csv_path
    return None


def _load_lap_summary(session_value: str) -> pd.DataFrame:
    if session_value in LAP_SUMMARY_CACHE:
        return LAP_SUMMARY_CACHE[session_value].copy()
    path = PROCESSED_ROOT / session_value / "lap_summary.csv"
    if not path.exists():
        LAP_SUMMARY_CACHE[session_value] = pd.DataFrame()
        return LAP_SUMMARY_CACHE[session_value].copy()
    df = pd.read_csv(path)
    LAP_SUMMARY_CACHE[session_value] = df
    return df.copy()


def _load_speed_stats(session_value: str) -> pd.DataFrame:
    if session_value in SPEED_STATS_CACHE:
        return SPEED_STATS_CACHE[session_value]
    telemetry_path = _get_telemetry_path(session_value)
    if telemetry_path is None or not telemetry_path.exists():
        SPEED_STATS_CACHE[session_value] = pd.DataFrame(
            columns=["vehicle_id", "lap", "speed_min", "speed_max"]
        )
        return SPEED_STATS_CACHE[session_value]

    columns = ["vehicle_id", "lap", "speed"]
    df: Optional[pd.DataFrame] = None
    if telemetry_path.suffix == ".csv":
        try:
            df = pd.read_csv(telemetry_path, usecols=columns)
        except ValueError:
            for candidate in ["speed_kph", "speed_kmh", "speed_mph"]:
                try:
                    df = pd.read_csv(telemetry_path, usecols=["vehicle_id", "lap", candidate])
                    df = df.rename(columns={candidate: "speed"})
                    break
                except ValueError:
                    continue
    else:
        try:
            df = pd.read_parquet(telemetry_path, columns=columns)
        except (ValueError, KeyError):
            for candidate in ["speed_kph", "speed_kmh", "speed_mph"]:
                try:
                    df = pd.read_parquet(telemetry_path, columns=["vehicle_id", "lap", candidate])
                    df = df.rename(columns={candidate: "speed"})
                    break
                except (ValueError, KeyError):
                    continue
    if df is None:
        SPEED_STATS_CACHE[session_value] = pd.DataFrame(
            columns=["vehicle_id", "lap", "speed_min", "speed_max"]
        )
        return SPEED_STATS_CACHE[session_value]

    df = df.dropna(subset=["vehicle_id", "lap", "speed"])
    if df.empty:
        SPEED_STATS_CACHE[session_value] = pd.DataFrame(
            columns=["vehicle_id", "lap", "speed_min", "speed_max"]
        )
        return SPEED_STATS_CACHE[session_value]

    df["lap"] = pd.to_numeric(df["lap"], errors="coerce")
    df = df.dropna(subset=["lap"])
    df["lap"] = df["lap"].astype(int)
    stats = (
        df.groupby(["vehicle_id", "lap"], as_index=False)
        .agg(speed_min=("speed", "min"), speed_max=("speed", "max"))
    )
    SPEED_STATS_CACHE[session_value] = stats
    return stats


def _get_speed_bounds(
    session_value: str, vehicle_ids: Sequence[str], start_lap: Optional[int]
) -> Tuple[Optional[float], Optional[float]]:
    stats = _load_speed_stats(session_value)
    if stats.empty or not vehicle_ids:
        return None, None
    subset = stats[stats["vehicle_id"].isin(vehicle_ids)]
    if start_lap is not None:
        subset = subset[subset["lap"] >= int(start_lap)]
    if subset.empty:
        return None, None
    return float(subset["speed_min"].min()), float(subset["speed_max"].max())


def _estimate_rows_processed(session_value: str) -> Optional[int]:
    report_path = PROCESSED_ROOT / session_value / REPLAY_FILENAME
    if not report_path.exists():
        return None
    try:
        with report_path.open("r", encoding="utf-8") as handle:
            report = json.load(handle)
    except (json.JSONDecodeError, ValueError, TypeError):
        return None
    except OSError:
        return None

    vehicles = report.get("vehicles", {})
    if not vehicles:
        return None

    summary = _load_lap_summary(session_value)
    if summary.empty:
        return None

    total = 0
    for vehicle_id, payload in vehicles.items():
        lap = payload.get("lap")
        if lap is None:
            continue
        finished_laps = summary[
            (summary["vehicle_id"] == vehicle_id) & (summary["lap"] < int(lap))
        ]
        total += int(finished_laps.get("sample_count", pd.Series(dtype=float)).sum())
    return total


def _format_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    total_seconds = int(round(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    parts: List[str] = []
    if hours:
        parts.append(f"{hours}h")
    if minutes or hours:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def _status_path(session_value: str) -> Path:
    return PROCESSED_ROOT / session_value / STATUS_FILENAME


def _write_status_snapshot(session_value: str, payload: dict) -> None:
    path = _status_path(session_value)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def _read_status_snapshot(session_value: str) -> dict:
    path = _status_path(session_value)
    if not path.exists():
        return {
            "session": session_value,
            "state": "idle",
            "total_rows": None,
            "rows_processed": None,
            "progress_pct": None,
            "elapsed_seconds": 0.0,
            "expected_duration_seconds": None,
            "remaining_seconds": None,
            "updated_at": time.time(),
        }
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError:
        return {
            "session": session_value,
            "state": "unknown",
            "error": "status file corrupted",
            "updated_at": time.time(),
        }


def _read_latest_signals(session_value: str, limit: int = 25) -> List[dict]:
    report_path = PROCESSED_ROOT / session_value / REPLAY_FILENAME
    if not report_path.exists():
        return []
    try:
        with report_path.open("r", encoding="utf-8") as handle:
            report = json.load(handle)
    except json.JSONDecodeError:
        return []
    signals = report.get("new_signals") or []
    if not isinstance(signals, list):
        return []
    # Keep only the most recent entries and ensure they are dicts
    cleaned: List[dict] = []
    for entry in signals[-limit:]:
        if isinstance(entry, dict):
            cleaned.append(entry)
    return cleaned
