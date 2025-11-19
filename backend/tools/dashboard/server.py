"""FastAPI server surfacing live prediction and coaching events."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket

REPO_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_ROOT = REPO_ROOT / "processed"

app = FastAPI(title="GR Cup Live Predictions")


def _session_dir(session_id: str) -> Path:
    base = PROCESSED_ROOT / session_id
    replay_dir = base / "replay"
    if replay_dir.exists():
        return replay_dir
    if base.exists():
        return base
    raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")


def _read_snapshot(session_id: str, event_name: str) -> dict:
    directory = _session_dir(session_id)
    path = directory / f"latest_{event_name}.json"
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No {event_name} snapshot available for session '{session_id}'.",
        )
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@app.get("/api/qualifying-prediction/{session_id}")
async def qualifying_prediction(session_id: str) -> dict:
    return _read_snapshot(session_id, "qualifying_prediction")


@app.get("/api/race-pace/{session_id}")
async def race_pace(session_id: str) -> dict:
    return _read_snapshot(session_id, "race_pace_prediction")


@app.get("/api/tire-degradation/{session_id}")
async def tire_degradation(session_id: str) -> dict:
    return _read_snapshot(session_id, "tire_degradation_alert")


@app.get("/api/coaching-signal/{session_id}/{vehicle_id}")
async def coaching_signal(session_id: str, vehicle_id: str) -> dict:
    snapshot = _read_snapshot(session_id, "coaching_signal")
    signals = snapshot.get("data", {}).get("signals") or snapshot.get("signals")
    if signals is None:
        return snapshot
    return {
        "vehicle_id": vehicle_id,
        "lap": snapshot.get("lap"),
        "signals": signals,
        "prediction_context": snapshot.get("prediction_context"),
    }


@app.websocket("/ws/sessions/{session_id}")
async def websocket_session(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    try:
        events_path = _session_dir(session_id) / "events.jsonl"
    except HTTPException:
        await websocket.close(code=4404)
        return

    position: int = 0
    try:
        while True:
            if not events_path.exists():
                await asyncio.sleep(0.5)
                continue
            with events_path.open("r", encoding="utf-8") as handle:
                handle.seek(position)
                for line in handle:
                    position = handle.tell()
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    await websocket.send_json(event)
            await asyncio.sleep(0.2)
    except asyncio.CancelledError:
        pass
    finally:
        await websocket.close()


__all__ = ["app"]
