from __future__ import annotations

import math
from typing import Dict, List, Optional

from .models import LapSummary


class RacePacePredictor:
    """Track mid-race pace and estimate pit window recommendations."""

    def __init__(self, tire_profile: Dict[str, float]) -> None:
        self.tire_profile = tire_profile or {}
        self.pace_history: List[dict] = []
        self._latest_event: Optional[dict] = None
        self._rolling_avg: List[float] = []

    def update(self, lap: LapSummary) -> Optional[dict]:
        lap_time = lap.lap_time_s
        if lap_time is None or not math.isfinite(lap_time):
            return None

        entry = {"lap": lap.lap, "time": lap_time, "tire_age": len(self.pace_history)}
        self.pace_history.append(entry)
        self._rolling_avg.append(lap_time)
        if len(self._rolling_avg) > 5:
            self._rolling_avg.pop(0)

        pace_curve = self.get_pace_curve()
        pit_window = self.get_optimal_pit_window()
        position_estimate = self.estimate_position()

        event = {
            "tire_compound": self.tire_profile.get("compound"),
            "tire_age_laps": entry["tire_age"],
            "fuel_level_liters": self._estimate_fuel(len(self.pace_history)),
            "pace_evolution": pace_curve,
            "pit_window": pit_window,
            "position_estimate": position_estimate,
        }
        self._latest_event = event
        return event

    def get_pace_curve(self) -> List[dict]:
        return [
            {
                "lap": item["lap"],
                "time": self._format_seconds(item["time"]),
                "tire_age": item["tire_age"],
            }
            for item in self.pace_history[-20:]
        ]

    def get_optimal_pit_window(self) -> dict:
        wear = float(self.tire_profile.get("wear_seconds_per_lap", 0.08))
        cliff = int(self.tire_profile.get("cliff_lap", 18))
        tire_age = len(self.pace_history)
        window_opens = max(1, cliff - 6)
        window_closes = cliff + 2
        optimal = min(max(window_opens, tire_age + 2), window_closes)
        return {
            "opens": window_opens,
            "closes": window_closes,
            "optimal": optimal,
            "expected_pit_time": 18,
            "wear_cost_per_lap": round(wear, 3),
        }

    def estimate_position(self) -> dict:
        if not self.pace_history:
            return {}
        current = self.pace_history[-1]["time"]
        best = min(item["time"] for item in self.pace_history)
        avg = sum(item["time"] for item in self.pace_history) / len(self.pace_history)
        delta_best = current - best
        trend = "improving" if self._is_improving() else "fading"
        estimated_start = max(1, 8 - len(self.pace_history) // 4)
        finish_projection = max(1, estimated_start + int(delta_best // 0.3))
        return {
            "start": estimated_start,
            "lap_current": self.pace_history[-1]["lap"],
            "finish": finish_projection,
            "trend": trend,
            "current_delta_vs_best": round(delta_best, 3),
            "average_pace": self._format_seconds(avg),
        }

    def latest_event(self) -> Optional[dict]:
        return self._latest_event

    # Internal helpers -------------------------------------------------

    def _is_improving(self) -> bool:
        if len(self._rolling_avg) < 4:
            return True
        first_half = sum(self._rolling_avg[:2]) / 2
        second_half = sum(self._rolling_avg[-2:]) / 2
        return second_half <= first_half

    def _estimate_fuel(self, laps_completed: int) -> float:
        starting_fuel = 55.0
        burn_per_lap = 1.6
        remaining = max(starting_fuel - laps_completed * burn_per_lap, 18.0)
        return round(remaining, 1)

    def _format_seconds(self, value: float) -> str:
        minutes, seconds = divmod(value, 60)
        return f"{int(minutes)}:{seconds:05.2f}"


__all__ = ["RacePacePredictor"]
