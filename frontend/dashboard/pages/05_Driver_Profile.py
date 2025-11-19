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
from dashboard.sections import ai_coach, driver_profile


def main() -> None:
    st.set_page_config(page_title="Driver Profile", layout="wide")
    render_sidebar()

    with st.spinner("Loading analytics caches..."):
        metrics = load_cached_metrics()

    st.title("Driver Profile")
    st.caption("📊 Track your season-long development with stats, charts, and AI-powered coaching. **Pro tip:** Start with the AI Coach tab for personalized roadmap!")

    # Render and get selected vehicle for hero section
    selected_vehicle = driver_profile.render(metrics)

    # Provide quick help for the AI Coach module
    with st.expander("💡 About AI Coach - See personalized development roadmap"):
        st.markdown(
            "The AI Coach tab surfaces targeted feedback across pace, consistency, "
            "and issue management so you can build a personalized development plan."
        )


if __name__ == "__main__":
    main()
