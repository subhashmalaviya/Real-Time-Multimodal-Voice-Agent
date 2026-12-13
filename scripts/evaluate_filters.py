"""Reproducible synthetic VAD/visual-filter probes, separate from live accuracy."""
import io
import json
import sys
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.vad import VoiceDetector
from app.vision import VisualBuffer

ROOT = Path(__file__).resolve().parents[1]


def vision_probe():
    selector = VisualBuffer()
    durations, retained = [], []
    changes = [0, 20, 40, 60, 80]
    for index in range(100):
        color = ["#b44b36", "#487db4", "#529651", "#b44b36", "#487db4"][index // 20]
        image = Image.new("RGB", (640, 480), color)
        ImageDraw.Draw(image).rectangle((200 + index % 3, 160, 400 + index % 3, 320), fill="#ddddbb")
        output = io.BytesIO()
        image.save(output, "JPEG")
        start = time.perf_counter()
        frame = selector.consider(output.getvalue(), index * .5)
        durations.append((time.perf_counter() - start) * 1000)
        if frame:
            retained.append(index)
    return {"input_frames": 100, "input_fps": 2, "retained_frames": len(retained),
            "selected_indices": retained, "filtered_pct": selector.stats()["filtered_pct"],
            "known_scene_changes": changes, "known_changes_retained": sum(i in retained for i in changes),
            "processing_ms_p50": float(np.percentile(durations, 50)), "processing_ms_p95": float(np.percentile(durations, 95)),
            "scope": "Synthetic color changes and small motion only; not semantic object/event recall"}


def vad_probe():
    with wave.open(str(ROOT / "demo/assets/question.wav"), "rb") as source:
        signal = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(float)
    signal = np.concatenate([np.zeros(12000), signal, np.zeros(24000)])
    signal = np.pad(signal, (0, (-len(signal)) % 480))
    rng = np.random.default_rng(4170)
    results = []
    for label, amplitude in [("clean_speech", 0), ("speech_noise_100", 100), ("speech_noise_500", 500), ("noise_only_100", 100)]:
        samples = (signal if not label.startswith("noise_only") else signal * 0) + rng.normal(0, amplitude, len(signal))
        pcm = np.clip(samples, -32768, 32767).astype("<i2").tobytes()
        detector = VoiceDetector()
        events = [detector.feed(pcm[i:i + 960], i / 48) for i in range(0, len(pcm), 960)]
        results.append({"case": label, "starts": sum(e.started for e in events), "ends": sum(e.ended for e in events),
                        "active_at_end": detector.active, "noise_std_pcm16": amplitude})
    return {"scope": "One synthetic English voice plus seeded white noise. Does not establish population-level VAD precision.", "cases": results}


if __name__ == "__main__":
    report = {"vision": vision_probe(), "vad": vad_probe()}
    (ROOT / "benchmarks/filters.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
