# GR Cup Telemetry Processing Report

## Overview
Processed 12 session packages covering 5,833 laps and 18,608,200 telemetry samples.

Automation: `tools/process_tracks.py` batches telemetry normalisation, lap aggregation, highlight rollups, and replay scaffolding for each race.

## Session Summary
| Session | Lap rows | Telemetry rows | Highlight laps | Top highlight tags | Weather | Results |
| --- | ---: | ---: | ---: | --- | :---: | :---: |
| Barber R1 | 539 | 1,043,278 | 163 | brake_fade (68), throttle_spike (48), pace_delta (42) | ✅ | ✅ |
| Barber R2 | 551 | — | 107 | brake_fade (53), pace_delta (28), throttle_spike (24) | ✅ | ✅ |
| Cota R1 | 553 | 2,326,142 | 232 | brake_fade (106), throttle_spike (59), pace_delta (36) | ✅ | ✅ |
| Cota R2 | 565 | 2,243,520 | 275 | brake_fade (125), throttle_spike (89), rpm_drop (34) | ✅ | ✅ |
| Road America R1 | 208 | 1,189,179 | 127 | throttle_spike (54), brake_fade (45), pace_delta (27) | ✅ | ✅ |
| Road America R2 | 433 | 1,489,840 | 185 | brake_fade (67), pace_delta (61), throttle_spike (44) | ✅ | ✅ |
| Sebring R1 | 388 | 0 | 22 | pace_delta (22) | ✅ | ✅ |
| Sebring R2 | 384 | 1,826,681 | 147 | brake_fade (63), throttle_spike (37), pace_delta (28) | ✅ | ✅ |
| Sonoma R1 | 682 | 3,609,665 | 321 | brake_fade (136), throttle_spike (89), pace_delta (69) | ✅ | ✅ |
| Sonoma R2 | 673 | 1,779,202 | 270 | brake_fade (117), throttle_spike (101), pace_delta (49) | ⚠️ | ✅ |
| Vir R1 | 417 | 1,524,315 | 154 | brake_fade (77), throttle_spike (42), pace_delta (28) | ✅ | ✅ |
| Vir R2 | 440 | 1,576,378 | 97 | brake_fade (56), pace_delta (22), throttle_spike (19) | ✅ | ✅ |

## Notable Notes
- Sebring R1 lacks raw telemetry; lap metrics derived purely from timing feeds.
- Sonoma R2 upstream drop is missing weather CSV; results present.
- All other sessions include weather and results, with highlight summaries regenerated from fresh lap aggregates.

## Validation
- `lap_summary.csv` schemas aligned to the 28-column contract for every session.
- `telemetry_wide_sorted.parquet` produced for sessions with telemetry inputs; counts shown above.
- `python3 tools/data_loader.py` executed successfully against the refreshed processed packages.