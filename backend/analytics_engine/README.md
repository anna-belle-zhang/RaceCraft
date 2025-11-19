# Analytics Engine (Task 2)

This package implements Task 2 from the GR Cup project plan: computing replay
analytics from the standardized `processed/` lap summaries.

## Quick Start

```bash
cd /mnt/e/A/Carrace
python3 - <<'PY'
from pathlib import Path
from analytics_engine import build_metrics_cache

outputs = build_metrics_cache(
    processed_root=Path("processed"),
    cache_path=Path("analytics_engine/metrics_cache.parquet"),
)
for name, df in outputs.items():
    print(f"{name}: {df.shape}")
PY
```

This loads every `lap_summary.csv` under `processed/`, computes per-lap metrics,
driver progression, head-to-head comparisons, and vehicle rollups, and stores a
compact parquet cache for the dashboard (Task 3).

## Outputs

- `lap_metrics` — lap-level aggregates (`avg_lap_s`, `lap_std_pct`, throttle/brake indices)
- `driver_progression` — improvement trends, consistency scores, skill bands
- `head_to_head` — pairwise gaps between drivers for each race session
- `field_gaps` — deltas to the session leader and field averages
- `vehicle_summary` — per-car reliability and performance rollups

All outputs share `session_id` naming (`{track_slug}_r{n}`) so downstream
components can join on track/race identifiers without additional mapping.

## Extending

- Additional telemetry features (e.g. sector times) can be merged by enriching
  the `lap_summary.csv` file—new columns are loaded automatically.
- To add bespoke progression heuristics, extend `driver_progression.py` where
  the linear trend and weighted averages are calculated.
- If the schedule order differs from alphabetical track ordering, provide a
  pre-sorted dataframe to `build_driver_progression` with a custom
  `race_sequence` column before calling the function.
