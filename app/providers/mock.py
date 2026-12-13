"""Deterministic offline transport simulation; no ASR or AI reasoning."""
import asyncio
import base64
import wave
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[2] / "demo" / "assets"
TEXT = {
    "red": "The scene is mostly red. I am streaming this prerecorded response as small audio chunks. Change the scene or interrupt me to test the pipeline.",
    "green": "The scene is mostly green. The visual filter retained this change and discarded repeated frames. You can interrupt this response at any time.",
    "blue": "The scene is mostly blue. I noticed the color change in the latest selected frame. This is an offline simulation, not a live model response.",
    "neutral": "The scene has mostly neutral colors. This is an offline streaming demonstration. Connect live mode for spoken questions and multimodal reasoning.",
}


class MockProvider:
    def __init__(self, emit):
        self.emit = emit
        self.color = "neutral"
        self.task = None
        self.clips = {}
        for color in TEXT:
            with wave.open(str(ASSETS / f"{color}.wav"), "rb") as source:
                self.clips[color] = source.readframes(source.getnframes())

    async def connect(self):
        pass

    async def append_audio(self, pcm):
        pass

    async def image(self, frame):
        self.color = frame.color

    async def respond(self, epoch, text=None):
        await self.cancel()
        self.task = asyncio.create_task(self._stream(epoch))

    async def _stream(self, epoch):
        color = self.color
        # Explicit simulation delay, never presented as model latency.
        await asyncio.sleep(0.06)
        await self.emit({"type": "text", "epoch": epoch, "delta": TEXT[color]})
        pcm = self.clips[color]
        for offset in range(0, len(pcm), 1920):  # 40 ms packets, real-time pacing
            await self.emit({"type": "audio", "epoch": epoch, "item_id": f"mock-{epoch}",
                             "audio": base64.b64encode(pcm[offset:offset + 1920]).decode()})
            await asyncio.sleep(0.04)
        await self.emit({"type": "done", "epoch": epoch, "status": "completed"})

    async def cancel(self, item_id=None, played_ms=0):
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    async def close(self):
        await self.cancel()
