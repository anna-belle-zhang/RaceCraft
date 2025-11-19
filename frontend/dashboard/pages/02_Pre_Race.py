import streamlit as st
import logging

import sys
from pathlib import Path

# Load environment variables (required for Azure OpenAI)
from dotenv import load_dotenv
_REPO_ROOT = Path(__file__).parent.parent.parent
_ENV_PATH = _REPO_ROOT / ".env"

# DEBUG: Log the .env loading
logger = logging.getLogger(__name__)
logger.info(f"[DEBUG PAGE] Loading .env from: {_ENV_PATH}")
logger.info(f"[DEBUG PAGE] .env exists: {_ENV_PATH.exists()}")

# Read .env file to verify it has the key
if _ENV_PATH.exists():
    with open(_ENV_PATH) as f:
        env_content = f.read()
        has_api_key_line = "AZURE_OPENAI_API_KEY" in env_content
        logger.info(f"[DEBUG PAGE] .env file contains AZURE_OPENAI_API_KEY: {has_api_key_line}")

result = load_dotenv(_ENV_PATH)
logger.info(f"[DEBUG PAGE] load_dotenv() returned: {result}")

# DEBUG: Check if env vars are now set
import os
logger.info(f"[DEBUG PAGE] After load_dotenv:")
logger.info(f"  AZURE_OPENAI_ENDPOINT: {bool(os.getenv('AZURE_OPENAI_ENDPOINT'))}")
api_key_val = os.getenv('AZURE_OPENAI_API_KEY')
logger.info(f"  AZURE_OPENAI_API_KEY: {bool(api_key_val)} (len={len(api_key_val) if api_key_val else 0})")
logger.info(f"  AZURE_OPENAI_DEPLOYMENT: {bool(os.getenv('AZURE_OPENAI_DEPLOYMENT'))}")
logger.info(f"  AZURE_OPENAI_API_VERSION: {bool(os.getenv('AZURE_OPENAI_API_VERSION'))}")

# Log the actual API key (first 20 chars) for debugging
if api_key_val:
    logger.info(f"  AZURE_OPENAI_API_KEY value (first 30 chars): {api_key_val[:30]}")

_FILE_PATH = Path(__file__).resolve()
_PROJECT_ROOT = next((p.parent for p in _FILE_PATH.parents if p.name == 'dashboard'), _FILE_PATH.parents[1])
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


from dashboard.app_state import load_cached_metrics, render_sidebar
from dashboard.sections import ai_coach, track_telemetry, vehicle_roster


def main() -> None:
    st.set_page_config(page_title="Pre-race Preparation", layout="wide")
    render_sidebar()

    with st.spinner("Loading analytics caches..."):
        metrics = load_cached_metrics()

    st.title("Pre-race Preparation")
    st.caption("Get personalized AI coaching, review historical telemetry, and ensure the roster is ready before heading to grid.")

    tabs = st.tabs(
        [
            "AI Coach",
            "Track Telemetry Dashboard",
            "Vehicle Roster Dashboard",
        ]
    )

    with tabs[0]:
        ai_coach.render_pre_race_coach(metrics)
    with tabs[1]:
        track_telemetry.render(metrics)
    with tabs[2]:
        vehicle_roster.render(metrics)


if __name__ == "__main__":
    main()
