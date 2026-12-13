# Pulse — Real-Time Multimodal Voice Agent

**Author:** MalaviyaSubhash (2023CS10749) · **Repository:** https://github.com/subhashmalaviya/Real-Time-Multimodal-Voice-Agent.git

An asynchronous webcam-and-microphone assistant with continuous visual sampling,
streamed audio output, conversation memory, and interruption handling.

**Two explicit modes:**

- **Live:** Gemini Multimodal Live (`BidiGenerateContent`) or OpenAI Realtime native audio + image reasoning, configured with your server-side API key (`GEMINI_API_KEY` or `OPENAI_API_KEY`).
- **Offline simulation:** included synthetic speech recordings and a color heuristic exercise the actual transport, VAD, visual filtering, playback, and cancellation. This mode does not understand spoken questions or perform AI reasoning.

**Evidence status:** automated tests (`22` passing), local 30-run offline benchmarks (`274.6 ms` p95 TTFAB, `50.4 ms` p95 cancel ack), Chromium capture/playback checks, and a 30-run Gemini Live benchmark ([benchmarks/live.json](benchmarks/live.json), `31.1 ms` p95 app cancel ack; `4,249 ms` p95 cloud TTFAB) were executed. Sub-500 ms TTFAB was achieved in the offline transport/VAD benchmark; live cloud TTFAB depends on network RTT and provider inference latency. Physical hardware acoustic cancellation and OpenAI Realtime live runs remain unverified.

![Pulse console](demo/console-active.png)

## Start in two minutes

