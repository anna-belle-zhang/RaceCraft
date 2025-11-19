"""
Processing status page showing the preprocessing report summary.
"""

from __future__ import annotations

import io
import re
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st

from dashboard.utils.report import load_processing_report, DEFAULT_REPORT_PATH

# Expected file types per intake guidelines
EXPECTED_FILE_PREFIXES: Tuple[str, ...] = (
    "telemetry",
    "lap_time",
    "lap_start",
    "lap_end",
    "weather",
    "results",
)
VEHICLE_ID_PATTERN = re.compile(r"^GR86-\d{3}-\d{3}$")
QUALITY_DOC_PATH = Path("/mnt/e/A/Carrace/Dataqualitycheck.md")
REPO_ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _available_track_slugs(base_dir: str | Path | None = None) -> List[str]:
    """Discover top-level track folders that include a canonical subdirectory."""
    root = Path(base_dir) if base_dir else REPO_ROOT
    track_slugs: List[str] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        try:
            _find_track_root(child.name, base_dir=root)
        except (FileNotFoundError, ValueError):
            continue
        else:
            track_slugs.append(child.name)
    return track_slugs


@lru_cache(maxsize=1)
def _track_aliases(base_dir: str | Path | None = None) -> Dict[str, List[str]]:
    """Map track slugs to normalised aliases for fuzzy lookups."""
    root = Path(base_dir) if base_dir else REPO_ROOT
    alias_map: Dict[str, List[str]] = {}
    for slug in _available_track_slugs(str(root)):
        aliases = {
            _normalise_slug(slug),
            _normalise_slug(slug.replace("-", "")),
            _normalise_slug(slug.replace("-", " ")),
        }
        try:
            _, canonical_dir = _find_track_root(slug, base_dir=root)
        except FileNotFoundError:
            canonical_dir = None
        if canonical_dir is not None:
            canonical_name = canonical_dir.name
            aliases.add(_normalise_slug(canonical_name))
            aliases.add(_normalise_slug(canonical_name.replace(" ", "")))
        alias_map[slug] = sorted(aliases)
    return alias_map


def _track_slug_from_name(name: str, base_dir: str | Path | None = None) -> str:
    """Resolve a track slug using alias matches, falling back to a slugified name."""
    alias_map = _track_aliases(base_dir)
    normalised = _normalise_slug(name)
    for slug, aliases in alias_map.items():
        if normalised in aliases:
            return slug
    fallback = re.sub(r"\s+", "-", name.strip().lower())
    return fallback or "unknown"


def _race_directories(track_slug: str, base_dir: str | Path | None = None) -> List[str]:
    root = Path(base_dir) if base_dir else REPO_ROOT
    try:
        _, canonical_dir = _find_track_root(track_slug, base_dir=root)
    except FileNotFoundError:
        return []

    races = [
        child.name
        for child in canonical_dir.iterdir()
        if child.is_dir() and not child.name.startswith("__") and not child.name.startswith(".")
    ]
    return sorted(races)


def _validate_uploaded_name(filename: str) -> List[str]:
    warnings: List[str] = []
    stem = Path(filename).stem.lower()
    if not any(stem.startswith(prefix) for prefix in EXPECTED_FILE_PREFIXES):
        warnings.append(
            "Unexpected filename prefix; expected one of "
            + ", ".join(EXPECTED_FILE_PREFIXES)
        )

    if Path(filename).suffix.lower() not in {".csv", ".parquet"}:
        warnings.append("Non-standard file type detected; verify before committing.")

    if filename != filename.lower():
        warnings.append("Filenames should use lower_snake_case; consider renaming.")
    return warnings


def _write_destination_file(target_dir: Path, filename: str, content: bytes) -> Tuple[Optional[str], List[str]]:
    sanitized = Path(filename).name
    warnings: List[str] = []
    if not sanitized:
        return None, warnings
    if sanitized.startswith(".") or sanitized.upper().startswith("__MACOSX"):
        warnings.append(f"Skipped hidden/system file '{filename}'.")
        return None, warnings

    warnings.extend(_validate_uploaded_name(sanitized))
    destination = target_dir / sanitized
    if destination.exists():
        warnings.append(f"Overwriting existing file '{sanitized}'.")
    destination.write_bytes(content)
    return destination.name, warnings


