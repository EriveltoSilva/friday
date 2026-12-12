/** Shared types for the stage engine. */

import type { FsEntry, FsListing } from "./api";
import type { OneEuro } from "./desktop";
import type { ExplorerParts } from "./explorer";

export interface Point {
  x: number;
  y: number;
}

export type ItemType = "card" | "img" | "model" | "widget" | "orb" | "panel" | "browser" | "explorer";

/** How a held item reacts to the hand. */
export type GrabMode = "move" | "rotate" | "scroll" | "stretch" | "pinned";

export type ModelMode = "holo" | "solid";

/** Short animations driven by physics() (materialize, recede, pull...). */
export type Anim =
  | { k: "in"; t: number; delay?: number }
  | { k: "out"; t: number }
  | { k: "yank"; t: number }
  | { k: "hover"; t: number }
  | { k: "present"; t: number; x0: number; y0: number; s0: number; s1: number }
  | { k: "give"; t: number; cursor: number }
  | { k: "pull"; t: number; x0: number; y0: number; cursor: number };

export interface ItemDef {
  title: string;
  body?: string;
  file?: string; // notes file ("<orb>/<path>") a card or panel opens
  src?: string; // media URL for images and models
  fx?: boolean; // render naked (no glass chrome)
  modelMode?: ModelMode;
  lift?: number;
  orb?: number | "props" | "files" | "desktop" | "voice"; // what an orb opens
  orbAngle?: number;
  orbSide?: number;
}

export interface BrowserRow {
  depth: number;
  text: string;
  kind: "dir" | "note" | "prop";
  open?: boolean;
  key?: string; // dir path, for expand/collapse
  file?: string; // note file or prop path
}

export interface Item {
  id: number;
  type: ItemType;
  el: HTMLDivElement;
  def: ItemDef;
  x: number;
  y: number;
  scale: number;
  vx: number;
  vy: number;
  flying: boolean;
  grabbedBy: number[]; // cursor ids holding it (max 2)
  ox: number; // grab offset from the cursor
  oy: number;
  mode?: GrabMode;
  anim?: Anim | null;
  stretch?: { d0: number; s0: number } | null;

  // 3D pose
  rx?: number;
  ry?: number;
  rz?: number;
  rvy?: number; // spin momentum (models)

  // transient visual multipliers / offsets
  inS?: number; // materialize scale
  hs?: number; // hover pulse scale
  hch?: number; // charge glow 0..1
  jx?: number; // shake offset
  jy?: number;

  // gesture bookkeeping
  holdX?: number;
  holdY?: number;
  holdT?: number;
  tapX?: number;
  tapY?: number;
  barGrab?: boolean;
  grabX0?: number;
  grabY0?: number;
  rot0x?: number;
  rot0y?: number;
  scroll0?: number;
  stretchT?: number;
  pullT?: number;

  // scrolling panes (notes, browsers, explorers)
  body?: HTMLDivElement;
  sbar?: HTMLDivElement; // scroll position indicator
  scrollY?: number;
  scrollTarget?: number | null;
  scrollV?: number; // momentum after a scroll flick (px/s)

  // models
  explode?: number; // 0 = assembled, 1 = exploded view
  explodable?: boolean;

  // browser panes
  browserKind?: number | "props";
  expanded?: Set<string>;
  rows?: BrowserRow[];

  // file explorers
  nav?: ExplorerNav;
}

/** A file explorer window: where it is, and where it has been. */
export interface ExplorerNav {
  cur: FsEntry; // the folder or file on show
  back: FsEntry[];
  fwd: FsEntry[];
  hidden: boolean; // show dot-files
  listing: FsListing | null; // when cur is a folder
  scrollMemo: Map<string, number>; // scroll position per visited path
  seq: number; // bumps on every navigation; stale loads check it and give up
  parts: ExplorerParts;
}

export interface ClawState {
  phase: 0 | 1; // 0 = idle, 1 = aiming
  pose: number; // streak of frames in the claw pose
  lost: number; // when the pose was lost (0 = not lost)
  targetId: number | null;
  litT: number; // when the current target lit up
  readyToasted: boolean;
}

export interface Cursor {
  el: HTMLDivElement;
  mouse?: boolean; // the mouse pretending to be a hand (for testing without a camera)
  x: number;
  y: number;
  history: { x: number; y: number; t: number }[];
  fx?: OneEuro; // smooth the hand's x / y: steady when still, no lag when fast
  fy?: OneEuro;
  seen: number; // frames this hand has been tracked
  palm: Point; // palm centre on screen: finds the same hand next frame
  peaceN: number; // frames the ✌ has been held
  rockN: number; // frames the 🤘 has been held
  pinched: boolean;
  pinchT: number;
  lastPinchT: number;
  grabT: number;
  ghost: boolean; // pinch born at speed (motion blur), cannot grab yet
  probKill: boolean; // the pinch was dropped as fake: suppress taps
  badRun: number;
  okEma: number;
  okPrev: boolean;
  openPrev: boolean;
  palmOpen: boolean;
  softOpen: boolean;
  lastOpenT: number;
  lastSoftT: number;
  handUp: number;
  wrist: Point;
  mcp: Point;
  scrub: { id: number | null; sx: number; base: number; live: boolean } | null;
  claw: ClawState;
  ratioHist: [number, number][];
  isClaw: boolean;
  clawDebug: string;
  clawDebugT: number;
}
