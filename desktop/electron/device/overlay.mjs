/**
 * Showing what the BAIO is doing on the PC, and stopping it.
 *
 *   - a transparent window over every screen that lets clicks through and is left out of
 *     screenshots (setContentProtection): a ring jumps to each step's target, and guides
 *     (pc_guide) draw numbered rings with their labels;
 *   - a small PARAR window, always on top, while a plan runs; Ctrl+Alt+P does the same.
 *     (Touching the mouse or keyboard also stops the helper by itself.)
 *
 * The helper speaks in physical pixels; Electron places windows in DIPs (screenToDipRect).
 */

import { BrowserWindow, globalShortcut, screen } from "electron";

export const STOP_SHORTCUT = "Control+Alt+P";
const GUIDE_MS = 60_000;

const PAGE = `<!doctype html><meta charset="utf-8"><style>
html,body{margin:0;background:transparent;overflow:hidden;font:600 14px system-ui,sans-serif}
.ring{position:absolute;border:3px solid #2dd4bf;border-radius:10px;box-shadow:0 0 0 4px #2dd4bf55;
transition:all .25s ease}
.tag{position:absolute;transform:translateY(-110%);background:#0f172a;color:#fff;padding:3px 8px;
border-radius:6px;white-space:nowrap}
</style><body><script>
function draw(items){document.body.innerHTML="";for(const it of items){const r=document.createElement("div");
r.className="ring";Object.assign(r.style,{left:it.x-6+"px",top:it.y-6+"px",width:it.w+12+"px",height:it.h+12+"px"});
document.body.appendChild(r);if(it.label){const t=document.createElement("div");t.className="tag";
t.textContent=it.label;Object.assign(t.style,{left:it.x+"px",top:it.y-8+"px"});document.body.appendChild(t);}}}
</script>`;

const STOP_PAGE = `<!doctype html><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:transparent;font:700 15px system-ui,sans-serif}
button{width:100%;height:100%;border:0;border-radius:12px;background:#dc2626;color:#fff;cursor:pointer;font:inherit}
small{display:block;font-weight:400;font-size:11px;opacity:.85}
</style><button onclick="document.title='stop'">PARAR<small>ou Ctrl+Alt+P · ou mexe no rato</small></button>`;

const page = (html) => "data:text/html;charset=utf-8," + encodeURIComponent(html);

function desktopBounds() {
  const all = screen.getAllDisplays().map((d) => d.bounds);
  const x = Math.min(...all.map((b) => b.x));
  const y = Math.min(...all.map((b) => b.y));
  return {
    x,
    y,
    width: Math.max(...all.map((b) => b.x + b.width)) - x,
    height: Math.max(...all.map((b) => b.y + b.height)) - y,
  };
}

export function createOverlay(onStop) {
  let rings = null;
  let stopBtn = null;
  let origin = { x: 0, y: 0 };
  let guideTimer = null;

  function ringsWindow() {
    if (rings && !rings.isDestroyed()) return rings;
    const b = desktopBounds();
    origin = { x: b.x, y: b.y };
    rings = new BrowserWindow({
      ...b,
      transparent: true,
      frame: false,
      focusable: false,
      skipTaskbar: true,
      alwaysOnTop: true,
      hasShadow: false,
      resizable: false,
      webPreferences: { sandbox: true, contextIsolation: true },
    });
    rings.setIgnoreMouseEvents(true);
    rings.setContentProtection(true); // never in a screenshot (ours or anyone's)
    rings.setAlwaysOnTop(true, "screen-saver");
    void rings.loadURL(page(PAGE));
    return rings;
  }

  function toLocal(rect) {
    if (!Array.isArray(rect) || rect.length !== 4) return null;
    const [x, y, width, height] = rect;
    const d = process.platform === "win32" ? screen.screenToDipRect(null, { x, y, width, height }) : { x, y, width, height };
    return { x: d.x - origin.x, y: d.y - origin.y, w: d.width, h: d.height };
  }

  function draw(items) {
    const win = ringsWindow();
    const run = () => win.webContents.executeJavaScript(`draw(${JSON.stringify(items)})`).catch(() => {});
    if (win.webContents.isLoading()) win.webContents.once("did-finish-load", run);
    else void run();
    win.showInactive();
  }

  function showStop() {
    if (!stopBtn || stopBtn.isDestroyed()) {
      const area = screen.getPrimaryDisplay().workArea;
      stopBtn = new BrowserWindow({
        x: area.x + Math.round(area.width / 2) - 110,
        y: area.y + 16,
        width: 220,
        height: 58,
        transparent: true,
        frame: false,
        focusable: false,
        skipTaskbar: true,
        alwaysOnTop: true,
        resizable: false,
        webPreferences: { sandbox: true, contextIsolation: true },
      });
      stopBtn.setContentProtection(true);
      stopBtn.setAlwaysOnTop(true, "screen-saver");
      stopBtn.on("page-title-updated", (_e, title) => title === "stop" && onStop());
      void stopBtn.loadURL(page(STOP_PAGE));
    }
    stopBtn.showInactive();
    if (!globalShortcut.isRegistered(STOP_SHORTCUT)) globalShortcut.register(STOP_SHORTCUT, onStop);
  }

  return {
    /** A plan started: the PARAR button, and the rings follow its steps. */
    start() {
      clearTimeout(guideTimer);
      showStop();
    },
    /** A progress event from the helper. */
    step(ev) {
      const at = toLocal(ev?.rect);
      if (ev?.ev === "step" && at) draw([at]);
    },
    /** Rings with labels, until the user is done (or a minute). */
    guide(marks) {
      clearTimeout(guideTimer);
      draw(marks.map((m) => ({ ...toLocal(m.rect), label: m.label })).filter((m) => m.w));
      guideTimer = setTimeout(() => rings?.hide(), GUIDE_MS);
    },
    /** The plan ended (or was stopped). */
    end() {
      if (globalShortcut.isRegistered(STOP_SHORTCUT)) globalShortcut.unregister(STOP_SHORTCUT);
      if (stopBtn && !stopBtn.isDestroyed()) stopBtn.hide();
      if (rings && !rings.isDestroyed()) rings.hide();
    },
  };
}
