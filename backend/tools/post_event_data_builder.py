"""Build processed telemetry datasets for post-event analysis dashboards.

This script normalises the long-form Toyota GR Cup telemetry exports into a
wide schema, derives lap-level aggregates, and optionally merges lap time and
results tables. Outputs are saved in a chosen directory for downstream
visualisations (e.g., Streamlit dashboards).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Iterable, Optional

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.telemetry_loader import load_telemetry_wide  # noqa: E402


TELEMETRY_CHANNELS = [
    "speed",
    "aps",
    "pbrake_f",
    "pbrake_r",
    "accx_can",
    "accy_can",
    "nmot",
    "gear",
    "steering_angle",
    "vbox_lat_min",
    "vbox_long_minutes",
]


def _minutes_to_degrees(series: pd.Series) -> pd.Series:
    """Convert VBOX minute coordinates to decimal degrees when needed.

    Recent GR telemetry exports already store latitude/longitude in decimal
    degrees even though the column names still include ``_Min``. Only older
    files contain total minutes (degrees * 60). Detect the legacy format by
    looking for values that exceed a few hundred minutes and avoid dividing the
    already-correct decimal degrees by 60 again.
    """
    numeric = pd.to_numeric(series, errors="coerce")
    if numeric.empty:
        return numeric
    needs_conversion = numeric.abs().max(skipna=True) > 360.0
    return numeric / 60.0 if needs_conversion else numeric


def _ensure_columns(
    df: pd.DataFrame, columns: Iterable[str], *, context: str = "telemetry"
) -> None:
    missing = [col for col in columns if col not in df.columns]
    if missing:
        available = ", ".join(sorted(df.columns))
        raise KeyError(
            f"Missing expected {context} columns: {missing}. "
            f"Available columns: {available}"
        )


def _derive_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["time_rel_s"] = (
        df["timestamp"] - df["timestamp"].min()
    ).dt.total_seconds()
    df["throttle_pct"] = df["aps"]
    df["brake_front_pct"] = (
        df["pbrake_f"] if "pbrake_f" in df.columns else pd.Series(np.nan, index=df.index)
    )
    df["brake_rear_pct"] = (
        df["pbrake_r"] if "pbrake_r" in df.columns else pd.Series(np.nan, index=df.index)
    )
    df["brake_pct"] = df[["brake_front_pct", "brake_rear_pct"]].mean(axis=1)
    if "vbox_lat_min" in df.columns:
        df["latitude_deg"] = _minutes_to_degrees(df["vbox_lat_min"])
    else:
        df["latitude_deg"] = np.nan
    if "vbox_long_minutes" in df.columns:
        df["longitude_deg"] = _minutes_to_degrees(df["vbox_long_minutes"])
    else:
        df["longitude_deg"] = np.nan
    return df


def _lap_summary(df: pd.DataFrame) -> pd.DataFrame:
    aggregations = {
        "time_rel_s": ["min", "max"],
        "speed": ["mean", "max"],
        "throttle_pct": ["mean"],
        "brake_pct": ["mean", "max"],
        "nmot": ["mean", "max"],
        "gear": ["max"],
        "accx_can": ["mean"],
        "accy_can": ["mean"],
        "steering_angle": ["mean"],
        "timestamp": ["count"],
    }
    summary = (
        df.groupby(["vehicle_id", "lap"])
        .agg(aggregations)
        .reset_index()
    )
    summary.columns = [
        "_".join(col).strip("_")
        for col in summary.columns.to_flat_index()
    ]
    summary.rename(columns={"timestamp_count": "sample_count"}, inplace=True)
    summary["lap_duration_s"] = (
        summary["time_rel_s_max"] - summary["time_rel_s_min"]
    )
    return summary


def _stable_zscore(series: pd.Series) -> pd.Series:
    std = series.std(ddof=0)
    if std == 0 or pd.isna(std):
        return pd.Series(0.0, index=series.index)
    return (series - series.mean()) / std


def _annotate_highlights(summary: pd.DataFrame) -> pd.DataFrame:
    summary = summary.copy()
    by_vehicle = summary.groupby("vehicle_id")

    summary["lap_duration_delta_s"] = (
        by_vehicle["lap_duration_s"].diff().fillna(0.0)
    )
    summary["lap_duration_pct_change"] = (
        by_vehicle["lap_duration_s"]
        .pct_change()
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
    )
    summary["lap_duration_z"] = by_vehicle["lap_duration_s"].transform(
        _stable_zscore
    )
    summary["pace_delta_flag"] = summary["lap_duration_z"].abs() >= 2.0

    summary["nmot_max_diff"] = by_vehicle["nmot_max"].diff().fillna(0.0)
    summary["rpm_drop_flag"] = summary["nmot_max_diff"] <= -1000.0

    summary["brake_pct_max_diff"] = (
        by_vehicle["brake_pct_max"].diff().fillna(0.0)
    )
    summary["brake_fade_flag"] = summary["brake_pct_max_diff"] <= -15.0

    summary["throttle_pct_mean_diff"] = (
        by_vehicle["throttle_pct_mean"].diff().fillna(0.0)
    )
    summary["throttle_spike_flag"] = summary["throttle_pct_mean_diff"] >= 15.0

    def _compile_tags(row: pd.Series) -> str:
        tags = []
        if row.get("pace_delta_flag"):
            tags.append("pace_delta")
        if row.get("rpm_drop_flag"):
            tags.append("rpm_drop")
        if row.get("brake_fade_flag"):
            tags.append("brake_fade")
        if row.get("throttle_spike_flag"):
            tags.append("throttle_spike")
        return "|".join(tags)

    summary["highlight_tags"] = summary.apply(_compile_tags, axis=1)
    return summary


def _read_optional_csv(path: Optional[Path]) -> Optional[pd.DataFrame]:
    if path is None:
        return None
    df = pd.read_csv(path)
    df.columns = [col.strip() for col in df.columns]
    return df


def process_event(
    telemetry_csv: Path,
    output_dir: Path,
    lap_time_csv: Optional[Path] = None,
    weather_csv: Optional[Path] = None,
    results_csv: Optional[Path] = None,
) -> None:
    dataset = load_telemetry_wide(telemetry_csv)
    df = dataset.data
    try:
        _ensure_columns(df, TELEMETRY_CHANNELS, context="telemetry")
    except KeyError as exc:  # pragma: no cover - defensive guard
        session_name = telemetry_csv.parent.name or telemetry_csv.stem
        raise ValueError(
            f"Session '{session_name}' is missing required telemetry columns: {exc}"
        ) from exc
    df = _derive_columns(df)

    output_dir.mkdir(parents=True, exist_ok=True)
    telemetry_out = output_dir / "telemetry_wide.parquet"
    df.to_parquet(telemetry_out, index=False)

    summary = _lap_summary(df)
    summary = _annotate_highlights(summary)

    lap_times = _read_optional_csv(lap_time_csv)
    if lap_times is not None and "value" in lap_times.columns:
        lap_times = lap_times.rename(
            columns={"value": "lap_time_ms", "timestamp": "lap_timestamp"}
        )
        summary = summary.merge(
            lap_times[
                ["vehicle_id", "lap", "lap_time_ms", "lap_timestamp"]
            ],
            how="left",
            on=["vehicle_id", "lap"],
        )

    summary_out = output_dir / "lap_summary.csv"
    summary.to_csv(summary_out, index=False)

    if weather_csv:
        weather_df = _read_optional_csv(weather_csv)
        weather_df.to_csv(output_dir / "weather.csv", index=False)

    if results_csv:
        results_df = _read_optional_csv(results_csv)
        results_df.to_csv(output_dir / "results.csv", index=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare post-event telemetry datasets."
    )
    parser.add_argument("telemetry_csv", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--lap-time", type=Path)
    parser.add_argument("--weather", type=Path)
    parser.add_argument("--results", type=Path)
    return parser


def main(argv: Optional[Iterable[str]] = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    process_event(
        telemetry_csv=args.telemetry_csv,
        output_dir=args.output_dir,
        lap_time_csv=args.lap_time,
        weather_csv=args.weather,
        results_csv=args.results,
    )


if __name__ == "__main__":
    main()
