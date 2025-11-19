#!/usr/bin/env python3
"""Batch process GR Cup telemetry and timing datasets.

The CODEX processing guide mirrors a manual workflow that pairs
``tools/post_event_data_builder.py`` with several follow-up steps
(highlight rollups, sorted telemetry exports, visualisations, and
replay stubs). This helper automates the checklist so the remaining
tracks can be normalised in one command.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.post_event_data_builder import (  # noqa: E402
    TELEMETRY_CHANNELS,
    _annotate_highlights,
    _derive_columns,
    _lap_summary,
)
from tools.post_event_visualizer import process_directory as build_lap_figure  # noqa: E402
from tools.telemetry_loader import load_telemetry_wide  # noqa: E402


PROCESSED_ROOT = REPO_ROOT / "processed"
TEMP_ROOT = PROCESSED_ROOT / "_tmp"


@dataclass(frozen=True)
class TrackConfig:
    track_id: str
    slug: str
    raw_root: Path
    race_dirs: Dict[str, str]


TRACKS: Sequence[TrackConfig] = (
    TrackConfig(
        track_id="sebring",
        slug="sebring",
        raw_root=REPO_ROOT / "sebring" / "Sebring",
        race_dirs={"r1": "Race 1", "r2": "Race 2"},
    ),
    TrackConfig(
        track_id="road-america",
        slug="road-america",
        raw_root=REPO_ROOT / "road-america" / "Road America",
        race_dirs={"r1": "Race 1", "r2": "Race 2"},
    ),
    TrackConfig(
        track_id="virginia-international-raceway",
        slug="vir",
        raw_root=REPO_ROOT / "virginia-international-raceway" / "VIR",
        race_dirs={"r1": "Race 1", "r2": "Race 2"},
    ),
    TrackConfig(
        track_id="circuit-of-the-americas",
        slug="cota",
        raw_root=REPO_ROOT / "circuit-of-the-americas" / "COTA",
        race_dirs={"r1": "Race 1", "r2": "Race 2"},
    ),
    TrackConfig(
        track_id="sonoma",
        slug="sonoma",
        raw_root=REPO_ROOT / "sonoma" / "Sonoma",
        race_dirs={"r1": "Race 1", "r2": "Race 2"},
    ),
)


def _candidate_files(directory: Path) -> List[Path]:
    candidates: List[Path] = []
    for path in directory.iterdir():
        if path.is_file() and path.suffix.lower() == ".csv":
            candidates.append(path)
    return candidates


def _pick_first(files: Iterable[Path]) -> Optional[Path]:
    subset = sorted(files)
    return subset[0] if subset else None


def _match_keyword(files: Iterable[Path], keyword: str) -> List[Path]:
    keyword_lower = keyword.lower()
    return [path for path in files if keyword_lower in path.name.lower()]


def _pick_with_priority(files: Iterable[Path], keywords: Sequence[str]) -> Optional[Path]:
    pool = list(files)
    for keyword in keywords:
        matches = _match_keyword(pool, keyword)
        selected = _pick_first(matches)
        if selected:
            return selected
    return _pick_first(pool)


def discover_assets(race_dir: Path) -> Dict[str, Optional[Path]]:
    files = _candidate_files(race_dir)
    telemetry = _pick_with_priority(_match_keyword(files, "telemetry"), ("telemetry_data", "telemetry"))
    lap_time = _pick_with_priority(_match_keyword(files, "lap_time"), ("lap_time",))
    lap_start = _pick_with_priority(_match_keyword(files, "lap_start"), ("lap_start",))
    lap_end = _pick_with_priority(_match_keyword(files, "lap_end"), ("lap_end",))
    weather = _pick_with_priority(_match_keyword(files, "weather"), ("weather",))
    results = _pick_with_priority(
        _match_keyword(files, "result"),
        ("results by class", "official", "provisional", "results"),
    )
    return {
        "telemetry": telemetry,
        "lap_time": lap_time,
        "lap_start": lap_start,
        "lap_end": lap_end,
        "weather": weather,
        "results": results,
    }


def _copy_csv(source: Optional[Path], destination: Path) -> None:
    if source is None:
        return
    try:
        df = pd.read_csv(source)
    except pd.errors.EmptyDataError:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.touch()
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(destination, index=False)


def _normalise_wide(df: pd.DataFrame) -> pd.DataFrame:
    frame = df.copy()
    if "aps" not in frame.columns and "ath" in frame.columns:
        frame.rename(columns={"ath": "aps"}, inplace=True)
    for column in TELEMETRY_CHANNELS:
        if column not in frame.columns:
            frame[column] = np.nan
    if "vehicle_number" in frame.columns:
        frame["vehicle_number"] = (
            pd.to_numeric(frame["vehicle_number"], errors="coerce").fillna(0).astype(int)
        )
    return frame


def split_nested_telemetry(source: Path, split_dir: Path) -> List[Path]:
    split_dir.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "meta_source",
        "meta_time",
        "meta_event",
        "meta_session",
        "timestamp",
        "vehicle_id",
        "outing",
        "lap",
        "expire_at",
        "original_vehicle_id",
        "vehicle_number",
        "telemetry_name",
        "telemetry_value",
    ]
    writers: Dict[str, Tuple[object, csv.DictWriter]] = {}
    paths: Dict[str, Path] = {}
    try:
        with source.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for idx, row in enumerate(reader, start=1):
                vehicle_id = row.get("vehicle_id")
                if not vehicle_id:
                    continue
                raw_entries = row.get("value") or "[]"
                try:
                    entries = json.loads(raw_entries)
                except json.JSONDecodeError:
                    continue
                if not entries:
                    continue
                writer_entry = writers.get(vehicle_id)
                if writer_entry is None:
                    vehicle_path = split_dir / f"{vehicle_id}.csv"
                    fh = vehicle_path.open("w", newline="", encoding="utf-8")
                    writer = csv.DictWriter(fh, fieldnames=fieldnames)
                    writer.writeheader()
                    writers[vehicle_id] = (fh, writer)
                    paths[vehicle_id] = vehicle_path
                    writer_entry = (fh, writer)
                fh, writer = writer_entry
                base = {
                    "meta_source": row.get("meta_source"),
                    "meta_time": row.get("meta_time"),
                    "meta_event": row.get("meta_event"),
                    "meta_session": row.get("meta_session"),
                    "timestamp": row.get("timestamp"),
                    "vehicle_id": vehicle_id,
                    "outing": row.get("outing"),
                    "lap": row.get("lap"),
                    "expire_at": row.get("expire_at"),
                    "original_vehicle_id": row.get("vehicle_id"),
                }
                vehicle_number = row.get("vehicle_number")
                try:
                    vehicle_number = int(float(vehicle_number))
                except (TypeError, ValueError):
                    vehicle_number = 0
                base["vehicle_number"] = vehicle_number
                for entry in entries:
                    name = entry.get("name")
                    if not name:
                        continue
                    name = name.strip()
                    if name.lower() == "ath":
                        name = "aps"
                    record = base.copy()
                    record["telemetry_name"] = name
                    record["telemetry_value"] = entry.get("value")
                    writer.writerow(record)
                if idx % 50000 == 0:
                    print(f"    split {idx:,} source rows...", flush=True)
    finally:
        for fh, _ in writers.values():
            fh.close()
    return sorted(paths.values())


def split_long_form_by_vehicle(
    source: Path,
    split_dir: Path,
    *,
    chunk_size: int = 200000,
) -> List[Path]:
    if split_dir.exists():
        for path in split_dir.glob("*.csv"):
            path.unlink(missing_ok=True)
    split_dir.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}
    reader = pd.read_csv(source, chunksize=chunk_size)
    for chunk_idx, chunk in enumerate(reader, start=1):
        chunk["telemetry_name"] = chunk["telemetry_name"].astype(str).str.strip()
        groups = chunk.groupby("vehicle_id")
        for vehicle_id, vehicle_df in groups:
            if pd.isna(vehicle_id):
                continue
            vehicle_id_str = str(vehicle_id)
            vehicle_path = split_dir / f"{vehicle_id_str}.csv"
            header = not vehicle_path.exists()
            vehicle_df.to_csv(vehicle_path, mode="a", header=header, index=False)
            paths[vehicle_id_str] = vehicle_path
        if chunk_idx % 10 == 0:
            print(f"    split chunk {chunk_idx:,}", flush=True)
    return sorted(paths.values())


def load_standard_telemetry(telemetry_csv: Path, split_dir: Path) -> pd.DataFrame:
    vehicle_files = split_long_form_by_vehicle(telemetry_csv, split_dir)
    frames: List[pd.DataFrame] = []
    for vehicle_file in vehicle_files:
        dataset = load_telemetry_wide(vehicle_file)
        frames.append(dataset.data)
    for vehicle_file in vehicle_files:
        vehicle_file.unlink(missing_ok=True)
    try:
        split_dir.rmdir()
    except OSError:
        pass
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True, sort=False)


def load_nested_telemetry(
    telemetry_csv: Path,
    split_dir: Path,
) -> pd.DataFrame:
    if split_dir.exists():
        for path in split_dir.glob("*.csv"):
            path.unlink(missing_ok=True)
    split_dir.mkdir(parents=True, exist_ok=True)
    vehicle_files = split_nested_telemetry(telemetry_csv, split_dir)
    frames: List[pd.DataFrame] = []
    for vehicle_file in vehicle_files:
        dataset = load_telemetry_wide(vehicle_file)
        frames.append(dataset.data)
    for vehicle_file in vehicle_files:
        vehicle_file.unlink(missing_ok=True)
    try:
        split_dir.rmdir()
    except OSError:
        pass
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True, sort=False)


def build_outputs_from_dataframe(
    df: pd.DataFrame,
    output_dir: Path,
    *,
    lap_time_csv: Optional[Path],
    weather_csv: Optional[Path],
    results_csv: Optional[Path],
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    frame = _normalise_wide(df)
    frame = _derive_columns(frame)

    output_dir.mkdir(parents=True, exist_ok=True)
    telemetry_out = output_dir / "telemetry_wide.parquet"
    frame.to_parquet(telemetry_out, index=False)

    summary = _lap_summary(frame)
    summary = _annotate_highlights(summary)

    if lap_time_csv:
        try:
            lap_times = pd.read_csv(lap_time_csv)
        except pd.errors.EmptyDataError:
            lap_times = None
        if lap_times is not None and "value" in lap_times.columns:
            lap_times["vehicle_id"] = lap_times["vehicle_id"].astype(str)
            lap_times["lap"] = pd.to_numeric(lap_times["lap"], errors="coerce")
            lap_times["value"] = pd.to_numeric(lap_times["value"], errors="coerce")
            lap_times = lap_times.dropna(subset=["vehicle_id", "lap", "value"])
            lap_times = lap_times[lap_times["lap"] < 1000]
            lap_times = lap_times[lap_times["value"] > 0]
            lap_times = lap_times.sort_values(["vehicle_id", "lap", "value"])
            lap_times = lap_times.drop_duplicates(subset=["vehicle_id", "lap"], keep="first")
            lap_times = lap_times.rename(
                columns={"value": "lap_time_ms", "timestamp": "lap_timestamp"}
            )
            summary = summary.merge(
                lap_times[["vehicle_id", "lap", "lap_time_ms", "lap_timestamp"]],
                how="left",
                on=["vehicle_id", "lap"],
            )

    summary.to_csv(output_dir / "lap_summary.csv", index=False)
    _copy_csv(weather_csv, output_dir / "weather.csv")
    _copy_csv(results_csv, output_dir / "results.csv")
    return summary, frame


def build_lap_summary_from_lap_times(
    lap_time_csv: Path,
    lap_start_csv: Optional[Path],
    lap_end_csv: Optional[Path],
) -> pd.DataFrame:
    lap_df = pd.read_csv(lap_time_csv)
    lap_df = lap_df[(lap_df["lap"].fillna(0) < 1000)]
    lap_df = lap_df[pd.to_numeric(lap_df["value"], errors="coerce") > 0]
    lap_df = lap_df.sort_values("value").drop_duplicates(subset=["vehicle_id", "lap"], keep="first")
    lap_df["lap_duration_s"] = pd.to_numeric(lap_df["value"], errors="coerce") / 1000.0
    lap_df = lap_df.dropna(subset=["lap_duration_s"])
    lap_df["lap"] = pd.to_numeric(lap_df["lap"], errors="coerce").astype(int)
    lap_df = lap_df.sort_values(["vehicle_id", "lap"])

    rel_min = pd.Series(0.0, index=lap_df.index)
    if lap_start_csv:
        start_df = pd.read_csv(lap_start_csv)
        start_df = start_df[(start_df["lap"].fillna(0) < 1000)]
        start_df = start_df.dropna(subset=["value"])
        start_df["lap"] = pd.to_numeric(start_df["lap"], errors="coerce").astype(int)
        start_df["start_time"] = pd.to_datetime(start_df["value"], utc=True, errors="coerce")
        start_df = start_df.dropna(subset=["start_time"])
        start_df = start_df.sort_values("start_time").drop_duplicates(["vehicle_id", "lap"], keep="first")
        start_df["time_rel"] = (
            start_df["start_time"]
            - start_df.groupby("vehicle_id")["start_time"].transform("min")
        ).dt.total_seconds()
        rel_map = start_df.set_index(["vehicle_id", "lap"])["time_rel"]
        multi_index = pd.MultiIndex.from_arrays(
            [lap_df["vehicle_id"], lap_df["lap"]],
            names=["vehicle_id", "lap"],
        )
        rel_values = rel_map.reindex(multi_index).to_numpy()
        rel_min = pd.Series(rel_values, index=lap_df.index).fillna(0.0)

    summary = pd.DataFrame(
        {
            "vehicle_id": lap_df["vehicle_id"].astype(str),
            "lap": lap_df["lap"],
            "time_rel_s_min": rel_min.values,
            "time_rel_s_max": rel_min.values + lap_df["lap_duration_s"].values,
            "speed_mean": np.nan,
            "speed_max": np.nan,
            "throttle_pct_mean": np.nan,
            "brake_pct_mean": np.nan,
            "brake_pct_max": np.nan,
            "nmot_mean": np.nan,
            "nmot_max": np.nan,
            "gear_max": np.nan,
            "accx_can_mean": np.nan,
            "accy_can_mean": np.nan,
            "steering_angle_mean": np.nan,
            "sample_count": 0,
            "lap_duration_s": lap_df["lap_duration_s"].values,
        }
    )
    summary = _annotate_highlights(summary)
    summary["highlight_tags"] = summary["highlight_tags"].fillna("")
    return summary


def write_highlight_summary(df: pd.DataFrame, destination: Path) -> None:
    if "highlight_tags" not in df.columns:
        return
    exploded = df.copy()
    exploded["highlight_tags"] = exploded["highlight_tags"].fillna("").astype(str).str.split("|")
    exploded = exploded.explode("highlight_tags")
    exploded["highlight_tags"] = exploded["highlight_tags"].str.strip()
    exploded = exploded[exploded["highlight_tags"] != ""]
    destination.parent.mkdir(parents=True, exist_ok=True)
    if exploded.empty:
        pd.DataFrame(columns=["highlight_tags", "lap_count", "vehicle_count"]).to_csv(destination, index=False)
        return
    rollup = (
        exploded.groupby("highlight_tags")
        .agg(lap_count=("lap", "count"), vehicle_count=("vehicle_id", "nunique"))
        .reset_index()
    )
    rollup.to_csv(destination, index=False)


def sort_telemetry(output_dir: Path, df: Optional[pd.DataFrame] = None) -> Tuple[int, Optional[Path]]:
    parquet_path = output_dir / "telemetry_wide.parquet"
    if df is None:
        if not parquet_path.exists():
            return 0, None
        df = pd.read_parquet(parquet_path)
    if df.empty:
        sorted_path = output_dir / "telemetry_wide_sorted.parquet"
        df.to_parquet(sorted_path, index=False)
        return 0, sorted_path
    sort_cols = [col for col in ["timestamp", "vehicle_id", "lap", "time_rel_s"] if col in df.columns]
    sorted_df = df.sort_values(sort_cols)
    sorted_path = output_dir / "telemetry_wide_sorted.parquet"
    sorted_df.to_parquet(sorted_path, index=False)
    return len(df), sorted_path


def write_replay_placeholders(
    output_dir: Path,
    *,
    telemetry_rows: int,
    lap_count: int,
) -> None:
    replay_dir = output_dir / "replay"
    replay_dir.mkdir(parents=True, exist_ok=True)
    timestamp = pd.Timestamp.utcnow().isoformat()
    report = {
        "generated_at": timestamp,
        "current_timestamp": None,
        "vehicles": {},
        "new_highlights": [],
        "session": output_dir.name,
    }
    for name in ("live_report.json", "test_report.json"):
        (replay_dir / name).write_text(json.dumps(report, indent=2), encoding="utf-8")

    status = {
        "session": output_dir.name,
        "state": "idle",
        "pid": None,
        "command": None,
        "vehicle": None,
        "start_lap": 1,
        "speed": None,
        "limit": None,
        "max_sleep": None,
        "total_rows": telemetry_rows,
        "rows_processed": 0,
        "progress_pct": 0.0,
        "elapsed_seconds": 0.0,
        "expected_duration_seconds": None,
        "remaining_seconds": None,
        "lap_count": lap_count,
        "updated_at": pd.Timestamp.utcnow().timestamp(),
    }
    (replay_dir / "status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")


def process_race(
    config: TrackConfig,
    race_key: str,
    race_label: str,
    assets: Dict[str, Optional[Path]],
    *,
    force: bool,
    skip_visuals: bool,
) -> None:
    output_dir = PROCESSED_ROOT / f"{config.slug}-{race_key}"
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Processing {config.slug.upper()} {race_key.upper()} ({race_label})")
    telemetry_path = assets.get("telemetry")
    telemetry_df = pd.DataFrame()

    if telemetry_path is not None:
        print(f"  telemetry: {telemetry_path}")
        columns = pd.read_csv(telemetry_path, nrows=0).columns.str.lower().tolist()
        lap_time_csv = assets.get("lap_time")
        weather_csv = assets.get("weather")
        results_csv = assets.get("results")
        split_dir = TEMP_ROOT / f"{config.slug}-{race_key}-split"

        if "telemetry_name" in columns and "telemetry_value" in columns:
            print("  splitting telemetry by vehicle for memory-safe processing")
            wide_df = load_standard_telemetry(telemetry_path, split_dir)
        elif "value" in columns:
            split_dir = TEMP_ROOT / f"{config.slug}-{race_key}-split"
            print("  detected nested telemetry payloads -> splitting by vehicle")
            wide_df = load_nested_telemetry(telemetry_path, split_dir)
        else:
            raise ValueError(f"Unrecognised telemetry schema for {telemetry_path}")

        lap_df, telemetry_df = build_outputs_from_dataframe(
            wide_df,
            output_dir,
            lap_time_csv=lap_time_csv,
            weather_csv=weather_csv,
            results_csv=results_csv,
        )
    else:
        print("  telemetry: missing -> generating lap summary from timing tables")
        lap_time = assets.get("lap_time")
        if lap_time is None:
            raise FileNotFoundError("Lap time CSV required when telemetry is unavailable.")
        summary = build_lap_summary_from_lap_times(
            lap_time,
            assets.get("lap_start"),
            assets.get("lap_end"),
        )
        lap_df = summary
        summary.to_csv(output_dir / "lap_summary.csv", index=False)
        empty = pd.DataFrame(columns=["timestamp", "vehicle_id", "lap", "time_rel_s"])
        telemetry_df = empty
        empty.to_parquet(output_dir / "telemetry_wide.parquet", index=False)
        _copy_csv(assets.get("weather"), output_dir / "weather.csv")
        _copy_csv(assets.get("results"), output_dir / "results.csv")

    write_highlight_summary(lap_df, output_dir / "highlight_summary.csv")

    telemetry_rows, sorted_path = sort_telemetry(output_dir, telemetry_df if not telemetry_df.empty else None)
    if sorted_path:
        print(f"  wrote sorted telemetry -> {sorted_path.name} ({telemetry_rows:,} rows)")

    if not skip_visuals:
        try:
            figure_path = build_lap_figure(output_dir)
            print(f"  figure: {figure_path}")
        except Exception as exc:  # pragma: no cover
            print(f"  warning: unable to build figure ({exc})")

    write_replay_placeholders(output_dir, telemetry_rows=telemetry_rows, lap_count=lap_df["lap"].nunique())
    print(f"  lap_summary rows: {len(lap_df):,}")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Process GR Cup telemetry for multiple tracks.")
    parser.add_argument(
        "--tracks",
        nargs="*",
        help="Track slugs (e.g., sebring, road-america, vir, cota, sonoma). Defaults to all.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild intermediate conversions and overwrite processed outputs.",
    )
    parser.add_argument(
        "--skip-visuals",
        action="store_true",
        help="Skip Plotly figure generation (saves time on headless machines).",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    selected = {slug.lower() for slug in (args.tracks or [])}
    for config in TRACKS:
        if selected and config.slug not in selected and config.track_id not in selected:
            continue
        for race_key, race_label in config.race_dirs.items():
            race_dir = config.raw_root / race_label
            if not race_dir.exists():
                print(f"Skipping missing directory: {race_dir}")
                continue
            assets = discover_assets(race_dir)
            try:
                process_race(
                    config,
                    race_key=race_key,
                    race_label=race_label,
                    assets=assets,
                    force=args.force,
                    skip_visuals=args.skip_visuals,
                )
            except Exception as exc:  # pragma: no cover
                print(f"Failed to process {config.slug}-{race_key}: {exc}")


if __name__ == "__main__":
    main()
