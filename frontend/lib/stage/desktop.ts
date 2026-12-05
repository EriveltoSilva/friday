/**
 * Desktop mode: one hand becomes the computer's real mouse and keyboard.
 *
 *   the palm moves the pointer (the palm, not the fingertips: it stays put
 *     while the fingers pinch, so clicking doesn't nudge the pointer)
 *   thumb + index pinch   = left button (hold = drag, two taps = double click)
 *   thumb + middle pinch  = right click
 *   fist, moved up/down   = scroll (like grabbing the page)
 *   fist, flicked sideways = back / forward (Alt+← / Alt+→)
 *   V sign held           = Windows on-screen keyboard (Win+Ctrl+O)
 *
 * Events go to the backend (POST /desktop), which presses the real buttons.
 */

import { type DesktopEvent, sendDesktop } from "./api";
import type { HandReading, Landmark } from "./hands";

// the part of the camera frame the palm sweeps to cover the whole screen
// (reaching the frame's edges is tiring and tracking is worst there)
const REGION = { x0: 0.2, x1: 0.8, y0: 0.15, y1: 0.68 };
const CLICK_LOCK_MS = 200; // the pointer holds still right after a click
const SCROLL_GAIN = 2600; // wheel units per camera-frame height of fist travel
const FLICK = { dist: 0.16, ms: 300, cooldown: 800 };
const V_HOLD_MS = 600;

/**
 * One Euro filter: heavy smoothing while the hand is nearly still (no
 * jitter when aiming at a small button), light smoothing when it moves
 * fast (no lag when crossing the screen). Casiez et al., CHI 2012.
 */
export class OneEuro {
  private value: number | null = null;
  private speed = 0;
  private t = 0;

  constructor(
    private minCutoff = 1.0,
    private beta = 8,
    private dCutoff = 1, // how fast the speed estimate follows: higher = less lag on slow moves
  ) {}

  filter(v: number, tMs: number): number {
    if (this.value === null) {
      this.value = v;
      this.t = tMs;
      return v;
    }
    const dt = Math.max((tMs - this.t) / 1000, 1e-3);
    this.t = tMs;
    const alpha = (cutoff: number) => 1 / (1 + 1 / (2 * Math.PI * cutoff * dt));
    this.speed += alpha(this.dCutoff) * ((v - this.value) / dt - this.speed);
    this.value += alpha(this.minCutoff + this.beta * Math.abs(this.speed)) * (v - this.value);
    return this.value;
  }

  reset(): void {
    this.value = null;
    this.speed = 0;
  }
}

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

export class DesktopControl {
  private fx = new OneEuro();
  private fy = new OneEuro();
  private trail: { x: number; y: number; t: number }[] = []; // filtered pointer, last ~300ms
  private sent = { x: -1, y: -1 };
  private lockUntil = 0;

  private left = false;
  private leftN = 0; // frames the pinch has been seen (or released, while down)
  private rightArmed = true;
  private rightN = 0;
  private fistN = 0;
  private fistY: number | null = null;
  private fistTrail: { x: number; y: number; t: number }[] = [];
  private wheel = 0;
  private lastFlickT = 0;
  private vSince = 0;
  private vFired = false;

  private queue: DesktopEvent[] = [];
  private inFlight = false;
  private failed = false;

  constructor(private readonly say: (message: string, ms?: number) => void) {}

