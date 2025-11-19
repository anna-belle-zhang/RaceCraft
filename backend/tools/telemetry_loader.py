"""Utility for loading and normalizing Toyota GR Cup telemetry exports.

The loader pivots the long-form telemetry CSVs shipped in this repository into
a wide, analysis-friendly table that aligns with the expectations of common
motorsport tooling (FastF1, pandasF1 dashboards, Streamlit visualizations, etc.).
It preserves lap, session, and vehicle metadata while converting time stamps to
timezone-aware ``datetime64`` columns and standardising telemetry channel names.

Example
-------
Load and pivot a telemetry file, then write the result to ``.parquet`` for fast
downstream access::

    from pathlib import Path
    from tools.telemetry_loader import load_telemetry_wide

    dataset = load_telemetry_wide(
        Path("sonoma/Sonoma/Race 2/sonoma_telemetry_R2.csv")
    )
    dataset.data.to_parquet("sonoma_r2_wide.parquet", index=False)

"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

import pandas as pd


METADATA_FIELDS: Sequence[str] = (
    "timestamp",
    "vehicle_id",
    "vehicle_number",
    "lap",
    "outing",
    "meta_session",
    "meta_event",
)


def _snake_case(name: str) -> str:
    """Convert a telemetry channel label into lower_snake_case."""
    clean = name.strip().replace(" ", "_").replace("/", "_").replace("-", "_")
    while "__" in clean:
        clean = clean.replace("__", "_")
    return clean.lower()


def _prepare_frame(raw: pd.DataFrame, channel_case: str = "snake") -> pd.DataFrame:
    """Standardise types prior to pivoting the telemetry channels."""
    frame = raw.copy()
    for column in ("timestamp", "meta_time", "expire_at"):
        if column in frame.columns:
            frame[column] = pd.to_datetime(
                frame[column], utc=True, errors="coerce"
            )

    if channel_case == "snake":
        frame["telemetry_name"] = frame["telemetry_name"].apply(_snake_case)

    float_columns = {"telemetry_value"}
    for column in float_columns & set(frame.columns):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    frame.sort_values(
        ["vehicle_id", "lap", "timestamp", "telemetry_name"], inplace=True
    )
    frame = frame.drop_duplicates(
        subset=["vehicle_id", "lap", "timestamp", "telemetry_name"], keep="first"
    )

    return frame


@dataclass
class TelemetryDataset:
    """Container holding the wide telemetry table and supporting metadata."""

    data: pd.DataFrame
    metadata_columns: List[str]
    channels: List[str]
    source_path: Path


def load_telemetry_wide(
    csv_path: Path,
    *,
    metadata_fields: Sequence[str] = METADATA_FIELDS,
    channel_case: str = "snake",
    dropna: bool = True,
) -> TelemetryDataset:
    """Load a raw telemetry CSV and pivot it into wide (one row per timestamp).

    Parameters
    ----------
    csv_path:
        Path to a telemetry CSV file from the repository.
    metadata_fields:
        Columns that should remain as identifiers in the wide table. Any missing
        fields are silently ignored.
    channel_case:
        The casing applied to telemetry channel names. ``"snake"`` (default)
        converts to ``lower_snake_case`` to match many open-source dashboards.
        Use ``"original"`` to preserve the repository's mixed naming.
    dropna:
        Drop rows where every telemetry channel is missing after pivoting.

    Returns
    -------
    TelemetryDataset
        Dataclass containing the wide dataframe, the metadata column names,
        channel names, and the source path reference.
    """
    csv_path = Path(csv_path)
    raw = pd.read_csv(csv_path)
    frame = _prepare_frame(raw, channel_case=channel_case)

    meta_cols = [col for col in metadata_fields if col in frame.columns]
    if not meta_cols:
        raise ValueError(
            "No metadata fields found in dataframe. "
            "Verify the telemetry CSV schema."
        )

    wide = frame.pivot_table(
        index=meta_cols,
        columns="telemetry_name",
        values="telemetry_value",
        aggfunc="first",
    )
    wide = wide.reset_index()
    if dropna:
        telemetry_cols = [
            col for col in wide.columns if col not in meta_cols
        ]
        wide = wide.dropna(how="all", subset=telemetry_cols)

    # Flatten MultiIndex columns introduced by pivot_table
    wide.columns = [
        _snake_case(str(col)) if channel_case == "snake" else str(col)
        for col in wide.columns
    ]

    telemetry_columns = [
        column for column in wide.columns if column not in meta_cols
    ]

    return TelemetryDataset(
        data=wide,
        metadata_columns=list(meta_cols),
        channels=telemetry_columns,
        source_path=csv_path,
    )


def load_multiple(
    paths: Iterable[Path],
    *,
    metadata_fields: Sequence[str] = METADATA_FIELDS,
    channel_case: str = "snake",
) -> pd.DataFrame:
    """Load and concatenate several telemetry files into a harmonised dataframe."""
    datasets = [
        load_telemetry_wide(
            path,
            metadata_fields=metadata_fields,
            channel_case=channel_case,
            dropna=False,
        ).data.assign(source_file=path.name)
        for path in paths
    ]
    combined = pd.concat(datasets, ignore_index=True, sort=False)
    telemetry_cols = [
        col
        for col in combined.columns
        if col not in set(metadata_fields) | {"source_file"}
    ]
    if channel_case == "snake":
        combined[telemetry_cols] = combined[telemetry_cols].sort_index(axis=1)
    return combined


def _build_arg_parser() -> "argparse.ArgumentParser":
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Pivot GR Cup telemetry CSVs into a wide table suited for dashboards "
            "and modelling notebooks."
        )
    )
    parser.add_argument(
        "input",
        type=Path,
        nargs="+",
        help="Path(s) to telemetry CSV file(s).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help=(
            "Optional output path. If multiple inputs are provided, a single "
            "concatenated CSV is written."
        ),
    )
    parser.add_argument(
        "--case",
        choices=("snake", "original"),
        default="snake",
        help="Telemetry channel naming convention (default: snake).",
    )
    parser.add_argument(
        "--format",
        choices=("csv", "parquet"),
        default="csv",
        help="Output file format when --output is supplied.",
    )
    return parser


def _write_dataframe(df: pd.DataFrame, output: Path, fmt: str) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "csv":
        df.to_csv(output, index=False)
    else:
        df.to_parquet(output, index=False)


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    frames = load_multiple(args.input, channel_case=args.case)
    if args.output:
        _write_dataframe(frames, args.output, args.format)
    else:
        print(frames.head().to_string(index=False))


if __name__ == "__main__":
    main()
