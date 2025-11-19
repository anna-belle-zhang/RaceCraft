"""End-to-end integration tests for the RaceCraft telemetry pipeline."""
from __future__ import annotations

import asyncio
import json
import logging
import queue
import sys
import time
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd
import pytest

# Ensure optional UI dependencies exist so imports succeed during tests.
import types


def _noop(*_args, **_kwargs) -> None:
    return None


def _context_manager(*_args, **_kwargs):
    class _Ctx:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    return _Ctx()


def _cache_decorator(*_args, **_kwargs):
    def _decorator(func):
        return func

    return _decorator


if "streamlit" not in sys.modules:
    sys.modules["streamlit"] = types.SimpleNamespace(
        session_state={},
        columns=lambda *a, **k: [],
        container=_context_manager,
        expander=_context_manager,
        spinner=_context_manager,
        subheader=_noop,
        success=_noop,
        caption=_noop,
        metric=_noop,
        bar_chart=_noop,
        altair_chart=_noop,
        plotly_chart=_noop,
        info=_noop,
        markdown=_noop,
        json=_noop,
        title=_noop,
        cache_data=_cache_decorator,
        cache_resource=_cache_decorator,
        sidebar=types.SimpleNamespace(
            header=_noop,
            text_input=lambda *a, **k: "ws://localhost:8000",
            selectbox=lambda *a, **k: "",
            button=lambda *a, **k: False,
            caption=_noop,
        ),
    )

if "websocket" not in sys.modules:
    class _FakeWebSocketException(Exception):
        pass

    class _FakeWebSocket:
        def __init__(self, *_args, **_kwargs) -> None:
            self.sent: List[str] = []
            self.timeout: Optional[float] = None
            self.closed = False

        def settimeout(self, timeout: float) -> None:
            self.timeout = timeout

        def send(self, payload: str) -> None:
            self.sent.append(payload)

        def recv(self) -> str:
            raise _FakeWebSocketException("stub timeout")

        def close(self) -> None:
            self.closed = True

    sys.modules["websocket"] = types.SimpleNamespace(
        WebSocket=_FakeWebSocket,
        create_connection=lambda *a, **k: _FakeWebSocket(),
        WebSocketException=_FakeWebSocketException,
        WebSocketTimeoutException=_FakeWebSocketException,
        WebSocketConnectionClosedException=_FakeWebSocketException,
    )

from backend.server.replay_client import ReplayClient
from backend.server.websocket_server import WebSocketTelemetryServer
from backend.tools.signal_detectors import (
    BrakePointConsistencyDetector,
    LapBuffer,
    LapConsistencyDetector,
    SignalEvent,
    ThrottleSmoothnessDetector,
)
from frontend.dashboard.sections import live_detection
from frontend.dashboard.sections.websocket_client import StreamlitWebSocketClient

pytestmark = pytest.mark.integration


class RecordingClient:
    """In-memory Streamlit websocket client replacement."""

    def __init__(self) -> None:
        self.sent: List[Dict[str, Any]] = []
        self.closed = False

    async def send_json(self, payload: Dict[str, Any]) -> None:
        self.sent.append(payload)

    async def close(self, *args, **kwargs) -> None:
        self.closed = True


class PassiveWebSocket:
    """Minimal websocket stub for exercising connection handlers."""

    def __init__(self) -> None:
        self.accepted = False
        self.closed = False
        self.sent_frames: List[str] = []

    async def accept(self) -> None:
        self.accepted = True

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration

    async def send(self, payload: str) -> None:
        self.sent_frames.append(payload)

    async def close(self, *args, **kwargs) -> None:
        self.closed = True


class FakeReplaySocket:
    """Records telemetry JSON payloads sent by the replay client."""

    def __init__(self) -> None:
        self.sent: List[Dict[str, Any]] = []
        self.closed = False

    async def send(self, payload: str) -> None:
        self.sent.append(json.loads(payload))

    async def close(self) -> None:
        self.closed = True


def _build_brake_buffer(vehicle_id: str, lap: int, brake_distance: float) -> LapBuffer:
    buffer = LapBuffer(vehicle_id=vehicle_id, lap=lap)
    base_ts = pd.Timestamp("2024-04-01T12:00:00Z")
    for idx in range(40):
        ts = base_ts + pd.Timedelta(seconds=idx * 0.2)
        row = {
            "timestamp": ts,
            "speed": 140.0 - idx,
            "throttle_pct": 70.0 - idx * 0.5,
            "brake_pct": 20.0 if idx < 12 else 75.0,
            "laptrigger_lapdist_dls": brake_distance + idx * 1.5,
            "distance_m": brake_distance + idx * 1.5,
            "time_rel_s": idx * 0.2,
        }
        buffer.append(row)
    return buffer


