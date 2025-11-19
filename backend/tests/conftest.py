"""Shared fixtures for real-time integration tests."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import pytest

from backend.server.replay_client import ReplayClient
from backend.server.websocket_server import WebSocketTelemetryServer

TEST_PARQUET = Path("processed_data/barber-r1/telemetry_wide_sorted.parquet")


def _coerce_float(value: object, default: float = 0.0) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


@pytest.fixture(scope="session")
def telemetry_file() -> Path:
    """Return the normalized telemetry parquet used across integration tests."""
    if not TEST_PARQUET.exists():
        pytest.skip(f"Required telemetry file missing: {TEST_PARQUET}")
    return TEST_PARQUET


@pytest.fixture(scope="session")
def telemetry_frame(telemetry_file: Path) -> pd.DataFrame:
    """Load the telemetry parquet once per test run."""
    frame = pd.read_parquet(telemetry_file)
    if frame.empty:
        pytest.skip("Telemetry fixture contains no rows.")
    return frame.reset_index(drop=True)


@pytest.fixture(scope="session")
def telemetry_subset(telemetry_frame: pd.DataFrame) -> pd.DataFrame:
    """Return a lightweight slice that keeps the tests fast."""
    limit = min(len(telemetry_frame), 250)
    return telemetry_frame.head(limit).copy()


@pytest.fixture
def sample_telemetry_rows(telemetry_subset: pd.DataFrame) -> List[Dict[str, object]]:
    """Provide telemetry payloads shaped exactly like the WebSocket server expects."""
    records: List[Dict[str, object]] = []
    for record in telemetry_subset.to_dict("records"):
        payload = {
            "timestamp": str(record.get("timestamp")),
            "vehicle_id": str(record.get("vehicle_id")),
            "lap": int(record.get("lap", 0)),
            "speed_kmh": _coerce_float(record.get("speed_kmh") or record.get("speed")),
            "throttle_pct": _coerce_float(record.get("throttle_pct")),
            "brake_pct": _coerce_float(record.get("brake_pct")),
            "latitude_deg": _coerce_float(
                record.get("latitude_deg") or record.get("latitude") or record.get("lat")
            ),
            "longitude_deg": _coerce_float(
                record.get("longitude_deg") or record.get("longitude") or record.get("lon")
            ),
        }
        records.append(payload)
    return records


@pytest.fixture
def ws_server() -> WebSocketTelemetryServer:
    """Instantiate a telemetry server with a generous buffer for integration tests."""
    server = WebSocketTelemetryServer(host="127.0.0.1", port=8765, buffer_size=1024)
    server.message_buffer.clear()
    server.clients.clear()
    return server


@pytest.fixture
def replay_client(telemetry_file: Path) -> ReplayClient:
    """Replay client wired to the canonical telemetry parquet."""
    return ReplayClient(
        source=str(telemetry_file),
        speed_factor=50,
        server_url="ws://localhost:8765/telemetry",
    )


@pytest.fixture
def sample_replay_dataframe(telemetry_subset: pd.DataFrame) -> pd.DataFrame:
    """Lightweight DataFrame slice for replay-client specific assertions."""
    return telemetry_subset.head(150).copy()


@pytest.fixture
def streamlit_state(monkeypatch) -> Dict[str, Any]:
    """Patch Streamlit state for alert/detection tests."""
    from frontend.dashboard.sections import live_detection

    class _StubStreamlit:
        def __init__(self) -> None:
            self.session_state: Dict[str, Any] = {}

    stub = _StubStreamlit()
    monkeypatch.setattr(live_detection, "st", stub)
    return stub.session_state


@pytest.fixture
def fake_sleep(monkeypatch):
    """Bypass asyncio.sleep in replay tests so they run instantly."""

    async def _no_sleep(seconds: float) -> None:  # pragma: no cover - helpers only
        return None

    monkeypatch.setattr("asyncio.sleep", _no_sleep)
