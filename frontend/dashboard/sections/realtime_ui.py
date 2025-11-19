"""Streamlit orchestrator for the RaceCraft real-time telemetry dashboard."""

from __future__ import annotations

import json, threading, time, logging
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from queue import Empty, Queue
from typing import Any, Dict, List, Optional, Tuple
from time import time as time_now

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

try:  # websocket-client is listed in dashboard requirements
    from websocket import WebSocketApp  # type: ignore
except ImportError:  # pragma: no cover - surfaced via Streamlit warning
    WebSocketApp = None  # type: ignore[misc]

from dashboard.utils.replay_animator import AlertQueue

# Suppress websocket-client library logging spam
logging.getLogger("websocket").setLevel(logging.WARNING)

# Setup debug logging to file
DEBUG_LOG_FILE = Path("/mnt/e/A/Carrace/realtime_debug.log")

def debug_log(message: str) -> None:
    """Write debug message to log file."""
    try:
        with open(DEBUG_LOG_FILE, "a") as f:
            f.write(f"[{datetime.now().strftime('%H:%M:%S.%f')[:-3]}] {message}\n")
    except Exception as e:
        pass

PROCESSED_ROOT = Path(__file__).resolve().parents[3] / "processed_data"
DEFAULT_SERVER_URL = "ws://localhost:8000"
CLIENT_SUFFIX = "/client"
SPEED_CHOICES = [1, 10, 30, 100]
STATUS_BADGES = {
    "connected": "✅ Connected",
    "connecting": "⚠️ Connecting",
    "disconnected": "❌ Disconnected",
}

def _init_stats() -> Dict[str, Any]:
    return {
        "speed_sum": 0.0,
        "speed_count": 0,
        "latest_lap": {},
        "lap_timers": {},
        "alerts_by_type": defaultdict(int),
        "total_alerts": 0,
        "last_update_by_vehicle": {},  # Track last position update time per vehicle
        "consecutive_reruns_without_update": 0,  # Count reruns with no new position data
    }

def _state() -> Dict[str, Any]:
    if "realtime_state" not in st.session_state:
        st.session_state.realtime_state = {
            "status": "disconnected",
            "server_url": DEFAULT_SERVER_URL,
            "resolved_url": _normalize(DEFAULT_SERVER_URL),
            "queue": Queue(),
            "thread": None,
            "stop_event": None,
            "ws": None,
            "alerts": AlertQueue(display_duration_seconds=16),
            "positions": {},
            "trails": {},  # Trail history for each vehicle
            "_map_cache": {"key": None, "figure": None},
            "stats": _init_stats(),
            "selected_vehicle": None,
            "selected_session": None,
            "replay_speed": SPEED_CHOICES[2],
            "last_error": None,
            "last_rerun_time": 0.0,  # Cooldown to prevent rerun spam
            "auto_play": False,  # Whether replay should continue automatically
            "last_data_time": 0.0,  # Track last telemetry data arrival (for auto-stop on silence)
            "ws_retry_count": 0,  # Exponential backoff counter for reconnection
            "last_position_snapshot": {},  # Store last position per vehicle to detect if it changed
            "rerun_counter": 0,  # Count total reruns for diagnostics
            "stall_detected_time": None,  # Timestamp when movement stopped
        }
    return st.session_state.realtime_state  # type: ignore[return-value]