def _persist_uploaded_files(
    track_slug: str,
    race_dir_name: str,
    uploads: List[object],
    *,
    base_dir: Path,
) -> Dict[str, List[str]]:
    try:
        _, canonical_dir = _find_track_root(track_slug, base_dir=base_dir)
    except FileNotFoundError:
        raise

    target_dir = canonical_dir / race_dir_name
    target_dir.mkdir(parents=True, exist_ok=True)

    saved: List[str] = []
    skipped: List[str] = []
    warnings: List[str] = []

    for upload in uploads:
        filename = getattr(upload, "name", "uploaded_file")
        try:
            data = upload.read()
        except Exception as exc:  # pragma: no cover - Streamlit runtime safety
            warnings.append(f"Failed to read '{filename}': {exc}")
            continue

        if not data:
            warnings.append(f"'{filename}' is empty; skipped.")
            continue

        if filename.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    for member in archive.infolist():
                        if member.is_dir():
                            continue
                        inner_name = Path(member.filename).name
                        if (not inner_name) or inner_name.startswith(".") or "__MACOSX" in member.filename:
                            skipped.append(member.filename)
                            continue
                        buffer = archive.read(member)
                        saved_name, note = _write_destination_file(target_dir, inner_name, buffer)
                        warnings.extend(note)
                        if saved_name:
                            saved.append(saved_name)
                        else:
                            skipped.append(member.filename)
            except zipfile.BadZipFile:
                warnings.append(f"'{filename}' is not a valid ZIP archive.")
        else:
            saved_name, note = _write_destination_file(target_dir, filename, data)
            warnings.extend(note)
            if saved_name:
                saved.append(saved_name)
            else:
                skipped.append(filename)

        try:
            upload.seek(0)
        except Exception:
            pass

    return {
        "saved": sorted(dict.fromkeys(saved)),
        "skipped": sorted(dict.fromkeys(skipped)),
        "warnings": warnings,
    }


def _compile_historical_issues(
    session_df: pd.DataFrame,
    notable_notes: List[str],
    track_slugs: List[str],
    *,
    base_dir: Path,
) -> pd.DataFrame:
    """Derive session-level issues and merge with documented quality notes."""

    records: List[Dict[str, str]] = []
    alias_map = _track_aliases(base_dir)

    if not session_df.empty:
        for _, row in session_df.iterrows():
            session_label = str(row.get("Session", "")).strip()
            if not session_label:
                continue
            parts = session_label.rsplit(" ", 1)
            track_name = parts[0]
            track_slug = _track_slug_from_name(track_name, base_dir)

            def _add_issue(text: str) -> None:
                records.append(
                    {
                        "track": track_slug,
                        "session": session_label,
                        "issue": text,
                    }
                )

            # Numeric field checks
            def _parse_numeric(value: object) -> Optional[int]:
                raw = str(value).replace(",", "").strip()
                if raw in {"", "—", "-", "nan"}:
                    return None
                try:
                    return int(float(raw))
                except ValueError:
                    return None

            lap_value = _parse_numeric(row.get("Lap rows"))
            if lap_value is None:
                _add_issue("Lap row count missing or not numeric.")
            elif lap_value <= 0:
                _add_issue("Lap row count is not positive.")

            telemetry_raw = str(row.get("Telemetry rows", "")).replace(",", "").strip()
            if telemetry_raw in {"", "—", "-", "nan"}:
                _add_issue("Telemetry rows missing from processing report.")
            else:
                try:
                    telemetry_value = int(float(telemetry_raw))
                except ValueError:
                    _add_issue(f"Telemetry rows unparsable ('{telemetry_raw}').")
                else:
                    if telemetry_value == 0:
                        _add_issue("Telemetry rows reported as zero.")

            highlight_value = _parse_numeric(row.get("Highlight laps"))
            if highlight_value is None:
                _add_issue("Highlight lap count missing.")
            elif highlight_value == 0:
                _add_issue("Highlight lap count is zero.")

            weather_flag = str(row.get("Weather", "")).strip()
            if weather_flag and weather_flag not in {"✅"}:
                _add_issue(f"Weather data flag '{weather_flag}'.")

            results_flag = str(row.get("Results", "")).strip()
            if results_flag and results_flag not in {"✅"}:
                _add_issue(f"Results data flag '{results_flag}'.")

    # Merge notable notes with track associations where possible
    for note in notable_notes:
        normalised_note = _normalise_slug(note)
        matched = False
        for slug, aliases in alias_map.items():
            if any(alias in normalised_note for alias in aliases):
                records.append(
                    {
                        "track": slug,
                        "session": "Portfolio note",
                        "issue": note,
                    }
                )
                matched = True
        if not matched:
            records.append(
                {
                    "track": "portfolio",
                    "session": "Portfolio note",
                    "issue": note,
                }
            )

    for slug in track_slugs:
        for note in _load_quality_notes(slug):
            records.append(
                {
                    "track": slug,
                    "session": "Quality notes",
                    "issue": note,
                }
            )

    if not records:
        return pd.DataFrame(columns=["track", "session", "issue"])

    issues_df = pd.DataFrame.from_records(records)
    issues_df = issues_df.drop_duplicates().reset_index(drop=True)
    return issues_df


