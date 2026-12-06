import assert from "node:assert/strict";
import { mkdtemp, readFile, symlink, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileCommand, filesCommand, inside } from "./files.mjs";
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
    files: async (args) => ({ ok: true, files: [args.path] }),
    open: async (args) => ({ ok: true, opened: args.target }),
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

test("pc_files, pc_open and capture reach their handlers", async () => {
  const deps = fakes();
  await dispatch({ id: "h", cmd: "files", args: { path: "C:\\Dados" } }, deps);
  assert.deepEqual(deps.sent.at(-1).files, ["C:\\Dados"]);
  await dispatch({ id: "i", cmd: "open", args: { target: "https://a.ao" } }, deps);
  assert.equal(deps.sent.at(-1).opened, "https://a.ao");
  await dispatch({ id: "j", cmd: "capture", args: { window: "x" } }, deps);
  assert.equal(deps.sent.at(-1).cmd, "capture");
});

test("filesCommand lists, reads and searches only inside the folders", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "baio-files-"));
  const folders = [dir];
  await writeFile(path.join(dir, "notas.md"), "linha um\nCrédito aprovado\n");
  await writeFile(path.join(dir, "foto.png"), "x");
  await writeFile(path.join(dir, ".escondido"), "x");
  const { mkdir } = await import("node:fs/promises");
  await mkdir(path.join(dir, "sub"));
  await writeFile(path.join(dir, "sub", "credito.txt"), "nada");

  const listed = await filesCommand({ action: "list", path: dir, folders });
  assert.deepEqual(listed.files.map((f) => path.basename(f.path)).sort(), ["foto.png", "notas.md", "sub"]);
  const read = await filesCommand({ action: "read", path: path.join(dir, "notas.md"), folders });
  assert.match(read.text, /Crédito/);
  assert.equal((await filesCommand({ action: "read", path: path.join(dir, "foto.png"), folders })).binary, true);
  const hits = (await filesCommand({ action: "search", path: dir, query: "crédito", folders })).hits;
  assert.deepEqual(hits.map((h) => h.line), [2]);
  const byName = (await filesCommand({ action: "search", path: dir, query: "credito", folders })).hits;
  assert.equal(path.basename(byName[0].path), "credito.txt");
  assert.match((await filesCommand({ action: "search", path: dir, query: "", folders })).error, /procurar/);
  assert.match((await filesCommand({ action: "read", path: path.join(dir, "nada.md"), folders })).error, /não existe/);
  assert.equal((await filesCommand({ action: "list", path: os.tmpdir(), folders })).ok, false);
  const { rm } = await import("node:fs/promises");
  await rm(dir, { recursive: true, force: true });
});
