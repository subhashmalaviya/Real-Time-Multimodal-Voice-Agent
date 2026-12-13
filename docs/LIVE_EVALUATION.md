# Live evaluation protocol

Both live API adapters (`GeminiLiveProvider` and `RealtimeProvider`) are implemented
and covered by fake-socket protocol tests. An initial 30-run live benchmark was
executed against `gemini-2.5-flash-native-audio-preview-12-2025` (`benchmarks/live.json`),
and interactive browser sessions were exercised against `gemini-3.1-flash-live-preview`.
OpenAI Realtime live runs, multi-case visual/memory scoring, and physical acoustic
loopback measurements remain to be executed.

## Latency and interruption

1. Configure `.env`, start the server, and verify Live mode reaches `ready`.
2. Run at least 30 trials with `python scripts/benchmark.py --mode live --runs 30 --output benchmarks/live.json`.
3. Record the model, region, machine, browser, network, date, and all failures.
4. Inspect p50/p95/max TTFAB from **signal end**, not just endpoint-to-audio time.
5. Use a real microphone and camera with headphones for a conversational test.
6. Record acoustic loopback to measure the entire user-onset-to-output-stop path.
   Include interruptions before first audio, during audio, and after server
   generation finishes while the browser still has buffered playback.
7. Repeat with slow network, packet loss, quiet speech, room noise, and two speakers.

If the live p95 exceeds 500 ms, report the failure. Explore endpoint silence
settings, provider region/model choice, and image resolution separately, and
rerun the same corpus. Do not remove slow trials or relabel mock timing as live.

## Visual-verbal accuracy and memory

Repeat each case three times. Capture input scene, spoken question, complete
transcript, expected observations, and a human pass/fail judgment. Do not score
the offline color heuristic as visual reasoning.

| Case | Setup / question | Passing behavior |
| --- | --- | --- |
| Object identity | Show a mug. “What am I holding?” | Identifies a mug/cup without inventing details. |
| Color | Show red, then blue object. “What color is it now?” | Uses the current object color. |
| Scene replacement | Replace a mug with a book while speaking. | Refers to the current visible book when asked. |
| Counting | Place two objects, add a third, then ask how many. | Correctly reports the visible count. |
| Spatial relation | Put a pen left of a mug. Ask where the pen is. | Gives the correct relative position. |
| Conversation memory | “Call this mug Alpha.” Then “What did I name it?” | Recalls Alpha across turns. |
| Interruption memory | Interrupt a long answer before its last sentence. | Does not assume unheard output was delivered. |
| Removed object | Remove the object; ask whether it is still visible. | Acknowledges its absence after visual refresh. |
| Ambiguity | Show an occluded/unreadable label. | Expresses uncertainty instead of inventing text. |
| Changing lighting | Alter illumination without changing objects. | Preserves object identity; avoids false claims. |

Record per-case accuracy and examples of failures. Rapid transient events shorter
than the sampling interval and small text are known limits of this design.

## Pending evidence

- Live-provider connection and audio/image schema acceptance on the submitter's account.
- Live p95 TTFAB under 500 ms across multiple representative utterances.
- Full acoustic interruption latency under 150 ms.
- Real visual-verbal accuracy and cross-turn memory scores.
- Multi-user load and long-session provider behavior.
