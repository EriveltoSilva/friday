import assert from "node:assert/strict";
import { mkdtemp, readFile, symlink, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileCommand, inside } from "./files.mjs";
import { compileArgs, progressLines } from "./helper.mjs";
import { dispatch, guideMarks } from "./protocol.mjs";

function fakes(answers = {}) {
  const sent = [];
  const shown = [];
  const deps = {
    running: new Map(),
    sent,
    shown,
    stopped: 0,
    overlay: {
      start: () => shown.push("start"),
      end: () => shown.push("end"),
      step: (ev) => shown.push(ev),
      guide: (marks) => shown.push({ guide: marks }),
    },
    stopAll() {
      deps.stopped++;
      for (const c of deps.running.values()) c.abort();
    },
    send: (m) => sent.push(m),
    run: async (cmd, args, opts) => {
      opts.onProgress?.({ ev: "step", i: 1 });
      return answers[cmd] ? answers[cmd](args, opts) : { ok: true, cmd };
    },
    file: async (args) => ({ ok: true, file: args.action }),
  };
  return deps;
}

test("commands go to the helper and the result goes back once, with progress", async () => {
  const deps = fakes();
  await dispatch({ id: "a", cmd: "windows", args: {} }, deps);
  assert.deepEqual(deps.sent, [{ id: "a", ev: { ev: "step", i: 1 } }, { id: "a", ok: true, cmd: "windows" }]);
  assert.equal(deps.running.size, 0);
});

test("a plan shows the PARAR button and hides it after, even when it fails", async () => {
  const deps = fakes({
    act: () => {
      throw new Error("rebentou");
    },
  });
  await dispatch({ id: "b", cmd: "act", args: { steps: [] } }, deps);
  assert.deepEqual(deps.shown.filter((s) => typeof s === "string"), ["start", "end"]);
  assert.deepEqual(deps.sent.at(-1), { id: "b", ok: false, error: "rebentou" });
});

test("stop aborts what is running", async () => {
  let aborted = false;
  const deps = fakes({
    act: (_args, opts) =>
      new Promise((resolve) => opts.signal.addEventListener("abort", () => ((aborted = true), resolve({ ok: false, error: "parei" })))),
  });
  const running = dispatch({ id: "c", cmd: "act", args: {} }, deps);
  await dispatch({ id: "stop", cmd: "stop" }, deps);
  await running;
  assert.ok(aborted);
  assert.equal(deps.sent.at(-1).error, "parei");
});

test("files, guides and unknown commands", async () => {
  const deps = fakes({
    ui: () => ({ ok: true, controls: [{ n: 1, name: "Ficheiro", rect: [1, 2, 3, 4] }, { n: 2, name: "Guardar como", rect: [5, 6, 7, 8] }] }),
  });
  await dispatch({ id: "d", cmd: "file", args: { action: "write" } }, deps);
  assert.equal(deps.sent.at(-1).file, "write");
  await dispatch({ id: "e", cmd: "guide", args: { window: "x", marks: [{ text: "ficheiro", label: "Abre" }, { target: 2 }] } }, deps);
  assert.equal(deps.sent.at(-1).shown, 2);
  assert.deepEqual(deps.shown.at(-1).guide[0], { rect: [1, 2, 3, 4], label: "1. Abre" });
  await dispatch({ id: "f", cmd: "guide", args: { window: "x", marks: [{ text: "nada" }] } }, deps);
  assert.equal(deps.sent.at(-1).ok, false);
  await dispatch({ id: "g", cmd: "format" }, deps);
  assert.match(deps.sent.at(-1).error, /não conheço/);
  await dispatch({ cmd: "windows" }, deps); // no id: ignored
  assert.equal(deps.sent.at(-1).id, "g");
});

test("guide marks by number or name", () => {
  const controls = [
    { n: 1, name: "Ação", rect: [0, 0, 1, 1] },
    { n: 2, name: "Sem retângulo" },
  ];
  assert.equal(guideMarks(controls, [{ text: "acao" }])[0].label, "1. Ação");
  assert.deepEqual(guideMarks(controls, [{ target: 2 }, null, { text: "" }]), []);
});

test("the helper's compile line and its progress lines", () => {
  const args = compileArgs("C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319", "C:\\x\\h.exe", ["C:\\s\\helper.cs", "C:\\s\\helper-act.cs"]);
  assert.ok(args.includes("/out:C:\\x\\h.exe"));
  assert.deepEqual(args.slice(-2), ["C:\\s\\helper.cs", "C:\\s\\helper-act.cs"]);
  assert.ok(args.includes("/r:C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319\\WPF\\UIAutomationClient.dll"));
  const seen = [];
  const rest = progressLines('@{"ev":"start"}\r\nnoise\n@{bad\n@{"ev":"st', (e) => seen.push(e));
  assert.deepEqual(seen, [{ ev: "start" }]);
  assert.equal(rest, '@{"ev":"st');
});

test("files only inside the authorized folders, with the user's yes", async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), "baio-files-"));
  const ok = path.join(root, "ok");
  const other = path.join(root, "outro");
  await writeFile(path.join(root, "x"), "");
  const folders = [ok];
  const note = path.join(ok, "sub", "nota.txt");

  assert.equal((await fileCommand({ action: "write", path: note, content: "olá", folders })).ok, false); // no yes
  assert.equal((await fileCommand({ action: "write", path: note, content: "olá", folders, confirmed: true })).ok, true);
  assert.equal(await readFile(note, "utf8"), "olá");
  assert.ok(await inside(note, folders));
  assert.ok(!(await inside(ok, folders))); // the folder itself
  assert.ok(!(await inside(path.join(ok, "..", "x"), folders)));
  assert.ok(!(await inside(path.join(root, "okay", "a"), folders)));

  const moved = path.join(ok, "nota2.txt");
  const yes = { folders, confirmed: true };
  assert.equal((await fileCommand({ action: "move", path: note, to: path.join(other, "n.txt"), ...yes })).ok, false);
  assert.equal((await fileCommand({ action: "move", path: note, to: moved, ...yes })).ok, true);
  assert.equal((await fileCommand({ action: "delete", path: path.join(ok, "sub"), ...yes })).error, "só mexo em ficheiros, não em pastas");
  assert.equal((await fileCommand({ action: "delete", path: moved, ...yes })).ok, true);
  assert.ok(!existsSync(moved));
  assert.equal((await fileCommand({ action: "delete", path: moved, ...yes })).error, "o ficheiro não existe");
  assert.equal((await fileCommand({ action: "chmod", path: moved, ...yes })).ok, false);
  const big = "x".repeat(100_001);
  assert.equal((await fileCommand({ action: "write", path: note, content: big, ...yes })).error, "o conteúdo é grande demais");

  // a link inside the folder that points outside it doesn't count as inside
  if (process.platform !== "win32") {
    await symlink(root, path.join(ok, "fuga"));
    assert.ok(!(await inside(path.join(ok, "fuga", "x"), folders)));
  }
});
