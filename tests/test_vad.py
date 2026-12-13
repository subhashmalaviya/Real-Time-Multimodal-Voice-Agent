import wave
from pathlib import Path

import pytest
import numpy as np

from app.vad import VoiceDetector, FRAME_BYTES


def test_onset_preroll_and_endpoint_include_silence_budget():
    decisions = iter([False] * 4 + [True] * 7 + [False] * 10)
    detector = VoiceDetector(classifier=lambda _: next(decisions))
    events = [detector.feed(bytes(FRAME_BYTES), n * 20) for n in range(21)]
    assert [i for i, e in enumerate(events) if e.started] == [5]
    assert len(events[5].audio) == 6 * FRAME_BYTES
    assert events[-1].ended
    assert events[-1].end_client_ms == 200
    assert not detector.active


def test_isolated_spike_is_not_speech():
    decisions = iter([False, True, False] * 10)
    detector = VoiceDetector(classifier=lambda _: next(decisions))
    assert not any(detector.feed(bytes(FRAME_BYTES), n * 20).started for n in range(30))


def test_requires_exact_frames():
    with pytest.raises(ValueError):
        VoiceDetector().feed(b"bad", 0)


def test_real_synthetic_speech_fixture_reaches_endpoint():
    with wave.open(str(Path("demo/assets/question.wav")), "rb") as source:
        pcm = source.readframes(source.getnframes())
    pcm += bytes((-len(pcm)) % FRAME_BYTES + FRAME_BYTES * 30)
    vad = VoiceDetector()
    events = [vad.feed(pcm[i:i + FRAME_BYTES], i / 48) for i in range(0, len(pcm), FRAME_BYTES)]
    assert sum(e.started for e in events) == 1
    assert sum(e.ended for e in events) == 1
    assert not vad.active


def test_silence_never_starts():
    vad = VoiceDetector()
    assert not any(vad.feed(bytes(FRAME_BYTES), i * 20).started for i in range(100))


@pytest.mark.parametrize("noise_std", [100, 500])
def test_stationary_low_level_noise_does_not_trigger_speech(noise_std):
    rng = np.random.default_rng(4170)
    pcm = rng.normal(0, noise_std, 24000 * 2).astype("<i2").tobytes()
    vad = VoiceDetector()
    assert not any(vad.feed(pcm[i:i + FRAME_BYTES], i / 48).started for i in range(0, len(pcm), FRAME_BYTES))
