// The page's way to the local voice (window.jarvis.voice in preload.cjs): the models'
// status and download (with progress), and transcribe / speak with them.
import path from "node:path";
import { app, ipcMain } from "electron";
import { speak, transcribe } from "./local.mjs";
import { download, status } from "./models.mjs";

let running = null; // { promise, abort }: one download at a time

export function setupLocalVoice(trusted) {
  const root = path.join(app.getPath("userData"), "voice-models");
  const handle = (channel, fn) =>
    ipcMain.handle(channel, async (event, ...args) => {
      if (!trusted(event.senderFrame?.url ?? "")) throw new Error("forbidden");
      return fn(event, ...args);
    });

  handle("voice:local:status", async () => ({ ...(await status(root)), downloading: !!running }));

  // resolves when done: {ok} or {error, code}; progress arrives as voice:local:progress
  handle("voice:local:download", async (event) => {
    if (!running) {
      const abort = new AbortController();
      let last = 0;
      const onProgress = (p) => {
        const now = Date.now();
        if (now - last < 250 && p.done < p.total) return;
        last = now;
        if (!event.sender.isDestroyed()) event.sender.send("voice:local:progress", p);
      };
      const promise = download(root, { onProgress, signal: abort.signal })
        .then(() => ({ ok: true }))
        .catch((e) => ({ error: e.message, code: e.code ?? "network" }))
        .finally(() => (running = null));
      running = { promise, abort };
    }
    return running.promise;
  });

  handle("voice:local:cancel", () => running?.abort.abort());

  handle("voice:local:transcribe", async (_e, wav) => {
    try {
      return { text: await transcribe(root, wav) };
    } catch (e) {
      return { error: e.message, code: e.code ?? "failed" };
    }
  });

  handle("voice:local:speak", async (_e, text) => {
    try {
      return { wav: new Uint8Array(await speak(root, String(text).slice(0, 600))) };
    } catch (e) {
      return { error: e.message, code: e.code ?? "failed" };
    }
  });
}
