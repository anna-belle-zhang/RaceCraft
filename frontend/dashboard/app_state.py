"""
Shared helpers for configuring and accessing dashboard state across pages.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

# Add repository root to Python path (so backend is importable)
repo_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(repo_root))

import pandas as pd
import streamlit as st

from dashboard.utils.data import (
    DEFAULT_CACHE_PATH,
    DEFAULT_PROCESSED_ROOT,
    load_metrics,
    refresh_metrics,
)


def _get_cache_decorator():
    try:
        return st.cache_resource  # Streamlit ≥ 1.18
    except AttributeError:  # pragma: no cover - older Streamlit fallback
        return st.experimental_singleton


@_get_cache_decorator()
def _cached_metrics(processed_root: str, cache_path: str) -> Dict[str, pd.DataFrame]:
    return load_metrics(processed_root=Path(processed_root), cache_path=Path(cache_path))


def render_sidebar() -> Dict[str, Path]:
    """
    Render the shared configuration sidebar and return selected paths.
    """
    processed_default = st.session_state.get("processed_root", str(DEFAULT_PROCESSED_ROOT))
    cache_default = st.session_state.get("cache_path", str(DEFAULT_CACHE_PATH))

    st.sidebar.header("Configuration")
    processed_input = st.sidebar.text_input(
        "Processed data directory",
        value=processed_default,
        help="Directory containing the processed race folders (lap_summary.csv).",
    )
    cache_input = st.sidebar.text_input(
        "Analytics cache parquet",
        value=cache_default,
        help="Parquet file storing lap metrics. Regenerated if missing.",
    )

    if st.sidebar.button("Rebuild analytics cache"):
        with st.spinner("Recomputing analytics from processed data..."):
            refresh_metrics(processed_root=Path(processed_input), cache_path=Path(cache_input))
            st.sidebar.success("Analytics cache refreshed.")

    st.session_state["processed_root"] = processed_input
    st.session_state["cache_path"] = cache_input

    return {
        "processed_root": Path(processed_input),
        "cache_path": Path(cache_input),
    }


def load_cached_metrics() -> Dict[str, pd.DataFrame]:
    """
    Load cached analytics for the configured paths.
    """
    processed_root = st.session_state.get("processed_root", str(DEFAULT_PROCESSED_ROOT))
    cache_path = st.session_state.get("cache_path", str(DEFAULT_CACHE_PATH))
    return _cached_metrics(processed_root, cache_path)
