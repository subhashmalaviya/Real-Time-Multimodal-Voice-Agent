import asyncio
import base64

import pytest

from app.session import Session


class Socket:
    def __init__(self):
        self.events = []

    async def send_json(self, event):
        self.events.append(event)


@pytest.mark.asyncio
async def test_cancellation_prevents_old_generation_chunks():
    socket = Socket()
    session = Session(socket, "mock")
    await session.start()
    await session.respond(text="test")
    await asyncio.sleep(.09)
    assert any(e["type"] == "audio" for e in socket.events)
    await session.interrupt()
    count = len([e for e in socket.events if e["type"] == "audio"])
    await session.provider_event({"type": "audio", "epoch": 1, "audio": base64.b64encode(b"stale").decode()})
    await asyncio.sleep(.08)
    assert len([e for e in socket.events if e["type"] == "audio"]) == count
    await session.respond(text="new")
    await asyncio.sleep(.09)
    assert any(e["type"] == "audio" and e["epoch"] == 2 for e in socket.events)
    await session.close()
    assert session.frame_task.done()
    assert session.provider.task.done()


def test_latest_frame_wins():
    session = Session(Socket(), "mock")
    session.offer_frame(b"first")
    session.offer_frame(b"latest")
    assert session.frames.qsize() == 1
    assert session.frames.get_nowait() == b"latest"
    assert session.frame_drops == 1


@pytest.mark.asyncio
async def test_invalid_audio_is_rejected():
    session = Session(Socket(), "mock")
    with pytest.raises(ValueError):
        await session.audio(b"short")