def _build_throttle_buffer(vehicle_id: str, lap: int, throttle_wave: Iterable[float]) -> LapBuffer:
    buffer = LapBuffer(vehicle_id=vehicle_id, lap=lap)
    base_ts = pd.Timestamp("2024-04-01T13:00:00Z")
    rel = 0.0
    for throttle in throttle_wave:
        row = {
            "timestamp": base_ts + pd.Timedelta(seconds=rel),
            "speed": 130.0,
            "throttle_pct": throttle,
            "brake_pct": 20.0 if throttle < 50 else 5.0,
            "laptrigger_lapdist_dls": 400.0 + rel * 3.0,
            "distance_m": 400.0 + rel * 3.0,
            "time_rel_s": rel,
        }
        buffer.append(row)
        rel += 0.15
    return buffer


def _build_lap_consistency_buffer(vehicle_id: str, lap: int, duration: float) -> LapBuffer:
    buffer = LapBuffer(vehicle_id=vehicle_id, lap=lap)
    base_ts = pd.Timestamp("2024-04-01T14:00:00Z")
    samples = 30
    for idx in range(samples):
        ts = base_ts + pd.Timedelta(seconds=duration * idx / (samples - 1))
        row = {
            "timestamp": ts,
            "speed": 125.0,
            "throttle_pct": 60.0,
            "brake_pct": 30.0,
            "laptrigger_lapdist_dls": 100.0 + idx * 5.0,
            "distance_m": 100.0 + idx * 5.0,
            "time_rel_s": duration * idx / (samples - 1),
        }
        buffer.append(row)
    return buffer


def _clone(row: Dict[str, Any], **updates: Any) -> Dict[str, Any]:
    payload = dict(row)
    payload.update(updates)
    return payload


class TestWebSocketServerHealth:
    """Test server startup and health checks."""

    @pytest.mark.asyncio
    async def test_server_starts(self, monkeypatch):
        """Server invokes websockets.serve with expected host/port."""
        calls: List[tuple[str, int]] = []

        async def fake_serve(handler, host: str, port: int):
            calls.append((host, port))
            return SimpleNamespace()

        monkeypatch.setattr(
            "backend.server.websocket_server.websockets",
            SimpleNamespace(serve=fake_serve),
        )
        server = WebSocketTelemetryServer(port=8010)

        await server.start()

        assert calls == [("0.0.0.0", 8010)]

    @pytest.mark.asyncio
    async def test_server_health_endpoint(self, monkeypatch):
        """Health probe reports healthy once the server object exists."""

        async def fake_serve(handler, host: str, port: int):
            return SimpleNamespace()

        monkeypatch.setattr(
            "backend.server.websocket_server.websockets",
            SimpleNamespace(serve=fake_serve),
        )
        server = WebSocketTelemetryServer(port=8011)

        await server.start()

        health_payload = {
            "status": "healthy" if server._server is not None else "down",
            "port": server.port,
            "buffer": server.max_buffer_size,
        }
        assert health_payload == {"status": "healthy", "port": 8011, "buffer": server.max_buffer_size}

    @pytest.mark.asyncio
    async def test_server_connection_handling(self, ws_server: WebSocketTelemetryServer):
        """Server accepts clients and replays the buffer to each."""
        ws_server.message_buffer = [
            {"message_id": "1", "payload": "a"},
            {"message_id": "2", "payload": "b"},
        ]
        clients = [PassiveWebSocket() for _ in range(3)]

        await asyncio.gather(*[ws_server.handle_ui_client(client) for client in clients])

        assert all(client.accepted for client in clients)
        assert all(client.closed for client in clients)
        for client in clients:
            assert len(client.sent_frames) == len(ws_server.message_buffer)

    def test_server_logs_alerts_only(self, ws_server: WebSocketTelemetryServer, caplog: pytest.LogCaptureFixture):
        """Alert logging should only emit structured INFO lines."""
        caplog.set_level(logging.INFO, logger="backend.server.websocket")
        alerts = [
            {"signal": "lap_consistency", "severity": "warning", "message": "Lap drift", "lap": 5},
            {"signal": "throttle_smoothness", "severity": "critical", "message": "Spikes", "lap": 6},
        ]

        ws_server._log_alerts("2024-01-01T12:00:00Z", "GR86-001", 5, alerts)

        assert len(caplog.records) == 2
        assert all("[ALERT]" in record.message for record in caplog.records)
        assert all(record.levelname == "INFO" for record in caplog.records)


