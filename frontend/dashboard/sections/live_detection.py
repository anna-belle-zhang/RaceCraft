"""
Real-time alert handling utilities for the RaceCraft dashboard.

This module keeps a rolling queue of alerts sourced from WebSocket messages,
tracks cumulative statistics, and exposes rendering helpers so the Streamlit UI
can display the latest detections alongside aggregate trends.
"""

from __future__ import annotations

import html
import time
from typing import Dict, List, Optional

import altair as alt
import pandas as pd
import streamlit as st

AlertDict = Dict[str, object]
DEFAULT_ALERT_TTL_SECONDS = 16

SEVERITY_STYLES = {
    "critical": {
        "emoji": "🔴",
        "bg": "#3b0f12",
        "border": "#ff5b5b",
        "text": "#ffe6e6",
    },
    "warning": {
        "emoji": "🟠",
        "bg": "#40250c",
        "border": "#ff9548",
        "text": "#ffe9d1",
    },
    "info": {
        "emoji": "🟡",
        "bg": "#3a3608",
        "border": "#f2c94c",
        "text": "#fff5cc",
    },
}


def _ensure_state_containers() -> None:
    """Initialize the Streamlit session_state buckets if they are missing."""
    if "alert_history" not in st.session_state:
        st.session_state["alert_history"] = []
    if "alert_stats" not in st.session_state:
        st.session_state["alert_stats"] = {
            "total_alerts": 0,
            "by_severity": {},
            "by_signal": {},
            "by_vehicle": {},
        }


def _normalize_vehicle_id(vehicle_id: Optional[str]) -> str:
    if not vehicle_id:
        return "unassigned"
    vehicle_id = str(vehicle_id).strip()
    return vehicle_id or "unassigned"


def _normalize_severity(severity: Optional[str]) -> str:
    value = (severity or "info").lower()
    if value in SEVERITY_STYLES:
        return value
    if "crit" in value:
        return "critical"
    if "warn" in value:
        return "warning"
    return "info"


def _safe_float(value: object) -> Optional[float]:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _calculate_age_seconds(alert: AlertDict) -> float:
    age = _safe_float(alert.get("age_seconds"))
    if age is not None:
        return max(0.0, age)
    received = _safe_float(alert.get("received_timestamp"))
    if received is None:
        return 0.0
    return max(0.0, time.time() - received)


