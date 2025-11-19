"""
Utility helpers for loading analytics outputs into the Streamlit dashboard.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Dict

import pandas as pd
import sys
from pathlib import Path as PathlibPath

# Add repository root to path (so backend is importable)
repo_root = PathlibPath(__file__).parent.parent.parent.parent
sys.path.insert(0, str(repo_root))

from backend.analytics_engine import build_metrics_cache

# Use relative paths that work both locally and in containers
_APP_ROOT = repo_root
DEFAULT_PROCESSED_ROOT = _APP_ROOT / "processed_data"
DEFAULT_CACHE_PATH = _APP_ROOT / "backend" / "analytics_engine" / "metrics_cache.parquet"

# Fallback to absolute paths if relative paths don't exist (for local development)
if not DEFAULT_PROCESSED_ROOT.exists():
    _LOCAL_PROCESSED_ROOT = Path("/mnt/e/A/Carrace/processed_data")
    if _LOCAL_PROCESSED_ROOT.exists():
        DEFAULT_PROCESSED_ROOT = _LOCAL_PROCESSED_ROOT
        DEFAULT_CACHE_PATH = Path("/mnt/e/A/Carrace/backend/analytics_engine/metrics_cache.parquet")


@lru_cache(maxsize=1)
def load_metrics(
    processed_root: Path | str = DEFAULT_PROCESSED_ROOT,
    cache_path: Path | str = DEFAULT_CACHE_PATH,
) -> Dict[str, pd.DataFrame]:
    """
    Load analytics outputs, regenerating the cache if necessary.

    The function is memoised with ``lru_cache`` to prevent redundant work when
    imported inside Streamlit callbacks. Streamlit's own caching can wrap this
    helper for UI-level control.
    """
    processed_root = Path(processed_root)
    cache_path = Path(cache_path)

    if cache_path.exists():
        lap_metrics = pd.read_parquet(cache_path)
        # When reading from cache we still need the derivative tables. Compute
        # them from lap_metrics so the dashboard stays consistent.
        from backend.analytics_engine.driver_progression import build_driver_progression
        from backend.analytics_engine.comparative_analysis import (
            build_head_to_head_matrix,
            compute_driver_field_gaps,
        )
        from backend.analytics_engine.car_analysis import summarise_vehicle_performance

        progression_df = build_driver_progression(lap_metrics)
        head_to_head_df = build_head_to_head_matrix(lap_metrics)
        field_gaps_df = compute_driver_field_gaps(lap_metrics)
        vehicle_summary_df = summarise_vehicle_performance(lap_metrics)

        return {
            "lap_metrics": lap_metrics,
            "driver_progression": progression_df,
            "head_to_head": head_to_head_df,
            "field_gaps": field_gaps_df,
            "vehicle_summary": vehicle_summary_df,
        }

    return build_metrics_cache(processed_root=processed_root, cache_path=cache_path)


def refresh_metrics(
    processed_root: Path | str = DEFAULT_PROCESSED_ROOT,
    cache_path: Path | str = DEFAULT_CACHE_PATH,
) -> Dict[str, pd.DataFrame]:
    """
    Force a rebuild of the analytics cache and wipe memoised data.
    """
    load_metrics.cache_clear()  # type: ignore[attr-defined]
    return build_metrics_cache(
        processed_root=Path(processed_root),
        cache_path=Path(cache_path),
    )


__all__ = ["load_metrics", "refresh_metrics", "DEFAULT_PROCESSED_ROOT", "DEFAULT_CACHE_PATH"]
