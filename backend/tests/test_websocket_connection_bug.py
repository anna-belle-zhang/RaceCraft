"""Test for websocket connection handler bug."""

import pytest
import asyncio
import websockets
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from backend.server.websocket_server import WebSocketTelemetryServer


@pytest.mark.asyncio
async def test_websocket_server_accepts_client_connection():
    """Test that server accepts WebSocket client connections without crashing."""

    # Start server on test port
    server = WebSocketTelemetryServer(host="127.0.0.1", port=8765)

    # Start server in background task
    server_task = asyncio.create_task(server.start())

    try:
        # Give server time to start listening
        await asyncio.sleep(1)

        # Try to connect as a client
        uri = "ws://127.0.0.1:8765/client"

        try:
            async with websockets.connect(uri) as websocket:
                # Connection succeeded! Send a test message
                test_message = {
                    "timestamp": "2025-11-15T10:43:37.867Z",
                    "vehicle_id": "TEST-001",
                    "lap": 1,
                    "telemetry": {
                        "speed_kmh": 50.0,
                        "throttle_pct": 25.0,
                        "brake_pct": 0.0,
                        "latitude_deg": 33.8786,
                        "longitude_deg": -86.4565
                    },
                    "alerts": []
                }

                await websocket.send(json.dumps(test_message))

                # Wait for response
                response = await asyncio.wait_for(websocket.recv(), timeout=2.0)

                print(f"Server responded: {response}")
                assert response is not None, "Server should respond to client message"

        except asyncio.TimeoutError:
            pytest.fail("Server did not respond within 2 seconds")
        except websockets.exceptions.WebSocketException as e:
            pytest.fail(f"WebSocket error: {e}")
        except TypeError as e:
            if "_dispatch()" in str(e) and "missing" in str(e):
                pytest.fail(f"BUG FOUND: {e}")
            raise

    finally:
        # Shutdown server
        await server.shutdown()
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_websocket_server_accepts_telemetry_connection():
    """Test that server accepts telemetry producer connections."""

    # Start server on test port
    server = WebSocketTelemetryServer(host="127.0.0.1", port=8766)

    # Start server in background task
    server_task = asyncio.create_task(server.start())

    try:
        # Give server time to start listening
        await asyncio.sleep(1)

        # Try to connect as telemetry producer
        uri = "ws://127.0.0.1:8766/telemetry"

        try:
            async with websockets.connect(uri) as websocket:
                # Connection succeeded! Send telemetry
                telemetry = {
                    "timestamp": "2025-11-15T10:43:37.867Z",
                    "vehicle_id": "GR86-001-A",
                    "lap": 4,
                    "speed_kmh": 95.3,
                    "throttle_pct": 45.0,
                    "brake_pct": 62.0,
                    "latitude_deg": 33.533260345458984,
                    "longitude_deg": -86.61588287353516
                }

                await websocket.send(json.dumps(telemetry))

                # Server should accept it without error
                await asyncio.sleep(0.5)  # Let server process

                print("Telemetry sent successfully")

        except TypeError as e:
            if "_dispatch()" in str(e) and "missing" in str(e):
                pytest.fail(f"BUG FOUND: {e}")
            raise
        except websockets.exceptions.WebSocketException as e:
            # Connection errors are expected if handler crashes
            if "handler failed" in str(e) or "handler" in str(e).lower():
                pytest.fail(f"Handler crashed: {e}")
            raise

    finally:
        # Shutdown server
        await server.shutdown()
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_dispatch_method_signature():
    """Test that _dispatch() method has correct signature for websockets library."""

    server = WebSocketTelemetryServer(host="127.0.0.1", port=9999)

    # Check method signature
    import inspect
    sig = inspect.signature(server._dispatch)
    params = list(sig.parameters.keys())

    # websockets library expects: handler(websocket, path)
    # Our _dispatch should accept these parameters
    assert 'websocket' in params or params[0] == 'websocket', \
        f"_dispatch() should accept 'websocket' parameter. Got: {params}"

    assert 'path' in params or (len(params) > 1 and params[1] == 'path'), \
        f"_dispatch() should accept 'path' parameter. Got: {params}"

    print(f"_dispatch signature: {params}")
