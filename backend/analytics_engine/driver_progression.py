"""
Driver progression analytics built on top of lap metrics.

The functions in this module interpret how each driver (vehicle_id) evolves
across races, estimating improvements in pace, consistency, and driving style.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable

import numpy as np
import pandas as pd

SEQUENCE_ORDER = ["vehicle_id", "track_slug", "race_number", "session_id"]


@dataclass(frozen=True)
class ProgressionMetrics:
    vehicle_id: str
    races_completed: int
    tracks_covered: int
    total_laps: int
    best_lap_s: float
    best_session_id: str
    avg_lap_s_overall: float
    lap_time_improvement_pct: float
    lap_time_trend_s_per_race: float
    consistency_overall_pct: float
    consistency_improvement_pct: float
    consistency_trend_pct_per_race: float
    throttle_trend_pct_per_race: float
    smoothness_trend_per_race: float
    pace_delta_rate_pct: float
    skill_classification: str
    latest_session_id: str


def _weighted_average(values: pd.Series, weights: pd.Series) -> float:
    values = values.astype(float)
    weights = weights.astype(float)
    mask = (~values.isna()) & (~weights.isna())
    if not mask.any():
        return float("nan")
    total_weight = weights[mask].sum()
    if total_weight == 0:
        return float("nan")
    return float((values[mask] * weights[mask]).sum() / total_weight)


def _linear_trend(series: pd.Series, order: pd.Series) -> float:
    if series.count() < 2:
        return float("nan")
    x = order.astype(float)
    y = series.astype(float)
    x_mean = x.mean()
    y_mean = y.mean()
    denom = np.square(x - x_mean).sum()
    if denom == 0:
        return float("nan")
    return float(((x - x_mean) * (y - y_mean)).sum() / denom)


def _classify_skill(avg_lap: float, consistency_pct: float, improvement_pct: float) -> str:
    if np.isnan(avg_lap) or np.isnan(consistency_pct):
        return "insufficient_data"

    # Simple heuristic: tighter consistency and positive improvement indicate higher skill.
    if consistency_pct <= 1.0 and improvement_pct >= 2.0:
        return "advanced"
    if consistency_pct <= 2.5 and improvement_pct >= 0.5:
        return "intermediate"
    return "developing"


def build_driver_progression(lap_metrics: pd.DataFrame) -> pd.DataFrame:
    """
    Compute progression metrics per vehicle across all available races.

    Parameters
    ----------
    lap_metrics:
        DataFrame resulting from :func:`analytics_engine.lap_metrics.compute_lap_metrics`.

    Returns
    -------
    pandas.DataFrame
        One record per ``vehicle_id`` with aggregate progression metrics.
    """
    if lap_metrics.empty:
        return pd.DataFrame(columns=[field for field in ProgressionMetrics.__annotations__])

    df = lap_metrics.copy()
    df = df.sort_values(SEQUENCE_ORDER)
    df["race_sequence"] = df.groupby("vehicle_id").cumcount() + 1

    records: list[Dict[str, float | str]] = []

    for vehicle_id, group in df.groupby("vehicle_id"):
        group = group.sort_values("race_sequence")
        races_completed = int(group.shape[0])
        tracks_covered = int(group["track_slug"].nunique())
        lap_counts = group["lap_count"] if "lap_count" in group.columns else pd.Series(1, index=group.index)
        total_laps = int(lap_counts.sum())

        best_row = group.loc[group["best_lap_s"].idxmin()] if group["best_lap_s"].notna().any() else group.iloc[0]

        avg_lap_overall = _weighted_average(group["avg_lap_s"], lap_counts)
        consistency_source = (
            group["lap_std_pct"]
            if "lap_std_pct" in group.columns
            else pd.Series(np.nan, index=group.index)
        )
        consistency_overall_pct = _weighted_average(consistency_source, lap_counts)

        first_avg = group["avg_lap_s"].iloc[0]
        last_avg = group["avg_lap_s"].iloc[-1]
        if np.isnan(first_avg) or first_avg == 0 or np.isnan(last_avg):
            lap_time_improvement_pct = float("nan")
        else:
            lap_time_improvement_pct = float((first_avg - last_avg) / first_avg * 100)

        consistency_series = (
            group["lap_std_pct"]
            if "lap_std_pct" in group.columns
            else pd.Series(np.nan, index=group.index)
        )
        first_consistency = consistency_series.iloc[0]
        last_consistency = consistency_series.iloc[-1]
        if np.isnan(first_consistency) or first_consistency == 0 or np.isnan(last_consistency):
            consistency_improvement_pct = float("nan")
        else:
            consistency_improvement_pct = float((first_consistency - last_consistency) / first_consistency * 100)

        lap_time_trend = _linear_trend(group["avg_lap_s"].dropna(), group["race_sequence"].loc[group["avg_lap_s"].notna()])
        consistency_trend = _linear_trend(
            consistency_series.dropna(),
            group["race_sequence"].loc[consistency_series.notna()],
        )

        throttle_series = (
            group["high_throttle_lap_pct"]
            if "high_throttle_lap_pct" in group.columns
            else pd.Series(dtype=float)
        )
        throttle_trend = (
            _linear_trend(throttle_series.dropna(), group["race_sequence"].loc[throttle_series.notna()])
            if not throttle_series.empty
            else float("nan")
        )

        smoothness_series = (
            group["steering_variability"]
            if "steering_variability" in group.columns
            else pd.Series(dtype=float)
        )
        smoothness_trend = (
            _linear_trend(smoothness_series.dropna(), group["race_sequence"].loc[smoothness_series.notna()])
            if not smoothness_series.empty
            else float("nan")
        )

        pace_delta_series = (
            group["pace_delta_rate_pct"]
            if "pace_delta_rate_pct" in group.columns
            else pd.Series(dtype=float)
        )
        pace_delta_rate = float(pace_delta_series.mean()) if not pace_delta_series.empty else float("nan")

        skill_classification = _classify_skill(avg_lap_overall, consistency_overall_pct, lap_time_improvement_pct)

        records.append(
            {
                "vehicle_id": vehicle_id,
                "races_completed": races_completed,
                "tracks_covered": tracks_covered,
                "total_laps": total_laps,
                "best_lap_s": float(best_row["best_lap_s"]),
                "best_session_id": str(best_row["session_id"]),
                "avg_lap_s_overall": float(avg_lap_overall),
                "lap_time_improvement_pct": lap_time_improvement_pct,
                "lap_time_trend_s_per_race": lap_time_trend,
                "consistency_overall_pct": float(consistency_overall_pct),
                "consistency_improvement_pct": consistency_improvement_pct,
                "consistency_trend_pct_per_race": consistency_trend,
                "throttle_trend_pct_per_race": throttle_trend,
                "smoothness_trend_per_race": smoothness_trend,
                "pace_delta_rate_pct": pace_delta_rate,
                "skill_classification": skill_classification,
                "latest_session_id": str(group.iloc[-1]["session_id"]),
            }
        )

    result = pd.DataFrame.from_records(records)
    return result.sort_values("vehicle_id").reset_index(drop=True)


__all__ = ["build_driver_progression"]
