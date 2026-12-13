const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws,
  videoWS,
  audio,
  micStream,
  capture,
  micSource,
  muteNode,
  frameTimer,
  pingTimer;
let epoch = 0,
  blocked = new Set(),
  sources = [],
  timeline = [],
  nextPlay = 0,
  currentItem;
let firstByte = false,
  endClientMs = null,
  activeMessage,
  ready = false,
  sceneColor = "red",
  simulated = false;
let inputKind = "audio",
  metrics = [],
  stopRequests = new Map(),
  generationActive = false,
  demoRunning = false;
let sessionMode = "mock",
  inputPump = false,
  lastError = null,
  echoGuard = true,
  playbackTailUntil = 0,
  lastSpeakerRms = 0;
const micPreroll = [],
  SILENCE_PCM = new ArrayBuffer(960);
const scene = $("scene"),
  ctx = scene.getContext("2d");
for (let i = 0; i < 9; i++)
  $("waveform").appendChild(document.createElement("i"));

function note(text, error = false) {
  $("notice").textContent = text;
  $("notice").className = error ? "error" : "";
  if (error) lastError = text;
}
function log(text) {
  const row = document.createElement("div");
  row.textContent = `${new Date().toLocaleTimeString()}  ${text}`;
  $("events").prepend(row);
  while ($("events").children.length > 80) $("events").lastChild.remove();
}
function metric(name, value, extra = {}) {
  metrics.push({
    name,
    value,
    epoch,
    mode: sessionMode,
    at: performance.now(),
    ...extra,
  });
}
function send(event) {
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(event));
}
function state(text, active = false) {
  $("agent-state").textContent = text.toUpperCase();
  $("voice-status").textContent = text;
  $("waveform").classList.toggle("active", active);
}
function message(role, text = "") {
  $("transcript").querySelector(".empty")?.remove();
  const row = document.createElement("div");
  row.className = `message ${role}`;
  const label = document.createElement("label");
  label.textContent =
    role === "user"
      ? "YOU"
      : `PULSE${sessionMode === "mock" ? " · SIMULATED" : ""}`;
  const p = document.createElement("p");
  p.textContent = text;
  row.append(label, p);
  $("transcript").append(row);
  while ($("transcript").children.length > 50)
    $("transcript").firstChild.remove();
  $("transcript").scrollTop = $("transcript").scrollHeight;
  return row;
}
function drawScene(time = 0) {
  const palettes = {
    red: ["#422a25", "#b5634e", "#ecaf82"],
    green: ["#213e31", "#668b63", "#b8d7a3"],
    blue: ["#233443", "#527da0", "#9ec8e8"],
  };
  const [bg, mid, light] = palettes[sceneColor];
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 640, 480);
  ctx.strokeStyle = "#ffffff09";
  ctx.lineWidth = 1;
  for (let i = 0; i < 640; i += 40) {
    ctx.beginPath();
    ctx.moveTo(i, 0);
    ctx.lineTo(i, 480);
    ctx.stroke();
  }
  for (let i = 0; i < 480; i += 40) {
    ctx.beginPath();
    ctx.moveTo(0, i);
    ctx.lineTo(640, i);
    ctx.stroke();
  }
  ctx.fillStyle = "#00000025";
  ctx.beginPath();
  ctx.ellipse(320, 350, 145, 20, 0, 0, Math.PI * 2);
  ctx.fill();
  const y = 220 + Math.sin(time / 1800) * 5;
  ctx.fillStyle = mid;
  ctx.beginPath();
  ctx.roundRect(218, y - 70, 166, 176, 25);
  ctx.fill();
  ctx.strokeStyle = mid;
  ctx.lineWidth = 22;
  ctx.beginPath();
  ctx.arc(391, y, 43, -Math.PI * 0.55, Math.PI * 0.55);
  ctx.stroke();
  ctx.fillStyle = light;
  ctx.beginPath();
  ctx.ellipse(301, y - 68, 82, 16, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#1d1814";
  ctx.beginPath();
  ctx.ellipse(301, y - 68, 69, 9, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#ffffffb0";
  ctx.font = "10px monospace";
  ctx.fillText("SIMULATED CAMERA / COLOR TEST SCENE", 24, 452);
  requestAnimationFrame(drawScene);
}
requestAnimationFrame(drawScene);
for (const button of document.querySelectorAll("[data-color]"))
  button.onclick = () => setColor(button.dataset.color);
function setColor(color) {
  sceneColor = color;
  document
    .querySelectorAll("[data-color]")
    .forEach((b) => b.classList.toggle("active", b.dataset.color === color));
  log(`Scene changed → ${color}`);
}

async function initAudio() {
  if (!audio || audio.state === "closed")
    audio = new AudioContext({ sampleRate: 24000, latencyHint: "interactive" });
  await audio.resume();
}
function isPlaybackActive() {
  return Boolean(
    audio && (sources.length > 0 || audio.currentTime < playbackTailUntil),
  );
}
function syncCapturePlayback() {
  if (!capture) return;
  const playing = isPlaybackActive();
  capture.port.postMessage({
    playing,
    speakerRms: playing ? lastSpeakerRms : 0,
  });
}
function flushPlayback() {
  const now = audio?.currentTime || 0;
  let played = 0;
  for (const segment of timeline)
    if (segment.item === currentItem)
      played +=
        Math.max(0, Math.min(now - segment.start, segment.duration)) * 1000;
  for (const source of sources) {
    try {
      source.stop();
    } catch {}
    source.disconnect();
  }
  sources = [];
  timeline = [];
  nextPlay = now;
  playbackTailUntil = audio ? now + 0.2 : 0;
  lastSpeakerRms = 0;
  syncCapturePlayback();
  setTimeout(syncCapturePlayback, 220);
  return { item_id: currentItem, played_ms: Math.floor(played) };
}
function interrupt(source = "button", notify = true) {
  const start = performance.now();
  const cursor = flushPlayback();
  blocked.add(epoch);
  generationActive = false;
  const duration = performance.now() - start;
  metric("local_stop_dispatch_ms", duration, { source });
  $("barge").innerHTML = `${duration.toFixed(1)}<small> ms</small>`;
  if (activeMessage && !activeMessage.classList.contains("cancelled")) {
    activeMessage.classList.add("cancelled");
    const em = document.createElement("em");
    em.textContent = "Interrupted · queued audio discarded";
    activeMessage.append(em);
  }
  state("Listening");
  if (notify) {
    const id = crypto.randomUUID();
    stopRequests.set(id, performance.now());
    send({ type: "interrupt", epoch, ...cursor, request_id: id });
  }
  log(`Barge-in (${source}) · playback flushed in ${duration.toFixed(2)} ms`);
}
function play(event) {
  if (blocked.has(event.epoch) || event.epoch !== epoch) return;
  const binary = atob(event.audio);
  const buffer = new ArrayBuffer(binary.length);
  const bytes = new Uint8Array(buffer);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  const pcm = new Int16Array(buffer),
    chunk = audio.createBuffer(1, pcm.length, 24000),
    channel = chunk.getChannelData(0);
  let sumSq = 0;
  for (let i = 0; i < pcm.length; i++) {
    const s = pcm[i] / 32768;
    channel[i] = s;
    sumSq += s * s;
  }
  const chunkRms = Math.sqrt(sumSq / Math.max(1, pcm.length));
  lastSpeakerRms = lastSpeakerRms * 0.6 + chunkRms * 0.4;
  if (!firstByte) {
    firstByte = true;
    if (endClientMs !== null) {
      const latency = performance.now() - endClientMs;
      metric("ttfab_detected_end_ms", latency);
      $("ttfab").innerHTML = `${latency.toFixed(0)}<small> ms</small>`;
    } else {
      $("ttfab").innerHTML = "—<small> ms</small>";
    }
    $("ttfab-note").textContent =
      inputKind === "text"
        ? "Text turn · excluded from speech TTFAB"
        : `${sessionMode === "mock" ? "Simulation · " : ""}from detected speech end`;
  }
  currentItem = event.item_id;
  if (nextPlay - audio.currentTime > 8) {
    interrupt("playback backpressure");
    note("Playback queue exceeded 8 seconds; response canceled.", true);
    return;
  }
  const source = audio.createBufferSource();
  source.buffer = chunk;
  source.connect(audio.destination);
  const start = Math.max(audio.currentTime + 0.012, nextPlay);
  nextPlay = start + chunk.duration;
  playbackTailUntil = nextPlay + 0.3;
  sources.push(source);
  timeline.push({ start, duration: chunk.duration, item: currentItem });
  syncCapturePlayback();
  source.onended = () => {
    sources = sources.filter((s) => s !== source);
    source.disconnect();
    if (!sources.length && !generationActive) state("Listening");
    if (!sources.length) {
      playbackTailUntil = Math.max(playbackTailUntil, audio.currentTime + 0.25);
      syncCapturePlayback();
      setTimeout(syncCapturePlayback, 260);
    }
  };
  source.start(start);
  state("Speaking", true);
}
async function connectSession() {
  if (ready) return;
  await initAudio();
  lastError = null;
  sessionMode = $("mode").value;
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${protocol}//${location.host}/ws?mode=${sessionMode}`);
  ws.binaryType = "arraybuffer";
  $("connect").disabled = true;
  $("mode").disabled = true;
  state("Connecting");
  await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      ws.close();
      reject(new Error("Session connection timed out"));
    }, 20000);
    ws.onerror = () => {
      clearTimeout(timeout);
      reject(new Error("WebSocket connection failed"));
    };
    ws.onclose = () => {
      clearTimeout(timeout);
      const wasReady = ready;
      cleanup();
      if (!wasReady)
        reject(new Error(lastError || "Session closed before it was ready"));
    };
    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.type === "ready") {
        clearTimeout(timeout);
        ready = true;
        epoch = 0;
        blocked.clear();
        metrics = [];
        stopRequests.clear();
        videoWS = new WebSocket(
          `${protocol}//${location.host}/ws/video/${data.session_id}`,
        );
        videoWS.onopen = () => {
          frameTimer = setInterval(captureFrame, 500);
          captureFrame();
        };
        videoWS.onerror = () =>
          note("Camera transport failed. Reconnect the session.", true);
        $("connection").textContent =
          `● ${sessionMode === "mock" ? "SIMULATION" : "LIVE"}`;
        $("connection").className = "pill online";
        $("disconnect").disabled = false;
        $("interrupt").disabled = false;
        $("provider-label").textContent =
          sessionMode === "mock"
            ? "Prerecorded speech"
            : "Realtime multimodal model";
        state("Listening");
        log(`Session ready · ${sessionMode} · separate audio/video lanes`);
        pingTimer = setInterval(
          () => send({ type: "ping", client_ms: performance.now() }),
          2500,
        );
        resolve();
      } else handleEvent(data);
    };
  });
}
function handleEvent(data) {
  if (data.type === "response_start") {
    flushPlayback();
    currentItem = null;
    epoch = data.epoch;
    blocked.delete(epoch);
    firstByte = false;
    endClientMs = data.end_client_ms;
    inputKind = data.input_kind;
    generationActive = true;
    // Old epochs are rejected by equality; retain only the current cancellation marker.
    blocked = new Set([...blocked].filter((e) => e >= epoch));
    activeMessage = message("assistant");
    state("Thinking");
    log(`Response ${epoch} started`);
  } else if (data.type === "audio") play(data);
  else if (
    data.type === "text" &&
    data.epoch === epoch &&
    !blocked.has(epoch)
  ) {
    activeMessage.querySelector("p").textContent += data.delta;
    $("transcript").scrollTop = $("transcript").scrollHeight;
  } else if (data.type === "user_text") message("user", data.text);
  else if (
    data.type === "interrupted" &&
    data.epoch === epoch &&
    !blocked.has(epoch)
  )
    interrupt(data.source);
  else if (data.type === "done" && data.epoch === epoch) {
    generationActive = false;
    if (!sources.length) state("Listening");
    log(`Response ${epoch} ${data.status}`);
  } else if (data.type === "speech") {
    state(data.active ? "Hearing you" : "Thinking", data.active);
    log(data.active ? "VAD → speech start" : "VAD → utterance end");
  } else if (data.type === "vision") {
    $("frame-count").textContent = `${data.seen} FRAMES`;
    $("filter-stat").textContent = `${data.filtered_pct}% filtered`;
    $("retention").innerHTML = `${data.selected}<small> / ${data.seen}</small>`;
    if (data.accepted) {
      $("vision-state").textContent = `${data.reason} · retained for reasoning`;
      log(
        `Vision → ${data.reason}, ${data.selected}/${data.seen} frames retained`,
      );
    }
    metric("visual_selection", data.selected, {
      seen: data.seen,
      filtered_pct: data.filtered_pct,
    });
  } else if (data.type === "pong") {
    $("rtt").innerHTML =
      `${(performance.now() - data.client_ms).toFixed(0)}<small> ms</small>`;
  } else if (data.type === "metric") {
    metric(data.name, data.value);
    log(`${data.name} = ${data.value} (${sessionMode})`);
  } else if (data.type === "cancel_ack" && stopRequests.has(data.request_id)) {
    metric(
      "cancel_ack_rtt_ms",
      performance.now() - stopRequests.get(data.request_id),
    );
    stopRequests.delete(data.request_id);
  } else if (data.type === "error") {
    note(data.message, true);
    log(`Error → ${data.message}`);
  }
}
function captureFrame() {
  if (videoWS?.readyState !== WebSocket.OPEN || videoWS.bufferedAmount > 150000)
    return;
  const canvas = document.createElement("canvas");
  canvas.width = 640;
  canvas.height = 480;
  const context = canvas.getContext("2d");
  if (micStream && $("camera").readyState >= 2)
    context.drawImage($("camera"), 0, 0, 640, 480);
  else context.drawImage(scene, 0, 0);
  canvas.toBlob(
    (blob) => {
      if (blob && videoWS?.readyState === WebSocket.OPEN) videoWS.send(blob);
    },
    "image/jpeg",
    0.65,
  );
}
function sendPCM(pcm, end = performance.now()) {
  if (ws?.readyState !== WebSocket.OPEN) return;
  if (ws.bufferedAmount > 48000) {
    note(
      "Audio upload is congested. Session stopped to avoid stale speech.",
      true,
    );
    disconnect();
    return;
  }
  const packet = new ArrayBuffer(968);
  new DataView(packet).setFloat64(0, end, true);
  new Uint8Array(packet, 8).set(new Uint8Array(pcm));
  ws.send(packet);
}
async function enableDevices() {
  if (!ready) await connectSession();
  if (micStream) return;
  micStream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: 1,
    },
    video: {
      width: { ideal: 640 },
      height: { ideal: 480 },
      frameRate: { ideal: 15 },
    },
  });
  $("camera").srcObject = micStream;
  $("camera").hidden = false;
  scene.hidden = true;
  $("source-label").textContent = "CAMERA + MICROPHONE";
  await audio.audioWorklet.addModule("/static/capture-worklet.js");
  micSource = audio.createMediaStreamSource(micStream);
  capture = new AudioWorkletNode(audio, "capture");
  muteNode = audio.createGain();
  muteNode.gain.value = 0;
  micSource.connect(capture);
  capture.connect(muteNode);
  muteNode.connect(audio.destination);
  capture.port.onmessage = ({ data }) => {
    if (inputPump) return;
    const endTime =
      performance.now() - Math.max(0, audio.currentTime - data.endTime) * 1000;
    const playing = isPlaybackActive();
    syncCapturePlayback();
    if (echoGuard && playing) {
      micPreroll.length = 0;
      sendPCM(SILENCE_PCM, endTime);
      return;
    }
    if (data.started && (generationActive || sources.length)) {
      interrupt("local voice onset");
      for (const frame of micPreroll) sendPCM(frame.pcm, frame.endTime);
      micPreroll.length = 0;
      sendPCM(data.pcm, endTime);
      return;
    }
    if (playing && !data.speaking) {
      micPreroll.push({ pcm: data.pcm, endTime });
      if (micPreroll.length > 8) micPreroll.shift();
      sendPCM(SILENCE_PCM, endTime);
      return;
    }
    micPreroll.length = 0;
    sendPCM(data.pcm, endTime);
  };
  note(
    "Camera and microphone enabled. Use headphones for reliable barge-in. Live camera and voice are sent to the configured provider only in Live mode.",
  );
  $("devices").disabled = true;
  log("Media devices enabled · echo cancellation requested");
}
function cleanup() {
  ready = false;
  generationActive = false;
  demoRunning = false;
  playbackTailUntil = 0;
  lastSpeakerRms = 0;
  micPreroll.length = 0;
  clearInterval(frameTimer);
  clearInterval(pingTimer);
  flushPlayback();
  videoWS?.close();
  micStream?.getTracks().forEach((track) => track.stop());
  micStream = null;
  capture?.disconnect();
  micSource?.disconnect();
  muteNode?.disconnect();
  capture = null;
  $("camera").srcObject = null;
  $("camera").hidden = true;
  scene.hidden = false;
  $("source-label").textContent = "SYNTHETIC SCENE";
  $("connect").disabled = false;
  $("mode").disabled = false;
  $("disconnect").disabled = true;
  $("interrupt").disabled = true;
  $("devices").disabled = false;
  $("connection").textContent = "● OFFLINE";
  $("connection").className = "pill";
  state("Disconnected");
}
function disconnect() {
  ws?.close();
  cleanup();
}
async function sendFixture(name = "question") {
  const response = await fetch(`/samples/${name}.wav`);
  const decoded = await audio.decodeAudioData(await response.arrayBuffer());
  const samples = decoded.getChannelData(0);
  inputPump = true;
  // Real audio fixture traverses the exact microphone binary protocol and server VAD.
  const frames = Math.ceil(samples.length / 480) + 25;
  const start = performance.now();
  try {
    for (let n = 0; n < frames && ready; n++) {
      const pcm = new Int16Array(480);
      for (let i = 0; i < 480; i++)
        pcm[i] = Math.max(-1, Math.min(1, samples[n * 480 + i] || 0)) * 32767;
      sendPCM(pcm.buffer);
      await sleep(Math.max(0, start + (n + 1) * 20 - performance.now()));
    }
  } finally {
    inputPump = false;
  }
}
async function guidedDemo() {
  if (demoRunning) return;
  if ($("mode").value !== "mock")
    throw new Error("Choose Offline simulation to run the guided demo.");
  if (!ready) await connectSession();
  demoRunning = true;
  $("demo").disabled = true;
  note(
    "Guided simulation: real speech fixtures drive VAD; prerecorded responses exercise streaming. This does not benchmark live AI.",
  );
  try {
    setColor("red");
    await sleep(700);
    if (!ready) return;
    message(
      "user",
      "[Speech fixture] What color is the object in front of me?",
    );
    await sendFixture();
    await sleep(1400);
    if (!ready) return;
    interrupt("guided interruption");
    setColor("blue");
    await sleep(1000);
    if (!ready) return;
    message(
      "user",
      "[Speech fixture] What color is the object in front of me?",
    );
    await sendFixture();
    await sleep(1000);
    log("Guided simulation complete · use Interrupt to stop playback");
  } finally {
    demoRunning = false;
    $("demo").disabled = false;
  }
}
function exportMetrics() {
  const blob = new Blob(
    [
      JSON.stringify(
        {
          schema: 1,
          mode: sessionMode,
          created: new Date().toISOString(),
          note: "Detected-end TTFAB is a VAD estimate. Local stop is software dispatch, not an acoustic loopback measurement.",
          metrics,
        },
        null,
        2,
      ),
    ],
    { type: "application/json" },
  );
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `pulse-${sessionMode}-metrics.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
const safe = (fn) => () =>
  Promise.resolve()
    .then(fn)
    .catch((error) => note(error.message, true));
$("connect").onclick = safe(connectSession);
$("devices").onclick = safe(enableDevices);
$("demo").onclick = safe(guidedDemo);
$("disconnect").onclick = disconnect;
$("interrupt").onclick = () => interrupt();
$("echo-guard").onclick = () => {
  echoGuard = !echoGuard;
  $("echo-guard").textContent = echoGuard ? "Echo guard: ON" : "Hands-free barge-in";
  $("echo-guard").setAttribute("aria-pressed", String(echoGuard));
  $("echo-guard").classList.toggle("toggle-on", echoGuard);
  log(
    echoGuard
      ? "Echo guard ON · mic muted during speaker playback (use Interrupt button or Space)"
      : "Hands-free barge-in ON · voice interrupts playback (headphones recommended)",
  );
};
window.addEventListener("keydown", (event) => {
  if (
    event.code === "Space" &&
    !event.repeat &&
    ready &&
    (generationActive || sources.length) &&
    !["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(
      document.activeElement?.tagName,
    )
  ) {
    event.preventDefault();
    interrupt("keyboard");
  }
});
$("export").onclick = exportMetrics;
$("prompt-form").onsubmit = (event) => {
  event.preventDefault();
  const text = $("prompt").value.trim();
  if (!text || !ready) return;
  if (generationActive || sources.length) interrupt("new text turn");
  message("user", text);
  send({ type: "text", text });
  $("prompt").value = "";
};
window.addEventListener("pagehide", disconnect);
// Read-only observability plus deterministic inputs for the included browser harness.
window.pulse = {
  get metrics() {
    return metrics;
  },
  get ready() {
    return ready;
  },
  get playing() {
    return sources.length;
  },
  get lastError() {
    return lastError;
  },
  setColor,
  sendFixture,
  interrupt,
};
fetch("/health")
  .then((r) => r.json())
  .then((data) => {
    if (!data.live_available)
      log("Live mode requires GEMINI_API_KEY or OPENAI_API_KEY; offline simulation is ready.");
  });
