"""
Enhanced live data monitor that combines the live telemetry map, per-vehicle
channel charts, lap summaries, and highlight feeds.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd
import plotly.graph_objects as go
import pyarrow.parquet as pq
import streamlit as st

PROCESSED_ROOT = Path(__file__).resolve().parents[3] / "processed_data"
REPLAY_FILENAME = "replay/live_report.json"
DETECTION_FILENAME = "replay/live_detection.json"

TRACK_COLORS: Dict[str, str] = {
    "GR86-001": "#FF6B6B",
    "GR86-002": "#4ECDC4",
    "GR86-003": "#45B7D1",
    "GR86-004": "#FFA07A",
    "GR86-005": "#98D8C8",
    "GR86-006": "#F7DC6F",
    "GR86-007": "#BB8FCE",
}
DEFAULT_TRACK_COLOR = "#999999"

CHANNEL_OPTIONS: Dict[str, Tuple[str, str, str]] = {
    "Speed (km/h)": ("speed", "Speed (km/h)", "#FF8C00"),
    "Throttle (%)": ("throttle_pct", "Throttle (%)", "#4ECDC4"),
    "Brake (%)": ("brake_pct", "Brake (%)", "#E74C3C"),
}
TrailPoint = Tuple[float, float, Optional[float]]

DEFAULT_SPEED_LIMIT = 200.0
MAX_TRAIL_POINTS = 500  # Increased from 20 to 500 for full lap coverage
TRACK_OUTLINE_SESSION_KEY = "track_outline_points"
SPEED_GAUGE_COLOR = "#FF6B6B"
THROTTLE_GAUGE_COLOR = "#4ECDC4"
BRAKE_GAUGE_COLOR = "#E74C3C"
TRAIL_COLOR_SCALE = "Greys"


def _as_float(value: object) -> Optional[float]:
    """Convert arbitrary objects into floats when possible."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        return float(value)
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result):
        return None
    return result


def _sanitize_percentage(value: object) -> float:
    numeric = _as_float(value)
    if numeric is None:
        return 0.0
    return max(0.0, min(100.0, numeric))


def _parse_timestamp(value: object) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    if isinstance(value, str) and value:
        normalized = value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _format_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds <= 0.0 or math.isnan(seconds):
        return "—"
    minutes, remainder = divmod(seconds, 60.0)
    return f"{int(minutes):02d}:{remainder:05.2f}"


def _normalize_trail_entry(point: object) -> Optional[TrailPoint]:
    if isinstance(point, dict):
        lat = point.get("lat") or point.get("latitude") or point.get("latitude_deg")
        lon = point.get("lon") or point.get("longitude") or point.get("longitude_deg")
        speed = point.get("speed") or point.get("speed_kmh")
    elif isinstance(point, Sequence) and not isinstance(point, (str, bytes)):
        lat = point[0] if len(point) > 0 else None
        lon = point[1] if len(point) > 1 else None
        speed = point[2] if len(point) > 2 else None
    else:
        return None
    lat_f = _as_float(lat)
    lon_f = _as_float(lon)
    if lat_f is None or lon_f is None:
        return None
    return (lat_f, lon_f, _as_float(speed))


def _sanitize_trail(points: Optional[Sequence[object]]) -> List[TrailPoint]:
    if not points:
        return []
    sanitized: List[TrailPoint] = []
    window = list(points)[-MAX_TRAIL_POINTS:]
    for point in window:
        normalized = _normalize_trail_entry(point)
        if normalized is not None:
            sanitized.append(normalized)
    return sanitized


def _get_outline_points() -> Optional[List[Tuple[float, float]]]:
    outline = st.session_state.get(TRACK_OUTLINE_SESSION_KEY)
    if not outline:
        return None
    sanitized: List[Tuple[float, float]] = []
    for entry in outline:
        normalized = _normalize_trail_entry(entry)
        if normalized:
            sanitized.append((normalized[0], normalized[1]))  # lat, lon
    return sanitized or None


