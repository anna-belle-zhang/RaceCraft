"""Behavioral contract tests for the WebSocket telemetry server."""
from __future__ import annotations

from copy import deepcopy
from unittest.mock import MagicMock

import pytest


def test_server_accepts_valid_telemetry(telemetry_server, valid_telemetry_message):
    """Validate that well-formed telemetry payloads pass schema checks unchanged."""
    validated = telemetry_server.validate_message(valid_telemetry_message)
    required_keys = {
        "timestamp",
        "vehicle_id",
        "lap",
        "speed_kmh",
        "throttle_pct",
        "brake_pct",
        "latitude_deg",
        "longitude_deg",
    }
    assert required_keys <= set(validated.keys())
    assert isinstance(validated["lap"], int)
    assert validated["vehicle_id"] == valid_telemetry_message["vehicle_id"]


def test_server_rejects_invalid_telemetry(telemetry_server, invalid_telemetry_message):
    """Ensure the validator rejects telemetry rows missing required fields."""
    with pytest.raises(ValueError):
        telemetry_server.validate_message(invalid_telemetry_message)


@pytest.mark.asyncio
async def test_server_broadcasts_to_clients(
    telemetry_server, valid_telemetry_message, sample_alerts, mock_client_connections
):
    """Verify that a single message is broadcast to every connected Streamlit client."""
    telemetry_server.clients = set(mock_client_connections)
    payload = telemetry_server.format_broadcast_message(
        valid_telemetry_message, sample_alerts
    )

    await telemetry_server.broadcast(payload)

    for client in mock_client_connections:
        client.send_json.assert_awaited_once_with(payload)


@pytest.mark.asyncio
async def test_server_detects_alerts(
    telemetry_server, valid_telemetry_message, sample_alerts
):
    """Confirm telemetry rows flow through the signal engine and append alerts."""
    telemetry_server.signal_engine = MagicMock()
    telemetry_server.signal_engine.process_row.return_value = sample_alerts

    processed = await telemetry_server.process_telemetry(valid_telemetry_message)

    telemetry_server.signal_engine.process_row.assert_called_once_with(
        valid_telemetry_message
    )
    assert processed["alerts"] == sample_alerts


def test_server_formats_output_correctly(
    telemetry_server, valid_telemetry_message, sample_alerts
):
    """Guarantee outgoing payloads match the Streamlit-facing schema."""
    payload = telemetry_server.format_broadcast_message(
        valid_telemetry_message, sample_alerts
    )

    assert isinstance(payload.get("message_id"), str)
    assert payload["vehicle_id"] == valid_telemetry_message["vehicle_id"]
    assert payload["lap"] == valid_telemetry_message["lap"]
    telemetry_block = payload["telemetry"]
    assert telemetry_block == {
        "speed_kmh": valid_telemetry_message["speed_kmh"],
        "throttle_pct": valid_telemetry_message["throttle_pct"],
        "brake_pct": valid_telemetry_message["brake_pct"],
        "latitude_deg": valid_telemetry_message["latitude_deg"],
        "longitude_deg": valid_telemetry_message["longitude_deg"],
    }
    assert payload["alerts"] == sample_alerts


@pytest.mark.asyncio
async def test_server_handles_disconnection(telemetry_server, mock_websocket):
    """Check that client disconnect cleanup removes the socket and closes it."""
    telemetry_server.clients.add(mock_websocket)

    await telemetry_server.handle_disconnect(mock_websocket)

    assert mock_websocket not in telemetry_server.clients
    mock_websocket.close.assert_awaited()


def test_server_buffers_messages(
    telemetry_server, valid_telemetry_message, sample_alerts
):
    """Ensure the server retains only the newest N payloads for replay/backfill."""
    setattr(telemetry_server, "max_buffer_size", 2)
    for lap in range(1, 4):
        message = deepcopy(valid_telemetry_message)
        message["lap"] = lap
        message["timestamp"] = f"2025-11-13T12:00:0{lap}.123Z"
        payload = telemetry_server.format_broadcast_message(message, sample_alerts)
        telemetry_server.buffer_message(payload)

    message_buffer = getattr(telemetry_server, "message_buffer", None)
    assert message_buffer is not None
    assert len(message_buffer) == 2
    laps = [item["lap"] for item in message_buffer]
    assert laps == [2, 3]
