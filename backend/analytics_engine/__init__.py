"""
Analytics Engine package for GR Cup telemetry replay data.

This package focuses on Task 2 from the project kickoff: computing core
driver, car, and comparative analytics from the preprocessed lap summary
csv outputs stored under ``processed/``.

Typical usage::

    from pathlib import Path
    from analytics_engine import build_metrics_cache

    build_metrics_cache(
        processed_root=Path("/mnt/e/A/Carrace/processed"),
        cache_path=Path("/mnt/e/A/Carrace/analytics_engine/metrics_cache.parquet")
    )

The orchestration entry point returns a dictionary with all intermediate
DataFrames so downstream tasks (dashboards, reports) can reuse them
without re-reading large csv files.
"""

from pathlib import Path
from typing import Dict

import pandas as pd

from .data_loader import discover_processed_runs, load_lap_summary
from .lap_metrics import compute_lap_metrics
from .driver_progression import build_driver_progression
from .comparative_analysis import (
    build_head_to_head_matrix,
    compute_driver_field_gaps,
)
from .car_analysis import summarise_vehicle_performance


def build_metrics_cache(
    processed_root: Path,
    cache_path: Path | None = None,
) -> Dict[str, pd.DataFrame]:
    """
    Compute and optionally cache all analytics outputs for the available races.

    Parameters
    ----------
    processed_root:
        Directory containing the processed race folders (e.g. ``processed/barber_r1``).
    cache_path:
        Optional parquet file location. When provided, a consolidated parquet
        dataset containing lap-level metrics is written for rapid reuse.

    Returns
    -------
    dict[str, pandas.DataFrame]
        Dictionary with keys ``lap_metrics``, ``driver_progression``,
        ``head_to_head``, ``field_gaps``, and ``vehicle_summary``.
    """
    processed_root = Path(processed_root)
    discovered = discover_processed_runs(processed_root)
    if not discovered:
        raise FileNotFoundError(
            f"No processed races detected under {processed_root}. "
            "Ensure Task 1 preprocessing has been completed."
        )

    lap_summary = load_lap_summary(processed_root, discovered)
    lap_metrics_df = compute_lap_metrics(lap_summary)
    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        lap_metrics_df.to_parquet(cache_path, index=False)

    progression_df = build_driver_progression(lap_metrics_df)
    head_to_head_df = build_head_to_head_matrix(lap_metrics_df)
    field_gap_df = compute_driver_field_gaps(lap_metrics_df)
    vehicle_summary_df = summarise_vehicle_performance(lap_metrics_df)

    return {
        "lap_metrics": lap_metrics_df,
        "driver_progression": progression_df,
        "head_to_head": head_to_head_df,
        "field_gaps": field_gap_df,
        "vehicle_summary": vehicle_summary_df,
    }


__all__ = [
    "build_metrics_cache",
    "discover_processed_runs",
    "load_lap_summary",
    "compute_lap_metrics",
    "build_driver_progression",
    "build_head_to_head_matrix",
    "compute_driver_field_gaps",
    "summarise_vehicle_performance",
]
