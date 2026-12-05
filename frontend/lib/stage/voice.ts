/**
 * The voice signal: turns the assistant's raw presence (state + waveform,
 * polled from the backend ~8x/s) into smooth numbers the ring animates on,
 * every frame. Plus the two things the browser itself contributes: the
 * microphone level while it listens, and the "thinking" sound.
 *
 * Ideas reimplemented from ai-visualizer's core:
 *   - an adaptive voice ENVELOPE: loudness normalized against its own
 *     slowly-decaying peak (a quiet voice still fills the ring), then eased
 *     with a fast attack (50ms) and slow release (350ms) so motion follows
 *     syllables without flicker;
 *   - a waveform ring that blends each new frame into the last, so it
 *     flows instead of jumping;
 *   - per-state WEIGHTS that fade in/out (~0.3s), so switching state
 *     cross-fades the animations instead of popping;
 *   - a DEMO script (?demo=1) that performs every state with a synthetic
 *     voice, so the ring can be seen and tuned without a voice line.
 */

import type { Presence, PresenceState } from "./api";

export const STATES: PresenceState[] = ["idle", "listening", "thinking", "speaking"];
export const N_SAMPLES = 64;

// ?demo=1 runs this loop; ?demo=1&state=speaking pins one state
const DEMO_SCRIPT: [PresenceState, number][] = [
  ["idle", 6000],
  ["listening", 3500],
  ["thinking", 4200],
  ["speaking", 8500],
];

export class VoiceSignal {
  raw: Presence = { state: "idle", mood: "green", wave: null };
  live: Presence | null = null; // a voice conversation in this page overrides the backend

  state: PresenceState = "idle";
  level = 0; // 0..1 raw loudness of the latest waveform
  env = 0; // 0..1 smoothed, normalized speech envelope: drive motion with this
  samples = new Float32Array(N_SAMPLES); // 0..1, smoothed waveform ring
  weight: Record<PresenceState, number> = { idle: 1, listening: 0, thinking: 0, speaking: 0 };
  mic = new MicMeter();
  sound = new ThinkingSound();

  readonly demo: boolean;
  private readonly pin: PresenceState | null;
  private demoT = 0;
  private clock = 0;
  private peak = 0.05;
  private samplePeak = 0.05;

  constructor() {
    const q = new URLSearchParams(window.location.search);
    this.demo = q.get("demo") === "1";
    const pin = q.get("state") as PresenceState | null;
    this.pin = pin && STATES.includes(pin) ? pin : null;
  }

  /** New presence from the backend (ignored in demo mode and during a conversation). */
  set(p: Presence): void {
    if (!this.demo && !this.live) this.raw = p;
  }

  /** The conversation in this page (live.ts) drives the ring; null when it ends. */
  setLive(p: Presence | null): void {
    this.live = p;
    if (p) this.raw = p;
    else this.raw = { state: "idle", mood: "green", wave: null };
  }

  /** Advance one frame. dt in seconds. */
  tick(dt: number): void {
    this.clock += dt;
    if (this.demo) this.demoStep(dt);
    this.state = this.raw.state || "idle";

    // per-state weights ease toward 1 for the current state, 0 for the rest
    for (const s of STATES) {
      const target = s === this.state ? 1 : 0;
      this.weight[s] += (target - this.weight[s]) * Math.min(1, dt / 0.3);
    }

    // loudness, then the adaptive envelope
    const wave = this.state === "speaking" ? this.raw.wave : null;
    let mean = 0;
    let max = 0;
    if (wave?.length) {
      for (const v of wave) {
        mean += Math.abs(v);
        max = Math.max(max, Math.abs(v));
      }
      mean /= wave.length;
    }
    this.level = Math.min(1, mean * 6);
    this.peak = Math.max(this.level, 0.05, this.peak - 0.5 * this.peak * dt);
    const target = Math.min(1, this.level / this.peak);
    const tau = target > this.env ? 0.05 : 0.35;
    this.env += (target - this.env) * Math.min(1, dt / tau);

    // the waveform ring: normalize against its own peak, blend in
    if (wave?.length) {
      this.samplePeak = Math.max(max, 0.02, this.samplePeak * Math.pow(0.3, dt));
      for (let i = 0; i < N_SAMPLES; i++) {
        const v = Math.abs(wave[Math.round((i * (wave.length - 1)) / (N_SAMPLES - 1))]) / this.samplePeak;
        this.samples[i] += (Math.min(1, v) - this.samples[i]) * Math.min(1, dt * 30);
      }
    } else {
      for (let i = 0; i < N_SAMPLES; i++) this.samples[i] *= Math.max(0, 1 - dt * 6);
    }

    if (this.state === "listening") void this.mic.start();
    this.mic.tick(dt, this.demo && this.state === "listening" ? this.clock : null);
    this.sound.update(this.state === "thinking");
  }

