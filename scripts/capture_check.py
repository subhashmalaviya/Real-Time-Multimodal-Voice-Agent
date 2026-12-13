"""Validate real getUserMedia -> AudioWorklet -> WebSocket capture with fake devices."""
import argparse
import asyncio
import json
import tempfile
import wave
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]


async def main(args):
    with tempfile.TemporaryDirectory(prefix="pulse-capture-") as directory:
        fixture = Path(directory) / "microphone.wav"
        with wave.open(str(ROOT / "demo/assets/question.wav"), "rb") as source:
            speech = source.readframes(source.getnframes())
        with wave.open(str(fixture), "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(24000)
            target.writeframes(bytes(24000) + speech + bytes(96000))
        async with async_playwright() as p:
            browser = await p.chromium.launch(executable_path=args.chrome, headless=True, args=[
                "--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={fixture}",
            ])
            page = await browser.new_page(permissions=["camera", "microphone"])
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(args.url)
            await page.click("#devices")
            await page.wait_for_function("window.pulse.metrics.some(m=>m.name==='ttfab_detected_end_ms')", timeout=15000)
            assert await page.locator("#camera").evaluate("v=>v.readyState >= 2 && v.srcObject.active")
            await page.wait_for_timeout(1000)
            assert await page.evaluate("window.pulse.playing > 0")
            await page.click("#interrupt")
            assert await page.evaluate("window.pulse.playing === 0")
            metrics = await page.evaluate("window.pulse.metrics")
            assert not await page.evaluate("window.pulse.lastError")
            await page.click("#disconnect")
            assert await page.locator("#camera").evaluate("v=>v.srcObject === null")
            await browser.close()
            assert not errors, errors
            (ROOT / "benchmarks/capture.json").write_text(json.dumps({
                "passed": True, "scope": "Chromium fake microphone and camera through real getUserMedia and AudioWorklet; not physical hardware", "errors": errors, "metrics": metrics,
            }, indent=2) + "\n")
            print("Capture passed: microphone AudioWorklet, camera, VAD, PCM playback, interrupt, device cleanup")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--chrome", default=None)
    asyncio.run(main(parser.parse_args()))
