"""
Race analysis page for session-level breakdowns.
"""

from __future__ import annotations

from typing import Dict

import pandas as pd
import plotly.express as px
import streamlit as st


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    st.header("Race Analysis")
    lap_metrics = metrics["lap_metrics"]

    if lap_metrics.empty:
        st.info("No sessions detected. Ensure processed lap summaries are available.")
        return

    session_ids = (
        lap_metrics[["session_id", "track_label", "race_number"]]
        .drop_duplicates()
        .sort_values(["track_label", "race_number"])
    )
    session_map = {
        f"{row.track_label} — Race {row.race_number} ({row.session_id})": row.session_id
        for row in session_ids.itertuples()
    }

    session_label = st.selectbox("Select session", list(session_map.keys()), index=0)
    session_id = session_map[session_label]

    session_df = (
        lap_metrics[lap_metrics["session_id"] == session_id]
        .sort_values("best_lap_s")
        .reset_index(drop=True)
    )

    best_entry = session_df.iloc[0]
    avg_lap = session_df["avg_lap_s"].mean()
    st.subheader(f"Session Summary — {session_label}")
    col1, col2, col3 = st.columns(3)
    col1.metric("Fastest lap", f"{best_entry['best_lap_s']:.3f}s", best_entry["vehicle_id"])
    col2.metric("Average lap (field)", f"{avg_lap:.3f}s")
    col3.metric("Vehicles", session_df.shape[0])

    st.subheader("Leaderboard")
    leaderboard_columns = [
        "vehicle_id",
        "lap_count",
        "best_lap_s",
        "avg_lap_s",
        "lap_std_pct",
        "high_throttle_lap_pct",
        "aggressive_braking_lap_pct",
        "pace_delta_rate_pct",
    ]
    available_columns = [col for col in leaderboard_columns if col in session_df.columns]
    st.dataframe(session_df[available_columns])

    st.subheader("Best Lap Comparison")
    fig = px.bar(
        session_df,
        x="vehicle_id",
        y="best_lap_s",
        color="vehicle_id",
        color_discrete_sequence=px.colors.qualitative.Plotly,
        labels={"best_lap_s": "Best lap time (s)", "vehicle_id": "Vehicle"},
    )
    fig.update_layout(showlegend=False, height=420)
    st.plotly_chart(fig)

    if {"lap_std_pct", "vehicle_id"} <= set(session_df.columns):
        st.subheader("Consistency vs Pace")
        scatter = px.scatter(
            session_df,
            x="lap_std_pct",
            y="avg_lap_s",
            size="lap_count" if "lap_count" in session_df else None,
            color="vehicle_id",
            hover_data=["best_lap_s"],
            labels={
                "lap_std_pct": "Lap time σ (%)",
                "avg_lap_s": "Average lap time (s)",
            },
        )
        scatter.update_layout(height=420)
        st.plotly_chart(scatter)
