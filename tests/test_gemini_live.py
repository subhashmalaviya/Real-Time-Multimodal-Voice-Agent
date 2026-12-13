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
    def __init__(self, reject_thinking=False):
        self.sent = []
        self.incoming = asyncio.Queue()
        self.reject_thinking = reject_thinking

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def recv(self):
        if self.reject_thinking and self.sent and "thinkingConfig" in self.sent[0]["setup"]["generationConfig"]:
            return json.dumps({"error": {"message": "thinkingConfig not supported"}})
        return json.dumps({"setupComplete": {}})

    def __aiter__(self):
        return self

    async def __anext__(self):
        return json.dumps(await self.incoming.get())

    async def close(self):
        pass


async def make_gemini_provider(monkeypatch, model="gemini-3.1-flash-live-preview", reject_thinking=False):
    sockets = []

    async def connect(*args, **kwargs):
        sock = FakeGeminiSocket(reject_thinking=reject_thinking)
        sockets.append(sock)
        return sock

    monkeypatch.setattr(gemini_live, "connect", connect)
    monkeypatch.setattr(
        gemini_live,
        "settings",
        SimpleNamespace(
            gemini_api_key="test-gemini-key",
            gemini_model=model,
            gemini_voice="Aoede",
        ),
    )
    events = []

    async def emit(event):
        events.append(event)

    provider = gemini_live.GeminiLiveProvider(emit)
    await provider.connect()
    return provider, sockets, events


@pytest.mark.asyncio
async def test_gemini_setup_audio_resample_and_video(monkeypatch):
    provider, sockets, events = await make_gemini_provider(monkeypatch)
    socket = sockets[-1]
    setup = socket.sent[0]["setup"]
    assert setup["model"] == "models/gemini-3.1-flash-live-preview"
    assert setup["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "MINIMAL"}
    assert setup["contextWindowCompression"]["slidingWindow"]["targetTokens"] == 4000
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

    # Incremental inputTranscription deltas should collapse into one user_text event.
    await socket.incoming.put({"serverContent": {"inputTranscription": {"text": "What color"}}})
    await socket.incoming.put({"serverContent": {"inputTranscription": {"text": " is it?"}}})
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
    assert [e["type"] for e in events] == ["user_text", "text", "audio", "done"]
    assert events[0]["text"] == "What color is it?"
    assert events[2]["epoch"] == 1
    assert events[3]["status"] == "completed"
    await provider.close()


@pytest.mark.asyncio
async def test_gemini_thinking_fallback_and_unstarted_cancel(monkeypatch):
    provider, sockets, events = await make_gemini_provider(
        monkeypatch, model="gemini-2.5-flash-native-audio-preview-12-2025", reject_thinking=True
    )
    assert len(sockets) == 2
    assert sockets[0].sent[0]["setup"]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}
    assert "thinkingConfig" not in sockets[1].sent[0]["setup"]["generationConfig"]

    socket = sockets[1]
    await provider.respond(1, text="First question")
    await provider.cancel()
    # Second turn replaces cancelled unstarted turn cleanly without discarding turn 2 audio.
    await provider.respond(2, text="Second question")
    await socket.incoming.put({
        "serverContent": {
            "modelTurn": {
                "parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(bytes(1920)).decode()}}]
            },
            "turnComplete": True,
        }
    })
    await asyncio.sleep(0.01)
    assert [e["type"] for e in events] == ["audio", "done"]
    assert events[0]["epoch"] == 2
    assert events[1] == {"type": "done", "epoch": 2, "status": "completed"}
    await provider.close()


@pytest.mark.asyncio
async def test_gemini_cancel_drops_late_audio_and_tracks_interrupted(monkeypatch):
    provider, sockets, events = await make_gemini_provider(monkeypatch)
    socket = sockets[-1]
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
