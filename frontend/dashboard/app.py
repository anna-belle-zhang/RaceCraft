"""
Streamlit entry point that forwards users to the main analytical pages.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add repository root to Python path (so backend is importable)
repo_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(repo_root))

# Load environment variables from .env file (required for Azure OpenAI)
from dotenv import load_dotenv
load_dotenv(repo_root / ".env")

import streamlit as st

st.set_page_config(
    page_title="GR86 Cup Analytics",
    page_icon="🏁",
    layout="wide",
    initial_sidebar_state="expanded",
)

redirected = False
if hasattr(st, "switch_page"):
    try:
        st.switch_page("pages/02_Pre_Race.py")
        redirected = True
    except Exception:
        redirected = False

if not redirected:
    st.title("GR86 Cup Analytics")
    st.info("Select an analysis page from the navigation sidebar to get started.")
