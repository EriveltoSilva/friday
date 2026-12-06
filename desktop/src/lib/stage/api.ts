/**
 * Client for the assistant backend.
 *
 * Every call goes through `/api/*`, which next.config.ts rewrites to the
 * FastAPI backend, so the browser only ever talks to its own origin.
 * Reads fail soft (null / empty): the stage keeps running without a backend.
 */

export const API_BASE = "/api";

export type OrbKind = "notes" | "media" | "files" | "desktop" | "voice";

export interface StageConfig {
  name: string;
  orbs: { title: string; kind: OrbKind }[];
}

export interface NotesTree {
  name: string;
  notes: { title: string; file: string }[];
  dirs: NotesTree[];
}

export interface PropsTree {
  name: string;
  items: string[]; // paths relative to the media folder
  dirs: PropsTree[];
}

export type PresenceState = "idle" | "listening" | "thinking" | "speaking";

export interface Presence {
  state: PresenceState;
  mood: string;
  wave: number[] | null;
}

/** A command the assistant (or any script) sent to the board via POST /cmd. */
export interface BoardCommand {
  a: string;
  title?: string;
  body?: string;
  file?: string;
  src?: string;
  mode?: "holo" | "solid";
  lift?: number;
  x?: number;
  y?: number;
  hand?: boolean | number;
  open?: boolean | number;
  w?: string;
  dir?: "up" | "down" | "top";
  path?: string; // "open": a folder or file anywhere on the computer
}

// ---------------------------------------------------------------- the file explorer

export type FsKind =
  | "dir" | "image" | "video" | "audio" | "pdf" | "model" | "markdown" | "text" | "archive" | "other";

export interface FsEntry {
  name: string;
  path: string; // absolute
  dir: boolean;
  kind: FsKind;
  size: number | null;
  mtime: number | null; // unix seconds
}

export interface FsListing {
  path: string;
  name: string;
  parent: string | null;
  entries: FsEntry[];
  hidden: number; // dot-files left out
  truncated: boolean;
}

export interface FsPlace {
  title: string;
  path: string;
}

/** A failed read says why, so the UI can tell "no permission" from "binary". */
export type Loaded<T> = { ok: true; data: T } | { ok: false; status: number; detail: string };

async function load<T>(path: string, read: (r: Response) => Promise<T>): Promise<Loaded<T>> {
  try {
    const res = await fetch(API_BASE + path, { cache: "no-store" });
    if (res.ok) return { ok: true, data: await read(res) };
    const body = await res.json().catch(() => null);
    return { ok: false, status: res.status, detail: body?.detail ?? res.statusText };
  } catch {
    return { ok: false, status: 0, detail: "o backend não responde" };
  }
}

const q = (path: string) => encodeURIComponent(path);

/**
 * This computer's files. Inside the desktop app they come from the app
 * itself (electron/files.mjs, through window.jarvis): the backend may be
 * on a server that can't see them. In a plain browser, the backend's /fs.
 */
interface DesktopFs {
  places(): Promise<FsPlace[]>;
  list(path: string, hidden: boolean): Promise<Loaded<FsListing>>;
  stat(path: string): Promise<Loaded<FsEntry>>;
  text(path: string): Promise<Loaded<{ text: string; truncated: boolean }>>;
  open(path: string): Promise<Loaded<null>>;
}
/** The offline voice on this PC (electron/voice/ipc.mjs). */
export interface LocalVoice {
  status(): Promise<{ ready: boolean; bytes: number; have: number; downloading: boolean }>;
  download(): Promise<{ ok?: true; error?: string; code?: string }>;
  cancel(): Promise<void>;
  onProgress(fn: (p: { done: number; total: number }) => void): () => void;
  transcribe(wav: ArrayBuffer): Promise<{ text?: string; error?: string; code?: string }>;
  speak(text: string): Promise<{ wav?: Uint8Array; error?: string; code?: string }>;
}
/** This PC as one of the user's devices: the agent's hands (electron/device). */
/** "O meu agente": the connectors read on this PC (electron/connectors). */
export interface DesktopConnectors {
  info(): Promise<{ platform: string; host: string }>;
  run(): Promise<{ ok: boolean; error?: string; done?: Record<string, number | string> }>;
  connect(name: string): Promise<{ ok: boolean; error?: string; done?: Record<string, number | string> }>;
}

