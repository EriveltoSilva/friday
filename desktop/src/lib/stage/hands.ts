/**
 * Hand geometry: turns MediaPipe's 21 landmarks into the numbers the
 * gestures are decided on. Pure functions, no state.
 *
 * Landmark indices: 0 wrist · 4 thumb tip · 5/9/13/17 finger knuckles
 * (index, middle, ring, pinky) · 6/10/14/18 middle joints · 8/12/16/20 tips.
 *
 * Every measure is a RATIO against the hand's own size (wrist -> middle
 * knuckle), so the gestures work at any distance from the camera. The
 * thresholds were tuned on real hands in barehands; keep them unless the
 * D debug overlay shows a reason to move them.
 */

import type { Point } from "./types";

export interface Landmark {
  x: number;
  y: number;
  z?: number;
}

export interface HandReading {
  pinchPoint: Point; // midpoint of thumb and index tips, on screen
  thumbTip: Point;
  indexTip: Point;
  palmCenter: Point; // between index and pinky knuckles
  wrist: Point;
  mcp: Point; // middle-finger knuckle
  span: number; // wrist -> middle knuckle (the hand's size)
  ratio: number; // thumb-index gap / span: small = pinching
  aspect: number; // palm length / width: low = hand turned sideways
  handUp: number; // 1 = fingers pointing straight up
  extendedFingers: number; // 0..4, thumb excluded
  fingers: [boolean, boolean, boolean, boolean]; // index, middle, ring, pinky extended?
  middleRatio: number; // thumb-middle gap / span: small = middle-finger pinch
  pinchSignature: boolean; // looks like an OK-sign, not a fist
  curls: [number, number, number, number]; // index..pinky: +1 straight, <0 folded
  hooks: [number, number, number, number]; // tip / middle-joint reach
  spread: number;
}

const dist2d = (a: Landmark, b: Landmark) => Math.hypot(a.x - b.x, a.y - b.y);
const dist3d = (a: Landmark, b: Landmark) =>
  Math.hypot(a.x - b.x, a.y - b.y, (a.z ?? 0) - (b.z ?? 0));

