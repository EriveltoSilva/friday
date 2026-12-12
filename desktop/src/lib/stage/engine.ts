/**
 * The stage engine: camera -> hand landmarks -> gestures -> items on glass.
 *
 * Runs outside React on purpose: it updates dozens of DOM transforms ~60
 * times a second, which is exactly what React re-renders are bad at. The
 * React component (components/stage/Stage.tsx) owns the page skeleton and
 * starts/stops this engine.
 *
 * Every frame:
 *   1. MediaPipe reads up to two hands from the camera frame.
 *   2. processHand() turns each hand into a cursor + gestures
 *      (pinch = grab / tap, hold still = rotate, two hands = scale,
 *      flick = throw, claw = force pull, empty pinch = explode scrub).
 *   3. detectClap() looks for both palms meeting; detectSwipe() for an
 *      open hand sweeping across a window (back / forward / page).
 *   4. physics() animates items and writes their CSS transforms.
 *   5. Rings and 3D models draw, and the scene is reported to the backend,
 *      whose answer carries the assistant's board commands.
 */

import type { HandLandmarker } from "@mediapipe/tasks-vision";
import {
  type BoardCommand,
  type FsEntry,
  type FsPlace,
  type NotesTree,
  type PropsTree,
  type StageConfig,
  fetchConfig,
  fetchDesktopStatus,
  fetchListing,
  fetchNote,
  fetchNotesTree,
  fetchPlaces,
  fetchPresence,
  fetchPropsTree,
  fetchStat,
  fetchText,
  mediaUrl,
  openInSystem,
  rawUrl,
  sendDesktop,
  syncScene,
} from "./api";
import { Camera } from "./camera";
import { DesktopControl, OneEuro } from "./desktop";
import {
  binaryView,
  btn,
  buildExplorer,
  el,
  baseName,
  formatSize,
  isRoot,
  parentOf,
  imageView,
  listingStatus,
  markdownView,
  playerView,
  renderCrumbs,
  renderPdf,
  renderPlaces,
  renderRows,
  textView,
} from "./explorer";
import type { LiveStatus } from "./live";
import { type Approval, type Shown, Talk } from "./talk";
import { type HandReading, type Landmark, handSpeed, isClawPose, isRockPose, readHand } from "./hands";
import {
  type ModelScene,
  buildModelScene,
  disposeModel,
  isModelSrc,
  modelModeFor,
  renderModel,
} from "./models";
import { type RingCanvas, RING_SIZE, createRingCanvas, drawRing } from "./ring";
import type { BrowserRow, Cursor, Item, ItemDef, ItemType, Point } from "./types";
import { VoiceSignal } from "./voice";

// served from public/mediapipe/ (scripts/vendor-mediapipe.sh): works offline, no CDN to break
const MEDIAPIPE_WASM = "/mediapipe/wasm";
const HAND_MODEL = "/mediapipe/hand_landmarker.task";

const TAP_MS = 350; // a pinch released faster than this...
const TAP_TRAVEL = 24; // ...and moving less than this (px) is a tap
const HOLD_TO_ROTATE_MS = 1000;
const SCENE_PUSH_MS = 22; // ~45 Hz heartbeat to the backend
const PRESENCE_POLL_MS = 120;

// swipe = an open hand sweeping across a window (no pinch)
const SWIPE_WINDOW_MS = 320; // the sweep must happen within this...
const SWIPE_MIN_PX = 220; // ...cover at least this distance...
const SWIPE_SPEED = 1100; // ...at this speed (px/s)...
const SWIPE_COOLDOWN_MS = 900; // ...and the hand coming back is not a second swipe

// 🤘 (index and pinky up, middle and ring down) held still: web view <-> stage
const ROCK_FRAMES = 8;
const ROCK_COOLDOWN_MS = 2000;

const MOUSE_ID = 99; // the mouse acts as an extra hand (click = pinch)
const MOUSE_IDLE_MS = 4000;

// browser panes are 560x720, the ring 440x440 (see stage.css)
const BROWSER_HALF_W = 280;
const BROWSER_HALF_H = 360;
const RING_RADIUS = RING_SIZE / 2;

export type BootStatus = { phase: "loading" } | { phase: "ready" } | { phase: "error"; message: string };

export interface StageEngineOptions {
  layer: HTMLDivElement; // where items live (has CSS perspective)
  cursorLayer: HTMLDivElement; // where finger cursors live
  video: HTMLVideoElement;
  debug: HTMLDivElement;
  onToast: (message: string, ms?: number) => void;
  onStatus: (status: BootStatus) => void;
  onDesktopMode?: (on: boolean) => void; // the page shows the desktop-mode HUD
  onVoice?: (status: LiveStatus) => void; // a voice conversation is on / off
  onCaption?: (who: "user" | "assistant", text: string) => void; // what was just said
  onWake?: (listening: boolean) => void; // the wake phrase is being listened for
  onApproval?: (approval: Approval | null) => void; // an action asked by voice waits for a yes
  onAnswer?: (id: string | null) => void; // the last answer saved (its 👍/👎)
  onShow?: (file: Shown | null) => void; // a file of the user's on the server, shown (null: closed)
  onBrief?: (kind: "day" | "evening" | null) => void; // the brief's card while it is told
  onRock?: () => void; // 🤘 held: switch between the web view and the stage
}

export class StageEngine {
  private items: Item[] = [];
  private cursors = new Map<number, Cursor>();
  private uid = 1;

  private config: StageConfig = { name: "Assistant", orbs: [] };
  private notesTrees: (NotesTree | null)[] = [];
  private propsTree: PropsTree | null = null;
  private places: FsPlace[] = [];
  private home: FsEntry | null = null;
  private hot = new Set<HTMLElement>(); // buttons a finger is over right now
  private lastSwipeT = 0;
  private mouseT = 0;

  private voice = new VoiceSignal(); // presence -> smooth animation signals, mic, thinking sound
  readonly talk: Talk; // the spoken conversation (Live or classic), the wake phrase, the shortcut
  private rings = new Map<number, RingCanvas>();
  private models = new Map<number, ModelScene>();
  private presented: Item | null = null;
  private lastTouchedId: number | null = null;

  private clapHistory: { t: number; wrists: number; qualified: boolean }[] = [];
  private lastClapT = 0;

  private camera: Camera;
  private landmarker: HandLandmarker | null = null;
  private lastVideoTime = -1;
  private rafId = 0;
  private timerId = 0; // the frame loop while the page is hidden (see schedule)

  // desktop mode: the hand drives the real mouse and keyboard
  private desktop: DesktopControl | null = null;
  private modeHoldT = 0; // since when both open hands are held still
  private lastModeT = 0;
  private lastFrameT = 0;
  private fps = 0;
  private framesThisSecond = 0;
  private lastFpsT = 0;
  private lastPushT = 0;
  private pushInFlight = false;
  private presenceTimer = 0;
  private frameErr = 0;
  private lastRestoreT = 0;
  private lastRockT = 0;
  private away = false; // the web view is in front: only 🤘 is watched for
  private stopped = false;

  constructor(private readonly opts: StageEngineOptions) {
    this.camera = new Camera(opts.video);
    this.talk = new Talk({
      onPresence: (p) => this.voice.setLive(p),
      onCaption: (who, text) => this.opts.onCaption?.(who, text),
      onStatus: (status, detail) => {
        this.opts.onVoice?.(status);
        if (status === "on") this.toast("a ouvir… fala à vontade (V ou orb Voz para terminar)", 2500);
        if (status === "off" && detail) this.toast(`voz: ${detail}`, 3000);
      },
      onWakeListening: (on) => this.opts.onWake?.(on),
      runTool: (name, args) => this.runTool(name, args),
      onApproval: (approval) => this.opts.onApproval?.(approval),
      onAnswer: (id) => this.opts.onAnswer?.(id),
      onShow: (file) => this.opts.onShow?.(file),
      onBrief: (kind) => this.opts.onBrief?.(kind),
    });
  }

  // ================================================================ lifecycle

  async start(): Promise<void> {
    void this.talk.apply(); // the user's voice settings: wake phrase, shortcut
    window.addEventListener("keydown", this.onKey);
    window.addEventListener("mousemove", this.onMouseMove);
    window.addEventListener("mousedown", this.onMouseDown);
    window.addEventListener("mouseup", this.onMouseUp);
    window.addEventListener("wheel", this.onWheel, { passive: true });
    try {
      const label = await this.camera.startInitial();
      if (this.stopped) return;
      this.toast(`câmara: ${label}`);

      const { FilesetResolver, HandLandmarker } = await import("@mediapipe/tasks-vision");
      const vision = await FilesetResolver.forVisionTasks(MEDIAPIPE_WASM);
      const landmarker = await HandLandmarker.createFromOptions(vision, {
        baseOptions: { modelAssetPath: HAND_MODEL, delegate: "GPU" },
        numHands: 2,
        runningMode: "VIDEO",
        // 0.7 to detect a NEW hand: a busy background is full of
        // hand-shaped clutter and the 0.5 default hallucinates hands there.
        minHandDetectionConfidence: 0.7,
        // 0.5 to KEEP tracking one: a fast hand blurs, and dropping it
        // costs the frames that would feel like grab lag.
        minHandPresenceConfidence: 0.5,
      });
      if (this.stopped) {
        landmarker.close();
        return;
      }
      this.landmarker = landmarker;

      await this.loadTrees();
      if (this.stopped) return;
      this.spawnStage();
      this.presenceTimer = window.setInterval(this.pollPresence, PRESENCE_POLL_MS);
      this.opts.onStatus({ phase: "ready" });
      this.lastFrameT = this.lastFpsT = performance.now();
      this.schedule();
    } catch (err) {
      if (!this.stopped) {
        this.opts.onStatus({ phase: "error", message: err instanceof Error ? err.message : String(err) });
      }
    }
  }

  stop(): void {
    this.stopped = true;
    cancelAnimationFrame(this.rafId);
    window.clearTimeout(this.timerId);
    this.desktop?.release();
    this.talk.stop();
    this.voice.sound.update(false);
    window.clearInterval(this.presenceTimer);
    window.removeEventListener("keydown", this.onKey);
    window.removeEventListener("mousemove", this.onMouseMove);
    window.removeEventListener("mousedown", this.onMouseDown);
    window.removeEventListener("mouseup", this.onMouseUp);
    window.removeEventListener("wheel", this.onWheel);
    this.camera.stop();
    this.landmarker?.close();
    this.landmarker = null;
    this.models.forEach(disposeModel);
    this.models.clear();
    this.rings.clear();
    this.items.forEach((it) => it.el.remove());
    this.items = [];
    this.cursors.forEach((c) => c.el.remove());
    this.cursors.clear();
  }

  /**
   * The web view in front (away) or the stage. Away, the camera keeps
   * tracking but only 🤘 counts: no keys (they are the web app's typing),
   * no mouse, no other gesture, nothing drawn, and the computer mode ends.
   */
  setAway(away: boolean): void {
    this.away = away;
    if (!away) return;
    if (this.desktop) this.exitDesktop();
    this.endPresent();
    for (const [id, cur] of [...this.cursors]) {
      const held = this.heldBy(id);
      if (held) this.endGrab(held, id, cur);
      if (cur.mouse) this.dropCursor(id);
    }
  }

  private onKey = (e: KeyboardEvent) => {
    if (this.away) return;
    const key = e.key.toLowerCase();
    const ex = this.frontExplorer();
    if (key === "s") {
      this.toast(this.voice.sound.toggle() ? "som de pensar: ligado" : "som de pensar: desligado", 1400);
    } else if (key === "m") {
      void this.toggleDesktop();
    } else if (key === "v") {
      this.toggleVoice();
    } else if (key === "z") {
      // the keyboard's squeeze: summarize what is in front
      const it = this.items.find((k) => k.id === this.lastTouchedId && k.el.isConnected) ?? ex;
      if (it) void this.summarize(it);
      else this.toast("nada à frente para resumir", 1500);
    } else if (key === "f") {
      this.toggleExplorer();
    } else if (ex && (key === "backspace" || (e.altKey && key === "arrowleft"))) {
      void this.explorerBack(ex, -1);
    } else if (ex && e.altKey && key === "arrowright") {
      void this.explorerBack(ex, 1);
    } else if (key === "pagedown" || key === "pageup") {
      const pane = ex ?? this.items.filter((i) => isPane(i) && i.el.isConnected).pop();
      if (pane) this.pageScroll(pane, key === "pagedown" ? 1 : -1);
    } else if (key === "r") {
      // re-read the folders from disk, then reset the board
      void this.loadTrees().then(() => this.spawnStage());
    } else if (key === "d") {
      const d = this.opts.debug;
      d.hidden = !d.hidden;
    } else if (key === "c") {
      void this.camera.cycle().then((label) => {
        this.lastVideoTime = -1;
        this.toast(label ? `câmara: ${label}` : "só foi encontrada uma câmara");
      });
    }
  };

