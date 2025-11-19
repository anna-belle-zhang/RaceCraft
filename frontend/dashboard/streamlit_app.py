"""
Streamlit dashboard entry point for the GR Cup analytics platform.
"""

from __future__ import annotations

import sys
from pathlib import Path

_FILE_PATH = Path(__file__).resolve()
_PROJECT_ROOT = next((p.parent for p in _FILE_PATH.parents if p.name == "dashboard"), _FILE_PATH.parents[1])
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from dashboard.app_state import load_cached_metrics, render_sidebar


def _render_overview(lap_metrics) -> None:
    st.subheader("Dataset Overview")
    session_count = int(lap_metrics["session_id"].nunique())
    vehicle_count = int(lap_metrics["vehicle_id"].nunique())
    total_laps = int(lap_metrics["lap_count"].sum()) if "lap_count" in lap_metrics.columns else int(len(lap_metrics))

    col1, col2, col3 = st.columns(3)
    col1.metric("Race sessions", session_count)
    col2.metric("Vehicles", vehicle_count)
    col3.metric("Total laps", total_laps)

    st.caption(
        "Analytics derived from processed lap summaries. "
        "Refresh the cache from the sidebar after new races are processed."
    )


def main() -> None:
    st.set_page_config(page_title="GR Cup Analytics Dashboard", layout="wide")
    st.title("GR Cup Analytics Dashboard")

    render_sidebar()

    with st.spinner("Loading analytics caches..."):
        metrics = load_cached_metrics()

    _render_overview(metrics["lap_metrics"])
    st.info("Use the navigation in the top-left to jump into System Admin, Pre-race, Racing live, Post-race, or Driver profile dashboards.")


if __name__ == "__main__":
    main()