export function readHand(lms: Landmark[], toScreen: (l: Landmark) => Point): HandReading {
  const wrist = lms[0];
  const span = dist2d(lms[0], lms[9]);
  const ratio = span > 0 ? dist2d(lms[4], lms[8]) / span : 1;

  const thumbTip = toScreen(lms[4]);
  const indexTip = toScreen(lms[8]);
  const k5 = toScreen(lms[5]);
  const k17 = toScreen(lms[17]);

  // A finger is extended when its tip is well beyond its knuckle.
  const fingers = [
    [8, 5],
    [12, 9],
    [16, 13],
    [20, 17],
  ].map(([tip, knuckle]) => dist2d(lms[tip], wrist) > 1.45 * dist2d(lms[knuckle], wrist)) as HandReading["fingers"];
  const extendedFingers = fingers.filter(Boolean).length;

  // Pinch vs fist: in a real pinch the index curls onto the thumb while the
  // other three fingers stay arched out; a fist folds them all.
  const reach = (tip: number, knuckle: number) => {
    const k = dist2d(lms[knuckle], wrist);
    return k > 0 ? dist2d(lms[tip], wrist) / k : 9;
  };
  const indexReach = reach(8, 5);
  const backReach = (reach(12, 9) + reach(16, 13) + reach(20, 17)) / 3;
  const palmWidth = dist2d(lms[5], lms[17]);
  const aspect = palmWidth > 0 ? span / palmWidth : 9;
  const thumbOut = span > 0 ? dist2d(lms[4], lms[13]) / span : 0;
  const pinchSignature =
    (backReach - indexReach > 0.18 && backReach > 1.3) || // seen from the front
    (aspect < 2.0 && thumbOut > 0.95); // seen in profile

  // Claw metrics, in 3D. Curl = how much a finger's last segment points
  // back against its first one; angles survive foreshortening, lengths don't.
  const dir = (a: number, b: number) => {
    const dx = lms[b].x - lms[a].x;
    const dy = lms[b].y - lms[a].y;
    const dz = (lms[b].z ?? 0) - (lms[a].z ?? 0);
    const l = Math.hypot(dx, dy, dz) || 1;
    return [dx / l, dy / l, dz / l];
  };
  const curl = (mcp: number, pip: number, dip: number, tip: number) => {
    const p = dir(mcp, pip);
    const d = dir(dip, tip);
    return p[0] * d[0] + p[1] * d[1] + p[2] * d[2];
  };
  const hook = (tip: number, pip: number) => {
    const pd = dist3d(lms[pip], wrist);
    return pd > 0 ? dist3d(lms[tip], wrist) / pd : 9;
  };
  const spread =
    span > 0
      ? (dist3d(lms[8], lms[12]) + dist3d(lms[12], lms[16]) + dist3d(lms[16], lms[20])) / (3 * span)
      : 0;

  return {
    pinchPoint: { x: (thumbTip.x + indexTip.x) / 2, y: (thumbTip.y + indexTip.y) / 2 },
    thumbTip,
    indexTip,
    palmCenter: { x: (k5.x + k17.x) / 2, y: (k5.y + k17.y) / 2 },
    wrist: toScreen(lms[0]),
    mcp: toScreen(lms[9]),
    span,
    ratio,
    aspect,
    handUp: span > 0 ? (lms[0].y - lms[9].y) / span : 0,
    extendedFingers,
    fingers,
    middleRatio: span > 0 ? dist2d(lms[4], lms[12]) / span : 1,
    pinchSignature,
    curls: [curl(5, 6, 7, 8), curl(9, 10, 11, 12), curl(13, 14, 15, 16), curl(17, 18, 19, 20)],
    hooks: [hook(8, 6), hook(12, 10), hook(16, 14), hook(20, 18)],
    spread,
  };
}

/**
 * The claw pose: index, middle and ring folded, pinky out, thumb-index
 * mouth wide open, hand roughly parallel to the screen. Strict to enter,
 * looser to keep (`holding`), so the pose doesn't flicker.
 */
export function isClawPose(h: HandReading, holding: boolean): boolean {
  const [c8, c12, c16, c20] = h.curls;
  const [h8, h12, h16] = h.hooks;
  const mean = (c8 + c12 + c16) / 3;
  return (
    h.ratio > (holding ? 0.68 : 0.8) &&
    h.ratio < (holding ? 1.8 : 1.45) &&
    c8 < (holding ? 0.8 : 0.6) &&
    c12 < (holding ? 0.6 : 0.35) &&
    c16 < (holding ? 0.75 : 0.55) &&
    mean < (holding ? 0.55 : 0.3) &&
    c20 > (holding ? -0.35 : 0.1) &&
    h.aspect > (holding ? 0.85 : 1.05) &&
    h8 < (holding ? 1.6 : 1.5) &&
    h12 < (holding ? 1.6 : 1.5) &&
    h16 < (holding ? 1.6 : 1.5)
  );
}

/**
 * 🤘 (the "rock" / web-shooter hand): index and pinky out, middle and ring
 * folded; the thumb may be out or over the folded fingers.
 */
export function isRockPose(fingers: HandReading["fingers"]): boolean {
  const [index, middle, ring, pinky] = fingers;
  return index && pinky && !middle && !ring;
}

/** Average hand speed (px/s) across the cursor's recent history. */
export function handSpeed(history: { x: number; y: number; t: number }[]): number {
  if (history.length < 2) return 0;
  const a = history[0];
  const b = history[history.length - 1];
  const dt = (b.t - a.t) / 1000;
  return dt > 0 ? Math.hypot(b.x - a.x, b.y - a.y) / dt : 0;
}
