"""Live event infrastructure for replay, prediction, and dashboard pipelines.

This module centralises session context, in-memory fan-out queues, and persistent
storage helpers so producers (prediction engine, signal detectors) can emit
events that are immediately consumable by both the dashboard and post-session
analysis tools.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from queue import Queue, Full
from threading import Lock
from typing import Dict, Iterable, Optional

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _safe_event_type(value: str) -> str:
    return value.replace(" ", "_").replace("-", "_").lower()


@dataclass
class LiveEvent:
    sequence: int
    event: str
    timestamp: str
    session_id: str
    data: Dict[str, object]
    driver_id: Optional[str] = None
    lap: Optional[int] = None

    def to_dict(self) -> dict:
        payload = {
            "sequence": self.sequence,
            "event": self.event,
            "timestamp": self.timestamp,
            "session_id": self.session_id,
            "data": self.data,
        }
        if self.driver_id is not None:
            payload["driver_id"] = self.driver_id
        if self.lap is not None:
            payload["lap"] = self.lap
        return payload


class LiveEventBus:
    """Fan-out publisher that maintains per-subscriber queues."""

    def __init__(self, *, maxsize: int = 2048) -> None:
        self._maxsize = maxsize
        self._lock = Lock()
        self._subscribers: Dict[int, Queue] = {}
        self._next_id = 1

    def publish(self, event: dict) -> None:
        """Push event to all subscribers; drop when queue full."""
        with self._lock:
            queues = list(self._subscribers.items())
        for subscriber_id, queue in queues:
            try:
                queue.put_nowait(event)
            except Full:
                logger.warning(
                    "LiveEventBus subscriber %s queue full (size=%s); dropping event %s",
                    subscriber_id,
                    self._maxsize,
                    event.get("event"),
                )

    def subscribe(self) -> Queue:
        """Register new subscriber and return a queue to consume events."""
        queue = Queue(maxsize=self._maxsize)
        with self._lock:
            subscriber_id = self._next_id
            self._next_id += 1
            self._subscribers[subscriber_id] = queue
        return queue

    def unsubscribe(self, queue: Queue) -> None:
        with self._lock:
            ids = [key for key, value in self._subscribers.items() if value is queue]
            for key in ids:
                self._subscribers.pop(key, None)


@dataclass
class LiveEventStore:
    """Persist live events as JSONL while keeping per-event snapshots."""

    session_id: str
    session_dir: Path
    filename: str = "events.jsonl"
    _sequence: int = field(init=False, default=0)
    _latest: Dict[str, dict] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self._events_path = self.session_dir / self.filename
        if self._events_path.exists():
            with self._events_path.open("r", encoding="utf-8") as handle:
                self._sequence = sum(1 for _ in handle)
        else:
            self._sequence = 0

        # Best-effort load snapshots lazily on demand.
        self._latest = {}

    def append(
        self,
        event_type: str,
        payload: Dict[str, object],
        *,
        driver_id: Optional[str] = None,
        lap: Optional[int] = None,
        timestamp: Optional[str] = None,
    ) -> LiveEvent:
        """Create envelope, persist to JSONL, update snapshot, and return event."""
        event_name = _safe_event_type(event_type)
        self._sequence += 1
        envelope = LiveEvent(
            sequence=self._sequence,
            event=event_name,
            timestamp=timestamp or _utc_now_iso(),
            session_id=self.session_id,
            data=payload,
            driver_id=driver_id,
            lap=lap,
        )
        serialised = json.dumps(envelope.to_dict(), ensure_ascii=False)
        with self._events_path.open("a", encoding="utf-8") as handle:
            handle.write(serialised + "\n")
        self._latest[event_name] = envelope.to_dict()
        snapshot_path = self.session_dir / f"latest_{event_name}.json"
        with snapshot_path.open("w", encoding="utf-8") as handle:
            json.dump(self._latest[event_name], handle, ensure_ascii=False, indent=2)
        return envelope

    def latest(self, event_type: str) -> Optional[dict]:
        event_name = _safe_event_type(event_type)
        if event_name in self._latest:
            return self._latest[event_name]
        snapshot_path = self.session_dir / f"latest_{event_name}.json"
        if not snapshot_path.exists():
            return None
        with snapshot_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        self._latest[event_name] = data
        return data


@dataclass
class SessionContext:
    """Shared metadata required by replay, prediction, and signal engines."""

    session_id: str
    track_id: str
    session_type: str
    event_bus: LiveEventBus
    store: LiveEventStore
    start_lap: int = 1

    def emit(
        self,
        event_type: str,
        payload: Dict[str, object],
        *,
        driver_id: Optional[str] = None,
        lap: Optional[int] = None,
        timestamp: Optional[str] = None,
    ) -> dict:
        """Persist and publish an event, returning the envelope dict."""
        envelope = self.store.append(
            event_type,
            payload,
            driver_id=driver_id,
            lap=lap,
            timestamp=timestamp,
        )
        event_dict = envelope.to_dict()
        self.event_bus.publish(event_dict)
        return event_dict

    def emit_many(
        self,
        event_type: str,
        payloads: Iterable[Dict[str, object]],
        *,
        driver_id: Optional[str] = None,
        lap: Optional[int] = None,
    ) -> None:
        for payload in payloads:
            self.emit(event_type, payload, driver_id=driver_id, lap=lap)

