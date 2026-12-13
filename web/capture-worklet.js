// Capture runs on the audio rendering thread; the UI never chunks microphone PCM.
class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.samples = new Int16Array(480);
    this.count = 0;
    this.phase = 0;
    this.sum = 0;
    this.noise = 0.003;
    this.onset = 0;
    this.quiet = 0;
    this.speaking = false;
    this.playing = false;
    this.speakerRms = 0;
    this.port.onmessage = ({ data }) => {
      if (typeof data?.playing === "boolean") this.playing = data.playing;
      if (typeof data?.speakerRms === "number") this.speakerRms = data.speakerRms;
    };
  }
  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    // Phase-accumulator resampling; AudioContext requests 24 kHz, this also handles 48 kHz devices.
    for (let i = 0; i < input.length; i++) {
      this.phase += 24000;
      if (this.phase < sampleRate) continue;
      this.phase -= sampleRate;
      const value = Math.max(-1, Math.min(1, input[i]));
      this.samples[this.count++] = value * 32767;
      this.sum += value * value;
      if (this.count === 480) {
        const rms = Math.sqrt(this.sum / 480);
        const idleThreshold = Math.max(0.018, this.noise * 3.5);
        const bargeThreshold = Math.min(
          0.09,
          Math.max(0.045, this.noise * 5.0, this.speakerRms * 0.32),
        );
        const threshold =
          this.playing && !this.speaking ? bargeThreshold : idleThreshold;
        const requiredOnset = this.playing && !this.speaking ? 4 : 3;
        const voiced = rms > threshold;
        if (!voiced && !this.speaking && !this.playing)
          this.noise = this.noise * 0.98 + rms * 0.02;
        this.onset = voiced ? this.onset + 1 : 0;
        this.quiet = voiced ? 0 : this.quiet + 1;
        let started = false;
        if (this.onset >= requiredOnset && !this.speaking) {
          started = true;
          this.speaking = true;
        }
        if (this.quiet >= 10) this.speaking = false;
        this.port.postMessage(
          {
            pcm: this.samples.buffer,
            rms,
            started,
            speaking: this.speaking,
            endTime: currentTime + i / sampleRate,
          },
          [this.samples.buffer],
        );
        this.samples = new Int16Array(480);
        this.count = 0;
        this.sum = 0;
      }
    }
    return true;
  }
}
registerProcessor("capture", CaptureProcessor);