def _format_metric(value: object, *, decimals: int = 1, suffix: str = "") -> str:
    try:
        val = float(value)
    except (TypeError, ValueError):
        val = math.nan
    if isinstance(val, float) and math.isnan(val):
        return "N/A" if not suffix else f"N/A {suffix}"
    formatted = f"{val:.{decimals}f}"
    return formatted if not suffix else f"{formatted} {suffix}"


def render_speed_gauge(speed_kmh: float, max_speed: float = DEFAULT_SPEED_LIMIT) -> go.Figure:
    """Render a Plotly gauge that represents the latest vehicle speed."""
    max_speed = max(max_speed, 1.0)
    value = _as_float(speed_kmh) or 0.0
    clamped_value = max(0.0, min(value, max_speed))
    steps = []
    if max_speed >= 0:
        steps.append({"range": [0, min(100.0, max_speed)], "color": "rgba(78,205,196,0.35)"})
    if max_speed > 100.0:
        steps.append({"range": [100.0, min(180.0, max_speed)], "color": "rgba(255,193,7,0.35)"})
    if max_speed > 180.0:
        steps.append({"range": [180.0, max_speed], "color": "rgba(231,76,60,0.35)"})
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=clamped_value,
            number={"suffix": " km/h", "font": {"size": 28}},
            title={"text": "Speed"},
            gauge={
                "axis": {"range": [0, max_speed]},
                "bar": {"color": SPEED_GAUGE_COLOR},
                "steps": steps,
                "threshold": {"line": {"color": "#ffffff", "width": 3}, "value": clamped_value},
            },
        )
    )
    fig.update_layout(
        height=260,
        margin=dict(l=25, r=25, t=50, b=20),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#f0f2f6"),
    )
    return fig


