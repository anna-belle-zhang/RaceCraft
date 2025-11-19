"""
Vehicle roster page that surfaces GR86 Cup vehicle metadata and performance stats.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict

import pandas as pd
import plotly.express as px
import streamlit as st

VEHICLE_DATA_PATH = Path(__file__).resolve().parents[1] / "vehicle_data.js"
NUMERIC_COLUMNS = [
    "best_lap",
    "avg_lap",
    "worst_lap",
    "lap_count",
    "races_completed",
    "tracks_covered",
    "reliability",
    "consistency",
    "points",
    "wins",
    "podiums",
]


@st.cache_data(show_spinner=False)
def _load_vehicle_roster() -> pd.DataFrame:
    """Parse the embedded roster JSON from the static JS asset."""
    payload = VEHICLE_DATA_PATH.read_text(encoding="utf-8")
    match = re.search(r"REAL_VEHICLE_DATA\s*=\s*(\[\s*{.*?}\s*\]);", payload, re.DOTALL)
    if not match:
        raise RuntimeError("Unable to locate REAL_VEHICLE_DATA array in vehicle_data.js")
    data = json.loads(match.group(1))
    df = pd.DataFrame(data)
    for column in NUMERIC_COLUMNS:
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    return df


def _apply_filters(df: pd.DataFrame) -> pd.DataFrame:
    st.subheader("Roster Filters")
    col1, col2, col3 = st.columns(3)

    with col1:
        search = st.text_input("Search vehicle or driver", placeholder="GR86-010 / Rodriguez")
        levels = sorted(df["driver_level"].dropna().unique().tolist())
        level_filter = st.multiselect("Driver level", levels, default=levels)
    with col2:
        statuses = sorted(df["status"].dropna().unique().tolist())
        status_filter = st.multiselect("Vehicle status", statuses, default=statuses)
        teams = sorted(df["team"].dropna().unique().tolist())
        team_filter = st.multiselect("Team", teams, default=teams)
    with col3:
        reliability_min, reliability_max = float(df["reliability"].min()), float(df["reliability"].max())
        reliability_range = st.slider(
            "Reliability %",
            min_value=float(round(reliability_min, 2)),
            max_value=float(round(reliability_max, 2)),
            value=(float(round(reliability_min, 2)), float(round(reliability_max, 2))),
        )
        consistency_min, consistency_max = float(df["consistency"].min()), float(df["consistency"].max())
        consistency_range = st.slider(
            "Consistency %",
            min_value=float(round(consistency_min, 2)),
            max_value=float(round(consistency_max, 2)),
            value=(float(round(consistency_min, 2)), float(round(consistency_max, 2))),
        )

    filtered = df.copy()
    if search:
        needle = search.lower()
        filtered = filtered[
            filtered["vehicle_id"].str.lower().str.contains(needle)
            | filtered["driver_name"].str.lower().str.contains(needle)
        ]
    if level_filter:
        filtered = filtered[filtered["driver_level"].isin(level_filter)]
    if status_filter:
        filtered = filtered[filtered["status"].isin(status_filter)]
    if team_filter:
        filtered = filtered[filtered["team"].isin(team_filter)]

    filtered = filtered[
        (filtered["reliability"] >= reliability_range[0])
        & (filtered["reliability"] <= reliability_range[1])
        & (filtered["consistency"] >= consistency_range[0])
        & (filtered["consistency"] <= consistency_range[1])
    ]
    return filtered


def _render_metrics(df: pd.DataFrame) -> None:
    total_active = int((df["status"] == "Active").sum())
    avg_reliability = df["reliability"].mean()
    avg_consistency = df["consistency"].mean()
    avg_points = df["points"].mean()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Vehicles", len(df))
    col2.metric("Active vehicles", total_active)
    col3.metric("Avg reliability", f"{avg_reliability:0.1f}%")
    col4.metric("Avg consistency", f"{avg_consistency:0.1f}%")
    st.caption(f"Average championship points across filtered group: {avg_points:0.1f}")


def _render_plots(df: pd.DataFrame) -> None:
    st.markdown("### Performance Outlook")
    scatter = px.scatter(
        df,
        x="reliability",
        y="consistency",
        color="driver_level",
        hover_data=["vehicle_id", "driver_name", "team", "points"],
        size="points",
        labels={"reliability": "Reliability %", "consistency": "Consistency %"},
    )
    scatter.update_layout(height=420, legend_title_text="Driver level")
    st.plotly_chart(scatter)

    st.markdown("### Lap Time Snapshot")
    lap_fig = px.box(
        df.melt(
            id_vars=["vehicle_id", "driver_level"],
            value_vars=["best_lap", "avg_lap", "worst_lap"],
            var_name="lap_metric",
            value_name="seconds",
        ),
        x="lap_metric",
        y="seconds",
        color="driver_level",
        labels={"lap_metric": "Lap metric", "seconds": "Seconds"},
    )
    lap_fig.update_layout(height=400, legend_title_text="Driver level")
    st.plotly_chart(lap_fig)


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    """Streamlit entry point for the Vehicle Roster page."""

    _ = metrics  # Placeholder for future integration with processed metrics.
    st.title("📝 Vehicle Roster Overview")
    st.markdown(
        "Explore the GR86 Cup roster, compare reliability and consistency metrics, "
        "and drill into lap time performance by driver level."
    )

    roster_df = _load_vehicle_roster()
    filtered_df = _apply_filters(roster_df)

    if filtered_df.empty:
        st.warning("No vehicles match the selected filters.")
        return

    _render_metrics(filtered_df)
    _render_plots(filtered_df)

    st.markdown("### Roster Table")
    display_columns = [
        "vehicle_id",
        "driver_name",
        "driver_level",
        "team",
        "status",
        "points",
        "wins",
        "podiums",
        "reliability",
        "consistency",
        "lap_count",
        "avg_lap",
    ]
    table_df = filtered_df[display_columns].rename(
        columns={
            "vehicle_id": "Vehicle",
            "driver_name": "Driver",
            "driver_level": "Level",
            "team": "Team",
            "status": "Status",
            "points": "Points",
            "wins": "Wins",
            "podiums": "Podiums",
            "reliability": "Reliability %",
            "consistency": "Consistency %",
            "lap_count": "Lap count",
            "avg_lap": "Avg lap (s)",
        }
    )
    st.dataframe(table_df, hide_index=True)

    st.caption("Roster source: `dashboard/vehicle_data.js`")

