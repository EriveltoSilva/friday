/**
 * The agent for complex tasks on this PC: Claude Code or Codex, installed and signed in
 * by the user (their own account), run without a window in a folder the user authorized.
 *
 *   enginesCommand()        which of them are installed here
 *   engineCommand(args)     run one: {engine, task, folder, folders, confirmed}
 *
 * Only these two programs, with fixed arguments: the server says which and the task, never
 * a command line. The task goes in through stdin, so no shell ever reads it (on Windows
 * the npm shims are .cmd files, which need a shell to start).
 */

import { spawn } from "node:child_process";
import { access, mkdir, readdir } from "node:fs/promises";
import path from "node:path";
import { inside } from "./files.mjs";

export const ENGINES = {
  claude: { name: "Claude Code", program: "claude", args: ["-p", "--allowedTools", "Write,Read,Edit,Glob,Grep", "--output-format", "text"] },
  codex: { name: "Codex", program: "codex", args: ["exec", "--full-auto", "--skip-git-repo-check", "-"] },
};
const MAX_OUTPUT = 20_000;
const MAX_FILES = 100;
const TIMEOUT_MS = 15 * 60_000;

/** Where `program` is on PATH (with Windows' extensions), or null. */
export async function which(program, env = process.env, platform = process.platform) {
  const dirs = String(env.PATH ?? env.Path ?? "").split(platform === "win32" ? ";" : ":").filter(Boolean);
  const exts = platform === "win32" ? String(env.PATHEXT ?? ".EXE;.CMD;.BAT").split(";").filter(Boolean) : [""];
  for (const dir of dirs) {
    for (const ext of exts) {
      const full = path.join(dir, program + ext.toLowerCase());
      try {
        await access(full);
        return full;
      } catch {
        /* not here */
      }
    }
  }
  return null;
}

export async function enginesCommand(deps = { which }) {
  const found = [];
  for (const [id, e] of Object.entries(ENGINES)) if (await deps.which(e.program)) found.push(id);
  return { ok: true, engines: found };
}

async function listFiles(folder) {
  const out = [];
  async function walk(dir, depth) {
    for (const e of await readdir(dir, { withFileTypes: true }).catch(() => [])) {
      if (out.length >= MAX_FILES || e.name.startsWith(".") || e.name === "node_modules") continue;
      const full = path.join(dir, e.name);
      if (e.isDirectory()) {
        if (depth < 4) await walk(full, depth + 1);
      } else out.push(path.relative(folder, full));
    }
  }
  await walk(folder, 0);
  return out;
}

/** Run the chosen engine in `folder`; `deps.spawn` is faked in tests. */
export async function engineCommand(args, opts = {}, deps = { which, spawn }) {
  const { engine, task, folder, folders, confirmed } = args ?? {};
  const e = ENGINES[engine];
  if (!confirmed) return { ok: false, error: "o agente de código só corre com o sim do utilizador" };
  if (!e) return { ok: false, error: "só corro o Claude Code ou o Codex" };
  if (typeof task !== "string" || !task.trim()) return { ok: false, error: "diz a tarefa" };
  if (typeof folder !== "string" || !(await inside(folder, folders))) {
    return { ok: false, error: "o agente de código só trabalha dentro das pastas autorizadas" };
  }
  const program = await deps.which(e.program);
  if (!program) return { ok: false, error: `o ${e.name} não está instalado neste PC` };
  await mkdir(folder, { recursive: true });
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith("BAIO_")));
  return await new Promise((resolve) => {
    const child = deps.spawn(program, e.args, {
      cwd: folder,
      env,
      windowsHide: true,
      shell: /\.(cmd|bat)$/i.test(program), // fixed arguments only: the task is on stdin
    });
    let output = "";
    const keep = (chunk) => {
      output = (output + String(chunk)).slice(-MAX_OUTPUT);
    };
    child.stdout?.on("data", keep);
    child.stderr?.on("data", keep);
    let why = null;
    const kill = (reason) => {
      why = reason;
      child.kill();
    };
    const timer = setTimeout(() => kill(`o ${e.name} demorou demais e foi parado`), opts.timeoutMs ?? TIMEOUT_MS);
    opts.signal?.addEventListener("abort", () => kill("parado pelo utilizador"));
    child.on("error", (err) => {
      clearTimeout(timer);
      resolve({ ok: false, error: `não consegui abrir o ${e.name}: ${err.message}` });
    });
    child.on("close", async (code) => {
      clearTimeout(timer);
      if (why) return resolve({ ok: false, error: why, output });
      resolve({ ok: true, engine: e.name, where: "pc", exit_code: code, output, folder, files: await listFiles(folder) });
    });
    child.stdin?.end(task);
  });
}
