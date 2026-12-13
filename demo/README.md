# Demonstration

Open `pulse-demo.mp4` in a video player. The recording shows the real application
running locally, with the same audio buffers sent to browser playback captured
and muxed into the video. It is explicitly an **offline simulation**.

The sequence starts a session, sends an actual speech fixture through VAD, streams
a response for the red scene, interrupts playback, changes to blue, sends another
speech fixture, and starts a new response after cancellation. Counters show frame
filtering and measured timing. A subsequent text prompt verifies recovery after
an interruption; text prompts are excluded from speech TTFAB.

Approximate sequence (exact timing varies when re-recorded):

- 0–3 s: console and session startup.
- 3–7 s: speech input, red-scene response, interruption.
- 7–13 s: blue scene and second speech turn.
- 13–20 s: streamed playback, interruption, text-turn recovery.

Regenerate with `python scripts/browser_check.py --record` while the server is
running. See the README for Playwright and FFmpeg setup. The `console*.png` files
are screenshots from the same app. The WAVs under `assets/` are original synthetic
fixtures; `scripts/generate_assets.py` reproduces them.