def render_throttle_gauge(throttle_pct: float) -> go.Figure:
    """Render throttle percentage as a horizontal bullet gauge for real-time updates."""
    value = _sanitize_percentage(throttle_pct)
    fig = go.Figure(
        go.Indicator(
            mode="number+gauge",
            value=value,
            number={"suffix": " %", "font": {"size": 24}},
            title={"text": "Throttle"},
            gauge={
                "shape": "bullet",
                "axis": {"range": [0, 100]},
                "bar": {"color": THROTTLE_GAUGE_COLOR},
                "bgcolor": "rgba(255,255,255,0.08)",
                "threshold": {"line": {"color": "#ffffff", "width": 2}, "value": value},
            },
        )
    )
    fig.update_layout(
        height=200,
        margin=dict(l=15, r=15, t=40, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#f0f2f6"),
    )
    return fig


def render_brake_gauge(brake_pct: float) -> go.Figure:
    """Render brake pressure percentage as a red horizontal gauge."""
    value = _sanitize_percentage(brake_pct)
    fig = go.Figure(
        go.Indicator(
            mode="number+gauge",
            value=value,
            number={"suffix": " %", "font": {"size": 24}},
            title={"text": "Brake"},
            gauge={
                "shape": "bullet",
                "axis": {"range": [0, 100]},
                "bar": {"color": BRAKE_GAUGE_COLOR},
                "bgcolor": "rgba(255,255,255,0.08)",
                "threshold": {"line": {"color": "#ffffff", "width": 2}, "value": value},
            },
        )
    )
    fig.update_layout(
        height=200,
        margin=dict(l=15, r=15, t=40, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#f0f2f6"),
    )
    return fig


def render_track_map(
    lat: float,
    lon: float,
    trail_points: Sequence[TrailPoint],
    vehicle_id: str,
    *,
    speed_kmh: Optional[float] = None,
) -> go.Figure:
    """Render a 2D track map with the current vehicle position and historical trail."""
    trail = _sanitize_trail(trail_points)
    lat_value = _as_float(lat)
    lon_value = _as_float(lon)
    if (lat_value is None or lon_value is None) and trail:
        lat_value, lon_value, inferred_speed = trail[-1]
        speed_kmh = speed_kmh or inferred_speed
    if trail and speed_kmh is None:
        speed_kmh = trail[-1][2]

    fig = go.Figure()
    outline = _get_outline_points()
    if outline:
        outline_lats = [pt[0] for pt in outline]
        outline_lons = [pt[1] for pt in outline]
        fig.add_trace(
            go.Scatter(
                x=outline_lons,
                y=outline_lats,
                mode="lines",
                line=dict(color="rgba(255,255,255,0.15)", width=1.5, dash="dot"),
                name="Track outline",
                hoverinfo="skip",
            )
        )

    if trail:
        trail_lats = [pt[0] for pt in trail]
        trail_lons = [pt[1] for pt in trail]
        trail_speeds = [pt[2] for pt in trail]
        fig.add_trace(
            go.Scatter(
                x=trail_lons,
                y=trail_lats,
                mode="lines",
                line=dict(color="rgba(255,255,255,0.3)", width=2),
                name="Trail",
                showlegend=False,
            )
        )
        if any(speed is not None for speed in trail_speeds):
            color_values = [speed if speed is not None else 0.0 for speed in trail_speeds]
            fig.add_trace(
                go.Scatter(
                    x=trail_lons,
                    y=trail_lats,
                    mode="markers",
                    marker=dict(
                        size=8,
                        color=color_values,
                        colorscale=TRAIL_COLOR_SCALE,
                        showscale=False,
                    ),
                    name="Speed trail",
                    showlegend=False,
                )
            )

    if lat_value is not None and lon_value is not None:
        fig.add_trace(
            go.Scatter(
                x=[lon_value],
                y=[lat_value],
                mode="markers+text",
                text=[vehicle_id or "Vehicle"],
                textposition="top center",
                marker=dict(color=SPEED_GAUGE_COLOR, size=16, line=dict(color="#ffffff", width=2)),
                name="Current position",
                hovertemplate="Lat %{y:.6f}<br>Lon %{x:.6f}<extra></extra>",
            )
        )
        if speed_kmh is not None:
            fig.add_annotation(
                x=lon_value,
                y=lat_value,
                text=f"{speed_kmh:.1f} km/h",
                showarrow=False,
                yshift=-28,
                font=dict(color="#ffffff"),
                bgcolor="rgba(0,0,0,0.65)",
                borderpad=4,
            )

    fig.update_layout(
        title=f"Track Position — {vehicle_id}" if vehicle_id else "Track Position",
        height=420,
        margin=dict(l=10, r=10, t=45, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        hovermode="closest",
        xaxis=dict(title="Longitude (deg)", showgrid=False),
        yaxis=dict(title="Latitude (deg)", showgrid=False, scaleanchor="x", scaleratio=1),
    )
    return fig


def update_session_stats(stats_dict: Dict[str, Any]) -> Dict[str, str]:
    """Track lap timers, best lap, alerts, and average speed cumulatively."""
    if "live_session_stats" not in st.session_state:
        st.session_state.live_session_stats = {
            "current_lap": None,
            "lap_start": None,
            "best_lap": math.inf,
            "lap_history": [],
            "alerts": [],
            "last_timestamp": None,
        }
    state: Dict[str, Any] = st.session_state.live_session_stats
    lap = int(stats_dict.get("lap") or state.get("current_lap") or 0)
    timestamp = _parse_timestamp(stats_dict.get("timestamp"))
    telemetry = stats_dict.get("telemetry") if isinstance(stats_dict.get("telemetry"), dict) else stats_dict
    speed_value = _as_float(stats_dict.get("avg_speed_kmh"))
    if speed_value is None and isinstance(telemetry, dict):
        speed_value = _as_float(telemetry.get("speed_kmh"))

    best_candidate = _as_float(stats_dict.get("best_lap"))
    if best_candidate is not None and best_candidate < state["best_lap"]:
        state["best_lap"] = best_candidate

    if state["current_lap"] is None:
        state["current_lap"] = lap
        if timestamp:
            state["lap_start"] = timestamp
    elif lap != state["current_lap"]:
        if timestamp and state["lap_start"]:
            elapsed = (timestamp - state["lap_start"]).total_seconds()
            if elapsed > 0:
                state["lap_history"].append(elapsed)
                if elapsed < state["best_lap"]:
                    state["best_lap"] = elapsed
        state["current_lap"] = lap
        if timestamp:
            state["lap_start"] = timestamp
    elif state["lap_start"] is None and timestamp:
        state["lap_start"] = timestamp

    if timestamp:
        state["last_timestamp"] = timestamp

    alerts = stats_dict.get("alerts")
    if isinstance(alerts, list):
        state["alerts"].extend(alerts)
        state["alerts"] = state["alerts"][-50:]

    current_elapsed = None
    if state["lap_start"] and timestamp:
        current_elapsed = max((timestamp - state["lap_start"]).total_seconds(), 0.0)
    elif state["lap_start"] and state["last_timestamp"]:
        current_elapsed = max((state["last_timestamp"] - state["lap_start"]).total_seconds(), 0.0)

    best_lap = state["best_lap"] if state["best_lap"] != math.inf else None

    return {
        "lap": f"Lap {lap}",
        "lap_timer": _format_duration(current_elapsed),
        "best_lap": _format_duration(best_lap),
        "avg_speed": _format_metric(speed_value, suffix="km/h"),
        "alerts": str(len(state["alerts"])),
    }


def create_gauge_container(speed: float, throttle: float, brake: float) -> None:
    """Render the three telemetry gauges inline using Streamlit columns."""
    col_speed, col_throttle, col_brake = st.columns(3)
    col_speed.plotly_chart(render_speed_gauge(speed), use_container_width=True)
    col_throttle.plotly_chart(render_throttle_gauge(throttle), use_container_width=True)
    col_brake.plotly_chart(render_brake_gauge(brake), use_container_width=True)


def update_track_visualization(telemetry: Dict[str, Any], trail: Optional[Sequence[TrailPoint]] = None) -> None:
    """Update session_state trail buffers and render the latest track visualization."""
    frame = telemetry.get("telemetry") if isinstance(telemetry.get("telemetry"), dict) else telemetry
    vehicle_id = telemetry.get("vehicle_id") or frame.get("vehicle_id") or "Vehicle"
    lat = _as_float(frame.get("latitude_deg"))
    lon = _as_float(frame.get("longitude_deg"))
    speed = _as_float(frame.get("speed_kmh"))
    if lat is None or lon is None:
        st.warning("Telemetry stream missing GPS coordinates.", icon="⚠️")
        return
    state_key = f"track_trail_{vehicle_id}"
    existing: Sequence[TrailPoint] = trail if trail is not None else st.session_state.get(state_key, [])
    updated = _sanitize_trail(list(existing) + [(lat, lon, speed)])
    st.session_state[state_key] = updated
    figure = render_track_map(lat, lon, updated, vehicle_id, speed_kmh=speed)
    st.plotly_chart(figure, use_container_width=True)


@st.cache_data(show_spinner=False)
def discover_sessions() -> Dict[str, Path]:
    sessions: Dict[str, Path] = {}
    if not PROCESSED_ROOT.exists():
        return sessions
    for session_dir in PROCESSED_ROOT.iterdir():
        replay_path = session_dir / REPLAY_FILENAME
        if replay_path.exists():
            sessions[session_dir.name] = replay_path
    return dict(sorted(sessions.items()))


@st.cache_data(show_spinner=False)
def load_report(path: Path) -> Dict[str, object]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


@st.cache_data(show_spinner=False)
def load_detection_report(session_name: str) -> Dict[str, object]:
    path = PROCESSED_ROOT / session_name / DETECTION_FILENAME
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return {}


def vehicles_frame(report: Dict[str, object]) -> pd.DataFrame:
    vehicles = report.get("vehicles", {}) if isinstance(report, dict) else {}
    rows: List[Dict[str, object]] = []
    for vehicle_id, payload in vehicles.items():
        if isinstance(payload, dict):
            row = {"vehicle_id": vehicle_id, **payload}
            rows.append(row)
    if not rows:
        return pd.DataFrame(columns=["vehicle_id", "lap", "speed"])
    frame = pd.DataFrame(rows)
    numeric_candidates = [col for col in frame.columns if col not in {"vehicle_id", "timestamp"}]
    frame[numeric_candidates] = frame[numeric_candidates].apply(pd.to_numeric, errors="coerce")
    if "timestamp" in frame.columns:
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce")
    return frame


@st.cache_data(show_spinner=False)
def load_vehicle_telemetry(
    session_name: str,
    vehicle_id: str,
    *,
    max_rows: int = 6000,
) -> pd.DataFrame:
    telemetry_path = PROCESSED_ROOT / session_name / "telemetry_wide_sorted.parquet"
    if not telemetry_path.exists():
        return pd.DataFrame()

    schema_names = set(pq.read_schema(telemetry_path).names)
    required_columns = {
        "timestamp",
        "vehicle_id",
        "lap",
        "speed",
        "aps",
        "pbrake_f",
        "pbrake_r",
        "latitude_deg",
        "longitude_deg",
    }
    columns = [col for col in required_columns if col in schema_names]
    if not columns:
        return pd.DataFrame()

    df = pd.read_parquet(telemetry_path, columns=list(columns))
    df = df[df["vehicle_id"] == vehicle_id].copy()
    if df.empty:
        return df

    df = df.sort_values("timestamp")
    if max_rows and len(df) > max_rows:
        df = df.tail(max_rows)

    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    if "aps" in df.columns:
        df["throttle_pct"] = df["aps"]
    if {"pbrake_f", "pbrake_r"} <= set(df.columns):
        df["brake_pct"] = (df["pbrake_f"].fillna(0.0) + df["pbrake_r"].fillna(0.0)) / 2.0
    else:
        df["brake_pct"] = math.nan
    return df


@st.cache_data(show_spinner=False)
def load_vehicle_lap_summary(session_name: str, vehicle_id: str) -> pd.DataFrame:
    summary_path = PROCESSED_ROOT / session_name / "lap_summary.csv"
    if not summary_path.exists():
        return pd.DataFrame()
    df = pd.read_csv(summary_path)
    df = df[df["vehicle_id"] == vehicle_id].copy()
    if df.empty:
        return df
    return df.sort_values("lap")


def _vehicle_color(vehicle_id: str) -> str:
    prefix = "-".join(str(vehicle_id).split("-")[:2])
    return TRACK_COLORS.get(prefix, DEFAULT_TRACK_COLOR)


def create_field_map(
    vehicles_df: pd.DataFrame,
    telemetry_history: Optional[pd.DataFrame],
    focus_vehicle: Optional[str],
) -> Optional[go.Figure]:
    if {"latitude_deg", "longitude_deg"} - set(vehicles_df.columns):
        return None
    vehicles_with_gps = vehicles_df.dropna(subset=["latitude_deg", "longitude_deg"])
    if vehicles_with_gps.empty:
        return None

    fig = go.Figure()

    for _, row in vehicles_with_gps.iterrows():
        vehicle_id = row["vehicle_id"]
        color = _vehicle_color(vehicle_id)
        is_focus = focus_vehicle == vehicle_id
        fig.add_trace(
            go.Scatter(
                x=[row["longitude_deg"]],
                y=[row["latitude_deg"]],
                mode="markers+text",
                marker=dict(
                    size=14 if is_focus else 10,
                    color="#FF0000" if is_focus else color,
                    line=dict(color="#ffffff", width=2),
                ),
                text=[vehicle_id],
                textposition="bottom center",
                name=vehicle_id,
                hovertemplate=(
                    f"<b>{vehicle_id}</b><br>Lap: {row.get('lap', 'N/A')}<br>"
                    f"Speed: {_format_metric(row.get('speed'), suffix='km/h')}<br>"
                    f"Throttle: {_format_metric(row.get('throttle_pct'), suffix='%')}<br>"
                    f"Brake: {_format_metric(row.get('brake_pct'), suffix='%')}<br>"
                    f"Time: {row.get('timestamp', 'N/A')}<extra></extra>"
                ),
                showlegend=False,
            )
        )

    if telemetry_history is not None and not telemetry_history.empty:
        trail = telemetry_history.dropna(subset=["latitude_deg", "longitude_deg"])
        if not trail.empty:
            fig.add_trace(
                go.Scatter(
                    x=trail["longitude_deg"],
                    y=trail["latitude_deg"],
                    mode="lines",
                    line=dict(color="#FF9F1C", width=2, dash="dash"),
                    name="Focus trail",
                    showlegend=False,
                )
            )

    fig.update_layout(
        title="Field View — Live Positions",
        xaxis_title="Longitude (deg)",
        yaxis_title="Latitude (deg)",
        height=420,
        hovermode="closest",
    )
    return fig


def create_channel_timeseries(
    telemetry_df: pd.DataFrame,
    column: str,
    label: str,
    color: str,
) -> Optional[go.Figure]:
    if telemetry_df.empty or column not in telemetry_df.columns:
        return None
    metric_df = telemetry_df.dropna(subset=["timestamp", column])
    if metric_df.empty:
        return None
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=metric_df["timestamp"],
            y=metric_df[column],
            mode="lines+markers",
            line=dict(color=color, width=2),
            marker=dict(size=4),
            name=label,
        )
    )
    fig.update_layout(
        title=f"{label} over Time",
        xaxis_title="Timestamp",
        yaxis_title=label,
        hovermode="x unified",
        height=320,
    )
    return fig


def create_lap_duration_chart(lap_summary_df: pd.DataFrame) -> Optional[go.Figure]:
    if lap_summary_df.empty or "lap_duration_s" not in lap_summary_df.columns:
        return None
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=lap_summary_df["lap"],
            y=lap_summary_df["lap_duration_s"],
            marker=dict(color="#FFA500"),
            name="Lap duration",
        )
    )
    best = lap_summary_df["lap_duration_s"].min()
    fig.add_hline(
        y=best,
        line_dash="dash",
        line_color="#D7263D",
        annotation_text=f"Best lap {best:.2f}s",
        annotation_position="bottom right",
    )
    fig.update_layout(
        title="Lap Duration vs Lap",
        xaxis_title="Lap",
        yaxis_title="Duration (s)",
        showlegend=False,
        height=320,
    )
    return fig