def render(_metrics: Optional[Dict[str, pd.DataFrame]] = None) -> None:
    _metrics = _metrics or {}
    state = _state()

    # Track timing for this render cycle (for diagnostics)
    cycle_start = time_now()
    if "render_start_times" not in state:
        state["render_start_times"] = []
    state["render_start_times"].append(cycle_start)
    # Keep only last 10 for efficiency
    if len(state["render_start_times"]) > 10:
        state["render_start_times"] = state["render_start_times"][-10:]

    queue_depth_before = state["queue"].qsize()
    auto_rerun_info = _prepare_auto_rerun(state, queue_depth_before)

    # Check if we should block waiting for fresh telemetry (auto-play in progress)
    should_wait_for_data = state["auto_play"] and state["status"] in {"connecting", "connected"}
    # OPTIMIZED: Use minimal timeout during auto-play to enable frequent reruns
    # Previous: 0.5s timeout blocked rerun cycles, causing car to freeze
    # Current: 0.05s (50ms) timeout batches telemetry while allowing smooth 2 FPS animation
    # Future: Could use 0.0s (non-blocking) if queue is being processed continuously
    wait_timeout = 0.05 if should_wait_for_data else 0.0
    processed_events = _drain_queue(state, block=should_wait_for_data, timeout=wait_timeout)
    queue_depth_after = state["queue"].qsize()

    # Auto-reconnect logic: if connection dropped but auto-play is enabled, reconnect
    # This enables continuous replay without manual Start clicks
    if state["auto_play"] and state["status"] == "disconnected":
        current_time = time_now()
        # Add a small delay before reconnecting to prevent rapid reconnection loops
        if current_time - state.get("last_reconnect_attempt", 0.0) >= 1.0:
            state["last_reconnect_attempt"] = current_time
            _start_connection(state)

    # Auto-stop if no data received for 10+ seconds (replay completed)
    # This prevents infinite waiting when replay finishes all vehicles
    if state["auto_play"] and state["status"] == "connected":
        current_time = time_now()
        last_data_time = state.get("last_data_time", current_time)
        if last_data_time > 0 and current_time - last_data_time > 10.0:
            state["auto_play"] = False
            _stop_connection(state)

    st.title("🎬 Real-Time Telemetry & Alerts")
    badge = STATUS_BADGES.get(state["status"], "⚪ Idle")
    col_head, col_url = st.columns([2, 1]); col_head.markdown(f"**Connection:** {badge}"); col_url.caption(f"Server: `{state['resolved_url']}`")
    start_clicked = False
    with st.sidebar:
        sessions = discover_sessions()
        st.header("🎛️ Control Panel")
        url_input = st.text_input(
            "Server URL",
            value=state["server_url"],
            help="Base websocket endpoint. `/client` is appended automatically.",
        )
        if url_input != state["server_url"]:
            state["server_url"] = url_input
            state["resolved_url"] = _normalize(url_input)
        speeds = [f"{s}x" for s in SPEED_CHOICES]
        speed_choice = st.selectbox("Replay Speed", speeds, index=speeds.index(f"{state['replay_speed']}x"))
        state["replay_speed"] = int(speed_choice.rstrip("x"))
        session_options = list(sessions.keys()) or ["No processed sessions found"]
        selected_session = st.selectbox("Source File", session_options, format_func=lambda x: x.replace("-", " ").title())
        state["selected_session"] = selected_session if sessions else None
        roster = load_vehicle_roster(selected_session) if sessions else []
        vehicle_options = sorted(set(roster).union(state["positions"].keys()))
        selected_vehicle = st.selectbox("Vehicle", vehicle_options or ["Awaiting data"])
        if vehicle_options:
            state["selected_vehicle"] = selected_vehicle
        col_start, col_stop = st.columns(2)
        if col_start.button("▶️ Start", use_container_width=True):
            start_clicked = True
            state["auto_play"] = True  # Enable auto-play mode for continuous replay
            _start_connection(state)
        if col_stop.button("⏹ Stop", use_container_width=True):
            state["auto_play"] = False  # Disable auto-play mode
            _stop_connection(state)
        st.caption(f"Status: {badge} · Session: {selected_session}")

    # If Start was pressed this run, block briefly so we don't require another manual click
    if start_clicked:
        waited = _drain_queue(state, block=True, timeout=1.0)
        processed_events = processed_events or waited
        queue_depth_after = state["queue"].qsize()

    debug_log(
        f"[QUEUE DRAIN] before={queue_depth_before} after={queue_depth_after} processed_events={processed_events}"
    )

    col_map, col_alerts = st.columns((4, 1))
    with col_map:
        positions_count = len(state["positions"])
        if positions_count == 0:
            debug_log("[MAP SKIP] No positions in session_state yet - waiting for telemetry.")
            st.info("Connect to the telemetry server to populate the map.")
        else:
            figure = _build_track_map(state)
            debug_log(f"[MAP BUILD] Figure is not None: {figure is not None}")
            if figure:
                # Use key with vehicle ID and current position to force chart re-render
                # This ensures map updates on every position change
                selected_vehicle = state.get("selected_vehicle", "unknown")
                vehicle_data = state["positions"].get(selected_vehicle, {})
                debug_log(f"[MAP CHART RENDER START] Vehicle: {selected_vehicle} | Data found: {bool(vehicle_data)}")
                lat = vehicle_data.get("latitude_deg", 0)
                lon = vehicle_data.get("longitude_deg", 0)
                # Use 5 decimal places in key to capture small position changes
                # (0.0001 degrees ≈ 10 meters, 0.00001 degrees ≈ 1 meter)
                map_key = f"track_map_{selected_vehicle}_{lat:.5f}_{lon:.5f}"
                debug_log(f"[MAP CHART KEY] pos=({lat:.5f}, {lon:.5f}) | key={map_key}")
                try:
                    st.plotly_chart(figure, use_container_width=True, key=map_key)
                    debug_log(f"[MAP CHART RENDERED] {selected_vehicle}: plotly_chart completed")
                except Exception as e:
                    debug_log(f"[MAP CHART ERROR] {selected_vehicle}: {str(e)}")
                    st.error(f"Map rendering error: {str(e)}")
            else:
                debug_log(f"[MAP BUILD FAILED] Figure is None - map not being rendered!")
                st.info("Connect to the telemetry server to populate the map.")

        # Display vehicle info and telemetry in compact rows
        selected_vehicle = state.get("selected_vehicle")
        if selected_vehicle and selected_vehicle in state["positions"]:
            vehicle_data = state["positions"][selected_vehicle]

            # Row 1: Vehicle Info (ID, Lap, Speed)
            info_col1, info_col2, info_col3 = st.columns(3)
            with info_col1:
                st.metric("🏎️ Vehicle", selected_vehicle.replace("-", " "))
            with info_col2:
                lap = vehicle_data.get("lap", 0)
                st.metric("Lap", f"{int(lap)}")
            with info_col3:
                speed = vehicle_data.get("speed", 0.0)
                st.metric("Speed", f"{speed:.1f} km/h")

            # Row 2: Telemetry Gauges in compact row (not in expander)
            st.markdown("**Telemetry**", help="Real-time vehicle sensor data")
            gauge_col1, gauge_col2, gauge_col3 = st.columns(3)

            # Get telemetry data
            telemetry = vehicle_data or {}
            specs = [
                ("Speed", telemetry.get("speed", 0.0), 220, "km/h", "#FF6B6B"),
                ("Throttle", telemetry.get("throttle_pct", 0.0), 100, "%", "#4ECDC4"),
                ("Brake", telemetry.get("brake_pct", 0.0), 100, "%", "#E74C3C"),
            ]

            with gauge_col1:
                st.plotly_chart(
                    _make_gauge(float(specs[0][1] or 0.0), specs[0][0], specs[0][2], specs[0][3], specs[0][4]),
                    use_container_width=True, key=f"gauge_speed_{selected_vehicle}"
                )
            with gauge_col2:
                st.plotly_chart(
                    _make_gauge(float(specs[1][1] or 0.0), specs[1][0], specs[1][2], specs[1][3], specs[1][4]),
                    use_container_width=True, key=f"gauge_throttle_{selected_vehicle}"
                )
            with gauge_col3:
                st.plotly_chart(
                    _make_gauge(float(specs[2][1] or 0.0), specs[2][0], specs[2][2], specs[2][3], specs[2][4]),
                    use_container_width=True, key=f"gauge_brake_{selected_vehicle}"
                )
    with col_alerts:
        _render_alerts(state["alerts"])

    st.markdown("---"); st.subheader("Session Statistics")
    stats = state["stats"]; c1, c2, c3, c4 = st.columns(4)
    laps_completed = sum(max(lap - 1, 0) for lap in stats["latest_lap"].values()); avg_speed = (
        stats["speed_sum"] / stats["speed_count"] if stats["speed_count"] else 0.0
    )
    c1.metric("Laps Completed", laps_completed); c2.metric(
        "Current Lap", stats["latest_lap"].get(state.get("selected_vehicle") or "", 0)
    ); c3.metric("Avg Speed", f"{avg_speed:.1f} km/h"); c4.metric("Total Alerts", stats["total_alerts"])
    if stats["alerts_by_type"]:
        st.bar_chart(pd.Series(stats["alerts_by_type"], name="Count"))
    else:
        st.caption("Alerts by type will appear once detections start flowing.")

    if auto_rerun_info:
        final_queue_depth = state["queue"].qsize()
        debug_log(
            f"[RERUN #{auto_rerun_info['counter']}] "
            f"Queue: {auto_rerun_info['queue_before']}→{final_queue_depth} | "
            f"Alerts: {auto_rerun_info['active_alerts']} | "
            f"Status: {auto_rerun_info['status']} | Auto: {auto_rerun_info['auto_play']} | "
            f"{auto_rerun_info['stall_status']} | {auto_rerun_info['change_reason']} | "
            f"CycleDuration: {auto_rerun_info['cycle_duration']:.3f}s | "
            f"CheckDuration: {auto_rerun_info['check_duration']:.3f}s"
        )
        st.rerun()

