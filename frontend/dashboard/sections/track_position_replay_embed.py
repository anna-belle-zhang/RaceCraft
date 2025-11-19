"""
Streamlit view for the Track Position Replay dashboard.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.utils.dashboard_helpers import (
    get_category_emoji,
    load_driver_analysis_data,
    safe_to_fixed,
    unique_session_labels,
)


def _select_analysis(analyses: List[Dict]) -> Dict:
    labels = unique_session_labels(analyses)
    selected_label = st.selectbox("Select Driver Session", labels)
    for analysis in analyses:
        label = f"{analysis.get('driver_id', 'Unknown')} - {analysis.get('track', 'Unknown')} (R{analysis.get('race', 'N/A')})"
        if label == selected_label:
            return analysis
    raise RuntimeError("Selected analysis not found.")


def _select_lap(moments: List[Dict]) -> Dict:
    options = [
        f"Lap {moment.get('lap_number')} — {get_category_emoji(moment.get('category', ''))} "
        f"{moment.get('category', '').replace('_', ' ').title()} "
        f"({safe_to_fixed(moment.get('score'), 1)}/100)"
        for moment in moments
    ]
    choice = st.selectbox("Select Lap", options)
    lap_number = int(choice.split()[1])
    for moment in moments:
        if moment.get("lap_number") == lap_number:
            return moment
    raise RuntimeError("Lap not found.")


def _render_lap_summary(moment: Dict, best_moment: Dict) -> None:
    """Render lap performance hero card with context and impact."""
    score = float(moment.get("score", 0))
    lap_duration = float(moment.get("lap_duration", 0))
    best_lap_duration = float(best_moment.get("lap_duration", lap_duration)) if best_moment else lap_duration

    # Hero card status
    st.subheader("🏎️ Lap Performance Summary")

    # Color-coded hero card
    if score >= 75:
        st.success(f"✅ **EXCELLENT LAP** — Score: {score:.1f}/100")
    elif score >= 60:
        st.info(f"🟡 **GOOD LAP** — Score: {score:.1f}/100")
    elif score >= 40:
        st.warning(f"⚠️ **AVERAGE LAP** — Score: {score:.1f}/100")
    else:
        st.error(f"🔴 **CRITICAL ISSUES** — Score: {score:.1f}/100")

    # Metrics with context
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Lap Number", moment.get("lap_number", "--"))

    with col2:
        time_delta = lap_duration - best_lap_duration
        delta_text = f"+{time_delta:.2f}s vs best" if time_delta > 0 else f"{time_delta:.2f}s vs best"
        st.metric("Duration", f"{safe_to_fixed(lap_duration, 2)} s", delta=delta_text)

    with col3:
        st.metric("Category", moment.get("category", "Unknown").replace("_", " ").title())

    with col4:
        moment_type = moment.get("moment_type", None)
        st.metric("Issue Type", (moment_type or "None").replace("_", " ").title())


def _render_telemetry_summary(moment: Dict) -> None:
    st.subheader("⚙️ Telemetry Snapshot")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Max Speed", f"{safe_to_fixed(moment.get('speed_max'), 1)} km/h")
    col2.metric("Avg Throttle", f"{safe_to_fixed(moment.get('throttle_mean'), 1)} %")
    col3.metric("Max Brake", f"{safe_to_fixed(moment.get('brake_max'), 1)} %")
    col4.metric("Lateral G", f"{safe_to_fixed(moment.get('lateral_g'), 3)} g")


def _render_issues(moment: Dict) -> None:
    st.subheader("🚨 Issues Detected")
    issues = []
    if moment.get("brake_fade"):
        issues.append("🛑 Brake fade detected — manage brake pressures and cooling.")
    if moment.get("throttle_spike"):
        issues.append("⚡ Throttle spike — smoothen pedal application on corner exit.")
    if moment.get("rpm_drop"):
        issues.append("⚙️ RPM drop — review downshift timing and rev matching.")

    if issues:
        for issue in issues:
            st.warning(issue)
    else:
        st.success("No critical issues detected on this lap.")


def _simulate_track_path(moment: Dict, samples: int = 160) -> Tuple[List[float], List[float], List[float]]:
    throttle = float(moment.get("throttle_mean") or 0) / 100.0
    brake = float(moment.get("brake_max") or 0) / 100.0

    xs: List[float] = []
    ys: List[float] = []
    severities: List[float] = []

    for idx in range(samples):
        t = (idx / samples) * 2 * math.pi
        radius = 1 + 0.25 * math.sin(3 * t) + 0.2 * throttle * math.cos(5 * t)
        x = radius * math.cos(t)
        y = radius * math.sin(t)
        xs.append(x)
        ys.append(y)

        if idx % max(1, samples // 12) == 0:
            severity = max(10.0, (brake * 100) + abs(math.sin(t)) * 60)
            severities.append(severity)
        else:
            severities.append(math.nan)

    return xs, ys, severities


def _render_track_visualisation(moment: Dict) -> None:
    st.subheader("🗺️ Track Position (Conceptual)")
    st.caption(
        "⚠️ **Synthetic visualization** based on telemetry statistics. "
        "Not the actual track map. Use to identify braking zones and throttle patterns."
    )
    xs, ys, severities = _simulate_track_path(moment)

    scatter_corners = [
        (x, y, severity)
        for x, y, severity in zip(xs, ys, severities)
        if not math.isnan(severity)
    ]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=xs,
            y=ys,
            mode="lines",
            name="Track Layout",
            line=dict(color="#2c3e50", width=3),
        )
    )
    if scatter_corners:
        fig.add_trace(
            go.Scatter(
                x=[c[0] for c in scatter_corners],
                y=[c[1] for c in scatter_corners],
                mode="markers",
                name="Braking Zones",
                marker=dict(
                    size=[max(10, c[2] / 5) for c in scatter_corners],
                    color=[c[2] for c in scatter_corners],
                    colorscale="Reds",
                    showscale=True,
                    colorbar=dict(title="Severity"),
                    line=dict(color="#ffffff", width=1),
                ),
                hovertemplate="<b>Corner</b><br>Severity: %{marker.color:.1f}<extra></extra>",
            )
        )

    fig.update_layout(
        height=500,
        margin=dict(l=60, r=30, t=30, b=60),
        xaxis=dict(title="Relative X", showgrid=True, zeroline=False),
        yaxis=dict(title="Relative Y", showgrid=True, zeroline=False),
        hovermode="closest",
    )
    st.plotly_chart(fig)


def _render_telemetry_trace(moment: Dict) -> None:
    st.subheader("📈 Estimated Telemetry Trace")
    lap_duration = float(moment.get("lap_duration") or 0)
    time_points = [round(lap_duration * fraction, 2) for fraction in (i / 10 for i in range(11))]

    throttle_mean = float(moment.get("throttle_mean") or 0)
    brake_max = float(moment.get("brake_max") or 0)

    throttle_trace = [
        throttle_mean * factor
        for factor in (0.6, 0.8, 1.0, 0.9, 0.7, 0.5, 0.4, 0.6, 0.95, 1.0, 0.8)
    ]
    brake_trace = [
        brake_max * factor for factor in (0.5, 0.8, 1.0, 0.6, 0.3, 0, 0, 0.7, 0.9, 0, 0)
    ]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=time_points,
            y=throttle_trace,
            name="Throttle %",
            mode="lines",
            line=dict(color="#f39c12", width=3),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=time_points,
            y=brake_trace,
            name="Brake %",
            mode="lines",
            line=dict(color="#e74c3c", width=3),
        )
    )
    fig.update_layout(
        height=360,
        margin=dict(l=60, r=30, t=30, b=60),
        hovermode="x unified",
        xaxis_title="Time Into Lap (s)",
        yaxis_title="Input (%)",
    )
    st.plotly_chart(fig)


def _render_suggestions(moment: Dict, best_moment: Dict) -> None:
    """Render improvement suggestions with lap time impact estimation."""
    st.subheader("🎯 Coaching Recommendations")
    recommendations: List[Tuple[str, str]] = []  # (severity, message)

    # Issue-based recommendations with severity
    if moment.get("brake_fade"):
        recommendations.append(
            ("error", "🛑 **Brake Fade Detected** — Stage brake pressure and allow cooldowns between heavy stops.\n"
             "This cost ~0.2-0.5s per lap. Focus: Add 0.2s coast time before Turn 1 braking zone.")
        )
    if moment.get("throttle_spike"):
        recommendations.append(
            ("warning", "⚡ **Throttle Spikes Recorded** — Smooth roll-on to maintain rear grip through exit.\n"
             "This cost ~0.1-0.3s per lap. Practice: Gradual increases in corners 5-6-7.")
        )
    if moment.get("rpm_drop"):
        recommendations.append(
            ("warning", "⚙️ **RPM Drop Noted** — Review downshift timing and heel-toe blipping.\n"
             "This cost ~0.05-0.2s per lap. Focus: Rev match to keep engine in power band.")
        )

    # Comparative analysis with lap time impact
    if best_moment and best_moment.get("lap_number") != moment.get("lap_number"):
        score_delta = float(best_moment.get("score", 0)) - float(moment.get("score", 0))
        time_delta = float(moment.get("lap_duration", 0)) - float(best_moment.get("lap_duration", 0))

        if score_delta > 5:
            impact = f" ({time_delta:.2f}s slower)" if time_delta > 0 else ""
            recommendations.append(
                ("info", f"📊 **Best Lap Comparison** — Lap #{best_moment.get('lap_number')} scored {score_delta:.1f} points higher{impact}.\n"
                 "Overlay your braking points and throttle traces with your best lap to identify the delta.")
            )

    # Display recommendations with color-coding
    if not recommendations:
        st.success("✅ **Solid Lap** — No major issues. Review telemetry for micro-improvements.")
    else:
        for severity, tip in recommendations:
            if severity == "error":
                st.error(tip)
            elif severity == "warning":
                st.warning(tip)
            else:
                st.info(tip)


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    _ = metrics  # Not required for this standalone dataset.
    st.title("🎥 Lap Replay & Analysis")
    st.markdown(
        "Select a lap to review quality, detect issues, and get coaching recommendations. "
        "Compare against your best lap to identify improvement areas."
    )

    analyses = load_driver_analysis_data()
    if not analyses:
        st.warning("⚠️ No analysis data available. Place analysis_data.json under dashboard/data/.")
        return

    analysis = _select_analysis(analyses)
    moments = analysis.get("moments", []) or []
    if not moments:
        st.warning("Selected session has no lap-level telemetry.")
        return

    moment = _select_lap(moments)
    best_moment = max(moments, key=lambda m: m.get("score", float("-inf")))

    # Hero section
    st.markdown("---")
    _render_lap_summary(moment, best_moment)

    # Detailed analysis
    st.markdown("---")
    _render_telemetry_summary(moment)
    st.markdown("---")
    _render_issues(moment)
    st.markdown("---")
    _render_suggestions(moment, best_moment)
    st.markdown("---")

    # Visualizations
    with st.expander("📊 Telemetry Visualizations", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            st.subheader("Track Position")
            _render_track_visualisation(moment)
        with col2:
            st.subheader("Pedal Trace")
            _render_telemetry_trace(moment)


if __name__ == "__main__":
    render({})
