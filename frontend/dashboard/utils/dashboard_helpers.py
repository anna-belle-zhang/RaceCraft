"""
Shared helpers for dashboard pages that were migrated from static HTML.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List

QUALITY_CATEGORY_COLORS: Dict[str, str] = {
    "excellent": "#27ae60",
    "good": "#3498db",
    "average": "#f39c12",
    "mistake": "#e67e22",
    "critical_error": "#c0392b",
}

QUALITY_CATEGORY_EMOJI: Dict[str, str] = {
    "excellent": "✓",
    "good": "👍",
    "average": "⚖️",
    "mistake": "⚠️",
    "critical_error": "⛔",
}

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
JSON_DATA_PATH = DATA_DIR / "analysis_data.json"
JS_DATA_PATH = Path(__file__).resolve().parents[1] / "analysis_data.js"


def get_category_color(category: str) -> str:
    """Return the colour representing a quality category."""
    return QUALITY_CATEGORY_COLORS.get(category, "#777777")


def get_category_emoji(category: str) -> str:
    """Return the emoji associated with a quality category."""
    return QUALITY_CATEGORY_EMOJI.get(category, "❓")


def safe_to_fixed(value: Any, decimals: int = 1) -> str:
    """Format a value to a fixed number of decimals, handling missing data."""
    try:
        return f"{float(value):.{decimals}f}"
    except (TypeError, ValueError):
        return "N/A"


def percent_difference(max_value: Any, min_value: Any) -> float | None:
    """Calculate the percentage difference, returning ``None`` if invalid."""
    try:
        max_f = float(max_value)
        min_f = float(min_value)
    except (TypeError, ValueError):
        return None
    if max_f == 0:
        return None
    return ((max_f - min_f) / max_f) * 100.0


@lru_cache(maxsize=1)
def load_driver_analysis_data() -> List[Dict[str, Any]]:
    """
    Load driver analysis records from JSON, with a JS fallback for dev builds.
    """
    if JSON_DATA_PATH.exists():
        return json.loads(JSON_DATA_PATH.read_text(encoding="utf-8"))

    if JS_DATA_PATH.exists():
        text = JS_DATA_PATH.read_text(encoding="utf-8")
        prefix = "const DRIVER_ANALYSIS_DATA = "
        if text.startswith(prefix):
            body = text[len(prefix) :].strip()
            if body.endswith(";"):
                body = body[:-1]
            body = body.replace("NaN", "null")
            return json.loads(body)

    return []


def unique_session_labels(analyses: Iterable[Dict[str, Any]]) -> List[str]:
    """
    Build a stable list of session labels using driver, track, and race number.
    """
    labels: List[str] = []
    seen: set[str] = set()
    for analysis in analyses:
        label = f"{analysis.get('driver_id', 'Unknown')} - {analysis.get('track', 'Unknown')} (R{analysis.get('race', 'N/A')})"
        if label not in seen:
            seen.add(label)
            labels.append(label)
    return labels


__all__ = [
    "load_driver_analysis_data",
    "get_category_color",
    "get_category_emoji",
    "safe_to_fixed",
    "percent_difference",
    "unique_session_labels",
]