def _render_gauges(state: Dict[str, Any]) -> None:
    st.subheader("Telemetry")
    vehicle_id = state.get("selected_vehicle")
    pose = state["positions"].get(vehicle_id or "")
    telemetry = pose or {}
    specs = [
        ("Speed (km/h)", telemetry.get("speed", 0.0), 220, "km/h", "#FF6B6B"),
        ("Throttle (%)", telemetry.get("throttle_pct", 0.0), 100, "%", "#4ECDC4"),
        ("Brake (%)", telemetry.get("brake_pct", 0.0), 100, "%", "#E74C3C"),
    ]
    for title, value, maximum, suffix, color in specs:
        st.plotly_chart(_make_gauge(float(value or 0.0), title, maximum, suffix, color), use_container_width=True)
    timer = state["stats"]["lap_timers"].get(vehicle_id or "")
    if timer and timer.get("start") and timer.get("last_event"):
        current = max((timer["last_event"] - timer["start"]).total_seconds(), 0.0)
    else:
        current = None
    best = timer.get("best") if timer else None
    st.metric("Current Lap Time", f"{current:.2f}s" if current is not None else "—")
    st.metric("Best Lap", f"{best:.2f}s" if best is not None else "—")

def _render_alerts(queue: AlertQueue) -> None:
    st.markdown("## 🚨 Alerts")
    alerts = queue.get_active_alerts(max_count=5)  # Reduced from 10 to 5
    if not alerts:
        st.caption("✓ No active alerts"); return

    for alert in alerts:
        severity = (alert.severity or "").lower()
        # Use emoji badge for critical alerts
        if "critical" in severity or "error" in severity:
            badge = "🔴"
        elif "warn" in severity:
            badge = "🟠"
        else:
            badge = "🟡"

        # Compact format: 🔴 Lap 5: Signal
        signal_name = (alert.tag or "signal").replace("_", " ").title()
        with st.container():
            col1, col2 = st.columns([0.3, 0.7])
            with col1:
                st.caption(f"{badge} **Lap {alert.lap}**")
            with col2:
                st.caption(f"_{signal_name}_")