  /** Feed one camera frame of the controlling hand. */
  update(h: HandReading, lms: Landmark[], now: number): void {
    // palm centre, mirrored like the selfie view (0..1 of the camera frame)
    const palm = [0, 5, 9, 13, 17];
    const px = 1 - palm.reduce((a, i) => a + lms[i].x, 0) / palm.length;
    const py = palm.reduce((a, i) => a + lms[i].y, 0) / palm.length;
    const x = this.fx.filter(clamp01((px - REGION.x0) / (REGION.x1 - REGION.x0)), now);
    const y = this.fy.filter(clamp01((py - REGION.y0) / (REGION.y1 - REGION.y0)), now);
    this.trail.push({ x, y, t: now });
    while (this.trail.length && now - this.trail[0].t > 300) this.trail.shift();

    // ---- fist: scroll / flick, pointer frozen
    const fist = !this.left && h.extendedFingers === 0 && h.curls.every((c) => c < 0.35);
    this.fistN = fist ? this.fistN + 1 : 0;
    if (this.fistN >= 3) {
      this.fist(px, py, now);
      return;
    }
    this.fistY = null;
    this.fistTrail = [];
    this.wheel = 0;

    // ---- left button: thumb + index (2 frames to press, 2 to release)
    if (!this.left) {
      this.leftN = h.ratio < 0.32 && h.pinchSignature ? this.leftN + 1 : 0;
      if (this.leftN >= 2) {
        // click where the pointer was just BEFORE the fingers closed
        const before = this.trail.find((s) => now - s.t <= 120) ?? { x, y };
        this.move(before.x, before.y, true);
        this.emit({ t: "down", b: "left" });
        this.left = true;
        this.leftN = 0;
        this.lockUntil = now + CLICK_LOCK_MS;
      }
    } else {
      this.leftN = h.ratio > 0.5 ? this.leftN + 1 : 0;
      if (this.leftN >= 2) this.release();
    }

    // ---- right click: thumb + middle, index away
    const rightPose = !this.left && h.middleRatio < 0.3 && h.ratio > 0.45;
    this.rightN = rightPose ? this.rightN + 1 : 0;
    if (this.rightArmed && this.rightN >= 2) {
      this.emit({ t: "click", b: "right" });
      this.rightArmed = false;
      this.lockUntil = now + CLICK_LOCK_MS;
      this.say("clique direito", 700);
    } else if (h.middleRatio > 0.5) this.rightArmed = true;

    // ---- V sign held: on-screen keyboard
    const [index, middle, ring, pinky] = h.fingers;
    if (index && middle && !ring && !pinky && h.ratio > 0.5) {
      this.vSince ||= now;
      if (!this.vFired && now - this.vSince > V_HOLD_MS) {
        this.vFired = true;
        this.emit({ t: "keys", keys: "ctrl+win+o" });
        this.say("teclado no ecrã", 900);
      }
    } else {
      this.vSince = 0;
      this.vFired = false;
    }

    if (now >= this.lockUntil) this.move(x, y);
  }

  /** Let go of everything (hand lost, second hand up, mode off). */
  release(): void {
    if (this.left) this.emit({ t: "up", b: "left" });
    this.left = false;
    this.leftN = 0;
  }

  /** Forget the pointer's past (the hand left and came back elsewhere). */
  reset(): void {
    this.release();
    this.fx.reset();
    this.fy.reset();
    this.trail = [];
  }

  private fist(px: number, py: number, now: number): void {
    this.fistTrail.push({ x: px, y: py, t: now });
    while (this.fistTrail.length && now - this.fistTrail[0].t > FLICK.ms) this.fistTrail.shift();
    const first = this.fistTrail[0];
    const dx = px - first.x;
    const dy = py - first.y;
    if (Math.abs(dx) > FLICK.dist && Math.abs(dx) > 2 * Math.abs(dy) && now - this.lastFlickT > FLICK.cooldown) {
      this.lastFlickT = now;
      this.wheel = 0;
      this.fistTrail = [];
      const back = dx > 0; // like the stage: sweep right = back
      this.emit({ t: "keys", keys: back ? "alt+left" : "alt+right" });
      this.say(back ? "◀ voltar" : "avançar ▶", 700);
      return;
    }
    if (now - this.lastFlickT < 300) return; // the flick's tail is not a scroll
    if (this.fistY !== null) {
      // hand up = page up with it = see further down (wheel negative)
      this.wheel += (py - this.fistY) * SCROLL_GAIN;
      const step = Math.trunc(this.wheel / 30) * 30;
      if (step) {
        this.emit({ t: "wheel", dy: step });
        this.wheel -= step;
      }
    }
    this.fistY = py;
  }

  private move(x: number, y: number, force = false): void {
    if (!force && Math.abs(x - this.sent.x) < 0.0006 && Math.abs(y - this.sent.y) < 0.0006) return;
    this.sent = { x, y };
    this.emit({ t: "move", x: +x.toFixed(5), y: +y.toFixed(5) });
  }

  /** Queue an event; consecutive moves collapse into the latest one. */
  private emit(ev: DesktopEvent): void {
    const last = this.queue[this.queue.length - 1];
    if (ev.t === "move" && last?.t === "move") this.queue[this.queue.length - 1] = ev;
    else this.queue.push(ev);
    this.flush();
  }

  private flush(): void {
    if (this.inFlight || !this.queue.length) return;
    const batch = this.queue.splice(0, 64);
    this.inFlight = true;
    void sendDesktop(batch)
      .then((ok) => {
        if (!ok && !this.failed) this.say("o backend não conseguiu controlar o computador", 3000);
        this.failed = !ok;
      })
      .finally(() => {
        this.inFlight = false;
        this.flush();
      });
  }
}
