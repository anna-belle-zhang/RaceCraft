"""
Head-to-head comparison page.
"""

from __future__ import annotations

from typing import Dict, List

import pandas as pd
import plotly.express as px
import streamlit as st


def _session_vehicle_options(lap_metrics: pd.DataFrame) -> Dict[str, List[str]]:
    sessions = {}
    for session_id, df in lap_metrics.groupby("session_id"):
        sessions[session_id] = sorted(df["vehicle_id"].unique())
    return sessions


def _head_to_head_row(
    head_to_head: pd.DataFrame, session_id: str, primary: str, secondary: str
) -> pd.Series | None:
    subset = head_to_head[
        (head_to_head["session_id"] == session_id)
        & (head_to_head["vehicle_id_primary"] == primary)
        & (head_to_head["vehicle_id_secondary"] == secondary)
    ]
    if subset.empty:
        return None
    return subset.iloc[0]


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    st.header("Comparisons")
    lap_metrics = metrics["lap_metrics"]
    head_to_head = metrics["head_to_head"]
    progression = metrics["driver_progression"]

    if lap_metrics.empty or head_to_head.empty:
        st.info("Comparison data unavailable until multiple vehicles complete a session.")
        return

    session_ids = (
        lap_metrics[["session_id", "track_label", "race_number"]]
        .drop_duplicates()
        .sort_values(["track_label", "race_number"])
    )
    label_map = {
        f"{row.track_label} — Race {row.race_number} ({row.session_id})": row.session_id
        for row in session_ids.itertuples()
    }

    sessions = _session_vehicle_options(lap_metrics)
    label_choice = st.selectbox(
        "Select session",
        list(label_map.keys()),
        index=0,
        key="comparisons_session_select",
    )
    session_id = label_map[label_choice]
    vehicles = sessions.get(session_id, [])
    if len(vehicles) < 2:
        st.warning("Less than two vehicles in this session. Pick another session.")
        return

    primary = st.selectbox(
        "Primary vehicle",
        vehicles,
        index=0,
        key="comparisons_primary_select",
    )
    secondary_options = [v for v in vehicles if v != primary]
    secondary = st.selectbox(
        "Comparison vehicle",
        secondary_options,
        index=0,
        key="comparisons_secondary_select",
    )

    comparison = _head_to_head_row(head_to_head, session_id, primary, secondary)

    st.subheader("Head-to-Head Gaps")
    if comparison is None:
        st.warning("No head-to-head data available for the selected pair.")
    else:
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Best lap gap", f"{comparison['best_lap_gap_s']:.3f}s")
        col2.metric("Avg lap gap", f"{comparison['avg_lap_gap_s']:.3f}s")
        col3.metric("Consistency gap", f"{comparison['consistency_gap_pct']:.2f} σ%")
        col4.metric(
            "Pace delta gap",
            f"{comparison['pace_delta_gap_pct']:.2f}%",
        )

        st.write(
            f"Winner (best-lap basis): **{comparison['winner_vehicle_id']}** "
            if comparison["winner_vehicle_id"]
            else "Winner (best-lap basis): data unavailable."
        )

    st.subheader("Session Breakdown")
    session_df = lap_metrics[lap_metrics["session_id"] == session_id]
    competitors = session_df[session_df["vehicle_id"].isin([primary, secondary])]
    competitor_columns = [
        "vehicle_id",
        "lap_count",
        "best_lap_s",
        "avg_lap_s",
        "lap_std_pct",
        "high_throttle_lap_pct",
        "aggressive_braking_lap_pct",
    ]
    available_comp_cols = [col for col in competitor_columns if col in competitors.columns]
    st.dataframe(competitors[available_comp_cols])

    st.subheader("Progression Comparison (All Races)")
    progress_subset = progression[progression["vehicle_id"].isin([primary, secondary])]
    if progress_subset.empty:
        st.info("Progression metrics require multiple races per vehicle.")
    else:
        st.dataframe(progress_subset.set_index("vehicle_id"))

        vehicle_sessions = (
            lap_metrics[lap_metrics["vehicle_id"].isin([primary, secondary])]
            .sort_values(["vehicle_id", "race_number"])
            .copy()
        )
        vehicle_sessions["label"] = (
            vehicle_sessions["track_label"] + " R" + vehicle_sessions["race_number"].astype(str)
        )
        fig = px.line(
            vehicle_sessions,
            x="label",
            y="avg_lap_s",
            color="vehicle_id",
            markers=True,
            labels={
                "label": "Race (track + number)",
                "avg_lap_s": "Average lap time (s)",
            },
        )
        fig.update_layout(height=420)
        st.plotly_chart(fig)