def _start_connection(state: Dict[str, Any]) -> None:
    if WebSocketApp is None:
        state["last_error"] = "websocket-client dependency missing."
        return
    _stop_connection(state)
    stop_event = threading.Event()
    state["stop_event"] = stop_event
    queue: Queue = state["queue"]
    url = state["resolved_url"]

    def _handle_message(_ws: Any, payload: str) -> None:
        try:
            queue.put({"type": "payload", "payload": json.loads(payload)})
        except json.JSONDecodeError as exc:
            queue.put({"type": "error", "error": f"Invalid payload: {exc}"})

    def _run() -> None:
        while not stop_event.is_set():
            queue.put({"type": "status", "status": "connecting"})
            try:
                ws = WebSocketApp(
                    url,
                    on_open=lambda _ws: (
                        queue.put({"type": "status", "status": "connected"}),
                        state.update({"ws_retry_count": 0})  # Reset on successful connection
                    ),
                    on_message=_handle_message,
                    on_error=lambda _ws, err: queue.put({"type": "error", "error": str(err)}),
                    on_close=lambda _ws, code, reason: queue.put(
                        {"type": "status", "status": "disconnected", "detail": reason or code}
                    ),
                )
                state["ws"] = ws
                ws.run_forever(ping_interval=20, ping_timeout=5)
            except Exception as exc:  # pragma: no cover - blocking loop
                queue.put({"type": "error", "error": str(exc)})
            if not stop_event.is_set():
                # Exponential backoff: 1s, 2s, 4s, 8s, 16s, 32s, 60s max
                retry_count = state.get("ws_retry_count", 0)
                backoff_seconds = min(2 ** retry_count, 60.0)  # 2^n seconds, max 60s
                state["ws_retry_count"] = retry_count + 1
                time.sleep(backoff_seconds)
        queue.put({"type": "status", "status": "disconnected"})

    thread = threading.Thread(target=_run, name="telemetry-ws", daemon=True)
    state["thread"] = thread
    state["status"] = "connecting"
    thread.start()

