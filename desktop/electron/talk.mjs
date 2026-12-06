// Talking to the BAIO from anywhere in Windows: the tray icon (it shows when the wake
// phrase is being listened for: a red dot, and its tooltip says so) and the global talk
// shortcut. The page tells this side its settings (talk:configure); this side tells the
// page when the shortcut goes down or up (talk:key), when Definições are asked for, and
// when the PC is unlocked or wakes up (talk:day: the day's brief, if the user wants it).
import path from "node:path";
import { fileURLToPath } from "node:url";
import { app, BrowserWindow, ipcMain, Menu, nativeImage, powerMonitor, Tray } from "electron";
import { listen, stopListening } from "./shortcut.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const icon = (name) => nativeImage.createFromPath(path.join(here, "assets", name));

let tray = null;
const page = () => BrowserWindow.getAllWindows()[0];

function show(then) {
  const win = page();
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
  if (then) win.webContents.send(then);
}

export function setupTalk(trusted) {
  tray = new Tray(icon("tray.png"));
  tray.setToolTip("BAIO");
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: "Abrir o BAIO", click: () => show() },
      { label: "Definições", click: () => show("talk:settings") },
      { type: "separator" },
      { label: "Sair", click: () => app.quit() },
    ]),
  );
  tray.on("click", () => show());

  ipcMain.handle("talk:configure", (event, { shortcut, wake, listening, name }) => {
    if (!trusted(event.senderFrame?.url ?? "")) throw new Error("forbidden");
    const why = listen(shortcut, (r) => page()?.webContents.send("talk:key", r === "down"));
    if (why) console.warn(why);
    tray?.setImage(icon(listening ? "tray-listening.png" : "tray.png"));
    tray?.setToolTip(
      listening ? `BAIO: a ouvir «olá ${name || "BAIO"}» (desliga em Definições)` : wake ? "BAIO: palavra de ativação em pausa" : "BAIO",
    );
    return { shortcut: why ? "" : shortcut };
  });

  // the day starts: the PC unlocked or woke up (the page tells the brief, once a day, if asked)
  const dayStarts = () => page()?.webContents.send("talk:day");
  powerMonitor.on("unlock-screen", dayStarts);
  powerMonitor.on("resume", dayStarts);

  app.on("will-quit", () => stopListening());
}
