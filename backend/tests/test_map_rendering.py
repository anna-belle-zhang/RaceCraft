"""Test to debug map rendering issues."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


def test_track_map_function_exists():
    """Test that render_track_map function exists and can be called."""

    print("\n" + "=" * 60)
    print("TEST: Track Map Rendering")
    print("=" * 60)

    try:
        from frontend.dashboard.sections.live_data import render_track_map

        print("\n✅ render_track_map function exists")
    except ImportError as e:
        print(f"\n❌ Cannot import render_track_map: {e}")
        return False

    # Test if function can be called with sample data
    print("\nTesting with sample car position data...")

    try:
        # Sample data matching what server sends
        lat = 33.8786
        lon = -86.4565
        speed = 95.3
        trail = [(33.8786, -86.4565), (33.8785, -86.4564)]
        vehicle_id = "GR86-006-7"

        print(f"  - Vehicle: {vehicle_id}")
        print(f"  - Position: {lat}, {lon}")
        print(f"  - Speed: {speed} km/h")
        print(f"  - Trail points: {len(trail)}")

        # Try calling render_track_map
        print("\nCalling render_track_map()...")
        render_track_map(lat, lon, trail, vehicle_id)

        print("✅ render_track_map() executed without error")
        return True

    except Exception as e:
        print(f"\n❌ Error calling render_track_map: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_realtime_ui_calls_track_map():
    """Test that realtime_ui is calling the track map function."""

    print("\n" + "=" * 60)
    print("TEST: Real-Time UI Map Integration")
    print("=" * 60)

    # Read realtime_ui.py to check if it calls render_track_map
    realtime_ui_path = Path("/mnt/e/A/Carrace/frontend/dashboard/sections/realtime_ui.py")

    if not realtime_ui_path.exists():
        print(f"\n❌ Cannot find {realtime_ui_path}")
        return False

    content = realtime_ui_path.read_text()

    # Check for key map functions
    checks = {
        "render_track_map called": "render_track_map" in content,
        "update_vehicle_position called": "update_vehicle_position" in content,
        "st.plotly_chart for map": "st.plotly_chart" in content,
        "WebSocket message handling": "websocket" in content.lower()
        or "message" in content.lower(),
        "Vehicle position tracking": "latitude" in content or "lat" in content,
    }

    print("\nrealtime_ui.py checks:")
    all_good = True
    for check, result in checks.items():
        status = "✅" if result else "❌"
        print(f"  {status} {check}")
        if not result:
            all_good = False

    return all_good


def test_live_data_render_track_map():
    """Test that live_data.render_track_map has correct implementation."""

    print("\n" + "=" * 60)
    print("TEST: live_data.render_track_map Implementation")
    print("=" * 60)

    try:
        import inspect
        from frontend.dashboard.sections.live_data import render_track_map

        # Get function signature
        sig = inspect.signature(render_track_map)
        params = list(sig.parameters.keys())

        print(f"\nFunction signature: render_track_map({', '.join(params)})")

        # Check required parameters
        required_params = ["lat", "lon", "trail", "vehicle_id"]

        for param in required_params:
            if param in params:
                print(f"  ✅ Has parameter: {param}")
            else:
                print(f"  ❌ Missing parameter: {param}")

        # Get function source to check implementation
        source = inspect.getsource(render_track_map)

        implementation_checks = {
            "Uses Plotly": "plotly" in source.lower() or "go." in source,
            "Creates scatter plot": "scatter" in source.lower(),
            "Returns figure": "return" in source,
            "Has latitude/longitude fields": "lat" in source and "lon" in source,
            "Updates map with new position": "update" in source.lower(),
        }

        print("\nImplementation checks:")
        all_good = True
        for check, result in implementation_checks.items():
            status = "✅" if result else "⚠️"
            print(f"  {status} {check}")
            if not result:
                all_good = False

        return all_good

    except Exception as e:
        print(f"\n❌ Error analyzing render_track_map: {e}")
        return False


if __name__ == "__main__":
    print("\n╔════════════════════════════════════════════════════════════╗")
    print("║  MAP RENDERING DIAGNOSTIC TEST                            ║")
    print("║  Debugging why car position isn't showing on map           ║")
    print("╚════════════════════════════════════════════════════════════╝")

    results = []

    # Test 1: Function exists
    print("\n\nTEST 1: Map Function Existence")
    result1 = test_track_map_function_exists()
    results.append(("Map function exists", result1))

    # Test 2: Integration
    print("\n\nTEST 2: Real-Time UI Integration")
    result2 = test_realtime_ui_calls_track_map()
    results.append(("UI calls map function", result2))

    # Test 3: Implementation
    print("\n\nTEST 3: render_track_map Implementation")
    result3 = test_live_data_render_track_map()
    results.append(("Function implementation", result3))

    # Summary
    print("\n╔════════════════════════════════════════════════════════════╗")
    print("║  SUMMARY                                                   ║")
    print("╚════════════════════════════════════════════════════════════╝")

    all_passed = True
    for test_name, result in results:
        status = "✅" if result else "❌"
        print(f"{status} {test_name}")
        if not result:
            all_passed = False

    if all_passed:
        print("\n✅ All map rendering code is present!")
        print("\nNext steps if car still not moving:")
        print("  1. Check Streamlit session_state for vehicle tracking")
        print("  2. Verify vehicle_id matches between server and UI")
        print("  3. Check if st.plotly_chart() is being called with data")
        print("  4. Inspect browser console for JavaScript errors")
    else:
        print("\n❌ Found issues in map rendering code")
        print("   See failures above for details")

    sys.exit(0 if all_passed else 1)