def _stop_connection(state: Dict[str, Any]) -> None:
    stop_event: Optional[threading.Event] = state.get("stop_event")
    if stop_event:
        stop_event.set()
    ws = state.get("ws")
    if ws:
        try:
            ws.close()
        except Exception:
            pass
        state["ws"] = None
    thread: Optional[threading.Thread] = state.get("thread")
    if thread and thread.is_alive():
        thread.join(timeout=1.0)
    state["thread"] = None
    state["stop_event"] = None
    state["status"] = "disconnected"

def _drain_queue(
    state: Dict[str, Any],
    *,
    block: bool = False,
    timeout: float = 0.0,
) -> bool:
    queue: Queue = state["queue"]
    processed = False
    wait_for_event = block
    wait_timeout = max(timeout, 0.0)
    while True:
        try:
            if wait_for_event:
                event = queue.get(timeout=wait_timeout)
            else:
                event = queue.get_nowait()
        except Empty:
            break
        processed = True
        wait_for_event = False  # Only block for the very first event
        wait_timeout = 0.0
        kind = event.get("type")
        if kind == "payload":
            _process_payload(event.get("payload", {}), state)
        elif kind == "status":
            state["status"] = event.get("status", "disconnected")
            if event.get("detail"):
                state["last_error"] = event["detail"]
        elif kind == "error":
            state["last_error"] = event.get("error")
    return processed


def _prepare_auto_rerun(state: Dict[str, Any], queue_depth_before: int) -> Optional[Dict[str, Any]]:
    """Evaluate whether the auto-play loop should trigger another rerun."""
    if not (state.get("auto_play") and state.get("status") in {"connecting", "connected"}):
        return None

    rerun_check_start = time_now()
    current_time = rerun_check_start
    last_rerun_time = state.get("last_rerun_time", 0.0)
    if current_time - last_rerun_time < 0.5:
        return None

    render_times = state.get("render_start_times", [])
    if len(render_times) >= 2:
        cycle_duration = render_times[-1] - render_times[-2]
    else:
        cycle_duration = 0.0

    active_alerts = len(state["alerts"].get_active_alerts())
    selected_vehicle = state.get("selected_vehicle")
    current_position = state["positions"].get(selected_vehicle, {}) if selected_vehicle else {}
    last_snapshot = state.get("last_position_snapshot", {})

    pos_changed = False
    change_reason = "no_vehicle_selected"
    if selected_vehicle:
        curr_lat = current_position.get("latitude_deg")
        curr_lon = current_position.get("longitude_deg")
        curr_speed = current_position.get("speed")

        last_lat = last_snapshot.get("latitude_deg")
        last_lon = last_snapshot.get("longitude_deg")
        last_speed = last_snapshot.get("speed")

        if curr_lat != last_lat or curr_lon != last_lon or curr_speed != last_speed:
            pos_changed = True
            lat_str = f"{curr_lat:.5f}" if curr_lat is not None else "None"
            lon_str = f"{curr_lon:.5f}" if curr_lon is not None else "None"
            spd_str = f"{curr_speed:.1f}" if curr_speed is not None else "None"
            change_reason = f"pos({lat_str},{lon_str}) spd={spd_str}"
        else:
            lat_str = f"{curr_lat:.5f}" if curr_lat is not None else "None"
            lon_str = f"{curr_lon:.5f}" if curr_lon is not None else "None"
            spd_str = f"{curr_speed:.1f}" if curr_speed is not None else "None"
            change_reason = f"stuck({lat_str},{lon_str}) spd={spd_str}"

        state["last_position_snapshot"] = dict(current_position) if current_position else {}
    else:
        state["last_position_snapshot"] = {}

    if "stats" not in state:
        state["stats"] = _init_stats()
    stats = state["stats"]
    if pos_changed:
        stats["consecutive_reruns_without_update"] = 0
        state["stall_detected_time"] = None
    else:
        stats["consecutive_reruns_without_update"] += 1
        if stats["consecutive_reruns_without_update"] == 1:
            state["stall_detected_time"] = current_time

    stall_status = "STALLED" if stats["consecutive_reruns_without_update"] > 2 else "moving"
    rerun_check_duration = time_now() - rerun_check_start

    state["last_rerun_time"] = current_time
    state["rerun_counter"] = state.get("rerun_counter", 0) + 1

    return {
        "counter": state["rerun_counter"],
        "queue_before": queue_depth_before,
        "active_alerts": active_alerts,
        "status": state["status"],
        "auto_play": state["auto_play"],
        "stall_status": stall_status,
        "change_reason": change_reason,
        "cycle_duration": cycle_duration,
        "check_duration": rerun_check_duration,
    }

