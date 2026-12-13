"""Protocol contract tests for GeminiLiveProvider with a fake BidiGenerateContent socket."""
import asyncio
import base64
import json
from types import SimpleNamespace

import pytest

from app.providers import gemini_live
from app.vision import VisualBuffer
from tests.test_vision import jpeg


class FakeGeminiSocket:
    def __init__(self):
        self.sent = []
        self.incoming = asyncio.Queue()

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def recv(self):
        return json.dumps({"setupComplete": {}})

    def __aiter__(self):
        return self

    async def __anext__(self):
        return json.dumps(await self.incoming.get())

    async def close(self):
        pass


async def make_gemini_provider(monkeypatch):
    socket = FakeGeminiSocket()

    async def connect(*args, **kwargs):
        return socket

    monkeypatch.setattr(gemini_live, "connect", connect)
    monkeypatch.setattr(
        gemini_live,
        "settings",
        SimpleNamespace(
            gemini_api_key="test-gemini-key",
            gemini_model="gemini-2.5-flash-native-audio-preview-12-2025",
            gemini_voice="Aoede",
        ),
    )
    events = []

    async def emit(event):
        events.append(event)

    provider = gemini_live.GeminiLiveProvider(emit)
    await provider.connect()
    return provider, socket, events


@pytest.mark.asyncio
async def test_gemini_setup_audio_resample_and_video(monkeypatch):
    provider, socket, events = await make_gemini_provider(monkeypatch)
    setup = socket.sent[0]["setup"]
    assert setup["model"] == "models/gemini-2.5-flash-native-audio-preview-12-2025"
    assert setup["realtimeInputConfig"]["automaticActivityDetection"]["disabled"] is True
    assert setup["generationConfig"]["responseModalities"] == ["AUDIO"]

    vision = VisualBuffer()
    frame = vision.consider(jpeg("blue"), 0.0)
    await provider.image(frame)
    assert socket.sent[1]["realtimeInput"]["video"]["mimeType"] == "image/jpeg"

    await provider.append_audio(bytes(960))
    assert socket.sent[2] == {"realtimeInput": {"activityStart": {}}}
    audio_msg = socket.sent[3]["realtimeInput"]["audio"]
    assert audio_msg["mimeType"] == "audio/pcm;rate=16000"
    assert len(base64.b64decode(audio_msg["data"])) == 640

    await provider.respond(1)
    assert socket.sent[4] == {"realtimeInput": {"activityEnd": {}}}

    await socket.incoming.put({
        "serverContent": {
            "outputTranscription": {"text": "The scene is blue."},
            "modelTurn": {
                "parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(bytes(1920)).decode()}}]
            },
            "turnComplete": True,
        }
    })
    await asyncio.sleep(0.01)
    assert [e["type"] for e in events] == ["text", "audio", "done"]
    assert events[1]["epoch"] == 1
    assert events[2]["status"] == "completed"
    await provider.close()


@pytest.mark.asyncio
async def test_gemini_cancel_drops_late_audio_and_tracks_interrupted(monkeypatch):
    provider, socket, events = await make_gemini_provider(monkeypatch)
    await provider.respond(3, text="Describe the object")
    assert "clientContent" in socket.sent[-1]

    await provider.cancel()
    await socket.incoming.put({
        "serverContent": {
            "modelTurn": {
                "parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(bytes(1920)).decode()}}]
            },
            "interrupted": True,
        }
    })
    await asyncio.sleep(0.01)
    assert len(events) == 1
    assert events[0] == {"type": "done", "epoch": 3, "status": "cancelled"}
    assert provider.last_done.is_set()
    await provider.close()
