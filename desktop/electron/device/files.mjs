/**
 * pc_file on this PC: write, move or delete a file, only inside the folders the user
 * authorized (Definições), and only with the user's yes (`confirmed`). The server
 * checked the same; here the real paths count (symbolic links resolved).
 */

import { lstat, mkdir, realpath, rename, rm, writeFile } from "node:fs/promises";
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

/** Is `file` strictly inside one of `folders` (real paths)? */
export async function inside(file, folders) {
  const f = await real(file);
  for (const folder of folders ?? []) {
    if (typeof folder !== "string" || !folder.trim()) continue;
    const root = await real(folder);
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
