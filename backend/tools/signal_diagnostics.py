"""Utility script to profile signal detector outputs on a telemetry dataset."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
import sys

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.signal_detectors import SignalEngine


def iter_events(df: pd.DataFrame, limit: int | None = None) -> list[dict[str, Any]]:
    engine = SignalEngine()
    events: list[dict[str, Any]] = []
    rows_iter = df.itertuples(index=False)
    if limit is not None:
        rows_iter = (row for idx, row in enumerate(rows_iter) if idx < limit)
    for row in rows_iter:
        events.extend(event.to_dict() for event in engine.process_row(row._asdict()))
    events.extend(event.to_dict() for event in engine.flush())
    return events


def summarize(events: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    count_by_signal = Counter(event["signal"] for event in events)
    summary["count_by_signal"] = dict(count_by_signal)

    severity_counter = Counter(
        (event["signal"], event.get("severity", "info")) for event in events
    )
    severity_summary: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for (signal, severity), count in severity_counter.items():
        severity_summary[signal][severity] += count
    summary["severity_breakdown"] = {k: dict(v) for k, v in severity_summary.items()}

    brake_cv = [
        event["metrics"].get("cv_percent")
        for event in events
        if event["signal"] == "brake_point_consistency"
        and isinstance(event.get("metrics"), dict)
        and event["metrics"].get("cv_percent") is not None
    ]
    if brake_cv:
        summary["brake_point_cv_mean"] = mean(brake_cv)

    throttle_jerk = [
        event["metrics"].get("jerk_rms")
        for event in events
        if event["signal"] == "throttle_smoothness"
        and isinstance(event.get("metrics"), dict)
        and event["metrics"].get("jerk_rms") is not None
    ]
    if throttle_jerk:
        summary["throttle_jerk_mean"] = mean(throttle_jerk)

    lap_cv = [
        event["metrics"].get("cv_percent")
        for event in events
        if event["signal"] == "lap_consistency"
        and isinstance(event.get("metrics"), dict)
        and event["metrics"].get("cv_percent") is not None
    ]
    if lap_cv:
        summary["lap_consistency_cv_mean"] = mean(lap_cv)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile signal detector outputs.")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--limit", type=int, help="Optional number of rows to evaluate.")
    parser.add_argument("--vehicle", help="Filter to a specific vehicle ID.")
    parser.add_argument("--output-json", type=Path, help="Optional path to write raw events.")
    args = parser.parse_args()

    df = pd.read_parquet(args.source)
    if args.vehicle:
        df = df[df["vehicle_id"] == args.vehicle]
    events = iter_events(df, limit=args.limit)
    summary = summarize(events)

    print(json.dumps(summary, indent=2))
    if args.output_json:
        args.output_json.write_text(json.dumps(events, indent=2))


if __name__ == "__main__":
    main()
