"""WebSocket telemetry server for real-time replay broadcasting.

This module validates incoming telemetry, pushes each row through the signal
detection pipeline, buffers recent payloads for late subscribers, and fans out
messages to every connected Streamlit client.
"""
from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import logging
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, List, Mapping, MutableMapping, Optional, Sequence

try:  # websockets is optional during unit tests but required in production
    import websockets
    from websockets.exceptions import ConnectionClosed  # type: ignore
except ImportError:  # pragma: no cover - handled gracefully when package missing
    websockets = None

    class ConnectionClosed(Exception):
        """Fallback so our except clauses remain valid even without websockets."""

        pass

try:  # Prefer package-relative import when available
    from ..tools.signal_detectors import SignalEngine
except ImportError:  # pragma: no cover - script execution fallback
    REPO_ROOT = Path(__file__).resolve().parents[2]
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from backend.tools.signal_detectors import SignalEngine

LOGGER = logging.getLogger("backend.server.websocket")
__all__ = ["WebSocketTelemetryServer", "parse_args", "main"]


class WebSocketTelemetryServer:
    """Bridge between the telemetry replay producer and Streamlit UI clients."""

    REQUIRED_FIELDS = {
        "timestamp",
        "vehicle_id",
        "lap",
        "speed_kmh",
        "throttle_pct",
        "brake_pct",
        "latitude_deg",
        "longitude_deg",
    }
    TELEMETRY_BLOCK_FIELDS = (
        "speed_kmh",
        "throttle_pct",
        "brake_pct",
        "latitude_deg",
        "longitude_deg",
    )

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8000,
        *,
        buffer_size: int = 1000,
        max_workers: int = 4,
        signal_engine: Optional[SignalEngine] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.max_buffer_size = max(1, int(buffer_size or 1))
        self.max_workers = max(1, int(max_workers or 1))
        self.signal_engine = signal_engine or SignalEngine()
        self.clients: set[Any] = set()
        self.message_buffer: List[dict[str, Any]] = []
        self._server: Optional[Any] = None

    async def start(self) -> Any:
        """Start the websocket server with telemetry and UI endpoints."""
        if self._server is not None:
            return self._server
        if websockets is None:
            raise RuntimeError(
                "websockets package is required to start the telemetry server. "
                "Install the dependencies listed in backend/server/requirements_server.txt."
            )

        self._server = await websockets.serve(self._dispatch, self.host, self.port)
        return self._server

    async def shutdown(self) -> None:
        """Stop the websocket server and disconnect all clients."""
        server = self._server
        self._server = None
        if self.clients:
            disconnects = [
                self.handle_disconnect(client) for client in list(self.clients)
            ]
            await asyncio.gather(*disconnects, return_exceptions=True)
        if server is None:
            return
        close = getattr(server, "close", None)
        if callable(close):
            close()
        wait_closed = getattr(server, "wait_closed", None)
        if wait_closed is not None:
            result = wait_closed()
            if inspect.isawaitable(result):
                await result

    async def _dispatch(self, websocket: Any) -> None:
        """Route websocket connections based on the requested path."""
        path = websocket.request.path
        if path == "/telemetry":
            await self.handle_telemetry_client(websocket, path)
        elif path == "/client":
            await self.handle_ui_client(websocket, path)
        else:
            await self._close_with_reason(
                websocket,
                code=4000,
                reason=f"Unsupported route: {path}",
            )

    async def handle_telemetry_client(self, websocket: Any, path: str | None = None) -> None:
        """Receive telemetry rows from the replay client, validate, and broadcast."""
        await self._accept_if_supported(websocket)
        try:
            async for payload in self._iterate_messages(websocket):
                try:
                    message = self._coerce_payload(payload)
                    await self.process_telemetry(message)
                except (ValueError, json.JSONDecodeError):
                    continue
        except ConnectionClosed:
            pass
        finally:
            await self.handle_disconnect(websocket)

    async def handle_ui_client(self, websocket: Any, path: str | None = None) -> None:
        """Register Streamlit subscribers and stream buffered + live payloads."""
        await self._accept_if_supported(websocket)
        self.clients.add(websocket)
        try:
            await self._send_buffer_to_client(websocket)
            async for _ in self._iterate_messages(websocket):
                # UI clients do not need to send payloads; keep the loop alive.
                await asyncio.sleep(0)
        except ConnectionClosed:
            pass
        finally:
            await self.handle_disconnect(websocket)

    async def broadcast(self, message: Mapping[str, Any]) -> None:
        """Send a payload to every connected UI websocket client."""
        if not self.clients:
            return

        stale_clients: List[Any] = []
        for client in list(self.clients):
            try:
                await self._send_to_client(client, message)
            except Exception:
                stale_clients.append(client)
        for client in stale_clients:
            await self.handle_disconnect(client)

    async def process_telemetry(self, telemetry_row: Mapping[str, Any]) -> dict[str, Any]:
        """Validate, enrich, buffer, and broadcast a telemetry payload."""
        validated = self.validate_message(telemetry_row)
        vehicle_id = validated.get("vehicle_id")
        lap = validated.get("lap")

        # Log incoming telemetry data
        lat_in = validated.get('latitude_deg')
        lon_in = validated.get('longitude_deg')
        LOGGER.debug(
            f"[TELEMETRY RECEIVED] Vehicle: {vehicle_id} | Lap: {lap} | "
            f"Speed: {validated.get('speed_kmh'):.1f} km/h | "
            f"Throttle: {validated.get('throttle_pct'):.1f}% | "
            f"Brake: {validated.get('brake_pct'):.1f}% | "
            f"Position IN: ({lat_in:.4f}, {lon_in:.4f})"
        )

        alerts = self._serialize_alerts(
            self.signal_engine.process_row(validated) if self.signal_engine else []
        )
        payload = self.format_broadcast_message(validated, alerts)

        # Log what's being sent OUT
        telemetry_sent = payload.get("telemetry", {})
        lat_out = telemetry_sent.get('latitude_deg')
        lon_out = telemetry_sent.get('longitude_deg')
        LOGGER.debug(
            f"[TELEMETRY SENDING] Vehicle: {vehicle_id} | Lap: {lap} | "
            f"Position OUT: ({lat_out:.4f}, {lon_out:.4f})"
        )

        self.buffer_message(payload)

        if alerts:
            LOGGER.info(f"[ALERTS DETECTED] {len(alerts)} alert(s) for {vehicle_id} lap {lap}")
            self._log_alerts(payload["timestamp"], payload["vehicle_id"], payload["lap"], alerts)

        await self.broadcast(payload)
        return payload

    def validate_message(self, message: Mapping[str, Any]) -> dict[str, Any]:
        """Ensure a telemetry payload contains the required fields and types."""
        if not isinstance(message, Mapping):
            raise ValueError("Telemetry payload must be a mapping.")
        missing = self.REQUIRED_FIELDS - set(message.keys())
        if missing:
            raise ValueError(f"Telemetry payload missing fields: {sorted(missing)}")

        normalized: dict[str, Any] = dict(message)
        normalized["timestamp"] = self._normalize_timestamp(message["timestamp"])
        vehicle_id = str(message["vehicle_id"]).strip()
        if not vehicle_id:
            raise ValueError("Telemetry payload missing vehicle_id.")
        normalized["vehicle_id"] = vehicle_id

        normalized["lap"] = self._coerce_int(message["lap"], field="lap")
        for field in (
            "speed_kmh",
            "throttle_pct",
            "brake_pct",
            "latitude_deg",
            "longitude_deg",
        ):
            normalized[field] = self._coerce_float(message[field], field=field)
        return normalized

    def format_broadcast_message(
        self,
        telemetry: Mapping[str, Any],
        alerts: Optional[Sequence[Mapping[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Shape outgoing payloads according to PRD section 6.3."""
        telemetry_block = {
            key: telemetry.get(key) for key in self.TELEMETRY_BLOCK_FIELDS
        }
        return {
            "message_id": uuid.uuid4().hex,
            "timestamp": telemetry.get("timestamp"),
            "vehicle_id": telemetry.get("vehicle_id"),
            "lap": telemetry.get("lap"),
            "telemetry": telemetry_block,
            "alerts": list(alerts or []),
        }

    def buffer_message(self, payload: Mapping[str, Any]) -> None:
        """Store the latest payload while respecting the max buffer size."""
        if payload is None:
            return
        self.message_buffer.append(dict(payload))
        overflow = len(self.message_buffer) - int(self.max_buffer_size)
        if overflow > 0:
            del self.message_buffer[:overflow]

    async def handle_disconnect(self, websocket: Any) -> None:
        """Remove and close a websocket connection gracefully."""
        self.clients.discard(websocket)
        close_method = getattr(websocket, "close", None)
        if close_method is None:
            return
        try:
            result = close_method()
            if inspect.isawaitable(result):
                await result
        except Exception:
            pass

    async def _send_buffer_to_client(self, websocket: Any) -> None:
        """Replay buffered payloads to a newly connected UI client."""
        for payload in self.message_buffer:
            await self._send_to_client(websocket, payload)

    async def _send_to_client(self, client: Any, payload: Mapping[str, Any]) -> None:
        """Route payloads through whichever send interface a client exposes."""
        if hasattr(client, "send_json"):
            await client.send_json(payload)
            return
        serialized = json.dumps(payload)
        if hasattr(client, "send_text"):
            await client.send_text(serialized)
            return
        if hasattr(client, "send"):
            await client.send(serialized)
            return
        raise RuntimeError("Client does not expose a compatible send method.")

    def _serialize_alerts(self, alerts: Iterable[Any]) -> List[dict[str, Any]]:
        serialized: List[dict[str, Any]] = []
        for alert in alerts or []:
            if isinstance(alert, Mapping):
                data = dict(alert)
            elif hasattr(alert, "to_dict"):
                data = alert.to_dict()
            else:
                data = {
                    "signal": getattr(alert, "signal", "unknown"),
                    "severity": getattr(alert, "severity", "info"),
                    "message": getattr(alert, "message", ""),
                    "lap": getattr(alert, "lap", None),
                }
            if "lap" in data and data["lap"] is not None:
                data["lap"] = self._coerce_int(data["lap"], field="lap")
            serialized.append(data)
        return serialized

    def _log_alerts(
        self,
        timestamp: str,
        vehicle_id: str,
        lap: int,
        alerts: Sequence[Mapping[str, Any]],
    ) -> None:
        """Emit alert-only log lines matching the PRD specification."""
        formatted_ts = self._format_alert_timestamp(timestamp)
        for alert in alerts:
            severity = str(alert.get("severity", "") or "INFO").upper()
            signal = str(alert.get("signal", "unknown"))
            LOGGER.info(
                "[ALERT] %s | %s | Lap %s | %s | %s",
                formatted_ts,
                vehicle_id,
                lap,
                severity,
                signal,
            )

    async def _iterate_messages(self, websocket: Any):
        """Yield messages from a websocket regardless of implementation."""
        if hasattr(websocket, "__aiter__"):
            async for payload in websocket:
                yield payload
            return
        while True:
            payload = await self._receive_message(websocket)
            if payload is None:
                break
            yield payload

    async def _receive_message(self, websocket: Any) -> Any:
        """Receive a single frame from the websocket."""
        if hasattr(websocket, "receive_json"):
            return await websocket.receive_json()
        if hasattr(websocket, "receive_text"):
            return await websocket.receive_text()
        if hasattr(websocket, "recv"):
            return await websocket.recv()
        return None

    async def _accept_if_supported(self, websocket: Any) -> None:
        """Call websocket.accept() for servers (FastAPI) that require it."""
        accept = getattr(websocket, "accept", None)
        if accept is None:
            return
        result = accept()
        if inspect.isawaitable(result):
            await result

    async def _close_with_reason(self, websocket: Any, *, code: int, reason: str) -> None:
        """Close a websocket with a specific reason payload."""
        close_method = getattr(websocket, "close", None)
        if close_method is None:
            return
        try:
            result = close_method(code=code, reason=reason)
        except TypeError:
            result = close_method()
        if inspect.isawaitable(result):
            await result

    def _coerce_payload(self, payload: Any) -> MutableMapping[str, Any]:
        """Convert inbound websocket frames into dictionary telemetry rows."""
        if isinstance(payload, (bytes, bytearray)):
            payload = payload.decode("utf-8", errors="ignore")
        if isinstance(payload, str):
            payload = payload.strip()
            if not payload:
                raise ValueError("Empty telemetry payload.")
            return json.loads(payload)
        if isinstance(payload, Mapping):
            return dict(payload)
        raise ValueError("Unsupported payload type from telemetry websocket.")

    @staticmethod
    def _coerce_int(value: Any, *, field: str) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field} must be an integer.") from None

    @staticmethod
    def _coerce_float(value: Any, *, field: str) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field} must be a float.") from None

    @staticmethod
    def _normalize_timestamp(value: Any) -> str:
        if value is None:
            raise ValueError("timestamp is required.")
        text = str(value).strip()
        if not text:
            raise ValueError("timestamp cannot be blank.")
        return text

    @staticmethod
    def _format_alert_timestamp(timestamp: str | None) -> str:
        if not timestamp:
            return "00:00:00"
        cleaned = timestamp.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(cleaned)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%H:%M:%S")
        except ValueError:
            return timestamp


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="RaceCraft Real-Time WebSocket Server"
    )
    parser.add_argument(
        "--host",
        type=str,
        default="0.0.0.0",
        help="Listen host (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Listen port (default: 8000)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Number of async workers (default: 4)",
    )
    return parser.parse_args()


async def main() -> None:
    """Main entry point."""
    args = parse_args()

    server = WebSocketTelemetryServer(
        host=args.host,
        port=args.port,
        max_workers=args.workers,
    )

    logger = logging.getLogger(__name__)
    logger.info("Starting WebSocket server on %s:%s", args.host, args.port)
    logger.info("Workers: %s", args.workers)

    try:
        await server.start()
    except Exception:
        logger.exception(
            "Failed to start WebSocket server on %s:%s", args.host, args.port
        )
        raise

    try:
        await asyncio.Event().wait()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        await server.shutdown()
        raise


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,  # Changed from INFO to DEBUG for detailed diagnostics
        format="[%(levelname)s] %(asctime)s | %(message)s",
    )

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServer stopped.")
