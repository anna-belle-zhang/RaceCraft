"""
Replay animation utilities for live telemetry visualization.

Provides infrastructure for smooth vehicle animation, trail tracking,
and real-time alert management during live replay.
"""

from __future__ import annotations

from collections import deque, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional, Deque
from datetime import datetime, timedelta
import math
import time
import logging

# Configure logging for RaceTrack
logger = logging.getLogger("racetrack")
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter('[%(levelname)s] %(asctime)s | %(name)s | %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)


@dataclass
class GpsPoint:
    """A single GPS coordinate with timestamp."""
    latitude: float
    longitude: float
    timestamp: datetime
    speed: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0


class GpsBuffer:
    """
    Ring buffer for storing the last N GPS points per vehicle.

    Used to display vehicle trails (last 20 points by default).
    """

    def __init__(self, max_points: int = 20):
        self.max_points = max_points
        self.buffers: Dict[str, Deque[GpsPoint]] = defaultdict(lambda: deque(maxlen=max_points))

    def add_point(self, vehicle_id: str, point: GpsPoint) -> None:
        """Add a GPS point for a vehicle."""
        self.buffers[vehicle_id].append(point)

    def get_trail(self, vehicle_id: str) -> List[GpsPoint]:
        """Get all buffered points for a vehicle (oldest to newest)."""
        if vehicle_id not in self.buffers:
            return []
        return list(self.buffers[vehicle_id])

    def get_trail_coords(self, vehicle_id: str) -> Tuple[List[float], List[float]]:
        """Get trail as (latitudes, longitudes) tuples for plotting."""
        trail = self.get_trail(vehicle_id)
        if not trail:
            return ([], [])

        lats = [p.latitude for p in trail]
        lons = [p.longitude for p in trail]
        return (lats, lons)

    def clear(self, vehicle_id: str = None) -> None:
        """Clear buffer for a vehicle, or all vehicles if vehicle_id is None."""
        if vehicle_id is None:
            self.buffers.clear()
        elif vehicle_id in self.buffers:
            self.buffers[vehicle_id].clear()

    def get_all_vehicles(self) -> List[str]:
        """Get list of all tracked vehicles."""
        return list(self.buffers.keys())


@dataclass
class AlertEvent:
    """A single alert event (real-time signal or lap completion)."""
    vehicle_id: str
    lap: int
    alert_type: str  # 'signal' or 'highlight'
    severity: str  # 'error', 'warning', 'info', 'success'
    message: str
    timestamp: datetime
    tag: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: Optional[float] = None  # Seconds since epoch for reliable expiration

    def is_expired(self) -> bool:
        """Check if alert has expired (for display timeout).

        Uses absolute time (time.time()) instead of naive datetime to avoid
        timezone and clock adjustment issues.
        """
        if self.expires_at is None:
            return False
        return time.time() > self.expires_at


class AlertQueue:
    """
    Queue for managing real-time alerts and lap summaries.

    Separates real-time signals (throttle spike mid-lap) from
    lap summaries (when lap completes).
    """

    def __init__(self, display_duration_seconds: int = 8):
        self.display_duration = timedelta(seconds=display_duration_seconds)
        self.active_alerts: List[AlertEvent] = []
        self.lap_summaries: Dict[Tuple[str, int], AlertEvent] = {}  # (vehicle_id, lap) -> summary

    def add_signal(self, vehicle_id: str, lap: int, severity: str, signal_type: str, message: str) -> None:
        """Add a real-time signal alert (will auto-expire).

        Uses absolute time (time.time()) for reliable expiration checking
        across rerender cycles.
        """
        # Lap 4 signals appear late (when lap 5 starts), so give them longer display time
        duration_seconds = self.display_duration.total_seconds() * (2 if lap == 4 else 1)
        tag = (signal_type or "").strip() or "signal"
        alert = AlertEvent(
            vehicle_id=vehicle_id,
            lap=lap,
            alert_type='signal',
            severity=severity,
            message=message,
            timestamp=datetime.now(),
            tag=tag,
            expires_at=time.time() + duration_seconds  # Absolute time for reliable expiration
        )
        self.active_alerts.append(alert)

        # Log alert creation with key details
        duration_multiplier = "2x (lap 4)" if lap == 4 else "1x"
        logger.info(
            f"[ALERT CREATED] Vehicle: {vehicle_id} | Lap: {lap} | "
            f"Severity: {severity} | Type: {signal_type} | "
            f"Duration: {duration_seconds}s ({duration_multiplier}) | "
            f"Message: {message}"
        )

    def add_lap_summary(self, vehicle_id: str, lap: int, summary_data: Dict) -> None:
        """
        Add a lap completion summary (stays on screen longer).

        summary_data should contain: lap_duration, score, category, issues
        Uses absolute time (time.time()) for reliable expiration checking.
        """
        message = (
            f"Lap {lap} Complete\n"
            f"Duration: {summary_data.get('lap_duration', 'N/A')}s | "
            f"Score: {summary_data.get('score', 'N/A')}/100\n"
            f"Issues: {', '.join(summary_data.get('issues', []))}"
        )

        severity = self._severity_from_score(summary_data.get('score', 50))
        duration_seconds = self.display_duration.total_seconds() * 2

        alert = AlertEvent(
            vehicle_id=vehicle_id,
            lap=lap,
            alert_type='highlight',
            severity=severity,
            message=message,
            timestamp=datetime.now(),
            tag=str(summary_data.get('category', 'lap_summary') or 'lap_summary'),
            expires_at=time.time() + duration_seconds  # Absolute time, 2x duration
        )

        self.lap_summaries[(vehicle_id, lap)] = alert
        self.active_alerts.append(alert)

        # Log lap summary with key details
        logger.info(
            f"[LAP SUMMARY] Vehicle: {vehicle_id} | Lap: {lap} | "
            f"Severity: {severity} | Score: {summary_data.get('score', 'N/A')} | "
            f"Duration: {duration_seconds}s (2x) | Category: {summary_data.get('category', 'lap_summary')} | "
            f"Issues: {', '.join(summary_data.get('issues', []))}"
        )

    def get_active_alerts(self, max_count: int = 5) -> List[AlertEvent]:
        """Get currently active (non-expired) alerts, newest first."""
        # Remove expired alerts
        expired_alerts = [a for a in self.active_alerts if a.is_expired()]
        for alert in expired_alerts:
            logger.info(
                f"[ALERT EXPIRED] Vehicle: {alert.vehicle_id} | Lap: {alert.lap} | "
                f"Type: {alert.tag} | Duration shown: ~{self.display_duration.total_seconds()}s"
            )
        self.active_alerts = [a for a in self.active_alerts if not a.is_expired()]

        # Return most recent, limited to max_count
        return sorted(self.active_alerts, key=lambda a: a.created_at, reverse=True)[:max_count]

    def clear_vehicle_alerts(self, vehicle_id: str) -> None:
        """Clear all alerts for a vehicle."""
        self.active_alerts = [a for a in self.active_alerts if a.vehicle_id != vehicle_id]
        self.lap_summaries = {k: v for k, v in self.lap_summaries.items() if k[0] != vehicle_id}

    def clear_all(self) -> None:
        """Clear all alerts."""
        self.active_alerts.clear()
        self.lap_summaries.clear()

    @staticmethod
    def _severity_from_score(score: float | str | None) -> str:
        """Determine severity based on lap score."""
        try:
            numeric_score = float(score)
        except (TypeError, ValueError):
            numeric_score = 50.0

        if math.isnan(numeric_score):
            numeric_score = 50.0

        if numeric_score >= 75:
            return 'success'
        elif numeric_score >= 60:
            return 'info'
        elif numeric_score >= 40:
            return 'warning'
        else:
            return 'error'


@dataclass
class VehicleState:
    """Current state of a vehicle."""
    vehicle_id: str
    lap: int = 0
    speed: float = 0.0
    throttle_pct: float = 0.0
    brake_pct: float = 0.0
    latitude: float = 0.0
    longitude: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    last_alert_lap: int = 0  # Track which lap we last showed a summary for


class VehicleTracker:
    """
    Tracks current state for all vehicles in the replay.
    """

    def __init__(self):
        self.vehicles: Dict[str, VehicleState] = {}

    def update(
        self,
        vehicle_id: str,
        lap: int,
        speed: float,
        throttle_pct: float,
        brake_pct: float,
        latitude: float,
        longitude: float,
        timestamp: datetime = None
    ) -> None:
        """Update vehicle state from live telemetry."""
        if vehicle_id not in self.vehicles:
            self.vehicles[vehicle_id] = VehicleState(vehicle_id=vehicle_id)

        v = self.vehicles[vehicle_id]
        v.lap = lap
        v.speed = speed
        v.throttle_pct = throttle_pct
        v.brake_pct = brake_pct
        v.latitude = latitude
        v.longitude = longitude
        v.timestamp = timestamp or datetime.now()

    def get_state(self, vehicle_id: str) -> Optional[VehicleState]:
        """Get current state for a vehicle."""
        return self.vehicles.get(vehicle_id)

    def get_all_states(self) -> List[VehicleState]:
        """Get all vehicle states."""
        return list(self.vehicles.values())

    def mark_lap_summary_shown(self, vehicle_id: str, lap: int) -> None:
        """Mark that we've shown the lap summary alert."""
        if vehicle_id in self.vehicles:
            self.vehicles[vehicle_id].last_alert_lap = lap

    def has_shown_lap_summary(self, vehicle_id: str, lap: int) -> bool:
        """Check if we've already shown summary for this lap."""
        if vehicle_id not in self.vehicles:
            return False
        return self.vehicles[vehicle_id].last_alert_lap >= lap


class CoordinateNormalizer:
    """
    Normalizes GPS coordinates to a consistent plot space.

    Barber Motorsports Park bounds (approximate real-world degrees):
    - Latitude: 33.5305 to 33.5365
    - Longitude: -86.6275 to -86.6180
    """

    # Hardcoded fallback bounds for Barber Motorsports Park (degrees)
    LAT_MIN = 33.5305
    LAT_MAX = 33.5365
    LON_MIN = -86.6275
    LON_MAX = -86.6180

    # Output range (0-100 for cleaner plots)
    OUT_MIN = 0
    OUT_MAX = 100
    EPSILON = 1e-9

    _lat_min = LAT_MIN
    _lat_max = LAT_MAX
    _lon_min = LON_MIN
    _lon_max = LON_MAX

    @classmethod
    def normalize(cls, latitude: float, longitude: float) -> Tuple[float, float]:
        """
        Normalize GPS coordinates to (0-100) scale.

        Returns: (x, y) where x is normalized longitude, y is normalized latitude
        """
        try:
            lat_value = float(latitude)
            lon_value = float(longitude)
        except (TypeError, ValueError):
            logger.debug(f"[NORMALIZER] Invalid coordinate input lat={latitude} lon={longitude}")
            return (cls.OUT_MIN, cls.OUT_MIN)

        cls._update_bounds(lat_value, lon_value)

        lat_range = max(cls._lat_max - cls._lat_min, cls.EPSILON)
        lon_range = max(cls._lon_max - cls._lon_min, cls.EPSILON)
        if lat_range == cls.EPSILON or lon_range == cls.EPSILON:
            logger.debug(
                "[NORMALIZER WARNING] Degenerate bounds detected "
                f"(lat_range={lat_range:.3e}, lon_range={lon_range:.3e})"
            )

        # Normalize latitude (y-axis)
        y = cls.OUT_MIN + (lat_value - cls._lat_min) / lat_range * (cls.OUT_MAX - cls.OUT_MIN)

        # Normalize longitude (x-axis, note longitude increases eastward so -1.45 → 0 and -1.43 → 100)
        x = cls.OUT_MIN + (lon_value - cls._lon_min) / lon_range * (cls.OUT_MAX - cls.OUT_MIN)

        return (x, y)

    @classmethod
    def normalize_trail(cls, trail: List[GpsPoint]) -> Tuple[List[float], List[float]]:
        """Normalize a trail of GPS points."""
        if not trail:
            return ([], [])

        xs, ys = [], []
        for point in trail:
            x, y = cls.normalize(point.latitude, point.longitude)
            xs.append(x)
            ys.append(y)

        return (xs, ys)

    @classmethod
    def reset_bounds(cls) -> None:
        """Reset dynamic bounds back to the defaults."""
        cls._lat_min = cls.LAT_MIN
        cls._lat_max = cls.LAT_MAX
        cls._lon_min = cls.LON_MIN
        cls._lon_max = cls.LON_MAX
        logger.debug(
            "[NORMALIZER RESET] "
            f"lat=({cls._lat_min:.6f},{cls._lat_max:.6f}) | lon=({cls._lon_min:.6f},{cls._lon_max:.6f})"
        )

    @classmethod
    def _update_bounds(cls, latitude: float, longitude: float) -> None:
        """Expand cached bounds when telemetry exceeds the default window."""
        updated = False
        if latitude < cls._lat_min:
            cls._lat_min = latitude
            updated = True
        if latitude > cls._lat_max:
            cls._lat_max = latitude
            updated = True
        if longitude < cls._lon_min:
            cls._lon_min = longitude
            updated = True
        if longitude > cls._lon_max:
            cls._lon_max = longitude
            updated = True

        if updated:
            logger.debug(
                "[NORMALIZER BOUNDS] "
                f"lat=({cls._lat_min:.6f},{cls._lat_max:.6f}) | lon=({cls._lon_min:.6f},{cls._lon_max:.6f})"
            )


def get_vehicle_color(vehicle_id: str) -> str:
    """
    Assign a consistent color to a vehicle based on its ID.

    Returns hex color code.
    """
    color_map = {
        '000': '#FF6B6B',  # Red
        '001': '#4ECDC4',  # Teal
        '002': '#45B7D1',  # Blue
        '003': '#FFA07A',  # Light Salmon
        '004': '#98D8C8',  # Mint
        '005': '#F7DC6F',  # Gold
        '006': '#BB8FCE',  # Purple
        '007': '#85C1E2',  # Light Blue
        '078': '#F8B88B',  # Peach
    }

    # Extract last 3 chars from vehicle_id (e.g., "GR86-006-7" → "007")
    suffix = vehicle_id[-3:].lstrip('-')

    return color_map.get(suffix, '#95A5A6')  # Gray default
