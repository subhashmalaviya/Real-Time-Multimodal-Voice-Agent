# Measurement definitions and reproduction

## What counts as TTFAB

The principal benchmark uses one monotonic clock in a WebSocket client:

`TTFAB = first received audio event time − known input speech signal end time`

The end reference is the final synthetic question sample with absolute PCM16
amplitude above 100. Input is paced at 20 ms, including trailing silence. Thus the
measurement includes VAD hangover, the additional endpoint wait, network transport,
provider processing, and the first returned audio event. Connection establishment
is excluded because the assistant keeps its session open before the user speaks.
No warmup runs are discarded. Percentiles use NumPy's linear interpolation.

The browser has no ground-truth annotation for live microphone speech. Its
`ttfab_detected_end_ms` uses the last server-classified voiced frame timestamp
from the browser clock. This estimate can differ from physical utterance end.
The known-signal benchmark is the stronger result for the supplied fixture.

`endpoint_to_server_audio_ms` measures only the application endpoint event to
first provider audio. It excludes VAD endpointing and downstream browser delivery.
It is a diagnostic and must not be substituted for challenge TTFAB.

Text prompts have no speech end and are excluded from speech TTFAB. An audio byte
arriving is also distinct from acoustic sound: playback buffering and device
latency occur afterward.

## Interruption metrics

- `speech_onset_to_cancel_ack_ms`: the known start of an interrupting speech fixture
  through server WebRTC VAD to application cancellation acknowledgement. It includes
  detection and local transport, but excludes physical speaker response and remote
  provider cancellation acknowledgement.
- `local_stop_dispatch_ms`: browser detection/click handler to completion of
  stopping scheduled audio nodes and clearing the queue. This does not include
  the preceding detection interval, device buffer drain, or acoustic loopback.
- `cancel_ack_rtt_ms`: client interrupt request to application acknowledgement.
- `stale_audio_after_cancel_ack`: old-epoch chunks received after acknowledgement.
  The offline harness expects zero; the browser independently blocks old epochs.

Do not interpret a 0.0 ms rounded browser dispatch value as zero acoustic latency.
For a physical sub-150 ms claim, record microphone onset and speaker output on a
common audio device/loopback clock and measure actual sound cessation.

## Included experiments

1. `benchmarks/mock.json`: 30 offline trials using a real question WAV, real
   WebSocket pacing, real WebRTC VAD, 2 fps synthetic color frames, and an interrupting
   speech WAV. Mock response startup includes an explicit 60 ms simulated delay and
   prerecorded PCM sent in 40 ms chunks. This is a transport/system benchmark,
   not evidence for live model speed.
2. `benchmarks/browser.json`: actual Chromium browser metrics from the guided
   simulation, cancellation, and successful new-generation playback. Errors are
   recorded. The local stop measurement is software dispatch only.
3. `benchmarks/filters.json`: 100 synthetic visual frames over 50 virtual seconds;
   seeded VAD probes with one synthetic English question, quiet noise, and white
   noise mixed into speech. Synthetic scene changes are known in advance. These
   probes do not establish semantic event recall or population-level VAD accuracy.
4. `benchmarks/capture.json`: real browser media APIs and AudioWorklet capture using
   Chromium's deterministic fake microphone/camera, followed by server VAD and
   browser audio playback. Physical microphones/speakers were not tested.

Reproduction commands are in the README. `benchmark.py --mode live` uses the same
wire format against the live adapter and writes failures explicitly. A transcript
captured before cancellation can be partial; `color_mentioned` is diagnostic, not
an accuracy score. Follow `LIVE_EVALUATION.md` for semantic accuracy and memory.

The absolute results will vary with CPU scheduling, network location, model,
provider load, voice, utterance length, and background noise. There is no claim
that results from this localhost simulation generalize to a remote deployment.
