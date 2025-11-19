"""
Real-time vehicle animation fed by WebSocket telemetry.

This module exposes helper functions for the `realtime_ui` section so
incoming telemetry packets can update vehicle state incrementally and
Plotly renders can refresh without re-reading replay files.
"""

from __future__ import annotations

import json
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Deque, Dict, Iterable, List, Optional, Tuple, Union

import plotly.graph_objects as go
import streamlit as st

TRACK_OUTLINE_DIR = Path(__file__).resolve().parents[3] / "backend" / "data" / "tracks"
MAX_TRAIL_POINTS = 20
DEFAULT_SPEED_MAX = 220.0
SPEED_COLORSCALE = [
    [0.0, "#2563eb"],   # blue
    [0.25, "#22c55e"],  # green
    [0.7, "#f97316"],   # orange
    [1.0, "#dc2626"],   # red
]

BARBER_OUTLINE = {
    "type": "Feature",
    "properties": {"name": "barber_motorsports_park"},
    "geometry": {
        "type": "LineString",
        "coordinates": [
            [-1.4470, 0.5581],
            [-1.4462, 0.5585],
            [-1.4453, 0.5592],
            [-1.4444, 0.5598],
            [-1.4432, 0.5601],
            [-1.4421, 0.5598],
            [-1.4415, 0.5591],
            [-1.4418, 0.5584],
            [-1.4427, 0.5576],
            [-1.4441, 0.5573],
            [-1.4456, 0.5574],
            [-1.4467, 0.5578],
            [-1.4474, 0.5586],
            [-1.4476, 0.5595],
            [-1.4470, 0.5601],
            [-1.4458, 0.5604],
            [-1.4443, 0.5605],
            [-1.4431, 0.5603],
            [-1.4423, 0.5596],
            [-1.4421, 0.5588],
            [-1.4426, 0.5580],
            [-1.4436, 0.5575],
            [-1.4450, 0.5573],
            [-1.4462, 0.5575],
            [-1.4471, 0.5580],
            [-1.4474, 0.5587],
            [-1.4472, 0.5594],
            [-1.4465, 0.5599],
            [-1.4452, 0.5601],
            [-1.4440, 0.5600],
            [-1.4430, 0.5596],
            [-1.4424, 0.5590],
            [-1.4425, 0.5583],
            [-1.4432, 0.5578],
            [-1.4443, 0.5575],
            [-1.4456, 0.5576],
            [-1.4466, 0.5580],
            [-1.4472, 0.5586],
            [-1.4473, 0.5592],
            [-1.4468, 0.5597],
            [-1.4457, 0.5600],
        ],
    },
}


Numeric = Optional[Union[float, int]]


@dataclass
class TrailPoint:
    """Lightweight record for a trail point."""

    lat: float
    lon: float
    speed_kmh: float
    timestamp: datetime
    lap: int


@dataclass
class VehicleTracker:
    """Tracks the state and trail for a single vehicle."""

    vehicle_id: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    speed_kmh: float = 0.0
    lap: int = 0
    status: str = "unknown"
    last_updated: datetime = field(default_factory=datetime.utcnow)
    trail: Deque[TrailPoint] = field(default_factory=lambda: deque(maxlen=MAX_TRAIL_POINTS))

    def update(
        self,
        lat: Optional[float],
        lon: Optional[float],
        speed: float,
        lap: int,
        *,
        timestamp: Optional[datetime] = None,
        status: Optional[str] = None,
    ) -> None:
        """Update position and maintain the rolling trail buffer."""
        self.lat = lat if lat is not None else self.lat
        self.lon = lon if lon is not None else self.lon
        self.speed_kmh = float(speed or 0.0)
        self.lap = int(lap or 0)
        self.last_updated = timestamp or datetime.utcnow()
        self.status = status or _status_from_speed(self.speed_kmh)

        if lat is not None and lon is not None:
            self.trail.append(
                TrailPoint(
                    lat=lat,
                    lon=lon,
                    speed_kmh=self.speed_kmh,
                    timestamp=self.last_updated,
                    lap=self.lap,
                )
            )

    def get_trail(self) -> List[TrailPoint]:
        """Return the current trail points (oldest → newest)."""
        return list(self.trail)


def _ensure_session_state() -> None:
    if "vehicles" not in st.session_state:
        st.session_state.vehicles: Dict[str, VehicleTracker] = {}
    if "track_outline" not in st.session_state:
        st.session_state.track_outline = None


def get_vehicle_tracker(vehicle_id: str) -> VehicleTracker:
    """Fetch or create a tracker for the given vehicle."""
    _ensure_session_state()
    vehicles: Dict[str, VehicleTracker] = st.session_state.vehicles
    if vehicle_id not in vehicles:
        vehicles[vehicle_id] = VehicleTracker(vehicle_id)
    return vehicles[vehicle_id]


