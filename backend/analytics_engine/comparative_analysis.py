"""
Comparative analytics utilities for head-to-head and field benchmarks.
"""

from __future__ import annotations

from itertools import combinations
from typing import Dict, List

import numpy as np
import pandas as pd

SESSION_COLUMNS = ["track_slug", "track_label", "race_number", "session_id"]


def build_head_to_head_matrix(lap_metrics: pd.DataFrame) -> pd.DataFrame:
    """
    Produce head-to-head comparisons for every driver pairing within a session.

    Returns
    -------
    pandas.DataFrame
        Each row compares two drivers for a particular session, including
        gaps in best lap, average lap, consistency, and issue rates.
    """
    if lap_metrics.empty:
        return pd.DataFrame(
            columns=[
                "session_id",
                "track_slug",
                "vehicle_id_primary",
                "vehicle_id_secondary",
                "best_lap_gap_s",
                "avg_lap_gap_s",
                "consistency_gap_pct",
                "pace_delta_gap_pct",
                "lap_count_delta",
                "winner_vehicle_id",
            ]
        )

    comparisons: List[Dict[str, float | str]] = []
    for session_key, session_df in lap_metrics.groupby("session_id"):
        session_df = session_df.reset_index(drop=True)
        if session_df.shape[0] < 2:
            continue
        for idx_a, idx_b in combinations(session_df.index, 2):
            row_a = session_df.loc[idx_a]
            row_b = session_df.loc[idx_b]

            best_gap = float(row_b["best_lap_s"] - row_a["best_lap_s"])
            avg_gap = float(row_b["avg_lap_s"] - row_a["avg_lap_s"])
            consistency_gap = float(row_b.get("lap_std_pct", np.nan) - row_a.get("lap_std_pct", np.nan))
            pace_gap = float(
                row_b.get("pace_delta_rate_pct", np.nan) - row_a.get("pace_delta_rate_pct", np.nan)
            )
            lap_count_delta = int(row_a.get("lap_count", 0) - row_b.get("lap_count", 0))

            if np.isnan(best_gap):
                winner = None
            elif abs(best_gap) < 1e-6:
                winner = "draw"
            else:
                winner = row_a["vehicle_id"] if best_gap > 0 else row_b["vehicle_id"]

            comparisons.append(
                {
                    "session_id": session_key,
                    "track_slug": row_a["track_slug"],
                    "track_label": row_a["track_label"],
                    "race_number": int(row_a["race_number"]),
                    "vehicle_id_primary": row_a["vehicle_id"],
                    "vehicle_id_secondary": row_b["vehicle_id"],
                    "best_lap_gap_s": best_gap,
                    "avg_lap_gap_s": avg_gap,
                    "consistency_gap_pct": consistency_gap,
                    "pace_delta_gap_pct": pace_gap,
                    "lap_count_delta": lap_count_delta,
                    "winner_vehicle_id": winner,
                }
            )

            # Mirror comparison so the consumer can pick ordering.
            comparisons.append(
                {
                    "session_id": session_key,
                    "track_slug": row_b["track_slug"],
                    "track_label": row_b["track_label"],
                    "race_number": int(row_b["race_number"]),
                    "vehicle_id_primary": row_b["vehicle_id"],
                    "vehicle_id_secondary": row_a["vehicle_id"],
                    "best_lap_gap_s": -best_gap,
                    "avg_lap_gap_s": -avg_gap,
                    "consistency_gap_pct": -consistency_gap,
                    "pace_delta_gap_pct": -pace_gap,
                    "lap_count_delta": -lap_count_delta,
                    "winner_vehicle_id": winner,
                }
            )

    return pd.DataFrame.from_records(comparisons).sort_values(
        ["session_id", "vehicle_id_primary", "vehicle_id_secondary"]
    )


def compute_driver_field_gaps(lap_metrics: pd.DataFrame) -> pd.DataFrame:
    """
    Calculate each driver's delta to the session leader and the field average.
    """
    if lap_metrics.empty:
        return pd.DataFrame(
            columns=[
                "session_id",
                "vehicle_id",
                "best_lap_delta_vs_leader_s",
                "avg_lap_delta_vs_field_s",
                "consistency_delta_vs_field_pct",
                "pace_delta_vs_field_pct",
            ]
        )

    records: List[Dict[str, float | str]] = []
    for session_id, session_df in lap_metrics.groupby("session_id"):
        best_lap_leader = session_df["best_lap_s"].min()
        avg_lap_field = session_df["avg_lap_s"].mean()
        consistency_field = session_df.get("lap_std_pct", pd.Series(np.nan, index=session_df.index)).mean()
        pace_field = session_df.get("pace_delta_rate_pct", pd.Series(np.nan, index=session_df.index)).mean()

        for _, row in session_df.iterrows():
            records.append(
                {
                    "session_id": session_id,
                    "track_slug": row["track_slug"],
                    "track_label": row["track_label"],
                    "race_number": int(row["race_number"]),
                    "vehicle_id": row["vehicle_id"],
                    "best_lap_delta_vs_leader_s": float(row["best_lap_s"] - best_lap_leader),
                    "avg_lap_delta_vs_field_s": float(row["avg_lap_s"] - avg_lap_field),
                    "consistency_delta_vs_field_pct": float(row.get("lap_std_pct", np.nan) - consistency_field),
                    "pace_delta_vs_field_pct": float(row.get("pace_delta_rate_pct", np.nan) - pace_field),
                }
            )

    return pd.DataFrame.from_records(records).sort_values(["session_id", "vehicle_id"])


__all__ = ["build_head_to_head_matrix", "compute_driver_field_gaps"]
