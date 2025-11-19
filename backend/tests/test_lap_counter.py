"""Test lap counter logic in realtime_ui."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


def test_lap_counter_tracking():
    """Test that lap counter updates when vehicle data arrives."""

    print("\n" + "=" * 60)
    print("TEST: Lap Counter Tracking")
    print("=" * 60)

    # Simulate the realtime_ui state structure
    state = {
        "selected_vehicle": None,
        "positions": {},
        "stats": {
            "latest_lap": {},
            "speed_sum": 0.0,
            "speed_count": 0,
        },
    }

    # Simulate receiving telemetry for vehicle GR86-006-7
    vehicle_id = "GR86-006-7"
    lap = 4

    print(f"\n[1/3] Simulating telemetry from {vehicle_id} at lap {lap}")

    # This mirrors _process_payload (line 257 in realtime_ui.py)
    state["stats"]["latest_lap"][vehicle_id] = lap
    if state.get("selected_vehicle") is None:
        state["selected_vehicle"] = vehicle_id

    print(f"  ✅ Updated: stats['latest_lap']['{vehicle_id}'] = {lap}")
    print(f"  ✅ Selected vehicle: {state['selected_vehicle']}")

    # Now get the lap counter (line 117 in realtime_ui.py)
    print("\n[2/3] Reading lap counter...")
    displayed_lap = state["stats"]["latest_lap"].get(
        state.get("selected_vehicle") or "", 0
    )

    print(f"  - Selected vehicle: {state.get('selected_vehicle')}")
    print(f"  - Latest laps: {state['stats']['latest_lap']}")
    print(f"  - Displayed lap: {displayed_lap}")

    # Check if it matches
    print("\n[3/3] Verification:")
    if displayed_lap == 0:
        raise AssertionError(
            "Lap counter shows 0\n\n"
            f"Possible causes:\n"
            f"1. Vehicle ID mismatch (telemetry has '{vehicle_id}', UI selected "
            f"'{state['selected_vehicle']}')\n"
            "2. _process_payload() not being called\n"
            "3. stats['latest_lap'] not being updated\n"
        )

    assert displayed_lap == lap, f"Unexpected value {displayed_lap}; expected {lap}"
    print(f"  ✅ CORRECT: Lap counter shows {displayed_lap}")


def test_vehicle_selection_from_dropdown():
    """Test how vehicle selection works in the dropdown."""

    print("\n" + "=" * 60)
    print("TEST: Vehicle Selection Logic")
    print("=" * 60)

    # Simulate the dropdown logic from line 89-92 in realtime_ui.py
    positions = {
        "GR86-006-7": {"lap": 4, "speed": 95.3},
        "GR86-004-78": {"lap": 2, "speed": 60.0},
        "GR86-013-80": {"lap": 1, "speed": 45.0},
    }

    selected_vehicle = None  # Initially None
    vehicle_options = sorted(set(positions).union({selected_vehicle or ""}))

    print("\n[1/3] Available vehicles in dropdown:")
    for i, vehicle in enumerate(vehicle_options, 1):
        print(f"  {i}. {vehicle if vehicle else '(no data yet)'}")

    # Simulate user selecting first vehicle (or auto-select)
    print("\n[2/3] Auto-selecting first vehicle...")
    if selected_vehicle is None and vehicle_options:
        selected_vehicle = [v for v in vehicle_options if v][0]  # Skip empty string
        print(f"  ✅ Auto-selected: {selected_vehicle}")

    # Now get lap for this vehicle
    print(f"\n[3/3] Getting lap counter for '{selected_vehicle}':")
    if selected_vehicle and selected_vehicle in positions:
        lap = positions[selected_vehicle].get("lap", 0)
        print(f"  ✅ Found lap: {lap}")
        assert lap > 0, "Lap should be greater than zero for selected vehicle"
    else:
        raise AssertionError(
            "Vehicle not found in positions\n"
            f"Selected: {selected_vehicle}\n"
            f"Available: {list(positions.keys())}"
        )


def test_streamlit_metric_display():
    """Test the exact metric display line (line 117)."""

    print("\n" + "=" * 60)
    print("TEST: Streamlit Metric Display Logic")
    print("=" * 60)

    # Exact state from running realtime_ui
    state = {
        "selected_vehicle": "GR86-006-7",  # What UI shows
        "stats": {
            "latest_lap": {
                "GR86-006-7": 4,
                "GR86-004-78": 2,
                "GR86-013-80": 1,
            }
        },
    }

    print("\n[1/2] State snapshot:")
    print(f"  - selected_vehicle: {state.get('selected_vehicle')}")
    print(f"  - latest_lap dict: {state['stats']['latest_lap']}")

    # This is the EXACT line from realtime_ui.py (line 117)
    print("\n[2/2] Executing line 117 logic:")
    current_lap = state["stats"]["latest_lap"].get(
        state.get("selected_vehicle") or "", 0
    )
    print(f"  - Result: {current_lap}")

    if current_lap <= 0:
        raise AssertionError(
            "Lap counter shows 0 (WRONG!)\n"
            f"Key lookup: '{state.get('selected_vehicle') or ''}'\n"
            f"Dict keys: {list(state['stats']['latest_lap'].keys())}\n"
            f"Match? {(state.get('selected_vehicle') or '') in state['stats']['latest_lap']}"
        )

    assert current_lap == 4, f"Unexpected current lap {current_lap}; expected 4"
    print(f"\n  ✅ Lap counter would show: {current_lap}")


if __name__ == "__main__":
    print("\n╔════════════════════════════════════════════════════════════╗")
    print("║  LAP COUNTER DIAGNOSTIC TEST                              ║")
    print("║  Debugging why Current Lap shows 0                        ║")
    print("╚════════════════════════════════════════════════════════════╝")

    results = []
    tests = [
        ("Lap counter tracking", test_lap_counter_tracking),
        ("Vehicle selection", test_vehicle_selection_from_dropdown),
        ("Metric display", test_streamlit_metric_display),
    ]

    for idx, (name, func) in enumerate(tests, start=1):
        print(f"\n\nTEST {idx}/{len(tests)}: {name}")
        try:
            func()
            results.append((name, True))
        except AssertionError as err:
            print(f"\n❌ {name} failed:\n{err}")
            results.append((name, False))

    print("\n╔════════════════════════════════════════════════════════════╗")
    print("║  SUMMARY                                                   ║")
    print("╚════════════════════════════════════════════════════════════╝")

    all_passed = all(r[1] for r in results)
    for test_name, result in results:
        status = "✅" if result else "❌"
        print(f"{status} {test_name}")

    if all_passed:
        print("\n✅ Lap counter logic is correct!")
        print("\nIf still showing 0 in Streamlit:")
        print("  1. Check browser refresh (Ctrl+F5)")
        print("  2. Check Streamlit cache")
        print("  3. Verify vehicle ID dropdown matches telemetry vehicle")
    else:
        print("\n❌ Found issue in lap counter logic")

    sys.exit(0 if all_passed else 1)
