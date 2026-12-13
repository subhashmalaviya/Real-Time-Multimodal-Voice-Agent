# Pulse: Implementation and Evaluation Report

**Challenge:** Real-Time Multimodal Voice Agent (Sub-500ms Video-to-Speech Streaming)  
**Author:** MalaviyaSubhash (2023CS10749)  
**Repository:** https://github.com/subhashmalaviya/Real-Time-Multimodal-Voice-Agent.git  
**Date:** December 13, 2026

## Executive Summary: What Was Done & How It Was Achieved

To eliminate the 2.5–5.0 second latency of sequential ASR → LLM → TTS pipelines and static prompt-time image snapshots, **Pulse** implements an event-driven, dual-lane WebSocket streaming voice and vision agent with integrated multimodal speech generation:

1. **Separated Real-Time Transport (`app/main.py`, `web/app.js`, `web/capture-worklet.js`):**
   Audio/control events run over `/ws` using 20 ms binary PCM16 frames (`968` bytes with client monotonic timestamps) captured off the UI thread in an `AudioWorklet`, while camera JPEG frames flow asynchronously over a dedicated `/ws/video/{session_id}` socket so image uploads do not queue ahead of audio or interruption controls.
2. **Low-Latency Voice Activity Detection (`app/vad.py`):**
   Incoming 24 kHz PCM is resampled in an analysis copy to 16 kHz for `webrtcvad` (mode 2) combined with an adaptive RMS energy floor, 2-frame onset hysteresis, 160 ms pre-roll ring buffer, and 200 ms endpoint hangover (10 negative frames), balancing fast turn completion against stationary background noise rejection.
3. **Dynamic Visual Buffering & Context Bounding (`app/vision.py`, `app/providers/realtime.py`):**
   Continuous camera frames (2 fps client sampling, 5 fps server admission ceiling) are validated, EXIF-normalized, resized to at most 640×480, and scored via 32×24 RGB thumbnail mean absolute difference (`0.055` threshold, `0.8 s` cooldown, `3.0 s` heartbeat refresh) inside a worker thread behind a single-slot latest-frame-wins queue (`maxsize=1`). The live provider maintains at most 3 visual messages in context (`conversation.item.delete` on older frames), saving compute and bounding vision tokens without losing scene changes.
4. **Pipelined Streaming Multimodal Inference (`app/providers/gemini_live.py`, `app/providers/realtime.py`, `app/providers/mock.py`):**
   Instead of chaining separate ASR, LLM, and TTS calls, `GeminiLiveProvider` (Gemini Multimodal Live `BidiGenerateContent`) and `RealtimeProvider` (OpenAI Realtime) keep a persistent WebSocket session open, continuously stream audio (resampled to 16 kHz for Gemini or 24 kHz for OpenAI) and selected JPEG camera frames, signal turn end at VAD endpoint, and forward 24 kHz PCM output audio chunks immediately to the Web Audio scheduler (`12 ms` lookahead margin). A deterministic `MockProvider` streams prerecorded PCM responses in 40 ms chunks to exercise the complete transport, VAD, vision filter, and playback pipeline offline.
5. **Sub-150 ms Epoch-Based Barge-In & Echo Guard (`app/session.py`, `web/app.js`, `web/capture-worklet.js`):**
   Interruption operates on two fast paths: local AudioWorklet energy onset immediately stops all scheduled `AudioBufferSourceNode` instances (`local_stop_dispatch_ms` 0.0–0.2 ms), while server VAD immediately marks the active generation `epoch` inactive, sends `interrupted`, cancels the local task, issues `response.cancel` (for OpenAI Realtime) or drops stale turns cleanly, and clears unheard playback queues. An **Echo guard: ON** toggle (default for laptop speakers; toggleable to **Hands-free barge-in** for headphones) prevents speaker-to-mic acoustic echo from triggering self-interruption loops while keeping instant **■ Interrupt** / `Space` cancellation available.
6. **Verification, Benchmarking & Packaging (`tests/`, `scripts/`, `benchmarks/`, `demo/`):**
   Verified with 22 automated pytest tests, 30-run paced offline TTFAB and barge-in benchmarks (`benchmarks/mock.json`), a 30-run live Gemini API benchmark (`benchmarks/live.json`), synthetic filter/VAD probes (`benchmarks/filters.json`), Chromium playback and fake-device capture checks (`benchmarks/browser.json`, `benchmarks/capture.json`), a 20-second recorded simulation demo with audio (`demo/pulse-demo.mp4`), Docker/Compose setup, and SHA-256 submission packaging (`scripts/package.py`).

