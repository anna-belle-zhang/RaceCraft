"""
Vehicle-level analytics summarising performance across races.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np
import pandas as pd


def summarise_vehicle_performance(lap_metrics: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregate race metrics per vehicle to highlight setup and reliability trends.

    Parameters
    ----------
    lap_metrics:
        Output from :func:`analytics_engine.lap_metrics.compute_lap_metrics`.

    Returns
    -------
    pandas.DataFrame
        One row per ``vehicle_id`` summarising cross-race performance.
    """
    if lap_metrics.empty:
        return pd.DataFrame(
            columns=[
                "vehicle_id",
                "races_entered",
                "tracks_entered",
                "total_laps",
                "best_lap_s",
                "best_session_id",
                "avg_best_lap_s",
                "weighted_avg_lap_s",
                "avg_speed",
                "max_speed",
                "avg_high_throttle_pct",
                "avg_brake_aggression_pct",
                "issue_rate_pct",
            ]
        )

    records: List[Dict[str, float | str]] = []

    for vehicle_id, group in lap_metrics.groupby("vehicle_id"):
        lap_counts = group["lap_count"] if "lap_count" in group.columns else pd.Series(1, index=group.index)
        total_laps = int(lap_counts.sum())

        best_idx = group["best_lap_s"].idxmin() if group["best_lap_s"].notna().any() else group.index[0]
        best_row = group.loc[best_idx]

        weighted_avg_lap = (
            (group["avg_lap_s"] * lap_counts).sum() / lap_counts.sum()
            if lap_counts.sum() != 0
            else np.nan
        )

        issue_columns = [col for col in ["brake_fade_rate_pct", "rpm_drop_rate_pct", "throttle_spike_rate_pct"] if col in group.columns]
        if issue_columns:
            issue_rate = float(group[issue_columns].mean(axis=1).mean())
        else:
            issue_rate = float("nan")

        records.append(
            {
                "vehicle_id": vehicle_id,
                "races_entered": int(group.shape[0]),
                "tracks_entered": int(group["track_slug"].nunique()),
                "total_laps": total_laps,
                "best_lap_s": float(best_row["best_lap_s"]),
                "best_session_id": str(best_row["session_id"]),
                "avg_best_lap_s": float(group["best_lap_s"].mean()),
                "weighted_avg_lap_s": float(weighted_avg_lap),
                "avg_speed": float(group.get("avg_speed", pd.Series(dtype=float)).mean()),
                "max_speed": float(group.get("max_speed", pd.Series(dtype=float)).max()),
                "avg_high_throttle_pct": float(group.get("high_throttle_lap_pct", pd.Series(dtype=float)).mean()),
                "avg_brake_aggression_pct": float(group.get("aggressive_braking_lap_pct", pd.Series(dtype=float)).mean()),
                "issue_rate_pct": issue_rate,
            }
        )

    result = pd.DataFrame.from_records(records)
    return result.sort_values("vehicle_id").reset_index(drop=True)


__all__ = ["summarise_vehicle_performance"]
