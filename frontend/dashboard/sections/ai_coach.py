"""
AI Coach utilities that blend telemetry summaries with Azure OpenAI guidance.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st

try:  # Optional dependency; fall back to rule-based guidance if missing.
    from openai import AzureOpenAI  # type: ignore
except ImportError:  # pragma: no cover
    AzureOpenAI = None

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

if load_dotenv:
    repo_root = Path(__file__).resolve().parents[3]
    env_paths = [
        repo_root / ".env",  # Try relative path first
        Path("/app/.env"),   # Container path
        Path("/mnt/e/A/Carrace/.env"),  # Local WSL path
    ]
    env_loaded = False
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(env_path)
            env_loaded = True
            break

    # Debug logging - will appear in Streamlit logs
    import sys
    if not env_loaded:
        print(f"WARNING: .env file not found in any of {[str(p) for p in env_paths]}", file=sys.stderr)

from dashboard.utils.dashboard_helpers import (
    load_driver_analysis_data,
    safe_to_fixed,
)
from dashboard.sections import prediction as prediction_page

# Note: track_telemetry imported locally in functions to avoid circular imports

DriverAnalysis = Dict[str, object]
DEFAULT_AZURE_MODEL = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1")
DEFAULT_AZURE_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "")
DEFAULT_AZURE_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
DEFAULT_AZURE_API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "")
RESPONSES_MIN_VERSION = "2025-03-01-preview"


@dataclass
class DriverSummary:
    driver_id: str
    level: str
    avg_quality: float
    best_quality: float
    worst_quality: float
    total_laps: int
    track: str
    race: int
    sessions: List[DriverAnalysis]


@st.cache_resource(show_spinner=False)
def _build_cached_client(endpoint: str, api_key: str, api_version: str) -> Optional[object]:
    if AzureOpenAI is None:
        return None
    try:
        return AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
    except Exception as err:  # pragma: no cover - invalid credentials
        logging.getLogger(__name__).warning("Failed to initialise Azure client: %s", err)
        return None


def _get_language_client() -> Optional[Tuple[object, str]]:
    """Initialise the Azure OpenAI client once per session."""
    logger = logging.getLogger(__name__)

    # Strip any trailing whitespace/line endings from env vars (handle CRLF issues)
    endpoint = (os.getenv("AZURE_OPENAI_ENDPOINT", DEFAULT_AZURE_ENDPOINT) or "").strip()
    api_key = (os.getenv("AZURE_OPENAI_API_KEY", DEFAULT_AZURE_API_KEY) or "").strip()
    deployment = (os.getenv("AZURE_OPENAI_DEPLOYMENT", DEFAULT_AZURE_MODEL) or "").strip()
    api_version = (os.getenv("AZURE_OPENAI_API_VERSION", DEFAULT_AZURE_API_VERSION) or "").strip()

    missing = [
        name
        for name, value in [
            ("AZURE_OPENAI_ENDPOINT", endpoint),
            ("AZURE_OPENAI_API_KEY", api_key),
            ("AZURE_OPENAI_DEPLOYMENT", deployment),
            ("AZURE_OPENAI_API_VERSION", api_version),
        ]
        if not value
    ]

    if missing:
        logger.warning("AI coach missing env vars: %s", ", ".join(missing))
        logger.debug("Endpoint: %s, Deployment: %s, API Version: %s", endpoint[:20] if endpoint else None, deployment, api_version)
        return None

    logger.info("Azure OpenAI client initialized with endpoint=%s deployment=%s", endpoint[:30] if endpoint else None, deployment)

    client = _build_cached_client(endpoint, api_key, api_version)
    if client is None:
        logger.warning("Failed to create Azure OpenAI client")
        return None
    return client, deployment


def _version_tuple(version: str) -> Tuple[int, int, int, str]:
    try:
        date_part, *suffix = version.split("-", 1)
        year, month, day = map(int, date_part.split("-"))
        tag = suffix[0] if suffix else ""
        return year, month, day, tag
    except Exception:
        return 0, 0, 0, version


def _supports_responses_api() -> bool:
    version = os.getenv("AZURE_OPENAI_API_VERSION", DEFAULT_AZURE_API_VERSION)
    return _version_tuple(version) >= _version_tuple(RESPONSES_MIN_VERSION)


def _call_genai(system_prompt: str, context: str) -> Optional[str]:
    """Send a prompt to Azure OpenAI; return text or None on failure."""
    client_bundle = _get_language_client()
    if client_bundle is None:
        return None
    client, deployment = client_bundle
    logger = logging.getLogger(__name__)

    try:
        if hasattr(client, "responses") and _supports_responses_api():
            payload = [
                {
                    "role": "system",
                    "content": [{"type": "text", "text": system_prompt}],
                },
                {
                    "role": "user",
                    "content": [{"type": "text", "text": f"Context:\n{context}"}],
                },
            ]
            try:
                response = client.responses.create(
                    model=deployment,
                    input=payload,
                    temperature=0.7,
                    max_output_tokens=512,
                )
                for item in getattr(response, "output", []) or []:
                    for block in getattr(item, "content", []) or []:
                        text = getattr(block, "text", None)
                        if not text and isinstance(block, dict):
                            text = block.get("text")
                        if text:
                            return text.strip()
            except Exception as err:
                logger.warning("Responses API failed, falling back to chat completions: %s", err)

        if hasattr(client, "chat"):
            response = client.chat.completions.create(
                model=deployment,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"Context:\n{context}"},
                ],
                max_tokens=512,
                temperature=0.7,
            )
            if response.choices:
                message_content = response.choices[0].message.content
                if message_content:
                    return message_content.strip()
        return None

    except Exception as err:  # pragma: no cover
        logger.warning("AI coach request failed: %s", err)
        return None


def _fallback_coach_answer(question: str, knowledge: Dict[str, object]) -> str:
    """
    Deterministic backup guidance when Azure OpenAI is unavailable.

    Combines stored flavour text, emphasis bullets, and context snippets
    into an actionable response so the UI never surfaces an error banner.
    """
    emphasis = [item.strip() for item in knowledge.get("emphasis", []) if isinstance(item, str)]
    fallback_steps = emphasis[:3] or [
        "Overlay throttle and brake traces against the session benchmark.",
        "Run two banker laps focusing on consistent brake release at turn-in.",
        "Log adjustments (pressure, damping, wing) before pushing again.",
    ]
    flavour = knowledge.get("flavour", "")
    context_prompt = knowledge.get("context_prompt", "")
    first_context_line = ""
    if isinstance(context_prompt, str):
        for line in context_prompt.splitlines():
            clean_line = line.strip()
            if clean_line:
                first_context_line = clean_line
                break

    lines = [
        f"Offline telemetry coach response for “{question.strip()}”.",
    ]
    if flavour:
        lines.append(flavour)
    if first_context_line:
        lines.append(first_context_line)
    lines.append("Recommended actions:")
    lines.extend(f"- {step}" for step in fallback_steps)
    lines.append("Validate each change with telemetry comparisons before the next stint.")
    return "\n".join(lines)


def _group_driver_data() -> Dict[str, DriverSummary]:
    analyses = load_driver_analysis_data()
    grouped: Dict[str, List[DriverAnalysis]] = {}
    for entry in analyses:
        driver_id = entry.get("driver_id")
        if not driver_id:
            continue
        grouped.setdefault(driver_id, []).append(entry)

    summaries: Dict[str, DriverSummary] = {}
    for driver_id, sessions in grouped.items():
        first = sessions[0]
        avg_quality = sum(s.get("avg_quality_score", 0) for s in sessions) / max(len(sessions), 1)
        best_quality = max((s.get("best_quality_score", 0) for s in sessions), default=0)
        worst_quality = min((s.get("worst_quality_score", 0) for s in sessions), default=0)
        total_laps = sum(s.get("total_laps", 0) for s in sessions)
        summaries[driver_id] = DriverSummary(
            driver_id=driver_id,
            level=first.get("driver_level", "Unknown"),
            avg_quality=avg_quality,
            best_quality=best_quality,
            worst_quality=worst_quality,
            total_laps=total_laps,
            track=first.get("track", ""),
            race=first.get("race", 0),
            sessions=sessions,
        )
    return summaries


def _build_pre_race_plan(summary: DriverSummary, track_name: str) -> Tuple[str, List[str], str]:
    # Import locally to avoid circular imports
    from dashboard.sections import track_telemetry

    track_info = track_telemetry.TRACKS_DATA.get(track_name, {})
    philosophy = track_info.get("setup_philosophy", "Refine balance for both stability and rotation.")
    key_insights = track_info.get("key_insights", [])
    performance_implications = track_info.get("performance_implications", [])

    narrative = (
        f"Driver **{summary.driver_id}** ({summary.level}) arrives with an average lap quality of"
        f" **{safe_to_fixed(summary.avg_quality, 1)}**, peaking at **{safe_to_fixed(summary.best_quality, 1)}**. "
        f"**{track_name}** rewards {track_info.get('characteristics', 'consistent inputs')} and typically"
        f" sees {track_info.get('hard_brake_pct', 35)}% heavy-braking laps."
    )

    bullets: List[str] = []
    if philosophy:
        bullets.append(f"Setup philosophy: {philosophy}")
    if key_insights:
        bullets.append("Track keys: " + "; ".join(key_insights[:3]))
    if performance_implications:
        bullets.append("Performance focus: " + "; ".join(performance_implications[:3]))
    bullets.append(f"Laps logged this season: {summary.total_laps}")
    context = narrative + "\n" + "\n".join(bullets)
    plan = _call_genai(
        """You are a race engineer. Provide 2-3 action items for the driver this session. Be concise.""",
        context,
    )
    return (plan or narrative), bullets, context


def _init_session_state_smart_defaults() -> None:
    """Initialize session state for tracking last selections."""
    if "pre_ai_last_driver" not in st.session_state:
        st.session_state.pre_ai_last_driver = None
    if "pre_ai_last_track" not in st.session_state:
        st.session_state.pre_ai_last_track = None


def _get_last_selection() -> Tuple[Optional[str], Optional[str]]:
    """Retrieve last selected driver and track from session state."""
    return (
        st.session_state.get("pre_ai_last_driver"),
        st.session_state.get("pre_ai_last_track"),
    )


def _save_selection(driver_id: str, track_name: str) -> None:
    """Save current driver and track selection to session state."""
    st.session_state.pre_ai_last_driver = driver_id
    st.session_state.pre_ai_last_track = track_name


def _resolve_track_selection(
    selection: str,
    track_names: List[str],
    track_data: Dict[str, Dict[str, object]],
) -> Tuple[str, Dict[str, object], bool]:
    """
    Normalise a track selection to a valid track key.

    Returns the resolved track name, its metadata, and whether coercion was required.
    """
    selection = str(selection)
    if selection in track_data:
        return selection, track_data[selection], False

    fallback_track: Optional[str] = None
    if selection.isdigit():
        idx = int(selection)
        if 0 <= idx < len(track_names):
            fallback_track = track_names[idx]

    if fallback_track is None and track_names:
        fallback_track = track_names[0]

    if fallback_track:
        return fallback_track, track_data.get(fallback_track, {}), True

    return selection, {}, True


def _render_driver_selector(
    key_prefix: str,
    allow_session: bool = False,
    default_driver_index: int = 0,
) -> Tuple[Optional[DriverSummary], Optional[DriverAnalysis]]:
    summaries = _group_driver_data()
    if not summaries:
        st.warning("Driver analysis data unavailable. Generate `analysis_data.json` first.")
        return None, None

    driver_ids = sorted(summaries.keys())
    selected_index = st.selectbox(
        "Select driver",
        range(len(driver_ids)),
        index=default_driver_index,
        format_func=lambda idx: driver_ids[idx],
        key=f"{key_prefix}_driver_select",
    )
    driver_choice = driver_ids[selected_index]
    summary = summaries[driver_choice]

    session_choice = None
    if allow_session:
        session_labels = [
            f"{session.get('track', 'Unknown')} (R{session.get('race', 'N/A')})"
            for session in summary.sessions
        ]
        index = st.selectbox(
            "Session",
            list(range(len(session_labels))),
            format_func=lambda idx: session_labels[idx],
            key=f"{key_prefix}_session_select",
        )
        session_choice = summary.sessions[index]

    st.write(
        f"Season summary — Avg quality: **{safe_to_fixed(summary.avg_quality, 1)}**, "
        f"Best lap quality: **{safe_to_fixed(summary.best_quality, 1)}**, "
        f"Total laps: **{summary.total_laps}**."
    )

    return summary, session_choice


def _render_qa_section(header: str, knowledge: Dict[str, object], key_prefix: str) -> None:
    st.markdown(f"### {header}")
    question = st.text_area(
        "Ask a follow-up question",
        placeholder="E.g. Should I change my braking approach into Turn 7?",
        key=f"{key_prefix}_question",
    )
    if st.button("Get coach response", key=f"{key_prefix}_qa_submit"):
        if not question.strip():
            st.warning("Enter a question to receive guidance.")
            return

        flavour = knowledge.get("flavour", "")
        emphasis = knowledge.get("emphasis", [])
        base_response = []
        if flavour:
            base_response.append(flavour)
        if emphasis:
            base_response.append("Key reminders: " + "; ".join(emphasis))
        if base_response:
            st.info("\n\n".join(base_response))

        context_prompt = knowledge.get("context_prompt", "")
        prompt_sections = []
        if isinstance(context_prompt, str) and context_prompt.strip():
            prompt_sections.append(context_prompt.strip())
        prompt_sections.append(f"Driver question: {question}")
        full_prompt = "\n\n".join(part for part in prompt_sections if part)

        base_system_prompt = "You are a focused GR Cup race engineer answering driver questions succinctly with actionable guidance."
        coach_instructions = knowledge.get("coach_instructions", "")
        if isinstance(coach_instructions, str) and coach_instructions.strip():
            system_prompt = f"{base_system_prompt}\n\n{coach_instructions.strip()}"
        else:
            system_prompt = base_system_prompt

        ai_answer = _call_genai(system_prompt, full_prompt)
        if ai_answer:
            st.success(ai_answer)
        else:
            fallback = _fallback_coach_answer(question, knowledge)
            st.info(fallback)


def render_pre_race_coach(metrics: Dict[str, pd.DataFrame]) -> None:
    """Render pre-race coaching without prediction."""

    # Import locally to avoid circular imports
    from dashboard.sections import track_telemetry

    # Initialize session state for smart defaults
    _init_session_state_smart_defaults()

    st.subheader("AI Coach — Pre-race strategy")
    st.caption("Uses Azure OpenAI (when configured) to craft session plans. Always validate suggestions before execution.")

    # Quick start help for new users
    with st.expander("💡 First time here? Click to learn how", expanded=False):
        st.markdown("""
        **1. Select your driver and track** from the dropdowns below

        **2. Get your coaching plan** — The AI coach will analyze your telemetry and create a personalized game plan

        **3. Ask follow-up questions** — Use the Q&A section to dive deeper into specific techniques

        **4. Save your plan** — Reference it trackside during your race session

        **Pro tip:** Return before each race to get updated coaching based on your latest performance!
        """)

    # Determine default driver index (smart default from last selection, fallback to GR86-006-007)
    last_driver, last_track = _get_last_selection()
    summaries = _group_driver_data()
    driver_ids = sorted(summaries.keys())
    default_driver_index = 0
    if last_driver and last_driver in driver_ids:
        default_driver_index = driver_ids.index(last_driver)
    elif "GR86-006-007" in driver_ids:
        default_driver_index = driver_ids.index("GR86-006-007")

    summary, _ = _render_driver_selector("pre_ai", default_driver_index=default_driver_index)
    if not summary:
        return

    track_data = track_telemetry.TRACKS_DATA
    track_names = sorted(track_data.keys())
    if not track_names:
        st.warning("Track metadata unavailable.")
        return
    default_track = summary.sessions[0].get("track", track_names[0]) if summary.sessions else track_names[0]

    # If we have a last track, use it as default (it's more relevant than first session)
    if last_track and last_track in track_names:
        default_track = last_track

    # Initialize session state if not already set
    if "pre_ai_track_select" not in st.session_state:
        st.session_state["pre_ai_track_select"] = default_track

    primed_selection = st.session_state.get("pre_ai_track_select", default_track)
    primed_selection, track_info, primed_was_coerced = _resolve_track_selection(
        primed_selection, track_names, track_data
    )
    if st.session_state.get("pre_ai_track_select") != primed_selection:
        st.session_state["pre_ai_track_select"] = primed_selection

    selected_track = st.selectbox(
        "Target track",
        track_names,
        key="pre_ai_track_select",
    )
    # Ensure track name is a string (fix for session state type caching issues)
    selected_track = str(selected_track)
    selected_track, track_info, was_coerced = _resolve_track_selection(selected_track, track_names, track_data)
    if primed_was_coerced or was_coerced:
        st.info(f"Unknown track selection detected; showing **{selected_track}** data instead.")

    # Save current selection for next session
    _save_selection(summary.driver_id, selected_track)

    plan_text, bullets, context = _build_pre_race_plan(summary, selected_track)

    # Display driver context and track info with improved visual hierarchy
    track_info = track_info or {}

    # Calculate driver position in roster
    roster_driver_ids = driver_ids
    total_drivers = len(roster_driver_ids)

    if summary.driver_id in roster_driver_ids and total_drivers:
        driver_position_num = roster_driver_ids.index(summary.driver_id) + 1
        position_suffix = {1: "st", 2: "nd", 3: "rd"}.get(driver_position_num, "th")
        position_display = f"{driver_position_num}{position_suffix} of {total_drivers}"
    else:
        position_display = "Not Ranked"

    # Hero section with driver and track info
    st.markdown(
        f"""
        <div style='background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    padding: 24px; border-radius: 12px; margin-bottom: 24px; color: white;'>
            <h2 style='margin: 0; font-size: 28px; font-weight: 600;'>{summary.driver_id}</h2>
            <p style='margin: 8px 0 0 0; font-size: 16px; opacity: 0.95;'>
                📍 {selected_track} • {summary.level} Level Driver
            </p>
        </div>
        """,
        unsafe_allow_html=True
    )

    # Simple track characteristics display
    characteristics = track_info.get('characteristics', 'N/A').split(', ')
    char_display = " • ".join([f"`{c.strip()}`" for c in characteristics[:3]])

    brake_pct = float(track_info.get('hard_brake_pct', 1.0))
    brake_category = (
        "High Demand" if brake_pct > 1.2
        else "Moderate" if brake_pct > 0.8
        else "Light Braking"
    )

    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"**Track Style:** {char_display}")
    with col2:
        st.metric(
            "Brake Zone Intensity",
            brake_category,
            delta=f"{brake_pct}% lap time"
        )

    st.divider()

    # Display pre-race plan
    st.markdown("#### 📋 Pre-Race Run Plan")
    if plan_text:
        st.markdown(plan_text)
    else:
        st.markdown("Unable to generate pre-race summary.")

    # Save plan button
    if plan_text:
        col1, col2 = st.columns([3, 1])
        with col2:
            plan_content = f"""PRE-RACE COACHING PLAN
{summary.driver_id} @ {selected_track}

