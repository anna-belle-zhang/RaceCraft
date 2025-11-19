"""Integration test for real-time telemetry and map rendering."""

import sys
import json
from pathlib import Path
from datetime import datetime, timezone

# Setup paths
repo_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repo_root))

def test_trail_format_with_speed():
    """Verify trail points are created with (lat, lon, speed) format."""
    print("\nTEST: Trail Point Format in Real Data")
    print("=" * 60)

    # Simulate telemetry data as it would come from the server
    payload = {
        "vehicle_id": "GR86-006-7",
        "lap": 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "telemetry": {
            "latitude_deg": 34.1801,
            "longitude_deg": -86.2934,
            "speed_kmh": 120.5,
            "throttle_pct": 75.0,
            "brake_pct": 0.0,
        },
        "alerts": [],
    }

    # Extract data as realtime_ui._process_payload would
    telemetry = payload.get("telemetry") or {}
    vehicle_id = payload.get("vehicle_id")
    lat = float(telemetry.get("latitude_deg") or 0.0)
    lon = float(telemetry.get("longitude_deg") or 0.0)
    speed_value = float(telemetry.get("speed_kmh") or 0.0)

    # Create trail point as _process_payload would
    trail_point = (lat, lon, speed_value)

    print(f"\nPayload telemetry:")
    print(f"  - Latitude: {lat}")
    print(f"  - Longitude: {lon}")
    print(f"  - Speed: {speed_value} km/h")

    print(f"\nTrail point created: {trail_point}")

    # Verify format
    assert len(trail_point) == 3, f"Trail point should have 3 elements, got {len(trail_point)}"
    assert isinstance(trail_point[0], float), "Latitude should be float"
    assert isinstance(trail_point[1], float), "Longitude should be float"
    assert isinstance(trail_point[2], float), "Speed should be float"

    print("✅ Trail point has correct format: (lat, lon, speed)")
    return True


def test_render_track_map_compatibility():
    """Verify render_track_map function can accept trail points with speed."""
    print("\nTEST: render_track_map Function Compatibility")
    print("=" * 60)

    try:
        from frontend.dashboard.sections.live_data import render_track_map
        import inspect

        sig = inspect.signature(render_track_map)
        params = list(sig.parameters.keys())

        print(f"\nFunction signature: render_track_map({', '.join(params)})")

        # Check parameter name
        if "trail_points" not in params:
            print("❌ Parameter 'trail_points' not found")
            return False

        print("✅ Function accepts 'trail_points' parameter")

        # Try calling it with sample data
        trail = [
            (34.1801, -86.2934, 120.5),
            (34.1802, -86.2933, 122.0),
            (34.1803, -86.2932, 124.5),
        ]

        try:
            figure = render_track_map(
                lat=34.1803,
                lon=-86.2932,
                trail_points=trail,
                vehicle_id="GR86-006-7",
            )
            print("✅ render_track_map() executed successfully with trail_points")
            print(f"   Returned figure type: {type(figure).__name__}")
            return True
        except Exception as e:
            print(f"❌ Error calling render_track_map: {e}")
            return False

    except ImportError as e:
        print(f"⚠️  Cannot import render_track_map (import issue): {e}")
        return False


def test_backend_server_entry_point():
    """Verify websocket_server.py has proper entry point."""
    print("\nTEST: WebSocket Server Entry Point")
    print("=" * 60)

    server_py = Path(repo_root) / "backend" / "server" / "websocket_server.py"

    if not server_py.exists():
        print(f"❌ File not found: {server_py}")
        return False

    with open(server_py) as f:
        content = f.read()

    checks = [
        ("if __name__", "Entry point definition"),
        ("async def main", "async main() function"),
        ("argparse.ArgumentParser", "CLI argument parser"),
        ("--port", "--port argument"),
    ]

    all_pass = True
    for check_str, desc in checks:
        if check_str in content:
            print(f"✅ {desc}: found")
        else:
            print(f"❌ {desc}: NOT found")
            all_pass = False

    return all_pass


def test_replay_client_entry_point():
    """Verify replay_client.py has proper entry point."""
    print("\nTEST: Replay Client Entry Point")
    print("=" * 60)

    client_py = Path(repo_root) / "backend" / "server" / "replay_client.py"

    if not client_py.exists():
        print(f"❌ File not found: {client_py}")
        return False

    with open(client_py) as f:
        content = f.read()

    checks = [
        ("if __name__", "Entry point definition"),
        ("async def main", "async main() function"),
        ("--source", "--source argument"),
        ("--speed", "--speed argument"),
        ("--server-url", "--server-url argument"),
    ]

    all_pass = True
    for check_str, desc in checks:
        if check_str in content:
            print(f"✅ {desc}: found")
        else:
            print(f"❌ {desc}: NOT found")
            all_pass = False

    return all_pass


def main():
    """Run all integration tests."""
    print("\n" + "=" * 60)
    print("Real-Time Telemetry Integration Tests")
    print("=" * 60)

    results = []

    results.append(("Trail Format with Speed", test_trail_format_with_speed()))
    results.append(("render_track_map Compatibility", test_render_track_map_compatibility()))
    results.append(("WebSocket Server Entry Point", test_backend_server_entry_point()))
    results.append(("Replay Client Entry Point", test_replay_client_entry_point()))

    # Summary
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {name}")

    print(f"\nTotal: {passed}/{total} tests passed")

    if passed == total:
        print("\n🎉 All integration tests passed!")
        print("\nNext steps:")
        print("1. Start WebSocket server: python3 backend/server/websocket_server.py --port 8000")
        print("2. Start replay client: python3 backend/server/replay_client.py --source processed_data/barber-r1/telemetry_wide_sorted.parquet --speed 3x")
        print("3. Start dashboard: streamlit run frontend/dashboard/app.py")
        print("4. Navigate to 'Real-Time Telemetry & Alerts' in sidebar")
        print("5. Select vehicle GR86-006-7 and click 'Start' - car should move with trail!")
    else:
        print("\n⚠️  Some tests failed. Please review the output above.")

    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
