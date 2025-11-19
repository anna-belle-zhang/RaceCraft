import streamlit as st

import sys
from pathlib import Path

# Load environment variables (required for Azure OpenAI)
from dotenv import load_dotenv
_REPO_ROOT = Path(__file__).parent.parent.parent
load_dotenv(_REPO_ROOT / ".env")

_FILE_PATH = Path(__file__).resolve()
_PROJECT_ROOT = next((p.parent for p in _FILE_PATH.parents if p.name == 'dashboard'), _FILE_PATH.parents[1])
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


from dashboard.app_state import load_cached_metrics, render_sidebar
from dashboard.sections import (
    ai_coach,
    comparisons,
    driver_improvement_embed,
    race_analysis,
    track_position_replay_embed,
)


def main() -> None:
    st.set_page_config(page_title="Post-race Review", layout="wide")
    render_sidebar()

    with st.spinner("Loading analytics caches..."):
        metrics = load_cached_metrics()

    st.title("Post-race Review")
    st.caption("Analyze race pace, compare drivers, and dive into lap-by-lap coaching moments after the chequered flag.")

    tabs = st.tabs(
        [
            "AI Coach",
            "Race Analysis",
            "Comparisons",
            "Driver Improvement Dashboard",
            "Track Position Replay",
        ]
    )

    with tabs[0]:
        ai_coach.render_post_race_coach(metrics)
    with tabs[1]:
        race_analysis.render(metrics)
    with tabs[2]:
        comparisons.render(metrics)
    with tabs[3]:
        driver_improvement_embed.render(metrics)
    with tabs[4]:
        track_position_replay_embed.render(metrics)


if __name__ == "__main__":
    main()
