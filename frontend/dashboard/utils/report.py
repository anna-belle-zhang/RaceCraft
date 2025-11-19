"""
Utilities for loading the pre-generated processing report.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List

import pandas as pd

# Use relative path that works both locally and in containers
_repo_root = Path(__file__).parent.parent.parent.parent
DEFAULT_REPORT_PATH = _repo_root / "processed_data" / "processing_report.md"

# Fallback to local absolute path if relative path doesn't exist
if not DEFAULT_REPORT_PATH.exists():
    _local_report = Path("/mnt/e/A/Carrace/processed_data/processing_report.md")
    if _local_report.exists():
        DEFAULT_REPORT_PATH = _local_report

_TABLE_LINE_RE = re.compile(r"^\s*\|.+\|\s*$")
_DIVIDER_RE = re.compile(r"^[:\-\s|]+$")
_NUMBER_RE = re.compile(r"([\d,]+)")


def _parse_markdown_table(lines: List[str]) -> pd.DataFrame:
    rows: List[List[str]] = []
    for raw in lines:
        stripped = raw.strip().strip("|")
        cells = [cell.strip() for cell in stripped.split("|")]
        rows.append(cells)

    if len(rows) < 2:
        return pd.DataFrame()

    header = rows[0]
    data_rows = [row for row in rows[1:] if not _DIVIDER_RE.match("|".join(row))]
    return pd.DataFrame(data_rows, columns=header)


def _extract_section(lines: List[str], title: str) -> List[str]:
    section: List[str] = []
    capture = False
    heading_prefix = re.compile(rf"^#+\s+{re.escape(title)}\s*$", re.IGNORECASE)
    for line in lines:
        if heading_prefix.match(line.strip()):
            capture = True
            continue
        if capture and line.startswith("#"):
            break
        if capture:
            section.append(line.rstrip())
    return section


def _extract_list(section_lines: List[str]) -> List[str]:
    items: List[str] = []
    for line in section_lines:
        stripped = line.strip()
        if stripped.startswith("- "):
            items.append(stripped[2:])
    return items


def load_processing_report(report_path: Path | str = DEFAULT_REPORT_PATH) -> Dict[str, object]:
    """
    Parse the preprocessing report markdown into structured data.
    """
    report_path = Path(report_path)
    if not report_path.exists():
        raise FileNotFoundError(f"Processing report not found: {report_path}")

    text = report_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    overview_line = ""
    for line in lines:
        if line.lower().startswith("processed ") and "laps" in line.lower():
            overview_line = line.strip()
            break

    numbers = _NUMBER_RE.findall(overview_line)
    overview_metrics = {
        "sessions": int(numbers[0].replace(",", "")) if len(numbers) >= 1 else None,
        "laps": int(numbers[1].replace(",", "")) if len(numbers) >= 2 else None,
        "telemetry_samples": int(numbers[2].replace(",", "")) if len(numbers) >= 3 else None,
        "description": overview_line,
    }

    table_lines = [line for line in lines if _TABLE_LINE_RE.match(line)]
    session_summary = _parse_markdown_table(table_lines)

    notable_section = _extract_section(lines, "Notable Notes")
    notable_notes = _extract_list(notable_section)

    validation_section = _extract_section(lines, "Validation")
    validation_points = _extract_list(validation_section)

    return {
        "overview": overview_metrics,
        "session_summary": session_summary,
        "notable_notes": notable_notes,
        "validation": validation_points,
    }


__all__ = ["load_processing_report", "DEFAULT_REPORT_PATH"]
