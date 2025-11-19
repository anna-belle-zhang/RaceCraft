from __future__ import annotations

import math
from statistics import mean
from typing import Dict, List, Optional

from .models import LapSummary


class QualifyingPredictor:
    """Estimate qualifying performance using simple historical baselines."""

    def __init__(self, baseline: Dict[str, Optional[float]]) -> None:
        self.baseline = baseline or {}
        self.lap_history: List[float] = []
        self.sector_history: List[List[float]] = []
        self._latest_event: Optional[dict] = None

    # Public API -------------------------------------------------------

    def update(self, lap: LapSummary) -> Optional[dict]:
        lap_time = lap.lap_time_s
        if lap_time is None or not math.isfinite(lap_time):
            return None

        self.lap_history.append(lap_time)
        sectors = lap.sector_times or self._estimate_sectors(lap_time)
        if sectors:
            self.sector_history.append(sectors)

        best_time = min(self.lap_history)
        projected_best = self._projected_best(best_time)
        delta_vs_best = lap_time - best_time
        baseline_best = self.baseline.get("best_time")
        grid_position = self._estimate_grid_position(best_time, baseline_best)
        confidence = self._confidence(best_time, baseline_best, len(self.lap_history))

        event = {
            "current_lap_time": self._format_seconds(lap_time),
            "projected_best_possible": self._format_seconds(projected_best),
            "delta_vs_best_in_session": self._format_delta(delta_vs_best),
            "grid_position_estimate": grid_position,
            "confidence_percent": confidence,
            "sectors": self._build_sector_payload(sectors),
            "interpretation": self._interpretation(best_time, baseline_best, lap),
        }
        self._latest_event = event
        return event

    def estimate_grid_position(self) -> Optional[int]:
        if not self._latest_event:
            return None
        return self._latest_event.get("grid_position_estimate")

    def confidence(self) -> Optional[int]:
        if not self._latest_event:
            return None
        return self._latest_event.get("confidence_percent")

    def best_possible_time(self) -> Optional[str]:
        if not self._latest_event:
            return None
        return self._latest_event.get("projected_best_possible")

    def latest_event(self) -> Optional[dict]:
        return self._latest_event

    # Internals --------------------------------------------------------

    def _projected_best(self, best_time: float) -> float:
        improvement = max(0.04, min(0.3, best_time * 0.004))
        baseline_best = self.baseline.get("best_time")
        if baseline_best is not None:
            improvement = min(improvement, max(best_time - baseline_best, 0.12))
        return max(best_time - improvement, 0.0)

    def _estimate_grid_position(self, best_time: float, baseline_best: Optional[float]) -> int:
        if baseline_best is None:
            base = 8 - min(len(self.lap_history), 5)
        else:
            delta = best_time - baseline_best
            if delta <= -0.5:
                base = 1
            elif delta <= -0.25:
                base = 2
            elif delta <= -0.1:
                base = 3
            elif delta <= 0.0:
                base = 4
            elif delta <= 0.15:
                base = 5
            else:
                base = 6 + int(max(delta - 0.15, 0.0) // 0.1)
        percentile = self.baseline.get("percentile_95")
        if percentile and best_time <= percentile:
            base = max(1, base - 1)
        return max(1, min(base, 16))

    def _confidence(
        self, best_time: float, baseline_best: Optional[float], sample_count: int
    ) -> int:
        base = 55
        if baseline_best is not None:
            delta = abs(best_time - baseline_best)
            if delta < 0.1:
                base = 78
            elif delta < 0.25:
                base = 68
            else:
                base = 58
        adjustment = min(sample_count * 5, 20)
        return max(35, min(base + adjustment, 95))

    def _build_sector_payload(self, sectors: List[float]) -> List[dict]:
        prev_means = self._sector_mean()
        payload = []
        for idx, value in enumerate(sectors, start=1):
            avg = prev_means[idx - 1] if prev_means else None
            payload.append(
                {
                    "number": idx,
                    "current": self._format_seconds(value),
                    "avg": None if avg is None else self._format_seconds(avg),
                    "delta": None if avg is None else self._format_delta(value - avg),
                }
            )
        return payload

    def _interpretation(
        self, best_time: float, baseline_best: Optional[float], lap: LapSummary
    ) -> str:
        if baseline_best is None:
            baseline_msg = "Building baseline pace for this driver."
        else:
            delta = best_time - baseline_best
            if delta < -0.2:
                baseline_msg = "Ahead of historical best; consolidate gains."
            elif delta <= 0.15:
                baseline_msg = "Matching historical pace; seek incremental improvements."
            else:
                baseline_msg = "Off historic pace; focus on exit speeds and braking points."
        avg_speed_msg = ""
        if lap.avg_speed is not None and lap.avg_speed > 0:
            avg_speed_msg = f"Avg speed {lap.avg_speed:.1f} km/h."
        return " ".join(filter(None, [baseline_msg, avg_speed_msg])).strip()

    def _sector_mean(self) -> List[Optional[float]]:
        if not self.sector_history:
            return []
        columns = len(self.sector_history[-1])
        means: List[Optional[float]] = []
        for idx in range(columns):
            values = [history[idx] for history in self.sector_history if len(history) > idx]
            means.append(mean(values) if values else None)
        return means

    def _estimate_sectors(self, lap_time: float) -> List[float]:
        # Split lap into pseudo sectors (S1/S2/S3) proportional to typical ratios.
        splits = [lap_time * 0.32, lap_time * 0.36, lap_time * 0.32]
        correction = lap_time - sum(splits)
        splits[-1] += correction
        return [round(value, 3) for value in splits]

    def _format_seconds(self, value: Optional[float]) -> Optional[str]:
        if value is None or not math.isfinite(value):
            return None
        minutes, seconds = divmod(value, 60)
        return f"{int(minutes)}:{seconds:05.2f}"

    def _format_delta(self, delta: Optional[float]) -> Optional[str]:
        if delta is None or not math.isfinite(delta):
            return None
        prefix = "+" if delta >= 0 else ""
        return f"{prefix}{delta:.3f}"


__all__ = ["QualifyingPredictor"]