  private toast(message: string, ms = 2500): void {
    this.opts.onToast(message, ms);
  }

  // ================================================================ backend data

  private async loadTrees(): Promise<void> {
    this.config = (await fetchConfig()) ?? this.config;
    this.notesTrees = await Promise.all(
      this.config.orbs.map((orb, i) => (orb.kind === "notes" ? fetchNotesTree(i) : null)),
    );
    this.propsTree = await fetchPropsTree();
    const [places, home] = await Promise.all([fetchPlaces(), fetchStat("~")]);
    this.places = places ?? [];
    this.home = home.ok ? home.data : null;
  }

  private pollPresence = async () => {
    if (!this.rings.size || this.voice.demo) return; // only while a ring is on the board
    const p = await fetchPresence();
    if (p) this.voice.set(p);
  };

  private pushScene(now: number): void {
    if (this.pushInFlight || now - this.lastPushT < SCENE_PUSH_MS) return;
    this.lastPushT = now;
    this.pushInFlight = true;
    void syncScene(this.sceneSnapshot())
      .then((commands) => this.applyCommands(commands))
      .finally(() => (this.pushInFlight = false));
  }

  /** What agents see with GET /state: positions are 0..1 screen fractions. */
  private sceneSnapshot() {
    const W = window.innerWidth;
    const H = window.innerHeight;
    const round = (v: number, d = 4) => +v.toFixed(d);
    return {
      cursors: [...this.cursors.values()].map((c) => ({
        x: round(c.x / W),
        y: round(c.y / H),
        p: c.pinched ? 1 : 0,
      })),
      items: this.items
        .filter((it) => it.el.isConnected)
        .map((it) => ({
          id: it.id,
          type: it.type,
          title: it.def.title,
          body: it.def.body,
          src: it.def.src,
          file: it.def.file,
          path: it.nav?.cur.path, // what a file explorer is showing
          x: round(it.x / W),
          y: round(it.y / H),
          scale: round(it.scale, 3),
          g: it.grabbedBy.length ? 1 : 0,
        })),
    };
  }

  // ================================================================ items

  private newItem(type: ItemType, className: string, def: ItemDef, x = 0, y = 0): Item {
    const el = document.createElement("div");
    el.className = className;
    this.opts.layer.appendChild(el);
    return { id: this.uid++, type, el, def, x, y, scale: 1, vx: 0, vy: 0, flying: false, grabbedBy: [], ox: 0, oy: 0 };
  }

  private materialize(it: Item, delay = 0): Item {
    it.anim = { k: "in", t: 0, delay };
    it.el.style.opacity = "0.05";
    return it;
  }

  private makeCard(def: ItemDef): Item {
    const it = this.newItem("card", "card", def);
    it.el.append(el("h3", def.title), el("p", def.body ?? ""));
    return it;
  }

  private makeImage(src: string, title = "", video = /\.webm(\?|$)/i.test(src)): Item {
    const isVideo = video;
    const fx = /\/fx\//i.test(src) || isVideo; // fx/ and videos render naked
    const it = this.newItem("img", "card imgcard" + (fx ? " fxcard" : ""), { title, src, fx }, innerWidth * 0.5, innerHeight * 0.42);
    const media = isVideo
      ? Object.assign(document.createElement("video"), { src: mediaUrl(src), autoplay: true, loop: true, muted: true, playsInline: true })
      : Object.assign(document.createElement("img"), { src: mediaUrl(src), alt: title, draggable: false });
    it.el.append(media);
    // arrives as teal light, then resolves to its true colours
    it.el.classList.add("mat");
    window.setTimeout(() => it.el.classList.remove("mat"), 650);
    return it;
  }

  private makeModel(src: string, title = "", mode?: string, lift?: number): Item {
    const modelMode = modelModeFor(src, mode);
    const it = this.newItem("model", "card modelcard", { title, src, modelMode, lift }, innerWidth * 0.5, innerHeight * 0.42);
    it.rx = -0.15;
    it.ry = 0.6;
    it.rz = 0;
    it.rvy = 0;
    const canvas = document.createElement("canvas");
    it.el.append(canvas);
    buildModelScene(canvas, mediaUrl(src), modelMode, lift)
      .then(({ scene, lifted }) => {
        if (this.stopped || !it.el.isConnected) return disposeModel(scene);
        this.models.set(it.id, scene);
        it.explodable = scene.parts.length > 2;
        if (lifted) this.toast(`brilho realçado: ${lifted} material(is)`, 1800);
      })
      .catch((err) => this.toast("falha no 3D: " + (err?.message ?? "erro ao carregar"), 3000));
    return it;
  }

  private makeMedia(src: string, title?: string, mode?: string, lift?: number): Item {
    return isModelSrc(src) ? this.makeModel(src, title, mode, lift) : this.makeImage(src, title);
  }

  private makeRing(): Item {
    const it = this.newItem("widget", "card ringcard", { title: this.config.name || "Ring" }, innerWidth * 0.3, innerHeight * 0.45);
    const canvas = document.createElement("canvas");
    it.el.append(canvas);
    this.rings.set(it.id, createRingCanvas(canvas));
    this.items.push(this.materialize(it));
    return it;
  }

  private findRing(): Item | undefined {
    return this.items.find((i) => i.type === "widget" && i.el.isConnected);
  }

  private summonRing(): void {
    const ring = this.findRing();
    if (ring) ring.anim = { k: "hover", t: 0 };
    else this.makeRing();
  }

  /** The default board: empty glass except the ring. */
  private spawnStage(cx = 0.3, cy = 0.45): void {
    this.items.forEach((it) => this.killItem(it));
    const ring = this.makeRing();
    ring.x = innerWidth * cx;
    ring.y = innerHeight * cy;
  }

  /** Graceful exit: recede into the screen and fade, then removed by physics(). */
  private killItem(it: Item): void {
    if (!it.el.isConnected || it.anim?.k === "out") return;
    it.grabbedBy = [];
    it.el.classList.remove("grabbed");
    it.flying = false;
    it.anim = { k: "out", t: 0 };
  }

  private bringToFront(it: Item): void {
    this.opts.layer.appendChild(it.el);
  }

  // ---------------------------------------------------------------- orbs

  /** Tap the ring: the configured folders bloom around it as orbs (tap again to retract). */
  private toggleOrbs(ring: Item): void {
    const up = this.items.filter((i) => i.type === "orb" && i.el.isConnected);
    if (up.length) {
      up.forEach((o) => this.killItem(o));
      return;
    }
    const defs: ItemDef[] = this.config.orbs.map((orb, i) => {
      if (orb.kind === "voice") {
        return { title: orb.title || "Voz", body: this.talk.status === "off" ? "falar comigo" : "terminar", orb: "voice" };
      }
      if (orb.kind === "desktop") {
        return { title: orb.title || "Computador", body: "a mão é o rato", orb: "desktop" };
      }
      if (orb.kind === "files") {
        return { title: orb.title || "Ficheiros", body: "todo o computador", orb: "files" };
      }
      if (orb.kind === "media") {
        const c = countTree(this.propsTree, (t) => t.items.length);
        return { title: orb.title || "Props", body: `${c.dirs} pastas · ${c.leaves} props`, orb: "props" };
      }
      const c = countTree(this.notesTrees[i], (t) => t.notes.length);
      return { title: orb.title || "Notes", body: `${c.dirs} pastas · ${c.leaves} notas`, orb: i };
    });
    const side = ring.x < innerWidth / 2 ? 1 : -1; // bloom toward the centre
    const radius = 200 * ring.scale + 130;
    defs.forEach((def, i) => {
      def.orbAngle = (i - (defs.length - 1) / 2) * (defs.length > 3 ? 0.72 : 0.96);
      def.orbSide = side;
      const orb = this.newItem("orb", "card orb", def);
      orb.el.append(el("h3", def.title), el("p", def.body ?? ""));
      orb.x = ring.x + side * Math.cos(def.orbAngle) * radius;
      orb.y = ring.y + Math.sin(def.orbAngle) * radius;
      this.items.push(this.materialize(orb, i * 0.07));
    });
  }

  // ---------------------------------------------------------------- browser panes

  private browserRows(b: Item): BrowserRow[] {
    const rows: BrowserRow[] = [];
    const walk = (tree: NotesTree | PropsTree, path: string, depth: number) => {
      for (const sub of tree.dirs) {
        const key = `${path}/${sub.name}`;
        const open = b.expanded!.has(key);
        rows.push({ depth, text: sub.name, kind: "dir", open, key });
        if (open) walk(sub, key, depth + 1);
      }
      if ("items" in tree) {
        tree.items.forEach((f) => rows.push({ depth, text: f.split("/").pop() ?? f, kind: "prop", file: f }));
      } else {
        tree.notes.forEach((n) => rows.push({ depth, text: n.title, kind: "note", file: n.file }));
      }
    };
    const tree = b.browserKind === "props" ? this.propsTree : this.notesTrees[b.browserKind as number];
    if (tree) walk(tree, "", 0);
    return rows;
  }

  private refreshBrowser(b: Item): void {
    b.rows = this.browserRows(b);
    const icons = { note: "▤", prop: "▦" };
    b.body!.replaceChildren(
      ...b.rows.map((row, i) => {
        const r = el("div", "", `brow ${row.kind}`);
        r.dataset.i = String(i);
        r.style.paddingLeft = `${18 + row.depth * 26}px`;
        r.append(
          el("span", row.kind === "dir" ? (row.open ? "▾" : "▸") : icons[row.kind], "bico"),
          el("span", row.text, "btxt"),
        );
        return r;
      }),
    );
    this.setScroll(b, b.scrollY ?? 0);
  }

  /** Where a pane opens: near the tapped orb, but never on top of the ring. */
  private browserPosition(ox?: number, oy?: number, halfW = BROWSER_HALF_W, halfH = BROWSER_HALF_H): Point {
    const clampX = (v: number) => Math.min(Math.max(v, halfW + 20), innerWidth - halfW - 20);
    let x = ox ?? innerWidth * 0.38;
    const ring = this.findRing();
    if (ring) {
      const clear = RING_RADIUS * ring.scale + halfW + 24;
      const left = clampX(ring.x - clear);
      const right = clampX(ring.x + clear);
      const fits = [left, right].filter((v) => Math.abs(v - ring.x) >= clear);
      x = fits.length
        ? fits.reduce((a, b) => (Math.abs(b - x) < Math.abs(a - x) ? b : a))
        : Math.abs(left - ring.x) > Math.abs(right - ring.x) ? left : right;
    }
    const y = Math.min(Math.max(oy ?? innerHeight * 0.46, halfH + 20), innerHeight - halfH - 20);
    return { x: clampX(x), y };
  }

  /** Tap an orb: its folder tree opens as a pane (tap again to close). */
  private async toggleBrowser(kind: number | "props", ox?: number, oy?: number): Promise<void> {
    const existing = this.items.find((i) => i.type === "browser" && i.browserKind === kind);
    if (existing) return this.killItem(existing);
    await this.loadTrees();
    const label = (kind === "props" ? "Props" : this.config.orbs[kind]?.title || "Notes").toUpperCase();
    const pos = this.browserPosition(ox, oy);
    const b = this.newItem("browser", "panel browser", { title: label }, pos.x, pos.y);
    b.browserKind = kind;
    b.expanded = new Set();
    b.scrollY = 0;
    b.body = this.panelChrome(b, label);
    this.items.push(this.materialize(b));
    this.refreshBrowser(b);
  }

