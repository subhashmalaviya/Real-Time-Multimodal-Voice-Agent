"""Regenerate original synthetic speech fixtures with libespeak-ng (optional).

Runtime uses the bundled WAVs; no TTS binary or download is needed to run the demo.
Ubuntu prerequisite for regeneration: apt install libespeak-ng1
"""
import ctypes
import ctypes.util
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.providers.mock import TEXT

ROOT = Path(__file__).resolve().parents[1] / "demo" / "assets"


def main():
    library = ctypes.util.find_library("espeak-ng")
    if not library:
        raise SystemExit("Install libespeak-ng1 to regenerate speech fixtures")
    engine = ctypes.CDLL(library)
    rate = engine.espeak_Initialize(2, 0, None, 0)
    callback_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)
    blocks = []

    @callback_type
    def collect(samples, length, events):
        if samples and length:
            blocks.append(ctypes.string_at(samples, length * 2))
        return 0

    engine.espeak_SetSynthCallback(collect)
    engine.espeak_SetVoiceByName(b"en-us")
    engine.espeak_SetParameter(1, 165, 0)
    clips = {**TEXT, "question": "What color is the object in front of me?", "stop": "Stop. Let me ask another question."}
    for name, text in clips.items():
        blocks.clear()
        encoded = text.encode() + b"\0"
        engine.espeak_Synth(encoded, len(encoded), 0, 1, 0, 1, None, None)
        samples = np.frombuffer(b"".join(blocks), dtype="<i2")
        output = np.interp(np.arange(round(len(samples) * 24000 / rate)) * rate / 24000,
                           np.arange(len(samples)), samples).astype("<i2")
        with wave.open(str(ROOT / f"{name}.wav"), "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(24000)
            target.writeframes(output.tobytes())
        print(f"{name}: {len(output) / 24000:.2f}s")


if __name__ == "__main__":
    main()
