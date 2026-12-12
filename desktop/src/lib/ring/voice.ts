/**
 * The ring's signal: turns the assistant's raw presence (a state, a mood,
 * maybe a waveform) into smooth numbers the ring animates on, every frame.
 *
 *   - an adaptive voice ENVELOPE: loudness normalized against its own
 *     slowly-decaying peak, eased with a fast attack (50ms) and slow
 *     release (350ms) so motion follows the voice without flicker;
 *   - a waveform ring that blends each new frame into the last;
 *   - per-state WEIGHTS that fade in/out (~0.3s), so switching state
 *     cross-fades the animations instead of popping.
 *
 * In the web app nobody speaks: the chat sets "thinking" while it waits for
 * the answer and "speaking" while the answer streams in, with a waveform
 * made from the text arriving (see components/ring.tsx). The drawing is the
 * stage's (lib/stage/ring.ts).
 */

export type PresenceState = "idle" | "listening" | "thinking" | "speaking";

export interface Presence {
  state: PresenceState;
  mood: string; // green | amber | red
  wave: number[] | null;
}

export const STATES: PresenceState[] = ["idle", "listening", "thinking", "speaking"];
export const N_SAMPLES = 64;

export class VoiceSignal {
  raw: Presence = { state: "idle", mood: "green", wave: null };

  state: PresenceState = "idle";
  level = 0; // 0..1 raw loudness of the latest waveform
  env = 0; // 0..1 smoothed, normalized envelope: drive motion with this
  samples = new Float32Array(N_SAMPLES); // 0..1, smoothed waveform ring
  weight: Record<PresenceState, number> = { idle: 1, listening: 0, thinking: 0, speaking: 0 };
  mic = { level: 0 }; // the listening animation's input (no microphone on the web)

  private peak = 0.05;
  private samplePeak = 0.05;

  set(p: Presence): void {
    this.raw = p;
  }

  /** Advance one frame. dt in seconds. */
  tick(dt: number): void {
    this.state = this.raw.state || "idle";

    for (const s of STATES) {
      const target = s === this.state ? 1 : 0;
      this.weight[s] += (target - this.weight[s]) * Math.min(1, dt / 0.3);
    }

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

    if (wave?.length) {
      this.samplePeak = Math.max(max, 0.02, this.samplePeak * Math.pow(0.3, dt));
      for (let i = 0; i < N_SAMPLES; i++) {
        const v = Math.abs(wave[Math.round((i * (wave.length - 1)) / (N_SAMPLES - 1))]) / this.samplePeak;
        this.samples[i] += (Math.min(1, v) - this.samples[i]) * Math.min(1, dt * 30);
      }
    } else {
      for (let i = 0; i < N_SAMPLES; i++) this.samples[i] *= Math.max(0, 1 - dt * 6);
    }
  }
}