## Result and evidence status

Pulse implements continuous microphone and webcam ingestion, dynamic frame
selection, persistent multimodal inference connections (Gemini Live and OpenAI
Realtime), streamed PCM playback, and coordinated generation/playback cancellation.
A browser console exposes the conversation, video, filtering decisions, Echo guard,
and latency measurements.

The deliverable contains the source, a functioning offline simulation, a recorded
simulation with audio, 22 automated tests, raw offline and live Gemini benchmark
results, and reproducible local/container setup.

The offline transport and VAD benchmark meets the sub-500 ms TTFAB and sub-150 ms
cancellation targets locally. A 30-run live benchmark was also executed against
Gemini Live (`benchmarks/live.json`); live interruption acknowledgement met `<150 ms`,
while live cloud TTFAB exceeded `<500 ms` due to public-internet RTT and cloud
audio-generation latency. OpenAI Realtime and Docker builds remain unexecuted in this
environment. The report does not claim that live cloud TTFAB has achieved sub-500 ms.

## Architecture

```text
Browser                                      Python / asyncio
┌────────────────────────────┐               ┌──────────────────────────┐
│ Microphone → AudioWorklet   │  audio/control│ Session + WebRTC VAD     │
│ 24 kHz PCM, 20 ms packets   ├── WebSocket ─→│ pre-roll, endpointing    │
│ Local onset → playback stop│               │ epoch-based cancellation │
├────────────────────────────┤               ├──────────────────────────┤
│ Webcam → 2 fps JPEG sampler│  separate     │ latest-frame queue       │
│ 640×480 / upload bound      ├── WebSocket ─→│ CPU filter in worker     │
├────────────────────────────┤               │ novelty + refresh        │
│ PCM buffer-source playback │← audio deltas ├──────────────────────────┤
│ transcript + metrics UI    │               │ Provider adapter         │
└────────────────────────────┘               │ Live Realtime / Mock     │
                                             └────────────┬─────────────┘
                                                          │ persistent WS
                                             ┌────────────▼─────────────┐
                                             │ Native multimodal model  │
                                             │ audio + selected images  │
                                             │ conversation → audio     │
                                             └──────────────────────────┘
```

The browser has no build step or frontend framework dependency. FastAPI/Uvicorn
serve static assets and manage WebSockets. Provider adapters isolate external
inference from transport and UI. Each session owns its VAD, visual queue, provider
connection, generation epoch, and background tasks. Slow image decoding runs in a
worker thread, while generation events are handled asynchronously.

## Phase 1 — Streaming ingestion and VAD

Microphone capture runs in an AudioWorklet, rather than a UI-thread recording
callback. Each binary packet contains a client monotonic timestamp and 480 PCM16
samples. Browser echo cancellation and noise suppression are requested.

The server uses WebRTC VAD at 16 kHz on a resampled analysis copy; the provider
receives the original 24 kHz input. Two consecutive voiced frames establish onset.
An adaptive energy floor rejects low-level stationary noise, with a lower release
threshold during speech to preserve quiet phonemes. Up to 160 ms of pre-roll
preserves initial speech. Ten negative frames establish a 200 ms endpoint; a
30-second utterance cap bounds a microphone that stays active indefinitely.

A separate browser energy detector can stop playback after three positive frames
without waiting for network transit. It is an early-interruption heuristic, while
server WebRTC VAD determines utterance boundaries. Neither detector is claimed to
be perfect across speakers and noise environments.

The service validates packet lengths and timestamps, limits sessions and lifetime,
checks browser origins, and closes malformed sessions cleanly. Audio upload
backpressure terminates a congested session rather than silently replaying stale
speech later. Video uses a separate WebSocket lane so image uploads do not precede
audio control messages on the same TCP stream.

## Phase 2 — Dynamic visual buffering

Camera acquisition continues independently of speech. The browser samples two
JPEG frames per second. The server admits at most five per second, limits encoded
and decoded size, normalizes to at most 640×480, and computes a 32×24 RGB thumbnail.

