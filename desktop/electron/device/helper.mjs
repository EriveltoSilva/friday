/**
 * Builds and runs the hands helper (helper.cs) on Windows.
 *
 * It is compiled on the PC itself, once per version of its source, with the C# compiler
 * that ships with Windows (.NET Framework 4: csc.exe), into the app's data folder: no
 * binary in the repository, and nothing to download.
 *
 *   run(cmd, args, { onProgress, signal }) -> the helper's JSON result
 *
 * Progress lines ("@{...}" on stderr) go to onProgress; aborting the signal says "stop"
 * to the helper and kills it a moment later (the user pressed PARAR).
 */

import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync } from "node:fs";
import { mkdir, readFile, rename } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

// csc.exe and powershell.exe can't read inside app.asar: these files are unpacked next to it
const here = path.dirname(fileURLToPath(import.meta.url)).replace(`app.asar${path.sep}`, `app.asar.unpacked${path.sep}`);
export const SOURCES = ["helper.cs", "helper-win32.cs", "helper-act.cs"].map((f) => path.join(here, f));
const OCR = path.join(here, "ocr.ps1");
const TIMEOUT_MS = 170_000; // under the server's own limit (180 s)

function framework() {
  const root = process.env.WINDIR ?? "C:\\Windows";
  return path.win32.join(root, "Microsoft.NET", "Framework64", "v4.0.30319");
}

/** The compiler's arguments (a pure function: tested on any OS). */
export function compileArgs(fw, out, sources) {
  const ref = (dll) => `/r:${path.win32.join(fw, dll)}`;
  return [
    "/nologo",
    "/optimize",
    "/target:exe",
    `/out:${out}`,
    ref("WPF\\UIAutomationClient.dll"),
    ref("WPF\\UIAutomationTypes.dll"),
    ref("WPF\\WindowsBase.dll"),
    ref("System.Web.Extensions.dll"),
    ref("System.Drawing.dll"),
    ...sources,
  ];
}

function exec(file, args, opts = {}) {
  return new Promise((resolve) => {
    const child = spawn(file, args, { windowsHide: true, ...opts });
    let out = "";
    let err = "";
    child.stdout.on("data", (d) => (out += d));
    child.stderr.on("data", (d) => (err += d));
    child.on("error", (e) => resolve({ code: -1, out, err: String(e) }));
    child.on("close", (code) => resolve({ code, out, err }));
  });
}

let building = null;

/** The helper's exe, built if its source changed. */
export async function helperPath(dir) {
  const hasher = createHash("sha256");
  for (const f of SOURCES) hasher.update(await readFile(f));
  const hash = hasher.digest("hex").slice(0, 12);
  const exe = path.join(dir, `baio-hands-${hash}.exe`);
  if (existsSync(exe)) return exe;
  building ??= (async () => {
    await mkdir(dir, { recursive: true });
    const tmp = exe + ".tmp.exe";
    const r = await exec(path.win32.join(framework(), "csc.exe"), compileArgs(framework(), tmp, SOURCES));
    if (r.code !== 0) throw new Error(`não consegui preparar o ajudante do Windows: ${r.out.slice(-300)}`);
    await rename(tmp, exe);
    return exe;
  })().finally(() => (building = null));
  return building;
}

/** Split the helper's stderr into progress events (the "@" lines). */
export function progressLines(buffer, onEvent) {
  const lines = buffer.split(/\r?\n/);
  const rest = lines.pop() ?? "";
  for (const line of lines) {
    if (!line.startsWith("@")) continue;
    try {
      onEvent(JSON.parse(line.slice(1)));
    } catch {
      /* not one of ours */
    }
  }
  return rest;
}

/** Run one helper command; always resolves with {ok, ...}. */
export async function run(dir, cmd, args = {}, { onProgress, signal } = {}) {
  if (process.platform !== "win32") return { ok: false, error: "controlar o PC só funciona no Windows" };
  let exe;
  try {
    exe = await helperPath(dir);
  } catch (e) {
    return { ok: false, error: e.message };
  }
  return new Promise((resolve) => {
    const input = cmd === "act" ? { ...args, ocr: OCR } : args;
    const child = spawn(exe, [cmd, JSON.stringify(input)], { windowsHide: true });
    let out = "";
    let err = "";
    let stopped = false;
    const stop = () => {
      stopped = true;
      child.stdin.write("stop\n");
      setTimeout(() => child.kill(), 1500);
    };
    const timer = setTimeout(stop, TIMEOUT_MS);
    signal?.addEventListener("abort", stop, { once: true });
    child.stdout.on("data", (d) => (out += d));
    child.stderr.on("data", (d) => (err = progressLines(err + d, (ev) => onProgress?.(ev))));
    child.on("error", (e) => resolve({ ok: false, error: String(e) }));
    child.on("close", () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", stop);
      try {
        resolve(JSON.parse(out.trim().split(/\r?\n/).pop()));
      } catch {
        resolve({ ok: false, error: stopped ? "parei a pedido do utilizador" : "o ajudante do Windows falhou", done: [] });
      }
    });
  });
}

/** Build the helper and run its own checks: "ok", or what went wrong. */
export async function selfTest(dir) {
  try {
    const r = await exec(await helperPath(dir), ["--self-test"]);
    return r.code === 0 ? "ok" : r.out.slice(-300);
  } catch (e) {
    return e.message;
  }
}