  private tapBrowserRow(b: Item, cur: Cursor): void {
    for (const rowEl of b.el.querySelectorAll<HTMLDivElement>(".brow")) {
      if (!contains(rowEl.getBoundingClientRect(), cur)) continue;
      const index = Number(rowEl.dataset.i);
      const row = b.rows?.[index];
      if (!row) return;
      if (row.kind === "dir") {
        if (b.expanded!.has(row.key!)) b.expanded!.delete(row.key!);
        else b.expanded!.add(row.key!);
        this.refreshBrowser(b);
        flashRow(b.body!, index);
      } else if (row.kind === "note") {
        void this.openNote({ title: row.text, file: row.file });
        this.killItem(b); // choosing anything closes the pane
      } else {
        const it = this.makeMedia("/media/" + row.file, row.text);
        it.x = Math.min(b.x + 480, innerWidth - 240);
        it.y = b.y;
        this.items.push(this.materialize(it));
        this.killItem(b);
      }
      return;
    }
  }

  // ---------------------------------------------------------------- note panels

  /** Title bar (pinch = move) with a close button + a scrollable body. Returns the body. */
  private panelChrome(it: Item, title: string): HTMLDivElement {
    const bar = el("div", "", "bar");
    bar.append(el("h3", title), btn("close", "✕", { title: "fechar", cls: "close" }));
    const body = el("div", "", "body");
    const scroll = el("div", "", "scroll");
    const sbar = el("div", "", "sbar");
    sbar.append(el("i"));
    body.append(scroll, sbar);
    it.el.append(bar, body);
    it.sbar = sbar;
    return scroll;
  }

  private async openNote(def: ItemDef): Promise<Item | null> {
    if (!def.file) return null;
    const open = this.items.find((i) => i.type === "panel" && i.def.file === def.file && i.el.isConnected);
    if (open) return open;
    const text = (await fetchNote(def.file)) ?? "(não foi possível carregar a nota)";
    const p = this.newItem("panel", "panel", def, innerWidth * 0.5, innerHeight * 0.44);
    p.scrollY = 0;
    p.body = this.panelChrome(p, def.file.split("/").pop()!.replace(/\.md$/, ""));
    p.body.append(...renderNote(text));
    this.items.push(p);
    this.setScroll(p, 0);
    return p;
  }

  // ---------------------------------------------------------------- file explorer

  /** The explorer the person used last (or the newest one). */
  private frontExplorer(): Item | undefined {
    const open = this.items.filter((i) => i.type === "explorer" && i.el.isConnected && i.anim?.k !== "out");
    return open.find((i) => i.id === this.lastTouchedId) ?? open[open.length - 1];
  }

  private toggleExplorer(ox?: number, oy?: number): void {
    const open = this.frontExplorer();
    if (open) this.killItem(open);
    else void this.openExplorer(null, ox, oy);
  }

  /** A new explorer window showing `target` (default: the home folder). */
  private async openExplorer(target: FsEntry | null, ox?: number, oy?: number): Promise<Item | null> {
    if (!this.home) await this.loadTrees();
    const start = target ?? this.home;
    if (!start) {
      this.toast("o backend não responde — não há ficheiros para mostrar");
      return null;
    }
    const it = this.newItem("explorer", "panel explorer", { title: "Ficheiros" });
    const parts = buildExplorer(it.el);
    it.body = parts.scroll;
    it.sbar = parts.sbar;
    it.scrollY = 0;
    it.nav = { cur: start, back: [], fwd: [], hidden: false, listing: null, scrollMemo: new Map(), seq: 0, parts };
    const pos = this.browserPosition(ox, oy, it.el.offsetWidth / 2, it.el.offsetHeight / 2);
    it.x = pos.x;
    it.y = pos.y;
    this.lastTouchedId = it.id;
    this.items.push(this.materialize(it));
    if (!(await this.explorerShow(it, start)) && start !== this.home && this.home) {
      await this.explorerShow(it, this.home);
    }
    return it;
  }

  /** Go somewhere new: where we were goes on the back stack. */
  private async explorerGo(it: Item, target: FsEntry): Promise<void> {
    const nav = it.nav!;
    if (target.path === nav.cur.path) return;
    const from = nav.cur;
    if (await this.explorerShow(it, target)) {
      nav.back.push(from);
      nav.fwd = [];
      this.explorerButtons(it);
    }
  }

  /** dir -1 = back, +1 = forward. */
  private async explorerBack(it: Item, dir: -1 | 1): Promise<void> {
    const nav = it.nav!;
    const from = dir < 0 ? nav.back : nav.fwd;
    const to = dir < 0 ? nav.fwd : nav.back;
    const target = from[from.length - 1];
    if (!target) {
      it.anim = { k: "hover", t: 1.6 }; // a short pulse: nothing there
      return;
    }
    const was = nav.cur;
    if (await this.explorerShow(it, target)) {
      from.pop();
      to.push(was);
      this.explorerButtons(it);
    }
  }

  /**
   * Load and show a folder or a file. The window only changes once the
   * load worked: a folder without permission leaves it where it was.
   */
  private async explorerShow(it: Item, target: FsEntry): Promise<boolean> {
    const nav = it.nav!;
    const seq = ++nav.seq;
    const alive = () => nav.seq === seq && it.el.isConnected;
    const { parts } = nav;
    let content: HTMLElement[];
    let status: string;
    let actions: HTMLElement[];
    let listing = null;

    if (target.dir) {
      const res = await fetchListing(target.path, nav.hidden);
      if (!alive()) return false;
      if (!res.ok) {
        this.toast(`${target.name || target.path}: ${res.detail}`);
        return false;
      }
      listing = res.data;
      content = renderRows(listing);
      status = listingStatus(listing);
      actions = [
        btn("hidden", nav.hidden ? "esconder ocultos" : "ver ocultos", { cls: nav.hidden ? "on" : "" }),
        btn("system", "↗ abrir no computador"),
      ];
    } else {
      const view = await this.fileView(target, alive);
      if (!view || !alive()) return false;
      content = view;
      status = [KIND_LABEL[target.kind], formatSize(target.size)].filter(Boolean).join(" · ");
      actions = [btn("system", "↗ abrir no computador")];
      if (target.kind !== "other" && target.kind !== "archive") actions.unshift(btn("detach", "destacar"));
    }

    nav.scrollMemo.set(nav.cur.path, it.scrollY ?? 0);
    nav.cur = target;
    nav.listing = listing;
    parts.scroll.replaceChildren(...content);
    renderCrumbs(parts.crumbs, target.path);
    renderPlaces(parts.places, this.places, target.path);
    parts.status.textContent = status;
    parts.actions.replaceChildren(...actions);
    it.el.classList.toggle("viewing", !target.dir);
    it.scrollV = 0;
    it.scrollTarget = null;
    this.setScroll(it, nav.scrollMemo.get(target.path) ?? 0);
    this.explorerButtons(it);
    return true;
  }

  /** What a file looks like on the glass. null = could not (a toast says why). */
  private async fileView(e: FsEntry, alive: () => boolean): Promise<HTMLElement[] | null> {
    const url = rawUrl(e.path);
    switch (e.kind) {
      case "image":
        return imageView(url, e.name);
      case "video":
      case "audio":
        return playerView(url, e.kind);
      case "pdf": {
        const pages = el("div", "", "pdf");
        pages.append(el("div", "a abrir o PDF…", "note"));
        void renderPdf(url, pages, alive).catch(() => alive() && pages.replaceChildren(...binaryView(e, "não consegui ler este PDF")));
        return [pages];
      }
      case "model":
        return [el("div", "modelo 3D — toca em destacar para o ver como holograma", "note")];
      case "archive":
        return binaryView(e, "arquivo comprimido");
      default: {
        const res = await fetchText(e.path);
        if (res.ok) return e.kind === "markdown" ? markdownView(res.data.text) : textView(res.data.text, res.data.truncated);
        if (res.status === 415) return binaryView(e, "não é texto");
        this.toast(`${e.name}: ${res.detail}`);
        return null;
      }
    }
  }

  private explorerButtons(it: Item): void {
    const { back, fwd, up } = it.nav!.parts;
    back.classList.toggle("off", !it.nav!.back.length);
    fwd.classList.toggle("off", !it.nav!.fwd.length);
    up.classList.toggle("off", isRoot(it.nav!.cur.path));
  }

  /** Images, videos and 3D models can leave the window as free holograms. */
  private detach(e: FsEntry, near: Item): void {
    if (!["image", "video", "model"].includes(e.kind)) {
      // text, pdf, audio: a second window, so the first can keep browsing
      void this.openExplorer(e, near.x + 120, near.y + 40);
      return;
    }
    const src = rawUrl(e.path);
    const it = e.kind === "model" ? this.makeModel(src, e.name) : this.makeImage(src, e.name, e.kind === "video");
    // beside the window, on whichever side has more room
    const side = near.x > innerWidth / 2 ? -1 : 1;
    const half = innerWidth * 0.17; // images are at most 32vw wide
    it.x = clamp(near.x + side * ((near.el.offsetWidth * near.scale) / 2 + half + 24), half, innerWidth - half);
    it.y = near.y;
    this.items.push(this.materialize(it));
  }

  /** Open a path from anywhere (the assistant's "open" command). */
  private async openPath(path: string): Promise<void> {
    const res = await fetchStat(path);
    if (!res.ok) return this.toast(`${path}: ${res.detail}`);
    const ex = this.frontExplorer();
    if (ex) {
      await this.explorerGo(ex, res.data);
      ex.anim = { k: "hover", t: 0 };
    } else await this.openExplorer(res.data);
  }

  /** A tap landed on something with data-act inside `it`. */
  private runAction(it: Item, node: HTMLElement): void {
    const act = node.dataset.act;
    const arg = node.dataset.arg;
    if (node.classList.contains("off")) return;
    flash(node);
    const nav = it.nav;
    switch (act) {
      case "close":
        this.killItem(it);
        return;
      case "play": {
        const media = node.querySelector("video, audio") as HTMLMediaElement | null;
        if (media) void (media.paused ? media.play() : media.pause());
        return;
      }
      case "pgup":
      case "pgdn":
        this.pageScroll(it, act === "pgdn" ? 1 : -1);
        return;
    }
    if (!nav) return;
    switch (act) {
      case "back":
      case "fwd":
        void this.explorerBack(it, act === "back" ? -1 : 1);
        break;
      case "up":
        void this.explorerGo(it, dirEntry(parentOf(nav.cur.path)));
        break;
      case "home":
        if (this.home) void this.explorerGo(it, this.home);
        break;
      case "go":
        if (arg) void this.explorerGo(it, dirEntry(arg));
        break;
      case "entry": {
        const e = nav.listing?.entries[Number(arg)];
        if (!e) break;
        if (e.kind === "model") this.detach(e, it); // 3D goes straight to hologram
        else void this.explorerGo(it, e);
        break;
      }
      case "hidden":
        nav.hidden = !nav.hidden;
        void this.explorerShow(it, nav.cur);
        break;
      case "system":
        void openInSystem(nav.cur.path).then((ok) =>
          this.toast(ok ? `a abrir no computador: ${nav.cur.name}` : "o computador não conseguiu abrir isto"),
        );
        break;
      case "detach":
        this.detach(nav.cur, it);
        break;
    }
  }

  /** The tappable element under a point (optionally: only inside `within`). */
  private actionAt(p: Point, within?: Item): HTMLElement | null {
    const node = document.elementFromPoint(p.x, p.y)?.closest<HTMLElement>("[data-act]");
    if (!node || (within && !within.el.contains(node))) return null;
    return node;
  }

  /** Light up the button each finger is over, so you see what a tap will hit. */
  private updateHover(): void {
    const over = new Set<HTMLElement>();
    for (const c of this.cursors.values()) {
      const node = this.actionAt(c);
      if (node) over.add(node);
      c.el.classList.toggle("over", !!node);
    }
    for (const n of this.hot) if (!over.has(n)) n.classList.remove("hot");
    for (const n of over) n.classList.add("hot");
    this.hot = over;
  }

  // ---------------------------------------------------------------- scrolling

