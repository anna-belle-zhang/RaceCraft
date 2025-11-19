"""Real-time prediction orchestrator fed by replay_stream telemetry."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Mapping, Optional

import numpy as np
import pandas as pd

from .data_loader import load_driver_baseline, load_tire_profile
from .live_events import SessionContext
from .predictors import (
    LapSummary,
    QualifyingPredictor,
    RacePacePredictor,
    TireDegradationTracker,
)


def _to_timestamp(value: object) -> Optional[pd.Timestamp]:
    if isinstance(value, pd.Timestamp):
        return value.tz_convert("UTC") if value.tzinfo else value.tz_localize("UTC")
    try:
        ts = pd.to_datetime(value, utc=True, errors="coerce")
    except (TypeError, ValueError):
        return None
    return ts if not pd.isna(ts) else None


def _safe_float(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(result):
        return None
    return result


@dataclass
class LapTelemetryBuffer:
    vehicle_id: str
    lap: int
    timestamps: list[pd.Timestamp] = field(default_factory=list)
    speeds: list[Optional[float]] = field(default_factory=list)
    throttle: list[Optional[float]] = field(default_factory=list)
    extras: list[Mapping[str, object]] = field(default_factory=list)

    def append(self, row: Mapping[str, object]) -> None:
        ts = _to_timestamp(row.get("timestamp"))
        if ts is not None:
            self.timestamps.append(ts)
        self.speeds.append(_safe_float(row.get("speed")))
        throttle_val = _safe_float(row.get("throttle_pct")) or _safe_float(row.get("aps"))
        self.throttle.append(throttle_val)
        self.extras.append(row)

    def to_summary(self) -> LapSummary:
        lap_time = self._lap_time_seconds()
        avg_speed = self._avg(self.speeds)
        max_speed = self._max(self.speeds)
        throttle_avg = self._avg(self.throttle)
        end_timestamp = self.timestamps[-1].isoformat() if self.timestamps else None
        sectors = self._estimate_sectors()
        metadata = {
            "samples": len(self.timestamps),
            "speed_std": self._std(self.speeds),
            "throttle_std": self._std(self.throttle),
        }
        return LapSummary(
            vehicle_id=self.vehicle_id,
            lap=self.lap,
            lap_time_s=lap_time,
            avg_speed=avg_speed,
            max_speed=max_speed,
            throttle_avg=throttle_avg,
            timestamp_end=end_timestamp,
            sector_times=sectors,
            metadata=metadata,
        )

    def _lap_time_seconds(self) -> Optional[float]:
        if len(self.timestamps) < 2:
            return None
        delta = (self.timestamps[-1] - self.timestamps[0]).total_seconds()
        return delta if delta > 0 else None

    def _avg(self, values: list[Optional[float]]) -> Optional[float]:
        valid = [v for v in values if v is not None]
        if not valid:
            return None
        return float(np.mean(valid))

    def _std(self, values: list[Optional[float]]) -> Optional[float]:
        valid = [v for v in values if v is not None]
        if len(valid) < 2:
            return None
        return float(np.std(valid))

    def _max(self, values: list[Optional[float]]) -> Optional[float]:
        valid = [v for v in values if v is not None]
        if not valid:
            return None
        return float(np.max(valid))

    def _estimate_sectors(self) -> list[float]:
        if len(self.timestamps) < 3:
            lap_time = self._lap_time_seconds()
            if lap_time is None:
                return []
            return [round(lap_time * factor, 3) for factor in (0.32, 0.36, 0.32)]
        total = self.timestamps[-1] - self.timestamps[0]
        if total.total_seconds() <= 0:
            return []
        third = len(self.timestamps) // 3
        checkpoints = [
            self.timestamps[third] if len(self.timestamps) > third else self.timestamps[-1],
            self.timestamps[2 * third] if len(self.timestamps) > 2 * third else self.timestamps[-1],
            self.timestamps[-1],
        ]
        sectors = []
        prev = self.timestamps[0]
        for checkpoint in checkpoints:
            sectors.append(max((checkpoint - prev).total_seconds(), 0.0))
            prev = checkpoint
        return [round(value, 3) for value in sectors]


@dataclass
class VehiclePredictionState:
    vehicle_id: str
    session_type: str
    baseline: dict
    tire_profile: dict
    buffer: LapTelemetryBuffer
    qualifying: Optional[QualifyingPredictor] = None
    race_pace: Optional[RacePacePredictor] = None
    tire_tracker: Optional[TireDegradationTracker] = None
    latest_predictions: Dict[str, dict] = field(default_factory=dict)


class PredictionEngine:
    """Consumes telemetry rows and emits qualifying / race predictions."""

    def __init__(self, session: SessionContext) -> None:
        self.session = session
        self.session_type = session.session_type.lower()
        self.track_id = session.track_id
        self._vehicles: Dict[str, VehiclePredictionState] = {}

    # Public API -------------------------------------------------------

    def process_row(self, row: Mapping[str, object]) -> None:
        vehicle_id = str(row.get("vehicle_id", "")).strip()
        if not vehicle_id:
            return
        lap_value = row.get("lap")
        try:
            lap = int(lap_value)
        except (TypeError, ValueError):
            return

        state = self._vehicles.get(vehicle_id)
        if state is None:
            state = self._initialise_vehicle_state(vehicle_id, lap, row)
            self._vehicles[vehicle_id] = state

        if lap != state.buffer.lap:
            summary = state.buffer.to_summary()
            self._on_lap_complete(state, summary)
            state.buffer = LapTelemetryBuffer(vehicle_id=vehicle_id, lap=lap)

        state.buffer.append(row)

    def flush(self) -> None:
        for state in self._vehicles.values():
            summary = state.buffer.to_summary()
            self._on_lap_complete(state, summary)

    def get_latest_predictions(self, vehicle_id: str) -> Dict[str, dict]:
        state = self._vehicles.get(vehicle_id)
        if not state:
            return {}
        return state.latest_predictions

    # Internal helpers -------------------------------------------------

    def _initialise_vehicle_state(
        self, vehicle_id: str, lap: int, row: Mapping[str, object]
    ) -> VehiclePredictionState:
        baseline = load_driver_baseline(vehicle_id, self.track_id)
        compound = str(row.get("tire_compound") or "spec").lower()
        tire_profile = load_tire_profile(compound, self.track_id)
        buffer = LapTelemetryBuffer(vehicle_id=vehicle_id, lap=lap)
        qualifying = QualifyingPredictor(baseline) if self.session_type != "race" else None
        race_pace = RacePacePredictor(tire_profile) if self.session_type == "race" else None
        tire_tracker = TireDegradationTracker(tire_profile) if self.session_type == "race" else None
        return VehiclePredictionState(
            vehicle_id=vehicle_id,
            session_type=self.session_type,
            baseline=baseline,
            tire_profile=tire_profile,
            buffer=buffer,
            qualifying=qualifying,
            race_pace=race_pace,
            tire_tracker=tire_tracker,
        )

    def _on_lap_complete(self, state: VehiclePredictionState, summary: LapSummary) -> None:
        if summary.lap_time_s is None:
            return

        if state.qualifying is not None:
            qualifying_payload = state.qualifying.update(summary)
            if qualifying_payload:
                event = self.session.emit(
                    "qualifying_prediction",
                    qualifying_payload,
                    driver_id=state.vehicle_id,
                    lap=summary.lap,
                    timestamp=summary.timestamp_end,
                )
                state.latest_predictions["qualifying_prediction"] = event

        if state.race_pace is not None and state.tire_tracker is not None:
            race_payload = state.race_pace.update(summary)
            if race_payload:
                event = self.session.emit(
                    "race_pace_prediction",
                    race_payload,
                    driver_id=state.vehicle_id,
                    lap=summary.lap,
                    timestamp=summary.timestamp_end,
                )
                state.latest_predictions["race_pace_prediction"] = event

            tire_payload = state.tire_tracker.update(summary)
            if tire_payload:
                life = state.tire_tracker.remaining_life()
                urgency = self._tire_urgency(summary.lap, life)
                envelope = {
                    "urgency": urgency,
                    "recommended_lap": life.get("pit_window_opens"),
                    "data": tire_payload,
                }
                event = self.session.emit(
                    "tire_degradation_alert",
                    envelope,
                    driver_id=state.vehicle_id,
                    lap=summary.lap,
                    timestamp=summary.timestamp_end,
                )
                state.latest_predictions["tire_degradation_alert"] = event

    def _tire_urgency(self, lap: int, life: dict) -> str:
        open_lap = life.get("pit_window_opens")
        close_lap = life.get("pit_window_closes")
        if open_lap is None or close_lap is None:
            return "low"
        if lap >= close_lap:
            return "critical"
        if lap >= open_lap + 2:
            return "high"
        if lap >= open_lap:
            return "medium"
        return "low"


__all__ = ["PredictionEngine"]
