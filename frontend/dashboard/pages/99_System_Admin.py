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
from dashboard.sections import processing_status


def main() -> None:
    st.set_page_config(page_title="System Admin Console", layout="wide")
    render_sidebar()

    with st.spinner("Loading analytics caches..."):
        metrics = load_cached_metrics()

    st.title("System Admin Console")
    st.caption("Monitor data quality, import new race sessions, and review historical processing.")
    processing_status.render(metrics)


if __name__ == "__main__":
    main()
