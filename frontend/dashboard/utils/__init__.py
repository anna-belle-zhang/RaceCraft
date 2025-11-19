"""
Utility helpers package for Streamlit dashboards.

Exposes data-loading helpers and shared dashboard utilities.
"""

from .data import (
    DEFAULT_CACHE_PATH,
    DEFAULT_PROCESSED_ROOT,
    load_metrics,
    refresh_metrics,
)
from .dashboard_helpers import (
    get_category_color,
    get_category_emoji,
    load_driver_analysis_data,
    percent_difference,
    safe_to_fixed,
    unique_session_labels,
)

__all__ = [
    "load_metrics",
    "refresh_metrics",
    "DEFAULT_CACHE_PATH",
    "DEFAULT_PROCESSED_ROOT",
    "load_driver_analysis_data",
    "get_category_color",
    "get_category_emoji",
    "safe_to_fixed",
    "percent_difference",
    "unique_session_labels",
]
