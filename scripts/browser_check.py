"""Exercise actual Chromium playback and optionally record the offline demo.

Requires requirements-dev.txt and `playwright install chromium ffmpeg`.
Use --chrome /usr/bin/google-chrome to use an existing Chrome installation.
"""
import argparse
import asyncio
import base64
import json
import subprocess
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]

# Capture the same PCM that the application routes to the speaker. No synthesized
# narration is substituted for the browser's output in the demo recording.
RECORDER = """
(() => {
  const Native = window.AudioContext;
  window.AudioContext = class extends Native {
    constructor(options) {
      super(options);
      const destination = this.createMediaStreamDestination();
      const recorder = new MediaRecorder(destination.stream, {mimeType:'audio/webm;codecs=opus'});
      const chunks=[];
      recorder.ondataavailable=e=>chunks.push(e.data);
      window.recordingStart=performance.now();
      window.finishAudio=()=>new Promise(resolve=>{
        recorder.onstop=()=>{
          const reader=new FileReader();
          reader.onload=()=>resolve(reader.result.split(',')[1]);
          reader.readAsDataURL(new Blob(chunks,{type:'audio/webm'}));
        };recorder.stop();
      });
      const original=this.createBufferSource.bind(this);
      this.createBufferSource=()=>{const source=original();source.connect(destination);return source;};
      recorder.start(100);
    }
  };
})();
"""


async def main(args):
    output = ROOT / "test-results"
    output.mkdir(exist_ok=True)
    errors = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=args.chrome, headless=True,
                                         args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        options = {"viewport": {"width": 1600, "height": 1080}}
        if args.record:
            options.update(record_video_dir=str(output), record_video_size={"width": 1600, "height": 1080})
        context = await browser.new_context(**options)
        if args.record:
            await context.add_init_script(RECORDER)
        page = await context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto(args.url)
        await page.evaluate("document.body.style.zoom = '0.82'")
        await page.screenshot(path=str(ROOT / "demo" / "console.png"), full_page=True)
        await page.wait_for_timeout(1000)
        await page.click("#demo")
        await page.wait_for_function("window.pulse.metrics.filter(m=>m.name==='ttfab_detected_end_ms').length >= 2", timeout=20000)
        await page.wait_for_function("document.querySelector('#transcript').textContent.includes('mostly blue')")
        assert await page.locator(".message.cancelled").count() >= 1
        await page.wait_for_timeout(4500)
        await page.screenshot(path=str(ROOT / "demo" / "console-active.png"), full_page=True)
        before = await page.evaluate("window.pulse.playing")
        assert before > 0
        await page.click("#interrupt")
        await page.wait_for_timeout(250)
        assert await page.evaluate("window.pulse.playing") == 0
        # A new generation must recover cleanly after cancellation.
        await page.fill("#prompt", "Describe the current scene")
        await page.locator("#prompt-form button").click()
        await page.wait_for_function("window.pulse.playing > 0")
        await page.wait_for_timeout(800)
        await page.click("#interrupt")
        await page.wait_for_timeout(1500)
        metrics = await page.evaluate("window.pulse.metrics")
        assert not await page.evaluate("window.pulse.lastError")
        report = {"passed": not errors, "browser": browser.version, "errors": errors, "scope": "Offline browser playback, cancellation, recovery and metrics", "metrics": metrics}
        (ROOT / "benchmarks" / "browser.json").write_text(json.dumps(report, indent=2) + "\n")
        if args.record:
            encoded = await page.evaluate("window.finishAudio()")
            (output / "browser-audio.webm").write_bytes(base64.b64decode(encoded))
            # Video starts when the page is created. Audio capture starts at the
            # first Start-session click; align them using the page monotonic clock.
            audio_offset = await page.evaluate("window.recordingStart / 1000")
            video = page.video
        await page.click("#disconnect")
        assert not await page.evaluate("window.pulse.ready")
        # Layout smoke check on a phone-sized viewport.
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.evaluate("document.body.style.zoom = '1'")
        assert await page.evaluate("document.documentElement.scrollWidth <= 390")
        await context.close()
        if args.record:
            video_path = await video.path()
        await browser.close()
    assert not errors, errors
    if args.record:
        subprocess.run(["ffmpeg", "-y", "-i", str(video_path), "-itsoffset", str(audio_offset),
                        "-i", str(output / "browser-audio.webm"), "-map", "0:v:0", "-map", "1:a:0",
                        "-c:v", "libx264", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-movflags", "+faststart", str(ROOT / "demo" / "pulse-demo.mp4")], check=True, capture_output=True)
    print(f"Browser checks passed. {len(metrics)} metrics captured. Recording: {args.record}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--chrome", default=None)
    parser.add_argument("--record", action="store_true")
    asyncio.run(main(parser.parse_args()))
