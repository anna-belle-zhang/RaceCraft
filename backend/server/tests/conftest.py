"""Shared pytest fixtures for the WebSocket server test suite."""
from __future__ import annotations

import importlib
from datetime import datetime, timezone
from typing import Dict, List
from unittest.mock import AsyncMock

import pytest

MODULE_PATH = "backend.server.websocket_server"


@pytest.fixture(scope="session")
def websocket_server_module() -> object:
    """Import the WebSocket server module so tests can reference its interface."""
    try:
        return importlib.import_module(MODULE_PATH)
    except ModuleNotFoundError as exc:  # pragma: no cover - fails until module exists
        pytest.fail(
            f"{MODULE_PATH} could not be imported yet. "
            "Add backend/server/websocket_server.py before running these tests."
        ) from exc


@pytest.fixture
def telemetry_server(websocket_server_module: object):
    """Instantiate the server class so each test can interact with a fresh instance."""
    server_class = getattr(websocket_server_module, "WebSocketTelemetryServer", None)
    if server_class is None:
        pytest.fail(
            "WebSocketTelemetryServer is missing from backend.server.websocket_server"
        )
    try:
        server = server_class(buffer_size=5)
    except TypeError:
        server = server_class()
        setattr(server, "buffer_size", 5)
    if not hasattr(server, "clients"):
        server.clients = set()
    else:
        server.clients.clear()
    return server


@pytest.fixture
def valid_telemetry_message() -> Dict[str, object]:
    """Representative telemetry row that satisfies the schema spelled out in the PRD."""
    now = datetime(2025, 11, 13, 12, 0, 5, 123456, tzinfo=timezone.utc)
    return {
        "timestamp": now.isoformat().replace("+00:00", "Z"),
        "vehicle_id": "GR86-001-A",
        "lap": 4,
        "speed_kmh": 95.3,
        "throttle_pct": 45.0,
        "brake_pct": 62.0,
        "latitude_deg": 33.533260345458984,
        "longitude_deg": -86.61588287353516,
    }


@pytest.fixture
def invalid_telemetry_message(valid_telemetry_message: Dict[str, object]) -> Dict[str, object]:
    """Telemetry payload missing required fields to exercise validation failures."""
    invalid = valid_telemetry_message.copy()
    invalid.pop("lap", None)
    return invalid


@pytest.fixture
def sample_alerts() -> List[Dict[str, object]]:
    """Mock alert output returned by the signal detection engine."""
    return [
        {
            "signal": "brake_point_consistency",
            "severity": "critical",
            "message": "Brake variance detected",
            "lap": 4,
            "timestamp": "2025-11-13T12:00:05.123Z",
        }
    ]


@pytest.fixture
def mock_client_connections() -> List[AsyncMock]:
    """Two async WebSocket mocks used to verify broadcast fan-out semantics."""
    client_a = AsyncMock(name="client_a")
    client_a.send_json = AsyncMock()
    client_a.close = AsyncMock()

    client_b = AsyncMock(name="client_b")
    client_b.send_json = AsyncMock()
    client_b.close = AsyncMock()
    return [client_a, client_b]


@pytest.fixture
def mock_websocket() -> AsyncMock:
    """Single WebSocket mock extended with a unique name for disconnection tests."""
    solo = AsyncMock(name="client_solo")
    solo.send_json = AsyncMock()
    solo.close = AsyncMock()
    return solo