def _process_payload(payload: Dict[str, Any], state: Dict[str, Any]) -> None:
    # Track data arrival time for auto-stop detection
    arrival_time = time_now()
    state["last_data_time"] = arrival_time

    # Track update frequency
    stats = state.get("stats", {})
    last_update_times = stats.get("last_update_by_vehicle", {})

    telemetry = payload.get("telemetry") or {}
    vehicle_id = payload.get("vehicle_id")
    if not telemetry or not vehicle_id:
        debug_log(f"[PAYLOAD SKIP] Missing telemetry or vehicle_id")
        return

    # Calculate time since last update for this vehicle
    last_update_time = last_update_times.get(vehicle_id, 0.0)
    time_since_last = arrival_time - last_update_time if last_update_time > 0 else 0.0
    last_update_times[vehicle_id] = arrival_time

    timestamp = _parse_timestamp(payload.get("timestamp"))
    lap = int(payload.get("lap") or 0)

    # Log payload processing
    speed = float(telemetry.get("speed_kmh") or 0.0)
    throttle = float(telemetry.get("throttle_pct") or 0.0)
    brake = float(telemetry.get("brake_pct") or 0.0)
    lat = float(telemetry.get("latitude_deg") or 0.0)
    lon = float(telemetry.get("longitude_deg") or 0.0)

    # UPDATE: Also sync vehicle position to live_replay_animated for smooth rendering
    # This ensures the proven animation system gets real-time updates
    try:
        from dashboard.sections import live_replay_animated
        live_replay_animated.update_vehicle_position(
            vehicle_id=vehicle_id,
            lat=lat,
            lon=lon,
            speed=speed,
            lap=lap,
            timestamp=timestamp,
        )
    except Exception as e:
        debug_log(f"[LIVE_REPLAY_UPDATE ERROR] {vehicle_id}: {str(e)}")

    debug_log(
        f"[PAYLOAD PROCESSED] Vehicle: {vehicle_id} | Lap: {lap} | "
        f"Speed: {speed:.1f} km/h | Throttle: {throttle:.1f}% | Brake: {brake:.1f}% | "
        f"Pos: ({lat:.5f}, {lon:.5f}) | TimeSinceLast: {time_since_last:.3f}s"
    )

    if state.get("selected_vehicle") is None:
        state["selected_vehicle"] = vehicle_id

    is_new_vehicle = vehicle_id not in state["positions"]
    state["positions"][vehicle_id] = dict(
        vehicle_id=vehicle_id,
        lap=lap,
        speed=float(telemetry.get("speed_kmh") or 0.0),
        throttle_pct=float(telemetry.get("throttle_pct") or 0.0),
        brake_pct=float(telemetry.get("brake_pct") or 0.0),
        latitude_deg=lat,
        longitude_deg=lon,
        timestamp=timestamp,
    )

    debug_log(
        f"[POSITION UPDATED] {vehicle_id}: ({lat:.5f}, {lon:.5f}) | "
        f"tracked_vehicles={len(state['positions'])} | new_vehicle={is_new_vehicle}"
    )

    # Build trail history (last 500 points) - include speed data for render_track_map
    # Increased from 20 to 500 to show complete track path (full lap coverage)
    trail = state["trails"].setdefault(vehicle_id, [])
    speed_value = float(telemetry.get("speed_kmh") or 0.0)
    trail.append((lat, lon, speed_value))
    if len(trail) > 500:
        trail.pop(0)

    debug_log(f"[TRAIL UPDATED] {vehicle_id}: {len(trail)} points")

    stats = state["stats"]
    stats["latest_lap"][vehicle_id] = lap
    if speed_value >= 0:
        stats["speed_sum"] += speed_value
        stats["speed_count"] += 1
    timer = stats["lap_timers"].setdefault(vehicle_id, {"lap": lap, "start": timestamp, "best": None})
    if timer["start"] is None:
        timer["start"] = timestamp
    elif lap != timer["lap"]:
        duration = max((timestamp - timer["start"]).total_seconds(), 0.0)
        timer["best"] = duration if timer["best"] is None else min(timer["best"], duration)
        timer["start"] = timestamp
    timer["lap"] = lap
    timer["last_event"] = timestamp
    for alert in payload.get("alerts") or []:
        severity = alert.get("severity", "info")
        signal_type = alert.get("signal", "signal")
        message = alert.get("message", "Telemetry anomaly")

        # Log alert processing at UI level
        debug_log(
            f"[UI ALERT PROCESSING] Vehicle: {vehicle_id} | Lap: {lap} | "
            f"Severity: {severity} | Type: {signal_type} | Message: {message}"
        )

        state["alerts"].add_signal(
            vehicle_id=vehicle_id,
            lap=lap,
            severity=severity,
            signal_type=signal_type,
            message=message,
        )
        stats["total_alerts"] += 1
        key = (signal_type or "Signal").replace("_", " ").title()
        stats["alerts_by_type"][key] += 1

