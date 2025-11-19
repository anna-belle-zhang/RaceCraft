"""
Lap-level metric computation utilities.

The functions in this module reduce lap-by-lap telemetry summaries into race
session metrics per vehicle. These outputs power downstream progression,
comparison, and dashboard features.
"""

from __future__ import annotations

from typing import Dict, Iterable

import numpy as np
import pandas as pd

_GROUP_COLUMNS = [
    "track_slug",
    "track_label",
    "race_number",
    "session_id",
    "vehicle_id",
]


def _ensure_metadata_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Guarantee required metadata columns with sensible defaults."""
    out = df.copy()
    if "track_slug" not in out.columns:
        out["track_slug"] = "unknown_track"
    if "track_label" not in out.columns:
        out["track_label"] = out["track_slug"].astype(str).str.replace("_", " ").str.title()
    if "session_id" not in out.columns:
        raise ValueError("lap_summary is missing required column 'session_id'")
    if "race_number" not in out.columns:
        race_no = (
            out["session_id"]
            .astype(str)
            .str.extract(r"r(\d+)", expand=False)
            .astype(float)
        )
        out["race_number"] = race_no.fillna(0).astype(int)
    return out


def _linear_slope(x: Iterable[float], y: Iterable[float]) -> float:
    """Return slope of least squares line for (x, y) pairs."""
    x_arr = np.asarray(list(x), dtype=float)
    y_arr = np.asarray(list(y), dtype=float)
    if x_arr.size < 2:
        return float("nan")
    x_mean = x_arr.mean()
    y_mean = y_arr.mean()
    denom = np.square(x_arr - x_mean).sum()
    if denom == 0:
        return float("nan")
    return float(((x_arr - x_mean) * (y_arr - y_mean)).sum() / denom)


def _as_bool(series: pd.Series) -> pd.Series:
    """Coerce a pandas Series to boolean semantics."""
    if series.dtype == bool:
        return series
    return series.astype(str).str.lower().isin({"true", "1", "yes"})


def _collect_highlight_tags(series: pd.Series) -> str:
    tags: set[str] = set()
    for value in series.dropna():
        if not isinstance(value, str):
            continue
        for tag in value.split("|"):
            tag = tag.strip()
            if tag:
                tags.add(tag)
    return ",".join(sorted(tags))


def compute_lap_metrics(lap_summary: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregate lap-level telemetry summaries into race session metrics.

    Parameters
    ----------
    lap_summary:
        Consolidated lap-by-lap dataframe produced by :func:`load_lap_summary`.

    Returns
    -------
    pandas.DataFrame
        One record per vehicle per race session with computed metrics.
    """
    required = {"vehicle_id", "lap", "lap_duration_s", "session_id"}
    missing = required - set(lap_summary.columns)
    if missing:
        raise ValueError(f"lap_summary is missing required columns: {sorted(missing)}")

    lap_summary = _ensure_metadata_columns(lap_summary)

    # Ensure lap numbers are numeric for trend calculations.
    lap_summary["lap"] = pd.to_numeric(lap_summary["lap"], errors="coerce")

    records: list[Dict[str, float | str]] = []
    for key, group in lap_summary.groupby(_GROUP_COLUMNS, dropna=False):
        group = group.copy()
        metrics: Dict[str, float | str] = dict(zip(_GROUP_COLUMNS, key))

        durations = group["lap_duration_s"].astype(float)
        durations_valid = durations.dropna()

        metrics["lap_count"] = int(durations_valid.size)
        metrics["completed_laps"] = metrics["lap_count"]
        metrics["best_lap_s"] = float(durations_valid.min()) if not durations_valid.empty else float("nan")
        metrics["worst_lap_s"] = float(durations_valid.max()) if not durations_valid.empty else float("nan")
        metrics["avg_lap_s"] = float(durations_valid.mean()) if not durations_valid.empty else float("nan")
        metrics["median_lap_s"] = float(durations_valid.median()) if not durations_valid.empty else float("nan")
        metrics["p90_lap_s"] = float(durations_valid.quantile(0.90)) if not durations_valid.empty else float("nan")
        metrics["lap_std_s"] = (
            float(durations_valid.std(ddof=0)) if durations_valid.size >= 2 else float("nan")
        )
        if not np.isnan(metrics["avg_lap_s"]) and metrics["avg_lap_s"] != 0:
            metrics["lap_std_pct"] = (
                float(metrics["lap_std_s"] / metrics["avg_lap_s"] * 100.0)
                if not np.isnan(metrics["lap_std_s"])
                else float("nan")
            )
        else:
            metrics["lap_std_pct"] = float("nan")

        slope = _linear_slope(group["lap"].dropna(), durations.loc[group["lap"].notna()])
        metrics["lap_time_trend_s_per_lap"] = slope

        # Speed metrics
        if "speed_mean" in group.columns:
            metrics["avg_speed"] = float(group["speed_mean"].mean())
        if "speed_max" in group.columns:
            metrics["max_speed"] = float(group["speed_max"].max())

        # Powertrain metrics
        if "nmot_mean" in group.columns:
            metrics["avg_rpm"] = float(group["nmot_mean"].mean())
        if "nmot_max" in group.columns:
            metrics["max_rpm"] = float(group["nmot_max"].max())

        # Throttle & brake behaviour
        if "throttle_pct_mean" in group.columns:
            throttle = group["throttle_pct_mean"].astype(float)
            metrics["throttle_mean_pct"] = float(throttle.mean())
            metrics["high_throttle_lap_pct"] = float((throttle >= 90).mean() * 100)
        if "throttle_pct_mean_diff" in group.columns:
            metrics["throttle_mean_diff_pct"] = float(group["throttle_pct_mean_diff"].astype(float).mean())

        if "brake_pct_mean" in group.columns:
            metrics["brake_mean_pct"] = float(group["brake_pct_mean"].astype(float).mean())
        if "brake_pct_max" in group.columns:
            brake_max = group["brake_pct_max"].astype(float)
            metrics["brake_max_pct"] = float(brake_max.mean())
            metrics["aggressive_braking_lap_pct"] = float((brake_max >= 80).mean() * 100)
        if "brake_pct_max_diff" in group.columns:
            metrics["brake_max_diff_pct"] = float(group["brake_pct_max_diff"].astype(float).mean())

        if "gear_max" in group.columns:
            metrics["max_gear_used"] = float(group["gear_max"].max())

        # Vehicle dynamics
        if "accx_can_mean" in group.columns:
            metrics["longitudinal_g_mean"] = float(group["accx_can_mean"].astype(float).mean())
        if "accy_can_mean" in group.columns:
            metrics["lateral_g_mean"] = float(group["accy_can_mean"].astype(float).mean())
        if "steering_angle_mean" in group.columns:
            steering = group["steering_angle_mean"].astype(float)
            metrics["steering_mean"] = float(steering.mean())
            metrics["steering_variability"] = float(steering.std(ddof=0))

        if "sample_count" in group.columns:
            metrics["avg_samples_per_lap"] = float(group["sample_count"].astype(float).mean())

        # Quality flags
        if "pace_delta_flag" in group.columns:
            pace_flags = _as_bool(group["pace_delta_flag"])
            metrics["pace_delta_rate_pct"] = float(pace_flags.mean() * 100)
        if "rpm_drop_flag" in group.columns:
            metrics["rpm_drop_rate_pct"] = float(_as_bool(group["rpm_drop_flag"]).mean() * 100)
        if "brake_fade_flag" in group.columns:
            metrics["brake_fade_rate_pct"] = float(_as_bool(group["brake_fade_flag"]).mean() * 100)
        if "throttle_spike_flag" in group.columns:
            metrics["throttle_spike_rate_pct"] = float(_as_bool(group["throttle_spike_flag"]).mean() * 100)

        if "highlight_tags" in group.columns:
            metrics["highlight_tags"] = _collect_highlight_tags(group["highlight_tags"])

        records.append(metrics)

    result = pd.DataFrame.from_records(records)
    metric_cols = [
        col for col in result.columns if col not in _GROUP_COLUMNS
    ]
    ordered_cols = _GROUP_COLUMNS + sorted(metric_cols)
    return result[ordered_cols]


__all__ = ["compute_lap_metrics"]
