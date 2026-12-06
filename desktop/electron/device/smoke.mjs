/**
 * The hands helper against a real window (CI on windows-latest; `npm run smoke:hands`):
 * build it, open a small test window (smoke-window.cs), read it, fill its field and read
 * the value back, refuse a risky click without the user's yes, and refuse a terminal.
 */

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { helperPath, run } from "./helper.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fw = path.win32.join(process.env.WINDIR ?? "C:\\Windows", "Microsoft.NET", "Framework64", "v4.0.30319");

function exec(file, args) {
  return new Promise((resolve, reject) => {
    const child = spawn(file, args, { stdio: "inherit" });
    child.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`${file} saiu com ${code}`))));
  });
}

const dir = await mkdtemp(path.join(os.tmpdir(), "baio-hands-"));
const exe = await helperPath(dir);
await exec(exe, ["--self-test"]);

const window = path.join(dir, "smoke-window.exe");
await exec(path.win32.join(fw, "csc.exe"), ["/nologo", "/target:winexe", `/out:${window}`, "/r:System.Windows.Forms.dll", path.join(here, "smoke-window.cs")]);
const app = spawn(window, [], { detached: false });
const shell = spawn("cmd.exe", ["/k", "title BAIO terminal"], { detached: true, stdio: "ignore", windowsHide: false });
try {
  await sleep(3000);
  const windows = await run(dir, "windows");
  assert.ok(windows.windows.some((w) => w.title === "BAIO teste"), JSON.stringify(windows));

  const ui = await run(dir, "ui", { window: "BAIO teste" });
  assert.deepEqual(ui.controls.slice(0, 3).map((c) => c.name), ["Nome", "Guardar", "Apagar tudo"]);

  const events = [];
  const act = await run(
    dir,
    "act",
    { window: "BAIO teste", steps: [{ do: "fill", target: "Nome", value: "Olá BAIO" }, { do: "click_text", text: "Guardar" }] },
    { onProgress: (e) => events.push(e.ev) },
  );
  assert.equal(act.ok, true, JSON.stringify(act));
  assert.equal(act.controls[0].value, "Olá BAIO"); // read back
  assert.equal(act.window.title, "BAIO teste: Olá BAIO");
  assert.deepEqual(events, ["start", "step", "step"]);

  const risky = await run(dir, "act", { window: "BAIO teste", steps: [{ do: "click_text", text: "Apagar tudo" }] });
  assert.match(risky.error, /precisa do sim/);

  // a label UI Automation doesn't list as a control: found on the screen (OCR)
  const ocr = await run(dir, "act", { window: "BAIO teste", steps: [{ do: "click_text", text: "Escreve o teu nome" }] });
  assert.equal(ocr.ok, true, JSON.stringify(ocr));
  assert.match(ocr.done[0], /lido no ecrã/);

  const terminal = await run(dir, "act", { window: "BAIO terminal", steps: [{ do: "type", text: "dir" }] });
  assert.equal(terminal.ok, false, JSON.stringify(terminal));
  console.log("ok: ler, preencher e reler, OCR, recusar o clique arriscado e o terminal");
} finally {
  app.kill();
  shell.kill();
}