  /** The one place a pane's scroll changes: content, and the indicator. */
  private setScroll(it: Item, y: number): void {
    if (!it.body) return;
    const max = maxScroll(it);
    it.scrollY = clamp(y, 0, max);
    it.body.style.transform = `translateY(${-it.scrollY}px)`;
    if (!it.sbar) return;
    it.sbar.hidden = max <= 0;
    if (max <= 0) return;
    const track = it.sbar.clientHeight;
    const view = it.body.parentElement!.clientHeight;
    const thumb = Math.max(40, (track * view) / (view + max));
    const t = it.sbar.firstElementChild as HTMLElement;
    t.style.height = `${thumb}px`;
    t.style.transform = `translateY(${(it.scrollY / max) * (track - thumb)}px)`;
  }

  private pageScroll(it: Item, dir: 1 | -1): void {
    if (!it.body) return;
    const page = it.body.parentElement!.clientHeight * 0.85;
    it.scrollV = 0;
    it.scrollTarget = clamp((it.scrollTarget ?? it.scrollY ?? 0) + dir * page, 0, maxScroll(it));
  }

  // ---------------------------------------------------------------- the assistant's verbs

  /** By title; with `fallback`, otherwise the held / last touched / newest item. */
  private findItem(title?: string, fallback = true): Item | undefined {
    if (title) {
      const t = title.toLowerCase();
      const hit = this.items.find(
        (i) => i.def.title.toLowerCase().includes(t) || (i.def.src ?? "").toLowerCase().includes(t),
      );
      if (hit) return hit;
    }
    if (!fallback) return undefined;
    return (
      this.items.find((i) => i.grabbedBy.length) ??
      this.items.find((i) => i.id === this.lastTouchedId) ??
      this.items[this.items.length - 1]
    );
  }

  /** Materialize at the person's reach. */
  private deliver(it: Item): void {
    it.x = innerWidth * 0.62;
    it.y = innerHeight * 0.46;
    this.materialize(it);
  }

  /** Materialize, then fly into the person's hand (if one is on camera). */
  private give(it: Item): void {
    this.deliver(it);
    const first = this.cursors.keys().next();
    if (!first.done) it.anim = { k: "give", t: 0, cursor: first.value };
  }

  private applyCommands(commands: BoardCommand[]): void {
    for (const c of commands) {
      switch (c.a) {
        case "clear":
          this.items.forEach((it) => this.killItem(it));
          break;
        case "reset":
          void this.loadTrees().then(() => this.spawnStage(0.5, 0.42));
          break;
        case "explode":
        case "assemble": {
          let t = c.title ? this.findItem(c.title) : undefined;
          if (t?.type !== "model") t = this.items.filter((k) => k.type === "model" && k.el.isConnected).pop();
          if (t) {
            t.explode = c.a === "explode" ? 1 : 0;
            this.lastTouchedId = t.id;
          }
          break;
        }
        case "add_img":
        case "hand":
        case "give": {
          if (!c.src) break;
          const it = this.makeMedia(c.src, c.title, c.mode, c.lift);
          if (c.a === "give") this.give(it);
          else if (c.a === "hand") this.deliver(it);
          else this.materialize(it);
          this.items.push(it);
          break;
        }
        case "add_card": {
          if (!c.title) break;
          const it = this.makeCard({ title: c.title, body: c.body ?? "", file: c.file ?? "" });
          if (c.hand) this.deliver(it);
          else {
            // x/y are 0..1 screen fractions, the same convention GET /state reports
            it.x = clamp(typeof c.x === "number" ? c.x : 0.5, 0.08, 0.92) * innerWidth;
            it.y = clamp(typeof c.y === "number" ? c.y : 0.4, 0.08, 0.92) * innerHeight;
            this.materialize(it);
          }
          this.items.push(it);
          if (c.open && it.def.file) void this.openNote(it.def);
          break;
        }
        case "widget":
          this.summonRing();
          break;
        case "scroll_note": {
          const p = this.items.filter((k) => k.type === "panel").pop();
          if (p?.body) {
            const page = p.body.parentElement!.clientHeight * 0.8;
            const from = p.scrollTarget ?? p.scrollY ?? 0;
            p.scrollTarget = c.dir === "top" ? 0 : clamp(from + (c.dir === "up" ? -page : page), 0, maxScroll(p));
          }
          break;
        }
        case "yank": {
          const t = this.findItem(c.title);
          if (t) {
            t.grabbedBy.forEach((i) => this.cursors.get(i)?.el.classList.remove("pinched"));
            t.grabbedBy = [];
            t.el.classList.remove("grabbed");
            t.flying = false;
            t.stretch = null;
            t.anim = { k: "yank", t: 0 };
          }
          break;
        }
        case "hover": {
          const t = this.findItem(c.title);
          if (t) t.anim = { k: "hover", t: 0 };
          break;
        }
        case "present":
          void this.presentCommand(c);
          break;
        case "open":
          if (c.path) void this.openPath(c.path);
          break;
      }
    }
  }

  /** Show-and-tell: find or stage the thing, fly it centre stage, dim the rest. */
  private async presentCommand(c: BoardCommand): Promise<void> {
    // a title nothing on the board has = a new card, not whatever was touched last
    let t = c.title ? this.findItem(c.title, false) : undefined;
    if (!t && c.src) t = this.makeMedia(c.src, c.title, c.mode, c.lift);
    else if (!t && c.title) t = this.makeCard({ title: c.title, body: c.body ?? "", file: c.file ?? "" });
    if (!t) return;
    if (!this.items.includes(t)) {
      t.x = innerWidth * 0.5;
      t.y = innerHeight * 0.44;
      t.el.style.opacity = "0.05";
      this.items.push(t);
    }
    if (c.open && t.def.file) {
      const panel = await this.openNote(t.def);
      this.present(panel ?? t);
    } else this.present(t);
  }

  private present(t: Item): void {
    if (this.presented && this.presented !== t) this.endPresent();
    this.presented = t;
    const w = t.el.offsetWidth || 320;
    const h = t.el.offsetHeight || 220;
    const target = clamp((Math.min(innerWidth, innerHeight) * 0.55) / Math.max(w, h), 1.25, 2.4);
    t.anim = { k: "present", t: 0, x0: t.x, y0: t.y, s0: t.scale, s1: target };
    this.bringToFront(t);
    t.el.classList.add("presented");
    this.items.forEach((k) => k !== t && k.el.isConnected && k.el.classList.add("dimmed"));
  }

  private endPresent(): void {
    if (!this.presented) return;
    this.items.forEach((k) => k.el.classList.remove("dimmed"));
    this.presented.el.classList.remove("presented");
    if (this.presented.anim?.k === "present") this.presented.anim = null;
    this.presented = null;
  }

  // ================================================================ the frame loop

  private frame = (now: number) => {
    if (this.stopped) return;
    // the next frame is booked FIRST: one bad frame (a removed element, a NaN)
    // must not freeze the stage for good, as it did in holo-gestures
    this.schedule();
    try {
      this.frameBody(now);
    } catch (err) {
      if (!this.frameErr) console.warn("stage: frame error", err);
      this.frameErr++;
    }
  };

  private frameBody(now: number): void {
    const dt = Math.min((now - this.lastFrameT) / 1000, 0.05);
    this.lastFrameT = now;

    const video = this.opts.video;
    if (this.landmarker && video.readyState >= 2 && video.currentTime !== this.lastVideoTime) {
      this.lastVideoTime = video.currentTime;
      const result = this.landmarker.detectForVideo(video, now);
      const hands = this.pickHands(result.landmarks, result.handedness);
      const seen = new Set<number>();
      if (this.desktop && hands.length !== 1) this.desktop.release();
      if (this.desktop && !hands.length) this.desktop.reset();
      for (const [id, lms] of hands) {
        seen.add(id);
        this.processHand(id, lms, now, hands.length);
      }
      for (const [id, c] of [...this.cursors]) if (!seen.has(id) && !c.mouse) this.dropCursor(id);
      if (!this.desktop && !this.away) this.detectClap(now);
      if (!this.away) this.detectModeToggle(now);

      this.framesThisSecond++;
      if (now - this.lastFpsT > 1000) {
        this.fps = this.framesThisSecond;
        this.framesThisSecond = 0;
        this.lastFpsT = now;
      }
    }

    this.voice.tick(dt);
    if (this.away) return; // behind the web view: nothing to move or draw

    const mouse = this.cursors.get(MOUSE_ID);
    if (mouse && !mouse.pinched && now - this.mouseT > MOUSE_IDLE_MS) this.dropCursor(MOUSE_ID);

    this.updateHover();
    this.physics(dt);
    this.renderModels();
    this.renderRings();
    this.pushScene(now);
  }

  /**
   * Next frame. requestAnimationFrame stops when the page is hidden, but in
   * desktop mode the stage window is usually BEHIND the apps being driven:
   * then a timer keeps the hands tracked (needs the Chrome flags in
   * Electron flags in electron/main.mjs, or background timers slow to 1/s).
   */
  private schedule(): void {
    if (document.hidden) this.timerId = window.setTimeout(() => this.frame(performance.now()), 16);
    else this.rafId = requestAnimationFrame(this.frame);
  }

  // ---------------------------------------------------------------- voice

  private toggleVoice(): void {
    if (this.talk.status !== "off") return this.talk.toggle();
    if (!this.config.orbs.some((o) => o.kind === "voice")) {
      return this.toast("voz indisponível: a API não tem a voz configurada", 3500);
    }
    if (!this.findRing()) this.summonRing(); // the ring shows who is talking
    this.talk.toggle();
  }

  /**
   * The assistant asked for something during the conversation. The names
   * and arguments are declared in backend/src/assistant/voice.py (TOOLS);
   * whatever this returns is what the model gets back.
   */
  private async runTool(name: string, args: Record<string, unknown>): Promise<unknown> {
    const arg = (k: string) => String(args[k] ?? "").trim();
    switch (name) {
      case "open_path": {
        const res = await fetchStat(arg("path"));
        if (!res.ok) return { error: res.detail };
        await this.openPath(res.data.path);
        return `aberto no ecrã: ${res.data.path}`;
      }
      case "list_folder": {
        const res = await fetchListing(arg("path"), false);
        if (!res.ok) return { error: res.detail };
        const names = res.data.entries.slice(0, 200).map((e) => (e.dir ? `${e.name}/` : e.name));
        return { path: res.data.path, entries: names, more: res.data.entries.length > 200 || res.data.truncated };
      }
      case "read_file": {
        const res = await fetchText(arg("path"));
        if (!res.ok) return { error: res.detail };
        const text = res.data.text.slice(0, 20000);
        return { text, truncated: res.data.truncated || res.data.text.length > text.length };
      }
      case "show_card": {
        // always a new card: an older one with a similar title is not this answer
        const card = this.makeCard({ title: arg("title"), body: arg("body"), file: "" });
        card.x = innerWidth * 0.5;
        card.y = innerHeight * 0.44;
        card.el.style.opacity = "0.05";
        this.items.push(card);
        this.present(card);
        return "mostrado";
      }
      case "clear_screen":
        this.opts.onShow?.(null);
        this.opts.onBrief?.(null);
        this.applyCommands([{ a: "clear" }]);
        this.summonRing();
        return "ecrã limpo";
      case "press_keys":
        return (await sendDesktop([{ t: "keys", keys: arg("keys") }])) ? "feito" : { error: "o computador recusou estas teclas" };
      case "type_text":
        return (await sendDesktop([{ t: "type", text: arg("text") }])) ? "escrito" : { error: "não consegui escrever" };
      case "desktop_mode": {
        const on = !/^n/i.test(arg("on"));
        if (on !== !!this.desktop) await this.toggleDesktop();
        return on === !!this.desktop ? (on ? "modo computador ligado" : "de volta ao palco") : { error: "indisponível" };
      }
      default:
        return { error: `ferramenta desconhecida: ${name}` };
    }
  }

  // ---------------------------------------------------------------- desktop mode

  private async toggleDesktop(): Promise<void> {
    if (this.desktop) return this.exitDesktop();
    const status = await fetchDesktopStatus();
    if (!status?.available) {
      this.toast(`controlo do computador indisponível: ${status?.reason || "o backend não responde"}`, 3500);
      return;
    }
    // let go of whatever the hands held on the stage
    for (const [id, cur] of this.cursors) {
      const held = this.heldBy(id);
      if (held) this.endGrab(held, id, cur);
    }
    this.desktop = new DesktopControl((m, ms) => this.toast(m, ms));
    this.opts.onDesktopMode?.(true);
    this.toast("modo computador: a mão é o rato", 2000);
  }