  /** Scripted voice turn with a synthetic waveform: no voice line needed. */
  private demoStep(dt: number): void {
    let state: PresenceState = this.pin ?? "idle";
    if (!this.pin) {
      const total = DEMO_SCRIPT.reduce((a, [, ms]) => a + ms, 0);
      this.demoT = (this.demoT + dt * 1000) % total;
      let t = this.demoT;
      for (const [name, ms] of DEMO_SCRIPT) {
        if (t < ms) {
          state = name;
          break;
        }
        t -= ms;
      }
    }
    const tt = this.clock;
    let wave: number[] | null = null;
    if (state === "speaking") {
      // syllable-like cadence with a drifting spectrum
      const cadence = Math.max(0, Math.sin(tt * 2.1) * 0.6 + Math.sin(tt * 0.9) * 0.5);
      wave = Array.from({ length: N_SAMPLES }, (_, i) => {
        const colour = 0.3 + 0.7 * Math.abs(Math.sin(i * 0.23 + tt * 1.7)) * Math.abs(Math.sin(tt * 2.9 + i * 0.05));
        const v = Math.sin(i * 0.55 + tt * 9) * 0.6 + Math.sin(i * 1.7 - tt * 13) * 0.4;
        return Math.abs(v) * 0.3 * (0.15 + 0.85 * cadence) * colour;
      });
    }
    this.raw = { state, mood: "green", wave };
  }
}

/**
 * The microphone's loudness, for the listening animation only (nothing is
 * recorded or sent anywhere). Started the first time the assistant
 * listens; if the permission is denied the meter simply stays at zero.
 */
export class MicMeter {
  level = 0; // 0..1, normalized against its own decaying peak
  private analyser: AnalyserNode | null = null;
  private buf: Float32Array<ArrayBuffer> | null = null;
  private peak = 0.02;
  private starting = false;

  async start(): Promise<void> {
    if (this.starting) return;
    this.starting = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = new AudioContext();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      ctx.createMediaStreamSource(stream).connect(analyser); // never to the speakers
      this.analyser = analyser;
      this.buf = new Float32Array(analyser.fftSize);
    } catch {
      // no permission / no mic: the meter stays flat, everything else works
    }
  }

  /** `fake` = a clock to synthesize a voice (demo mode without a mic). */
  tick(dt: number, fake: number | null): void {
    let target = 0;
    if (this.analyser && this.buf) {
      this.analyser.getFloatTimeDomainData(this.buf);
      let sum = 0;
      for (const v of this.buf) sum += v * v;
      const rms = Math.sqrt(sum / this.buf.length);
      this.peak = Math.max(rms, 0.02, this.peak * Math.pow(0.6, dt));
      target = Math.min(1, rms / this.peak);
    }
    if (fake !== null && target < 0.05) {
      target = 0.25 + 0.55 * Math.abs(Math.sin(fake * 2.7)) * Math.abs(Math.sin(fake * 0.61));
    }
    this.level += (target - this.level) * Math.min(1, dt / (target > this.level ? 0.05 : 0.25));
  }
}

/**
 * The "thinking" sound, synthesized (no audio file): a low, breathing
 * two-tone hum with soft data blips scattered over it. Fades in when the
 * assistant starts thinking and out when it stops. Key S toggles it
 * (remembered). Browsers only allow audio after a click or key press on
 * the page -- or with the flag scripts/stage-window.sh passes.
 */
export class ThinkingSound {
  enabled: boolean;
  private ctx: AudioContext | null = null;
  private out: GainNode | null = null;
  private blipTimer = 0;
  private playing = false;

  constructor() {
    this.enabled = localStorage.getItem("stage-thinking-sound") !== "0";
  }

  toggle(): boolean {
    this.enabled = !this.enabled;
    localStorage.setItem("stage-thinking-sound", this.enabled ? "1" : "0");
    if (!this.enabled) this.update(false);
    return this.enabled;
  }

  update(thinking: boolean): void {
    const want = thinking && this.enabled;
    if (want === this.playing) return;
    this.playing = want;
    if (want) this.begin();
    else this.end();
  }

  private begin(): void {
    if (!this.ctx) this.build();
    const ctx = this.ctx!;
    void ctx.resume();
    this.out!.gain.cancelScheduledValues(ctx.currentTime);
    this.out!.gain.setTargetAtTime(0.11, ctx.currentTime, 0.25);
    this.blipTimer = window.setInterval(() => this.blip(), 180);
  }

  private end(): void {
    window.clearInterval(this.blipTimer);
    if (!this.ctx || !this.out) return;
    this.out.gain.cancelScheduledValues(this.ctx.currentTime);
    this.out.gain.setTargetAtTime(0, this.ctx.currentTime, 0.15);
  }

  /** The hum: two detuned low sines through a slow tremolo, always running, gated by `out`. */
  private build(): void {
    const ctx = new AudioContext();
    const out = ctx.createGain();
    out.gain.value = 0;
    out.connect(ctx.destination);
    const tremolo = ctx.createGain();
    tremolo.gain.value = 0.5;
    tremolo.connect(out);
    const lfo = ctx.createOscillator();
    const depth = ctx.createGain();
    lfo.frequency.value = 1.6; // the breathing
    depth.gain.value = 0.35;
    lfo.connect(depth).connect(tremolo.gain);
    lfo.start();
    for (const [freq, vol] of [
      [98, 0.5],
      [147.5, 0.3],
    ]) {
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.frequency.value = freq;
      g.gain.value = vol;
      osc.connect(g).connect(tremolo);
      osc.start();
    }
    this.ctx = ctx;
    this.out = out;
  }

  /** A short, soft high "data" blip at a random pitch, sometimes skipped. */
  private blip(): void {
    const ctx = this.ctx;
    if (!ctx || !this.out || Math.random() < 0.45) return;
    const t = ctx.currentTime;
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(880 + Math.floor(Math.random() * 6) * 220, t);
    g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(0.18, t + 0.008);
    g.gain.exponentialRampToValueAtTime(0.001, t + 0.09);
    osc.connect(g).connect(this.out);
    osc.start(t);
    osc.stop(t + 0.1);
  }
}