DRIVER CONTEXT
Level: {summary.level}
Position: {position_display}
Average Quality: {safe_to_fixed(summary.avg_quality, 1)}
Best Lap Quality: {safe_to_fixed(summary.best_quality, 1)}

TRACK CHARACTERISTICS
{track_info.get('characteristics', 'N/A')}

COACHING PLAN
{plan_text}
"""
            st.download_button(
                label="💾 Save Plan",
                data=plan_content,
                file_name=f"coaching_{summary.driver_id}_{selected_track.replace(' ', '_')}.txt",
                mime="text/plain"
            )

    st.divider()

    # Display Gameplan Inputs
    if bullets:
        st.markdown("#### 🎯 Gameplan Inputs")
        for bullet in bullets:
            st.write(f"- {bullet}")

    st.divider()

    knowledge = {
        "flavour": (
            f"Expect {track_info.get('max_lateral_g', 1.4)}g lateral loads. "
            f"Focus on {track_info.get('setup_philosophy', 'balanced rotation')}."
        ),
        "emphasis": bullets[:3],
        "context_prompt": context,
        "coach_instructions": (
            "Keep answers actionable and tie them to telemetry cues (brake traces, throttle usage, balance comments). "
            "Suggest concise drills the driver can execute during the next session."
        ),
    }
    _render_qa_section("💬 Ask the coach", knowledge, "pre_ai")


def _post_race_summary(session: DriverAnalysis) -> Tuple[str, List[str]]:
    moments = session.get("moments", [])
    if not moments:
        return "No lap-level telemetry available for this session.", []
    best = max(moments, key=lambda m: m.get("score", 0))
    worst = min(moments, key=lambda m: m.get("score", 0))
    mistake_count = sum(1 for m in moments if m.get("category") in {"mistake", "critical_error"})

    summary = (
        f"Race recap for **{session['driver_id']}** at **{session['track']} (R{session['race']})**. "
        f"Best lap quality reached **{safe_to_fixed(best.get('score'), 1)}**, while the lowest scored "
        f"{safe_to_fixed(worst.get('score'), 1)}. Logged {mistake_count} laps flagged for correction."
    )
    focus_points = [
        f"Best lap #{best.get('lap_number')} leaned on {safe_to_fixed(best.get('throttle_mean'), 1)}% throttle avg.",
        f"Worst lap #{worst.get('lap_number')} showed {safe_to_fixed(worst.get('brake_max'), 1)}% max brake.",
    ]
    if session.get("suggestions"):
        focus_points.extend(s.get("issue") for s in session["suggestions"][:2])
    return summary, focus_points


def render_post_race_coach(metrics: Dict[str, pd.DataFrame]) -> None:
    st.subheader("AI Coach — Post-race debrief")
    st.caption("AI reflections combine lap quality scoring with stored suggestions for the selected session.")

    # Quick start help for new users
    with st.expander("💡 First time here? Click to learn how", expanded=False):
        st.markdown("""
        **1. Select your driver and race session** from the dropdowns below

        **2. Review your performance summary** — Metrics show your best/worst lap quality and issues flagged

        **3. Read focus areas** — Actionable insights on throttle, braking, and consistency

        **4. Study the lap distribution chart** — See patterns across the session

        **5. Ask follow-up questions** — Dive deeper with the AI coach on specific techniques

        **Pro tip:** After reviewing the summary, ask the coach: "How do I improve my worst lap?"
        """)

    # Determine default driver index for post-race (smart default to GR86-006-007)
    summaries = _group_driver_data()
    driver_ids = sorted(summaries.keys())
    default_driver_index = 0
    if "GR86-006-007" in driver_ids:
        default_driver_index = driver_ids.index("GR86-006-007")

    summary, session = _render_driver_selector("post_ai", allow_session=True, default_driver_index=default_driver_index)
    if not summary or not session:
        return

    # Hero section with race context
    st.markdown(
        f"""
        <div style='background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
                    padding: 24px; border-radius: 12px; margin-bottom: 24px; color: white;'>
            <h2 style='margin: 0; font-size: 28px; font-weight: 600;'>{session.get("driver_id", "N/A")}</h2>
            <p style='margin: 8px 0 0 0; font-size: 16px; opacity: 0.95;'>
                🏁 {session.get("track", "Unknown Track")} - Race {session.get("race", "N/A")} Complete • {len(session.get("moments", []))} Laps
            </p>
        </div>
        """,
        unsafe_allow_html=True
    )

    narrative, focus_points = _post_race_summary(session)

    # Extract key metrics for metrics grid display
    moments = session.get("moments", [])
    if moments:
        best = max(moments, key=lambda m: m.get("score", 0))
        worst = min(moments, key=lambda m: m.get("score", 0))
        mistake_count = sum(1 for m in moments if m.get("category") in {"mistake", "critical_error"})
        avg_score = sum(m.get("score", 0) for m in moments) / len(moments) if moments else 0

        # Metrics grid - Replace narrative paragraph for better scannability
        st.markdown("#### Race Performance Summary")
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric(
                "Best Lap Quality",
                f"{safe_to_fixed(best.get('score', 0), 1)}",
                delta=f"Lap {best.get('lap_number')}",
                help="Your strongest lap this session"
            )
        with col2:
            st.metric(
                "Worst Lap Quality",
                f"{safe_to_fixed(worst.get('score', 0), 1)}",
                delta=f"Lap {worst.get('lap_number')}",
                delta_color="inverse",
                help="Your lowest-scoring lap"
            )
        with col3:
            st.metric(
                "Average Quality",
                f"{safe_to_fixed(avg_score, 1)}",
                help="Consistency across all laps"
            )
        with col4:
            st.metric(
                "Issues Detected",
                mistake_count,
                help="Laps flagged for improvement"
            )
    else:
        st.markdown(narrative)

    knowledge = {
        "flavour": "Prioritise reviewing throttle release and brake modulation on the laps flagged above.",
        "emphasis": focus_points[:3],
        "context_prompt": narrative + "\nFocus areas:\n" + "\n".join(focus_points),
    }

    # Color-coded focus areas (replaces plain bullet list)
    if focus_points:
        st.markdown("#### Key Insights")

        # Separate focus points by category
        strength_points = [p for p in focus_points if "Best lap" in p or "leaned" in p]
        improvement_points = [p for p in focus_points if "Worst lap" in p or "showed" in p]
        issue_points = [p for p in focus_points if p not in strength_points + improvement_points]

        # Display strengths (success cards)
        if strength_points:
            for point in strength_points:
                st.success(f"✅ **Strength:** {point}")

        # Display areas for improvement (warning cards)
        if improvement_points:
            for point in improvement_points:
                st.warning(f"⚠️ **To Improve:** {point}")

        # Display other insights (info cards)
        if issue_points:
            for point in issue_points:
                st.info(f"📌 {point}")

    laps_df = pd.DataFrame(session.get("moments", []))
    if not laps_df.empty:
        st.markdown("#### Lap quality distribution")
        st.bar_chart(laps_df["category"].value_counts())

    _render_qa_section("Ask the coach about the race", knowledge, "post_ai")


def render_development_coach(metrics: Dict[str, pd.DataFrame], driver_id: Optional[str] = None) -> None:
    st.subheader("AI Coach — Driver development roadmap")
    st.caption("Long-term coaching blends season aggregates with AI guidance. Treat output as advisory.")

    # If driver_id provided (from profile page), use it; otherwise show selector
    if driver_id:
        summaries = _group_driver_data()
        if driver_id not in summaries:
            st.warning(f"Driver {driver_id} not found in analysis data.")
            return
        summary = summaries[driver_id]
    else:
        summary, _ = _render_driver_selector("profile_ai")
        if not summary:
            return

    track_counts = pd.Series([session.get("track") for session in summary.sessions]).value_counts()
    most_common_track = track_counts.index[0] if not track_counts.empty else "Unknown"

    st.markdown(
        f"Season overview: **{summary.driver_id}** has logged **{summary.total_laps} laps** with an average quality"
        f" of **{safe_to_fixed(summary.avg_quality, 1)}**."
    )

    development_focus = [
        f"Reinforce strengths on {most_common_track}; sharpen consistency by refining brake release timing.",
        "Add simulator reps focused on trail braking into medium-speed corners.",
        "Schedule a data review comparing pedal traces against the series benchmark.",
    ]

    st.markdown("#### Development plan")
    for item in development_focus:
        st.write(f"- {item}")

    knowledge = {
        "flavour": "Balance tactical race prep with longer-term consistency drills.",
        "emphasis": development_focus[:2],
        "context_prompt": (
            f"Driver {summary.driver_id} development overview: avg quality {safe_to_fixed(summary.avg_quality, 1)}, "
            f"total laps {summary.total_laps}. Recommendations:\n" + "\n".join(development_focus)
        ),
    }
    _render_qa_section("Chat with the coach", knowledge, "profile_ai")


def render_prediction_coach(metrics: Dict[str, pd.DataFrame]) -> None:
    """Render race outcome prediction feature with explanation.

    Shows how prediction works, driver selector, prediction form, and results.
    """
    st.subheader("🔮 Predict Next Race Outcome")

    # Help expander
    with st.expander("❓ How does prediction work?", expanded=False):
        st.markdown(
            """
            **Prediction Model**: Random Forest classifier trained on driver performance history.

            **Input Data**: Last 5 races for selected driver (lap times, consistency, throttle patterns).

            **Output**: Probability of top-3 finish + key performance factors influencing prediction.

            **Accuracy**: Model learns from your driver's historical patterns - more races = better predictions.

            **Use Case**: Identify whether driver is trending toward podium finish based on recent form.

            ---

            **How to Use This**:
            1. Select your vehicle from the dropdown
            2. Click "Generate Prediction"
            3. Review the probability and key factors
            4. Use insights to guide your pre-race strategy
            """
        )

    try:
        assets = prediction_page._load_demo_predictor()
    except Exception as exc:
        st.error(f"Prediction assets unavailable: {exc}")
        return

    dataset = assets["dataset"]
    driver_ids = sorted(dataset.keys())

    # Determine default driver index (smart default to GR86-006-007)
    default_index = 0
    if "GR86-006-007" in driver_ids:
        default_index = driver_ids.index("GR86-006-007")

    with st.form("predict_race_form"):
        st.markdown("**Setup Your Prediction**")
        selected_driver = st.selectbox(
            "Select vehicle",
            driver_ids,
            index=default_index,
            key="pre_race_prediction_driver",
        )
        submitted = st.form_submit_button("📊 Generate Prediction")

    if submitted:
        driver_history = [
            race for race in dataset[selected_driver] if race.get("race_number", 0) <= 10
        ]
        if not driver_history:
            st.warning(f"No historical data available for {selected_driver}")
            return

        predictor = assets["predictor"]
        try:
            result = predictor.predict_for_driver(selected_driver, driver_history[-5:])
            if result:
                st.markdown("**Prediction Results**")
                col1, col2, col3 = st.columns(3)
                col1.metric("Top 3 probability", f"{result.get('confidence', 0):.1%}")
                col2.metric("Podium risk", f"{result.get('risk_score', 0):.1%}")
                col3.metric("Based on", f"{len(driver_history)} races")

                st.markdown("**Key Factors**")
                factors = result.get("factors", [])
                if factors:
                    for i, factor in enumerate(factors[:3], 1):
                        st.write(f"{i}. {factor}")
                else:
                    st.info("Insufficient data for detailed factor analysis")
            else:
                st.warning("Could not generate prediction for this driver")
        except Exception as exc:
            st.error(f"Prediction failed: {exc}")
