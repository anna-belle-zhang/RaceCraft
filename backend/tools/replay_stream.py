"""Simulate real-time telemetry replay from processed GR Cup datasets.

The script reads a ``telemetry_wide.parquet`` file (plus optional lap summary)
and emits a rolling JSON report that mirrors a live telemetry feed. It can be
used to prototype real-time dashboards, alerting, or predictive pipelines by
replaying post-event data at an accelerated pace.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from datetime import timezone
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

import pandas as pd
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.signal_detectors import SignalEngine, SignalEvent
from tools.live_events import LiveEventBus, LiveEventStore, SessionContext
from tools.prediction_engine import PredictionEngine


DEFAULT_SPEED = 30.0  # stream 30x faster than real time by default
DEFAULT_MAX_SLEEP = 1.0  # seconds; cap long delays between samples


def _parse_start_time_arg(value: str) -> pd.Timestamp:
    """Argparse helper to parse ISO8601 timestamps."""
    timestamp = pd.to_datetime(value, utc=True, errors="coerce")
    if isinstance(timestamp, pd.Timestamp) and not pd.isna(timestamp):
        return timestamp
    raise argparse.ArgumentTypeError(
        f"Invalid ISO 8601 timestamp for --start-time: {value}"
    )


def _rebase_timestamps(
    telemetry: pd.DataFrame, *, anchor: Optional[pd.Timestamp] = None
) -> pd.DataFrame:
    """Shift telemetry timestamps so playback restarts 'now' while preserving deltas."""
    if telemetry.empty:
        return telemetry
    source = telemetry["timestamp"].iloc[0]
    tzinfo = source.tzinfo or timezone.utc
    target_anchor = anchor or pd.Timestamp.now(tz=tzinfo)
    deltas = telemetry["timestamp"] - source
    rebased = telemetry.copy()
    rebased["timestamp"] = target_anchor + deltas
    return rebased


@dataclass
class VehicleState:
    vehicle_id: str
    lap: int
    speed: float | None = None
    throttle_pct: float | None = None
    brake_pct: float | None = None
    last_timestamp: Optional[pd.Timestamp] = None
    latitude_deg: float | None = None
    longitude_deg: float | None = None


@dataclass
class ReplayContext:
    speed: float = DEFAULT_SPEED
    last_timestamp: Optional[pd.Timestamp] = None
    states: Dict[str, VehicleState] = field(default_factory=dict)
    reported_highlights: set[tuple[str, int, str]] = field(default_factory=set)
    all_highlights_history: list[dict] = field(default_factory=list)
    max_sleep: float = DEFAULT_MAX_SLEEP
    session: Optional[SessionContext] = None
    prediction_engine: Optional[PredictionEngine] = None
    signal_engine: Optional[SignalEngine] = None
    event_bus: Optional[LiveEventBus] = None
    event_store: Optional[LiveEventStore] = None
    latest_signals: list[SignalEvent] = field(default_factory=list)


def load_telemetry(source: Path) -> pd.DataFrame:
    if source.suffix == ".parquet":
        df = pd.read_parquet(source)
    else:
        df = pd.read_csv(source)
    if "timestamp" not in df.columns:
        raise ValueError("Telemetry file missing 'timestamp' column.")
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["timestamp"])
    sort_cols = ["timestamp"]
    if "vehicle_id" in df.columns:
        sort_cols.append("vehicle_id")
    if "lap" in df.columns:
        sort_cols.append("lap")
    if "time_rel_s" in df.columns:
        sort_cols.append("time_rel_s")
    df = df.sort_values(sort_cols)
    return df


def load_highlights(summary_path: Optional[Path]) -> Dict[tuple[str, int], list[str]]:
    if summary_path is None or not summary_path.exists():
        return {}
    df = pd.read_csv(summary_path)
    if "highlight_tags" not in df.columns:
        return {}
    mapping: Dict[tuple[str, int], list[str]] = {}
    for _, row in df.iterrows():
        raw = row.get("highlight_tags")
        if pd.isna(raw):
            continue
        tags = [
            tag.strip()
            for tag in str(raw).split("|")
            if tag.strip() and tag.strip().lower() != "nan"
        ]
        if tags:
            mapping[(row["vehicle_id"], int(row["lap"]))] = tags
    return mapping


def infer_session_metadata(
    source_path: Path,
    output_path: Path,
    session_id: Optional[str],
    track_id_override: Optional[str],
) -> Tuple[str, str]:
    inferred_track = track_id_override or source_path.parent.name or "unknown_track"
    if session_id:
        inferred_session = session_id
    else:
        inferred_session = (
            output_path.parents[1].name
            if len(output_path.parents) >= 2
            else output_path.parent.name
        )
    slug = inferred_session.strip().replace(" ", "_")
    return slug, inferred_track


def update_state(context: ReplayContext, row: pd.Series) -> VehicleState:
    vehicle_id = row["vehicle_id"]
    lap = int(row["lap"])
    state = context.states.get(vehicle_id)
    if state is None:
        state = VehicleState(vehicle_id=vehicle_id, lap=lap)
        context.states[vehicle_id] = state
    state.lap = lap
    state.speed = row.get("speed")
    state.throttle_pct = row.get("throttle_pct") or row.get("aps")
    state.brake_pct = row.get("brake_pct")
    if state.brake_pct is None and {"brake_front_pct", "brake_rear_pct"} <= row.index:
        state.brake_pct = (
            float(row.get("brake_front_pct", 0.0)) + float(row.get("brake_rear_pct", 0.0))
        ) / 2.0
    state.last_timestamp = row["timestamp"]
    lat = row.get("latitude_deg") or row.get("vbox_lat_min")
    lon = row.get("longitude_deg") or row.get("vbox_long_minutes")
    if pd.notna(lat):
        state.latitude_deg = float(lat)
    if pd.notna(lon):
        state.longitude_deg = float(lon)
    return state


def maybe_sleep(context: ReplayContext, current_ts: pd.Timestamp) -> None:
    if context.last_timestamp is None:
        context.last_timestamp = current_ts
        return
    delta = (current_ts - context.last_timestamp).total_seconds()
    context.last_timestamp = current_ts
    if delta <= 0:
        return
    sleep_time = delta / context.speed
    if context.max_sleep is not None:
        sleep_time = min(sleep_time, context.max_sleep)
    if sleep_time > 0:
        time.sleep(sleep_time)


def build_report(
    context: ReplayContext,
    current_ts: pd.Timestamp,
    highlight_map: Dict[tuple[str, int], list[str]],
) -> dict:
    vehicles_payload = {}
    session_id = context.session.session_id if context.session else None
    for vehicle_id, state in context.states.items():
        vehicles_payload[vehicle_id] = {
            "lap": state.lap,
            "speed": state.speed,
            "throttle_pct": state.throttle_pct,
            "brake_pct": state.brake_pct,
            "timestamp": state.last_timestamp.isoformat() if state.last_timestamp else None,
            "latitude_deg": state.latitude_deg,
            "longitude_deg": state.longitude_deg,
        }
        if context.prediction_engine is not None:
            latest = context.prediction_engine.get_latest_predictions(vehicle_id)
            if latest:
                vehicles_payload[vehicle_id]["predictions"] = {
                    key: value.get("data", value) if isinstance(value, dict) else value
                    for key, value in latest.items()
                }

    # Process detected signals (with severity and message) instead of just tags
    for signal in context.latest_signals:
        # Use vehicle_id, lap, and signal name as unique key
        vehicle_id = getattr(signal, 'vehicle_id', 'unknown')
        lap = getattr(signal, 'lap', 0)
        signal_name = getattr(signal, 'signal', 'unknown')

        key = (vehicle_id, lap, signal_name)
        if key not in context.reported_highlights:
            context.reported_highlights.add(key)
            highlight_dict = {
                "vehicle_id": vehicle_id,
                "lap": lap,
                "tag": signal_name,
                "severity": getattr(signal, 'severity', 'info'),
                "message": getattr(signal, 'message', ''),
                "detected_at": current_ts.isoformat(),
            }
            context.all_highlights_history.append(highlight_dict)
            print(
                "[ALERT]"
                f" lap {highlight_dict['lap']} {highlight_dict['vehicle_id']} "
                f"{highlight_dict['tag']} [{highlight_dict['severity']}] - "
                f"{highlight_dict['message']}",
                flush=True,
            )

    return {
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "current_timestamp": current_ts.isoformat(),
        "session_id": session_id,
        "vehicles": vehicles_payload,
        "all_highlights": context.all_highlights_history,
        "new_signals": [signal.to_dict() for signal in context.latest_signals],
    }


def stream_replay(
    telemetry: pd.DataFrame,
    source_path: Path,
    summary: Optional[Path],
    output_path: Path,
    speed: float,
    limit: Optional[int],
    max_sleep: float,
    vehicle_filter: Optional[str],
    start_lap: Optional[int],
    start_time: Optional[pd.Timestamp],
    *,
    session_id: Optional[str],
    session_type: str,
    track_id_override: Optional[str],
) -> None:
    highlight_map = load_highlights(summary)
    resolved_session, resolved_track = infer_session_metadata(
        source_path, output_path, session_id, track_id_override
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    event_bus = LiveEventBus()
    event_store = LiveEventStore(session_id=resolved_session, session_dir=output_path.parent)

    if vehicle_filter:
        telemetry = telemetry[telemetry["vehicle_id"] == vehicle_filter]

    rows_before_start_filter = len(telemetry)
    filter_applied = False
    filter_desc: Optional[str] = None
    if start_time is not None:
        telemetry = telemetry[telemetry["timestamp"] >= start_time]
        filter_applied = True
        filter_desc = f"timestamp >= {start_time.isoformat()}"
    elif start_lap is not None:
        if "lap" not in telemetry.columns:
            raise ValueError("--start-lap requires 'lap' column in telemetry data.")
        telemetry = telemetry[telemetry["lap"] >= start_lap]
        filter_applied = True
        filter_desc = f"lap >= {start_lap}"

    if telemetry.empty:
        raise ValueError(
            "No telemetry rows remain after applying vehicle/start filters."
        )

    if filter_applied:
        original_anchor = telemetry["timestamp"].iloc[0]
        telemetry = _rebase_timestamps(telemetry)
        rebased_anchor = telemetry["timestamp"].iloc[0]
        print(
            f"Starting replay from {filter_desc} "
            f"({len(telemetry)} rows of {rows_before_start_filter}); "
            f"rebased timestamps {original_anchor.isoformat()} -> {rebased_anchor.isoformat()}",
            flush=True,
        )

    effective_start_lap = start_lap
    if effective_start_lap is None and "lap" in telemetry.columns:
        effective_start_lap = int(telemetry["lap"].iloc[0])
    effective_start_lap = effective_start_lap or 1

    session_context = SessionContext(
        session_id=resolved_session,
        track_id=resolved_track,
        session_type=session_type,
        event_bus=event_bus,
        store=event_store,
        start_lap=effective_start_lap,
    )
    prediction_engine = PredictionEngine(session_context)
    signal_engine = SignalEngine(session=session_context, prediction_engine=prediction_engine)
    context = ReplayContext(
        speed=speed,
        max_sleep=max_sleep,
        session=session_context,
        prediction_engine=prediction_engine,
        signal_engine=signal_engine,
        event_bus=event_bus,
        event_store=event_store,
    )

    if vehicle_filter:
        telemetry = telemetry[telemetry["vehicle_id"] == vehicle_filter]
    if start_lap is not None and "lap" in telemetry.columns:
        telemetry = telemetry[telemetry["lap"] >= start_lap]
    rows: Iterable[pd.Series]
    if limit is not None:
        rows = telemetry.head(limit).itertuples(index=False, name=None)
    else:
        rows = telemetry.itertuples(index=False, name=None)
    columns = telemetry.columns.tolist()

    for row_values in rows:
        row = pd.Series(row_values, index=columns)
        current_ts = row["timestamp"]
        maybe_sleep(context, current_ts)
        if context.prediction_engine is not None:
            context.prediction_engine.process_row(row)
        signals: list[SignalEvent] = []
        if context.signal_engine is not None:
            signals = context.signal_engine.process_row(row)
        context.latest_signals = signals
        state = update_state(context, row)
        report = build_report(context, current_ts, highlight_map)
        with output_path.open("w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
        # Also mirror a concise console line
        speed_str = f"{state.speed:.1f}" if state.speed is not None else "n/a"
        throttle_str = (
            f"{state.throttle_pct:.1f}" if state.throttle_pct is not None else "n/a"
        )
        print(
            f"[{current_ts}] {state.vehicle_id} lap {state.lap} "
            f"speed={speed_str} throttle={throttle_str}",
            flush=True,
        )

    # Flush remaining laps to surface end-of-race signals
    if context.prediction_engine is not None:
        context.prediction_engine.flush()
    final_signals: list[SignalEvent] = []
    if context.signal_engine is not None:
        final_signals = context.signal_engine.flush()
    if final_signals and context.last_timestamp is not None:
        context.latest_signals = final_signals
        final_report = build_report(context, context.last_timestamp, highlight_map)
        with output_path.open("w", encoding="utf-8") as handle:
            json.dump(final_report, handle, indent=2)


def parse_args(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay processed telemetry as a real-time JSON feed."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("processed/barber_r1/telemetry_wide_sorted.parquet"),
        help="Path to telemetry parquet/CSV file (sorted recommended).",
    )
    parser.add_argument(
        "--summary",
        type=Path,
        default=Path("processed/barber_r1/lap_summary.csv"),
        help="Optional lap_summary.csv to surface highlight tags.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("processed/barber_r1/replay/live_report.json"),
        help="Destination JSON file for live report updates.",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=DEFAULT_SPEED,
        help="Replay speed factor (higher = faster than real time).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Optional limit on number of telemetry rows to replay (for testing).",
    )
    parser.add_argument(
        "--max-sleep",
        type=float,
        default=DEFAULT_MAX_SLEEP,
        help="Maximum sleep between samples (seconds) to avoid long idle gaps.",
    )
    parser.add_argument(
        "--vehicle",
        type=str,
        help="Optional vehicle_id to replay (filters telemetry to one car).",
    )
    start_group = parser.add_mutually_exclusive_group()
    start_group.add_argument(
        "--start-lap",
        type=int,
        help="Optional lap number to start replay from (skips earlier laps).",
    )
    start_group.add_argument(
        "--start-time",
        type=_parse_start_time_arg,
        help="ISO8601 timestamp to start replay from (UTC assumed when missing).",
    )
    parser.add_argument(
        "--session-id",
        type=str,
        help="Optional session identifier used for event storage.",
    )
    parser.add_argument(
        "--session-type",
        type=str,
        choices=("qualifying", "race", "practice"),
        default="qualifying",
        help="Session type feeds prediction model selection.",
    )
    parser.add_argument(
        "--track-id",
        type=str,
        help="Optional track identifier override (defaults to parent folder of source).",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Optional[Iterable[str]] = None) -> None:
    args = parse_args(argv)
    telemetry = load_telemetry(args.source)
    try:
        stream_replay(
            telemetry=telemetry,
            source_path=args.source,
            summary=args.summary,
            output_path=args.output,
            speed=args.speed,
            limit=args.limit,
            max_sleep=args.max_sleep,
            vehicle_filter=args.vehicle,
            start_lap=args.start_lap,
            start_time=args.start_time,
            session_id=args.session_id,
            session_type=args.session_type,
            track_id_override=args.track_id,
        )
    except KeyboardInterrupt:
        print("Replay interrupted.", file=sys.stderr)


if __name__ == "__main__":
    main()
