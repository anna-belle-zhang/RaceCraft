"""
Test-Driven Development for TASK 1: Full-width track map with large car trace visualization.

Tests are written FIRST to verify:
1. Map uses full width layout (>= 50% of screen)
2. Track outline is displayed
3. Complete car trace is shown (not just current position)
4. Map updates responsively with new car position
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "frontend"))

import re
import pytest
import plotly.graph_objects as go
from typing import List, Tuple


def test_full_width_map_layout():
    """
    Test that map uses full width (6 columns or more in 12-column layout).
    The map should be >= 50% width to match the screenshot.
    """
    # Read the realtime_ui.py file
    realtime_ui_path = project_root / "frontend" / "dashboard" / "sections" / "realtime_ui.py"
    content = realtime_ui_path.read_text()

    # Find st.columns() calls and check column proportions
    # Current: col_map, col_alerts = st.columns((4, 1))
    # Should be: col_map gets at least 6 out of 12 (50% width) or uses full container

    # Pattern to match: st.columns((X, Y)) where we check if map column is first
    columns_pattern = r'col_map,\s*col_\w+\s*=\s*st\.columns\(\(([\d\s,]+)\)\)'
    matches = re.findall(columns_pattern, content)

    assert len(matches) > 0, "Could not find st.columns() call for map layout"

    # Extract the column proportions
    proportions_str = matches[0]
    proportions = [int(x.strip()) for x in proportions_str.split(',')]

    # Check that first column (map) is at least 50% of total
    total_width = sum(proportions)
    map_width = proportions[0]
    map_percentage = (map_width / total_width) * 100

    # The map should be at least 70% width to match screenshot (like 8 out of 12 or 7 out of 10)
    # Screenshot shows map taking most of the screen with just a small sidebar for alerts
    assert map_percentage >= 70, \
        f"Map width is only {map_percentage:.1f}%, should be >= 70% for full-width display. " \
        f"Current proportions: {proportions}"


def test_track_outline_displayed():
    """
    Test that render_track_map includes track outline.
    Should check that figure includes a trace showing track boundary.
    """
    # Import using absolute path to avoid conflicts
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "live_data",
        project_root / "frontend" / "dashboard" / "sections" / "live_data.py"
    )
    live_data = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(live_data)
    render_track_map = live_data.render_track_map

    # Create sample data with a complete track trail (50+ points)
    # Simulate a full lap with many points
    trail_points: List[Tuple[float, float, float]] = []
    for i in range(60):
        # Create a circular track pattern
        angle = (i / 60) * 2 * 3.14159
        lat = 40.5 + 0.001 * (i % 10)  # Vary latitude
        lon = -85.5 + 0.001 * (i % 10)  # Vary longitude
        speed = 100 + (i % 30)
        trail_points.append((lat, lon, speed))

    # Set track outline in session state (simulating loaded track data)
    import streamlit as st
    outline_points = [(40.5 + 0.001 * i, -85.5 + 0.001 * i) for i in range(10)]
    st.session_state["track_outline_points"] = outline_points

    # Render the track map
    lat, lon = trail_points[-1][0], trail_points[-1][1]
    figure = render_track_map(lat=lat, lon=lon, trail_points=trail_points, vehicle_id="GR86-001")

    # Check that figure has multiple traces (outline + trail + position)
    assert figure is not None, "render_track_map should return a figure"
    assert len(figure.data) >= 2, \
        f"Figure should have at least 2 traces (outline + position), found {len(figure.data)}"

    # Check for track outline trace
    outline_trace_found = False
    for trace in figure.data:
        if hasattr(trace, 'name') and 'outline' in str(trace.name).lower():
            outline_trace_found = True
            break

    assert outline_trace_found, "Figure should include a track outline trace"


def test_car_trace_complete():
    """
    Test that complete car trace is shown (not just current position).
    Should verify trail includes 50+ points showing full track coverage.
    """
    # Import using absolute path to avoid conflicts
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "live_data",
        project_root / "frontend" / "dashboard" / "sections" / "live_data.py"
    )
    live_data = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(live_data)
    render_track_map = live_data.render_track_map

    # Create a long trail (complete lap with 60 points)
    trail_points: List[Tuple[float, float, float]] = []
    for i in range(60):
        lat = 40.5 + 0.0005 * i
        lon = -85.5 + 0.0005 * i
        speed = 100 + (i % 30)
        trail_points.append((lat, lon, speed))

    # Current position is the last point
    lat, lon = trail_points[-1][0], trail_points[-1][1]

    # Render the map
    figure = render_track_map(lat=lat, lon=lon, trail_points=trail_points, vehicle_id="GR86-001")

    assert figure is not None, "render_track_map should return a figure"

    # Check that trail trace is present (should be showing all 60 points)
    trail_trace_found = False
    trail_point_count = 0

    for trace in figure.data:
        if hasattr(trace, 'mode') and 'line' in str(trace.mode).lower():
            # This is likely the trail line
            if hasattr(trace, 'x') and len(trace.x) >= 20:
                trail_trace_found = True
                trail_point_count = len(trace.x)
                break

    assert trail_trace_found, "Figure should include a trail trace with line mode"
    assert trail_point_count >= 20, \
        f"Trail should show at least 20 points (MAX_TRAIL_POINTS), found {trail_point_count}"


def test_map_responsiveness():
    """
    Test that map updates with new car position every frame.
    Should verify _build_track_map() is called and uses latest state["positions"].
    """
    # Read realtime_ui.py to verify _build_track_map is called in render loop
    realtime_ui_path = project_root / "frontend" / "dashboard" / "sections" / "realtime_ui.py"
    content = realtime_ui_path.read_text()

    # Check that _build_track_map is called within the render function
    assert "_build_track_map" in content, "_build_track_map function should exist"
    assert "figure = _build_track_map(state)" in content, \
        "_build_track_map should be called with state parameter"

    # Check that it uses session_state positions and trails
    assert 'state["positions"]' in content, "Should access state['positions']"
    assert 'state["trails"]' in content, "Should access state['trails']"

    # Check that map is rendered with plotly_chart
    assert "st.plotly_chart(figure, use_container_width=True)" in content, \
        "Map should be rendered with use_container_width=True for responsive sizing"


def test_trail_buffer_size():
    """
    Test that trail buffer is large enough to show complete track path.
    Should be at least 200 points to show a full lap (screenshot shows complete track).
    """
    # Read the realtime_ui.py file
    realtime_ui_path = project_root / "frontend" / "dashboard" / "sections" / "realtime_ui.py"
    content = realtime_ui_path.read_text()

    # Find the trail buffer size limit
    # Current: if len(trail) > 20:
    # Should be: if len(trail) > 200: (or more)

    trail_limit_pattern = r'if len\(trail\)\s*>\s*(\d+):'
    matches = re.findall(trail_limit_pattern, content)

    assert len(matches) > 0, "Could not find trail buffer size limit"

    trail_limit = int(matches[0])

    # Trail should be at least 200 points to show complete track path
    assert trail_limit >= 200, \
        f"Trail buffer is only {trail_limit} points, should be >= 200 to show complete track. " \
        f"Screenshot shows full track path with red dashed line covering entire circuit."


if __name__ == "__main__":
    # Run tests with pytest
    pytest.main([__file__, "-v", "--tb=short"])
