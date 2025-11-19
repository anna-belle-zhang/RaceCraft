import json
import tempfile
import unittest
from pathlib import Path

from tools.live_events import LiveEventBus, LiveEventStore, SessionContext


class LiveEventInfrastructureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.session_dir = Path(self.tmp.name)
        self.store = LiveEventStore(session_id="test_session", session_dir=self.session_dir)
        self.bus = LiveEventBus(maxsize=16)
        self.session = SessionContext(
            session_id="test_session",
            track_id="test_track",
            session_type="race",
            event_bus=self.bus,
            store=self.store,
            start_lap=1,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_store_appends_and_snapshots(self):
        event = self.store.append(
            "qualifying_prediction",
            {"grid_position": 4},
            driver_id="GR86-000-001",
            lap=3,
        )
        self.assertEqual(event.sequence, 1)
        events_path = self.session_dir / "events.jsonl"
        self.assertTrue(events_path.exists(), "events.jsonl should be created")
        with events_path.open("r", encoding="utf-8") as handle:
            lines = handle.readlines()
        self.assertEqual(len(lines), 1)
        snapshot = self.store.latest("qualifying_prediction")
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["data"]["grid_position"], 4)

    def test_bus_fanout(self):
        queue_a = self.bus.subscribe()
        queue_b = self.bus.subscribe()
        payload = {"event": "demo"}
        self.bus.publish(payload)
        self.assertEqual(queue_a.get(timeout=1), payload)
        self.assertEqual(queue_b.get(timeout=1), payload)
        self.bus.unsubscribe(queue_a)
        self.bus.publish({"event": "demo-2"})
        self.assertEqual(queue_b.qsize(), 1)

    def test_session_emit_coalesces_store_and_bus(self):
        queue = self.bus.subscribe()
        payload = {"message": "hello"}
        event = self.session.emit(
            "coaching_signal",
            payload,
            driver_id="GR86-999-999",
            lap=5,
        )
        self.assertEqual(event["data"], payload)
        snapshot = self.store.latest("coaching_signal")
        self.assertIsNotNone(snapshot)
        delivered = queue.get(timeout=1)
        self.assertEqual(delivered["event"], "coaching_signal")


if __name__ == "__main__":
    unittest.main()
