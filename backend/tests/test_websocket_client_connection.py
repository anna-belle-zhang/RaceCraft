"""Test WebSocket client connection to running server."""

from __future__ import annotations

import queue
import socket
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from frontend.dashboard.sections.websocket_client import StreamlitWebSocketClient

WS_URL = "ws://localhost:8000/client"
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8000


def _is_server_running() -> bool:
    """Return True if a TCP server is listening on the target port."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        return sock.connect_ex((SERVER_HOST, SERVER_PORT)) == 0
    finally:
        sock.close()


def test_websocket_client_can_connect_to_running_server() -> None:
    """Test that WebSocket client can connect to a server."""
    msg_queue: queue.Queue[Any] = queue.Queue()
    client = StreamlitWebSocketClient(url=WS_URL, message_queue=msg_queue)

    print(f"Attempting to connect to {WS_URL}...")
    connected = client.connect()

    if not connected:
        pytest.fail(
            "WebSocket client failed to connect to ws://localhost:8000/client. "
            "Is the server running? Try: python3 backend/server/websocket_server.py --port 8000"
        )

    print("✅ Connected!")

    assert client.is_connected(), "Client should report as connected"
    print(f"Connection status: {client.is_connected()}")

    client.disconnect()


def test_websocket_client_can_send_message() -> None:
    """Test that client can send a message to server."""
    msg_queue: queue.Queue[Any] = queue.Queue()
    client = StreamlitWebSocketClient(url=WS_URL, message_queue=msg_queue)

    try:
        if not client.connect():
            pytest.skip("Cannot test sending: server not running")

        test_msg = {
            "timestamp": "2025-11-15T17:30:00Z",
            "vehicle_id": "TEST-001",
            "lap": 1,
            "telemetry": {
                "speed_kmh": 50.0,
                "throttle_pct": 25.0,
                "brake_pct": 0.0,
                "latitude_deg": 33.8786,
                "longitude_deg": -86.4565,
            },
            "alerts": [],
        }

        success = client.send(test_msg)
        print(f"Send result: {success}")
    finally:
        client.disconnect()


def test_check_server_is_running() -> None:
    """Check if WebSocket server is running on localhost:8000."""
    if _is_server_running():
        print("✅ Server is running on port 8000")
    else:
        print("❌ Server is NOT running on port 8000")
        print("Start it with: python3 backend/server/websocket_server.py --port 8000")


if __name__ == "__main__":
    print("=" * 60)
    print("WEBSOCKET CLIENT CONNECTION TEST")
    print("=" * 60)

    if not _is_server_running():
        print("❌ Server is NOT running on port 8000")
        print("Start it with: python3 backend/server/websocket_server.py --port 8000")
        print("\n⚠️  Server not running. Start it first!")
        sys.exit(1)
    print("✅ Server is running on port 8000")

    print("\nTesting client connection...")
    try:
        test_websocket_client_can_connect_to_running_server()
        print("✅ Connection test PASSED")
    except AssertionError as exc:
        print(f"❌ Connection test FAILED: {exc}")
        sys.exit(1)
    except Exception as exc:  # pragma: no cover - manual diagnostics path
        print(f"❌ Unexpected error: {exc}")
        import traceback

        traceback.print_exc()
        sys.exit(1)

    print("\n" + "=" * 60)
    print("✅ All tests passed!")
    print("=" * 60)