  private exitDesktop(): void {
    this.desktop?.release();
    this.desktop = null;
    this.opts.onDesktopMode?.(false);
    this.toast("de volta ao palco", 1500);
  }

  /**
   * Both hands open, fingers up, apart and held still ~1s: switch between
   * the stage and desktop mode. Needs no screen: it works while you are
   * looking at other apps.
   */
  private detectModeToggle(now: number): void {
    const hands = [...this.cursors.values()].filter((c) => !c.mouse);
    const still = (c: Cursor) => handSpeed(c.history) < 300;
    const ok =
      hands.length === 2 &&
      hands.every((c) => c.palmOpen && c.handUp > 0.7 && still(c)) &&
      Math.abs(hands[0].wrist.x - hands[1].wrist.x) > innerWidth * 0.3 &&
      !this.items.some((k) => k.grabbedBy.length);
    if (!ok) {
      this.modeHoldT = 0;
      return;
    }
    if (!this.modeHoldT) {
      this.modeHoldT = now;
      this.toast(this.desktop ? "mantém… a voltar ao palco" : "mantém… modo computador", 900);
    }
    if (now - this.modeHoldT > 1000 && now - this.lastModeT > 2500) {
      this.lastModeT = now;
      this.modeHoldT = 0;
      void this.toggleDesktop();
    }
  }

  /** Landmark (0..1 of the camera frame) -> screen px, mirrored, cover-fit. */
  private toScreen = (lm: Landmark): Point => {
    const { videoWidth: vw, videoHeight: vh } = this.opts.video;
    const scale = Math.max(innerWidth / vw, innerHeight / vh);
    const dw = vw * scale;
    const dh = vh * scale;
    return { x: (innerWidth - dw) / 2 + (1 - lm.x) * dw, y: (innerHeight - dh) / 2 + lm.y * dh };
  };

  // ---------------------------------------------------------------- the mouse as a hand

  private mouseCursor(e: MouseEvent): Cursor {
    const cur = this.getCursor(MOUSE_ID);
    cur.mouse = true;
    cur.el.classList.add("mouse");
    const now = performance.now();
    this.mouseT = now;
    cur.x = e.clientX;
    cur.y = e.clientY;
    cur.history.push({ x: cur.x, y: cur.y, t: now });
    if (cur.history.length > 10) cur.history.shift();
    cur.el.style.left = `${cur.x}px`;
    cur.el.style.top = `${cur.y}px`;
    return cur;
  }

  private onMouseMove = (e: MouseEvent) => {
    if (this.desktop || this.away) return; // that is our own hand moving the real cursor
    this.mouseCursor(e);
    this.dragHeld(MOUSE_ID, this.cursors.get(MOUSE_ID)!);
  };

  private onMouseDown = (e: MouseEvent) => {
    if (e.button !== 0 || this.desktop || this.away) return;
    const cur = this.mouseCursor(e);
    cur.pinched = true;
    cur.probKill = false;
    cur.pinchT = cur.lastPinchT = performance.now();
    cur.el.classList.add("pinched");
    this.tryGrab(MOUSE_ID, cur);
  };

  private onMouseUp = (e: MouseEvent) => {
    if (e.button !== 0 || this.desktop || this.away) return;
    const cur = this.mouseCursor(e);
    cur.pinched = false;
    cur.el.classList.remove("pinched");
    const it = this.heldBy(MOUSE_ID);
    if (it) this.endGrab(it, MOUSE_ID, cur);
  };

  private onWheel = (e: WheelEvent) => {
    if (this.desktop || this.away) return;
    const it = this.hitTest({ x: e.clientX, y: e.clientY });
    if (!it?.body) return;
    it.scrollV = 0;
    it.scrollTarget = clamp((it.scrollTarget ?? it.scrollY ?? 0) + e.deltaY, 0, maxScroll(it));
  };

  private getCursor(id: number): Cursor {
    let cur = this.cursors.get(id);
    if (!cur) {
      const elc = el("div", "", "cursor");
      this.opts.cursorLayer.appendChild(elc);
      cur = {
        el: elc,
        x: innerWidth / 2,
        y: innerHeight / 2,
        history: [],
        seen: 0,
        palm: { x: innerWidth / 2, y: innerHeight / 2 },
        peaceN: 0,
        rockN: 0,
        pinched: false,
        pinchT: 0,
        lastPinchT: 0,
        grabT: 0,
        ghost: false,
        probKill: false,
        badRun: 0,
        okEma: 0,
        okPrev: false,
        openPrev: false,
        palmOpen: false,
        softOpen: false,
        lastOpenT: 0,
        lastSoftT: 0,
        handUp: 0,
        wrist: { x: 0, y: 0 },
        mcp: { x: 0, y: 0 },
        scrub: null,
        claw: { phase: 0, pose: 0, lost: 0, targetId: null, litT: 0, readyToasted: false },
        ratioHist: [],
        isClaw: false,
        clawDebug: "",
        clawDebugT: 0,
      };
      this.cursors.set(id, cur);
    }
    return cur;
  }

  private dropCursor(id: number): void {
    const cur = this.cursors.get(id);
    if (!cur) return;
    this.items.forEach((it) => it.grabbedBy.includes(id) && this.endGrab(it, id, cur));
    cur.el.remove();
    this.cursors.delete(id);
  }

  private heldBy(id: number): Item | undefined {
    return this.items.find((k) => k.grabbedBy.includes(id));
  }

  private hitTest(p: Point): Item | null {
    for (let i = this.items.length - 1; i >= 0; i--) {
      const it = this.items[i];
      const r = it.el.getBoundingClientRect();
      if (p.x > r.left - 24 && p.x < r.right + 24 && p.y > r.top - 24 && p.y < r.bottom + 24) return it;
    }
    return null;
  }

  // ---------------------------------------------------------------- which hand is which

  /**
   * What MediaPipe saw -> the real hands, each with the SAME id as last
   * frame. Lessons from holo-gestures, all learned on real cameras:
   *   - tiny "hands" (under 2.5% of the frame) are a face, a lamp, the shirt;
   *   - MediaPipe often reports ONE hand twice: two palms closer than ~1.35
   *     hand sizes are the same hand (but two hands tracked for a while are
   *     allowed close: that's a clap); a second, much smaller and less sure
   *     hand beside a real one is background;
   *   - the order of the hands changes between frames, so ids come from
   *     position: each known hand takes the detection nearest its palm.
   *     Positional ids swapped the hands, and a held window jumped across.
   */
  private pickHands(
    landmarks: Landmark[][],
    handedness: { score: number }[][] | undefined,
  ): [number, Landmark[]][] {
    const span = (l: Landmark[]) => Math.hypot(l[0].x - l[9].x, l[0].y - l[9].y);
    const mid = (l: Landmark[]) => ({ x: (l[0].x + l[9].x) / 2, y: (l[0].y + l[9].y) / 2 });
    let found = landmarks
      .map((lms, i) => ({ lms, score: handedness?.[i]?.[0]?.score ?? 1 }))
      .filter((d) => span(d.lms) >= 0.025)
      .slice(0, 2);

    const known = [...this.cursors.entries()].filter(([, c]) => !c.mouse);
    if (found.length === 2) {
      const [a, b] = found;
      const twoLive = known.length === 2 && known.every(([, c]) => c.seen > 4);
      const big = Math.max(span(a.lms), span(b.lms));
      const d = Math.hypot(mid(a.lms).x - mid(b.lms).x, mid(a.lms).y - mid(b.lms).y);
      if (d < big * (twoLive ? 0.5 : 1.35)) found = [a.score >= b.score ? a : b];
      else {
        const [large, small] = span(a.lms) >= span(b.lms) ? [a, b] : [b, a];
        if (span(small.lms) < span(large.lms) * 0.55 && small.score < 0.9) found = [large];
      }
    }

    const out: [number, Landmark[]][] = [];
    const left = found.map((d) => d.lms);
    const palmOf = (l: Landmark[]) => this.toScreen(mid(l));
    for (const [id, c] of known.sort((p, q) => q[1].seen - p[1].seen)) {
      let best = -1;
      let bestD = 260;
      left.forEach((l, k) => {
        const p = palmOf(l);
        const d = Math.hypot(p.x - c.palm.x, p.y - c.palm.y);
        if (d < bestD) {
          bestD = d;
          best = k;
        }
      });
      if (best >= 0) out.push([id, left.splice(best, 1)[0]]);
    }
    for (const l of left) {
      const free = [0, 1].find((id) => !out.some(([o]) => o === id) && !this.cursors.has(id));
      const spare = free ?? [0, 1].find((id) => !out.some(([o]) => o === id));
      if (spare !== undefined) {
        if (free === undefined) this.dropCursor(spare); // a stale hand's slot, reused fresh
        out.push([spare, l]);
      }
    }
    return out;
  }

  // ---------------------------------------------------------------- one hand

  private processHand(id: number, lms: Landmark[], now: number, handCount: number): void {
    const cur = this.getCursor(id);
    const h = readHand(lms, this.toScreen);
    cur.handUp = h.handUp;
    cur.wrist = h.wrist;
    cur.mcp = h.mcp;
    cur.seen++;
    cur.palm = this.toScreen({ x: (lms[0].x + lms[9].x) / 2, y: (lms[0].y + lms[9].y) / 2 });
    // follow the pinch point through a One Euro filter (pixels): steady when
    // the hand rests, wired to it when it moves fast (values from holo-gestures)
    cur.fx ??= new OneEuro(1.3, 0.009, 2.5);
    cur.fy ??= new OneEuro(1.3, 0.009, 2.5);
    cur.x = cur.fx.filter(h.pinchPoint.x, now);
    cur.y = cur.fy.filter(h.pinchPoint.y, now);
    cur.history.push({ x: cur.x, y: cur.y, t: now });
    if (cur.history.length > 10) cur.history.shift();
    cur.el.style.left = `${cur.x}px`;
    cur.el.style.top = `${cur.y}px`;
    cur.palmOpen = h.extendedFingers >= 4 && h.ratio > 0.8;
    cur.softOpen = h.extendedFingers >= 3 && h.ratio > 0.7;

    this.detectRock(cur, h, now);
    if (this.away) return;

    if (this.desktop) {
      // one hand drives the computer; two hands up = no input (mode switch)
      if (handCount === 1) this.desktop.update(h, lms, now);
      return;
    }

    this.updatePinch(id, cur, h, now);
    cur.el.classList.toggle("pinched", cur.pinched);
    if (!cur.pinched) {
      if (cur.palmOpen || cur.softOpen) cur.lastOpenT = now;
      if (cur.softOpen) cur.lastSoftT = now;
    }

    this.detectPeace(id, cur, h, now);
    this.updateExplodeScrub(id, cur);
    this.updateClaw(id, cur, h, now);
    this.detectSwipe(cur, now);
    this.dragHeld(id, cur);

    if (!this.opts.debug.hidden) {
      this.opts.debug.textContent =
        `fps ${this.fps}\nmãos ${handCount}` +
        `\npinça ${h.ratio.toFixed(2)} ${cur.pinched ? "FECHADA" : "aberta"}` +
        `\npalma ${cur.palmOpen ? "ABERTA" : "-"}${cur.isClaw ? " GARRA" : ""} pull fase ${cur.claw.phase}` +
        `\n${cur.clawDebug}`;
    }
  }

