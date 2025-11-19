"""Thread-safe Streamlit WebSocket wrapper for the RaceCraft dashboard."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from typing import Any, Dict, Optional

import websocket

LOGGER = logging.getLogger(__name__)
LOGGER.addHandler(logging.NullHandler())


class StreamlitWebSocketClient:
    """Thread-safe WebSocket client with reconnection support for Streamlit."""

    CONNECT_TIMEOUT = 5.0
    READ_TIMEOUT = 1.0
    BACKOFF_INITIAL = 1.0
    BACKOFF_MULTIPLIER = 1.5
    BACKOFF_MAX = 30.0
    REQUIRED_FIELDS = ("message_id", "timestamp", "vehicle_id", "lap", "telemetry", "alerts")

    def __init__(self, url: str, message_queue: queue.Queue) -> None:
        """Initialize WebSocket client."""
        self._url = url.strip()
        self._queue = message_queue
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._ws: Optional[websocket.WebSocket] = None
        self._connected = False

    def connect(self) -> bool:
        """Establish WebSocket connection. Return True if successful."""
        if not self._is_url_valid():
            self._log(logging.ERROR, f"Invalid websocket URL: {self._url}")
            return False
        if self.is_connected():
            return True
        try:
            ws = websocket.create_connection(self._url, timeout=self.CONNECT_TIMEOUT)
            ws.settimeout(self.READ_TIMEOUT)
        except Exception as exc:  # pragma: no cover - network stack
            self._log(logging.ERROR, f"Connection error for {self._url}: {exc}")
            return False
        with self._lock:
            self._ws = ws
            self._connected = True
        self._log(logging.INFO, f"Connected to {self._url}")
        return True

    def disconnect(self) -> bool:
        """Close WebSocket connection gracefully."""
        self._stop_event.set()
        with self._lock:
            ws = self._ws
            self._ws = None
            was_connected = self._connected
            self._connected = False
        if ws is not None:
            try:
                ws.close()
            except Exception as exc:  # pragma: no cover - socket close failure
                self._log(logging.WARNING, f"Error while closing socket: {exc}")
        if was_connected:
            self._log(logging.INFO, "Disconnected from websocket server.")
        return True

    def is_connected(self) -> bool:
        """Check if currently connected."""
        with self._lock:
            return self._connected and self._ws is not None

    def send(self, message: Dict[str, Any]) -> bool:
        """Send a message to server (for subscribe queries)."""
        if not isinstance(message, dict):
            self._log(logging.WARNING, "Send aborted: message payload must be a dictionary.")
            return False
        socket = self._get_socket()
        if socket is None:
            self._log(logging.WARNING, "Send aborted: socket is not connected.")
            return False
        try:
            payload = json.dumps(message)
        except (TypeError, ValueError) as exc:
            self._log(logging.WARNING, f"Send aborted: unable to encode payload ({exc}).")
            return False
        try:
            socket.send(payload)
            return True
        except websocket.WebSocketException as exc:
            self._log(logging.ERROR, f"Send failed, dropping connection: {exc}")
            self._handle_disconnect()
            return False

    def run_async(self) -> None:
        """Background thread: receive messages and queue them."""
        if self._stop_event.is_set():
            self._stop_event.clear()

        backoff = self.BACKOFF_INITIAL
        while not self._stop_event.is_set():
            if not self.is_connected():
                if not self.connect():
                    wait_time = min(backoff, self.BACKOFF_MAX)
                    self._log(logging.INFO, f"Reconnecting in {wait_time:.1f}s")
                    self._stop_event.wait(wait_time)
                    backoff = min(backoff * self.BACKOFF_MULTIPLIER, self.BACKOFF_MAX)
                    continue
            backoff = self.BACKOFF_INITIAL
            payload = self._receive_payload()
            if payload is None:
                continue
            message = self._decode_message(payload)
            if message is None:
                continue
            self._enqueue_message(message)

    def _receive_payload(self) -> Optional[str]:
        socket = self._get_socket()
        if socket is None:
            return None
        try:
            return socket.recv()
        except websocket.WebSocketTimeoutException:
            return None
        except websocket.WebSocketConnectionClosedException:
            self._log(logging.WARNING, "WebSocket connection closed by server.")
        except websocket.WebSocketException as exc:
            self._log(logging.ERROR, f"WebSocket error: {exc}")
        except Exception as exc:  # pragma: no cover - defensive
            self._log(logging.ERROR, f"Unexpected receive error: {exc}")
        self._handle_disconnect()
        return None

    def _decode_message(self, payload: str) -> Optional[Dict[str, Any]]:
        if not payload:
            self._log(logging.WARNING, "Received empty payload; skipping.")
            return None
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            self._log(logging.WARNING, f"Malformed JSON payload: {exc}")
            return None
        if not isinstance(data, dict):
            self._log(logging.WARNING, "Payload is not a JSON object; skipping message.")
            return None
        missing = [field for field in self.REQUIRED_FIELDS if field not in data]
        if missing:
            self._log(logging.WARNING, f"Payload missing required fields: {missing}")
            return None
        if not isinstance(data["telemetry"], dict) or not isinstance(data["alerts"], list):
            self._log(logging.WARNING, "Telemetry or alerts field malformed; skipping.")
            return None
        if not all(isinstance(data[field], str) for field in ("message_id", "timestamp", "vehicle_id")):
            self._log(logging.WARNING, "Message identifiers must be strings; skipping payload.")
            return None
        if not isinstance(data["lap"], int):
            try:
                data["lap"] = int(data["lap"])
            except (TypeError, ValueError):
                self._log(logging.WARNING, "Lap value is not numeric; skipping payload.")
                return None
        return data

    def _enqueue_message(self, message: Dict[str, Any]) -> None:
        try:
            self._queue.put_nowait(message)
        except queue.Full:
            self._log(logging.WARNING, "Message queue full; dropping telemetry payload.")

    def _get_socket(self) -> Optional[websocket.WebSocket]:
        with self._lock:
            return self._ws

    def _handle_disconnect(self) -> None:
        with self._lock:
            ws = self._ws
            self._ws = None
            previously_connected = self._connected
            self._connected = False
        if ws is not None:
            try:
                ws.close()
            except Exception:  # pragma: no cover - best-effort cleanup
                pass
        if previously_connected:
            self._log(logging.INFO, "Disconnected from websocket server.")

    def _is_url_valid(self) -> bool:
        return self._url.startswith(("ws://", "wss://"))

    def _log(self, level: int, message: str) -> None:
        timestamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        formatted = f"[WebSocketClient] {timestamp} | {logging.getLevelName(level)} | {message}"
        LOGGER.log(level, formatted)