def update_vehicle_position(
    vehicle_id: str,
    lat: Numeric,
    lon: Numeric,
    speed: Numeric,
    lap: Numeric,
    *,
    timestamp: Optional[Union[str, datetime]] = None,
    status: Optional[str] = None,
) -> None:
    """
    Update a vehicle entry in session state.

    Parameters
    ----------
    vehicle_id : str
        Telemetry identifier (e.g., "GR86-001-A").
    lat, lon : float
        Latest GPS coordinate (degrees).
    speed : float
        Current speed in km/h.
    lap : int
        Lap counter for the telemetry stream.
    timestamp : str or datetime, optional
        Packet timestamp to retain ordering.
    status : str, optional
        Optional override for vehicle status badge.
    """
    tracker = get_vehicle_tracker(vehicle_id)
    tracker.update(
        lat=_coerce_float(lat),
        lon=_coerce_float(lon),
        speed=_coerce_float(speed, default=0.0) or 0.0,
        lap=int(lap or 0),
        timestamp=_parse_timestamp(timestamp),
        status=status,
    )


def render_animated_map(
    track_outline: Optional[Dict] = None,
    selected_vehicle: Optional[str] = None,
) -> Optional[go.Figure]:
    """
    Render the animated Plotly map using current session-state vehicles.

    Parameters
    ----------
    track_outline : dict, optional
        GeoJSON-like dictionary with `coordinates` for the circuit.
    selected_vehicle : str, optional
        Vehicle to focus on; defaults to showing every vehicle.
    """
    _ensure_session_state()

    if track_outline is not None:
        st.session_state.track_outline = track_outline

    outline = track_outline or st.session_state.track_outline
    vehicles: Dict[str, VehicleTracker] = st.session_state.vehicles

    if not vehicles:
        st.info("Waiting for telemetry packets… connect to the live feed to populate the map.")
        return None

    vehicle_ids = list(vehicles.keys())
    if selected_vehicle:
        if selected_vehicle in vehicles:
            vehicle_ids = [selected_vehicle]
        else:
            st.warning(f"Vehicle {selected_vehicle} has not reported yet; showing all cars.")

    figure = go.Figure()
    outline_coords = _extract_outline_coordinates(outline)
    if outline_coords:
        lons, lats = outline_coords
        figure.add_trace(
            go.Scatter(
                x=lons,
                y=lats,
                mode="lines",
                name="Track outline",
                line=dict(color="#cbd5f5", width=2),
                hoverinfo="skip",
                showlegend=False,
                opacity=0.7,
            )
        )

    for vehicle_id in vehicle_ids:
        tracker = vehicles.get(vehicle_id)
        if not tracker or tracker.lat is None or tracker.lon is None:
            continue

        is_focus = selected_vehicle is None or tracker.vehicle_id == selected_vehicle
        trail = tracker.get_trail()
        if len(trail) >= 2:
            trail_lons = [point.lon for point in trail]
            trail_lats = [point.lat for point in trail]
            trail_speeds = [point.speed_kmh for point in trail]

            figure.add_trace(
                go.Scatter(
                    x=trail_lons,
                    y=trail_lats,
                    mode="lines",
                    name=f"{vehicle_id} trail",
                    line=dict(color="rgba(148, 163, 184, 0.25)", width=3 if is_focus else 1.5),
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
            figure.add_trace(
                go.Scatter(
                    x=trail_lons,
                    y=trail_lats,
                    mode="markers",
                    name=f"{vehicle_id} trail points",
                    marker=dict(
                        size=8 if is_focus else 5,
                        color=trail_speeds,
                        colorscale=SPEED_COLORSCALE,
                        cmin=0,
                        cmax=DEFAULT_SPEED_MAX,
                        showscale=False,
                        opacity=0.95 if is_focus else 0.6,
                    ),
                    hovertemplate=(
                        f"<b>{vehicle_id}</b><br>"
                        "Lap %{customdata[0]}<br>"
                        "Speed %{marker.color:.1f} km/h<extra></extra>"
                    ),
                    customdata=[[point.lap] for point in trail],
                    showlegend=False,
                )
            )

        figure.add_trace(
            go.Scatter(
                x=[tracker.lon],
                y=[tracker.lat],
                mode="markers+text",
                name=vehicle_id,
                marker=dict(
                    size=22 if is_focus else 14,
                    color=_speed_to_color(tracker.speed_kmh),
                    line=dict(width=2, color="#ffffff"),
                    opacity=1.0,
                ),
                text=[f"{vehicle_id} · {tracker.speed_kmh:.0f} km/h · Lap {tracker.lap}"],
                textposition="top center",
                textfont=dict(size=12 if is_focus else 10, color="#1f2933"),
                hovertemplate=(
                    f"<b>{vehicle_id}</b><br>"
                    f"Lap {tracker.lap}<br>"
                    f"Speed {tracker.speed_kmh:.1f} km/h<br>"
                    f"Status: {tracker.status}<br>"
                    f"Updated: {tracker.last_updated:%H:%M:%S}<extra></extra>"
                ),
            )
        )

    bounds = get_track_bounds(outline) if outline else _bounds_from_positions(vehicles, vehicle_ids)
    if bounds:
        min_lat, max_lat, min_lon, max_lon = bounds
        lat_pad = max((max_lat - min_lat) * 0.08, 0.0005)
        lon_pad = max((max_lon - min_lon) * 0.08, 0.0005)
        figure.update_xaxes(
            title_text="Longitude",
            range=[min_lon - lon_pad, max_lon + lon_pad],
            showgrid=False,
        )
        figure.update_yaxes(
            title_text="Latitude",
            range=[min_lat - lat_pad, max_lat + lat_pad],
            scaleanchor="x",
            scaleratio=1,
            showgrid=False,
        )

    figure.update_layout(
        title="📍 Real-Time Track Positions",
        height=600,
        margin=dict(l=20, r=20, t=80, b=20),
        paper_bgcolor="white",
        plot_bgcolor="rgba(248,249,251,0.9)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )

    st.plotly_chart(figure, use_container_width=True)
    return figure


def load_track_outline(race_name: str) -> Optional[Dict]:
    """
    Load a GeoJSON outline for the race if available.

    Fallbacks to a Barber outline when a file is not provided, otherwise
    returns None so the map can still render with auto-bounds.
    """
    candidate = TRACK_OUTLINE_DIR / f"{race_name}.geojson"
    if candidate.exists():
        try:
            with open(candidate, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except (json.JSONDecodeError, OSError):
            pass

    if "barber" in race_name.lower():
        return deepcopy(BARBER_OUTLINE)

    return None


def get_track_bounds(track_geojson: Optional[Dict]) -> Optional[Tuple[float, float, float, float]]:
    """Compute bounding box (min_lat, max_lat, min_lon, max_lon) for the outline."""
    coords = _extract_outline_coordinates(track_geojson)
    if not coords:
        return None

    lons, lats = coords
    if not lats or not lons:
        return None

    return (min(lats), max(lats), min(lons), max(lons))


def render(_metrics: Optional[Dict[str, object]] = None) -> None:
    """
    Simple entry point so this module can still be opened directly via the streamlit menu.
    """
    st.title("Live Replay · Real-Time Feed")
    st.caption("This view relies on the WebSocket worker in `realtime_ui.py` to push telemetry updates.")
    render_animated_map()


def _coerce_float(value: Numeric, *, default: Optional[float] = None) -> Optional[float]:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_timestamp(raw: Optional[Union[str, datetime]]) -> Optional[datetime]:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def _extract_outline_coordinates(track_geojson: Optional[Dict]) -> Optional[Tuple[List[float], List[float]]]:
    if not track_geojson:
        return None

    coords = track_geojson.get("coordinates")
    if not coords and "geometry" in track_geojson:
        coords = track_geojson["geometry"].get("coordinates")

    if not coords:
        return None

    if coords and isinstance(coords[0][0], (float, int)):
        lon_lat = coords
    else:
        lon_lat = coords[0]

    lons = [pt[0] for pt in lon_lat]
    lats = [pt[1] for pt in lon_lat]
    return (lons, lats)


def _bounds_from_positions(
    vehicles: Dict[str, VehicleTracker],
    vehicle_ids: Iterable[str],
) -> Optional[Tuple[float, float, float, float]]:
    lat_values: List[float] = []
    lon_values: List[float] = []

    for vid in vehicle_ids:
        tracker = vehicles.get(vid)
        if not tracker:
            continue
        if tracker.lat is not None and tracker.lon is not None:
            lat_values.append(tracker.lat)
            lon_values.append(tracker.lon)
        for point in tracker.get_trail():
            lat_values.append(point.lat)
            lon_values.append(point.lon)

    if not lat_values or not lon_values:
        return None

    return (min(lat_values), max(lat_values), min(lon_values), max(lon_values))


def _speed_to_color(speed: float) -> str:
    if speed < 50:
        return "#2563eb"
    if speed < 150:
        return "#22c55e"
    if speed <= 200:
        return "#f97316"
    return "#dc2626"


def _status_from_speed(speed: float) -> str:
    if speed < 1:
        return "stopped"
    if speed < 50:
        return "slow"
    if speed < 150:
        return "cruising"
    if speed < 200:
        return "flat-out"
    return "attacking"


if __name__ == "__main__":
    render({})
