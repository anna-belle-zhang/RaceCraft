"""Live telemetry dashboard consuming replay_stream outputs.

This Dash app polls the JSON artifacts written by ``tools/replay_stream.py`` and
renders a near-real-time view of current laps, speeds, and highlight events for
each vehicle. It shares the same GR Cup branding as the post-event dashboard.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Dict, Optional, List

import dash
from dash import Dash, Input, Output, State, dcc, html, dash_table
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.dashboard.replay_backend import (
    ReplayManager,
    calculate_replay_duration,
    load_vehicle_metadata,
)

PROCESSED_ROOT = REPO_ROOT / "processed"
REPLAY_FILENAME = "replay/live_report.json"
WEATHER_FILENAME = "weather.csv"

CHANNEL_OPTIONS = [
    {"label": "Speed (km/h)", "value": "speed"},
    {"label": "Throttle (%)", "value": "throttle_pct"},
    {"label": "Brake (%)", "value": "brake_pct"},
]

CHANNEL_LABELS = {item["value"]: item["label"] for item in CHANNEL_OPTIONS}
DEFAULT_REPLAY_SPEED = 30.0

WEATHER_CACHE: Dict[str, Optional[pd.DataFrame]] = {}
replay_manager = ReplayManager()


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return "n/a"
    seconds = max(0.0, float(seconds))
    total_seconds = int(round(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes or hours:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def control_button_label(state: Optional[str]) -> str:
    mapping = {
        "running": "⏸ PAUSE",
        "paused": "▶ RESUME",
        "completed": "✓ DONE",
        "stopped": "✓ DONE",
    }
    return mapping.get(state or "idle", "▶ START")


def build_progress_children(status: Optional[dict]) -> list:
    if not status or status.get("state") in {"idle", None}:
        return [html.Div("Replay idle.")]

    percent = status.get("progress_pct")
    percent_value = f"{percent:.1f}%" if percent is not None else "n/a"
    rows_processed = status.get("rows_processed")
    total_rows = status.get("total_rows")
    if rows_processed is not None:
        rows_text = f"{rows_processed:,}"
        if total_rows:
            rows_text = f"{rows_text} / {total_rows:,}"
    else:
        rows_text = "n/a"

    elapsed = format_duration(status.get("elapsed_seconds"))
    remaining = format_duration(status.get("remaining_seconds"))

    progress_bar = html.Div(
        style={
            "backgroundColor": "#121621",
            "borderRadius": "6px",
            "height": "10px",
            "overflow": "hidden",
        },
        children=[
            html.Div(
                style={
                    "width": f"{percent:.1f}%" if percent is not None else "0%",
                    "height": "100%",
                    "backgroundColor": "#c00021",
                    "transition": "width 0.4s ease",
                }
            )
        ],
    )

    return [
        progress_bar,
        html.Div(f"Progress: {percent_value}"),
        html.Div(f"Rows processed: {rows_text}"),
        html.Div(f"Elapsed: {elapsed} | Remaining: {remaining}"),
    ]


def describe_replay_status(status: Optional[dict]) -> str:
    if not status:
        return "Replay idle."
    state = status.get("state") or "idle"
    session = status.get("session") or "unknown session"
    vehicle = status.get("vehicle") or "all vehicles"
    speed = status.get("speed")
    speed_txt = f"{speed:.1f}x" if isinstance(speed, (int, float)) else "default speed"

    if state == "running":
        return f"Streaming {session} for {vehicle} at {speed_txt}."
    if state == "paused":
        return f"Replay paused for {session} ({vehicle})."
    if state == "completed":
        return f"Replay completed for {session}."
    if state == "stopped":
        return f"Replay stopped for {session}."
    if state == "error":
        return f"Replay encountered an error for {session}. Check logs."
    return "Replay idle."
SESSION_VEHICLE_CACHE: Dict[str, list[str]] = {}


def _signal_severity_color(severity: str) -> str:
    return {
        "critical": "#ff4d4f",
        "warning": "#ffa940",
        "info": "#1890ff",
    }.get(severity or "", "#4f6bed")


def _summarise_signal_metrics(signal: str, metrics: Optional[dict]) -> str:
    if not metrics:
        return ""
    if signal == "brake_point_consistency":
        cv = metrics.get("cv_percent")
        window = metrics.get("lap_window")
        return f"CV {cv}% over {window} laps" if cv is not None else ""
    if signal == "throttle_smoothness":
        spikes = metrics.get("spike_count")
        jerk = metrics.get("jerk_rms")
        ramp = metrics.get("ramp_time_ms")
        parts = []
        if spikes is not None:
            parts.append(f"{spikes} spikes")
        if jerk is not None:
            parts.append(f"jerk {jerk}")
        if ramp is not None:
            parts.append(f"ramp {ramp} ms")
        return " · ".join(parts)
    if signal == "lap_consistency":
        cv = metrics.get("cv_percent")
        trend = metrics.get("trend")
        window = metrics.get("lap_window")
        parts = []
        if cv is not None:
            parts.append(f"CV {cv}%")
        if window is not None:
            parts.append(f"{window} laps")
        if trend:
            parts.append(trend.title())
        return " · ".join(parts)
    return ""


def render_signal_panel(signals: List[dict]) -> html.Div:
    if not signals:
        return html.Div("No coaching signals yet.")
    cards: List[html.Div] = []
    for entry in reversed(signals[-8:]):  # show most recent 8 signals
        signal_name = entry.get("signal", "signal")
        severity = entry.get("severity", "info")
        vehicle = entry.get("vehicle_id", "vehicle")
        lap = entry.get("lap")
        message = entry.get("message", "")
        metrics_text = _summarise_signal_metrics(signal_name, entry.get("metrics"))
        color = _signal_severity_color(severity)
        badge = html.Span(
            severity.upper(),
            style={
                "backgroundColor": color,
                "color": "#0f1115",
                "padding": "2px 6px",
                "borderRadius": "4px",
                "fontSize": "12px",
                "marginRight": "6px",
            },
        )
        header_text = f"{signal_name.replace('_', ' ').title()} — {vehicle}"
        if lap is not None:
            header_text += f" Lap {lap}"
        body_children = [html.Div(message)]
        if metrics_text:
            body_children.append(
                html.Div(
                    metrics_text,
                    style={"fontSize": "12px", "color": "#c6ced8"},
                )
            )
        cards.append(
            html.Div(
                [
                    html.Div([badge, html.Span(header_text)]),
                    html.Div(body_children, style={"marginTop": "4px"}),
                ],
                style={
                    "border": f"1px solid {color}",
                    "borderRadius": "8px",
                    "padding": "8px",
                    "marginBottom": "8px",
                    "backgroundColor": "#151b28",
                },
            )
        )
    return html.Div(cards)


def discover_live_sessions() -> Dict[str, Path]:
    sessions: Dict[str, Path] = {}
    if not PROCESSED_ROOT.exists():
        return sessions
    for path in PROCESSED_ROOT.iterdir():
        replay_path = path / REPLAY_FILENAME
        if replay_path.exists():
            sessions[path.name] = replay_path
    return sessions

def get_session_vehicle_ids(session_value: Optional[str]) -> list[str]:
    """Return cached list of vehicles for the given session."""
    if not session_value:
        return []
    if session_value in SESSION_VEHICLE_CACHE:
        return SESSION_VEHICLE_CACHE[session_value]
    metadata = load_vehicle_metadata(session_value)
    vehicles = sorted(item.vehicle_id for item in metadata)
    SESSION_VEHICLE_CACHE[session_value] = vehicles
    return vehicles

def load_report(path: Path) -> Optional[dict]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        return None


external_stylesheets = [
    "https://fonts.googleapis.com/css2?family=Barlow+Semi+Condensed:wght@400;600&display=swap",
    "/assets/grcup.css",
]

app: Dash = dash.Dash(
    __name__,
    title="GR Cup Live Telemetry",
    external_stylesheets=external_stylesheets,
)

initial_sessions = discover_live_sessions()
default_session = next(iter(initial_sessions)) if initial_sessions else None

app.layout = html.Div(
    className="app-container",
    style={
        "backgroundColor": "#0f1115",
        "color": "#f0f4f8",
        "fontFamily": "'Barlow Semi Condensed', sans-serif",
        "minHeight": "100vh",
        "padding": "24px",
    },
    children=[
        dcc.Store(id="live-history"),
        dcc.Store(id="replay-config"),
        dcc.Store(id="replay-progress"),
        html.Div(
            className="brand-header",
            children=[
                html.Div(
                    className="brand-lockup",
                    children=[
                        html.Span("Toyota", className="brand-toyota"),
                        html.Span("GR", className="brand-gr"),
                        html.Span("Cup", className="brand-cup"),
                    ],
                ),
                html.Span(
                    "Live Telemetry Monitor",
                    className="brand-tagline",
                ),
            ],
        ),
        html.Div(
            className="toolbar",
            style={"display": "flex", "gap": "12px", "marginBottom": "16px"},
            children=[
                html.Label("Replay feed"),
                dcc.Dropdown(
                    id="live-session-dropdown",
                    options=[
                        {"label": name.replace("_", " ").title(), "value": name}
                        for name in initial_sessions.keys()
                    ],
                    value=default_session,
                    clearable=False,
                    style={
                        "backgroundColor": "#f5f7fa",
                        "color": "#1d2835",
                        "minWidth": "260px",
                        "borderRadius": "6px",
                    },
                ),
                dcc.Interval(id="live-interval", interval=1000, n_intervals=0),
                html.Button(
                    "Download Snapshot",
                    id="btn-live-export",
                    className="export-button",
                ),
                dcc.Download(id="download-live-snapshot"),
            ],
        ),
        html.Div(
            id="replay-controls",
            style={
                "display": "flex",
                "gap": "12px",
                "marginBottom": "16px",
                "flexWrap": "wrap",
            },
            children=[
                html.Div(
                    style={
                        "flex": "1 1 260px",
                        "minWidth": "260px",
                        "backgroundColor": "#1d2835",
                        "padding": "12px",
                        "borderRadius": "10px",
                        "border": "1px solid #394452",
                    },
                    children=[
                        html.Label("Replay dataset"),
                        dcc.Dropdown(
                            id="replay-vehicle",
                            clearable=False,
                            placeholder="All vehicles",
                            options=[],
                            value="__all__",
                            style={
                                "backgroundColor": "#f5f7fa",
                                "color": "#1d2835",
                                "borderRadius": "6px",
                            },
                        ),
                        html.Div(
                            id="replay-vehicle-warning",
                            style={"marginTop": "8px", "fontSize": "14px"},
                        ),
                    ],
                ),
                html.Div(
                    style={
                        "flex": "2 1 360px",
                        "minWidth": "320px",
                        "backgroundColor": "#1d2835",
                        "padding": "12px",
                        "borderRadius": "10px",
                        "border": "1px solid #394452",
                    },
                    children=[
                        html.Label("Start lap"),
                        dcc.Slider(
                            id="replay-start-lap",
                            min=1,
                            max=30,
                            step=1,
                            value=1,
                            marks={1: "1", 10: "10", 20: "20", 30: "30"},
                            tooltip={"always_visible": False},
                        ),
                        html.Div(id="replay-start-lap-label", children="Lap 1"),
                        html.Div(
                            id="lap-slider-stats",
                            style={"marginTop": "8px", "fontSize": "14px"},
                        ),
                    ],
                ),
                html.Div(
                    style={
                        "flex": "1 1 220px",
                        "minWidth": "200px",
                        "backgroundColor": "#1d2835",
                        "padding": "12px",
                        "borderRadius": "10px",
                        "border": "1px solid #394452",
                    },
                    children=[
                        html.Label("Speed"),
                        dcc.Input(
                            id="replay-speed",
                            type="number",
                            value=2,
                            min=0.1,
                            step=0.1,
                            style={"width": "120px"},
                        ),
                        html.Div(
                            id="replay-speed-label",
                            children="Speed: 2.0x",
                            style={"marginTop": "4px"},
                        ),
                        html.Label(
                            "Row limit (optional)",
                            style={"marginTop": "12px", "display": "block"},
                        ),
                        dcc.Input(
                            id="replay-limit",
                            type="number",
                            value=None,
                            min=1,
                            style={"width": "140px"},
                        ),
                    ],
                ),
                html.Div(
                    style={
                        "flex": "1 1 240px",
                        "minWidth": "220px",
                        "backgroundColor": "#1d2835",
                        "padding": "12px",
                        "borderRadius": "10px",
                        "border": "1px solid #394452",
                        "display": "flex",
                        "flexDirection": "column",
                        "gap": "12px",
                        "justifyContent": "space-between",
                    },
                    children=[
                        html.Button(
                            "▶ START",
                            id="replay-control-button",
                            className="export-button",
                            style={"width": "100%"},
                        ),
                        html.Button(
                            "◼ STOP",
                            id="replay-stop-button",
                            className="export-button",
                            style={
                                "backgroundColor": "transparent",
                                "color": "#f0f4f8",
                                "border": "1px solid #394452",
                                "width": "100%",
                            },
                            disabled=True,
                        ),
                        html.Div(
                            id="replay-progress-display",
                            style={"fontSize": "14px"},
                        ),
                    ],
                ),
                dcc.Interval(id="replay-progress-tick", interval=500, n_intervals=0),
            ],
        ),
        html.Div(id="replay-warning-banner", style={"marginBottom": "12px"}),
        html.Div(id="replay-status", style={"marginBottom": "16px"}),
        html.Div(id="live-status", style={"marginBottom": "16px"}),
        html.Div(
            id="live-highlights",
            style={
                "backgroundColor": "#1d2835",
                "padding": "16px",
                "borderRadius": "12px",
                "marginBottom": "16px",
                "border": "1px solid #394452",
            },
        ),
        html.Div(
            id="live-signals",
            style={
                "backgroundColor": "#1d2835",
                "padding": "16px",
                "borderRadius": "12px",
                "marginBottom": "16px",
                "border": "1px solid #394452",
            },
        ),
        dash_table.DataTable(
            id="live-vehicle-table",
            style_table={"overflowX": "auto"},
            style_cell={
                "backgroundColor": "#1d2835",
                "color": "#f0f4f8",
                "border": "1px solid #394452",
                "fontFamily": "'Barlow Semi Condensed', sans-serif",
                "fontSize": "16px",
                "padding": "8px",
            },
            style_header={
                "backgroundColor": "#c00021",
                "color": "#ffffff",
                "fontWeight": "600",
                "border": "none",
            },
            columns=[
                {"name": "Vehicle", "id": "vehicle_id"},
                {"name": "Lap", "id": "lap"},
                {"name": "Speed (km/h)", "id": "speed"},
                {"name": "Throttle (%)", "id": "throttle_pct"},
                {"name": "Brake (%)", "id": "brake_pct"},
                {"name": "Last Update (UTC)", "id": "timestamp"},
            ],
            data=[],
        ),
        html.Div(
            className="telemetry-toolbar",
            style={
                "display": "flex",
                "gap": "12px",
                "margin": "18px 0",
                "flexWrap": "wrap",
            },
            children=[
                html.Div(
                    children=[
                        html.Label("Focus vehicle"),
                        dcc.Dropdown(
                            id="live-focus-vehicle",
                            placeholder="Select vehicle",
                            clearable=True,
                            style={
                                "backgroundColor": "#f5f7fa",
                                "color": "#1d2835",
                                "minWidth": "220px",
                                "borderRadius": "6px",
                            },
                        ),
                    ]
                ),
                html.Div(
                    children=[
                        html.Label("Channel"),
                        dcc.Dropdown(
                            id="live-channel-dropdown",
                            options=CHANNEL_OPTIONS,
                            value="speed",
                            clearable=False,
                            style={
                                "backgroundColor": "#f5f7fa",
                                "color": "#1d2835",
                                "minWidth": "220px",
                                "borderRadius": "6px",
                            },
                        ),
                    ]
                ),
            ],
        ),
        dcc.Graph(
            id="live-channel-graph",
            config={"displaylogo": False},
            style={"height": "320px", "marginBottom": "18px"},
        ),
        dcc.Graph(
            id="live-lapdelta-graph",
            config={"displaylogo": False},
            style={"height": "260px", "marginBottom": "18px"},
        ),
        dcc.Graph(
            id="live-map-graph",
            config={"displaylogo": False},
            style={"height": "280px", "marginBottom": "18px"},
        ),
        dcc.Graph(
            id="live-weather-graph",
            config={"displaylogo": False},
            style={"height": "280px"},
        ),
    ],
)


@app.callback(
    Output("live-session-dropdown", "options"),
    Output("live-session-dropdown", "value"),
    Input("live-interval", "n_intervals"),
    State("live-session-dropdown", "value"),
)
def refresh_sessions(n_intervals: int, current_value: Optional[str]):
    sessions = discover_live_sessions()
    options = [
        {"label": name.replace("_", " ").title(), "value": name}
        for name in sessions.keys()
    ]
    if not options:
        return options, None
    if current_value in sessions:
        return options, current_value
    return options, next(iter(sessions))


@app.callback(
    Output("replay-start-lap", "max"),
    Output("replay-start-lap", "marks"),
    Output("replay-start-lap", "value"),
    Input("live-history", "data"),
    Input("live-session-dropdown", "value"),
    State("replay-start-lap", "value"),
)
def update_start_lap_slider(
    history_store: Optional[dict],
    session_value: Optional[str],
    current_value: Optional[float],
):
    max_lap = 30
    if session_value:
        metadata = load_vehicle_metadata(session_value)
        if metadata:
            max_lap = max(max_lap, max(item.lap_count for item in metadata))
    if history_store:
        laps = []
        for records in history_store.get("lap_records", {}).values():
            if records:
                laps.append(max(item.get("lap", 0) for item in records))
        for progress in history_store.get("lap_progress", {}).values():
            laps.append(progress.get("lap", 0))
        if laps:
            max_lap = max(max(laps), 1)
    marks_step = max(1, max_lap // 5)
    marks = {int(l): str(int(l)) for l in range(1, max_lap + 1, marks_step)}
    marks.setdefault(1, "1")
    marks.setdefault(max_lap, str(max_lap))
    current_value = current_value or 1
    new_value = min(int(current_value), max_lap)
    return int(max_lap), marks, new_value


@app.callback(
    Output("replay-start-lap-label", "children"),
    Input("replay-start-lap", "value"),
)
def update_start_lap_label(value: Optional[float]):
    lap = int(value) if value else 1
    return f"Lap {lap}"


@app.callback(
    Output("replay-speed-label", "children"),
    Input("replay-speed", "value"),
)
def update_speed_label(value: Optional[float]):
    speed = value or DEFAULT_REPLAY_SPEED
    return f"Speed: {speed:.1f}x"


@app.callback(
    Output("replay-vehicle", "options"),
    Output("replay-vehicle", "value"),
    Input("live-session-dropdown", "value"),
    State("replay-vehicle", "value"),
)
def update_replay_vehicle_options(
    session_value: Optional[str],
    current_value: Optional[str],
):
    if not session_value:
        return [], "__all__"
    metadata = load_vehicle_metadata(session_value)
    total_rows = sum(item.row_count for item in metadata)
    options = [
        {
            "label": f"All vehicles — {total_rows:,} rows",
            "value": "__all__",
        }
    ]
    for item in metadata:
        suffix = " (sparse)" if item.is_sparse else ""
        label = (
            f"{item.vehicle_id} — {item.row_count:,} rows, "
            f"{item.lap_count} lap(s){suffix}"
        )
        options.append({"label": label, "value": item.vehicle_id})
    if current_value and any(option["value"] == current_value for option in options):
        return options, current_value
    return options, "__all__"


@app.callback(
    Output("lap-slider-stats", "children"),
    Output("replay-config", "data"),
    Output("replay-warning-banner", "children"),
    Input("replay-start-lap", "value"),
    Input("replay-speed", "value"),
    Input("replay-limit", "value"),
    Input("replay-vehicle", "value"),
    Input("live-session-dropdown", "value"),
)
def update_replay_configuration(
    start_lap: Optional[float],
    speed_value: Optional[float],
    limit_value: Optional[float],
    vehicle_selection: Optional[str],
    session_value: Optional[str],
):
    if not session_value:
        return (
            "Select a replay feed to see lap statistics.",
            None,
            "",
        )

    include_all = not vehicle_selection or vehicle_selection == "__all__"
    target_vehicle = None if include_all else vehicle_selection
    start_lap_int = int(start_lap) if start_lap else 1
    limit_int = int(limit_value) if limit_value else None
    speed = float(speed_value) if speed_value else DEFAULT_REPLAY_SPEED

    try:
        estimate = calculate_replay_duration(
            session_value=session_value,
            vehicle_id=target_vehicle,
            start_lap=start_lap_int,
            speed_multiplier=speed,
            limit=limit_int,
        )
    except FileNotFoundError:
        message = "Lap summary not found for this session."
        return message, None, "Lap summary missing – replay controls disabled."

    total_rows = f"{estimate.total_rows:,}" if estimate.total_rows else "0"
    speed_range = "n/a"
    if estimate.speed_min is not None and estimate.speed_max is not None:
        speed_range = f"{estimate.speed_min:.1f}–{estimate.speed_max:.1f} km/h"
    avg_speed = (
        f"{estimate.avg_speed:.1f} km/h" if estimate.avg_speed is not None else "n/a"
    )
    stats_children = [
        html.Div(
            [
                html.Span(f"Est. {estimate.formatted_duration}"),
                html.Span(" • "),
                html.Span(f"{total_rows} rows"),
                html.Span(" • "),
                html.Span(f"{estimate.lap_count} laps"),
            ]
        ),
        html.Div(
            [
                html.Span(f"Speed range: {speed_range}"),
                html.Span(" | "),
                html.Span(f"Avg speed: {avg_speed}"),
            ]
        ),
    ]

    warning_children = ""
    metadata = load_vehicle_metadata(session_value)
    if not metadata:
        if estimate.total_rows == 0:
            warning_children = "No lap summary available for vehicle metadata."
    else:
        meta_lookup = {item.vehicle_id: item for item in metadata}
        if include_all:
            sparse_count = sum(1 for item in metadata if item.is_sparse)
            if sparse_count:
                warning_children = f"{sparse_count} vehicle(s) flagged as sparse; replay will still include all cars."
        elif target_vehicle in meta_lookup:
            record = meta_lookup[target_vehicle]
            if record.is_sparse:
                warning_children = (
                    f"{target_vehicle} only has {record.row_count} rows across "
                    f"{record.lap_count} lap(s); replay completes quickly."
                )

    config_payload = {
        "session": session_value,
        "vehicle": target_vehicle,
        "include_all": include_all,
        "start_lap": start_lap_int,
        "speed": speed,
        "limit": limit_int,
        "duration": estimate.to_dict(),
    }
    return stats_children, config_payload, warning_children


@app.callback(
    Output("live-status", "children"),
    Output("live-highlights", "children"),
    Output("live-signals", "children"),
    Output("live-vehicle-table", "data"),
    Output("live-history", "data"),
    Output("live-focus-vehicle", "options"),
    Output("live-focus-vehicle", "value"),
    Input("live-interval", "n_intervals"),
    Input("live-session-dropdown", "value"),
    State("live-history", "data"),
    State("live-focus-vehicle", "value"),
)
def update_live_view(
    n_intervals: int,
    session_value: Optional[str],
    history_store: Optional[dict],
    focus_vehicle: Optional[str],
):
    sessions = discover_live_sessions()
    if not session_value:
        return (
            html.Div("No replay feeds detected. Run tools/replay_stream.py first."),
            html.Div(),
            html.Div("No coaching signals yet."),
            [],
            history_store,
            [],
            focus_vehicle,
        )
    replay_path = sessions.get(session_value)
    if replay_path is None:
        return (
            html.Div(f"Replay file not found for session: {session_value}"),
            html.Div(),
            html.Div("No coaching signals yet."),
            [],
            history_store,
            [],
            focus_vehicle,
        )
    report = load_report(replay_path)
    if report is None:
        return (
            html.Div("Waiting for live data…"),
            html.Div(),
            html.Div("No coaching signals yet."),
            [],
            history_store,
            [],
            focus_vehicle,
        )

    generated_at = report.get("generated_at", "n/a")
    current_ts = report.get("current_timestamp", "n/a")
    status = html.Div(
        [
            html.Strong("Generated at: "),
            html.Span(generated_at),
            html.Span("  |  "),
            html.Strong("Current telemetry timestamp: "),
            html.Span(current_ts),
        ]
    )

    highlights = report.get("new_highlights", [])
    if highlights:
        highlight_list = html.Ul(
            [
                html.Li(
                    f"{h['vehicle_id']} Lap {h['lap']} – {h['tag']} (detected {h['detected_at']})"
                )
                for h in highlights
                if h.get("tag")
            ]
        )
        if not highlight_list.children:
            highlight_list = html.Div("No new highlights.")
    else:
        highlight_list = html.Div("No new highlights.")

    vehicles = report.get("vehicles", {})
    rows = []
    for vehicle_id, payload in vehicles.items():
        rows.append(
            {
                "vehicle_id": vehicle_id,
                "lap": payload.get("lap"),
                "speed": payload.get("speed"),
                "throttle_pct": payload.get("throttle_pct"),
                "brake_pct": payload.get("brake_pct"),
                "timestamp": payload.get("timestamp"),
            }
        )

    print(
        f"[LIVE] {session_value} vehicles={len(rows)} generated_at={generated_at} current_ts={current_ts}",
        flush=True,
    )

    # Update history store
    if history_store is None:
        history_store = {
            "vehicles": {},
            "weather": [],
            "lap_progress": {},
            "lap_records": {},
            "signals": [],
            "signal_ids": [],
        }
    history_store.setdefault("vehicles", {})
    history_store.setdefault("weather", [])
    history_store.setdefault("lap_progress", {})
    history_store.setdefault("lap_records", {})
    history_store.setdefault("signals", [])
    history_store.setdefault("signal_ids", [])

    current_dt = pd.to_datetime(current_ts)
    for vehicle_id, payload in vehicles.items():
        vehicle_series = history_store["vehicles"].setdefault(vehicle_id, [])
        vehicle_series.append(
            {
                "timestamp": current_ts,
                "speed": payload.get("speed"),
                "throttle_pct": payload.get("throttle_pct"),
                "brake_pct": payload.get("brake_pct"),
                "latitude_deg": payload.get("latitude_deg"),
                "longitude_deg": payload.get("longitude_deg"),
                "lap": payload.get("lap"),
            }
        )
        if len(vehicle_series) > 500:
            del vehicle_series[:-500]

    weather_point = get_weather_point(session_value, current_dt)
    if weather_point is not None:
        weather_series = history_store["weather"]
        weather_series.append(weather_point)
        if len(weather_series) > 500:
            del weather_series[:-500]

    for vehicle_id, payload in vehicles.items():
        lap_number = payload.get("lap")
        if lap_number is None:
            continue
        lap_state = history_store["lap_progress"].setdefault(
            vehicle_id, {"lap": lap_number, "start": current_dt.isoformat()}
        )
        start_ts = pd.to_datetime(lap_state.get("start")) if lap_state.get("start") else None
        if lap_number < lap_state["lap"]:
            lap_state["lap"] = lap_number
            lap_state["start"] = current_dt.isoformat()
        elif lap_number > lap_state["lap"]:
            if start_ts is not None:
                duration = (current_dt - start_ts).total_seconds()
                records = history_store["lap_records"].setdefault(vehicle_id, [])
                records.append({"lap": lap_state["lap"], "duration": duration})
                if len(records) > 100:
                    del records[:-100]
            lap_state["lap"] = lap_number
            lap_state["start"] = current_dt.isoformat()
        elif start_ts is None:
            lap_state["start"] = current_dt.isoformat()

    new_signals = report.get("new_signals") or []
    signal_ids: List[str] = history_store.get("signal_ids", [])
    signal_log: List[dict] = history_store.get("signals", [])
    for signal_entry in new_signals:
        if not isinstance(signal_entry, dict):
            continue
        signal_id = (
            f"{signal_entry.get('signal')}|{signal_entry.get('vehicle_id')}|"
            f"{signal_entry.get('lap')}|{signal_entry.get('message')}"
        )
        if signal_id in signal_ids:
            continue
        signal_ids.append(signal_id)
        signal_log.append(signal_entry)
    if len(signal_ids) > 200:
        signal_ids[:] = signal_ids[-200:]
    if len(signal_log) > 200:
        signal_log[:] = signal_log[-200:]
    history_store["signal_ids"] = signal_ids
    history_store["signals"] = signal_log

    session_vehicle_ids = set(get_session_vehicle_ids(session_value))
    session_vehicle_ids.update(history_store["vehicles"].keys())

    vehicle_options = [
        {"label": vid, "value": vid} for vid in sorted(session_vehicle_ids)
    ]
    if focus_vehicle not in session_vehicle_ids:
        focus_vehicle = None

    return (
        status,
        highlight_list,
        render_signal_panel(signal_log),
        rows,
        history_store,
        vehicle_options,
        focus_vehicle,
    )


def get_weather_point(session_value: str, current_dt: pd.Timestamp) -> Optional[dict]:
    df = load_weather_df(session_value)
    if df is None or df.empty:
        return None
    idx = (df["timestamp"] - current_dt).abs().idxmin()
    row = df.loc[idx]
    return {
        "timestamp": row["timestamp"].isoformat(),
        "air_temp": row.get("AIR_TEMP"),
        "track_temp": row.get("TRACK_TEMP"),
        "humidity": row.get("HUMIDITY"),
        "wind_speed": row.get("WIND_SPEED"),
    }


def load_weather_df(session_value: str) -> Optional[pd.DataFrame]:
    if session_value in WEATHER_CACHE:
        return WEATHER_CACHE[session_value]
    weather_path = PROCESSED_ROOT / session_value / WEATHER_FILENAME
    if not weather_path.exists():
        WEATHER_CACHE[session_value] = None
        return None
    with weather_path.open("r", encoding="utf-8") as handle:
        first_line = handle.readline()
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    df = pd.read_csv(weather_path, sep=delimiter)
    timestamp_col = None
    for candidate in ("TIME_UTC_SECONDS", "TIME_UTC_STR", "timestamp"):
        if candidate in df.columns:
            timestamp_col = candidate
            break
    if timestamp_col is None:
        WEATHER_CACHE[session_value] = None
        return None
    if timestamp_col == "TIME_UTC_STR":
        df["timestamp"] = pd.to_datetime(df[timestamp_col], utc=True, errors="coerce")
    elif timestamp_col == "TIME_UTC_SECONDS":
        df["timestamp"] = pd.to_datetime(df[timestamp_col], unit="s", utc=True, errors="coerce")
    else:
        df["timestamp"] = pd.to_datetime(df[timestamp_col], utc=True, errors="coerce")
    df = df.dropna(subset=["timestamp"]).sort_values("timestamp")
    WEATHER_CACHE[session_value] = df
    return df


@app.callback(
    Output("live-channel-graph", "figure"),
    Input("live-history", "data"),
    Input("live-focus-vehicle", "value"),
    Input("live-channel-dropdown", "value"),
)
def update_channel_graph(history_store: Optional[dict], vehicle_id: Optional[str], channel: str):
    import plotly.graph_objects as go

    fig = go.Figure()
    fig.update_layout(
        template="plotly_dark",
        margin={"l": 40, "r": 20, "t": 30, "b": 50},
        xaxis_title="Timestamp (UTC)",
        yaxis_title=CHANNEL_LABELS.get(channel, "Value"),
    )
    if not history_store or not vehicle_id:
        fig.add_annotation(
            text="Select a vehicle to view telemetry history.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig

    series = history_store.get("vehicles", {}).get(vehicle_id, [])
    if not series:
        fig.add_annotation(
            text="No telemetry history yet for this vehicle.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig
    df = pd.DataFrame(series)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    fig.add_trace(
        go.Scatter(
            x=df["timestamp"],
            y=df[channel],
            mode="lines+markers",
            line={"color": "#ff6600"},
            name=channel,
        )
    )
    return fig


@app.callback(
    Output("live-weather-graph", "figure"),
    Input("live-history", "data"),
)
def update_weather_graph(history_store: Optional[dict]):
    import plotly.graph_objects as go

    fig = go.Figure()
    fig.update_layout(
        template="plotly_dark",
        margin={"l": 40, "r": 20, "t": 30, "b": 50},
        xaxis_title="Timestamp (UTC)",
        yaxis_title="Value",
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
    )
    if not history_store:
        fig.add_annotation(
            text="No weather data available.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig
    weather_series = history_store.get("weather", [])
    if not weather_series:
        fig.add_annotation(
            text="Weather feed not detected for this session.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig
    df = pd.DataFrame(weather_series)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    for column, label, color in [
        ("air_temp", "Air Temp (°C)", "#ff6600"),
        ("track_temp", "Track Temp (°C)", "#c00021"),
        ("humidity", "Humidity (%)", "#1f77b4"),
        ("wind_speed", "Wind Speed (m/s)", "#2ca02c"),
    ]:
        if column in df and not df[column].isna().all():
            fig.add_trace(
                go.Scatter(
                    x=df["timestamp"],
                    y=df[column],
                    mode="lines",
                    name=label,
                    line={"color": color},
                )
            )
    if not fig.data:
        fig.add_annotation(
            text="Weather metrics unavailable.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
    return fig


@app.callback(
    Output("live-lapdelta-graph", "figure"),
    Input("live-history", "data"),
    Input("live-focus-vehicle", "value"),
)
def update_lap_delta_graph(history_store: Optional[dict], vehicle_id: Optional[str]):
    import plotly.graph_objects as go

    fig = go.Figure()
    fig.update_layout(
        template="plotly_dark",
        margin={"l": 40, "r": 20, "t": 30, "b": 50},
        xaxis_title="Lap",
        yaxis_title="Lap duration (s)",
    )
    if not history_store or not vehicle_id:
        fig.add_annotation(
            text="Select a vehicle to view lap deltas.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig
    records = history_store.get("lap_records", {}).get(vehicle_id, [])
    if not records:
        fig.add_annotation(
            text="Lap durations will appear once a lap completes during replay.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig
    df = pd.DataFrame(records)
    reference = df["duration"].min()
    fig.add_trace(
        go.Bar(
            x=df["lap"],
            y=df["duration"],
            marker_color="#ff6600",
            name="Lap duration",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df["lap"],
            y=[reference] * len(df),
            mode="lines",
            line={"color": "#c00021", "dash": "dash"},
            name="Best lap",
        )
    )
    return fig


@app.callback(
    Output("live-map-graph", "figure"),
    Input("live-history", "data"),
    Input("live-focus-vehicle", "value"),
)
def update_map_graph(history_store: Optional[dict], vehicle_id: Optional[str]):
    import plotly.graph_objects as go

    fig = go.Figure()
    fig.update_layout(
        template="plotly_dark",
        margin={"l": 40, "r": 20, "t": 30, "b": 50},
        xaxis_title="Longitude (deg)",
        yaxis_title="Latitude (deg)",
        yaxis_scaleanchor="x",
        yaxis_scaleratio=1,
    )
    if not history_store or not vehicle_id:
        fig.add_annotation(
            text="Select a vehicle to view the track map.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig

    series = history_store.get("vehicles", {}).get(vehicle_id, [])
    if not series:
        fig.add_annotation(
            text="No telemetry history yet for this vehicle.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig

    df = pd.DataFrame(series)
    if {"latitude_deg", "longitude_deg"} - set(df.columns):
        fig.add_annotation(
            text="Latitude/longitude not available in feed.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig

    df = df.dropna(subset=["latitude_deg", "longitude_deg"])
    if df.empty:
        fig.add_annotation(
            text="Waiting for GPS samples…",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
        )
        return fig

    fig.add_trace(
        go.Scatter(
            x=df["longitude_deg"],
            y=df["latitude_deg"],
            mode="lines",
            line={"color": "#ff6600"},
            name=vehicle_id,
        )
    )
    return fig


@app.callback(
    Output("download-live-snapshot", "data"),
    Input("btn-live-export", "n_clicks"),
    State("live-session-dropdown", "value"),
    prevent_initial_call=True,
)
def export_snapshot(n_clicks: int, session_value: Optional[str]):
    if not session_value:
        return dash.no_update
    sessions = discover_live_sessions()
    replay_path = sessions.get(session_value)
    if replay_path is None or not replay_path.exists():
        return dash.no_update
    report = load_report(replay_path)
    if report is None:
        return dash.no_update
    filename = f"{session_value}_live_snapshot.json"
    content = json.dumps(report, indent=2)
    return dict(content=content, filename=filename)


@app.callback(
    Output("replay-progress", "data"),
    Output("replay-status", "children"),
    Output("replay-progress-display", "children"),
    Output("replay-control-button", "children"),
    Output("replay-stop-button", "disabled"),
    Input("replay-control-button", "n_clicks"),
    Input("replay-stop-button", "n_clicks"),
    Input("replay-progress-tick", "n_intervals"),
    Input("live-session-dropdown", "value"),
    State("replay-config", "data"),
    State("replay-progress", "data"),
    prevent_initial_call=True,
)
def manage_replay_state(
    _control_clicks: Optional[int],
    _stop_clicks: Optional[int],
    _tick: int,
    session_value: Optional[str],
    config: Optional[dict],
    progress_store: Optional[dict],
):
    ctx = dash.callback_context
    trigger_id = getattr(ctx, "triggered_id", None)
    if trigger_id is None and ctx.triggered:
        trigger_id = ctx.triggered[0]["prop_id"].split(".")[0]
    session = session_value or (progress_store or {}).get("session")

    status: Optional[dict]

    if trigger_id == "live-session-dropdown":
        status = replay_manager.status(session) if session else None
    elif trigger_id == "replay-stop-button":
        if not session:
            status = progress_store or None
        else:
            try:
                status = replay_manager.stop(session)
            except Exception as exc:
                status = progress_store or None
                return (
                    status,
                    f"Failed to stop replay: {exc}",
                    build_progress_children(status),
                    control_button_label(status.get("state") if status else None),
                    True,
                )
    elif trigger_id == "replay-control-button":
        if not session:
            status = progress_store or None
            return (
                status,
                "Select a replay feed before launching a replay.",
                build_progress_children(status),
                control_button_label(status.get("state") if status else None),
                True,
            )
        if not config or config.get("session") != session:
            status = replay_manager.status(session)
            return (
                status,
                "Replay configuration not ready for this session.",
                build_progress_children(status),
                control_button_label(status.get("state")),
                status.get("state") not in {"running", "paused"},
            )

        current_status = replay_manager.status(session)
        state = current_status.get("state", "idle")
        try:
            if state in {"idle", "completed", "stopped", "error"}:
                status = replay_manager.start(
                    session,
                    speed=config.get("speed"),
                    vehicle=config.get("vehicle"),
                    start_lap=config.get("start_lap"),
                    limit=config.get("limit"),
                    include_all_vehicles=config.get("include_all", True),
                )
            elif state == "running":
                status = replay_manager.pause(session)
            elif state == "paused":
                status = replay_manager.resume(session)
            else:
                status = current_status
        except Exception as exc:
            status = current_status
            return (
                status,
                f"Replay error: {exc}",
                build_progress_children(status),
                control_button_label(status.get("state")),
                status.get("state") not in {"running", "paused"},
            )
    else:
        status = replay_manager.status(session) if session else progress_store or None

    button_label = control_button_label(status.get("state") if status else None)
    stop_disabled = True
    if status and status.get("state") in {"running", "paused"}:
        stop_disabled = False

    return (
        status,
        describe_replay_status(status),
        build_progress_children(status),
        button_label,
        stop_disabled,
    )


if __name__ == "__main__":
    run_kwargs = {"debug": True, "host": "0.0.0.0", "port": 8060}
    if hasattr(app, "run"):
        app.run(**run_kwargs)
    else:  # Dash < 3 compatibility
        app.run_server(**run_kwargs)