  /**
   * Pinch detection with hysteresis and guards against motion blur:
   * thumb-index close AND the hand shaped like an OK-sign (not a fist).
   */
  private updatePinch(id: number, cur: Cursor, h: HandReading, now: number): void {
    const wasPinched = cur.pinched;
    const holding = this.heldBy(id) !== undefined;

    // the OK-sign signature must hold for a few frames (EMA) or two in a row
    cur.okEma = 0.7 * cur.okEma + 0.3 * (h.pinchSignature ? 1 : 0);
    const okNow = h.pinchSignature && cur.okPrev;
    cur.okPrev = h.pinchSignature;

    // a fast hand must open wider (and for two frames) to count as a release:
    // blur briefly inflates the gap mid-drag
    const speed = handSpeed(cur.history);
    const openRead = h.ratio >= (speed > 800 ? 0.7 : 0.55);
    const releaseOk = speed > 800 ? openRead && cur.openPrev : openRead;
    cur.openPrev = openRead;

    // an impossible palm (aspect > 6) means the tracker is guessing
    const garbage = h.aspect > 6;
    if (garbage) cur.probKill = true;

    cur.pinched = garbage
      ? false
      : wasPinched
        ? !releaseOk
        : h.ratio < (h.aspect < 2.0 ? 0.38 : 0.32) && (okNow || cur.okEma > 0.55 || holding);

    // probation: a fresh pinch must keep its signature through its first
    // 400ms (closing a hand into a fist passes through an OK-sign briefly)
    if (cur.pinched && !wasPinched) {
      cur.badRun = 0;
      cur.probKill = false;
    } else if (cur.pinched && wasPinched && now - cur.pinchT < 400 && speed < 600 && !holding) {
      cur.badRun = h.pinchSignature ? 0 : cur.badRun + 1;
      if (cur.badRun >= 4) {
        cur.pinched = false;
        cur.probKill = true;
      }
    } else cur.badRun = 0;
    if (cur.pinched) cur.lastPinchT = now;

    if (cur.pinched && !wasPinched) {
      cur.pinchT = now;
      // a pinch born mid-sweep (>900px/s) is motion blur: it can't grab
      // until the hand slows down onto its target
      cur.ghost = speed > 900;
      if (!cur.ghost) this.tryGrab(id, cur);
    } else if (cur.pinched && cur.ghost) {
      if (speed < 500 && !holding) {
        cur.ghost = false;
        this.tryGrab(id, cur);
      }
    } else if (!cur.pinched && wasPinched) {
      const it = this.heldBy(id);
      if (it) this.endGrab(it, id, cur);
      cur.scrub = null;
    }
  }

  /** 🤘 held still ~8 frames: the web view <-> the stage (not in the computer mode: that hand is the mouse). */
  private detectRock(cur: Cursor, h: HandReading, now: number): void {
    const rock = isRockPose(h.fingers) && !cur.pinched && !this.desktop;
    cur.rockN = rock && handSpeed(cur.history) < 400 ? cur.rockN + 1 : 0;
    if (cur.rockN !== ROCK_FRAMES || now - this.lastRockT < ROCK_COOLDOWN_MS) return;
    this.lastRockT = now;
    this.opts.onRock?.();
  }

  /** ✌ held still ~8 frames: everything back to the start (like R). */
  private detectPeace(id: number, cur: Cursor, h: HandReading, now: number): void {
    const [index, middle, ring, pinky] = h.fingers;
    const peace = index && middle && !ring && !pinky && h.ratio > 0.5 && !cur.pinched && !this.heldBy(id);
    cur.peaceN = peace && handSpeed(cur.history) < 400 ? cur.peaceN + 1 : 0;
    if (cur.peaceN === 8 && now - this.lastRestoreT > 2500) {
      this.lastRestoreT = now;
      this.endPresent();
      void this.loadTrees().then(() => this.spawnStage());
      this.toast("✌ tudo reposto", 1500);
    }
  }

  private tryGrab(id: number, cur: Cursor): void {
    const it = this.hitTest(cur);
    if (it && it.grabbedBy.length < 2 && !it.grabbedBy.includes(id)) this.beginGrab(it, id, cur);
  }

  /** An empty pinch dragged sideways scrubs the newest model's exploded view. */
  private updateExplodeScrub(id: number, cur: Cursor): void {
    if (!cur.pinched) {
      cur.scrub = null;
      return;
    }
    if (this.heldBy(id)) return;
    if (!cur.scrub) {
      const m = this.items.filter((k) => k.type === "model" && k.explodable && k.el.isConnected).pop();
      cur.scrub = m ? { id: m.id, sx: cur.x, base: m.explode ?? 0, live: false } : { id: null, sx: 0, base: 0, live: false };
      return;
    }
    if (cur.scrub.id == null) return;
    const m = this.items.find((k) => k.id === cur.scrub!.id);
    if (!m?.el.isConnected) return;
    const dx = cur.x - cur.scrub.sx;
    if (!cur.scrub.live && Math.abs(dx) > 30) {
      cur.scrub.live = true;
      cur.scrub.sx = cur.x;
      this.toast((m.explode ?? 0) > 0.5 ? "a montar — arrasta para a esquerda" : "a desmontar — arrasta para a direita", 900);
    }
    // the view is mirrored: the person's rightward hand moves left on screen
    if (cur.scrub.live) m.explode = clamp(cur.scrub.base - (cur.x - cur.scrub.sx) / 340, 0, 1);
  }

  /**
   * The force pull: flash an open hand, form a claw, aim its mouth at a
   * distant item (it lights up and shakes), hold the strain 2s, then snap
   * the claw shut and the item flies into your hand.
   */
  private updateClaw(id: number, cur: Cursor, h: HandReading, now: number): void {
    const fp = cur.claw;
    const holding = this.heldBy(id) !== undefined;
    const claw = isClawPose(h, fp.phase > 0 || cur.isClaw);
    cur.isClaw = claw;

    // snap = thumb-index gap collapsing: deep, or a fast plunge
    cur.ratioHist.push([now, h.ratio]);
    while (cur.ratioHist.length && now - cur.ratioHist[0][0] > 400) cur.ratioHist.shift();
    let recentPeak = 0;
    for (const [t, r] of cur.ratioHist) if (now - t <= 280 && r > recentPeak) recentPeak = r;
    const snap = h.ratio < 0.34 || (h.ratio < 0.48 && recentPeak - h.ratio > 0.22);

    if (now - cur.clawDebugT > 400) {
      cur.clawDebugT = now;
      const [c8, c12, c16, c20] = h.curls;
      cur.clawDebug =
        `r:${h.ratio.toFixed(2)} c:${c8.toFixed(2)}/${c12.toFixed(2)}/${c16.toFixed(2)}/${c20.toFixed(2)} ` +
        `s:${h.spread.toFixed(2)} a:${h.aspect.toFixed(2)}`;
    }

    const unlight = () => {
      const t = this.items.find((k) => k.id === fp.targetId);
      if (t && !t.grabbedBy.length) t.jx = t.jy = t.hch = 0;
      fp.targetId = null;
    };

    // a tracking hiccup decays the streak instead of zeroing it
    fp.pose = claw ? fp.pose + 1 : Math.max(0, fp.pose - 5);

    if (fp.phase === 0) {
      // a claw is a MOVEMENT: it only arms when formed from an open hand
      // within the last 0.9s and held ~half a second
      const fromOpen = now - cur.lastOpenT < 900;
      if (!holding && fp.pose >= 14 && !this.hitTest(cur) && fromOpen) {
        Object.assign(fp, { phase: 1, lost: 0, targetId: null });
      } else if (fp.pose === 20 && !holding && !fromOpen) {
        this.toast("garra ignorada — abre a mão primeiro, depois faz a garra", 1300);
      }
      return;
    }

    if (claw) fp.lost = 0;
    else if (!fp.lost) fp.lost = now;

    if (holding || (fp.lost && !snap && now - fp.lost > 300)) {
      unlight();
      fp.phase = 0;
    } else if (snap && fp.targetId != null) {
      // nothing moves until it has strained for 2 full seconds
      const ready = now - fp.litT >= 2000;
      const t = this.items.find((k) => k.id === fp.targetId);
      unlight();
      fp.phase = 0;
      if (!ready) this.toast("cedo demais — deixa-o tremer 2 segundos", 900);
      else if (t && !t.grabbedBy.length && t.el.isConnected) {
        t.hch = 0.6;
        t.anim = { k: "pull", t: 0, x0: t.x, y0: t.y, cursor: id };
      }
    } else if (claw) {
      // aim along the claw mouth's normal (perpendicular to thumb-index,
      // pointing away from the palm), in a narrow cone
      let dx = -(h.indexTip.y - h.thumbTip.y);
      let dy = h.indexTip.x - h.thumbTip.x;
      if (dx * (cur.x - h.palmCenter.x) + dy * (cur.y - h.palmCenter.y) < 0) {
        dx = -dx;
        dy = -dy;
      }
      const len = Math.hypot(dx, dy) || 1;
      dx /= len;
      dy /= len;
      let best: Item | null = null;
      let bestScore = Infinity;
      for (const t of this.items) {
        if (!t.el.isConnected || t.grabbedBy.length || t.type === "orb" || isPane(t)) continue;
        const vx = t.x - cur.x;
        const vy = t.y - cur.y;
        if (Math.hypot(vx, vy) < 160) continue; // close enough to just pinch
        const along = vx * dx + vy * dy;
        if (along <= 0) continue;
        const off = Math.abs(vx * dy - vy * dx);
        if (off > along * 0.25) continue;
        if (off < bestScore) {
          bestScore = off;
          best = t;
        }
      }
      if (best && best.id !== fp.targetId) {
        unlight();
        Object.assign(fp, { targetId: best.id, litT: now, readyToasted: false });
        best.flying = false;
        best.anim = null;
        const name = best.def.title || (best.def.src ?? best.type).split("/").pop();
        this.toast(`a mirar: ${name} — mantém a tensão`, 900);
      } else if (!best && fp.targetId != null) {
        unlight();
      }
      const lit = this.items.find((k) => k.id === fp.targetId);
      if (lit) {
        const strain = Math.min(1, (now - fp.litT) / 4000); // shake ramps over 4s
        const amp = 4 + strain * 40;
        lit.jx = (Math.random() - 0.5) * amp;
        lit.jy = (Math.random() - 0.5) * amp;
        lit.hch = 0.35 + strain * 0.65;
        if (!fp.readyToasted && now - fp.litT >= 2000) {
          fp.readyToasted = true;
          this.toast("está a ceder — FECHA a garra para o puxar", 1100);
        }
      }
    }
  }

  /**
   * Swipe = an OPEN hand (no pinch) sweeping fast across a window, the way
   * you'd brush a page aside. Sideways on an explorer: right = back, left =
   * forward. Up / down on any window: next / previous page (the content
   * follows the hand). It must START over the window, so waving elsewhere
   * or dropping your hand to rest does nothing.
   */
  private detectSwipe(cur: Cursor, now: number): void {
    if (cur.pinched || !cur.palmOpen || now - this.lastSwipeT < SWIPE_COOLDOWN_MS || now - cur.lastPinchT < 400) return;
    const start = cur.history.find((s) => now - s.t <= SWIPE_WINDOW_MS);
    if (!start) return;
    const dx = cur.x - start.x;
    const dy = cur.y - start.y;
    const dt = (now - start.t) / 1000;
    const sideways = Math.abs(dx) > SWIPE_MIN_PX && Math.abs(dx) > 2 * Math.abs(dy);
    const vertical = Math.abs(dy) > SWIPE_MIN_PX && Math.abs(dy) > 2 * Math.abs(dx);
    if (dt <= 0 || !(sideways || vertical) || Math.hypot(dx, dy) / dt < SWIPE_SPEED) return;
    const pane = this.hitTest(start);
    if (!pane || !isPane(pane)) return;

    this.lastSwipeT = now;
    if (sideways && pane.type === "explorer") {
      const back = dx > 0;
      this.toast(back ? "◀ voltar" : "avançar ▶", 700);
      void this.explorerBack(pane, back ? -1 : 1);
    } else if (vertical) {
      this.pageScroll(pane, dy < 0 ? 1 : -1);
    }
  }

