import unittest

import pandas as pd

from tools.signal_detectors import SignalEngine


class SignalDetectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = SignalEngine()

    def _emit_rows(self, rows):
        events = []
        for row in rows:
            events.extend(self.engine.process_row(row))
        return events

    def test_brake_point_consistency_flag(self):
        base_ts = pd.Timestamp("2025-01-01T00:00:00Z")
        rows = []
        for lap, distance in [(4, 500.0), (5, 560.0), (6, 650.0), (7, 720.0)]:
            for idx in range(5):
                rows.append(
                    {
                        "vehicle_id": "GR86-000-001",
                        "lap": lap,
                        "timestamp": base_ts + pd.Timedelta(seconds=(lap - 2) * 10 + idx),
                        "speed": 140.0,
                        "throttle_pct": 10.0,
                        "brake_pct": 0.0 if idx < 2 else 60.0,
                        "laptrigger_lapdist_dls": distance,
                    }
                )
        # trigger lap change (lap 5)
        rows.append(
            {
                "vehicle_id": "GR86-000-001",
                "lap": 8,
                "timestamp": base_ts + pd.Timedelta(seconds=40),
                "speed": 130.0,
                "throttle_pct": 50.0,
                "brake_pct": 0.0,
                "laptrigger_lapdist_dls": 520.0,
            }
        )
        events = self._emit_rows(rows)
        brake_events = [e for e in events if e.signal == "brake_point_consistency"]
        self.assertTrue(brake_events, "Expected brake point consistency alert")

    def test_throttle_smoothness_flag(self):
        base_ts = pd.Timestamp("2025-01-01T01:00:00Z")
        rows = []
        throttle_profile = [0, 20, 45, 90, 50, 95, 100, 60, 100, 100, 100, 90, 100, 100, 100]
        for idx, throttle in enumerate(throttle_profile):
            rows.append(
                {
                    "vehicle_id": "GR86-111-222",
                    "lap": 4,
                    "timestamp": base_ts + pd.Timedelta(milliseconds=100 * idx),
                    "speed": 120.0 + idx,
                    "throttle_pct": throttle,
                    "brake_pct": 0.0,
                    "laptrigger_lapdist_dls": 400.0 + idx,
                }
            )
        # next lap to finalise
        rows.append(
            {
                "vehicle_id": "GR86-111-222",
                "lap": 5,
                "timestamp": base_ts + pd.Timedelta(seconds=3),
                "speed": 130.0,
                "throttle_pct": 10.0,
                "brake_pct": 0.0,
            }
        )
        events = self._emit_rows(rows)
        throttle_events = [e for e in events if e.signal == "throttle_smoothness"]
        self.assertTrue(throttle_events, "Expected throttle smoothness alert")

    def test_lap_consistency_flag(self):
        base_ts = pd.Timestamp("2025-01-01T02:00:00Z")
        rows = []
        lap_durations = [70.0, 75.0, 90.0, 95.0]
        ts = base_ts
        for lap, duration in zip(range(4, 8), lap_durations):
            for idx in range(10):
                rows.append(
                    {
                        "vehicle_id": "GR86-999-888",
                        "lap": lap,
                        "timestamp": ts + pd.Timedelta(seconds=duration * idx / 10.0),
                        "speed": 150.0 - idx,
                        "throttle_pct": 60.0,
                        "brake_pct": 10.0,
                    }
                )
            ts = ts + pd.Timedelta(seconds=duration)
        rows.append(
            {
                "vehicle_id": "GR86-999-888",
                "lap": 8,
                "timestamp": ts + pd.Timedelta(seconds=1),
                "speed": 140.0,
                "throttle_pct": 50.0,
                "brake_pct": 0.0,
            }
        )
        events = self._emit_rows(rows)
        consistency_events = [e for e in events if e.signal == "lap_consistency"]
        self.assertTrue(consistency_events, "Expected lap consistency alert")


if __name__ == "__main__":
    unittest.main()
