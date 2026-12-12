/**
 * The ring: the assistant's face, drawn on a canvas every frame.
 *
 * The symbol itself (band, ticks, glass core, dotted name) never changes;
 * each state adds its own layer around it, cross-faded by the signal's
 * weights so a state change blends instead of popping:
 *
 *   idle       slow breath, sonar ripples, a satellite orbiting the rim
 *   listening  your microphone: a meter ring + pulses drawn inward
 *   thinking   radar comet, counter-rotating data rings, orbiting sparks
 *   speaking   a crown of bars playing the live voice; the band burns white
 *
 * A non-green mood tints the whole ring.
 */

import type { PresenceState } from "./api";
import { N_SAMPLES } from "./voice";

/**
 * What the ring draws from: the stage's VoiceSignal (voice.ts), or the normal
 * view's lighter one (lib/ring/voice.ts: no microphone, no sound).
 */
export interface RingSignal {
  state: PresenceState;
  weight: Record<PresenceState, number>;
  raw: { mood: string };
  env: number;
  samples: Float32Array;
  mic: { level: number };
}

// The canvas is wider than the ring (radius ~191) to leave room for the
// state layers around it.
export const RING_SIZE = 520; // CSS px; the canvas is square
const OUTER = RING_SIZE / 2 - 4;

export interface RingCanvas {
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
  res: number; // backing pixels per CSS px
  tapT: number; // last tap (seconds), for the tap pulse
}

const COLORS: Record<string, [number, number, number]> = {
  idle: [140, 235, 240],
  listening: [120, 205, 250],
  thinking: [170, 245, 250],
  speaking: [140, 235, 240],
};

const MOOD_TINT: Record<string, [number, number, number] | undefined> = {
  red: [255, 82, 82],
  amber: [255, 179, 71],
};

const STATUS_LABEL: Record<string, string> = {
  idle: "ACTIVE",
  listening: "LISTENING",
  thinking: "THINKING",
  speaking: "SPEAKING",
};

type Rgb = [number, number, number];
const rgba = (c: Rgb, a: number) => `rgba(${c[0]},${c[1]},${c[2]},${Math.max(0, Math.min(1, a))})`;

export function createRingCanvas(canvas: HTMLCanvasElement): RingCanvas {
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("2D canvas not available");
  const res = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = canvas.height = RING_SIZE * res;
  return { canvas, ctx, res, tapT: 0 };
}

/** Re-rasterise at the displayed size so a stretched ring stays sharp. */
function ensureResolution(rc: RingCanvas, scale: number, held: boolean): void {
  if (held) return; // never mid-gesture: reallocation would hitch
  const want = Math.round(
    Math.min(2048, Math.max(RING_SIZE, RING_SIZE * (window.devicePixelRatio || 1) * scale)),
  );
  if (Math.abs(want - rc.canvas.width) / (rc.canvas.width || 1) < 0.25) return;
  rc.canvas.width = rc.canvas.height = want;
  rc.res = want / RING_SIZE;
}

/** Colour of one state, tinted by the mood. */
function stateColor(state: string, mood: string): Rgb {
  const base = COLORS[state] ?? COLORS.idle;
  const tint = MOOD_TINT[mood];
  return (tint ? base.map((v, i) => Math.round(v * 0.35 + tint[i] * 0.65)) : base) as Rgb;
}

