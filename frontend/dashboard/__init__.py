"""
Dashboard package exposing Streamlit analytics applications and helpers.

Includes lightweight compatibility patches so Streamlit pages behave
consistently across the mixed Python environments Codex agents run in.
"""

from __future__ import annotations

import logging


def _patch_orjson_flags() -> None:
    """
    Older Debian images ship an `orjson` build that lacks OPT_NON_STR_KEYS.
    Plotly attempts to enable that flag unconditionally, so we shim the
    attribute when necessary to avoid runtime crashes during chart rendering.
    """
    try:
        import orjson  # type: ignore
    except Exception:
        return

    if hasattr(orjson, "OPT_NON_STR_KEYS"):
        return

    logging.getLogger(__name__).warning(
        "Detected legacy orjson build; disabling OPT_NON_STR_KEYS optimisation."
    )
    setattr(orjson, "OPT_NON_STR_KEYS", 0)


_patch_orjson_flags()