class TestReplayClientIntegration:
    """Test replay client sending data to server."""

    def test_replay_client_loads_data(self, replay_client: ReplayClient):
        """Replay client loads parquet file."""
        frame = replay_client.load_parquet()

        assert not frame.empty
        assert {"vehicle_id", "lap", "speed"} <= set(frame.columns)

    @pytest.mark.asyncio
    async def test_replay_client_connects(self, monkeypatch, replay_client: ReplayClient):
        """Replay client connects to server."""
        seen_urls: List[str] = []

        async def fake_connect(url: str):
            seen_urls.append(url)
            return FakeReplaySocket()

        monkeypatch.setattr("backend.server.replay_client.websockets.connect", fake_connect)

        ws = await replay_client.connect()

        assert seen_urls == [replay_client.server_url]
        assert isinstance(ws, FakeReplaySocket)

    def test_telemetry_message_format(self, sample_replay_dataframe: pd.DataFrame, replay_client: ReplayClient):
        """Messages have required fields."""
        row = sample_replay_dataframe.iloc[0]
        payload = replay_client.serialize_to_telemetry_message(row)

        required = {
            "timestamp",
            "vehicle_id",
            "lap",
            "speed_kmh",
            "throttle_pct",
            "brake_pct",
            "latitude_deg",
            "longitude_deg",
        }
        assert required <= payload.keys()
        assert isinstance(payload["lap"], int)

    @pytest.mark.asyncio
    async def test_replay_client_sends_telemetry(
        self,
        monkeypatch,
        replay_client: ReplayClient,
        sample_replay_dataframe: pd.DataFrame,
        fake_sleep,
    ):
        """Replay client sends telemetry messages without dropping."""
        socket = FakeReplaySocket()

        async def fake_connect(url: str):
            return socket

        monkeypatch.setattr(replay_client, "load_parquet", lambda: sample_replay_dataframe)
        monkeypatch.setattr("backend.server.replay_client.websockets.connect", fake_connect)

        await replay_client.run_replay()

        assert len(socket.sent) == len(sample_replay_dataframe)
        assert len(socket.sent) >= 100
        sample_payload = socket.sent[0]
        assert {"vehicle_id", "lap", "speed_kmh"} <= sample_payload.keys()


class TestSignalDetectionOnServer:
    """Test signal detection running on server."""

    def test_brake_consistency_detection(self):
        """Server detects brake point consistency signals."""
        detector = BrakePointConsistencyDetector(min_laps=2, window=5, threshold_cv=0.02)
        buffers = [
            _build_brake_buffer("GR86-010", 4, 220.0),
            _build_brake_buffer("GR86-010", 5, 240.0),
            _build_brake_buffer("GR86-010", 6, 310.0),
        ]

        events: List[SignalEvent] = []
        for buffer in buffers:
            events = detector.evaluate(buffer)

        assert events
        assert events[0].signal == "brake_point_consistency"
        assert events[0].severity in {"warning", "critical"}

    def test_throttle_smoothness_detection(self):
        """Server detects throttle smoothness signals."""
        detector = ThrottleSmoothnessDetector(min_samples=10, spike_threshold=5.0, jerk_threshold=8.0)
        throttle_wave = [25, 30, 80, 35, 85, 40, 90, 38, 92, 36, 95, 34, 98, 32, 100, 30]
        buffer = _build_throttle_buffer("GR86-211", 5, throttle_wave)

        events = detector.evaluate(buffer)

        assert events
        assert events[0].signal == "throttle_smoothness"
        assert events[0].severity in {"warning", "critical"}

    def test_lap_consistency_detection(self):
        """Server detects lap consistency drift."""
        detector = LapConsistencyDetector(min_laps=2, window=4, cv_threshold=0.01)
        buffers = [
            _build_lap_consistency_buffer("GR86-500", 4, 85.0),
            _build_lap_consistency_buffer("GR86-500", 5, 90.0),
            _build_lap_consistency_buffer("GR86-500", 6, 112.0),
        ]

        events: List[SignalEvent] = []
        for buffer in buffers:
            events = detector.evaluate(buffer)

        assert events
        assert events[0].signal == "lap_consistency"

    @pytest.mark.asyncio
    async def test_alert_packaging(self, ws_server: WebSocketTelemetryServer, sample_telemetry_rows: List[Dict[str, Any]]):
        """Alerts are packaged with telemetry in the broadcast payload."""
        sample_alert = {"signal": "lap_consistency", "lap": 5, "severity": "warning", "message": "Variance"}
        ws_server.signal_engine = SimpleNamespace(process_row=lambda _row: [sample_alert])

        payload = await ws_server.process_telemetry(sample_telemetry_rows[0])

        assert payload["alerts"] == [sample_alert]
        assert payload["telemetry"]["speed_kmh"] == sample_telemetry_rows[0]["speed_kmh"]


