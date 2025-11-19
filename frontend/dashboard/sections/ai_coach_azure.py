"""
RaceCraft AI Coach UI - Streamlit Component

Key Functions:
- render_ai_coach_chat() - Main UI component
- get_driver_telemetry_summary() - Extract driver context
"""

import sys
import os
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "backend"))

import streamlit as st
import pandas as pd
from typing import Optional, Dict, Any

try:
    from ai_coach import create_coach
except ImportError:
    st.error("AI Coach module not found.")


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def get_driver_telemetry_summary(driver_id: str, lap_metrics_df: pd.DataFrame) -> Dict[str, Any]:
    """Extract driver telemetry data for AI context."""
    driver_data = lap_metrics_df[lap_metrics_df['vehicle_id'] == driver_id]

    if driver_data.empty:
        return {}

    return {
        "vehicle_id": driver_id,
        "races_completed": len(driver_data['session_id'].unique()),
        "best_lap_time": driver_data['avg_lap_s'].min(),
        "avg_lap_time": driver_data['avg_lap_s'].mean(),
        "consistency_score": 100 - (driver_data['lap_std_pct'].mean() or 0),
        "throttle_mean": driver_data['throttle_pct_mean'].mean(),
        "brake_mean": driver_data['brake_pct_mean'].mean(),
        "brake_fade_count": (driver_data.get('brake_fade_flag', 0) == 1).sum(),
        "throttle_spike_count": (driver_data.get('throttle_spike_flag', 0) == 1).sum(),
        "rpm_drop_count": (driver_data.get('rpm_drop_flag', 0) == 1).sum(),
        "pace_delta": driver_data['avg_lap_s'].mean() - driver_data['avg_lap_s'].min(),
    }


# ============================================================================
# MAIN UI COMPONENT
# ============================================================================

def render_ai_coach_chat(
    lap_metrics_df: Optional[pd.DataFrame] = None,
    selected_driver: Optional[str] = None
) -> None:
    """
    Render AI Coach chat interface.

    Args:
        lap_metrics_df: DataFrame with lap metrics
        selected_driver: Selected driver ID
    """

    st.header("🤖 RaceCraft AI Coach")
    st.markdown("Ask your personal AI coach for technique coaching, strategy, and improvement plans.")

    # Check Azure OpenAI configuration
    if not os.getenv("AZURE_OPENAI_KEY"):
        st.warning("⚠️ Azure OpenAI not configured. Set AZURE_OPENAI_KEY environment variable.")
        return

    # Initialize session state
    if "coach" not in st.session_state:
        try:
            st.session_state.coach = create_coach()
            st.session_state.messages = []
        except Exception as e:
            st.error(f"Failed to initialize AI Coach: {str(e)}")
            return

    coach = st.session_state.coach

    # Sidebar: Driver selection
    with st.sidebar:
        st.subheader("Coach Context")

        if lap_metrics_df is not None and not lap_metrics_df.empty:
            drivers = sorted(lap_metrics_df['vehicle_id'].unique())
            selected = st.selectbox(
                "Select Driver",
                drivers,
                index=drivers.index(selected_driver) if selected_driver in drivers else 0
            )

            if selected:
                telemetry = get_driver_telemetry_summary(selected, lap_metrics_df)
                if telemetry:
                    st.metric("Best Lap", f"{telemetry['best_lap_time']:.2f}s")
                    st.metric("Consistency", f"{telemetry['consistency_score']:.1f}%")
                    st.session_state.coach_driver_data = telemetry
        else:
            st.info("Load race data to enable telemetry context")
            st.session_state.coach_driver_data = None

        # Control buttons
        col1, col2 = st.columns(2)
        with col1:
            if st.button("🔄 Clear"):
                coach.clear_history()
                st.session_state.messages = []
                st.rerun()
        with col2:
            if st.button("💾 Save"):
                try:
                    filepath = f"coach_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.json"
                    coach.save_conversation(filepath)
                    st.success(f"Saved to {filepath}")
                except Exception as e:
                    st.error(f"Save failed: {str(e)}")

    # Display chat history
    st.subheader("Conversation")
    for message in st.session_state.messages:
        if message["role"] == "user":
            with st.chat_message("user"):
                st.write(message["content"])
        else:
            with st.chat_message("assistant", avatar="🤖"):
                st.write(message["content"])

    # Chat input
    user_input = st.chat_input("Ask your coach a question...")

    if user_input:
        # Display user message
        with st.chat_message("user"):
            st.write(user_input)

        # Get coach response
        driver_data = getattr(st.session_state, "coach_driver_data", None)

        with st.chat_message("assistant", avatar="🤖"):
            message_placeholder = st.empty()
            full_response = ""

            try:
                for token in coach.chat_stream(user_input, driver_data):
                    full_response += token
                    message_placeholder.write(full_response + "▌")

                message_placeholder.write(full_response)

                # Store in history
                st.session_state.messages.append({"role": "user", "content": user_input})
                st.session_state.messages.append({"role": "assistant", "content": full_response})

            except Exception as e:
                error_msg = f"❌ Error: {str(e)}"
                message_placeholder.error(error_msg)
                st.session_state.messages.append({"role": "user", "content": user_input})
                st.session_state.messages.append({"role": "assistant", "content": error_msg})

    # Quick info tabs
    st.divider()
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("💡 Tips")
        st.markdown("""
        - Ask about technique: "How do I improve throttle control?"
        - Request coaching: "Create a practice plan for me"
        - Get feedback: "What am I doing wrong here?"
        - Track progress: "How have I improved since last race?"
        """)

    with col2:
        st.subheader("🎯 Coaching Focus")
        st.markdown("""
        **Throttle Control** - Smooth modulation for traction

        **Braking Technique** - Trail braking & consistency

        **Steering Precision** - Smooth inputs through corners

        **Race Craft** - Consistency over raw pace
        """)