Selection compares normalized RGB mean absolute difference with the last selected
frame. A threshold of 0.055 detects changes, including color-only changes that
grayscale hashes may miss. A minimum 0.8-second interval limits rapid updates;
a 3-second refresh prevents a static scene from becoming indefinitely stale.

The pending queue holds one frame and uses a latest-frame-wins policy. Local
visual memory holds one selected image. Live inference retains at most three
visual messages and deletes older image messages; audio/text conversation history
remains in the provider session, subject to its automatic context truncation.

The filter is a cheap visual novelty heuristic, **not** semantic object detection.
The multimodal model extracts meaning from selected images. This trades a small,
bounded visual context for loss of fast transients and fine details. Measured frame
reduction is a proxy for fewer image inputs, not a measured token-cost reduction.

## Phase 3 — Pipelined multimodal inference and speech

The live path uses a native audio-and-image Realtime model. This implements the
purpose of the VLM-plus-TTS phase through integrated multimodal speech generation,
instead of placing separate ASR, text generation, and TTS calls in series.

The provider socket is established at session start and reused. Selected image
messages are inserted continuously. Voice activity detection is disabled on the
provider because the local pipeline explicitly commits audio and requests a
response at its endpoint. `response.output_audio.delta` messages are forwarded
immediately as they arrive, and transcript deltas update the UI. Input transcription
is asynchronous and is not a prerequisite for generating audio.

The browser schedules short PCM buffers for continuous playback with a small
12 ms scheduling margin. A new generation flushes old buffers. An 8-second maximum
queued playback horizon cancels a response that would otherwise build excessive
buffering. Conversation state stays in the live session across turns; automatic
context truncation bounds long conversations. No persistent cross-session memory
is implemented.

The mock provider intentionally uses a 60 ms startup delay, color-based response
selection, and prerecorded synthetic speech streamed in 40 ms chunks. It provides
deterministic transport evidence and a reproducible demo, not conversational AI.

## Phase 4 — Barge-in and cancellation

Interruption has two independent fast paths: browser onset stops scheduled audio
locally, and server VAD disables the active generation. The server marks an epoch
inactive before awaiting remote operations. Browser and server both reject stale
epoch chunks, preventing late network packets from restarting canceled speech.

Live cancellation sends `response.cancel` once per response. If cancellation races
with `response.created`, the adapter remembers the canceled pending epoch and
cancels as soon as the provider ID arrives. The browser reports the duration of
audio actually scheduled as played; `conversation.item.truncate` removes the
unheard suffix from context. The cursor is clamped to generated duration.

The next response waits for the previous provider completion event, with a bounded
timeout. Device and socket cleanup cancel background tasks. Provider errors are
visible and require an explicit reconnect rather than an invisible speech replay.

## Measured results

Run environment: Linux x86-64, Python 3.12.3, localhost transport, headless Chrome;
full environment/version strings are recorded in the raw JSON. The final 30-run
offline benchmark used one paced synthetic question and an interrupting speech
fixture, cycling red/green/blue scenes. All 30 trials completed, with no excluded warmups.

| Offline metric (`benchmarks/mock.json`) | p50 | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Signal end → first audio byte | 273.376 ms | 274.560 ms | 274.870 ms |
| Signal end → endpoint event | 211.970 ms | 212.670 ms | 212.875 ms |
| Endpoint event → first audio byte | 61.364 ms | 62.147 ms | 62.367 ms |
| Interrupting speech onset → app cancel acknowledgement | 49.724 ms | 50.404 ms | 50.934 ms |

Raw data: `benchmarks/mock.json`. Every run received zero old-epoch audio chunks
after the cancellation acknowledgement. These measurements establish that the
local simulation and transport fit the requested latency envelope; they do not
establish live provider latency or remote GPU cancellation time.

### Live Gemini API measurements

A 30-run paced live benchmark was executed against `gemini-2.5-flash-native-audio-preview-12-2025`
(`benchmarks/live.json`, 30/30 completed, `0` failures, `0` stale audio chunks):

| Live metric (`benchmarks/live.json`) | p50 | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Signal end → first audio byte | 3,047.337 ms | 4,249.222 ms | 5,134.145 ms |
| Signal end → endpoint event | 212.254 ms | 212.959 ms | 213.094 ms |
| Endpoint event → first audio byte | 2,835.385 ms | 4,036.196 ms | 4,921.747 ms |
| Interrupting speech onset → app cancel acknowledgement | 29.628 ms | 31.110 ms | 31.797 ms |