def _build_track_map(state: Dict[str, Any]) -> Optional[go.Figure]:
    """Build real-time track map showing car position and trail."""
    debug_log(f"[BUILD_MAP ENTRY] Positions count: {len(state['positions'])}")

    if not state["positions"]:
        debug_log(f"[BUILD_MAP EXIT] No positions available")
        return None

    selected_vehicle = state.get("selected_vehicle")
    if not selected_vehicle:
        debug_log(f"[BUILD_MAP EXIT] No selected vehicle")
        return None

    vehicle_data = state["positions"].get(selected_vehicle)
    if not vehicle_data:
        debug_log(f"[BUILD_MAP EXIT] Vehicle {selected_vehicle} not in positions. Available: {list(state['positions'].keys())}")
        return None

    lat = vehicle_data.get("latitude_deg", 0.0)
    lon = vehicle_data.get("longitude_deg", 0.0)
    debug_log(f"[BUILD_MAP DATA] Vehicle: {selected_vehicle} | Lat: {lat:.5f} | Lon: {lon:.5f}")

    # Get trail history for this vehicle (last 20 positions)
    # Trail format: List[Tuple[lat, lon, optional_speed]]
    trail = state["trails"].get(selected_vehicle, [(lat, lon, 0.0)])
    if not trail:
        trail = [(lat, lon, 0.0)]

    debug_log(f"[BUILD_MAP TRAIL] {selected_vehicle}: {len(trail)} points")

    figure = _render_track_map_cached(state, selected_vehicle, lat, lon, trail)
    if figure:
        debug_log(f"[BUILD_MAP SUCCESS] Figure created for {selected_vehicle}")
    else:
        debug_log(f"[BUILD_MAP ERROR] render_track_map returned None")
    return figure


def _render_track_map_cached(
    state: Dict[str, Any],
    vehicle_id: str,
    lat: float,
    lon: float,
    trail: List[Tuple[float, float, float]],
) -> Optional[go.Figure]:
    """Render the Plotly map, reusing the last figure when inputs are unchanged."""
    from dashboard.sections.live_data import render_track_map

    trail_points = list(trail) if trail else [(lat, lon, 0.0)]
    last_point = trail_points[-1]
    cache_key = (
        vehicle_id,
        round(lat, 5),
        round(lon, 5),
        len(trail_points),
        round(last_point[0], 5),
        round(last_point[1], 5),
    )

    cache = state.get("_map_cache")
    if cache is None:
        cache = {"key": None, "figure": None}
        state["_map_cache"] = cache
    if cache.get("key") == cache_key and cache.get("figure") is not None:
        debug_log(f"[BUILD_MAP CACHE HIT] {vehicle_id} | key={cache_key}")
        return cache["figure"]

    debug_log(f"[BUILD_MAP CACHE MISS] {vehicle_id} | key={cache_key}")
    figure = render_track_map(lat=lat, lon=lon, trail_points=trail_points, vehicle_id=vehicle_id)
    if figure:
        figure.update_layout(height=520)
        cache["key"] = cache_key
        cache["figure"] = figure
        debug_log(f"[BUILD_MAP CACHE STORE] {vehicle_id} | cached figure ready")
    else:
        cache["key"] = None
        cache["figure"] = None
        debug_log(f"[BUILD_MAP CACHE CLEAR] {vehicle_id} | render_track_map returned None")
    return figure


def _make_gauge(value: float, title: str, maximum: float, suffix: str, color: str) -> go.Figure:
    figure = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=value,
            title={"text": title},
            number={"suffix": f" {suffix}".strip()},
            gauge={"axis": {"range": [0, maximum]}, "bar": {"color": color}},
        )
    )
    figure.update_layout(height=155, margin=dict(l=6, r=6, t=40, b=0))
    return figure

