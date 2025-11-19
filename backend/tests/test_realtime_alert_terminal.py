"""Tests for the terminal alert rendering helper."""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import List

import pytest

import sys
from pathlib import Path

# Add frontend to path for imports
_frontend_root = Path(__file__).resolve().parents[2] / "frontend"
if str(_frontend_root) not in sys.path:
    sys.path.insert(0, str(_frontend_root))

from dashboard.utils.replay_animator import AlertEvent, AlertQueue
from dashboard.sections.realtime_ui import render_terminal_alerts


def _build_alert(
    *,
    vehicle_id: str = "car-77",
    lap: int = 1,
    severity: str = "info",
    signal: str = "battery_voltage",
    message: str = "Voltage stable",
    created_at: datetime | None = None,
) -> AlertEvent:
    """Create AlertEvent instances with deterministic timestamps for assertions."""
    base_time = created_at or datetime(2024, 1, 1, 12, 0, 0)
    return AlertEvent(
        vehicle_id=vehicle_id,
        lap=lap,
        alert_type="signal",
        severity=severity,
        message=message,
        timestamp=base_time,
        tag=signal,
        created_at=base_time,
        expires_at=base_time + timedelta(seconds=30),
    )


def _queue_with_alerts(alerts: List[AlertEvent]) -> AlertQueue:
    queue = AlertQueue(display_duration_seconds=60)
    queue.active_alerts = alerts
    return queue


def test_alert_queue_rendering() -> None:
    """Function should read alerts from the queue and return formatted text."""
    queue = _queue_with_alerts(
        [
            _build_alert(
                lap=5,
                severity="critical",
                signal="fuel_pressure_drop",
                message="Fuel pressure dropped by 12 psi",
            )
        ]
    )

    output = render_terminal_alerts(queue, max_alerts=1)

    assert isinstance(output, str)
    # Check for key parts of the message
    assert "fuel pressure" in output.lower()
    assert "5" in output  # Lap number
    assert "Lap" in output.splitlines()[0]  # Header includes "Lap"


def test_alert_severity_colors() -> None:
    """Each severity level should be mapped to its emoji badge."""
    queue = _queue_with_alerts(
        [
            _build_alert(lap=1, severity="critical", message="Critical issue"),
            _build_alert(lap=2, severity="warning", message="Warning issue"),
            _build_alert(lap=3, severity="info", message="Info issue"),
        ]
    )

    output = render_terminal_alerts(queue, max_alerts=3)

    assert "🔴 CRITICAL" in output
    assert "🟠 WARNING" in output
    assert "🟡 INFO" in output


def test_alert_table_format() -> None:
    """Output should be formatted as a table with consistent spacing."""
    queue = _queue_with_alerts(
        [
            _build_alert(lap=8, severity="critical", signal="oil_pressure", message="Oil pressure low"),
            _build_alert(lap=9, severity="warning", signal="tire_temp", message="Rear tire hot"),
        ]
    )

    output = render_terminal_alerts(queue)
    lines = output.splitlines()

    assert lines[0] == "Lap | Signal       | Severity      | Message            | Time"
    assert lines[1].startswith("---")
    for row in lines[2:]:
        parts = [part for part in row.split(" | ")]
        assert len(parts) == 5
        assert parts[0].strip().isdigit()  # Strip whitespace before checking
        assert parts[1]
        assert "CRITICAL" in parts[2] or "WARNING" in parts[2]


def test_alert_timestamp() -> None:
    """Each alert row should include a timestamp in YYYY-MM-DD HH:MM:SS format."""
    ts = datetime(2024, 3, 14, 15, 9, 26)
    queue = _queue_with_alerts([_build_alert(lap=2, created_at=ts, message="Timestamp check")])

    output = render_terminal_alerts(queue)
    lines = output.splitlines()
    timestamp = lines[2].split(" | ")[-1]

    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", timestamp)
    assert "2024-03-14 15:09:26" in output


def test_alert_batch_processing() -> None:
    """Processing should stay non-blocking even with many alerts enqueued."""
    alerts = [
        _build_alert(lap=idx, severity="info", message=f"Alert {idx}")
        for idx in range(1, 7)
    ]
    queue = _queue_with_alerts(alerts)

    start = time.perf_counter()
    output = render_terminal_alerts(queue, max_alerts=5)
    duration = time.perf_counter() - start

    data_rows = output.splitlines()[2:]
    assert len(data_rows) == 5, "Should respect the max_alerts limit to avoid blocking"
    assert duration < 0.5, "Function should run without blocking on queue operations"
