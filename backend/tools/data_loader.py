"""Historical data access helpers for prediction models."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
PROCESSED_ROOT = REPO_ROOT / "processed"


def _iter_candidate_files(track_id: str, pattern: str) -> Iterable[Path]:
    root = PROCESSED_ROOT / track_id
    if not root.exists():
        return []
    return root.rglob(pattern)


@lru_cache(maxsize=256)
def load_driver_baseline(driver_id: str, track_id: str) -> Dict[str, Optional[float]]:
    lap_times: list[float] = []
    for path in _iter_candidate_files(track_id, "lap_summary.csv"):
        try:
            df = pd.read_csv(path)
        except (OSError, pd.errors.EmptyDataError):
            continue
        if "vehicle_id" not in df.columns:
            continue
        vehicle_df = df[df["vehicle_id"] == driver_id]
        column = None
        for candidate in ("lap_duration_s", "lap_time_s", "time_seconds"):
            if candidate in vehicle_df.columns:
                column = candidate
                break
        if column is None:
            continue
        times = pd.to_numeric(vehicle_df[column], errors="coerce").dropna()
        lap_times.extend(float(x) for x in times.tolist())

    if not lap_times:
        return get_track_average(track_id)

    values = np.array(lap_times, dtype=float)
    return {
        "best_time": float(np.min(values)),
        "avg_time": float(np.mean(values)),
        "std_time": float(np.std(values)),
        "sample_count": int(values.size),
        "percentile_95": float(np.percentile(values, 95)),
    }


@lru_cache(maxsize=128)
def get_track_average(track_id: str) -> Dict[str, Optional[float]]:
    lap_times: list[float] = []
    for path in _iter_candidate_files(track_id, "lap_summary.csv"):
        try:
            df = pd.read_csv(path)
        except (OSError, pd.errors.EmptyDataError):
            continue
        column = None
        for candidate in ("lap_duration_s", "lap_time_s", "time_seconds"):
            if candidate in df.columns:
                column = candidate
                break
        if column is None:
            continue
        times = pd.to_numeric(df[column], errors="coerce").dropna()
        lap_times.extend(float(x) for x in times.tolist())

    if not lap_times:
        # Fallback baseline if no data exists
        return {
            "best_time": None,
            "avg_time": None,
            "std_time": None,
            "sample_count": 0,
            "percentile_95": None,
        }

    values = np.array(lap_times, dtype=float)
    return {
        "best_time": float(np.min(values)),
        "avg_time": float(np.mean(values)),
        "std_time": float(np.std(values)),
        "sample_count": int(values.size),
        "percentile_95": float(np.percentile(values, 95)),
    }


@lru_cache(maxsize=256)
def load_tire_profile(compound: str, track_id: str) -> Dict[str, float]:
    """Approximate tire degradation curve from lap summaries.

    Many processed exports do not include compound data; return heuristics when absent.
    """
    degradation: Dict[int, list[float]] = {}
    includes_compound = False
    for path in _iter_candidate_files(track_id, "lap_summary.csv"):
        try:
            df = pd.read_csv(path)
        except (OSError, pd.errors.EmptyDataError):
            continue
        if "tire_compound" not in df.columns or "lap_duration_s" not in df.columns:
            continue
        includes_compound = True
        subset = df[df["tire_compound"] == compound]
        if subset.empty:
            continue
        if "stint" in subset.columns:
            groups = subset.groupby("stint")
        else:
            groups = [("_all", subset)]
        for _, stint_df in groups:
            stint_df = stint_df.sort_values("lap")
            lap_values = pd.to_numeric(stint_df["lap_duration_s"], errors="coerce").dropna().tolist()
            for age_idx, value in enumerate(lap_values):
                degradation.setdefault(age_idx, []).append(float(value))

    if not includes_compound or not degradation:
        # Heuristic fallback describes mild linear wear.
        return {
            "compound": compound,
            "base_lap_time": 95.0,
            "wear_seconds_per_lap": 0.08,
            "cliff_lap": 18,
        }

    mean_curve = {age: float(np.mean(values)) for age, values in degradation.items()}
    slope = (
        (mean_curve[max(mean_curve)] - mean_curve[min(mean_curve)])
        / max(1, max(mean_curve) - min(mean_curve))
    )
    return {
        "compound": compound,
        "base_lap_time": mean_curve.get(0, np.mean(list(mean_curve.values()))),
        "wear_seconds_per_lap": slope,
        "cliff_lap": int(np.percentile(list(mean_curve.keys()), 90)),
        "curve": mean_curve,
    }


def dump_baseline_debug(session_dir: Path, data: dict) -> None:
    """Write baseline snapshot to disk to aid debugging."""
    session_dir.mkdir(parents=True, exist_ok=True)
    path = session_dir / "baseline_debug.json"
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)


__all__ = [
    "load_driver_baseline",
    "load_tire_profile",
    "get_track_average",
    "dump_baseline_debug",
]