export function drawRing(rc: RingCanvas, voice: RingSignal, name: string, scale: number, held: boolean): void {
  const state = voice.state;
  const w = voice.weight;
  const mood = voice.raw.mood;
  const t = performance.now() / 1000;
  const c = stateColor(state, mood);
  const wp = w.speaking * voice.env; // how white-hot the band burns
  const white: Rgb = [235, 250, 252];
  const bc = c.map((v, i) => Math.round(v + (white[i] - v) * wp)) as Rgb;
  const col = (a: number) => rgba(c, a);
  const band = (a: number) => rgba(bc, a);
  const hot = (a: number) => `rgba(228,250,252,${a})`;

  ensureResolution(rc, scale, held);
  const x = rc.ctx;
  const tap = Math.exp(-Math.max(0, t - rc.tapT) * 4);
  const breath = 0.9 + 0.1 * Math.sin(t * 1.4);
  const mic = w.listening * voice.mic.level;
  const glow = (10 + wp * 34 + mic * 14 + tap * 14) * breath;
  const arc = (r: number, a0 = 0, a1 = Math.PI * 2) => {
    x.beginPath();
    x.arc(0, 0, r, a0, a1);
    x.stroke();
  };

  x.setTransform(rc.res, 0, 0, rc.res, 0, 0);
  x.clearRect(0, 0, RING_SIZE, RING_SIZE);
  x.save();
  x.translate(RING_SIZE / 2, RING_SIZE / 2);
  x.lineCap = "round";

  // ---- state layers BEHIND the symbol
  if (w.idle > 0.01) drawIdle(x, t, w.idle, stateColor("idle", mood));
  if (w.listening > 0.01) drawListening(x, t, w.listening, voice.mic.level, stateColor("listening", mood));
  if (w.thinking > 0.01) drawThinking(x, t, w.thinking, stateColor("thinking", mood));
  if (w.speaking > 0.01) drawSpeaking(x, w.speaking, voice, stateColor("speaking", mood));

  // ---- the symbol: band, hot rim, inner thin ring
  x.shadowColor = band(0.95);
  x.shadowBlur = glow + 8;
  x.strokeStyle = band(0.92);
  x.lineWidth = 20 + wp * 3;
  arc(178);
  x.shadowBlur = 6 + wp * 14;
  x.strokeStyle = hot(0.85);
  x.lineWidth = 2.5;
  arc(191);
  x.shadowBlur = 6;
  x.strokeStyle = col(0.5);
  x.lineWidth = 1.5;
  arc(165);

  // tick ring
  x.shadowBlur = 0;
  x.lineCap = "butt";
  for (let i = 0; i < 48; i++) {
    const a = (i / 48) * Math.PI * 2;
    const big = i % 4 === 0;
    x.strokeStyle = col(big ? 0.6 : 0.3);
    x.lineWidth = big ? 2 : 1.2;
    x.beginPath();
    x.moveTo(Math.cos(a) * (big ? 148 : 152), Math.sin(a) * (big ? 148 : 152));
    x.lineTo(Math.cos(a) * 158, Math.sin(a) * 158);
    x.stroke();
  }

  // inside the band: listening pulses drawn inward, the thinking radar
  if (w.listening > 0.01) {
    const speed = 0.7 + voice.mic.level * 1.2;
    for (let k = 0; k < 3; k++) {
      const p = (t * speed + k / 3) % 1;
      x.globalAlpha = (1 - p) * p * 1.8 * w.listening;
      x.strokeStyle = col(0.9);
      x.lineWidth = 2 + voice.mic.level * 2;
      arc(158 - p * 60);
    }
    x.globalAlpha = 1;
  }
  if (w.thinking > 0.01) {
    const a0 = t * 2.8;
    x.shadowColor = col(0.9);
    for (let i = 0; i < 7; i++) {
      x.globalAlpha = 0.55 * (1 - i / 7) * w.thinking;
      x.strokeStyle = col(0.95);
      x.lineWidth = 10;
      x.shadowBlur = 12;
      arc(148, a0 - (i + 1) * 0.11, a0 - i * 0.11);
    }
    x.globalAlpha = 1;
    x.shadowBlur = 0;
  }

  // the clear glass core (breathes with the voice)
  x.shadowColor = band(0.95);
  x.shadowBlur = glow;
  x.strokeStyle = col(0.9);
  x.lineWidth = 2.5 + wp * 2.5;
  arc(128 + wp * 3);
  x.shadowBlur = 0;
  x.strokeStyle = col(0.3);
  x.lineWidth = 1;
  arc(119);

  // name + status, with a dark halo to stay readable over video
  const label = (name || "ASSISTANT").toUpperCase();
  const fontPx = label.length <= 6 ? 27 : label.length <= 9 ? 20 : 14;
  x.shadowColor = "rgba(2,10,10,0.9)";
  x.shadowBlur = 7;
  x.fillStyle = `rgba(235,250,250,${0.94 + wp * 0.06})`;
  x.font = `700 ${fontPx}px 'SF Mono', Menlo, monospace`;
  x.textAlign = "center";
  x.textBaseline = "middle";
  x.fillText(label.split("").join(".") + ".", 0, -12);
  x.globalAlpha = 0.85;
  x.fillStyle = col(0.98);
  x.font = "600 14px 'SF Mono', Menlo, monospace";
  x.fillText((STATUS_LABEL[state] ?? "ACTIVE").split("").join(" "), 0, 28);
  x.restore();
}

// ---------------------------------------------------------------- state layers

/** Idle: a sonar ripple every few seconds, and a satellite circling the rim. */
function drawIdle(x: CanvasRenderingContext2D, t: number, w: number, c: Rgb): void {
  for (let k = 0; k < 2; k++) {
    const p = ((t / 3.6 + k / 2) % 1 + 1) % 1;
    x.strokeStyle = rgba(c, 0.32 * (1 - p) * w);
    x.lineWidth = 1.5;
    x.beginPath();
    x.arc(0, 0, 196 + p * (OUTER - 196), 0, Math.PI * 2);
    x.stroke();
  }
  // the satellite and its fading trail
  const a = t * 0.45;
  for (let i = 0; i < 18; i++) {
    const ai = a - i * 0.035;
    x.fillStyle = rgba(c, (0.8 - i * 0.045) * w);
    x.beginPath();
    x.arc(Math.cos(ai) * 206, Math.sin(ai) * 206, i ? 1.6 : 3, 0, Math.PI * 2);
    x.fill();
  }
}