def _normalise_slug(name: str) -> str:
    """
    Simplify strings for case/character-insensitive comparisons.
    """
    return re.sub(r"[\W_]+", "", name or "").lower()


def _race_directory_name(race_number: str | int) -> str:
    """
    Convert user-provided race identifiers (e.g. 1, \"R1\", \"Race 1\") into
    the canonical directory name used in telemetry dumps.
    """
    if isinstance(race_number, int):
        if race_number <= 0:
            raise ValueError("race_number must be a positive integer.")
        return f"Race {race_number}"

    digits = re.search(r"(\d+)", str(race_number))
    if not digits:
        raise ValueError(f"Unable to parse race identifier from '{race_number}'.")
    return f"Race {int(digits.group(1))}"


def _find_track_root(track_slug: str, *, base_dir: Path) -> Tuple[Path, Path]:
    """
    Resolve the canonical track and race directories from the repository layout.
    """
    track_dir = base_dir / track_slug
    if not track_dir.exists():
        raise FileNotFoundError(f"Track folder '{track_slug}' not found under {base_dir}.")

    candidate_dirs = [
        child
        for child in track_dir.iterdir()
        if child.is_dir() and not child.name.startswith("__")
    ]
    slug = _normalise_slug(track_slug)
    canonical = next(
        (child for child in candidate_dirs if _normalise_slug(child.name) == slug),
        None,
    )
    if canonical is None:
        if len(candidate_dirs) == 1:
            canonical = candidate_dirs[0]
        else:
            raise FileNotFoundError(
                f"Canonical track directory not located within '{track_slug}'. "
                "Ensure the inner folder matches the track name."
            )
    return track_dir, canonical


