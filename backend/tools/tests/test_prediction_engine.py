import tempfile
import unittest
from pathlib import Path

import pandas as pd

from tools.live_events import LiveEventBus, LiveEventStore, SessionContext
from tools.prediction_engine import PredictionEngine


def _make_row(vehicle_id: str, lap: int, seconds: int) -> pd.Series:
    return pd.Series(
        {
            "vehicle_id": vehicle_id,
            "lap": lap,
            "timestamp": pd.Timestamp("2025-01-01T00:00:00Z") + pd.Timedelta(seconds=seconds),
            "speed": 130.0,
            "throttle_pct": 60.0,
        }
    )


class PredictionEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        session_dir = Path(self.tmp.name)
        store = LiveEventStore(session_id="demo_session", session_dir=session_dir)
        bus = LiveEventBus()
        self.session = SessionContext(
            session_id="demo_session",
            track_id="demo_track",
            session_type="race",
            event_bus=bus,
            store=store,
            start_lap=1,
        )
        self.engine = PredictionEngine(self.session)
        self.store = store

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_race_events_emitted_on_lap_complete(self):
        rows = [
            _make_row("GR86-555-010", 1, 0),
            _make_row("GR86-555-010", 1, 30),
            _make_row("GR86-555-010", 1, 60),
            _make_row("GR86-555-010", 2, 70),
            _make_row("GR86-555-010", 2, 100),
        ]
        for row in rows:
            self.engine.process_row(row)
        self.engine.flush()

        race_snapshot = self.store.latest("race_pace_prediction")
        tire_snapshot = self.store.latest("tire_degradation_alert")
        self.assertIsNotNone(race_snapshot, "Expected race pace snapshot")
        self.assertIsNotNone(tire_snapshot, "Expected tire degradation snapshot")
        self.assertEqual(race_snapshot["driver_id"], "GR86-555-010")
        self.assertGreaterEqual(len((self.store.session_dir / "events.jsonl").read_text().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
