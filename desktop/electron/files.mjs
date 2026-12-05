/**
 * The file system, from the app's main process (Node), for the stage's
 * explorer. This is the desktop's own: when the backend moves to a server
 * it can't see this computer's files, but the app always can.
 *
 * Two doors, both closed to everything but our own page:
 *
 *   IPC (window.jarvis.fs, see preload.cjs)    places, list, stat, text, open
 *   jarvis-file://f/?path=...                  a file's bytes for <img>,
 *                                              <video>, pdf.js, three.js
 *                                              (with Range: video seeking)
 *
 * No local HTTP server on purpose: a port on localhost can be reached by
 * any program on the computer and any website open in a browser. IPC and a
 * custom protocol only exist inside this app.
 *
 * Results have the same shape as the backend's /fs API (Loaded<T> in
 * src/lib/stage/api.ts), so the stage doesn't care which one answered.
 */

import { createReadStream } from "node:fs";
import { open, readdir, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { Readable } from "node:stream";
import { app, ipcMain, protocol, shell } from "electron";

const MAX_ENTRIES = 5000; // a folder bigger than this is cut (node_modules...)
const TEXT_LIMIT = 1_000_000; // bytes of a text file sent to the screen

const KINDS = {
  image: "png jpg jpeg webp gif bmp svg ico avif",
  video: "mp4 webm mov mkv m4v ogv",
  audio: "mp3 wav ogg m4a flac aac opus",
  pdf: "pdf",
  model: "glb gltf",
  markdown: "md markdown",
  text:
    "txt log csv tsv json jsonl yaml yml toml ini cfg conf env xml html htm css scss " +
    "js jsx ts tsx mjs cjs py pyi ipynb rb go rs java kt c h cpp hpp cs php sh bash zsh " +
    "ps1 bat cmd sql graphql vue svelte lua r swift dart tex rst gitignore lock",
  archive: "zip tar gz tgz bz2 xz 7z rar",
};
const EXT_KIND = Object.fromEntries(
  Object.entries(KINDS).flatMap(([kind, exts]) => exts.split(" ").map((e) => [e, kind])),
);
const TEXT_NAMES = new Set(["makefile", "dockerfile", "license", "readme", "procfile", "gemfile"]);

// Windows' own clutter, hidden like dot-files (Explorer hides them too)
const SYSTEM_NAMES = new Set([
  "desktop.ini", "thumbs.db", "$recycle.bin", "system volume information", "pagefile.sys",
  "hiberfil.sys", "swapfile.sys", "dumpstack.log", "dumpstack.log.tmp", "recovery", "config.msi",
]);
const isHidden = (name) => {
  const n = name.toLowerCase();
  return n.startsWith(".") || n.startsWith("ntuser.") || SYSTEM_NAMES.has(n);
};

const MIME = {
  png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", gif: "image/gif",
  bmp: "image/bmp", svg: "image/svg+xml", ico: "image/x-icon", avif: "image/avif",
  mp4: "video/mp4", m4v: "video/mp4", webm: "video/webm", mov: "video/quicktime",
  mkv: "video/x-matroska", ogv: "video/ogg",
  mp3: "audio/mpeg", wav: "audio/wav", ogg: "audio/ogg", m4a: "audio/mp4", flac: "audio/flac",
  aac: "audio/aac", opus: "audio/ogg",
  pdf: "application/pdf", glb: "model/gltf-binary", gltf: "model/gltf+json",
};

const ok = (data) => ({ ok: true, data });
const fail = (status, detail) => ({ ok: false, status, detail });

function kindOf(p) {
  const ext = path.extname(p).slice(1).toLowerCase();
  if (EXT_KIND[ext]) return EXT_KIND[ext];
  const name = path.basename(p).toLowerCase();
  if (TEXT_NAMES.has(name) || (name.startsWith(".") && !ext)) return "text";
  return "other";
}

/**
 * Any way a path may arrive -> this computer's absolute path. The assistant
 * and the old backend speak WSL ("/mnt/c/Users/..."), people say "~".
 */
export function normalize(raw) {
  let p = String(raw ?? "").trim();
  if (!p || p === "~") return os.homedir();
  if (p.startsWith("~/") || p.startsWith("~\\")) p = path.join(os.homedir(), p.slice(2));
  const wsl = /^\/mnt\/([a-zA-Z])(\/.*)?$/.exec(p);
  if (wsl && process.platform === "win32") p = `${wsl[1].toUpperCase()}:${wsl[2] ?? "\\"}`;
  if (/^[a-zA-Z]:$/.test(p)) p += path.sep; // "C:" means the drive's root, not its current folder
  return path.resolve(p);
}

function toEntry(p, info) {
  const name = path.basename(p) || p;
  if (!info) return { name, path: p, dir: false, kind: "other", size: null, mtime: null };
  const dir = info.isDirectory();
  return { name, path: p, dir, kind: dir ? "dir" : kindOf(p), size: dir ? null : info.size, mtime: info.mtimeMs / 1000 };
}

/** fs errors -> the same codes the backend answers with. */
function failure(err) {
  if (err?.code === "ENOENT") return fail(404, "não existe");
  if (err?.code === "EACCES" || err?.code === "EPERM") return fail(403, "sem permissão");
  if (err?.code === "ENOTDIR") return fail(400, "não é uma pasta");
  return fail(500, err?.message ?? String(err));
}

async function places() {
  const home = os.homedir();
  const found = [["Início", home]];
  for (const [key, title] of [
    ["desktop", "Ambiente de trabalho"],
    ["documents", "Documentos"],
    ["downloads", "Transferências"],
    ["pictures", "Imagens"],
    ["videos", "Vídeos"],
    ["music", "Música"],
  ]) {
    try {
      found.push([title, app.getPath(key)]);
    } catch {
      // that folder doesn't exist on this system
    }
  }
  if (process.env.OneDrive) found.push(["OneDrive", process.env.OneDrive]);
  if (process.platform === "win32") {
    for (const letter of "CDEFGHIJKLMNOPQRSTUVWXYZ") found.push([`${letter}:`, `${letter}:\\`]);
  } else {
    found.push(["Raiz /", "/"]);
  }
  const out = [];
  for (const [title, p] of found) {
    try {
      if ((await stat(p)).isDirectory()) out.push({ title, path: p });
    } catch {
      // missing drive / folder
    }
  }
  return out;
}

async function list(raw, showHidden) {
  const folder = normalize(raw);
  try {
    const items = await readdir(folder, { withFileTypes: true });
    const entries = [];
    let hidden = 0;
    let truncated = false;
    for (const d of items) {
      if (!showHidden && isHidden(d.name)) {
        hidden++;
        continue;
      }
      if (entries.length >= MAX_ENTRIES) {
        truncated = true;
        break;
      }
      const p = path.join(folder, d.name);
      entries.push(toEntry(p, await stat(p).catch(() => null)));
    }
    entries.sort((a, b) => (a.dir === b.dir ? a.name.localeCompare(b.name, undefined, { sensitivity: "base" }) : a.dir ? -1 : 1));
    const parent = path.dirname(folder);
    return ok({
      path: folder,
      name: path.basename(folder) || folder,
      parent: parent === folder ? null : parent,
      entries,
      hidden,
      truncated,
    });
  } catch (err) {
    return failure(err);
  }
}

async function statOne(raw) {
  const p = normalize(raw);
  try {
    return ok(toEntry(p, await stat(p)));
  } catch (err) {
    return failure(err);
  }
}

async function text(raw) {
  const p = normalize(raw);
  let fh;
  try {
    fh = await open(p, "r");
    if ((await fh.stat()).isDirectory()) return fail(400, "é uma pasta");
    const buf = Buffer.alloc(TEXT_LIMIT + 1);
    const { bytesRead } = await fh.read(buf, 0, buf.length, 0);
    const data = buf.subarray(0, bytesRead);
    if (data.subarray(0, 8192).includes(0)) return fail(415, "ficheiro binário");
    return ok({ text: data.subarray(0, TEXT_LIMIT).toString("utf8"), truncated: bytesRead > TEXT_LIMIT });
  } catch (err) {
    return failure(err);
  } finally {
    await fh?.close();
  }
}

async function openInSystem(raw) {
  const p = normalize(raw);
  try {
    await stat(p);
  } catch (err) {
    return failure(err);
  }
  const error = await shell.openPath(p); // "" = opened
  return error ? fail(501, `não consegui abrir: ${error}`) : ok(null);
}

/** jarvis-file://f/?path=... -> the bytes, honouring Range (video seeking). */
async function serveFile(req) {
  const p = normalize(new URL(req.url).searchParams.get("path"));
  let info;
  try {
    info = await stat(p);
  } catch (err) {
    const f = failure(err);
    return new Response(f.detail, { status: f.status });
  }
  if (!info.isFile()) return new Response("não é um ficheiro", { status: 400 });
  const headers = {
    "Content-Type": MIME[path.extname(p).slice(1).toLowerCase()] ?? "application/octet-stream",
    "Accept-Ranges": "bytes",
    "Access-Control-Allow-Origin": "*", // pdf.js and three.js fetch() it from the page
  };
  const range = /^bytes=(\d*)-(\d*)$/.exec(req.headers.get("range") ?? "");
  let start = 0;
  let end = info.size - 1;
  let status = 200;
  if (range && (range[1] || range[2])) {
    if (range[1]) {
      start = Number(range[1]);
      if (range[2]) end = Math.min(Number(range[2]), end);
    } else {
      start = Math.max(0, info.size - Number(range[2])); // "bytes=-500" = the last 500
    }
    if (start > end) return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${info.size}` } });
    status = 206;
    headers["Content-Range"] = `bytes ${start}-${end}/${info.size}`;
  }
  headers["Content-Length"] = String(info.size ? end - start + 1 : 0);
  const body = info.size ? Readable.toWeb(createReadStream(p, { start, end })) : null;
  return new Response(body, { status, headers });
}

/** Must run before app.whenReady(). */
export function registerFileScheme() {
  return {
    scheme: "jarvis-file",
    privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true, corsEnabled: true },
  };
}

/**
 * Wire it up (after app.whenReady()). `trusted(url)` says whether a page
 * may use it: only our own stage, never a page it navigated to.
 */
export function serveFiles(trusted) {
  const guard =
    (fn) =>
    (event, ...args) =>
      trusted(event.senderFrame?.url ?? "") ? fn(...args) : fail(403, "página não autorizada");
  ipcMain.handle("fs:places", guard(places));
  ipcMain.handle("fs:list", guard(list));
  ipcMain.handle("fs:stat", guard(statOne));
  ipcMain.handle("fs:text", guard(text));
  ipcMain.handle("fs:open", guard(openInSystem));
  protocol.handle("jarvis-file", serveFile);
}