def create_focus_track_map(telemetry_df: pd.DataFrame, vehicle_id: str) -> Optional[go.Figure]:
    if telemetry_df.empty or {"latitude_deg", "longitude_deg"} - set(telemetry_df.columns):
        return None
    path_df = telemetry_df.dropna(subset=["latitude_deg", "longitude_deg"])
    if path_df.empty:
        return None
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=path_df["longitude_deg"],
            y=path_df["latitude_deg"],
            mode="lines",
            line=dict(color="#FF9F1C", width=2),
            name="Path",
        )
    )
    current = path_df.iloc[-1]
    fig.add_trace(
        go.Scatter(
            x=[current["longitude_deg"]],
            y=[current["latitude_deg"]],
            mode="markers",
            marker=dict(color="#FF0000", size=12, line=dict(color="#ffffff", width=2)),
            name="Current position",
        )
    )
    fig.update_layout(
        title=f"Focus Vehicle Trace — {vehicle_id}",
        xaxis_title="Longitude (deg)",
        yaxis_title="Latitude (deg)",
        height=360,
        hovermode="closest",
    )
    return fig


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    """Render live telemetry dashboard with WebSocket support."""
    from dashboard.sections import realtime_ui

    realtime_ui.render()



if __name__ == "__main__":
    render({})
