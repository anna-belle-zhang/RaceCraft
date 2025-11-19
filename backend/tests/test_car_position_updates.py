"""Test to diagnose car position not updating on map."""

import asyncio
import json
import queue
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from frontend.dashboard.sections.websocket_client import StreamlitWebSocketClient


def test_websocket_client_receives_messages_from_server():
    """Test that WebSocket client actually receives telemetry messages from server."""

    print("\n" + "=" * 60)
    print("TEST: WebSocket Client Receives Messages")
    print("=" * 60)

    # Create message queue
    msg_queue = queue.Queue()

    # Create client
    client = StreamlitWebSocketClient(
        url="ws://localhost:8000/client",
        message_queue=msg_queue,
    )

    # Connect
    print("\n[1/4] Connecting to server...")
    if not client.connect():
        pytest.fail("Cannot connect to server. Is it running?")
    print("✅ Connected!")

    # Start receiving in background thread
    print("\n[2/4] Starting background message receiver...")
    receiver_thread = threading.Thread(target=client.run_async, daemon=True)
    receiver_thread.start()
    print("✅ Background receiver started")

    # Wait for messages
    print("\n[3/4] Waiting for telemetry messages (10 seconds)...")
    print("(Replay client should be sending data)")

    messages_received = 0
    start_time = time.time()
    timeout = 10  # Wait up to 10 seconds

    while time.time() - start_time < timeout:
        try:
            msg = msg_queue.get(timeout=1)
            messages_received += 1

            # Print first 3 messages
            if messages_received <= 3:
                print(f"\n  Message #{messages_received}:")
                if isinstance(msg, dict):
                    print(f"    - vehicle_id: {msg.get('vehicle_id')}")
                    print(f"    - lap: {msg.get('lap')}")
                    telemetry = msg.get("telemetry", {})
                    print(f"    - speed_kmh: {telemetry.get('speed_kmh')}")
                    print(f"    - latitude: {telemetry.get('latitude_deg')}")
                    print(f"    - longitude: {telemetry.get('longitude_deg')}")
                else:
                    print(f"    - {msg}")

            if messages_received % 10 == 0:
                print(f"  ... received {messages_received} messages so far ...")

        except queue.Empty:
            # No message yet, continue waiting
            continue

    # Cleanup
    client.disconnect()

    # Check results
    print("\n[4/4] Results:")
    print(f"  Total messages received: {messages_received}")

    if messages_received == 0:
        pytest.fail(
            "❌ NO MESSAGES RECEIVED!\n\n"
            "Possible causes:\n"
            "1. Replay client not sending data (check Terminal 2)\n"
            "2. Server not broadcasting to /client endpoint\n"
            "3. WebSocket client not receiving messages\n"
            "4. Message queue not working\n\n"
            "Debug steps:\n"
            "- Check replay client is running: 'Replaying XXX rows'\n"
            "- Check server shows: '[INFO] connection open'\n"
            "- Verify server URL in Streamlit matches ws://localhost:8000",
        )
    elif messages_received < 10:
        print(f"⚠️  Only {messages_received} messages in 10 seconds")
        print("   This might be slow, but at least data is flowing")
    else:
        print(f"✅ Receiving messages at good rate: {messages_received}/10s")

    print("\n" + "=" * 60)


def test_car_position_data_format():
    """Test that telemetry messages have required fields for map display."""

    print("\n" + "=" * 60)
    print("TEST: Car Position Data Format")
    print("=" * 60)

    msg_queue = queue.Queue()
    client = StreamlitWebSocketClient(
        url="ws://localhost:8000/client",
        message_queue=msg_queue,
    )

    print("\n[1/3] Connecting and waiting for first message...")
    if not client.connect():
        pytest.fail("Cannot connect")

    # Start receiver
    receiver_thread = threading.Thread(target=client.run_async, daemon=True)
    receiver_thread.start()

    # Get first message
    try:
        msg = msg_queue.get(timeout=10)
    except queue.Empty:
        pytest.fail("No messages received after 10 seconds")
    finally:
        client.disconnect()

    # Check required fields
    print("\n[2/3] Validating message format...")

    required_fields = {
        "vehicle_id": "Vehicle identifier",
        "lap": "Lap number",
        "telemetry": "Telemetry dict",
    }

    required_telemetry = {
        "latitude_deg": "Car latitude",
        "longitude_deg": "Car longitude",
        "speed_kmh": "Car speed",
        "throttle_pct": "Throttle percentage",
        "brake_pct": "Brake percentage",
    }

    # Check top-level fields
    for field, desc in required_fields.items():
        if field not in msg:
            pytest.fail(f"Missing field '{field}' ({desc})")
        print(f"  ✅ {field}: {msg[field]}")

    # Check telemetry fields
    telemetry = msg.get("telemetry", {})
    for field, desc in required_telemetry.items():
        if field not in telemetry:
            pytest.fail(f"Missing telemetry field '{field}' ({desc})")
        print(f"  ✅ telemetry.{field}: {telemetry[field]}")

    print("\n[3/3] Format validation:")
    print("  ✅ All required fields present")
    print("  ✅ Data can be displayed on map")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    print("\n╔════════════════════════════════════════════════════════════╗")
    print("║  CAR POSITION UPDATE DIAGNOSTIC TEST                      ║")
    print("║  Checking why car position isn't updating on map          ║")
    print("╚════════════════════════════════════════════════════════════╝")

    print("\n⚠️  REQUIREMENTS:")
    print("   • WebSocket server running on localhost:8000")
    print("   • Replay client sending telemetry")
    print("   • Streamlit UI connected (or running this test)")

    # Test 1
    try:
        print("\n\nTEST 1/2: Message Reception")
        test_websocket_client_receives_messages_from_server()
    except AssertionError as e:
        print(f"\n❌ TEST 1 FAILED:\n{e}")
        sys.exit(1)

    # Test 2
    try:
        print("\n\nTEST 2/2: Data Format")
        test_car_position_data_format()
    except AssertionError as e:
        print(f"\n❌ TEST 2 FAILED:\n{e}")
        sys.exit(1)

    print("\n╔════════════════════════════════════════════════════════════╗")
    print("║  ✅ ALL DIAGNOSTIC TESTS PASSED                           ║")
    print("║                                                            ║")
    print("║  Data is flowing correctly to the UI!                     ║")
    print("║  If car still not moving on map, the issue is in the      ║")
    print("║  map rendering code (live_data.py or realtime_ui.py)      ║")
    print("╚════════════════════════════════════════════════════════════╝")
