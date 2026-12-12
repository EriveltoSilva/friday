/**
 * Jarvis desktop: the Electron main process.
 *
 * One window, full screen, showing the web app (frontend/, built into src/'s
 * page) with the stage under it (src/). Two ways to run:
 *
 *   dev   --dev-url=http://localhost:5173   the Vite dev server (hot reload);
 *         Vite proxies /api to the backend
 *   prod  (no flag)                          the built files in ../dist, served
 *         on app://jarvis/; /api/* is proxied here to the backend
 *
 * The backend API (port 8000 by default; --backend=URL or BAIO_BACKEND_URL) serves the stage's
 * notes, props, board, presence and voice tokens, for the logged-in user
 * (session.mjs adds the token to every /api call). This computer's files are
 * served here instead, by files.mjs: a backend on a server can't see them.
 *
 * What a normal browser tab can't promise and this window does:
 *   - it never throttles itself when hidden: in desktop mode the stage sits
 *     BEHIND the apps the hand drives, and must keep tracking (the same
 *     reason a browser tab would need special flags);
 *   - camera and microphone are granted without a prompt;
 *   - audio (the "thinking" sound, the voice) plays without a click first.
 *
 * --smoke=<file> (CI, after installing): open the window, build and self-test the hands
 * helper (Windows), write {"window":true,"hands":...} to the file and quit.
 */

import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { app, BrowserWindow, net, protocol, session, shell } from "electron";
import { setupDevice } from "./device/connect.mjs";
import { setupConnectors } from "./connectors/index.mjs";
import { selfTest } from "./device/helper.mjs";
import { registerFileScheme, serveFiles } from "./files.mjs";
import { authorize, setupSession } from "./session.mjs";
import { setupTalk } from "./talk.mjs";
import { setupLocalVoice } from "./voice/ipc.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const arg = (name) => process.argv.find((a) => a.startsWith(`--${name}=`))?.split("=").slice(1).join("=");
const DEV_URL = arg("dev-url");
const BACKEND = (arg("backend") ?? process.env.BAIO_BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const SMOKE = arg("smoke");
const DIST = path.join(here, "..", "dist");

// keep the stage alive in the background, and let it make sound on its own
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
app.commandLine.appendSwitch("disable-renderer-backgrounding");
app.commandLine.appendSwitch("disable-background-timer-throttling");
app.commandLine.appendSwitch("disable-backgrounding-occluded-windows");
app.commandLine.appendSwitch("disable-features", "CalculateNativeWinOcclusion");

// app:// must count as a secure origin, or the camera and microphone are refused
protocol.registerSchemesAsPrivileged([
  { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true } },
  registerFileScheme(),
]);

/** Only our own stage may use the app's powers (files...), never a page it navigated to. */
const trusted = (url) => url.startsWith(DEV_URL ?? "app://jarvis/") || url.startsWith("app://jarvis/");

const MIME = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".css": "text/css",
  ".wasm": "application/wasm",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".task": "application/octet-stream",
};

/** prod: app://jarvis/... -> the built files; app://jarvis/api/... -> the backend. */
function serveApp() {
  protocol.handle("app", async (req) => {
    const url = new URL(req.url);
    if (url.pathname.startsWith("/api/")) {
      const target = BACKEND + "/api/v1" + url.pathname.slice(4) + url.search;
      const body = ["GET", "HEAD"].includes(req.method) ? undefined : await req.arrayBuffer();
      return net.fetch(target, { method: req.method, headers: authorize(req.headers), body });
    }
    const file = path.normalize(path.join(DIST, decodeURIComponent(url.pathname)));
    if (!file.startsWith(DIST)) return new Response("forbidden", { status: 403 });
    // the web app's routes (/chat/42, /hoje...) have no file: they are the page itself
    const page = !path.extname(file) ? path.join(DIST, "index.html") : file;
    try {
      const data = await readFile(page);
      return new Response(data, { headers: { "Content-Type": MIME[path.extname(page)] ?? "application/octet-stream" } });
    } catch {
      return new Response("not found", { status: 404 });
    }
  });
}

function createWindow() {
  const win = new BrowserWindow({
    title: "Jarvis",
    backgroundColor: "#000000",
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      backgroundThrottling: false, // the hand tracking must not slow down when hidden
      preload: path.join(here, "preload.cjs"), // window.jarvis: the files of this computer
      contextIsolation: true,
      sandbox: true,
    },
  });
  win.maximize();
  win.once("ready-to-show", () => win.show());

  // F11 full screen, F12 developer tools, Ctrl+R reload (plain R is the stage's)
  win.webContents.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown") return;
    if (input.key === "F11") win.setFullScreen(!win.isFullScreen());
    else if (input.key === "F12") win.webContents.toggleDevTools();
    else if (input.control && input.key.toLowerCase() === "r") win.webContents.reload();
    else return;
    event.preventDefault();
  });

  // links that leave the stage open in the normal browser
  win.webContents.setWindowOpenHandler(({ url }) => {
    void shell.openExternal(url);
    return { action: "deny" };
  });

  // the window never leaves the app (a connector's sign-in page...): such a link opens in the browser
  win.webContents.on("will-navigate", (event, url) => {
    if (trusted(url)) return;
    event.preventDefault();
    void shell.openExternal(url);
  });

  void win.loadURL(DEV_URL ?? "app://jarvis/");
  if (SMOKE) smoke(win);
}

/** The installed app starts: its page loads and the hands helper builds (CI). */
function smoke(win) {
  const fail = setTimeout(() => app.exit(1), 120_000);
  win.webContents.once("did-finish-load", async () => {
    const hands = process.platform === "win32" ? await selfTest(path.join(app.getPath("userData"), "hands")) : "skipped";
    await writeFile(SMOKE, JSON.stringify({ window: true, hands }));
    clearTimeout(fail);
    app.exit(hands === "skipped" || hands === "ok" ? 0 : 1);
  });
}

app.whenReady().then(async () => {
  // the stage needs the camera (hands) and the microphone (voice): no prompt
  session.defaultSession.setPermissionRequestHandler((_wc, permission, done) =>
    done(["media", "speaker-selection"].includes(permission)),
  );
  session.defaultSession.setPermissionCheckHandler((_wc, permission) => permission === "media");
  serveFiles(trusted);
  await setupSession(BACKEND, trusted, DEV_URL?.replace(/\/$/, ""));
  setupLocalVoice(trusted);
  setupTalk(trusted);
  setupDevice(BACKEND, authorize, trusted);
  setupConnectors(BACKEND, authorize, trusted);
  if (!DEV_URL) serveApp();
  createWindow();
});

app.on("window-all-closed", () => app.quit());
