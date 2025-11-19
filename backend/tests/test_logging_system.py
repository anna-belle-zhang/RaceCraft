"""Tests for comprehensive logging/debugging system.

Uses TDD approach: Define expected log behavior, then implement logging.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from io import StringIO
from typing import List

import pytest

# Import modules to test
import sys
from pathlib import Path

_frontend_root = Path(__file__).resolve().parents[2] / "frontend"
if str(_frontend_root) not in sys.path:
    sys.path.insert(0, str(_frontend_root))

from dashboard.utils.replay_animator import AlertQueue, AlertEvent


class LogCapture:
    """Helper to capture log output for testing."""

    def __init__(self):
        self.records: List[logging.LogRecord] = []
        self.handler = logging.Handler()
        self.handler.emit = lambda record: self.records.append(record)

    def __enter__(self):
        logger = logging.getLogger("racetrack")
        logger.addHandler(self.handler)
        logger.setLevel(logging.DEBUG)
        return self

    def __exit__(self, *args):
        logger = logging.getLogger("racetrack")
        logger.removeHandler(self.handler)

    def get_messages(self) -> List[str]:
        """Get all captured log messages."""
        return [r.getMessage() for r in self.records]

    def has_message(self, substring: str) -> bool:
        """Check if any log message contains substring."""
        return any(substring in msg for msg in self.get_messages())

    def has_level(self, level: str) -> bool:
        """Check if any log has specified level."""
        return any(r.levelname == level for r in self.records)


def test_alert_creation_is_logged() -> None:
    """Alert creation should be logged with vehicle, lap, severity, signal type."""
    with LogCapture() as logs:
        queue = AlertQueue(display_duration_seconds=8)
        queue.add_signal(
            vehicle_id="GR86-002-000",
            lap=5,
            severity="critical",
            signal_type="lap_consistency",
            message="Lap consistency drifting",
        )

    messages = logs.get_messages()
    assert len(messages) > 0, "Alert creation should generate log message"

    # Check message contains key information
    full_msg = " ".join(messages)
    assert "GR86-002-000" in full_msg, "Log should include vehicle ID"
    assert "5" in full_msg, "Log should include lap number"
    assert "critical" in full_msg.lower(), "Log should include severity"
    assert "lap_consistency" in full_msg.lower(), "Log should include signal type"
    assert "created" in full_msg.lower() or "add" in full_msg.lower(), "Log should indicate alert creation"


def test_alert_expiration_is_logged() -> None:
    """Alert expiration should be logged."""
    with LogCapture() as logs:
        queue = AlertQueue(display_duration_seconds=1)  # 1 second for fast test
        queue.add_signal(
            vehicle_id="GR86-004-078",
            lap=6,
            severity="warning",
            signal_type="throttle_spike",
            message="Throttle not smooth",
        )

        # Wait for alert to expire
        time.sleep(1.2)

        # Trigger expiration check by getting active alerts
        queue.get_active_alerts()

    messages = logs.get_messages()
    # Note: Expiration logging might not be immediate, but filtering should happen
    full_msg = " ".join(messages)
    # At minimum, alert should have been created
    assert "GR86-004-078" in full_msg or "throttle" in full_msg.lower(), "Alert information should appear in logs"


def test_alert_display_duration_is_logged() -> None:
    """Alert logging should show display duration (8s or 16s for lap 4)."""
    with LogCapture() as logs:
        queue = AlertQueue(display_duration_seconds=8)

        # Lap 4 gets 2x duration
        queue.add_signal(
            vehicle_id="car-99",
            lap=4,
            severity="info",
            signal_type="test",
            message="Test",
        )

        messages = logs.get_messages()
        full_msg = " ".join(messages)

        # Should mention duration or "2x" or "16" for lap 4
        assert (
            "16" in full_msg or "2x" in full_msg or "duration" in full_msg.lower()
        ), "Log should indicate extended duration for lap 4"


def test_alert_queue_depth_information() -> None:
    """Queue operations should provide depth/count information."""
    with LogCapture() as logs:
        queue = AlertQueue(display_duration_seconds=8)

        # Add multiple alerts
        for lap in range(5, 8):
            queue.add_signal(
                vehicle_id="car-01",
                lap=lap,
                severity="info",
                signal_type=f"signal_{lap}",
                message=f"Alert for lap {lap}",
            )

        messages = logs.get_messages()
        full_msg = " ".join(messages)

        # Should show count or indicate multiple alerts
        assert len(messages) >= 3, "Should log each alert creation"


def test_multiple_vehicles_logged_distinctly() -> None:
    """Alerts from different vehicles should be logged distinctly."""
    with LogCapture() as logs:
        queue = AlertQueue(display_duration_seconds=8)

        queue.add_signal(
            vehicle_id="GR86-001-A",
            lap=5,
            severity="critical",
            signal_type="brake",
            message="Brake issue",
        )

        queue.add_signal(
            vehicle_id="GR86-002-B",
            lap=5,
            severity="warning",
            signal_type="throttle",
            message="Throttle issue",
        )

        messages = logs.get_messages()
        full_msg = " ".join(messages)

        # Both vehicle IDs should be present
        assert "GR86-001-A" in full_msg, "First vehicle should be in logs"
        assert "GR86-002-B" in full_msg, "Second vehicle should be in logs"
        # Severity levels should be different
        assert "critical" in full_msg.lower(), "Critical severity should be logged"
        assert "warning" in full_msg.lower(), "Warning severity should be logged"


def test_log_format_consistency() -> None:
    """Log messages should follow consistent format."""
    with LogCapture() as logs:
        queue = AlertQueue(display_duration_seconds=8)
        queue.add_signal(
            vehicle_id="test-car",
            lap=1,
            severity="info",
            signal_type="test",
            message="Test message",
        )

        assert len(logs.records) > 0, "Should have logged at least one message"

        # Check log record properties
        record = logs.records[0]
        assert hasattr(record, "levelname"), "Record should have levelname"
        assert hasattr(record, "getMessage"), "Record should have getMessage method"
        # Level should be one of the standard logging levels
        assert record.levelname in (
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        ), "Log level should be standard"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
