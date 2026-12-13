"""Per-connection orchestration. Ingestion never waits for model generation."""
import asyncio
import math
import struct
import time
from contextlib import suppress
from uuid import uuid4

from app.config import settings
from app.providers import create_provider
from app.vad import VoiceDetector
from app.vision import VisualBuffer


class Session:
    def __init__(self, websocket, mode):
        self.id = uuid4().hex
        self.ws, self.mode = websocket, mode
        self.provider = create_provider(mode, self.provider_event)
        self.vad = VoiceDetector(silence_ms=settings.vad_silence_ms if mode == "live" else 200)
        self.vision = VisualBuffer()
        self.frames = asyncio.Queue(maxsize=1)
        self.send_lock = asyncio.Lock()
        self.response_task = None
        self.frame_task = None
        self.epoch = 0
        self.accepting = False
        self.first_audio = False
        self.turn_end_ms = None
        self.endpoint_time = 0
        self.closed = False
        self.frame_drops = 0

    async def send(self, event):
        if self.closed:
            return
        async with self.send_lock:
            async with asyncio.timeout(2):
                await self.ws.send_json(event)

    async def start(self):
        await self.provider.connect()
        self.frame_task = asyncio.create_task(self.process_frames())
        await self.send({"type": "ready", "session_id": self.id, "mode": self.mode,
                         "sample_rate": 24000, "frame_ms": 20})

    async def provider_event(self, event):
        if "epoch" in event and (event["epoch"] != self.epoch or not self.accepting):
            return  # Discard late audio and transcript chunks from canceled generations.
        if event["type"] == "audio" and not self.first_audio:
            self.first_audio = True
            await self.send({"type": "metric", "name": "endpoint_to_server_audio_ms",
                             "value": round((time.perf_counter() - self.endpoint_time) * 1000, 2),
                             "epoch": self.epoch, "end_client_ms": self.turn_end_ms})
        await self.send(event)

    async def audio(self, payload):
        if len(payload) != 968:
            raise ValueError("Audio packet must be an 8-byte timestamp plus 960-byte PCM frame")
        client_ms = struct.unpack("<d", payload[:8])[0]
        if not math.isfinite(client_ms) or client_ms < 0:
            raise ValueError("Invalid audio capture timestamp")
        event = self.vad.feed(payload[8:], client_ms)
        if event.started:
            await self.interrupt(source="server_vad")
            await self.send({"type": "speech", "active": True})
        if event.audio:
            await self.provider.append_audio(event.audio)
        if event.ended:
            await self.send({"type": "speech", "active": False, "end_client_ms": event.end_client_ms})
            await self.respond(event.end_client_ms)

    async def respond(self, end_client_ms=None, text=None):
        await self.interrupt(source="new_turn")
        self.epoch += 1
        self.accepting = True
        self.first_audio = False
        self.turn_end_ms = end_client_ms
        self.endpoint_time = time.perf_counter()
        await self.send({"type": "response_start", "epoch": self.epoch,
                         "end_client_ms": end_client_ms, "input_kind": "text" if text is not None else "audio"})
        self.response_task = asyncio.create_task(self._respond(self.epoch, text))

    async def _respond(self, epoch, text):
        try:
            await self.provider.respond(epoch, text)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self.send({"type": "error", "message": f"Response failed: {type(error).__name__}. Reconnect if this persists."})
            await self.send({"type": "done", "epoch": epoch, "status": "failed"})

    async def interrupt(self, source="client", item_id=None, played_ms=0, request_id=None):
        started = time.perf_counter()
        if self.accepting:
            self.accepting = False
            # Notify playback before any provider/network operation.
            await self.send({"type": "interrupted", "epoch": self.epoch, "source": source})
            if self.response_task and not self.response_task.done():
                self.response_task.cancel()
                await asyncio.gather(self.response_task, return_exceptions=True)
        # A later browser acknowledgement may supply the precise playback cursor.
        await self.provider.cancel(item_id, played_ms)
        await self.send({"type": "cancel_ack", "epoch": self.epoch, "request_id": request_id,
                         "dispatch_ms": round((time.perf_counter() - started) * 1000, 2)})

    def offer_frame(self, payload):
        if self.frames.full():
            self.frames.get_nowait()
            self.frame_drops += 1
        self.frames.put_nowait(payload)

    async def process_frames(self):
        while True:
            payload = await self.frames.get()
            try:
                frame = await asyncio.to_thread(self.vision.consider, payload)
                if frame:
                    await self.provider.image(frame)
                await self.send({"type": "vision", **self.vision.stats(), "queue_drops": self.frame_drops,
                                 "accepted": bool(frame), "reason": frame.reason if frame else "similar / rate limit",
                                 "change": round(frame.change, 3) if frame else None})
            except asyncio.CancelledError:
                raise
            except (ValueError, OSError):
                await self.send({"type": "error", "message": "Rejected invalid or oversized camera frame"})
            except Exception:
                await self.send({"type": "error", "message": "Visual stream failed; reconnect the session"})
                return

    async def close(self):
        self.closed = True
        for task in (self.frame_task, self.response_task):
            if task:
                task.cancel()
        await asyncio.gather(*(t for t in (self.frame_task, self.response_task) if t), return_exceptions=True)
        with suppress(Exception):
            await self.provider.close()