  /** Move / scroll / rotate / stretch whatever this hand is holding. */
  private dragHeld(id: number, cur: Cursor): void {
    const held = this.heldBy(id);
    if (!held) return;
    const now = performance.now();

    if (held.mode === "stretch" && held.stretch && held.grabbedBy.length === 2) {
      const a = this.cursors.get(held.grabbedBy[0])!;
      const b = this.cursors.get(held.grabbedBy[1])!;
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      held.scale = clamp(held.stretch.s0 * (Math.max(1, d) / held.stretch.d0), 0.12, 12);
      // SQUEEZE: crushed to under ~half its size between both hands = "give me the gist"
      if (canSummarize(held) && held.scale < held.stretch.s0 * 0.55) return this.squeeze(held);
      held.stretchT = now;
      held.x = (a.x + b.x) / 2;
      held.y = (a.y + b.y) / 2;
      return;
    }
    if (held.grabbedBy[0] !== id) return; // only the first hand drives one-hand modes

    if (held.mode === "scroll") {
      // the content follows the finger (moving the window is the title bar's job)
      this.setScroll(held, (held.scroll0 ?? 0) - (cur.y - (held.grabY0 ?? cur.y)) * 1.4);
    } else if (held.mode === "rotate") {
      // hand X turns yaw, hand Y tilts pitch; flat UI clamps before text mirrors
      const ROT = 0.012;
      let ry = (held.rot0y ?? 0) + (cur.x - held.grabX0!) * ROT;
      if (held.type !== "model") ry = clamp(ry, -1.2, 1.2);
      held.ry = ry;
      held.rx = clamp((held.rot0x ?? 0) + (cur.y - held.grabY0!) * ROT, -1.2, 1.2);
      if (held.type === "model" && cur.history.length >= 2) {
        const a = cur.history[0];
        const b = cur.history[cur.history.length - 1];
        const dt = (b.t - a.t) / 1000;
        held.rvy = dt > 0 ? ((b.x - a.x) / dt) * ROT : 0; // released spin momentum
      }
    } else if (held.mode === "move") {
      held.x = cur.x + held.ox;
      held.y = cur.y + held.oy;
      // hold genuinely still (45px) for ~1s = latch into 3D rotate
      if (Math.hypot(cur.x - held.holdX!, cur.y - held.holdY!) > 45) {
        Object.assign(held, { holdX: cur.x, holdY: cur.y, holdT: now, hch: 0 });
      } else {
        held.hch = Math.min((now - held.holdT!) / HOLD_TO_ROTATE_MS, 1);
        if (held.hch >= 1) {
          Object.assign(held, {
            mode: "rotate",
            rot0x: held.rx ?? 0,
            rot0y: held.ry ?? 0,
            grabX0: cur.x,
            grabY0: cur.y,
            rvy: 0,
            hch: 0.6,
          });
          this.toast(held.type === "model" ? "modo rodar — move a mão para o girar" : "rotação 3D — move a mão para o girar", 1400);
        }
      }
    }
  }

  // ---------------------------------------------------------------- grab / release

  private beginGrab(it: Item, id: number, cur: Cursor): void {
    it.flying = false;
    it.scrollV = 0; // catching a scrolling pane stops it
    it.scrollTarget = null;
    it.anim = null; // a grab beats any animation
    it.grabbedBy.push(id);
    this.lastTouchedId = it.id;
    cur.grabT = performance.now();
    it.el.classList.add("grabbed");
    this.bringToFront(it);

    if (it.grabbedBy.length === 1) {
      it.ox = it.x - cur.x;
      it.oy = it.y - cur.y;
      Object.assign(it, { tapX: cur.x, tapY: cur.y, holdX: cur.x, holdY: cur.y, holdT: performance.now() });
      if (it.type === "orb") {
        it.mode = "pinned"; // orbs are tap targets, they never move
      } else if (isPane(it)) {
        // pinch the title bar = move; below it = scroll (taps hit buttons and rows)
        const bar = it.el.querySelector(".bar")?.getBoundingClientRect();
        it.barGrab = !!bar && contains(bar, cur);
        it.mode = it.barGrab ? "move" : "scroll";
        if (!it.barGrab) {
          it.scroll0 = it.scrollY ?? 0;
          it.grabY0 = cur.y;
        }
      } else {
        it.mode = "move";
      }
    } else if (it.grabbedBy.length === 2 && it.mode !== "pinned") {
      // two hands = scale
      const a = this.cursors.get(it.grabbedBy[0])!;
      const b = this.cursors.get(it.grabbedBy[1])!;
      // floored: a duplicate hand on top of its twin gives d0 = 0, and 0/0 = NaN parks the item in a corner
      it.stretch = { d0: Math.max(40, Math.hypot(a.x - b.x, a.y - b.y)), s0: it.scale };
      it.mode = "stretch";
    }
  }

  /** A squeezed item lets go, springs back to size, and gets summarized. */
  private squeeze(it: Item): void {
    it.scale = it.stretch?.s0 ?? 1;
    it.stretch = null;
    it.mode = "move";
    it.grabbedBy = [];
    it.el.classList.remove("grabbed");
    it.anim = { k: "hover", t: 0 };
    void this.summarize(it);
  }

  /** The text behind an item, for the assistant to summarize. */
  private async itemText(it: Item): Promise<{ title: string; text: string } | { error: string }> {
    const nav = it.nav;
    if (nav && !nav.cur.dir) {
      const res = await fetchText(nav.cur.path);
      return res.ok ? { title: nav.cur.name, text: res.data.text } : { error: `${nav.cur.name}: ${res.detail}` };
    }
    if (nav) {
      const names = (nav.listing?.entries ?? []).map((e) => (e.dir ? `${e.name}/` : e.name));
      return { title: nav.cur.name || nav.cur.path, text: `Pasta ${nav.cur.path}, contém:\n${names.join("\n")}` };
    }
    const title = it.def.title || "isto";
    if (it.def.file) {
      const text = await fetchNote(it.def.file);
      if (text) return { title, text };
    }
    const text = it.body?.innerText || [it.def.title, it.def.body].filter(Boolean).join("\n");
    return text.trim() ? { title, text } : { error: "não há texto para resumir" };
  }

  /** Squeeze (or key Z): the assistant gives the gist, out loud and on a card. */
  private async summarize(it: Item): Promise<void> {
    if (!canSummarize(it)) return this.toast("só cartões, notas e ficheiros de texto se resumem", 1800);
    if (!this.config.orbs.some((o) => o.kind === "voice")) {
      return this.toast("resumo indisponível: a API não tem a voz configurada", 3000);
    }
    const got = await this.itemText(it);
    if ("error" in got) return this.toast(got.error, 2500);
    this.toast(`✊ a resumir: ${got.title}`, 1500);
    const prompt =
      `O utilizador espremeu "${got.title}" entre as mãos: quer o essencial. ` +
      "Diz o resumo em 2 ou 3 frases curtas e mostra-o com show_card " +
      "(título curto, corpo com 3 tópicos de uma linha). Não leias o texto em voz alta. " +
      `Conteúdo:\n${got.text.slice(0, 20000)}`;
    if (this.talk.status === "off" && !this.findRing()) this.summonRing();
    this.talk.summarize(prompt, `✊ resume: ${got.title}`);
  }

  private endGrab(it: Item, id: number, cur: Cursor): void {
    it.grabbedBy = it.grabbedBy.filter((k) => k !== id);
    const now = performance.now();

    if (it.grabbedBy.length === 1) {
      // back to one hand: carry it from where it is
      it.stretch = null;
      const rest = this.cursors.get(it.grabbedBy[0]);
      if (rest) {
        Object.assign(it, { ox: it.x - rest.x, oy: it.y - rest.y, mode: "move", holdX: rest.x, holdY: rest.y, holdT: now });
      }
      return;
    }
    if (it.grabbedBy.length) return;

    it.el.classList.remove("grabbed");
    it.stretch = null;
    it.hch = 0;
    const gripMs = now - cur.grabT;
    const travel = Math.hypot(cur.x - (it.tapX ?? cur.x), cur.y - (it.tapY ?? cur.y));
    const isTap = gripMs < TAP_MS && travel < TAP_TRAVEL;
    const quickTap = gripMs < 300 && travel < 26;
    const freshPull = now - (it.pullT ?? 0) < 800 || cur.probKill; // a just-caught item can't be tapped away

    if (isPane(it)) {
      const target = isTap && !cur.probKill ? this.actionAt(cur, it) : null;
      if (target) this.runAction(it, target);
      else if (isTap && it.type === "browser" && it.mode === "scroll") this.tapBrowserRow(it, cur);
      else if (it.mode === "scroll" && !isTap) {
        // a scroll flick keeps going and slows down, like a phone
        const v = recentVelocity(cur.history, 150);
        if (Math.abs(v.y) > 250) it.scrollV = -v.y * 1.4;
      }
      it.barGrab = false;
    }
    if (it.type === "card" && it.def.file && !freshPull && quickTap) void this.openNote(it.def);
    if ((it.type === "img" || it.type === "model") && !freshPull && !it.flying && quickTap) this.killItem(it);
    if (isTap && it.type === "widget" && it.mode === "move") {
      const rc = this.rings.get(it.id);
      if (rc) rc.tapT = Date.now() / 1000;
      this.toggleOrbs(it);
    } else if (isTap && it.type === "orb" && it.def.orb != null) {
      // the orbs step aside for the window they open (a ring tap brings them back)
      this.items.filter((o) => o.type === "orb").forEach((o) => this.killItem(o));
      if (it.def.orb === "desktop") void this.toggleDesktop();
      else if (it.def.orb === "voice") this.toggleVoice();
      else if (it.def.orb === "files") this.toggleExplorer(it.x);
      else void this.toggleBrowser(it.def.orb, it.x, it.y);
    }

    this.maybeFling(it, cur, gripMs, now);
  }

  /** A real flick (fast, still moving at release) throws the item. */
  private maybeFling(it: Item, cur: Cursor, gripMs: number, now: number): void {
    const h = cur.history;
    // short grips are blur ghosts, and a two-hand stretch ends fast: neither throws
    if (h.length < 2 || gripMs < 120 || now - (it.stretchT ?? 0) <= 700) return;
    const tEnd = h[h.length - 1].t;
    let vx = 0;
    let vy = 0;
    let peak = 0;
    for (let k = 0; k + 1 < h.length; k++) {
      const a = h[k];
      const b = h[Math.min(k + 2, h.length - 1)];
      if (a.t < tEnd - 220 || b.t <= a.t) continue;
      const dt = (b.t - a.t) / 1000;
      const sx = (b.x - a.x) / dt;
      const sy = (b.y - a.y) / dt;
      const s = Math.hypot(sx, sy);
      if (s > peak) [peak, vx, vy] = [s, sx, sy];
    }
    const la = h[Math.max(0, h.length - 3)];
    const lb = h[h.length - 1];
    const ldt = (lb.t - la.t) / 1000;
    const lastSpeed = ldt > 0 ? Math.hypot(lb.x - la.x, lb.y - la.y) / ldt : 0;
    if (peak <= 1300 || lastSpeed <= peak * 0.4) return; // a drag that stopped, not a throw

    const noFling =
      (it.type === "model" && it.mode === "rotate") || (it.type === "widget" && it.mode !== "move") || it.mode === "pinned";
    // while scrolling a pane, only a clearly horizontal flick throws it
    const scrollingPane = isPane(it) && it.mode === "scroll";
    if (noFling || (scrollingPane && Math.abs(vx) <= Math.abs(vy) * 1.2)) return;
    Object.assign(it, { vx, vy, flying: true });
  }

  // ---------------------------------------------------------------- clap

  /**
   * Clap = both palms meet, fingers up, after being apart in the last 0.8s.
   * Resets the board with the ring centre stage.
   */
  private detectClap(now: number): void {
    const fire = () => {
      void this.loadTrees().then(() => this.spawnStage(0.5, 0.42));
      this.lastClapT = now;
      this.clapHistory = [];
      this.toast("palmas — anel ao centro", 900);
    };
    const cooled = now - this.lastClapT > 1500;
    const hands = [...this.cursors.values()].filter((c) => !c.mouse);
    const W = innerWidth;

    if (hands.length === 2) {
      const [A, B] = hands;
      const recentPinch = A.pinched || B.pinched || now - Math.max(A.lastPinchT, B.lastPinchT) < 800;
      if (this.items.some((k) => k.grabbedBy.length) || recentPinch) {
        this.clapHistory = [];
        return;
      }
      const wrists = Math.hypot(A.wrist.x - B.wrist.x, A.wrist.y - B.wrist.y);
      const knuckles = Math.hypot(A.mcp.x - B.mcp.x, A.mcp.y - B.mcp.y);
      const open = (c: Cursor) => c.softOpen || now - c.lastSoftT < 250;
      const bothOpen = open(A) && open(B);
      const bothUp = A.handUp > 0.85 && B.handUp > 0.85;
      this.clapHistory.push({ t: now, wrists, qualified: bothOpen && bothUp });
      while (this.clapHistory.length && now - this.clapHistory[0].t > 900) this.clapHistory.shift();
      const wasApart = this.clapHistory.some((s) => now - s.t <= 800 && s.wrists > W * 0.18);
      if (wrists < W * 0.11 && knuckles < W * 0.09 && bothUp && bothOpen && wasApart && cooled) fire();
    } else if (this.clapHistory.length) {
      // palms merged into one detection at contact
      const last = this.clapHistory[this.clapHistory.length - 1];
      const wasApart = this.clapHistory.some((s) => last.t - s.t <= 800 && s.wrists > W * 0.18);
      if (now - last.t < 200 && last.qualified && last.wrists < W * 0.16 && wasApart && cooled) fire();
      else this.clapHistory = [];
    }
  }