def _load_quality_notes(track_slug: str, quality_doc: Path = QUALITY_DOC_PATH) -> List[str]:
    """
    Extract any pre-existing quality notes for the requested track.
    """
    if not quality_doc.exists():
        return []

    text = quality_doc.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(track_slug), re.IGNORECASE)
    notes: List[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped and pattern.search(stripped):
            notes.append(stripped)
    return notes


def process_new_track_data(
    track_slug: str,
    race_number: str | int,
    *,
    base_dir: Path | str | None = None,
    quality_doc: Path | None = QUALITY_DOC_PATH,
) -> Dict[str, object]:
    """
    Aggregate data availability and telemetry quality checks for a new track intake.
    """
    repo_root = Path(base_dir or REPO_ROOT)
    _, canonical_dir = _find_track_root(track_slug, base_dir=repo_root)
    race_dir_name = _race_directory_name(race_number)
    race_dir = canonical_dir / race_dir_name
    if not race_dir.exists():
        raise FileNotFoundError(f"Race directory '{race_dir_name}' not found under {canonical_dir}.")

    csv_files = list(race_dir.glob("*.[cC][sS][vV]"))
    if not csv_files:
        raise FileNotFoundError(f"No CSV files discovered in {race_dir}.")

    file_summary: Dict[str, List[str]] = {}
    for prefix in EXPECTED_FILE_PREFIXES:
        matches = sorted(
            [path.name for path in csv_files if prefix in path.stem.lower()]
        )
        file_summary[prefix] = matches

    telemetry_path: Optional[Path] = next(
        (path for path in csv_files if "telemetry" in path.stem.lower()),
        None,
    )

    quality_issues: List[str] = []
    telemetry_summary: Dict[str, object] = {}
    if telemetry_path is None:
        quality_issues.append("Telemetry CSV not found in the race directory.")
    else:
        try:
            telemetry_df = pd.read_csv(telemetry_path)
        except Exception as exc:  # pragma: no cover - defensive log for Streamlit
            quality_issues.append(f"Failed to load '{telemetry_path.name}': {exc}")
        else:
            telemetry_summary = {
                "rows": int(len(telemetry_df)),
                "columns": telemetry_df.columns.tolist(),
                "vehicle_ids": int(telemetry_df.get("vehicle_id", pd.Series(dtype=str)).nunique()),
                "laps": int(telemetry_df.get("lap", pd.Series(dtype=int)).nunique()),
            }

            required_columns = {"lap", "telemetry_name", "vehicle_id", "timestamp"}
            missing_columns = required_columns - set(telemetry_df.columns)
            if missing_columns:
                quality_issues.append(
                    "Telemetry missing required columns: " + ", ".join(sorted(missing_columns))
                )
            else:
                lap_series = telemetry_df["lap"]
                if lap_series.isna().any() or (lap_series <= 0).any():
                    quality_issues.append("Telemetry contains non-positive or missing lap values.")

                vehicle_series = telemetry_df["vehicle_id"].dropna().astype(str)
                invalid_vehicle_mask = ~vehicle_series.str.match(VEHICLE_ID_PATTERN)
                if invalid_vehicle_mask.any():
                    bad_samples = vehicle_series[invalid_vehicle_mask].unique()[:3]
                    sample_text = ", ".join(map(str, bad_samples))
                    quality_issues.append(
                        "Telemetry vehicle_id values fall outside 'GR86-###-###' pattern "
                        f"(examples: {sample_text})"
                    )

                duplicate_mask = telemetry_df.duplicated(["lap", "telemetry_name", "vehicle_id"])
                if duplicate_mask.any():
                    quality_issues.append(
                        f"Telemetry has {int(duplicate_mask.sum())} duplicated lap/telemetry_name/vehicle_id rows."
                    )

                try:
                    timestamps = pd.to_datetime(telemetry_df["timestamp"], utc=True, errors="raise")
                    if timestamps.isna().any():
                        quality_issues.append("Telemetry timestamps include unparseable values.")
                except Exception as exc:
                    quality_issues.append(f"Telemetry timestamp parsing failed: {exc}")

    quality_notes = _load_quality_notes(track_slug, quality_doc=quality_doc) if quality_doc else []

    return {
        "track": track_slug,
        "race": race_dir_name,
        "race_dir": str(race_dir),
        "files": file_summary,
        "telemetry_summary": telemetry_summary,
        "quality_notes": quality_notes,
        "quality_issues": quality_issues,
    }


def render(metrics: Dict[str, pd.DataFrame]) -> None:
    _ = metrics  # placeholder for future live metrics integration

    st.header("System Admin Console")
    with st.expander("💡 Getting Started"):
        st.markdown(
            "**Steps to monitor and import race data**\n"
            "1. Check Processing Status\n"
            "2. Import new files\n"
            "3. Review quality"
        )

    try:
        report = load_processing_report()
    except FileNotFoundError:
        st.warning(
            f"Processing report not found at `{DEFAULT_REPORT_PATH}`. "
            "Run the preprocessing pipeline or regenerate the report."
        )
        return

    overview = report["overview"]
    session_df: pd.DataFrame = report["session_summary"]
    notable_notes = report["notable_notes"]
    validation_points = report["validation"]

    track_slugs = _available_track_slugs(str(REPO_ROOT))
    historical_issues = _compile_historical_issues(
        session_df, notable_notes, track_slugs, base_dir=REPO_ROOT
    )

    primary_tabs = [
        "Processing Status",
        "Import & Validate Data",
    ]
    (
        tab_status,
        tab_import_quality,
    ) = st.tabs(primary_tabs)

    with tab_status:
        st.subheader("Processing Status Overview")
        st.info("Summarizes all processed races with session counts and validation notes.")
        col1, col2, col3 = st.columns(3)
        col1.metric("Sessions", overview.get("sessions"))
        col2.metric("Total laps", overview.get("laps"))
        col3.metric("Telemetry samples", overview.get("telemetry_samples"))
        st.caption(overview.get("description", ""))

        if not session_df.empty:
            display_df = session_df.copy()

            def _format_numeric(value: object) -> str:
                if value is None or value == "" or value == "—":
                    return "—"
                normalized = str(value).replace(",", "").strip()
                if not normalized or normalized == "nan":
                    return "—"
                try:
                    return f"{int(float(normalized)):,}"
                except ValueError:
                    return str(value)

            for column in ["Lap rows", "Telemetry rows", "Highlight laps"]:
                if column in display_df.columns:
                    display_df[column] = display_df[column].apply(_format_numeric)

            st.dataframe(display_df)
        else:
            st.info("Session table missing from the processing report.")

        if notable_notes:
            st.markdown("**Notable Notes**")
            for note in notable_notes:
                st.markdown(f"- {note}")

        with st.expander("📋 Historical Data Quality Issues", expanded=False):
            st.subheader("Historical data quality signals")
            st.info("Browse past processing issues and their resolutions.")
            if historical_issues.empty:
                st.success("No historical quality issues recorded in the processing report.")
            else:
                filter_options = ["All tracks"] + sorted(historical_issues["track"].unique())
                selected_filter = st.selectbox(
                    "Filter by track",
                    options=filter_options,
                    index=0,
                    key="history_track_filter",
                )

                if selected_filter == "All tracks":
                    display_history = historical_issues
                else:
                    display_history = historical_issues[historical_issues["track"] == selected_filter]

                if display_history.empty:
                    st.info("No matching issues for the selected filter.")
                else:
                    renamed = display_history.rename(
                        columns={"track": "Track", "session": "Session", "issue": "Issue"}
                    )
                    st.dataframe(renamed, hide_index=True)

        if validation_points:
            st.markdown("**Validation Checks**")
            for point in validation_points:
                st.markdown(f"- {point}")

    with tab_import_quality:
        st.subheader("Import & Validate Track Data")

        st.markdown("**📤 Import new track data**")
        st.info("Upload CSV or ZIP files to add new race session data.")
        st.caption(
            "Upload CSV or ZIP bundles and the importer will place files inside the"
            " selected race directory. ZIP archives are flattened and system files"
            " such as `__MACOSX` are ignored."
        )

        col_track, col_race = st.columns(2)

        track_placeholder = "Select track folder…"
        track_options = [track_placeholder] + track_slugs
        selected_track = col_track.selectbox(
            "Track folder",
            options=track_options,
            index=0,
            key="import_track_select",
        )
        manual_track = col_track.text_input(
            "Custom track slug (optional)",
            value="",
            placeholder="Use when the track folder is new",
            key="import_manual_track",
        )

        track_choice = manual_track.strip() or (
            selected_track if selected_track != track_placeholder else ""
        )

        race_placeholder = "Select race folder…"
        race_options = [race_placeholder]
        if track_choice:
            race_options += _race_directories(track_choice, REPO_ROOT)
        selected_race = col_race.selectbox(
            "Race directory",
            options=race_options,
            index=0,
            key="import_race_select",
        )
        manual_race = col_race.text_input(
            "Custom race name (optional)",
            value="",
            placeholder="Race 1 / R2 / 2",
            key="import_race_manual",
        )
        race_choice = manual_race.strip() or (
            selected_race if selected_race != race_placeholder else ""
        )

        uploads = st.file_uploader(
            "Upload CSV or ZIP files",
            type=["csv", "zip"],
            accept_multiple_files=True,
            key="import_file_uploader",
        )

        if st.button("Import files", key="import_trigger"):
            if not track_choice:
                st.error("Select a track folder before importing data.")
            elif not race_choice:
                st.error("Select a race directory or provide a race name.")
            elif not uploads:
                st.warning("Upload at least one CSV or ZIP file to import.")
            else:
                try:
                    results = _persist_uploaded_files(
                        track_choice, race_choice, uploads, base_dir=REPO_ROOT
                    )
                except FileNotFoundError as exc:
                    st.error(str(exc))
                else:
                    if results["saved"]:
                        st.success(
                            f"Saved {len(results['saved'])} file(s): "
                            + ", ".join(results["saved"])
                        )
                    else:
                        st.info("No files were saved. Review warnings below.")

                    if results["warnings"]:
                        st.markdown("**Importer warnings**")
                        for message in results["warnings"]:
                            st.warning(message)

                    if results["skipped"]:
                        st.caption(
                            "Skipped entries: " + ", ".join(results["skipped"])
                        )

        st.divider()

        st.markdown("**✅ Run intake quality check**")
        st.info("Review data quality issues and fixes.")
        st.caption("Validate new telemetry drops before committing them to the repository.")

        col_a, col_b = st.columns(2)

        track_placeholder = "Select track folder…"
        track_options = [track_placeholder] + track_slugs
        selected_track = col_a.selectbox(
            "Track folder",
            options=track_options,
            index=0,
            help="Populated from top-level track folders.",
            key="quality_track_select",
        )
        manual_track = col_a.text_input(
            "Custom track slug (optional)",
            value="",
            placeholder="Use when the folder is missing",
            key="quality_manual_track",
        )

        track_slug = manual_track.strip() or (
            selected_track if selected_track != track_placeholder else ""
        )

        race_placeholder = "Select race folder…"
        race_options = [race_placeholder]
        if track_slug:
            race_options += _race_directories(track_slug, REPO_ROOT)
        selected_race = col_b.selectbox(
            "Race directory",
            options=race_options,
            index=0,
            help="Choose the race folder under the canonical track directory.",
            key="quality_race_select",
        )
        manual_race = col_b.text_input(
            "Race identifier (optional)",
            value="",
            placeholder="Race 1 / R2 / 2",
            key="quality_race_manual",
        )
        race_input = manual_race.strip() or (
            selected_race if selected_race != race_placeholder else ""
        )

        if st.button("Run quality verification", key="quality_run_button"):
            if not track_slug:
                st.error("Enter or select the top-level track folder (e.g. 'sonoma').")
            elif not race_input:
                st.error("Select a race folder or provide a race identifier.")
            else:
                try:
                    results = process_new_track_data(track_slug, race_input, base_dir=REPO_ROOT)
                except (FileNotFoundError, ValueError) as exc:
                    st.error(str(exc))
                else:
                    st.success(f"Processed {results['track']} - {results['race']}")

                    if results["files"]:
                        st.markdown("**Discovered files**")
                        for prefix, matches in results["files"].items():
                            label = prefix.replace("_", " ").title()
                            display = ", ".join(matches) if matches else "—"
                            st.write(f"{label}: {display}")

                    telemetry_summary = results.get("telemetry_summary") or {}
                    if telemetry_summary:
                        st.markdown("**Telemetry snapshot**")
                        st.json(telemetry_summary)

                    if results["quality_notes"]:
                        st.markdown("**Existing notes**")
                        for note in results["quality_notes"]:
                            st.info(note)

                    if results["quality_issues"]:
                        st.markdown("**Quality findings**")
                        for issue in results["quality_issues"]:
                            st.error(issue)
                    else:
                        st.markdown("All intake checks passed ✅")
