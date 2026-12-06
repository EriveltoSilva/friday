/**
 * pc_file on this PC: write, move or delete a file, only inside the folders the user
 * authorized (Definições), and only with the user's yes (`confirmed`). The server
 * checked the same; here the real paths count (symbolic links resolved).
 */

import { lstat, mkdir, readdir, readFile, realpath, rename, rm, stat, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

const MAX_BYTES = 100_000;

/** The real path of `p`, or of its nearest existing parent plus the rest (for new files). */
async function real(p) {
  const abs = path.resolve(p);
  try {
    return await realpath(abs);
  } catch {
    const parent = path.dirname(abs);
    if (parent === abs) return abs;
    return path.join(await real(parent), path.basename(abs));
  }
}

const same = (a, b) => (process.platform === "win32" ? a.toLowerCase() === b.toLowerCase() : a === b);

// Never given to the BAIO, whatever was authorized (the server refuses the same,
// identity/schemas.py): a whole disk or home folder, the system, and where keys live.
const KEY_FOLDERS = new Set([".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", "appdata", "gcloud"]);
const WIDE =
  /^(?:[a-z]:|\/|\/home\/[^/]+|\/users\/[^/]+|[a-z]:\/users\/[^/]+|\/root|[a-z]:\/windows|[a-z]:\/program files(?: \(x86\))?|[a-z]:\/programdata|\/etc|\/usr|\/bin|\/sbin|\/var|\/system|\/library|\/applications)$/;

/** Is this (real) folder one the BAIO may never be given? */
export function unsafeFolder(p, home = os.homedir()) {
  const norm = (x) => x.replaceAll("\\", "/").replace(/\/+$/, "").toLowerCase() || "/";
  const n = norm(p);
  return WIDE.test(n) || n === norm(home) || n.split("/").some((part) => KEY_FOLDERS.has(part));
}

/** Is `file` strictly inside one of `folders` (real paths), and not where keys live? */
export async function inside(file, folders) {
  const f = await real(file);
  if (unsafeFolder(path.dirname(f))) return false;
  for (const folder of folders ?? []) {
    if (typeof folder !== "string" || !folder.trim()) continue;
    const root = await real(folder);
    if (unsafeFolder(root)) continue;
    const rel = path.relative(root, f);
    if (rel && !rel.startsWith("..") && !path.isAbsolute(rel) && same(path.join(root, rel), f)) return true;
  }
  return false;
}

export async function fileCommand({ action, path: target, to, content, folders, confirmed }) {
  if (!confirmed) return { ok: false, error: "mexer em ficheiros precisa do sim do utilizador", done: [] };
  if (!["write", "move", "delete"].includes(action)) return { ok: false, error: "ação desconhecida", done: [] };
  const paths = action === "move" ? [target, to] : [target];
  for (const p of paths) {
    if (typeof p !== "string" || !(await inside(p, folders))) {
      return { ok: false, error: "só mexo em ficheiros dentro das pastas autorizadas", done: [] };
    }
  }
  try {
    if (action === "write") {
      const text = String(content ?? "");
      if (Buffer.byteLength(text) > MAX_BYTES) return { ok: false, error: "o conteúdo é grande demais", done: [] };
      await mkdir(path.dirname(target), { recursive: true });
      await writeFile(target, text);
      return { ok: true, done: [`escrevi ${path.basename(target)}`] };
    }
    const info = await lstat(target);
    if (info.isDirectory()) return { ok: false, error: "só mexo em ficheiros, não em pastas", done: [] };
    if (action === "move") {
      await mkdir(path.dirname(to), { recursive: true });
      await rename(target, to);
      return { ok: true, done: [`movi ${path.basename(target)}`] };
    }
    await rm(target);
    return { ok: true, done: [`apaguei ${path.basename(target)}`] };
  } catch (e) {
    return { ok: false, error: e.code === "ENOENT" ? "o ficheiro não existe" : "não consegui", done: [] };
  }
}

const MAX_READ = 100_000;
const MAX_LIST = 300;
const TEXT = /\.(txt|md|markdown|csv|tsv|json|ya?ml|html?|css|js|mjs|ts|py|sql|xml|log|ini|toml)$/i;

/** pc_files: list a folder, read a text file, or search names and text, inside the folders. */
export async function filesCommand({ action, path: target, query, folders }) {
  const root = typeof target === "string" ? target : "";
  const allowed = (await inside(root, folders)) || (folders ?? []).some((f) => typeof f === "string" && same(path.resolve(f), path.resolve(root)));
  if (!allowed) return { ok: false, error: "só vejo ficheiros dentro das pastas autorizadas" };
  try {
    if (action === "read") {
      if (!TEXT.test(root)) return { ok: true, path: root, binary: true, bytes: (await stat(root)).size };
      const text = await readFile(root, "utf8");
      return { ok: true, path: root, text: text.slice(0, MAX_READ), truncated: text.length > MAX_READ };
    }
    const found = [];
    const q = String(query ?? "").toLowerCase();
    async function walk(dir, depth) {
      for (const e of await readdir(dir, { withFileTypes: true })) {
        if (found.length >= MAX_LIST || e.name.startsWith(".")) continue;
        const full = path.join(dir, e.name);
        if (e.isDirectory()) {
          if (action === "list" && depth === 0) found.push({ path: full, folder: true });
          if (action === "search" && depth < 4) await walk(full, depth + 1);
          continue;
        }
        if (action === "list") {
          if (depth === 0) found.push({ path: full, bytes: (await stat(full)).size });
        } else if (e.name.toLowerCase().includes(q)) found.push({ path: full, line: 0 });
        else if (q && TEXT.test(e.name)) {
          const lines = (await readFile(full, "utf8").catch(() => "")).split(/\r?\n/);
          const n = lines.findIndex((l) => l.toLowerCase().includes(q));
          if (n >= 0) found.push({ path: full, line: n + 1, text: lines[n].trim().slice(0, 200) });
        }
      }
    }
    if (action === "search" && !q) return { ok: false, error: "diz o que procurar" };
    await walk(root, 0);
    return { ok: true, [action === "list" ? "files" : "hits"]: found };
  } catch (e) {
    return { ok: false, error: e.code === "ENOENT" ? "não existe" : "não consegui ler" };
  }
}