Following the `benchmarks/live.json` run, `GeminiLiveProvider` was updated to
default to `gemini-3.1-flash-live-preview` with `thinkingLevel: "MINIMAL"`,
`VAD_SILENCE_MS=140`, and `contextWindowCompression` (`slidingWindow.targetTokens: 4000`),
and a live browser webcam/mic session observed `endpoint_to_server_audio_ms` of
`896–1,260 ms` in early turns (climbing to `1,619–2,208 ms` before compression was
added). Sub-500 ms live TTFAB was not reached over residential internet due to
cross-region RTT and cloud audio-synthesis latency.

The Chromium playback run (`benchmarks/browser.json`) recorded two detected-end
speech TTFAB estimates at `267.3 ms` and software playback-stop dispatch at `0.2 ms`.
These values exclude physical output-device buffer drain. The stronger fixture timing
above includes a known signal-end reference; see `docs/BENCHMARKS.md`.

The synthetic visual probe (`benchmarks/filters.json`) retained 20 of 100 frames,
reducing image selection by 80%, while retaining all five known scene transitions.
Median processing was `2.68 ms/frame` and p95 `3.70 ms/frame` on this machine. This is
a controlled color/motion experiment, not semantic event recall on real video.

Clean speech and speech mixed with seeded white noise at PCM standard deviations
100 and 500 each produced one start/end pair in the final probe. Noise-only input
at standard deviation 100 produced none. This is limited synthetic evidence; no
human-speaker VAD precision or recall score is asserted.

## Verification and reproducibility

- **22 automated tests:** VAD onset/pre-roll/endpoint, quiet-noise rejection,
  malformed PCM, scene-change retention, refresh/rate limits, image validation,
  latest-frame replacement, generation cancellation, stale-event rejection,
  socket lifecycle, origin checks, and fake-provider protocol/cancellation races
  for both OpenAI Realtime and Gemini Live (`BidiGenerateContent`).
- **Browser scenario:** actual PCM playback, red-to-blue visual update, interrupt,
  new-generation recovery, mobile layout, JavaScript error checks, and metrics.
- **Capture scenario:** Chromium fake camera and microphone through real
  `getUserMedia`, AudioWorklet processing, WebSocket transmission, VAD, playback,
  interruption, and media-track cleanup. This verifies capture plumbing, not
  physical hardware or real acoustic echo cancellation.
- **Artifacts:** raw JSON reports, test XML, original speech fixtures, optional
  fixture generator, benchmark scripts, pinned direct requirements, a complete
  Linux dependency snapshot, Dockerfile, Compose configuration, and ZIP manifest.

`demo/pulse-demo.mp4` is a recording of the functioning offline app with the same
audio routed to playback. It shows simulation and cancellation, not an API-backed
conversation. Docker configuration is included but a Docker build was not run.

## Known limits and remaining live acceptance work

The system requires an external API key for real multimodal reasoning. Availability
and latency depend on account access, model, region, and network. There is no
fallback that silently substitutes offline output for a failed live request.

VAD endpointing trades speed against mid-sentence pauses; low-energy speech and
abrupt noise still need broader evaluation. Browser audio processing varies by
device. WebSocket transport can suffer TCP retransmission delays. Two-frame-per-
second visual sampling can miss fast events, and 640×480 images limit small-text
recognition. Automatic context truncation can eventually remove older conversation
details. The localhost service needs authentication and deployment hardening before
being exposed publicly.

Before claiming full live challenge compliance, run the live benchmark and the
visual/memory cases in `docs/LIVE_EVALUATION.md`, then measure acoustic interruption
with a common-clock microphone/speaker recording. The live p95 targets and semantic
scores must be reported from those actual measurements, including failures.

## Official implementation references

- [Realtime conversation lifecycle, image input, streamed audio and interruption](https://developers.openai.com/api/docs/guides/realtime-conversations)
- [Realtime client events and session schema](https://developers.openai.com/api/reference/resources/realtime/client-events)
- [Server WebSocket connection protocol](https://developers.openai.com/api/docs/guides/voice-websockets?voice-api=realtime)
