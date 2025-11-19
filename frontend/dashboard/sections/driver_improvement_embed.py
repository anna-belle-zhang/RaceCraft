"""
Streamlit implementation of the Driver Improvement dashboard.
"""

from __future__ import annotations

from collections import Counter
from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.utils.dashboard_helpers import (
    get_category_color,
    get_category_emoji,
    load_driver_analysis_data,
    percent_difference,
    safe_to_fixed,
)


def _select_driver_and_track(analyses: List[Dict]) -> Optional[Dict]:
    """Let user select driver, then track, then race."""

    unique_drivers = sorted(set(a.get("driver_id") for a in analyses if a.get("driver_id")))

    col1, col2, col3 = st.columns(3)

    with col1:
        selected_driver = st.selectbox(
            "👤 Driver",
            unique_drivers,
            key="improve_driver_select",
        )

    driver_analyses = [a for a in analyses if a.get("driver_id") == selected_driver]
    available_tracks = sorted(set(a.get("track") for a in driver_analyses if a.get("track")))

    with col2:
        if not available_tracks:
            st.warning("No tracks available for this driver")
            return None

        selected_track = st.selectbox(
            "🏁 Track",
            available_tracks,
            key="improve_track_select",
        )

    track_analyses = [a for a in driver_analyses if a.get("track") == selected_track]
    available_races = sorted(set(a.get("race") for a in track_analyses if a.get("race")))

    with col3:
        if available_races:
            selected_race = st.selectbox(
                "🏎️ Race",
                available_races,
                format_func=lambda r: f"R{r}",
                key="improve_race_select",
            )
        else:
            st.warning("No races available")
            return None

    for analysis in analyses:
        if (
            analysis.get("driver_id") == selected_driver
            and analysis.get("track") == selected_track
            and analysis.get("race") == selected_race
        ):
            return analysis

    st.error("Selected combination not found")
    return None


def _render_performance_overview(analysis: Dict) -> None:
    st.subheader("📊 Performance Overview")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Avg Quality", f"{safe_to_fixed(analysis.get('avg_quality_score'), 1)}/100")
    col2.metric("Best Lap", f"{safe_to_fixed(analysis.get('best_quality_score'), 1)}/100")
    col3.metric("Total Laps", analysis.get("total_laps", "--"))
    col4.metric("Driver Level", analysis.get("driver_level", "N/A"))


def _render_distribution_and_chart(moments: List[Dict]) -> None:
    st.subheader("Lap Quality Distribution")
    counts = Counter(moment.get("category", "unknown") for moment in moments)

    col1, col2 = st.columns([3, 1])
    with col1:
        fig = go.Figure(
            data=[
                go.Bar(
                    x=[f"Lap {moment.get('lap_number')}" for moment in moments],
                    y=[moment.get("score", 0) for moment in moments],
                    marker=dict(color=[get_category_color(moment.get("category", "")) for moment in moments]),
                    hovertemplate="<b>%{x}</b><br>Quality: %{y:.1f}/100<extra></extra>",
                )
            ]
        )
        fig.update_layout(
            height=340,
            margin=dict(l=60, r=30, t=50, b=60),
            xaxis_title="Lap",
            yaxis_title="Quality Score (0-100)",
            showlegend=False,
        )
        st.plotly_chart(fig)

    with col2:
        st.markdown("### Quality Breakdown")
        for category, label in (
            ("excellent", "✓ Excellent"),
            ("good", "👍 Good"),
            ("average", "⚖️ Average"),
            ("mistake", "⚠️ Mistake"),
            ("critical_error", "⛔ Critical"),
        ):
            st.write(f"{label}: **{counts.get(category, 0)}**")


def _render_lap_quality_grid(moments: List[Dict]) -> None:
    st.subheader("Lap Quality Grid")
    grid_html = ["<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(44px,1fr));gap:8px;'>"]
    for moment in moments:
        color = get_category_color(moment.get("category", ""))
        tooltip = (
            f"Lap {moment.get('lap_number')}: {safe_to_fixed(moment.get('score'), 1)} "
            f"({moment.get('category', 'unknown')}"
            f"{' - ' + str(moment.get('moment_type')) if moment.get('moment_type') else ''})"
        )
        grid_html.append(
            f"<div title='{tooltip}' style='background:{color};"
            "color:white;font-weight:600;border-radius:50%;height:44px;"
            "display:flex;align-items:center;justify-content:center;'>"
            f"{moment.get('lap_number')}"
            "</div>"
        )
    grid_html.append("</div>")
    st.markdown("".join(grid_html), unsafe_allow_html=True)


def _render_suggestions(analysis: Dict) -> None:
    st.subheader("🧠 Improvement Opportunities")
    suggestions = analysis.get("suggestions", []) or []
    if not suggestions:
        st.success("✓ No major issues detected — keep pushing!")
        return

    for suggestion in suggestions[:3]:
        with st.expander(f"{suggestion.get('type', 'Insight')} [{suggestion.get('severity', 'info').upper()}]"):
            st.write(f"**Issue:** {suggestion.get('issue', 'N/A')}")
            st.write(f"💡 **Suggestion:** {suggestion.get('suggestion', 'N/A')}")


def _render_comparison(moments: List[Dict]) -> None:
    st.subheader("🏁 Lap Comparison")
    best = max(moments, key=lambda m: m.get("score", float("-inf")))
    worst = min(moments, key=lambda m: m.get("score", float("inf")))

    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown("### 🏆 Best Lap")
        st.metric("Lap #", best.get("lap_number", "--"))
        st.metric("Quality", f"{safe_to_fixed(best.get('score'), 1)}/100")
        st.metric("Duration", f"{safe_to_fixed(best.get('lap_duration'), 2)} s")

    with col2:
        st.markdown("### 📉 Worst Lap")
        st.metric("Lap #", worst.get("lap_number", "--"))
        st.metric("Quality", f"{safe_to_fixed(worst.get('score'), 1)}/100")
        st.metric("Duration", f"{safe_to_fixed(worst.get('lap_duration'), 2)} s")

    with col3:
        improvement = percent_difference(best.get("score"), worst.get("score"))
        improvement_str = f"{improvement:.1f}%" if improvement is not None else "--"
        st.markdown("### 🚀 Improvement Potential")
        st.metric("Gap vs. Best Lap", improvement_str)

    st.caption(
        "Metrics derived from lap quality scoring. Use improvement potential as a guide for targeted review."
    )


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    _ = metrics  # Static dataset; dashboard analytics not required.
    st.title("📈 Driver Improvement Dashboard")
    st.caption("Analyze your performance, identify mistakes, and focus on the biggest gains.")

    analyses = load_driver_analysis_data()
    if not analyses:
        st.warning("⚠️ No driver analysis data found. Place analysis_data.json under dashboard/data/.")
        return

    analysis = _select_driver_and_track(analyses)
    if analysis is None:
        return

    moments = analysis.get("moments", [])
    if not moments:
        st.warning("Selected session does not contain lap-level data.")
        return

    _render_performance_overview(analysis)
    st.divider()
    _render_distribution_and_chart(moments)
    st.divider()
    _render_lap_quality_grid(moments)
    st.divider()
    _render_suggestions(analysis)
    st.divider()
    _render_comparison(moments)


if __name__ == "__main__":
    render({})
