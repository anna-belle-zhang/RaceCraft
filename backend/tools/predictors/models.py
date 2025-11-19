from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class LapSummary:
    vehicle_id: str
    lap: int
    lap_time_s: Optional[float]
    avg_speed: Optional[float]
    max_speed: Optional[float]
    throttle_avg: Optional[float]
    timestamp_end: Optional[str]
    sector_times: List[float] = field(default_factory=list)
    metadata: Dict[str, object] = field(default_factory=dict)


__all__ = ["LapSummary"]