  // ================================================================ physics & drawing

  private physics(dt: number): void {
    this.items = this.items.filter((it) => it.el.isConnected || it.flying);

    // orbs stay at a fixed distance from the ring's edge, wherever it goes
    const ring = this.findRing();
    for (const o of this.items) {
      if (o.type !== "orb" || !o.el.isConnected) continue;
      if (!ring) {
        this.killItem(o);
        continue;
      }
      const R = 200 * ring.scale + 130;
      const tx = clamp(ring.x + o.def.orbSide! * Math.cos(o.def.orbAngle!) * R, 90, innerWidth - 90);
      const ty = clamp(ring.y + Math.sin(o.def.orbAngle!) * R, 90, innerHeight - 90);
      const k = Math.min(1, dt * 10);
      o.x += (tx - o.x) * k;
      o.y += (ty - o.y) * k;
    }

    // the spotlight ends when the item is grabbed or leaves
    if (this.presented && (!this.presented.el.isConnected || this.presented.grabbedBy.length)) this.endPresent();

    for (const it of this.items) {
      this.animate(it, dt);

      if (it.scrollTarget != null && it.body) {
        const y = it.scrollY ?? 0;
        const done = Math.abs(it.scrollTarget - y) < 1;
        this.setScroll(it, done ? it.scrollTarget : y + (it.scrollTarget - y) * Math.min(1, dt * 8));
        if (done) it.scrollTarget = null;
      } else if (it.scrollV && it.body && !it.grabbedBy.length) {
        const before = it.scrollY ?? 0;
        this.setScroll(it, before + it.scrollV * dt);
        it.scrollV *= Math.pow(0.04, dt); // friction: a flick coasts ~1s
        if (Math.abs(it.scrollV) < 20 || it.scrollY === before) it.scrollV = 0;
      }

      if (it.flying) {
        it.x += it.vx * dt;
        it.y += it.vy * dt;
        it.vx *= 0.98;
        it.vy *= 0.98;
        if (it.x < -600 || it.x > innerWidth + 600 || it.y < -600 || it.y > innerHeight + 600) {
          it.el.style.opacity = "0";
          it.flying = false;
          window.setTimeout(() => it.el.remove(), 300);
        }
      }

      // models idle-spin slowly; released spin momentum decays into it
      if (it.type === "model" && !(it.grabbedBy.length && (it.mode === "rotate" || it.mode === "stretch"))) {
        it.rvy = (it.rvy ?? 0) * Math.pow(0.15, dt);
        it.ry = (it.ry ?? 0) + (it.rvy + 0.12) * dt;
      }

      it.el.style.setProperty("--ch", String(it.hch ?? 0));
      const w = it.el.offsetWidth;
      const h = it.el.offsetHeight;
      // models rotate inside their own WebGL scene; everything else in CSS 3D
      const rot =
        it.type !== "model" && (it.rx || it.ry || it.rz)
          ? ` rotateX(${it.rx ?? 0}rad) rotateY(${it.ry ?? 0}rad) rotateZ(${it.rz ?? 0}rad)`
          : "";
      it.el.style.transform =
        `translate(${it.x - w / 2 + (it.jx ?? 0)}px, ${it.y - h / 2 + (it.jy ?? 0)}px)` +
        `${rot} scale(${it.scale * (it.hs ?? 1) * (it.inS ?? 1)})`;
    }
  }

  private animate(it: Item, dt: number): void {
    const a = it.anim;
    if (!a) return;
    a.t += dt;
    const flat = it.type !== "model"; // models turn inside WebGL, not in CSS

    switch (a.k) {
      case "in": {
        // materialize: back-eased bloom with a slight 3D turn-in
        const p = clamp((a.t - (a.delay ?? 0)) / 0.5, 0, 1);
        const c1 = 1.30158;
        const e = 1 + (c1 + 1) * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
        it.inS = 0.5 + 0.5 * e;
        if (flat) it.ry = -0.35 * (1 - e);
        it.el.style.opacity = String(0.05 + 0.95 * p);
        if (p >= 1) {
          it.anim = null;
          it.inS = 1;
          it.el.style.opacity = "";
          if (flat) it.ry = 0;
        }
        break;
      }
      case "out": {
        const p = Math.min(a.t / 0.35, 1);
        it.inS = 1 - 0.7 * p * p;
        it.el.style.opacity = String(1 - p);
        if (p >= 1) {
          it.anim = null;
          it.el.remove();
          const ms = this.models.get(it.id);
          if (ms) {
            disposeModel(ms);
            this.models.delete(it.id);
          }
        }
        break;
      }
      case "yank": {
        // a grip-fight shake, then ripped away off screen
        if (a.t < 0.18) {
          it.jx = (Math.random() - 0.5) * 14;
          it.jy = (Math.random() - 0.5) * 14;
        } else {
          it.jx = it.jy = 0;
          it.x -= 2800 * dt;
          it.el.style.opacity = String(Math.max(0, 1 - (a.t - 0.18) / 0.45));
          if (it.x < -500) {
            it.anim = null;
            it.el.remove();
          }
        }
        break;
      }
      case "hover": {
        it.hch = 0.45 + 0.35 * Math.sin(a.t * 10);
        it.hs = 1 + 0.05 * Math.sin(a.t * 6);
        if (a.t > 2.2) {
          it.anim = null;
          it.hs = 1;
          it.hch = 0;
        }
        break;
      }
      case "present": {
        const e = 1 - Math.pow(1 - Math.min(a.t / 0.45, 1), 3);
        it.x = a.x0 + (innerWidth * 0.5 - a.x0) * e;
        it.y = a.y0 + (innerHeight * 0.44 - a.y0) * e;
        it.scale = a.s0 + (a.s1 - a.s0) * e;
        it.el.style.opacity = "";
        if (e >= 1) it.anim = null;
        break;
      }
      case "give": {
        const p = Math.min(a.t / 0.3, 1);
        const e = 1 - Math.pow(1 - p, 3);
        it.inS = 0.5 + 0.5 * e;
        it.el.style.opacity = String(0.05 + 0.95 * p);
        if (flat) it.ry = -0.35 * (1 - e);
        if (p >= 1) {
          if (flat) it.ry = 0;
          it.el.style.opacity = "1";
          // hand gone mid-bloom: just stay at the reach
          it.anim = this.cursors.has(a.cursor) ? { k: "pull", t: 0, x0: it.x, y0: it.y, cursor: a.cursor } : null;
        }
        break;
      }
      case "pull": {
        // the force-pull flight: accelerating, with a slight arc, into the hand
        const p = Math.min(a.t / 0.32, 1);
        const cc = this.cursors.get(a.cursor);
        const dx = (cc ? cc.x : a.x0) - a.x0;
        const dy = (cc ? cc.y : a.y0) - a.y0;
        const d = Math.hypot(dx, dy) || 1;
        const bow = Math.sin(Math.PI * p) * Math.min(90, d * 0.12);
        it.x = a.x0 + dx * p * p - (dy / d) * bow;
        it.y = a.y0 + dy * p * p + (dx / d) * bow;
        if (p >= 1) {
          it.anim = null;
          it.hch = 0;
          if (cc) {
            // caught, and held
            const now = performance.now();
            Object.assign(it, { grabbedBy: [a.cursor], pullT: now, mode: "move", ox: 0, oy: 0, holdX: cc.x, holdY: cc.y, holdT: now });
            cc.grabT = now;
            it.el.classList.add("grabbed");
            this.bringToFront(it);
          }
        }
        break;
      }
    }
  }

  private renderModels(): void {
    for (const [id, ms] of this.models) {
      const it = this.items.find((k) => k.id === id);
      if (!it?.el.isConnected) {
        disposeModel(ms);
        this.models.delete(id);
        continue;
      }
      renderModel(ms, {
        rx: it.rx ?? 0,
        ry: it.ry ?? 0,
        rz: it.rz ?? 0,
        explode: it.explode ?? 0,
        scale: it.scale,
        held: it.grabbedBy.length > 0,
      });
    }
  }

  private renderRings(): void {
    for (const [id, rc] of this.rings) {
      const it = this.items.find((k) => k.id === id);
      if (!rc.canvas.isConnected || !it) {
        this.rings.delete(id);
        continue;
      }
      drawRing(rc, this.voice, this.config.name, it.scale, it.grabbedBy.length > 0);
    }
  }
}

// ================================================================ small helpers

const KIND_LABEL: Record<string, string> = {
  image: "imagem",
  video: "vídeo",
  audio: "áudio",
  pdf: "PDF",
  model: "modelo 3D",
  markdown: "markdown",
  text: "texto",
  archive: "arquivo",
  other: "ficheiro",
};

/** Windows you read and scroll: notes, folder trees, file explorers. */
/** Things with text behind them (not images, 3D models or the ring). */
function canSummarize(it: Item): boolean {
  return it.type === "card" || it.type === "panel" || it.type === "explorer";
}

function isPane(it: Item): boolean {
  return it.type === "panel" || it.type === "browser" || it.type === "explorer";
}

function dirEntry(path: string): FsEntry {
  return { name: baseName(path), path, dir: true, kind: "dir", size: null, mtime: null };
}

/**
 * Hand velocity (px/s) over the last `ms` of its history. On a slow frame
 * rate the window may hold a single sample: then the one before it counts.
 */
function recentVelocity(history: { x: number; y: number; t: number }[], ms: number): Point {
  const last = history[history.length - 1];
  if (!last) return { x: 0, y: 0 };
  const earlier = history.filter((s) => s.t < last.t && last.t - s.t <= ms * 2.5);
  const first = earlier.find((s) => last.t - s.t <= ms) ?? earlier[earlier.length - 1];
  if (!first) return { x: 0, y: 0 };
  const dt = (last.t - first.t) / 1000;
  return { x: (last.x - first.x) / dt, y: (last.y - first.y) / dt };
}

function flash(node: HTMLElement): void {
  node.classList.remove("flash");
  void node.offsetWidth; // restart the CSS animation
  node.classList.add("flash");
  window.setTimeout(() => node.classList.remove("flash"), 700);
}

function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}

function contains(r: DOMRect, p: Point): boolean {
  return p.x >= r.left && p.x <= r.right && p.y >= r.top && p.y <= r.bottom;
}

function maxScroll(it: Item): number {
  if (!it.body) return 0;
  return Math.max(0, it.body.offsetHeight - it.body.parentElement!.clientHeight + 40);
}

function countTree<T extends { dirs: T[] }>(tree: T | null, leaves: (t: T) => number) {
  let dirs = 0;
  let total = 0;
  const walk = (t: T) => {
    dirs += t.dirs.length;
    total += leaves(t);
    t.dirs.forEach(walk);
  };
  if (tree) walk(tree);
  return { dirs, leaves: total };
}

function flashRow(container: HTMLElement, index: number): void {
  const row = container.querySelector(`.brow[data-i="${index}"]`);
  if (!row) return;
  row.classList.remove("flash");
  void (row as HTMLElement).offsetWidth; // restart the CSS animation
  row.classList.add("flash");
  window.setTimeout(() => row.classList.remove("flash"), 700);
}

/** Minimal, safe markdown: headings and **bold**, built as DOM nodes (never innerHTML). */
function renderNote(text: string): Node[] {
  const nodes: Node[] = [];
  text.split("\n").forEach((line, i) => {
    if (i > 0) nodes.push(document.createTextNode("\n"));
    if (/^#{1,6} /.test(line)) {
      nodes.push(el("span", line.replace(/^#+ /, ""), "h"));
      return;
    }
    line.split(/\*\*([^*]+)\*\*/g).forEach((part, j) => {
      if (part) nodes.push(j % 2 ? el("b", part) : document.createTextNode(part));
    });
  });
  return nodes;
}
