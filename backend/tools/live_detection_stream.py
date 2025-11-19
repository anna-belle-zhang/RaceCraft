#!/usr/bin/env python3
"""
Stream lap-summary analytics as a live detection feed.

This helper replays `lap_summary.csv` rows (for example, Barber R1) and
publishes an incremental JSON report that mirrors the Driver Improvement
scoring logic. Dashboards such as `live_detection.py` can poll the output
file to visualise real-time coaching alerts during a replay.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.driver_performance_analyzer import (
    categorize_moment,
    generate_improvement_suggestions,
)
DEFAULT_SUMMARY = REPO_ROOT / "processed" / "barber-r1" / "lap_summary.csv"
DEFAULT_OUTPUT = REPO_ROOT / "processed" / "barber-r1" / "replay" / "live_detection.json"
ROSTER_PATH = REPO_ROOT / "data" / "vehicle_roster_data.json"


def _to_float(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result):
        return None
    return result


def _default_driver_level(vehicle_id: str) -> str:
    if vehicle_id.endswith(("000", "001", "002")):
        return "Professional"
    return "Amateur"


def _load_driver_levels() -> Dict[str, str]:
    if not ROSTER_PATH.exists():
        return {}
    try:
        data = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    mapping: Dict[str, str] = {}
    for entry in data:
        vehicle_id = entry.get("vehicle_id")
        driver_level = entry.get("driver_level")
        if vehicle_id and isinstance(driver_level, str):
            mapping[vehicle_id] = driver_level
    return mapping


@dataclass
class VehicleState:
    vehicle_id: str
    driver_level: str
    track_name: str
    race_label: str
    moments: List[Dict[str, object]] = field(default_factory=list)
    best_lap_time: Optional[float] = None

    def add_record(self, record: Dict[str, object]) -> Dict[str, object]:
        """Score the lap, append to history, and return the moment payload."""
        category, score, moment_type = categorize_moment(record, self.track_name)

        lap_number = int(record.get("lap", 0) or 0)
        lap_duration = _to_float(record.get("lap_duration_s"))
        throttle_mean = _to_float(record.get("throttle_pct_mean"))
        brake_max = _to_float(record.get("brake_pct_max"))
        speed_max = _to_float(record.get("speed_max"))
        lateral_g = _to_float(record.get("accy_can_mean"))

        if lap_duration is not None:
            if self.best_lap_time is None:
                self.best_lap_time = lap_duration
            else:
                self.best_lap_time = min(self.best_lap_time, lap_duration)

        moment = {
            "lap_number": lap_number,
            "category": category,
            "score": float(score),
            "moment_type": moment_type,
            "lap_duration": lap_duration,
            "best_lap": self.best_lap_time,
            "throttle_mean": throttle_mean,
            "brake_max": brake_max,
            "speed_max": speed_max,
            "lateral_g": lateral_g,
            "brake_fade": bool(record.get("brake_fade_flag")),
            "rpm_drop": bool(record.get("rpm_drop_flag")),
            "throttle_spike": bool(record.get("throttle_spike_flag")),
            "highlight_tags": record.get("highlight_tags"),
            "timestamp": pd.Timestamp.utcnow().isoformat(),
        }

        self.moments.append(moment)
        return moment

    def _statistics(self) -> Dict[str, int]:
        counts = Counter(moment["category"] for moment in self.moments)
        return {
            "excellent_laps": counts.get("excellent", 0),
            "good_laps": counts.get("good", 0),
            "average_laps": counts.get("average", 0),
            "mistake_laps": counts.get("mistake", 0),
            "critical_errors": counts.get("critical_error", 0),
            "brake_fade_count": sum(1 for m in self.moments if m.get("brake_fade")),
            "rpm_drops": sum(1 for m in self.moments if m.get("rpm_drop")),
            "throttle_spikes": sum(1 for m in self.moments if m.get("throttle_spike")),
        }

    def _scores(self) -> List[float]:
        return [float(m["score"]) for m in self.moments if m.get("score") is not None]

    def analysis_payload(self) -> Dict[str, object]:
        scores = self._scores()
        return {
            "driver_id": self.vehicle_id,
            "driver_level": self.driver_level,
            "track": self.track_name,
            "race": self.race_label,
            "total_laps": len(self.moments),
            "avg_quality_score": float(np.mean(scores)) if scores else 0.0,
            "best_quality_score": float(np.max(scores)) if scores else 0.0,
            "worst_quality_score": float(np.min(scores)) if scores else 0.0,
            "moments": self.moments,
            "statistics": self._statistics(),
        }

    def latest_payload(
        self, *, history_limit: int, include_suggestions: bool = True
    ) -> Dict[str, object]:
        if not self.moments:
            return {}
        analysis = self.analysis_payload()
        suggestions: List[Dict[str, object]] = []
        if include_suggestions:
            suggestions = generate_improvement_suggestions(analysis)
        latest = self.moments[-1]
        history = self.moments[-history_limit:] if history_limit else self.moments
        return {
            "driver_level": self.driver_level,
            "lap": latest["lap_number"],
            "score": latest["score"],
            "category": latest["category"],
            "moment_type": latest["moment_type"],
            "avg_score": analysis["avg_quality_score"],
            "best_score": analysis["best_quality_score"],
            "worst_score": analysis["worst_quality_score"],
            "statistics": analysis["statistics"],
            "history": [
                {
                    "lap": m["lap_number"],
                    "score": m["score"],
                    "category": m["category"],
                    "moment_type": m["moment_type"],
                    "timestamp": m["timestamp"],
                }
                for m in history
            ],
            "suggestions": suggestions,
        }


def load_lap_summary(path: Path, *, vehicles: Optional[Iterable[str]]) -> pd.DataFrame:
    df = pd.read_csv(path)
    if vehicles:
        df = df[df["vehicle_id"].isin(set(vehicles))]
    df = df.sort_values(["lap", "vehicle_id"]).reset_index(drop=True)
    return df


def build_feed_payload(
    track_name: str,
    race_label: str,
    vehicle_states: Dict[str, VehicleState],
    *,
    history_limit: int,
) -> Dict[str, object]:
    vehicles_payload: Dict[str, object] = {}
    for vehicle_id, state in vehicle_states.items():
        vehicles_payload[vehicle_id] = state.latest_payload(
            history_limit=history_limit, include_suggestions=True
        )
    return {
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "track": track_name,
        "race": race_label,
        "vehicles": vehicles_payload,
    }


def stream_detection(
    *,
    summary_path: Path,
    output_path: Path,
    track_name: str,
    race_label: str,
    speed: float,
    sleep_base: float,
    history_limit: int,
    vehicles_filter: Optional[Iterable[str]],
    loop: bool,
    verbose: bool,
) -> None:
    driver_levels = _load_driver_levels()
    while True:
        df = load_lap_summary(summary_path, vehicles=vehicles_filter)
        if df.empty:
            raise ValueError(f"No lap data loaded from {summary_path}.")
        states: Dict[str, VehicleState] = {}

        for record in df.to_dict(orient="records"):
            vehicle_id = str(record.get("vehicle_id") or "")
            if not vehicle_id:
                continue
            state = states.get(vehicle_id)
            if state is None:
                level = driver_levels.get(vehicle_id, _default_driver_level(vehicle_id))
                states[vehicle_id] = state = VehicleState(
                    vehicle_id=vehicle_id,
                    driver_level=level,
                    track_name=track_name,
                    race_label=race_label,
                )
            state.add_record(record)

            feed = build_feed_payload(
                track_name=track_name,
                race_label=race_label,
                vehicle_states=states,
                history_limit=history_limit,
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(feed, indent=2), encoding="utf-8")
            if verbose:
                lap_number = state.moments[-1]["lap_number"]
                print(
                    f"[{pd.Timestamp.utcnow().isoformat()}] "
                    f"{vehicle_id} lap {lap_number}: {state.moments[-1]['category']} "
                    f"(score={state.moments[-1]['score']:.2f})",
                    flush=True,
                )
            time.sleep(max(0.0, sleep_base / max(1.0, speed)))

        if not loop:
            break


def parse_args(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay lap_summary analytics as a live detection stream."
    )
    parser.add_argument(
        "--summary",
        type=Path,
        default=DEFAULT_SUMMARY,
        help="Path to lap_summary.csv (default: Barber R1).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Destination JSON file for live detection payloads.",
    )
    parser.add_argument(
        "--track",
        type=str,
        default="Barber Motorsports Park",
        help="Canonical track name used by categorize_moment.",
    )
    parser.add_argument(
        "--race",
        type=str,
        default="Race 1",
        help="Race label stored in the output payload.",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=30.0,
        help="Speed multiplier; higher values shorten the sleep between updates.",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.25,
        help="Base sleep interval (seconds) between lap updates before applying --speed.",
    )
    parser.add_argument(
        "--history",
        type=int,
        default=10,
        help="Number of recent laps to include per vehicle in the payload history.",
    )
    parser.add_argument(
        "--vehicle",
        action="append",
        help="Optional vehicle_id(s) to replay. Specify multiple times for several cars.",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="If set, restart the stream once the file has been replayed.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print lap updates to stdout while streaming.",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Optional[Iterable[str]] = None) -> None:
    args = parse_args(argv)
    try:
        stream_detection(
            summary_path=args.summary,
            output_path=args.output,
            track_name=args.track,
            race_label=args.race,
            speed=args.speed,
            sleep_base=args.sleep,
            history_limit=max(1, args.history),
            vehicles_filter=args.vehicle,
            loop=args.loop,
            verbose=args.verbose,
        )
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