Requirements: Python 3.11–3.12, a recent Chrome/Edge browser, and internet access for initial dependency installation. The offline app itself makes no external network requests.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 200000 --ws-max-queue 16
```

Open **http://localhost:8000** and choose **Run guided simulation**. No camera, microphone, API key, model download, or GPU is needed. Alternatively, run `bash scripts/run.sh` on Linux/macOS.

On Windows use `py -3 -m venv .venv`, `.venv\Scripts\activate`, then the same `pip` and `uvicorn` commands.

The simulation sends a real prerecorded question through the 20 ms PCM protocol and WebRTC VAD. It selects a red scene, streams prerecorded speech, interrupts it, changes to blue, and responds again. The visible labels and logs identify all simulated content.

## Use a live model

1. Copy `.env.example` to `.env` and set either `GEMINI_API_KEY` (default `GEMINI_MODEL=gemini-3.1-flash-live-preview`, `GEMINI_VOICE=Aoede`) or `OPENAI_API_KEY` (`OPENAI_MODEL=gpt-realtime`).
2. Keep `LIVE_PROVIDER=auto` (uses Gemini if `GEMINI_API_KEY` is set, otherwise OpenAI), or set `LIVE_PROVIDER=gemini|openai`. Restart the server after changing environment settings.
3. Select **Live model**, click **Start session**, then **Enable camera & mic**. Grant browser permission.
4. Hold an object in front of the camera and ask a question. Ask a follow-up to test conversation memory. Speak while Pulse is answering to interrupt it.
5. Use **Export session metrics** to save the measurements. Wear headphones when testing barge-in to avoid speaker-to-microphone echo.

Camera images and microphone speech are sent to the configured provider (Google Gemini Live or OpenAI Realtime) in Live mode. The API key stays on the server. In Offline mode all processing stays local. The application does not persist user media or conversation transcripts; the browser displays the current session and exports metrics only on request. Provider-side data handling is governed by your API account settings.

Camera/microphone access requires localhost or HTTPS. For remote deployment, terminate HTTPS/WSS at a reverse proxy, set `ALLOWED_ORIGINS` to its exact origin, and add authentication and per-user rate limits. The provided configuration is deliberately bound to localhost for review, not intended as an unauthenticated public service. The application does not silently reconnect or replay speech after a provider failure; start a fresh session.

## Docker

```bash
docker compose up --build
```

Open http://localhost:8000. Compose reads `.env` if present and starts without a key for offline review. The container runs as a non-root user and exposes a health check. A Dockerfile and Compose configuration are provided; this environment did not execute a Docker build.

## Verify and benchmark

```bash
pip install -r requirements-dev.txt
pytest -q
python scripts/evaluate_filters.py
# Keep the application server running for these commands:
python scripts/benchmark.py --mode mock --runs 30 --output benchmarks/mock.json
playwright install chromium ffmpeg
python scripts/browser_check.py --record
python scripts/capture_check.py
```

To use installed Chrome, add `--chrome /usr/bin/google-chrome` to `browser_check.py` (adjust for your OS). Demo encoding requires the `ffmpeg` command. The optional fixture regeneration script requires `libespeak-ng1`; runtime playback uses bundled WAVs and does not require eSpeak.

For exact Linux test-environment versions, use `pip install -r requirements-lock.txt` in a separate virtual environment. The regular requirements files are preferable on other operating systems.

Live benchmark, after configuring the key (incurs API usage):

```bash
python scripts/benchmark.py --mode live --runs 30 --output benchmarks/live.json
```

Do not replace the offline benchmark label with a live label. See [benchmark methodology](docs/BENCHMARKS.md) and [live evaluation protocol](docs/LIVE_EVALUATION.md). The command records failures and raw per-run values, measures from known fixture signal end, includes endpointing time, and never treats a text prompt as a speech TTFAB sample.

## Submission contents

| Item | Location |
| --- | --- |
| Implementation report and architecture | [docs/REPORT.md](docs/REPORT.md) |
| Recorded simulation with actual browser audio | [demo/pulse-demo.mp4](demo/pulse-demo.mp4) |
| Raw 30-run offline timings | [benchmarks/mock.json](benchmarks/mock.json) |
| Browser playback measurements | [benchmarks/browser.json](benchmarks/browser.json) |
| Browser camera/microphone capture check | [benchmarks/capture.json](benchmarks/capture.json) |
| Visual/VAD synthetic probes | [benchmarks/filters.json](benchmarks/filters.json) |
| Protocol reference | [docs/PROTOCOL.md](docs/PROTOCOL.md) |
| Tests | `tests/` |
| Server/provider code | `app/` |
| Browser and AudioWorklet | `web/` |

Create the archive with `python scripts/package.py`. It writes `dist/pulse-topcoder-submission.zip`, a SHA-256 sidecar, and a manifest inside the ZIP. The allowlist excludes `.env`, virtual environments, caches, and raw recording scratch files.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Live mode closes at connection | Check the server key, billing/model access, model name, and outbound `wss://api.openai.com:443` connectivity. Offline mode remains available. |
| No camera/microphone | Open localhost or HTTPS, check browser permissions, and close other applications using the device. |
| False interruptions | Use headphones, reduce room noise, and speak near the microphone. Browser echo cancellation is requested but depends on the device. |
| Very soft speech is missed | Increase microphone gain. The VAD deliberately uses an adaptive energy floor; constants are in `app/vad.py` and `web/capture-worklet.js`. |
| Pauses split a sentence | Increase `silence_ms` in `VoiceDetector`; this trades endpoint robustness for additional TTFAB. |
| Tiny text or rapid movement missed | Move the camera closer. Sampling is 2 fps with a 640×480 limit; this is not a full video-understanding model. |
| TestClient hangs in a restrictive sandbox | Run tests in an environment that permits local sockets and thread communication. |

## Official protocol references

- [Realtime conversations, images, audio deltas, and interruptions](https://developers.openai.com/api/docs/guides/realtime-conversations)
- [Realtime client event schema](https://developers.openai.com/api/reference/resources/realtime/client-events)
- [Server WebSocket connections](https://developers.openai.com/api/docs/guides/voice-websockets?voice-api=realtime)

MIT-licensed project code; dependency licenses remain separate.
