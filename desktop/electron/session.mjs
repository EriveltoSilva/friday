/**
 * The desktop's login: the same account as the web app.
 *
 * The token never reaches the page. The main process logs in (POST
 * /auth/token), keeps the token encrypted with the OS keychain
 * (safeStorage) in the app's data folder, and adds it to every /api call:
 * in dev through webRequest (the Vite proxy), in prod in the app:// proxy
 * (authorize). The page only asks: who am I? log in, log out. The web app's
 * login page gets the token from the backend itself and hands it over here
 * (session:adopt); the page does not keep it.
 */

import { readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { app, ipcMain, net, safeStorage, session } from "electron";

let token = null;
const file = () => path.join(app.getPath("userData"), "session.bin");

async function load() {
  try {
    const data = await readFile(file());
    token = safeStorage.isEncryptionAvailable() ? safeStorage.decryptString(data) : null;
  } catch {
    token = null;
  }
}

async function save(value) {
  token = value;
  if (!value) return rm(file(), { force: true });
  // no keychain (some Linux setups): keep it in memory only, never in plain text
  if (safeStorage.isEncryptionAvailable()) await writeFile(file(), safeStorage.encryptString(value));
}

/** The headers of a request to the backend, with the session when there is one. */
export function authorize(headers) {
  const out = new Headers(headers);
  if (token) out.set("Authorization", `Bearer ${token}`);
  return out;
}

async function backend(base, route, init = {}) {
  const res = await net.fetch(base + "/api/v1" + route, { ...init, headers: authorize(init.headers) });
  const body = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, body };
}

const detail = (body) => (typeof body.detail === "string" ? body.detail : "Não foi possível entrar.");

/**
 * Wire the session: IPC for the page, and the header on /api requests.
 * `trusted(url)` says whether a page may use it; `devUrl` is the Vite server, if any.
 */
export async function setupSession(base, trusted, devUrl) {
  await load();

  if (devUrl) {
    session.defaultSession.webRequest.onBeforeSendHeaders({ urls: [`${devUrl}/api/*`] }, (details, done) => {
      if (token) details.requestHeaders.Authorization = `Bearer ${token}`;
      done({ requestHeaders: details.requestHeaders });
    });
  }

  const guard = (handler) => (event, ...args) => {
    if (!trusted(event.senderFrame?.url ?? "")) throw new Error("forbidden");
    return handler(...args);
  };

  ipcMain.handle(
    "session:me",
    guard(async () => {
      if (!token) return null;
      try {
        const r = await backend(base, "/auth/me");
        if (r.status === 401) await save(null);
        return r.ok ? r.body : null;
      } catch {
        return { offline: true }; // the backend is down: keep the session for later
      }
    }),
  );

  ipcMain.handle(
    "session:login",
    guard(async (username, password) => {
      if (typeof username !== "string" || typeof password !== "string") return { error: "Pedido inválido." };
      try {
        const r = await backend(base, "/auth/token", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, password }),
        });
        if (!r.ok) return { error: detail(r.body) };
        await save(r.body.access_token);
        return { ok: true };
      } catch {
        return { error: "O servidor do BAIO não responde." };
      }
    }),
  );

  // the login page (src/web/pages/login-page.tsx) gets the token itself: keep it here, once
  // the backend says it is good, and the page forgets it (desktop/src/lib/auth.ts)
  ipcMain.handle(
    "session:adopt",
    guard(async (value) => {
      if (typeof value !== "string" || !value) return { error: "Pedido inválido." };
      try {
        const res = await net.fetch(base + "/api/v1/auth/me", { headers: { Authorization: `Bearer ${value}` } });
        if (!res.ok) return { error: `Sessão recusada pelo servidor (${res.status}).` };
        const me = await res.json();
        await save(value);
        return { ok: true, me };
      } catch {
        return { error: "O servidor do BAIO não responde." };
      }
    }),
  );

  ipcMain.handle(
    "session:logout",
    guard(() => save(null)),
  );
}
