"""
Driver profile page rendering logic.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.sections import ai_coach

POINT_SCHEDULE = [
    25,
    22,
    20,
    18,
    16,
    15,
    14,
    13,
    12,
    11,
    10,
    9,
    8,
    7,
    6,
    5,
    4,
    3,
    2,
    1,
]
TRACK_GRID_LABELS = {
    "avg_lap_s": "avg (s)",
    "best_lap_s": "best (s)",
    "lap_std_pct": "σ (%)",
}


def _format_seconds(value: float | int | None) -> str:
    if value is None or pd.isna(value):
        return "—"
    minutes, seconds = divmod(float(value), 60)
    return f"{int(minutes):02d}:{seconds:05.2f}" if minutes else f"{seconds:05.2f}s"


def _compute_session_order(lap_metrics: pd.DataFrame) -> Dict[str, int]:
    if lap_metrics.empty:
        return {}
    sessions = (
        lap_metrics[["session_id", "track_label", "race_number"]]
        .drop_duplicates()
        .sort_values("session_id")
        .reset_index(drop=True)
    )
    sessions["session_order"] = sessions.index + 1
    return dict(zip(sessions["session_id"], sessions["session_order"]))


def _compute_points_table(lap_metrics: pd.DataFrame, session_order: Dict[str, int]) -> pd.DataFrame:
    if lap_metrics.empty:
        return pd.DataFrame(
            columns=[
                "vehicle_id",
                "session_id",
                "track_label",
                "race_number",
                "position",
                "points",
                "race_order",
                "cumulative_points",
                "race_label",
            ]
        )

    rows: List[Dict[str, float | int | str]] = []
    for session_id, group in lap_metrics.groupby("session_id"):
        order = session_order.get(session_id)
        session_group = group.copy()
        sort_metric = session_group["avg_lap_s"]
        if sort_metric.isna().all():
            sort_metric = session_group["best_lap_s"]
        session_group["_sort_metric"] = sort_metric
        session_group = session_group.sort_values(
            ["_sort_metric", "best_lap_s", "vehicle_id"], na_position="last"
        ).reset_index(drop=True)

        for rank, row in enumerate(session_group.itertuples(), start=1):
            points = POINT_SCHEDULE[rank - 1] if rank - 1 < len(POINT_SCHEDULE) else 0
            rows.append(
                {
                    "vehicle_id": row.vehicle_id,
                    "session_id": session_id,
                    "track_label": row.track_label,
                    "race_number": int(row.race_number),
                    "position": int(rank),
                    "points": int(points),
                    "race_order": int(order) if order is not None else 0,
                }
            )

    points_df = pd.DataFrame.from_records(rows)
    if points_df.empty:
        return points_df

    if (points_df["race_order"] == 0).any():
        fallback_order = (
            points_df[["session_id"]]
            .drop_duplicates()
            .sort_values("session_id")
            .reset_index(drop=True)
        )
        fallback_order["race_order"] = fallback_order.index + 1
        order_map = dict(zip(fallback_order["session_id"], fallback_order["race_order"]))
        points_df["race_order"] = points_df["race_order"].replace(0, points_df["session_id"].map(order_map))

    points_df = points_df.sort_values(["vehicle_id", "race_order", "position"]).reset_index(drop=True)
    points_df["cumulative_points"] = points_df.groupby("vehicle_id")["points"].cumsum()
    points_df["race_label"] = (
        points_df["track_label"].fillna("Unknown")
        + " R"
        + points_df["race_number"].astype(int).astype(str)
    )
    return points_df


def _normalize_metric(series: pd.Series, value: float | int | None, invert: bool = False) -> float | None:
    if value is None or pd.isna(value):
        return None
    numeric_series = pd.to_numeric(series, errors="coerce").dropna()
    if numeric_series.empty:
        return None
    min_val = numeric_series.min()
    max_val = numeric_series.max()
    if np.isclose(max_val, min_val):
        return 0.5
    norm = (float(value) - min_val) / (max_val - min_val)
    norm = 1 - norm if invert else norm
    return float(np.clip(norm, 0.0, 1.0))


def _build_skill_radar(
    vehicle_id: str,
    vehicle_summary: pd.DataFrame,
    progression: pd.DataFrame,
) -> Tuple[go.Figure | None, List[str]]:
    if vehicle_summary.empty or progression.empty:
        return None, []

    summary = vehicle_summary.set_index("vehicle_id")
    prog = progression.set_index("vehicle_id")

    metrics_spec = [
        ("Pace", summary, "weighted_avg_lap_s", True),
        ("Consistency", prog, "consistency_overall_pct", True),
        ("Aggression", summary, "avg_high_throttle_pct", False),
        ("Brake Control", summary, "avg_brake_aggression_pct", True),
        ("Improvement", prog, "lap_time_improvement_pct", False),
        ("Issue Management", summary, "issue_rate_pct", True),
    ]

    categories: List[str] = []
    values: List[float] = []
    missing: List[str] = []

    for label, df, column, invert in metrics_spec:
        categories.append(label)
        if column not in df.columns or vehicle_id not in df.index:
            missing.append(label)
            values.append(0.0)
            continue
        score = _normalize_metric(df[column], df.at[vehicle_id, column], invert=invert)
        if score is None:
            missing.append(label)
            values.append(0.0)
        else:
            values.append(score * 100.0)

    if not any(values):
        return None, categories

    closed_values = values + [values[0]]
    closed_labels = categories + [categories[0]]

    fig = go.Figure(
        go.Scatterpolar(
            r=closed_values,
            theta=closed_labels,
            fill="toself",
            name=vehicle_id,
        )
    )
    fig.update_layout(
        polar=dict(radialaxis=dict(range=[0, 100], showticklabels=False, ticks="")),
        showlegend=False,
        height=420,
    )
    return fig, missing


def _build_track_performance_grid(driver_laps: pd.DataFrame) -> pd.DataFrame:
    if driver_laps.empty:
        return pd.DataFrame()

    available_metrics = [col for col in TRACK_GRID_LABELS if col in driver_laps.columns]
    if not available_metrics:
        return pd.DataFrame()

    races = sorted(driver_laps["race_number"].astype(int).unique())
    tracks = sorted(driver_laps["track_label"].unique())
    multi_columns = []
    for race in races:
        for metric in available_metrics:
            multi_columns.append((f"Race {race}", TRACK_GRID_LABELS[metric]))

    grid = pd.DataFrame(index=tracks, columns=pd.MultiIndex.from_tuples(multi_columns), dtype=float)
    for row in driver_laps.itertuples():
        race_label = f"Race {int(row.race_number)}"
        for metric in available_metrics:
            grid.loc[row.track_label, (race_label, TRACK_GRID_LABELS[metric])] = getattr(row, metric)

    return grid.sort_index()


def render(metrics: Dict[str, pd.DataFrame]) -> str:
    """Render driver profile with tabs. Returns selected_vehicle for hero section."""
    lap_metrics = metrics["lap_metrics"]
    progression = metrics["driver_progression"]
    vehicle_summary = metrics.get("vehicle_summary", pd.DataFrame())

    vehicle_ids = sorted(lap_metrics["vehicle_id"].unique())
    if not vehicle_ids:
        st.info("No processed races available yet. Run preprocessing before exploring driver profiles.")
        return ""

    session_order = _compute_session_order(lap_metrics)
    points_table = _compute_points_table(lap_metrics, session_order)

    # Set default to GR86-006-007 if available
    default_index = 0
    if "GR86-006-007" in vehicle_ids:
        default_index = vehicle_ids.index("GR86-006-007")

    selected_vehicle = st.selectbox("Select vehicle", vehicle_ids, index=default_index)
    driver_laps = lap_metrics[lap_metrics["vehicle_id"] == selected_vehicle].copy()

    if driver_laps.empty:
        st.warning("No lap metrics available for the selected vehicle.")
        return ""

    driver_laps["session_order"] = driver_laps["session_id"].map(session_order).fillna(0).astype(int)
    driver_laps = driver_laps.sort_values(["session_order", "track_label", "race_number"]).reset_index(drop=True)
    driver_laps["season_order"] = driver_laps.index + 1
    driver_laps["session_label"] = (
        driver_laps["track_label"].fillna("Unknown")
        + " R"
        + driver_laps["race_number"].astype(int).astype(str)
    )

    progression_row = progression[progression["vehicle_id"] == selected_vehicle]
    summary_row = vehicle_summary[vehicle_summary["vehicle_id"] == selected_vehicle]

    if "best_lap_s" in driver_laps and driver_laps["best_lap_s"].notna().any():
        best_session = driver_laps.loc[driver_laps["best_lap_s"].idxmin()]
    else:
        best_session = driver_laps.iloc[0]

    # Calculate key stats for hero section and tabs
    races_completed = int(progression_row.iloc[0]["races_completed"]) if not progression_row.empty else driver_laps.shape[0]
    tracks_covered = int(progression_row.iloc[0]["tracks_covered"]) if not progression_row.empty else driver_laps["track_label"].nunique()
    total_laps = int(progression_row.iloc[0]["total_laps"]) if not progression_row.empty else int(driver_laps.get("lap_count", pd.Series(dtype=int)).sum())
    lap_std_mean = driver_laps["lap_std_pct"].mean() if "lap_std_pct" in driver_laps else float("nan")
    throttle_pct = (
        driver_laps["high_throttle_lap_pct"].mean() if "high_throttle_lap_pct" in driver_laps else float("nan")
    )
    avg_speed = (
        summary_row.iloc[0]["avg_speed"] if not summary_row.empty and not pd.isna(summary_row.iloc[0]["avg_speed"]) else None
    )

    # Hero Section (NEW)
    st.markdown(
        f"""
        <div style='background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    padding: 24px; border-radius: 12px; margin-bottom: 24px; color: white;'>
            <h2 style='margin: 0; font-size: 28px; font-weight: 600;'>{selected_vehicle}</h2>
            <p style='margin: 8px 0 0 0; font-size: 16px; opacity: 0.95;'>
                🏁 {races_completed} Races • {tracks_covered} Tracks • {total_laps} Laps Logged
            </p>
        </div>
        """,
        unsafe_allow_html=True
    )

    # Create tabs
    tab_ai, tab_stats, tab_advanced = st.tabs([
        "🤖 AI Development Coach",
        "📊 Stats & Progression",
        "📈 Advanced Analytics"
    ])

    # TAB 1: AI Coach
    with tab_ai:
        st.divider()
        ai_coach.render_development_coach(metrics, driver_id=selected_vehicle)

    # TAB 2: Stats & Progression
    with tab_stats:
        st.subheader("📊 Driver Bio & Stats")
        st.markdown(f"Vehicle ID: `{selected_vehicle}`")

        with st.container():
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Best lap", _format_seconds(best_session.get("best_lap_s")), best_session["session_id"])
            col2.metric("Avg lap", _format_seconds(driver_laps["avg_lap_s"].mean()))
            col3.metric("Consistency σ%", f"{lap_std_mean:.2f}" if not pd.isna(lap_std_mean) else "—")
            col4.metric("High throttle laps", f"{throttle_pct:.1f}%" if not pd.isna(throttle_pct) else "—")

            st.markdown(
                "<div style='height:1px; background: linear-gradient(90deg, rgba(102,126,234,0.4), rgba(118,75,162,0.4)); margin: 16px 0;'></div>",
                unsafe_allow_html=True,
            )

            row2_col1, row2_col2, row2_col3, row2_col4 = st.columns(4)
            row2_col1.metric("Races entered", races_completed)
            row2_col2.metric("Tracks covered", tracks_covered)
            row2_col3.metric("Total laps", total_laps)
            row2_col4.metric("Avg speed", f"{avg_speed:.1f} km/h" if avg_speed is not None else "—")

        if not progression_row.empty:
            st.subheader("🌟 Progression Highlights")
            row = progression_row.iloc[0]
            pcol1, pcol2, pcol3, pcol4 = st.columns(4)
            pcol1.metric("Lap time improvement", f"{row['lap_time_improvement_pct']:.2f}%")
            pcol2.metric("Consistency change", f"{row['consistency_improvement_pct']:.2f}%")
            pcol3.metric(
                "Throttle trend",
                f"{row['throttle_trend_pct_per_race']:.2f}" if not pd.isna(row["throttle_trend_pct_per_race"]) else "—",
            )
            pcol4.metric("Skill band", row["skill_classification"].replace("_", " ").title())

        st.subheader("📈 Season Progression")
        driver_points = points_table[points_table["vehicle_id"] == selected_vehicle].copy()
        radar_fig, missing_metrics = _build_skill_radar(selected_vehicle, vehicle_summary, progression)

        points_col, skills_col = st.columns((2, 1))
        with points_col:
            st.markdown("**Points progression**")
            if driver_points.empty:
                st.info("Points progression will appear once multiple sessions are available.")
            else:
                driver_points = driver_points.sort_values("race_order").reset_index(drop=True)
                driver_points["season_order"] = driver_points.index + 1

                sc1, sc2, sc3, sc4 = st.columns(4)
                sc1.metric("Total points", int(driver_points["points"].sum()))
                sc2.metric("Wins", int((driver_points["position"] == 1).sum()))
                sc3.metric("Podiums", int((driver_points["position"] <= 3).sum()))
                sc4.metric("Top 10s", int((driver_points["position"] <= 10).sum()))

                fig_points = px.line(
                    driver_points,
                    x="season_order",
                    y="cumulative_points",
                    markers=True,
                    text="race_label",
                    labels={
                        "season_order": "Season order",
                        "cumulative_points": "Cumulative points",
                    },
                )
                fig_points.update_traces(textposition="bottom center")
                fig_points.update_layout(
                    height=360,
                    xaxis=dict(
                        tickmode="array",
                        tickvals=driver_points["season_order"],
                        ticktext=driver_points["race_label"],
                    ),
                    showlegend=False,
                )
                st.plotly_chart(fig_points)

        with skills_col:
            st.markdown("**Skill profile**")
            if radar_fig is None:
                st.info("Skill radar will populate after more progression data becomes available.")
            else:
                st.plotly_chart(radar_fig)
                if missing_metrics:
                    missing_list = ", ".join(missing_metrics)
                    st.caption(f"Metrics with insufficient data default to zero on the radar: {missing_list}.")

        st.subheader("🔁 Skill change across the season")
        skill_metrics_map = {
            "avg_lap_s": "Average lap time (s)",
            "lap_std_pct": "Consistency σ%",
            "high_throttle_lap_pct": "High throttle lap %",
            "aggressive_braking_lap_pct": "Aggressive braking lap %",
        }
        available_skill_metrics = [col for col in skill_metrics_map if col in driver_laps.columns]
        if available_skill_metrics:
            skill_trend = driver_laps[["season_order", "session_label"] + available_skill_metrics].melt(
                id_vars=["season_order", "session_label"],
                value_vars=available_skill_metrics,
                var_name="metric",
                value_name="value",
            )
            skill_trend = skill_trend.dropna(subset=["value"])
            if skill_trend.empty:
                st.info("Skill trends will appear once lap consistency or throttle/brake metrics are available.")
            else:
                skill_trend["metric_label"] = skill_trend["metric"].map(skill_metrics_map)
                fig_skill_trend = px.line(
                    skill_trend,
                    x="season_order",
                    y="value",
                    color="metric_label",
                    markers=True,
                    labels={
                        "season_order": "Season order",
                        "value": "Metric value",
                        "metric_label": "Metric",
                    },
                )
                fig_skill_trend.update_layout(
                    height=360,
                    xaxis=dict(
                        tickmode="array",
                        tickvals=driver_laps["season_order"],
                        ticktext=driver_laps["session_label"],
                    ),
                )
                st.plotly_chart(fig_skill_trend)
        else:
            st.info("Skill trends will appear once lap consistency or throttle/brake metrics are available.")

    # TAB 3: Advanced analytics
    with tab_advanced:
        st.subheader("📊 Race Sessions")
        display_columns = [
            "session_id",
            "track_label",
            "race_number",
            "lap_count",
            "best_lap_s",
            "avg_lap_s",
            "lap_std_pct",
            "high_throttle_lap_pct",
            "aggressive_braking_lap_pct",
        ]
        available_columns = [col for col in display_columns if col in driver_laps.columns]
        renamed_columns = {
            "high_throttle_lap_pct": "high_throttle_pct",
            "aggressive_braking_lap_pct": "aggressive_braking_pct",
        }
        st.dataframe(
            driver_laps[available_columns].rename(columns=renamed_columns),
        )

        trend_cols = st.columns(2)
        with trend_cols[0]:
            st.subheader("📉 Average Lap Trend")
            fig = px.line(
                driver_laps,
                x="season_order",
                y="avg_lap_s",
                markers=True,
                color="track_label",
                labels={
                    "season_order": "Season order",
                    "avg_lap_s": "Average lap time (s)",
                    "track_label": "Track",
                },
            )
            fig.update_layout(
                legend_title_text="Track",
                height=360,
                xaxis=dict(
                    tickmode="array",
                    tickvals=driver_laps["season_order"],
                    ticktext=driver_laps["session_label"],
                ),
            )
            st.plotly_chart(fig)

        with trend_cols[1]:
            st.subheader("⚖️ Best vs Worst Lap Trend")
            if {"best_lap_s", "worst_lap_s"} <= set(driver_laps.columns):
                fig_bw = go.Figure()
                fig_bw.add_trace(
                    go.Scatter(
                        x=driver_laps["season_order"],
                        y=driver_laps["best_lap_s"],
                        mode="lines+markers",
                        name="Best lap",
                    )
                )
                fig_bw.add_trace(
                    go.Scatter(
                        x=driver_laps["season_order"],
                        y=driver_laps["worst_lap_s"],
                        mode="lines+markers",
                        name="Worst lap",
                    )
                )
                fig_bw.update_layout(
                    height=360,
                    xaxis=dict(
                        tickmode="array",
                        tickvals=driver_laps["season_order"],
                        ticktext=driver_laps["session_label"],
                        title="Season order",
                    ),
                    yaxis_title="Lap time (s)",
                )
                st.plotly_chart(fig_bw)
            else:
                st.info("Best/worst lap comparison requires lap summary fields that are not available yet.")

        st.subheader("🎯 Throttle vs Brake Balance")
        if {"high_throttle_lap_pct", "aggressive_braking_lap_pct"} <= set(driver_laps.columns):
            scatter = px.scatter(
                driver_laps,
                x="high_throttle_lap_pct",
                y="aggressive_braking_lap_pct",
                color="track_label",
                size="lap_count" if "lap_count" in driver_laps else None,
                hover_data=["session_id", "avg_lap_s"],
                labels={
                    "high_throttle_lap_pct": "High throttle lap %",
                    "aggressive_braking_lap_pct": "Aggressive braking lap %",
                },
            )
            scatter.update_layout(height=360)
            st.plotly_chart(scatter)
        else:
            st.info("Throttle and brake percentages are unavailable for the selected driver.")

        st.subheader("🗺️ Track Performance Grid")
        track_grid = _build_track_performance_grid(driver_laps)
        if track_grid.empty:
            st.info("Track performance grid requires sessions across multiple races.")
        else:
            format_map = {}
            for column in track_grid.columns:
                label = column[1]
                if "σ" in label:
                    format_map[column] = "{:.2f}"
                else:
                    format_map[column] = "{:.3f}"
            st.dataframe(
                track_grid.style.format(format_map),
            )

    return selected_vehicle