/** Listening: a 64-segment meter ring driven by your microphone, symmetric left/right. */
function drawListening(x: CanvasRenderingContext2D, t: number, w: number, level: number, c: Rgb): void {
  const n = 64;
  x.lineWidth = 3.5;
  x.shadowColor = rgba(c, 0.9);
  x.shadowBlur = 8;
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2 - Math.PI / 2;
    // a living profile: each segment its own wobble, scaled by the voice
    const k = Math.min(i, n - i) / (n / 2); // 0 at the top, 1 at the bottom
    const shape = 0.55 + 0.45 * Math.sin(k * 7 + t * 5) * Math.sin(k * 3.1 - t * 2.3);
    const len = 4 + level * 34 * shape;
    x.strokeStyle = rgba(c, (0.25 + level * 0.7) * w);
    x.beginPath();
    x.moveTo(Math.cos(a) * 200, Math.sin(a) * 200);
    x.lineTo(Math.cos(a) * (200 + len), Math.sin(a) * (200 + len));
    x.stroke();
  }
  x.shadowBlur = 0;
}

/** Thinking: two dashed data rings turning against each other, and sparks in orbit. */
function drawThinking(x: CanvasRenderingContext2D, t: number, w: number, c: Rgb): void {
  x.save();
  x.lineWidth = 2;
  x.strokeStyle = rgba(c, 0.55 * w);
  x.setLineDash([14, 10]);
  x.rotate(t * 0.8);
  x.beginPath();
  x.arc(0, 0, 204, 0, Math.PI * 2);
  x.stroke();
  x.rotate(-t * 2);
  x.setLineDash([3, 9]);
  x.lineWidth = 3;
  x.strokeStyle = rgba(c, 0.4 * w);
  x.beginPath();
  x.arc(0, 0, 216, 0, Math.PI * 2);
  x.stroke();
  x.restore();

  // HUD brackets that sweep around, one quarter apart
  x.lineWidth = 2.5;
  x.strokeStyle = rgba(c, 0.7 * w);
  for (let q = 0; q < 4; q++) {
    const a0 = -t * 1.3 + (q * Math.PI) / 2;
    x.beginPath();
    x.arc(0, 0, 230, a0, a0 + 0.32);
    x.stroke();
  }

  // sparks: each on its own orbit and speed
  x.shadowColor = rgba(c, 1);
  x.shadowBlur = 10;
  for (let i = 0; i < 5; i++) {
    const r = 200 + i * 9;
    const a = t * (1.6 + i * 0.37) * (i % 2 ? -1 : 1) + i * 1.3;
    x.fillStyle = rgba(c, (0.6 + 0.4 * Math.sin(t * 6 + i)) * w);
    x.beginPath();
    x.arc(Math.cos(a) * r, Math.sin(a) * r, 2.4, 0, Math.PI * 2);
    x.fill();
  }
  x.shadowBlur = 0;
}

/** Speaking: a crown of bars around the band, the live waveform mirrored left/right. */
function drawSpeaking(x: CanvasRenderingContext2D, w: number, voice: RingSignal, c: Rgb): void {
  const bars = N_SAMPLES * 2;
  const env = voice.env;
  // a halo that swells with the voice
  x.strokeStyle = rgba(c, 0.25 * env * w);
  x.lineWidth = 8;
  x.shadowColor = rgba(c, 1);
  x.shadowBlur = 24 * env;
  x.beginPath();
  x.arc(0, 0, 198 + env * 8, 0, Math.PI * 2);
  x.stroke();

  x.lineWidth = 3;
  x.shadowBlur = 10;
  for (let i = 0; i < bars; i++) {
    // sample index mirrored: the crown is symmetric around the vertical axis
    const k = i < N_SAMPLES ? i : bars - 1 - i;
    const v = voice.samples[k] * (0.35 + 0.65 * env);
    const a = (i / bars) * Math.PI * 2 - Math.PI / 2;
    const len = 3 + v * (OUTER - 206);
    x.strokeStyle = `rgba(${Math.round(c[0] + (235 - c[0]) * v)},${Math.round(c[1] + (250 - c[1]) * v)},${Math.round(c[2] + (252 - c[2]) * v)},${(0.35 + 0.65 * v) * w})`;
    x.beginPath();
    x.moveTo(Math.cos(a) * 202, Math.sin(a) * 202);
    x.lineTo(Math.cos(a) * (202 + len), Math.sin(a) * (202 + len));
    x.stroke();
  }
  x.shadowBlur = 0;
}
