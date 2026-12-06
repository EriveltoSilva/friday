/**
 * The connectors read on this PC (readers.mjs), sent to the user's BAIO: on start, every
 * EVERY_MS, and when the page asks. Only the accounts the user connected from here (their
 * label starts with this PC's name) and left on; each read is the whole source, in batches,
 * the last one with every ref (what was deleted here goes there too).
 *
 *   connectors:connect(name)   choose the folder/file if it needs one, connect, read now
 *   connectors:run()           read now
 *   connectors:info()          {platform, host}: what the page offers here
 */

import os from "node:os";
import { dialog, ipcMain, net } from "electron";
import { READERS } from "./readers.mjs";

const EVERY_MS = 15 * 60_000;
const BATCH = 200;

export function setupConnectors(base, authorize, trusted) {
  const host = os.hostname();
  let busy = false;

  async function call(route, init = {}) {
    const res = await net.fetch(base + "/api/v1" + route, {
      ...init,
      headers: authorize({ "Content-Type": "application/json", ...(init.headers ?? {}) }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`);
    return body;
  }

  /** Read one account here and send it; the error, said plainly, if it fails. */
  async function readOne(c) {
    const reader = READERS[c.name];
    const folder = c.account.label.includes(" · ") ? c.account.label.split(" · ").slice(1).join(" · ") : "";
    const { source, items } = await reader.read({ folder });
    const refs = items.map((i) => i.ref);
    for (let i = 0; i < Math.max(items.length, 1); i += BATCH) {
      const last = i + BATCH >= items.length;
      await call(`/connectors/accounts/${c.account.id}/push`, {
        method: "POST",
        body: JSON.stringify({ source, items: items.slice(i, i + BATCH), ...(last ? { keep_only: refs } : {}) }),
      });
    }
    return items.length;
  }

  async function runAll() {
    if (busy) return { ok: false, error: "já estou a ler" };
    busy = true;
    const done = {};
    try {
      const list = await call("/connectors");
      for (const c of list) {
        const reader = READERS[c.name];
        if (!reader || !c.account?.enabled || !c.account.label.startsWith(host)) continue;
        if (reader.mac && process.platform !== "darwin") continue;
        try {
          done[c.name] = await readOne(c);
        } catch (e) {
          done[c.name] = String(e?.message ?? e);
        }
      }
      return { ok: true, done };
    } catch (e) {
      return { ok: false, error: String(e?.message ?? e) }; // not logged in, or the server is down
    } finally {
      busy = false;
    }
  }

  async function connect(name) {
    const reader = READERS[name];
    if (!reader) return { ok: false, error: "não é um conector deste PC" };
    if (reader.mac && process.platform !== "darwin") return { ok: false, error: "só num Mac" };
    let folder = "";
    if (reader.pick) {
      const r = await dialog.showOpenDialog({
        properties: reader.pick === "file" ? ["openFile"] : ["openDirectory"],
        filters: reader.pick === "file" ? [{ name: "export.xml", extensions: ["xml"] }] : undefined,
      });
      if (r.canceled || !r.filePaths[0]) return { ok: false, error: "" };
      folder = r.filePaths[0];
    }
    try {
      await call(`/connectors/${name}/connect`, {
        method: "POST",
        body: JSON.stringify({ device: host, fields: folder ? { folder } : {} }),
      });
    } catch (e) {
      return { ok: false, error: String(e?.message ?? e) };
    }
    return runAll();
  }

  const guard = (handler) => (event, ...args) => {
    if (!trusted(event.senderFrame?.url ?? "")) throw new Error("forbidden");
    return handler(...args);
  };
  ipcMain.handle("connectors:info", guard(() => ({ platform: process.platform, host })));
  ipcMain.handle("connectors:run", guard(() => runAll()));
  ipcMain.handle("connectors:connect", guard((name) => connect(String(name))));

  setTimeout(() => void runAll(), 30_000); // after the login settles
  setInterval(() => void runAll(), EVERY_MS);
}
