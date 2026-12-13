"""20 ms WebRTC VAD with onset hysteresis, pre-roll and endpoint hangover."""
from collections import deque
from dataclasses import dataclass

import numpy as np
import webrtcvad

FRAME_BYTES = 960  # PCM16 mono, 24 kHz, 20 ms


@dataclass
class VadEvent:
    started: bool = False
    ended: bool = False
    voiced: bool = False
    audio: bytes = b""
    end_client_ms: float = 0


class VoiceDetector:
    def __init__(self, silence_ms=200, onset_frames=2, classifier=None):
        self.detector = webrtcvad.Vad(2)
        self.classifier = classifier or self._classify
        self.silence_frames = silence_ms // 20
        self.onset_frames = onset_frames
        self.preroll = deque(maxlen=8)
        self.active = False
        self.positive = self.silent = self.duration = 0
        self.last_voice_ms = 0.0
        self.noise_rms = 0.008

    def _classify(self, pcm):
        # 24 kHz is not supported by WebRTC VAD. Resample only its analysis copy.
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        down = np.interp(np.arange(320) * 1.5, np.arange(480), samples).astype("<i2")
        raw_speech = self.detector.is_speech(down.tobytes(), 16000)
        rms = float(np.sqrt(np.mean(samples * samples))) / 32768
        # WebRTC can classify a noise-floor transition as speech during startup.
        # A conservative adaptive energy floor suppresses that common false onset.
        # Once speech begins, a lower release threshold preserves quiet phonemes.
        threshold = max(0.003, self.noise_rms * 1.2) if self.active else max(0.006, self.noise_rms * 2.5)
        voiced = raw_speech and rms > threshold
        if not voiced and not self.active:
            self.noise_rms = 0.95 * self.noise_rms + 0.05 * min(rms, 0.03)
        return voiced

    def feed(self, pcm: bytes, client_ms: float) -> VadEvent:
        if len(pcm) != FRAME_BYTES:
            raise ValueError("Audio must contain exactly 20 ms / 960 bytes of PCM16 at 24 kHz")
        voiced = bool(self.classifier(pcm))
        event = VadEvent(voiced=voiced)
        if voiced:
            self.last_voice_ms = client_ms
        if not self.active:
            self.preroll.append(pcm)
            self.positive = self.positive + 1 if voiced else 0
            if self.positive >= self.onset_frames:
                self.active = event.started = True
                self.duration = self.positive
                self.silent = 0
                event.audio = b"".join(self.preroll)
                self.preroll.clear()
        else:
            event.audio = pcm
            self.duration += 1
            self.silent = 0 if voiced else self.silent + 1
            # Force an endpoint at 30 s to bound an open utterance.
            if self.silent >= self.silence_frames or self.duration >= 1500:
                event.ended = True
                event.end_client_ms = self.last_voice_ms
                self.active = False
                self.positive = self.silent = 0
        return event
