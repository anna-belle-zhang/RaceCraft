"""
Shared data loading utilities for analytics computations.

The analytics engine depends on the standardized ``lap_summary.csv`` output
generated during preprocessing (Task 1). This module discovers which races are
available under the ``processed`` directory and loads them into memory with
rich metadata (track slug, human-readable track label, race number, etc.).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Sequence

import pandas as pd

_RACE_SUFFIX_RE = re.compile(
    r"""
    (?P<track>.+?)            # everything before the race suffix
    (?:[-_\s]*)               # optional separators
    (?:race)?                 # optional literal 'race'
    (?:[-_\s]*)               # optional separators
    r(?P<race>\d{1,2})        # r followed by 1-2 digits (R1/R2)
    $
    """,
    re.IGNORECASE | re.VERBOSE,
)

_VEHICLE_ID_RE = re.compile(r"^(GR86)[-_]?(\d{1,3})[-_]?(\d{1,3})$", re.IGNORECASE)


def _slugify(value: str) -> str:
    """Return a safe snake_case slug for folder-derived strings."""
    value = value.lower().strip()
    value = re.sub(r"[^\w\s-]", "", value)
    value = value.replace("-", " ")
    value = re.sub(r"\s+", "_", value)
    return re.sub(r"_+", "_", value).strip("_")


@dataclass(frozen=True)
class RaceMetadata:
    """Descriptor for a processed race folder."""

    track_slug: str
    race_number: int
    path: Path
    folder_name: str

    @property
    def session_id(self) -> str:
        return f"{self.track_slug}_r{self.race_number}"

    @property
    def track_label(self) -> str:
        return self.track_slug.replace("_", " ").title()


def _parse_folder(folder: Path) -> RaceMetadata | None:
    match = _RACE_SUFFIX_RE.search(folder.name.lower())
    if not match:
        return None

    track_slug = _slugify(match.group("track"))
    if not track_slug:
        return None

    race_number = int(match.group("race"))
    return RaceMetadata(
        track_slug=track_slug,
        race_number=race_number,
        path=folder,
        folder_name=folder.name,
    )


def _normalise_vehicle_id(value: object) -> object:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return value
    match = _VEHICLE_ID_RE.fullmatch(text.replace(" ", ""))
    if not match:
        return text.upper()
    prefix, middle, suffix = match.groups()
    return f"{prefix.upper()}-{int(middle):03d}-{int(suffix):03d}"


def _apply_vehicle_id_normalisation(df: pd.DataFrame) -> None:
    if "vehicle_id" not in df.columns:
        return
    df["vehicle_id"] = df["vehicle_id"].apply(_normalise_vehicle_id)


def discover_processed_runs(processed_root: Path) -> List[RaceMetadata]:
    """
    Inspect ``processed_root`` and return metadata for all detected races.

    Folders that do not follow the ``<track>_r<race>`` (or ``-r``) naming
    pattern are ignored. The function is tolerant of temporary directories
    (e.g. ``_tmp``).
    """
    processed_root = Path(processed_root)
    if not processed_root.exists():
        raise FileNotFoundError(f"Processed directory not found: {processed_root}")

    metadata: List[RaceMetadata] = []
    for child in processed_root.iterdir():
        if not child.is_dir():
            continue
        parsed = _parse_folder(child)
        if parsed is None:
            continue
        csv_path = child / "lap_summary.csv"
        if not csv_path.is_file():
            # Skip incomplete outputs; Task 2 relies on lap_summary.csv.
            continue
        metadata.append(parsed)

    metadata.sort(key=lambda m: (m.track_slug, m.race_number))
    return metadata


def load_lap_summary(
    processed_root: Path,
    runs: Sequence[RaceMetadata] | None = None,
    *,
    usecols: Iterable[str] | None = None,
) -> pd.DataFrame:
    """
    Load lap summaries for all discovered races into a single DataFrame.

    Parameters
    ----------
    processed_root:
        Base directory containing processed race folders.
    runs:
        Optional pre-discovered metadata list. If omitted the function will
        call :func:`discover_processed_runs`.
    usecols:
        Optional iterable passed to :func:`pandas.read_csv` for selective column
        loading.

    Returns
    -------
    pandas.DataFrame
        Consolidated lap summaries including metadata columns:
        ``track_slug``, ``track_label``, ``race_number``, ``session_id``,
        ``processed_path``.
    """
    processed_root = Path(processed_root)
    metadata = list(runs) if runs is not None else discover_processed_runs(processed_root)
    if not metadata:
        raise FileNotFoundError(
            f"No lap_summary.csv files found under {processed_root}. "
            "Run the preprocessing pipeline before executing analytics."
        )

    frames: list[pd.DataFrame] = []
    for run in metadata:
        csv_path = run.path / "lap_summary.csv"
        df = pd.read_csv(csv_path, usecols=usecols)
        _apply_vehicle_id_normalisation(df)
        df["track_slug"] = run.track_slug
        df["track_label"] = run.track_label
        df["race_number"] = run.race_number
        df["session_id"] = run.session_id
        df["processed_path"] = str(run.path)
        frames.append(df)

    combined = pd.concat(frames, ignore_index=True)
    return combined


__all__ = ["RaceMetadata", "discover_processed_runs", "load_lap_summary"]
