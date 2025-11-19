# Dashboard (Task 3)

Interactive Streamlit workspace for exploring GR Cup telemetry once it has been normalised by the analytics engine. This README outlines the architecture, the processing pipeline, and how each report consumes the derived datasets.

## Architecture Overview

```
Raw CSV telemetry & timing
        │
        ▼
analytics_engine.build_metrics_cache
        │    (DuckDB + pandas transforms)
        ▼
Parquet cache + derivative tables
        │
        ├── Streamlit dashboard (this package)
        │       ├─ Core navigation / overview
        │       ├─ Post-race analytics pages
        │       └─ Driver coaching views
        └── Supporting JSON (analysis_data.json)
```

- **Source data** lives under the track folders (e.g. `barber-motorsports-park/...`) and includes telemetry, lap timing, and weather CSVs.
- **Processing layer** is implemented in `analytics_engine/`. The entry point `build_metrics_cache` reads the raw CSVs, denormalises them via DuckDB queries, and emits `metrics_cache.parquet` plus several derived DataFrames (driver progression, head-to-head gaps, vehicle summaries).
- **Dashboard layer** (`dashboard/`) provides navigation, caching, and multiple Streamlit pages that visualise the processed outputs. Some coaching dashboards additionally ingest curated JSON (`dashboard/data/analysis_data.json`) generated from scenario modelling.

## Data Flow & Processing Tools

| Stage | Tooling | Key Artefacts | Notes |
|-------|---------|---------------|-------|
| Raw ingest | pandas, DuckDB (inside analytics_engine) | Track CSVs | Cleans headers, enforces timestamp formats, enriches laps with session metadata. |
| Cache build | `analytics_engine.build_metrics_cache` | `analytics_engine/metrics_cache.parquet` | Runs full aggregation pipeline; invoked manually or via dashboard sidebar “Rebuild analytics cache”. |
| Derived analytics | analytics_engine modules (`driver_progression`, `comparative_analysis`, `car_analysis`) | Driver progression, head-to-head, field gaps, vehicle summary DataFrames | Generated on-the-fly from the cache to keep reports in sync. |
| Coaching insights | `dashboard/utils/dashboard_helpers.load_driver_analysis_data` | `dashboard/data/analysis_data.json` (fallback to `dashboard/analysis_data.js`) | Contains lap-by-lap quality scores, suggestions, and telemetry summaries used by the Driver Improvement & Track Replay pages. |

## How Each Report Uses the Processed Data

- **Processing Status** (`dashboard/pages/processing_status.py`)  
  Reads cache metadata to show which sessions are available, row counts, and validation flags.
- **Driver Profile** (`dashboard/pages/driver_profile.py`)  
  Uses `lap_metrics` and driver progression tables to surface individual vehicle trends, best laps, and input distributions.
- **Race Analysis** (`dashboard/pages/race_analysis.py`)  
  Leverages `lap_metrics` for leaderboards and lap consistency plots; taps field gap computations for context.
- **Comparisons** (`dashboard/pages/comparisons.py`)  
  Relies on head-to-head matrices to chart differential pace between vehicles across races.
- **Prediction / Live pages** (`prediction.py`, `live_data.py`, `live_detection.py`)  
  Consume caches plus streaming stubs to demonstrate alerting workflows.
- **Driver Improvement Dashboard** (`dashboard/pages/driver_improvement_embed.py`)  
  Operates on `analysis_data.json` to render lap quality distributions, improvement suggestions, and best/worst comparisons.
- **Track Position Replay** (`dashboard/pages/track_position_replay_embed.py`)  
  Uses the same coaching dataset to build lap selectors, telemetry summaries, and synthetic track visualisations.

## Requirements

- Python 3.10+
- Install dependencies: `pip install streamlit pandas plotly duckdb pyarrow` (or activate the project virtual environment)
- Analytics cache regenerated through `analytics_engine.build_metrics_cache` (see `analytics_engine/README.md`)

## Run Locally

```bash
cd /mnt/e/A/Carrace
streamlit run dashboard/streamlit_app.py
```

The left sidebar allows you to:

- Point to a custom processed directory or cache parquet
- Rebuild the analytics cache when new races are processed

Future extensions can pull additional processed artefacts (weather summaries, strategy notes, etc.) by wiring them into the analytics engine and referencing them through `dashboard/utils/data.py`.
