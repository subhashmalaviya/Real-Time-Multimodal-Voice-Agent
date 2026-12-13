"""Real-time paced WebSocket benchmark, including VAD and speech barge-in.

python scripts/benchmark.py --runs 30 --mode mock
python scripts/benchmark.py --runs 30 --mode live --output benchmarks/live.json
Live runs incur provider usage. No live scores are fabricated from mock data.
"""
import argparse
import asyncio
import io
import json
import platform
import struct
import time
import wave
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image
from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parents[1]


def fixture(name):
    with wave.open(str(ROOT / "demo" / "assets" / f"{name}.wav"), "rb") as source:
        pcm = source.readframes(source.getnframes())
    samples = np.frombuffer(pcm, dtype="<i2")
    audible = np.flatnonzero(np.abs(samples.astype(np.int32)) > 100)
    return pcm, int(audible[0]), int(audible[-1]) + 1


async def feed(ws, pcm, duration=None, silence_frames=25):
    pcm += bytes((-len(pcm)) % 960 + 960 * silence_frames)
    if duration:
        pcm = pcm[:int(duration / .02) * 960]
    start = time.perf_counter()
    for offset in range(0, len(pcm), 960):
        await asyncio.sleep(max(0, start + (offset / 48 + 20) / 1000 - time.perf_counter()))
        await ws.send(struct.pack("<d", time.perf_counter() * 1000) + pcm[offset:offset + 960])
    return start


async def trial(url, mode, index):
    records, results = [], {"run": index}
    speech, _, speech_end = fixture("question")
    stop, stop_start, _ = fixture("stop")
    async with connect(f"{url}/ws?mode={mode}", max_size=4_000_000) as ws:
        ready = json.loads(await asyncio.wait_for(ws.recv(), 25))
        if ready["type"] != "ready":
            raise RuntimeError(ready)

        async def read():
            async for raw in ws:
                event = json.loads(raw)
                records.append((time.perf_counter(), event))

        async def until(kind, since=0):
            async with asyncio.timeout(20):
                while True:
                    for received, event in records:
                        if event["type"] == "error":
                            raise RuntimeError(event["message"])
                        if received >= since and event["type"] == kind:
                            return received, event
                    await asyncio.sleep(.002)

        reader = asyncio.create_task(read())
        try:
            async with connect(f"{url}/ws/video/{ready['session_id']}") as video:
                color = ("red", "green", "blue")[index % 3]
                out = io.BytesIO()
                Image.new("RGB", (640, 480), color).save(out, format="JPEG")

                async def camera():
                    while True:
                        await video.send(out.getvalue())
                        await asyncio.sleep(.5)

                camera_task = asyncio.create_task(camera())
                try:
                    await until("vision")
                    # This clock covers utterance transport, endpointing and the first returned byte.
                    start = await feed(ws, speech)
                    first, event = await until("audio")
                    results["ttfab_signal_end_ms"] = round((first - start - speech_end / 24000) * 1000, 3)
                    endpoint = next(t for t, e in records if e["type"] == "response_start")
                    results["endpoint_delay_from_signal_end_ms"] = round((endpoint - start - speech_end / 24000) * 1000, 3)
                    results["endpoint_to_first_byte_ms"] = round((first - endpoint) * 1000, 3)
                    epoch = event["epoch"]
                    await asyncio.sleep(.12)
                    # Interrupt with real speech, not a control message.
                    barge_start = await feed(ws, stop, duration=.24, silence_frames=0)
                    interrupted, _ = await until("interrupted", barge_start)
                    ack, _ = await until("cancel_ack", interrupted)
                    results["speech_onset_to_cancel_ack_ms"] = round((ack - barge_start - stop_start / 24000) * 1000, 3)
                    await asyncio.sleep(.12)
                    results["stale_audio_after_cancel_ack"] = sum(t > ack and e["type"] == "audio" and e["epoch"] == epoch for t, e in records)
                    text = "".join(e["delta"] for _, e in records if e["type"] == "text")
                    results["expected_color"] = color
                    results["response_transcript"] = text
                    results["color_mentioned"] = color in text.lower()
                    vision = [e for _, e in records if e["type"] == "vision"][-1]
                    results["frames_seen"] = vision["seen"]
                    results["frames_selected"] = vision["selected"]
                finally:
                    camera_task.cancel()
                    await asyncio.gather(camera_task, return_exceptions=True)
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
    return results


def distribution(values):
    return {"n": len(values), "p50": round(float(np.percentile(values, 50)), 3),
            "p95": round(float(np.percentile(values, 95)), 3), "max": round(max(values), 3),
            "mean": round(float(np.mean(values)), 3)}


async def main(args):
    runs = []
    failures = []
    for index in range(args.runs):
        try:
            result = await trial(args.url, args.mode, index)
            runs.append(result)
            print(f"{index + 1}/{args.runs}: TTFAB {result['ttfab_signal_end_ms']:.1f} ms; speech cancel {result['speech_onset_to_cancel_ack_ms']:.1f} ms", flush=True)
        except Exception as error:
            failures.append({"run": index, "error": str(error)})
            print(f"{index + 1}/{args.runs}: FAILED {error}", flush=True)
    keys = ("ttfab_signal_end_ms", "endpoint_delay_from_signal_end_ms", "endpoint_to_first_byte_ms", "speech_onset_to_cancel_ack_ms")
    summary = {key: distribution([r[key] for r in runs]) for key in keys} if runs else {}
    report = {
        "schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(), "mode": args.mode,
        "scope": "Offline prerecorded audio simulation; NOT live model latency or visual reasoning accuracy" if args.mode == "mock" else "Live provider over WebSocket with synthetic speech and solid-color images",
        "environment": {"python": platform.python_version(), "platform": platform.platform(), "url": args.url},
        "method": {"clock": "client perf_counter (single monotonic clock)", "speech_end": "last fixture sample with absolute PCM amplitude >100", "input_pacing_ms": 20, "video_fps": 2,
                   "connection_setup_excluded": True, "warmup_runs_excluded": 0,
                   "barge_in": "synthetic speech onset through server WebRTC VAD to cancellation acknowledgement; excludes physical speaker playback"},
        "requested_runs": args.runs, "completed_runs": len(runs), "failures": failures,
        "summary_ms": summary, "runs": runs,
        "targets": {"ttfab_p95_lt_500": bool(runs) and not failures and summary["ttfab_signal_end_ms"]["p95"] < 500,
                    "cancel_p95_lt_150": bool(runs) and not failures and summary["speech_onset_to_cancel_ack_ms"]["p95"] < 150,
                    "zero_stale_audio": bool(runs) and all(r["stale_audio_after_cancel_ack"] == 0 for r in runs)},
    }
    path = ROOT / args.output
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"summary_ms": summary, "targets": report["targets"], "failures": failures}, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="ws://127.0.0.1:8000")
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--output", default="benchmarks/mock.json")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    asyncio.run(main(args))