def _normalize(url: str) -> str:
    candidate = (url or DEFAULT_SERVER_URL).strip().rstrip("/")
    if not candidate:
        candidate = DEFAULT_SERVER_URL
    if candidate.endswith("/client"):
        return candidate
    if candidate.endswith("/telemetry"):
        candidate = candidate[: -len("/telemetry")]
    return f"{candidate}{CLIENT_SUFFIX}"

def _parse_timestamp(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


@st.cache_data(show_spinner=False)
def discover_sessions() -> Dict[str, Path]:
    sessions: Dict[str, Path] = {}
    if PROCESSED_ROOT.exists():
        for directory in PROCESSED_ROOT.iterdir():
            candidate = directory / "telemetry_wide_sorted.parquet"
            if candidate.exists():
                sessions[directory.name] = candidate
    return dict(sorted(sessions.items()))


@st.cache_data(show_spinner=False)
def load_vehicle_roster(session_name: str) -> List[str]:
    roster_path = PROCESSED_ROOT / session_name / "lap_summary.csv"
    if not roster_path.exists():
        return []
    try:
        df = pd.read_csv(roster_path)
    except Exception:
        return []
    if "vehicle_id" not in df.columns:
        return []
    return sorted(df["vehicle_id"].dropna().unique().tolist())


def render_terminal_alerts(queue: AlertQueue, max_alerts: int = 10) -> str:
    """Render real-time alerts to terminal with color-coding by severity.

    Args:
        queue: AlertQueue instance to read active alerts from
        max_alerts: Maximum number of alerts to display (default: 10)

    Returns:
        Formatted string with alert table.
        Columns: Lap | Signal | Severity | Message | Time
        Color indicators: 🔴 CRITICAL | 🟠 WARNING | 🟡 INFO

    The output is formatted as a clean ASCII table suitable for terminal display.
    Updates every 0.5 seconds when integrated with auto-rerun.
    Non-blocking implementation suitable for real-time use.
    """
    # Get active alerts from queue (thread-safe operation)
    # Try multiple methods to get alerts for compatibility
    alerts = []
    # First try to access active_alerts directly
    if hasattr(queue, 'active_alerts'):
        _alerts = getattr(queue, 'active_alerts', [])
        if _alerts:
            alerts = list(_alerts)[:max_alerts] if isinstance(_alerts, (list, tuple)) else []
    # Then try get_active_alerts method
    if not alerts and hasattr(queue, 'get_active_alerts'):
        try:
            alerts = queue.get_active_alerts(max_count=max_alerts)
        except:
            pass

    if not alerts:
        return "Lap | Signal       | Severity      | Message            | Time\n--- | ------------ | ------------- | ------------------- | ---\n(No active alerts)"

    # Build header
    header = "Lap | Signal       | Severity      | Message            | Time"
    separator = "--- | ------------ | ------------- | ------------------- | ---"

    # Build rows
    rows = []
    for alert in alerts:
        # Get severity emoji and level
        severity_lower = str(getattr(alert, 'severity', 'info')).lower()
        if 'critical' in severity_lower:
            severity_badge = "🔴 CRITICAL"
        elif 'warning' in severity_lower:
            severity_badge = "🟠 WARNING"
        else:
            severity_badge = "🟡 INFO"

        # Format signal name (convert underscores to title case)
        signal_tag = getattr(alert, 'tag', 'unknown').replace('_', ' ').title() if hasattr(alert, 'tag') else 'Unknown'

        # Format message (truncate to 18 chars, pad with spaces)
        message = str(getattr(alert, 'message', '')).strip()[:18].ljust(18)

        # Format timestamp (YYYY-MM-DD HH:MM:SS)
        ts = getattr(alert, 'created_at', getattr(alert, 'timestamp', datetime.now(timezone.utc)))
        if hasattr(ts, 'strftime'):
            time_str = ts.strftime('%Y-%m-%d %H:%M:%S')
        else:
            time_str = str(ts)[:19]

        # Format lap number (right-aligned, 3 chars)
        lap = str(getattr(alert, 'lap', 1)).rjust(3)

        # Format signal (left-aligned, 12 chars)
        signal_str = signal_tag[:12].ljust(12)

        # Assemble row: "Lap | Signal | Severity | Message | Time"
        row = f"{lap} | {signal_str} | {severity_badge:13} | {message} | {time_str}"
        rows.append(row)

    # Combine all parts
    lines = [header, separator] + rows
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    render({})