export interface DesktopDevice {
  status(): Promise<{ paired: boolean; status: "off" | "connecting" | "on" | "unpaired"; name: string; windows: boolean }>;
  pair(): Promise<{ ok?: true; error?: string }>;
  unpair(): Promise<{ ok: true }>;
  stop(): Promise<void>;
  chooseFolder(): Promise<string | null>;
  ollama(): Promise<OllamaInfo>;
}
/** The Ollama of this PC (electron/device/ollama.mjs). */
export interface OllamaInfo {
  running: boolean;
  installed: boolean;
  models: { name: string; size: number; family: string }[];
}
declare global {
  interface Window {
    jarvis?: { fs: DesktopFs; voice?: LocalVoice; device?: DesktopDevice; connectors?: DesktopConnectors };
  }
}
const desktopFs = typeof window === "undefined" ? undefined : window.jarvis?.fs;

export const fetchPlaces = () => (desktopFs ? desktopFs.places() : getJson<FsPlace[]>("/fs/places"));
export const fetchListing = (path: string, hidden: boolean) =>
  desktopFs
    ? desktopFs.list(path, hidden)
    : load<FsListing>(`/fs/list?path=${q(path)}&hidden=${hidden}`, (r) => r.json());
export const fetchStat = (path: string) =>
  desktopFs ? desktopFs.stat(path) : load<FsEntry>(`/fs/stat?path=${q(path)}`, (r) => r.json());
export const fetchText = (path: string) =>
  desktopFs
    ? desktopFs.text(path)
    : load(`/fs/text?path=${q(path)}`, async (r) => ({
        text: await r.text(),
        truncated: r.headers.get("X-Truncated") === "1",
      }));

/** URL of a file's bytes, for <img>, <video>, pdf.js and three.js. */
export const rawUrl = (path: string) =>
  desktopFs ? `jarvis-file://f/?path=${q(path)}` : `${API_BASE}/fs/raw?path=${q(path)}`;

/** Ask the computer to open the file with its own default app. */
export async function openInSystem(path: string): Promise<boolean> {
  if (desktopFs) return (await desktopFs.open(path)).ok;
  try {
    const res = await fetch(`${API_BASE}/fs/open`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
    return res.ok;
  } catch {
    return false;
  }
}

async function getJson<T>(path: string): Promise<T | null> {
  try {
    const res = await fetch(API_BASE + path, { cache: "no-store" });
    return res.ok ? ((await res.json()) as T) : null;
  } catch {
    return null;
  }
}

export const fetchConfig = () => getJson<StageConfig>("/config");
export const fetchNotesTree = (orb: number) => getJson<NotesTree>(`/tree?orb=${orb}`);
export const fetchPropsTree = () => getJson<PropsTree>("/props");
export const fetchPresence = () => getJson<Presence>("/presence");

export async function fetchNote(file: string): Promise<string | null> {
  try {
    const res = await fetch(`${API_BASE}/note?f=${encodeURIComponent(file)}`);
    return res.ok ? await res.text() : null;
  } catch {
    return null;
  }
}

/** Report what is on the board; the response carries pending commands. */
export async function syncScene(scene: unknown): Promise<BoardCommand[]> {
  try {
    const res = await fetch(`${API_BASE}/state`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(scene),
    });
    return res.ok ? ((await res.json()) as BoardCommand[]) : [];
  } catch {
    return [];
  }
}

/** Media paths from the backend ("/media/x.png") are served under the API. */
export function mediaUrl(src: string): string {
  return src.startsWith("/media/") ? API_BASE + src : src;
}

// ---------------------------------------------------------------- desktop control

/** One input for the real computer (see backend desktop.py). x/y are 0..1 of the screen. */
export type DesktopEvent =
  | { t: "move"; x: number; y: number }
  | { t: "down" | "up" | "click"; b: "left" | "right" }
  | { t: "wheel"; dy: number }
  | { t: "keys"; keys: string }
  | { t: "type"; text: string };

export interface DesktopStatus {
  available: boolean;
  reason: string;
  ready: boolean;
  screen: [number, number] | null;
}

export const fetchDesktopStatus = () => getJson<DesktopStatus>("/desktop");

export async function sendDesktop(events: DesktopEvent[]): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/desktop`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ events }),
    });
    return res.ok;
  } catch {
    return false;
  }
}
