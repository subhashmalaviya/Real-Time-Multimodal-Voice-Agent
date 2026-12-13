"""HTTP UI plus separate audio/control and video WebSocket lanes."""
import asyncio
import json
import logging
import math
import time
from contextlib import suppress
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.session import Session

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="Pulse streaming voice agent", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")
app.mount("/samples", StaticFiles(directory=ROOT / "demo" / "assets"), name="samples")
sessions: dict[str, Session] = {}
logger = logging.getLogger("pulse")


@app.get("/")
async def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok", "live_available": bool(settings.active_live_provider),
            "live_provider": settings.active_live_provider,
            "model": settings.active_live_model,
            "sessions": len(sessions)}


def valid_origin(ws):
    # CLI harnesses omit Origin. Browsers must match the explicit deployment list.
    return ws.headers.get("origin") in (None, *settings.allowed_origins)


@app.websocket("/ws")
async def control(ws: WebSocket):
    mode = ws.query_params.get("mode", "mock")
    if not valid_origin(ws) or mode not in ("mock", "live") or len(sessions) >= settings.max_sessions:
        await ws.close(code=1008)
        return
    await ws.accept()
    session = None
    try:
        session = Session(ws, mode)
        sessions[session.id] = session
        async with asyncio.timeout(settings.session_seconds):
            await session.start()
            while True:
                message = await ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    await session.audio(message["bytes"])
                    continue
                raw = message.get("text", "")
                if len(raw) > 8192:
                    raise ValueError("Control message too large")
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object")
                kind = data.get("type")
                if kind == "interrupt":
                    played = float(data.get("played_ms", 0))
                    if not math.isfinite(played):
                        raise ValueError("Invalid playback position")
                    if data.get("epoch") == session.epoch:
                        await session.interrupt(item_id=data.get("item_id"), played_ms=played,
                                                request_id=data.get("request_id"))
                elif kind == "text":
                    text = str(data.get("text", "")).strip()[:2000]
                    if text:
                        await session.respond(text=text)
                elif kind == "ping":
                    await session.send({"type": "pong", "client_ms": data.get("client_ms")})
                else:
                    raise ValueError("Unknown control message")
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    except (ValueError, json.JSONDecodeError) as error:
        with suppress(Exception):
            await ws.send_json({"type": "error", "message": str(error)})
    except Exception as error:
        logger.warning("Session stopped (%s)", type(error).__name__)
        with suppress(Exception):
            await ws.send_json({"type": "error", "message": "Session could not continue. Check server configuration and provider access."})
    finally:
        if session:
            sessions.pop(session.id, None)
            await session.close()
        with suppress(Exception):
            await ws.close()


@app.websocket("/ws/video/{session_id}")
async def video(ws: WebSocket, session_id: str):
    if not valid_origin(ws) or session_id not in sessions:
        await ws.close(code=1008)
        return
    await ws.accept()
    session = sessions[session_id]
    previous = 0
    try:
        async with asyncio.timeout(settings.session_seconds):
            while not session.closed:
                payload = await ws.receive_bytes()
                if len(payload) > 150_000:
                    await ws.close(code=1009)
                    return
                now = time.monotonic()
                if now - previous < 0.2:
                    continue  # Hard ceiling of 5 fps before decoding.
                previous = now
                session.offer_frame(payload)
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        with suppress(Exception):
            await ws.close()
