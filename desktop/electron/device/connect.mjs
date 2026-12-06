/**
 * This PC as one of the user's devices: paired with the BAIO, connected, and doing what
 * the agent asks (backend/src/devices/hub.py has the protocol).
 *
 *   pair()      with the desktop's session: ask for a code, use it (no typing): a token
 *               for this PC, kept encrypted (safeStorage), never seen by the page
 *   connect     WS /api/v1/devices/connect?token=…, again after a drop (2 s up to 1 min)
 *   dispatch    (protocol.mjs) {id, cmd, args} -> the helper (windows, ui, act), files, guides; progress
 *               goes back as {id, ev}, the result once as {id, ok, ...}; the agent for
 *               complex tasks (engine.mjs: Claude Code / Codex of this PC)
 *   stop        the PARAR button, Ctrl+Alt+P or the server's "stop": every running
 *               command is aborted
 */

import { readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { app, dialog, ipcMain, net, safeStorage, shell } from "electron";
import { engineCommand, enginesCommand } from "./engine.mjs";
import { llmCommand, ollamaInfo } from "./ollama.mjs";
import { fileCommand, filesCommand, inside } from "./files.mjs";
import { dispatch } from "./protocol.mjs";
import { run } from "./helper.mjs";
import { createOverlay } from "./overlay.mjs";

const RETRY_FIRST_MS = 2000;
const RETRY_LAST_MS = 60_000;

export function setupDevice(base, authorize, trusted) {
  const file = () => path.join(app.getPath("userData"), "device.bin");
  const helperDir = () => path.join(app.getPath("userData"), "hands");
  let token = null;
  let ws = null;
  let status = "off"; // off | connecting | on | unpaired
  let retryMs = RETRY_FIRST_MS;
  let timer = null;
  const running = new Map();

  const stopAll = () => {
    for (const c of running.values()) c.abort();
    overlay.end();
  };
  const overlay = createOverlay(stopAll);

  const deps = {
    running,
    overlay,
    stopAll,
    send: (m) => ws?.readyState === WebSocket.OPEN && ws.send(JSON.stringify(m)),
    run: (cmd, args, opts) => run(helperDir(), cmd, args, opts),
    file: fileCommand,
    files: filesCommand,
    engines: () => enginesCommand(),
    engine: (args, opts) => engineCommand(args, opts),
    llm: (args, opts) => llmCommand(args, opts),
    open: async ({ target, folders }) => {
      if (/^https?:\/\//i.test(String(target))) {
        await shell.openExternal(String(target));
        return { ok: true, done: ["abri o endereço no browser"] };
      }
      if (!(await inside(String(target), folders)) || /\.(exe|bat|cmd|ps1|vbs|js|msi|lnk|scr|com|hta|reg)$/i.test(String(target))) {
        return { ok: false, error: "só abro endereços web ou ficheiros das pastas autorizadas" };
      }
      const failed = await shell.openPath(String(target));
      return failed ? { ok: false, error: failed } : { ok: true, done: ["abri o ficheiro"] };
    },
  };

  async function load() {
    try {
      const data = await readFile(file());
      token = safeStorage.isEncryptionAvailable() ? JSON.parse(safeStorage.decryptString(data)) : null;
    } catch {
      token = null;
    }
  }

  async function save(value) {
    token = value;
    if (!value) return rm(file(), { force: true });
    if (safeStorage.isEncryptionAvailable()) await writeFile(file(), safeStorage.encryptString(JSON.stringify(value)));
  }

  async function api(route, init = {}) {
    const res = await net.fetch(base + "/api/v1" + route, { ...init, headers: authorize(init.headers) });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `erro ${res.status}`);
    return body;
  }

  function connect() {
    clearTimeout(timer);
    if (!token || ws) return;
    status = "connecting";
    const url = base.replace(/^http/, "ws") + "/api/v1/devices/connect?token=" + encodeURIComponent(token.token);
    const socket = new WebSocket(url);
    ws = socket;
    socket.onopen = () => {
      status = "on";
      retryMs = RETRY_FIRST_MS;
    };
    socket.onmessage = (e) => {
      try {
        void dispatch(JSON.parse(String(e.data)), deps);
      } catch {
        /* not JSON: ignored */
      }
    };
    socket.onclose = (e) => {
      ws = null;
      stopAll();
      if (e.code === 4401) {
        status = "unpaired"; // revoked (or the server forgot it): pair again
        void save(null);
        return;
      }
      status = "off";
      timer = setTimeout(connect, retryMs);
      retryMs = Math.min(retryMs * 2, RETRY_LAST_MS);
    };
  }

  const guard = (handler) => (event, ...args) => {
    if (!trusted(event.senderFrame?.url ?? "")) throw new Error("forbidden");
    return handler(...args);
  };

  // the local model (Definições): is Ollama here, and which models it has
  ipcMain.handle("device:ollama", guard(() => ollamaInfo()));
  ipcMain.handle(
    "device:status",
    guard(() => ({ paired: !!token, status, name: token?.name ?? os.hostname(), windows: process.platform === "win32" })),
  );
  ipcMain.handle(
    "device:pair",
    guard(async () => {
      try {
        const me = await api("/auth/me");
        const { code } = await api("/devices/pairings", { method: "POST" });
        const name = os.hostname().slice(0, 80) || "PC";
        const paired = await api("/devices/pair", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username: me.username, code, name, platform: process.platform }),
        });
        await save({ token: paired.token, id: paired.device_id, name });
        connect();
        return { ok: true };
      } catch (e) {
        return { error: e.message };
      }
    }),
  );
  ipcMain.handle(
    "device:unpair",
    guard(async () => {
      if (token) await api(`/devices/${token.id}`, { method: "DELETE" }).catch(() => {});
      ws?.close();
      await save(null);
      status = "off";
      return { ok: true };
    }),
  );
  ipcMain.handle(
    "device:choose-folder",
    guard(async () => {
      const r = await dialog.showOpenDialog({ properties: ["openDirectory", "createDirectory"] });
      return r.canceled ? null : r.filePaths[0];
    }),
  );
  ipcMain.handle(
    "device:stop",
    guard(() => stopAll()),
  );

  void load().then(connect);
}
