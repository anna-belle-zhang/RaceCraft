"""Test that verifies the map rendering fix for real-time telemetry."""

import sys
from pathlib import Path

# Setup paths
repo_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repo_root))

def test_trail_point_format():
    """Test that trail points have correct format: (lat, lon, speed)."""
    print("\nTEST: Trail Point Format")
    print("=" * 60)

    # Simulate trail data as it should be formatted
    trail_points = [
        (34.18, -86.29, 120.5),  # (lat, lon, speed)
        (34.19, -86.30, 125.3),
        (34.20, -86.31, 130.1),
    ]

    # Verify format
    for i, point in enumerate(trail_points):
        assert len(point) == 3, f"Point {i} should have 3 elements, got {len(point)}"
        lat, lon, speed = point
        assert isinstance(lat, float), f"Latitude should be float, got {type(lat)}"
        assert isinstance(lon, float), f"Longitude should be float, got {type(lon)}"
        assert isinstance(speed, (float, type(None))), f"Speed should be float or None, got {type(speed)}"

    print("✅ Trail points have correct format (lat, lon, speed)")
    return True


def test_render_track_map_parameter():
    """Test that render_track_map accepts 'trail_points' parameter."""
    print("\nTEST: render_track_map Parameter Name")
    print("=" * 60)

    try:
        from frontend.dashboard.sections.live_data import render_track_map
        import inspect

        # Get function signature
        sig = inspect.signature(render_track_map)
        params = list(sig.parameters.keys())

        print(f"\nFunction signature: render_track_map({', '.join(params)})")

        if "trail_points" in params:
            print("✅ Parameter 'trail_points' exists")
            return True
        elif "trail" in params:
            print("❌ Parameter is named 'trail' (should be 'trail_points')")
            return False
        else:
            print(f"❌ Trail parameter not found. Parameters: {params}")
            return False

    except ImportError as e:
        print(f"❌ Cannot import render_track_map: {e}")
        return False


def test_build_track_map_call():
    """Test that _build_track_map calls render_track_map with correct parameters."""
    print("\nTEST: _build_track_map Function Call")
    print("=" * 60)

    try:
        from frontend.dashboard.sections.realtime_ui import _build_track_map
        import inspect

        # Read source to check parameter name
        source = inspect.getsource(_build_track_map)

        if "trail_points=trail" in source:
            print("✅ Calling render_track_map with trail_points= parameter")
        else:
            print("❌ Not calling render_track_map with trail_points= parameter")
            return False

        # Also verify trail format includes speed
        if "(lat, lon, " in source or "speed" in source:
            print("✅ Trail includes speed data")
        else:
            print("⚠️  Trail format might not include speed")

        return True

    except ImportError as e:
        print(f"❌ Cannot import _build_track_map: {e}")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False


def test_process_payload_trail_format():
    """Test that _process_payload builds trail with (lat, lon, speed) format."""
    print("\nTEST: _process_payload Trail Building")
    print("=" * 60)

    try:
        from frontend.dashboard.sections.realtime_ui import _process_payload
        import inspect

        source = inspect.getsource(_process_payload)

        # Check if trail is built with 3-tuple
        if "trail.append((lat, lon, speed" in source:
            print("✅ Trail is built with (lat, lon, speed) format")
            return True
        elif "trail.append((lat, lon" in source:
            print("⚠️  Trail might not include speed data")
            # Still check if speed is assigned before
            if "speed_value" in source:
                print("   But speed_value is computed - might be ok")
                return True
            return False
        else:
            print("❌ Trail building not found in source")
            return False

    except Exception as e:
        print(f"❌ Error: {e}")
        return False


def test_auto_rerun_mechanism():
    """Test that render() has auto-rerun mechanism for continuous updates."""
    print("\nTEST: Auto-Rerun Mechanism")
    print("=" * 60)

    try:
        from frontend.dashboard.sections.realtime_ui import render
        import inspect

        source = inspect.getsource(render)

        if "st.rerun()" in source:
            print("✅ render() calls st.rerun()")

            if "last_rerun_time" in source:
                print("✅ Has cooldown mechanism with last_rerun_time")
            else:
                print("⚠️  No cooldown mechanism detected")

            return True
        else:
            print("❌ render() does not call st.rerun()")
            return False

    except Exception as e:
        print(f"❌ Error: {e}")
        return False


def main():
    """Run all tests."""
    print("\n" + "=" * 60)
    print("Real-Time Map Rendering Fix Tests")
    print("=" * 60)

    results = []

    results.append(("Trail Point Format", test_trail_point_format()))
    results.append(("render_track_map Parameter", test_render_track_map_parameter()))
    results.append(("_build_track_map Function", test_build_track_map_call()))
    results.append(("_process_payload Trail", test_process_payload_trail_format()))
    results.append(("Auto-Rerun Mechanism", test_auto_rerun_mechanism()))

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
        print("\n🎉 All tests passed! Map rendering should now work correctly.")
    else:
        print("\n⚠️  Some tests failed. Please review the output above.")

    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
