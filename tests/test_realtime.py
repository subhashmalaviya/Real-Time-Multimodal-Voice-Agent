"""Protocol contract tests with a fake provider socket; not live API evidence."""
import asyncio
import base64
import json
from types import SimpleNamespace

import pytest

from app.providers import realtime
from app.vision import VisualBuffer
from tests.test_vision import jpeg


class ProviderSocket:
    def __init__(self):
        self.sent = []
        self.incoming = asyncio.Queue()

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def recv(self):
        return json.dumps({"type": "session.updated"})

    def __aiter__(self):
        return self

    async def __anext__(self):
        return json.dumps(await self.incoming.get())

    async def close(self):
        pass


async def make_provider(monkeypatch):
    socket = ProviderSocket()

    async def connect(*args, **kwargs):
        return socket

    monkeypatch.setattr(realtime, "connect", connect)
    monkeypatch.setattr(realtime, "settings", SimpleNamespace(api_key="test", model="gpt-realtime", voice="marin"))
    events = []

    async def emit(event):
        events.append(event)

    provider = realtime.RealtimeProvider(emit)
    await provider.connect()
    return provider, socket, events


@pytest.mark.asyncio
async def test_session_schema_and_image_memory_cap(monkeypatch):
    provider, socket, _ = await make_provider(monkeypatch)
    session = socket.sent[0]["session"]
    assert session["audio"]["input"]["turn_detection"] is None
    assert session["audio"]["output"]["format"]["rate"] == 24000
    vision = VisualBuffer()
    for i in range(7):
        await provider.image(vision.consider(jpeg("red"), i * 3))
    assert len(provider.images) == 3
    assert sum(e["type"] == "conversation.item.delete" for e in socket.sent) == 4
    await provider.close()


@pytest.mark.asyncio
async def test_cancel_racing_response_created_and_audio(monkeypatch):
    provider, socket, events = await make_provider(monkeypatch)
    await provider.respond(7, text="test")
    await provider.cancel()
    await socket.incoming.put({"type": "response.created", "response": {"id": "r7"}})
    await socket.incoming.put({"type": "response.output_audio.delta", "response_id": "r7", "item_id": "i7", "delta": base64.b64encode(bytes(4800)).decode()})
    await asyncio.sleep(.01)
    assert not events
    assert {"type": "response.cancel", "response_id": "r7"} in socket.sent
    await provider.cancel("i7", 10000)
    assert socket.sent[-1]["audio_end_ms"] == 100
    assert sum(e["type"] == "response.cancel" for e in socket.sent) == 1
    await socket.incoming.put({"type": "response.done", "response": {"id": "r7", "status": "cancelled"}})
    await asyncio.sleep(.01)
    assert provider.last_done.is_set()
    await provider.close()