def _format_age_label(age_seconds: float) -> str:
    if age_seconds < 1:
        return "just now"
    if age_seconds < 60:
        return f"{int(age_seconds)}s ago"
    minutes = int(age_seconds // 60)
    seconds = int(age_seconds % 60)
    return f"{minutes}m {seconds}s ago"


def _update_stats(alert_entry: AlertDict) -> None:
    stats = st.session_state["alert_stats"]
    severity = alert_entry["severity"]
    signal = alert_entry["signal"]
    vehicle_id = alert_entry["vehicle_id"]

    stats["total_alerts"] = stats.get("total_alerts", 0) + 1
    stats["by_severity"][severity] = stats["by_severity"].get(severity, 0) + 1
    stats["by_signal"][signal] = stats["by_signal"].get(signal, 0) + 1

    vehicle_stats = stats["by_vehicle"].setdefault(
        vehicle_id, {"total_alerts": 0, "by_severity": {}, "by_signal": {}}
    )
    vehicle_stats["total_alerts"] += 1
    vehicle_stats["by_severity"][severity] = vehicle_stats["by_severity"].get(severity, 0) + 1
    vehicle_stats["by_signal"][signal] = vehicle_stats["by_signal"].get(signal, 0) + 1


def add_alert(alert: Dict[str, object], vehicle_id: str) -> None:
    """
    Store a single alert emitted by the real-time pipeline.

    Parameters
    ----------
    alert
        Alert payload from the WebSocket message.
    vehicle_id
        Identifier for the vehicle/driver emitting the alert.
    """
    if not alert or not isinstance(alert, dict):
        return

    _ensure_state_containers()

    normalized_vehicle = _normalize_vehicle_id(vehicle_id or alert.get("vehicle_id"))
    severity = _normalize_severity(alert.get("severity"))
    signal = str(alert.get("signal") or "unknown_signal")
    lap = alert.get("lap")
    message = str(alert.get("message") or "No message provided").strip()
    received_timestamp = time.time()

    new_entry: AlertDict = {
        "signal": signal,
        "severity": severity,
        "message": message,
        "lap": lap,
        "vehicle_id": normalized_vehicle,
        "timestamp": alert.get("timestamp"),
        "metrics": alert.get("metrics"),
        "received_timestamp": received_timestamp,
    }

    history = list(st.session_state["alert_history"])
    duplicate = any(
        entry.get("signal") == new_entry["signal"]
        and entry.get("lap") == new_entry["lap"]
        and entry.get("vehicle_id") == new_entry["vehicle_id"]
        for entry in history
    )
    if duplicate:
        return

    history.append(new_entry)
    st.session_state["alert_history"] = history
    _update_stats(new_entry)


def get_active_alerts(max_age_seconds: int = DEFAULT_ALERT_TTL_SECONDS) -> List[AlertDict]:
    """
    Return alerts that are still within the active TTL window.

    Parameters
    ----------
    max_age_seconds
        Maximum age (in seconds) that an alert remains visible.

    Returns
    -------
    list of dict
        Alerts ordered from newest to oldest, each including an `age_seconds` field.
    """
    _ensure_state_containers()

    now = time.time()
    history = list(st.session_state["alert_history"])
    active_records: List[AlertDict] = []
    survivors: List[AlertDict] = []

    for entry in history:
        age = now - float(entry.get("received_timestamp", now))
        if age <= max_age_seconds:
            record = dict(entry)
            record["age_seconds"] = max(0.0, age)
            active_records.append(record)
            survivors.append(entry)

    if len(survivors) != len(history):
        st.session_state["alert_history"] = survivors

    active_records.sort(key=lambda record: record.get("received_timestamp", 0), reverse=True)
    return active_records


def render_alert_item(alert: AlertDict) -> None:
    """
    Render a single alert item with severity styling.

    Parameters
    ----------
    alert
        Alert dictionary containing signal, severity, message, lap, and age.
    """
    severity = _normalize_severity(alert.get("severity"))
    style = SEVERITY_STYLES[severity]
    lap_value = alert.get("lap")
    lap_display = lap_value if lap_value not in (None, "") else "—"
    signal = str(alert.get("signal", "unknown_signal"))
    message = str(alert.get("message", "No message provided"))
    vehicle = alert.get("vehicle_id", "unassigned")
    age_seconds = _calculate_age_seconds(alert)
    age_label = _format_age_label(age_seconds)

    safe_signal = html.escape(signal)
    safe_message = html.escape(message)

    st.markdown(
        f"""
        <div style="background-color:{style['bg']};
                    border:1px solid {style['border']};
                    border-radius:0.8rem;
                    padding:0.9rem;
                    margin-bottom:0.4rem;">
            <div style="font-weight:600;color:{style['text']}">
                {style['emoji']} Lap {lap_display} | {safe_signal}
            </div>
            <div style="color:{style['text']};opacity:0.9;margin-top:0.25rem;">
                {safe_message}
            </div>
            <div style="color:{style['text']};opacity:0.7;font-size:0.85rem;margin-top:0.35rem;">
                {vehicle} · {severity.title()} · {age_label}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if alert.get("metrics") or alert.get("timestamp"):
        with st.expander("Alert details", expanded=False):
            st.json(
                {
                    "vehicle_id": vehicle,
                    "signal": signal,
                    "severity": severity,
                    "lap": lap_value,
                    "message": message,
                    "age_seconds": round(age_seconds, 1),
                    "timestamp": alert.get("timestamp"),
                    "metrics": alert.get("metrics"),
                }
            )


def render_alerts_panel(
    alerts: Optional[List[AlertDict]] = None,
    max_alerts: int = 10,
    container=None
) -> None:
    """
    Display the active alerts panel inside the provided Streamlit container.

    Parameters
    ----------
    alerts
        Precomputed alert list. If None, active alerts are fetched automatically.
    max_alerts
        Maximum number of alerts to display.
    container
        Streamlit container/column to render into.
    """
    _ensure_state_containers()
    active_alerts = alerts if alerts is not None else get_active_alerts()
    visible_alerts = active_alerts[:max_alerts]

    target = container if container is not None else st.container()
    with target:
        st.subheader("Live Alerts")
        if not visible_alerts:
            st.success("No active alerts in the last few seconds. Stay on it! 💪")
            return

        if len(active_alerts) > max_alerts:
            st.caption(f"Showing {len(visible_alerts)} of {len(active_alerts)} active alerts")

        for alert in visible_alerts:
            render_alert_item(alert)


def get_alert_statistics(vehicle_id: str | None = None) -> Dict[str, Dict[str, int]]:
    """
    Summarize cumulative alert statistics for the entire session or a single vehicle.

    Parameters
    ----------
    vehicle_id
        Optional vehicle filter. When provided, stats are scoped to that vehicle.

    Returns
    -------
    dict
        Keys include `total_alerts`, `by_severity`, and `by_signal`.
    """
    _ensure_state_containers()
    stats = st.session_state.get(
        "alert_stats",
        {
            "total_alerts": 0,
            "by_severity": {},
            "by_signal": {},
            "by_vehicle": {},
        },
    )

    if vehicle_id:
        scoped = stats["by_vehicle"].get(vehicle_id, {"total_alerts": 0, "by_severity": {}, "by_signal": {}})
        return {
            "total_alerts": scoped.get("total_alerts", 0),
            "by_severity": dict(scoped.get("by_severity", {})),
            "by_signal": dict(scoped.get("by_signal", {})),
        }

    return {
        "total_alerts": stats.get("total_alerts", 0),
        "by_severity": dict(stats.get("by_severity", {})),
        "by_signal": dict(stats.get("by_signal", {})),
    }


def _severity_chart(data: Dict[str, int]) -> alt.Chart:
    severity_order = ["critical", "warning", "info"]
    severity_df = pd.DataFrame(
        [{"Severity": key.title(), "Count": data.get(key, 0), "severity_key": key} for key in severity_order]
    )
    color_scale = alt.Scale(
        domain=[key.title() for key in severity_order],
        range=[SEVERITY_STYLES[key]["border"] for key in severity_order],
    )
    return (
        alt.Chart(severity_df)
        .transform_filter("datum.Count > 0")
        .mark_bar()
        .encode(
            x=alt.X("Severity:N", sort=severity_order),
            y="Count:Q",
            color=alt.Color("Severity:N", scale=color_scale),
            tooltip=["Severity", "Count"],
        )
    )


def _signal_chart(data: Dict[str, int]) -> alt.Chart:
    signal_df = pd.DataFrame(
        [{"Signal": key.replace("_", " "), "Count": value} for key, value in sorted(data.items())]
    )
    return (
        alt.Chart(signal_df)
        .mark_bar(color="#4a73ff")
        .encode(x=alt.X("Signal:N", sort="-y"), y="Count:Q", tooltip=["Signal", "Count"])
    )


def render_alert_statistics(stats: Dict[str, Dict[str, int]]) -> None:
    """
    Render aggregate statistics including metrics, proportions, and bar charts.
    """
    total_alerts = stats.get("total_alerts", 0)
    severity_breakdown = stats.get("by_severity", {})
    signal_breakdown = stats.get("by_signal", {})

    st.subheader("Alert Statistics")
    st.metric("Total Alerts", int(total_alerts))

    critical = severity_breakdown.get("critical", 0)
    warning = severity_breakdown.get("warning", 0)
    info = severity_breakdown.get("info", 0)

    def pct(value: int) -> str:
        return f"{(value / total_alerts * 100):.0f}%" if total_alerts else "0%"

    col1, col2, col3 = st.columns(3)
    col1.metric("Critical %", pct(critical), f"{critical} alerts")
    col2.metric("Warning %", pct(warning), f"{warning} alerts")
    col3.metric("Info %", pct(info), f"{info} alerts")

    chart_col1, chart_col2 = st.columns(2)
    with chart_col1:
        if sum(severity_breakdown.values()):
            st.altair_chart(_severity_chart(severity_breakdown), use_container_width=True)
        else:
            st.info("No severity data yet.")

    with chart_col2:
        if signal_breakdown:
            st.altair_chart(_signal_chart(signal_breakdown), use_container_width=True)
        else:
            st.info("No signal breakdown yet.")


def render(_: Dict[str, pd.DataFrame]) -> None:
    """
    Streamlit page hook used when live_detection is rendered as a standalone view.
    """
    st.title("🛡️ Real-Time Alerts")
    st.caption("WebSocket-powered telemetry alerts appear here as they stream in.")

    active_alerts = get_active_alerts()
    render_alerts_panel(active_alerts)

    st.markdown("---")
    stats = get_alert_statistics()
    render_alert_statistics(stats)
