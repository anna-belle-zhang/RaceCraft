"""
Race Lifecycle Analytics Page - Unified interface for all racing analysis phases
Integrates pre-race, live, post-race, and replay analysis from orchestrator modules
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Dict

import pandas as pd
import streamlit as st

try:
    from src.racing_orchestrator import RacingAnalyticsOrchestrator
except ImportError:
    # Stub implementation for RacingAnalyticsOrchestrator
    class RacingAnalyticsOrchestrator:
        """Stub implementation for future racing orchestrator."""
        def __init__(self):
            self.current_phase = "idle"
            self.current_session = ""

    # st.warning("Racing analytics modules not found. Using stub implementation.")


def initialize_orchestrator() -> RacingAnalyticsOrchestrator:
    """Initialize racing orchestrator singleton in session state"""
    if "orchestrator" not in st.session_state:
        st.session_state.orchestrator = RacingAnalyticsOrchestrator()
    orchestrator = st.session_state.orchestrator
    if not hasattr(orchestrator, "current_phase") or orchestrator.current_phase is None:
        orchestrator.current_phase = "idle"
    if not hasattr(orchestrator, "current_session"):
        orchestrator.current_session = ""
    return orchestrator


def _current_phase(orchestrator) -> str:
    phase = getattr(orchestrator, "current_phase", None)
    if isinstance(phase, str) and phase:
        return phase
    return "idle"


def _current_session(orchestrator) -> str:
    session = getattr(orchestrator, "current_session", "")
    return session or ""


def render_phase_selector(orchestrator) -> str:
    """Render race phase selector"""
    st.markdown("## 🏁 Race Lifecycle")

    phases = {
        "idle": "🔵 Idle",
        "pre-race": "🟡 Pre-Race",
        "live": "🟢 Live",
        "post-race": "🔴 Post-Race",
        "replay": "🔵 Replay",
    }

    col1, col2, col3, col4, col5 = st.columns(5)

    with col1:
        st.metric("Current Phase", _current_phase(orchestrator).upper())

    session_label = _current_session(orchestrator)
    if session_label:
        with col2:
            st.metric("Session", session_label[:20])

    st.divider()

    selected_phase = st.radio(
        "Select analysis phase:",
        options=list(phases.keys()),
        format_func=lambda x: phases[x],
        horizontal=True,
    )

    return selected_phase


def render_pre_race_phase(orchestrator) -> None:
    """Render pre-race analysis phase"""
    st.markdown("## 🟡 Pre-Race Analysis")

    col1, col2 = st.columns([1, 3])

    with col1:
        track_options = [
            "Barber Motorsports Park",
            "Circuit of the Americas",
            "Road America",
            "Sebring International Raceway",
            "Sonoma Raceway",
            "Virginia International Raceway",
        ]
        selected_track = st.selectbox("Select Track:", track_options)
        race_number = st.number_input("Race Number:", min_value=1, max_value=2, value=1)

        if st.button("Load Race Prep", key="load_prep"):
            with st.spinner("Loading race preparation..."):
                result = orchestrator.load_race_prep(selected_track, race_number=race_number)
                st.success(f"Loaded prep for {selected_track}")

    current_phase = _current_phase(orchestrator)
    current_session = _current_session(orchestrator)

    with col2:
        if current_phase == "pre-race":
            st.markdown("### 📋 Race Preparation Status")

            # Get full report
            report = orchestrator.get_full_race_report()

            if report:
                # Display report structure
                col_a, col_b = st.columns(2)

                with col_a:
                    st.markdown(f"""
                    **Track:** {selected_track}
                    **Race:** R{race_number}
                    **Session:** {current_session}
                    """)

                with col_b:
                    export_data = orchestrator.export_for_dashboard(format="json")
                    if export_data:
                        st.download_button(
                            label="📥 Download Report (JSON)",
                            data=export_data if isinstance(export_data, str) else json.dumps(export_data),
                            file_name=f"pre_race_{selected_track.replace(' ', '_')}_r{race_number}.json",
                            mime="application/json"
                        )

    st.divider()

    # Display pre-race analysis if available
    if current_phase == "pre-race":
        try:
            st.markdown("### 📊 Pre-Race Report")

            # Track Analysis
            with st.expander("📍 Track Analysis", expanded=True):
                st.markdown("**Track Characteristics & Telemetry Summary**")
                st.info("Track analysis data would be displayed here based on PreRaceAnalyzer output")

            # Competitor Intelligence
            with st.expander("🏁 Competitor Intelligence", expanded=True):
                st.markdown("**Vehicle Roster & Competitive Metrics**")
                st.info("Competitor intelligence based on historical performance data")

            # Race Prediction
            with st.expander("🎯 Race Outcome Prediction", expanded=True):
                st.markdown("**ML Model Prediction**")
                st.info("Predicted finishing position and competitive gaps")

            # Strategy
            with st.expander("⚡ Race Strategy", expanded=True):
                st.markdown("**Recommended Strategy & Action Items**")
                st.info("Priority actions, risk watchlist, and pacing targets")

        except Exception as e:
            st.error(f"Error loading pre-race analysis: {str(e)}")


def render_live_phase(orchestrator) -> None:
    """Render live race monitoring phase"""
    st.markdown("## 🟢 Live Race Monitoring")
    current_phase = _current_phase(orchestrator)

    col1, col2 = st.columns([1, 3])

    with col1:
        track_options = [
            "Barber Motorsports Park",
            "Circuit of the Americas",
            "Road America",
        ]
        selected_track = st.selectbox("Track (Live):", track_options, key="live_track")
        race_number = st.number_input("Race (Live):", min_value=1, max_value=2, value=1, key="live_race")

        if st.button("Start Live Monitoring", key="start_live"):
            with st.spinner("Starting live race monitoring..."):
                orchestrator.start_live_monitoring(selected_track, race_number=race_number)
                st.success(f"Live monitoring started for {selected_track}")

    with col2:
        if current_phase == "live":
            st.markdown("### 📡 Live Status")

            status = orchestrator.get_live_status()

            if status:
                col_a, col_b, col_c = st.columns(3)

                with col_a:
                    st.metric("Active Vehicles", status.vehicles_active if hasattr(status, 'vehicles_active') else 0)

                with col_b:
                    st.metric("Total Samples", status.total_samples if hasattr(status, 'total_samples') else 0)

                with col_c:
                    st.metric("Data Quality", "95%")  # Placeholder

    st.divider()

    # Live data display
    if current_phase == "live":
        st.markdown("### 📊 Live Race Data")

        # Leaderboard
        with st.expander("🏆 Live Leaderboard", expanded=True):
            st.markdown("**Current Race Standings**")
            # Placeholder leaderboard
            leaderboard_data = {
                "Position": [1, 2, 3, 4, 5],
                "Vehicle ID": ["GR86-001", "GR86-002", "GR86-003", "GR86-004", "GR86-005"],
                "Laps": [25, 25, 24, 24, 24],
                "Best Lap": ["50.23s", "50.45s", "50.67s", "50.89s", "51.01s"],
                "Gap to Lead": ["—", "+0.22s", "+1 Lap", "+1.5 Lap", "+2 Lap"],
            }
            st.dataframe(pd.DataFrame(leaderboard_data), hide_index=True)

        # Data Quality
        with st.expander("✅ Data Quality Validation", expanded=False):
            st.markdown("**Real-time Data Quality Status**")
            st.info("Data quality metrics: Throttle, Brake, Speed, Steering angle validation")

        # Alerts
        with st.expander("⚠️ Race Alerts", expanded=False):
            st.markdown("**System & Performance Alerts**")
            st.warning("No critical alerts at this time")


def render_post_race_phase(orchestrator) -> None:
    """Render post-race analysis phase"""
    st.markdown("## 🔴 Post-Race Analysis")
    current_phase = _current_phase(orchestrator)

    col1, col2 = st.columns([1, 3])

    with col1:
        track_options = [
            "Barber Motorsports Park",
            "Circuit of the Americas",
            "Road America",
        ]
        selected_track = st.selectbox("Track (Analysis):", track_options, key="post_track")
        race_number = st.number_input("Race (Analysis):", min_value=1, max_value=2, value=1, key="post_race")
        vehicle_id = st.text_input("Your Vehicle ID:", value="GR86-040-003")

        if st.button("Analyze Race Results", key="analyze_race"):
            with st.spinner("Analyzing race results..."):
                orchestrator.analyze_race_results(
                    selected_track,
                    race_number=race_number,
                    focus_vehicle_id=vehicle_id
                )
                st.success(f"Analysis complete for {vehicle_id}")

    with col2:
        if current_phase == "post-race":
            st.markdown("### 📈 Post-Race Report")

            report = orchestrator.get_full_race_report()

            if report:
                col_a, col_b = st.columns(2)

                with col_a:
                    st.markdown(f"""
                    **Track:** {selected_track}
                    **Race:** R{race_number}
                    **Vehicle:** {vehicle_id}
                    """)

                with col_b:
                    summary = orchestrator.get_driver_improvement_summary()
                    if summary:
                        st.download_button(
                            label="📥 Download Analysis",
                            data=json.dumps(summary, indent=2),
                            file_name=f"post_race_analysis_{vehicle_id}_{selected_track.replace(' ', '_')}.json",
                            mime="application/json"
                        )

    st.divider()

    # Display post-race analysis sections
    if current_phase == "post-race":
        try:
            st.markdown("### 📊 Performance Analysis")

            # Performance Review
            with st.expander("📋 Performance Summary", expanded=True):
                st.markdown("**Lap-by-Lap Breakdown**")
                st.info("Best lap, average lap, consistency metrics, and segment analysis")

            # Competitive Comparison
            with st.expander("🏁 Competitive Comparison", expanded=True):
                st.markdown("**Comparison vs Top Competitors**")
                st.info("Gap analysis, strengths vs competitors, areas for improvement")

            # Strengths & Weaknesses
            with st.expander("💪 Strengths & Weaknesses", expanded=True):
                st.markdown("**Performance Assessment**")
                strengths_weaknesses = orchestrator.get_driver_improvement_summary()
                if strengths_weaknesses:
                    st.success("Performance assessment generated")
                else:
                    st.info("Detailed performance breakdown")

            # Improvement Plan
            with st.expander("🎯 Improvement Plan", expanded=True):
                st.markdown("**Recommended Improvements & Training**")
                st.info("Specific recommendations for skill development and setup optimization")

        except Exception as e:
            st.error(f"Error loading post-race analysis: {str(e)}")


def render_replay_phase(orchestrator) -> None:
    """Render replay analysis phase"""
    st.markdown("## 🔵 Replay & Deep Analysis")
    current_phase = _current_phase(orchestrator)

    col1, col2 = st.columns([1, 3])

    with col1:
        track_options = [
            "Barber Motorsports Park",
            "Circuit of the Americas",
            "Road America",
        ]
        selected_track = st.selectbox("Track (Replay):", track_options, key="replay_track")
        race_number = st.number_input("Race (Replay):", min_value=1, max_value=2, value=1, key="replay_race")
        vehicle_id = st.text_input("Vehicle (Replay):", value="GR86-040-003", key="replay_vehicle")
        timestamp = st.slider("Timestamp (seconds):", min_value=0, max_value=2000, step=10, value=0)

        if st.button("Load Replay", key="load_replay"):
            with st.spinner("Loading replay data..."):
                orchestrator.load_race_replay(
                    selected_track,
                    race_number=race_number,
                    vehicle_id=vehicle_id,
                    timestamp=timestamp
                )
                st.success(f"Replay loaded for {vehicle_id} at {timestamp}s")

    with col2:
        if current_phase == "replay":
            st.markdown("### 📽️ Replay Status")

            replay_data = orchestrator.get_race_replay()

            if replay_data:
                st.markdown(f"""
                **Track:** {selected_track}
                **Vehicle:** {vehicle_id}
                **Timestamp:** {timestamp}s
                """)

    st.divider()

    # Replay analysis sections
    if current_phase == "replay":
        try:
            st.markdown("### 📊 Telemetry Analysis")

            # Moment Analysis
            with st.expander("📍 Moment Analysis (Throttle, Brake, Steering)", expanded=True):
                st.markdown("**Detailed inputs at selected timestamp**")
                st.info("Live telemetry breakdown: throttle position, brake pressure, steering angle")

            # Decision Points
            with st.expander("⚡ Decision Points Identification", expanded=True):
                st.markdown("**Critical Race Moments**")
                st.info("Turn-in points, throttle application zones, braking events analysis")

            # Performance Comparison
            with st.expander("🏎️ vs Competitor Comparison", expanded=True):
                st.markdown("**Head-to-Head Telemetry**")
                st.info("Input comparison with fastest competitor at same location")

            # Skill Metrics
            with st.expander("🎯 Skill Metrics", expanded=True):
                st.markdown("**Driver Performance Indicators**")
                st.info("Smooth inputs, throttle aggression, braking confidence, consistency")

            # Annotations
            with st.expander("📝 Replay Annotations", expanded=True):
                st.markdown("**Visual Markers for Visualization**")
                st.info("Generated annotations for video replay overlay")

        except Exception as e:
            st.error(f"Error loading replay analysis: {str(e)}")


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    """Main render function"""

    st.title("🏁 Race Lifecycle Analytics")
    st.markdown("""
    Complete racing analysis system integrating pre-race prep, live monitoring,
    post-race analysis, and replay deep-dive for continuous improvement.
    """)

    # Initialize orchestrator
    if RacingAnalyticsOrchestrator is None:
        st.error("Racing orchestrator module not available. Please ensure src/racing_orchestrator.py is properly configured.")
        return

    orchestrator = initialize_orchestrator()

    # Phase selector
    selected_phase = render_phase_selector(orchestrator)

    st.divider()

    # Render appropriate phase
    orchestrator.current_phase = selected_phase

    if selected_phase == "pre-race":
        render_pre_race_phase(orchestrator)
    elif selected_phase == "live":
        render_live_phase(orchestrator)
    elif selected_phase == "post-race":
        render_post_race_phase(orchestrator)
    elif selected_phase == "replay":
        render_replay_phase(orchestrator)
    else:
        st.markdown("""
        ### 🔵 System Idle
        Select a race phase above to begin analysis.

        **Workflow:**
        1. **Pre-Race** - Analyze track, prepare strategy
        2. **Live** - Monitor real-time race data
        3. **Post-Race** - Review performance and improvements
        4. **Replay** - Deep-dive technical analysis
        """)

    st.divider()

    # System info
    st.markdown("### ℹ️ System Information")
    col_info1, col_info2, col_info3 = st.columns(3)

    with col_info1:
        st.metric("Current Phase", _current_phase(orchestrator).upper())

    with col_info2:
        session_label = _current_session(orchestrator)
        st.metric("Active Session", session_label[:30] if session_label else "None")

    with col_info3:
        st.metric("Cache Status", "Ready" if orchestrator else "Initializing")


if __name__ == "__main__":
    render()
