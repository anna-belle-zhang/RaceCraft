from __future__ import annotations

import math
from typing import Dict, Optional

from .models import LapSummary


class TireDegradationTracker:
    """Track estimated tire wear and recommend pit windows."""

    def __init__(self, tire_profile: Dict[str, float]) -> None:
        self.tire_profile = tire_profile or {}
        self.wear_index: float = 0.0
        self.lap_count: int = 0
        self._latest_status: Optional[dict] = None

    def update(self, lap: LapSummary) -> Optional[dict]:
        lap_time = lap.lap_time_s
        if lap_time is None or not math.isfinite(lap_time):
            return None

        base = self.tire_profile.get("base_lap_time", lap_time)
        wear_per_lap = self.tire_profile.get("wear_seconds_per_lap", 0.08)
        self.wear_index += max(0.0, lap_time - base)
        self.lap_count += 1
        remaining_laps = max(
            0,
            int(self.tire_profile.get("cliff_lap", 18) - self.lap_count),
        )
        status = {
            "wear_rate": round(self.wear_index / max(self.lap_count, 1), 3),
            "remaining_laps": remaining_laps,
            "pit_window_opens": max(1, int(self.tire_profile.get("cliff_lap", 18) - 6)),
            "pit_window_closes": int(self.tire_profile.get("cliff_lap", 18) + 2),
            "compound": self.tire_profile.get("compound"),
        }
        self._latest_status = status
        return status

    def remaining_life(self) -> dict:
        if self._latest_status is None:
            return {
                "remaining_laps": None,
                "pit_window_opens": 0,
                "pit_window_closes": 0,
            }
        return self._latest_status

    def latest_event(self) -> Optional[dict]:
        return self._latest_status


__all__ = ["TireDegradationTracker"]