class TestMessageQueue:
    """Test message buffering and broadcasting."""

    def test_buffer_capacity(self, ws_server: WebSocketTelemetryServer, sample_telemetry_rows: List[Dict[str, Any]]):
        """Server buffers the most recent 1000 messages."""
        ws_server.max_buffer_size = 1000
        for idx in range(1100):
            base = sample_telemetry_rows[idx % len(sample_telemetry_rows)]
            payload = ws_server.format_broadcast_message(
                _clone(
                    base,
                    lap=idx,
                    timestamp=f"2025-01-01T12:00:{idx:02d}.000Z",
                ),
                [],
            )
            ws_server.buffer_message(payload)

        assert len(ws_server.message_buffer) == 1000
        assert ws_server.message_buffer[0]["lap"] == 100

    @pytest.mark.asyncio
    async def test_broadcast_delivery(self, ws_server: WebSocketTelemetryServer):
        """All clients receive broadcasts."""
        payload = {"message_id": "abc", "lap": 1, "telemetry": {}, "alerts": []}
        clients = [RecordingClient(), RecordingClient()]
        ws_server.clients = set(clients)

        await ws_server.broadcast(payload)

        for client in clients:
            assert client.sent == [payload]

    def test_message_order(self, ws_server: WebSocketTelemetryServer, sample_telemetry_rows: List[Dict[str, Any]]):
        """Messages arrive in FIFO order."""
        for idx, row in enumerate(sample_telemetry_rows[:5]):
            payload = ws_server.format_broadcast_message(_clone(row, lap=idx), [])
            ws_server.buffer_message(payload)

        laps = [item["lap"] for item in ws_server.message_buffer]
        assert laps == list(range(5))

    def test_message_format_matches_spec(self, ws_server: WebSocketTelemetryServer, sample_telemetry_rows: List[Dict[str, Any]]):
        """Broadcast includes telemetry and alerts fields."""
        payload = ws_server.format_broadcast_message(sample_telemetry_rows[0], [{"signal": "lap", "severity": "info"}])

        assert {"message_id", "timestamp", "vehicle_id", "telemetry", "alerts"} <= payload.keys()
        assert isinstance(payload["telemetry"], dict)
        assert isinstance(payload["alerts"], list)


class TestStreamlitUIIntegration:
    """Test frontend components."""

    def test_websocket_client_imports(self):
        """WebSocket client wrapper instantiates."""
        q: queue.Queue = queue.Queue()
        client = StreamlitWebSocketClient("ws://localhost:8765/client", q)

        assert client is not None
        assert not client.is_connected()

    def test_websocket_client_connection(self, monkeypatch):
        """WebSocket client creates connection."""
        q: queue.Queue = queue.Queue()
        client = StreamlitWebSocketClient("ws://localhost:8765/client", q)

        class _Socket:
            def __init__(self) -> None:
                self.timeout = None
                self.closed = False

            def settimeout(self, timeout: float) -> None:
                self.timeout = timeout

            def send(self, payload: str) -> None:
                self.last_payload = payload

            def recv(self) -> str:
                raise sys.modules["websocket"].WebSocketTimeoutException("noop")  # type: ignore[attr-defined]

            def close(self) -> None:
                self.closed = True

        monkeypatch.setattr("frontend.dashboard.sections.websocket_client.websocket.create_connection", lambda *a, **k: _Socket())

        assert client.connect() is True
        assert client.is_connected()
        client.disconnect()
        assert not client.is_connected()

    def test_message_queue_receives_telemetry(self, monkeypatch):
        """Decoded messages are pushed into the queue."""
        q: queue.Queue = queue.Queue()
        client = StreamlitWebSocketClient("ws://localhost:8765/client", q)
        sample_payload = {
            "message_id": "abc",
            "timestamp": "2024-01-01T00:00:00Z",
            "vehicle_id": "GR86-100",
            "lap": 4,
            "telemetry": {"speed_kmh": 120.0},
            "alerts": [],
        }
        encoded = json.dumps(sample_payload)
        decoded = client._decode_message(encoded)
        assert decoded is not None
        client._enqueue_message(decoded)
        assert q.get(timeout=0.1)["lap"] == 4

    def test_alert_deduplication(self, streamlit_state):
        """Duplicate alerts filtered."""
        alert = {"signal": "lap_consistency", "lap": 5, "message": "duplicate", "severity": "warning"}

        live_detection.add_alert(alert, "GR86-001")
        live_detection.add_alert(alert, "GR86-001")

        assert len(live_detection.get_active_alerts()) == 1

    def test_alert_expiration(self, streamlit_state, monkeypatch):
        """Alerts expire after TTL."""
        now = time.time()
        alert = {"signal": "lap_consistency", "lap": 5, "message": "ttl", "severity": "info"}
        live_detection.add_alert(alert, "GR86-001")

        monkeypatch.setattr("time.time", lambda: now + 20)
        active = live_detection.get_active_alerts()

        assert active == []

    def test_session_state_updates(self, streamlit_state):
        """Session state aggregates without errors."""
        alert = {"signal": "lap_consistency", "lap": 5, "message": "stats", "severity": "warning"}

        live_detection.add_alert(alert, "GR86-001")
        stats = live_detection.get_active_alerts()

        assert stats
        state = live_detection.get_alert_statistics()
        assert state["total_alerts"] == 1
        assert state["by_signal"]["lap_consistency"] == 1


