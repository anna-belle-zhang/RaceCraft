"""
Utility helpers that generate deterministic demo datasets for dashboard previews.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np
import pandas as pd


def generate_demo_race(num_laps: int = 20, seed: int = 24) -> pd.DataFrame:
    """
    Create a synthetic race telemetry snapshot with lap-by-lap metrics.
    """
    rng = np.random.default_rng(seed)
    laps = np.arange(1, num_laps + 1, dtype=int)

    lap_time = 92.2 + rng.normal(0, 0.45, num_laps)
    cumulative_time = np.cumsum(lap_time)
    best_lap = np.minimum.accumulate(lap_time)

    gap_to_leader = np.linspace(1.6, -0.35, num_laps) + rng.normal(0, 0.08, num_laps)
    gap_closing_rate = np.gradient(gap_to_leader)
    position_curve = 4 - np.linspace(0, 2.4, num_laps)
    position = np.clip(np.round(position_curve), 1, 10).astype(int)

    turn3_steering = np.clip(rng.normal(3.6, 0.55, num_laps), 1.8, 6.2)
    turn7_brake_marker = 45 + rng.normal(0, 6.0, num_laps)
    turn11_throttle = np.clip(rng.normal(42, 8.5, num_laps), 18, 75)
    consistency = np.clip(rng.normal(0.8, 0.05, num_laps), 0.62, 0.95)
    fuel_remaining = np.linspace(26, 3, num_laps)
    fuel_per_lap = np.full(num_laps, 1.2)

    data = {
        "lap": laps,
        "time": cumulative_time,
        "position": position,
        "gap_to_leader": gap_to_leader,
        "gap_closing_rate": gap_closing_rate,
        "lap_time": lap_time,
        "best_lap": best_lap,
        "consistency": consistency,
        "turn3_steering_rate": turn3_steering,
        "turn7_brake_marker": turn7_brake_marker,
        "turn11_throttle_rate": turn11_throttle,
        "fuel_remaining": fuel_remaining,
        "fuel_per_lap": fuel_per_lap,
    }
    return pd.DataFrame(data)


def _generate_driver_history(
    vehicle_id: str,
    *,
    num_races: int,
    driver_skill: float,
    rng: np.random.Generator,
) -> List[Dict[str, object]]:
    races: List[Dict[str, object]] = []
    base_position = 11 - driver_skill * 6.0
    lap_consistency = max(0.25, 0.7 - driver_skill * 0.35)

    for race_num in range(1, num_races + 1):
        progress_ratio = (race_num - 1) / max(1, num_races - 1)
        position_mean = base_position - progress_ratio * 2.0
        finishing_position = int(
            np.clip(rng.normal(position_mean, 1.9), 1, 20)
        )

        best_lap = 92.5 - driver_skill * 3.2 - progress_ratio * 1.8
        best_lap += rng.normal(0, 0.25)

        lap_times = best_lap + rng.normal(0, lap_consistency, 22)
        lap_times = np.maximum(lap_times, best_lap)

        pole_gap = max(0.05, 2.1 - driver_skill * 1.4 + rng.normal(0, 0.22))

        races.append(
            {
                "vehicle_id": vehicle_id,
                "race_number": race_num,
                "finishing_position": finishing_position,
                "best_lap_time": float(best_lap),
                "lap_times": [float(x) for x in lap_times],
                "pole_gap_seconds": float(pole_gap),
            }
        )

    return races


def generate_prediction_dataset(
    num_drivers: int = 12,
    num_races: int = 12,
    seed: int = 11,
) -> Dict[str, List[Dict[str, object]]]:
    """
    Produce synthetic driver histories for ML prediction demos.
    """
    rng = np.random.default_rng(seed)
    dataset: Dict[str, List[Dict[str, object]]] = {}

    for idx in range(num_drivers):
        vehicle_suffix = rng.integers(0, 999)
        vehicle_id = f"GR86-{idx:03d}-{int(vehicle_suffix):03d}"
        driver_skill = rng.uniform(0.32, 0.94)

        history = _generate_driver_history(
            vehicle_id,
            num_races=num_races,
            driver_skill=driver_skill,
            rng=rng,
        )
        dataset[vehicle_id] = history

    return dataset
