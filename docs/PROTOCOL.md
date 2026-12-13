# Transport and lifecycle

All browser sockets are same-origin. The application checks the Origin against
`ALLOWED_ORIGINS`; CLI clients without an Origin are supported. Use authentication
at the reverse proxy for any deployment beyond localhost.

## Audio/control: `/ws?mode=mock|live`

The server waits for the live provider's `session.updated` before returning:

```json
{"type":"ready","session_id":"random-session-id","mode":"mock","sample_rate":24000,"frame_ms":20}
```

Audio messages are exactly **968 bytes**:

| Offset | Encoding | Meaning |
| --- | --- | --- |
| 0–7 | IEEE-754 float64, little endian | Client monotonic time in milliseconds at audio frame end |
| 8–967 | 480 signed PCM16 little-endian samples | 20 ms mono audio at 24 kHz |

The client clock is echoed for measurements; it is not trusted for access control,
scheduling, or session lifetime. Nonfinite timestamps and malformed packets close
the session with a visible error. Speech starts after two positive analysis frames;
up to 160 ms of pre-roll is included. The endpoint requires 200 ms of negative
frames and an utterance is forcibly ended after approximately 30 seconds.

JSON client controls:

```json
{"type":"text","text":"What is in front of me?"}
{"type":"interrupt","epoch":1,"item_id":"provider-item-id","played_ms":1350,"request_id":"correlation-id"}
{"type":"ping","client_ms":12345.6}
```

Text prompts exercise reasoning without a microphone; they are excluded from
speech TTFAB. Interrupts for stale epochs are ignored so an old client event cannot
cancel a newer generation. `played_ms` is clamped to the generated audio duration.

Important server events:

| Type | Fields / meaning |
| --- | --- |
| `speech` | `active`, optionally `end_client_ms`; server VAD state |
| `response_start` | `epoch`, `end_client_ms`, `input_kind`; begin a new generation |
| `audio` | `epoch`, `item_id`, `audio`; base64 PCM16 at 24 kHz |
| `text` | `epoch`, `delta`; assistant audio transcript |
| `user_text` | `text`; asynchronous live input transcription |
| `done` | `epoch`, `status`, optionally live provider `usage` |
| `interrupted` | `epoch`, `source`; flush playback immediately |
| `cancel_ack` | `request_id`, `epoch`, `dispatch_ms`; cancellation command processed by the app |
| `metric` | `name`, `value`, `epoch`; server endpoint-to-first-audio timing |
| `vision` | selected/seen/filter/drop counts and latest selection reason |
| `error` | user-readable message; never contains credentials |

`cancel_ack` confirms local cancellation dispatch, **not** that the remote provider
has stopped its GPU work. Live provider completion is observed through its
`response.done`; the adapter waits for it before requesting a new response.

## Video: `/ws/video/{session_id}`

Open only after `ready`. Send binary JPEG frames, normally twice per second.
The separate connection prevents a JPEG upload from sitting ahead of an audio
control message in the same WebSocket stream. Both sockets still share the network
and TCP is subject to retransmission; this is not a guarantee against congestion.

- Maximum upload: 150 KB/frame, 2 megapixels before decode.
- Decode admission: at most 5 fps; browser default: 2 fps.
- Queue capacity: one pending frame. A newer frame replaces the older pending one.
- CPU filtering runs off the event loop in a worker thread.
- Normalized output: JPEG, maximum 640×480, quality 65.
- RGB thumbnail change threshold: 0.055 mean absolute normalized difference.
- Minimum selection interval: 0.8 s; forced refresh: 3 s.
- Local latest-frame store: one image. Live model context: at most three image messages.

An accepted frame is a context update, not a request to speak. Speech endpointing
or a text prompt explicitly triggers inference.

## Cancellation and cleanup

On local voice onset, the browser calls `stop()` on all scheduled audio sources,
clears its playback queue, blocks the current epoch, and sends the played-audio
cursor. Independently, server WebRTC VAD can trigger cancellation. The server
marks the epoch inactive before awaiting provider operations. Every audio and
transcript delta is checked against the current epoch, including late network
events. Live cancellation sends `response.cancel`; truncation removes the unheard
part of the assistant item from conversation context.

The live adapter also handles cancellation before `response.created`: it records
the pending epoch and cancels that response as soon as its provider ID arrives.
Socket close tears down response and frame tasks and closes the provider socket.
Sessions expire after 30 minutes by default. The service caps simultaneous
sessions at eight. There is no automatic reconnection or conversation replay.