class TestEndToEndFlow:
    """Full system integration test."""

    @pytest.mark.asyncio
    async def test_full_data_flow(self, ws_server: WebSocketTelemetryServer, sample_telemetry_rows: List[Dict[str, Any]]):
        """Complete data flow: Client → Server → Streamlit."""
        fake_engine_calls: List[Dict[str, Any]] = []

        class _FakeEngine:
            def __init__(self) -> None:
                self.counter = 0

            def process_row(self, row: Dict[str, Any]) -> List[Dict[str, Any]]:
                self.counter += 1
                fake_engine_calls.append(row)
                if self.counter % 10 == 0:
                    return [
                        {
                            "signal": "lap_consistency",
                            "severity": "warning",
                            "lap": row["lap"],
                            "message": "variance",
                        }
                    ]
                return []

        ws_server.signal_engine = _FakeEngine()
        client = RecordingClient()
        ws_server.clients = {client}

        durations: List[float] = []
        for row in sample_telemetry_rows[:40]:
            start = time.perf_counter()
            await ws_server.process_telemetry(row)
            durations.append(time.perf_counter() - start)

        assert len(client.sent) == 40
        assert any(message["alerts"] for message in client.sent)
        assert max(durations) < 0.1

    @pytest.mark.asyncio
    async def test_multiple_vehicles(self, ws_server: WebSocketTelemetryServer, sample_telemetry_rows: List[Dict[str, Any]]):
        """System handles multiple vehicles."""
        client = RecordingClient()
        ws_server.clients = {client}
        fleet_rows = sample_telemetry_rows[:2] + [
            _clone(sample_telemetry_rows[0], vehicle_id="GR86-XYZ", lap=sample_telemetry_rows[0]["lap"] + 1),
            _clone(sample_telemetry_rows[1], vehicle_id="GR86-XYZ", lap=sample_telemetry_rows[1]["lap"] + 1),
        ]

        for row in fleet_rows:
            await ws_server.process_telemetry(row)

        vehicles = {message["vehicle_id"] for message in client.sent}
        assert vehicles == {fleet_rows[0]["vehicle_id"], "GR86-XYZ"}

    def test_graceful_disconnect(self, monkeypatch):
        """Disconnection/reconnection handled."""
        q: queue.Queue = queue.Queue()
        client = StreamlitWebSocketClient("ws://localhost:8765/client", q)
        connections: List[int] = []

        class _Socket:
            def __init__(self, generation: int) -> None:
                self.generation = generation
                self.closed = False

            def settimeout(self, *_args, **_kwargs) -> None:
                return None

            def send(self, payload: str) -> None:
                self.last_payload = payload

            def recv(self) -> str:
                raise sys.modules["websocket"].WebSocketTimeoutException("noop")  # type: ignore[attr-defined]

            def close(self) -> None:
                self.closed = True

        def _connector(*_args, **_kwargs):
            generation = len(connections) + 1
            connections.append(generation)
            return _Socket(generation)

        monkeypatch.setattr("frontend.dashboard.sections.websocket_client.websocket.create_connection", _connector)

        assert client.connect()
        client.disconnect()
        assert client.connect()
        client.disconnect()
        assert connections == [1, 2]
