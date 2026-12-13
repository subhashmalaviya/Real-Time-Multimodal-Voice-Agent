# Third-party components and fixture provenance

Project-authored Python, JavaScript, CSS, HTML, scripts and documentation use the
root MIT license. Installed libraries are not vendored in this archive and retain
their own licenses. Consult package metadata for the exact installed versions.

| Component | Purpose | Upstream |
| --- | --- | --- |
| FastAPI / Starlette / Uvicorn | ASGI HTTP and WebSocket server | https://github.com/fastapi/fastapi / https://github.com/encode/starlette / https://github.com/encode/uvicorn |
| websockets | Async provider/client WebSockets | https://github.com/python-websockets/websockets |
| webrtcvad-wheels | Packaged WebRTC VAD | https://github.com/daanzu/py-webrtcvad-wheels |
| NumPy / Pillow | PCM analysis and image filtering | https://numpy.org / https://python-pillow.org |
| pytest / Playwright / httpx | Tests and browser recording | https://pytest.org / https://playwright.dev / https://www.python-httpx.org |
| eSpeak NG (optional external tool) | Generate original synthetic speech WAVs | https://github.com/espeak-ng/espeak-ng |
| FFmpeg (optional external tool) | Encode the recorded demonstration | https://ffmpeg.org |

The WAV files in `demo/assets/` are synthetic speech generated from the original
short scripts in `app/providers/mock.py` and `scripts/generate_assets.py`, using
eSpeak NG. They contain no human recordings. No eSpeak engine binary or voice
database is redistributed. The colored mug scene is drawn by the project's own
canvas code, with no third-party image assets. The MP4 records the functioning
offline UI and its actual prerecorded audio playback. No external font or CDN
is required by the application.

The live mode depends on the user's OpenAI API account and its service terms;
API access is not included in this archive.
