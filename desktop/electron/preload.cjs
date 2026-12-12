// What the stage page may ask the app for (as window.jarvis). Kept tiny on
// purpose: each function is one IPC call that main.mjs checks and answers.
// CommonJS: a sandboxed preload can't be an ES module.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("jarvis", {
  fs: {
    places: () => ipcRenderer.invoke("fs:places"),
    list: (path, hidden) => ipcRenderer.invoke("fs:list", path, hidden),
    stat: (path) => ipcRenderer.invoke("fs:stat", path),
    text: (path) => ipcRenderer.invoke("fs:text", path),
    open: (path) => ipcRenderer.invoke("fs:open", path),
  },
  // the login: the token itself stays in the main process
  session: {
    me: () => ipcRenderer.invoke("session:me"),
    login: (username, password) => ipcRenderer.invoke("session:login", username, password),
    adopt: (token) => ipcRenderer.invoke("session:adopt", token),
    logout: () => ipcRenderer.invoke("session:logout"),
  },
  // the offline voice (Parakeet, Silero, Piper on this PC)
  voice: {
    status: () => ipcRenderer.invoke("voice:local:status"),
    download: () => ipcRenderer.invoke("voice:local:download"),
    cancel: () => ipcRenderer.invoke("voice:local:cancel"),
    onProgress: (fn) => {
      const listener = (_e, p) => fn(p);
      ipcRenderer.on("voice:local:progress", listener);
      return () => ipcRenderer.removeListener("voice:local:progress", listener);
    },
    transcribe: (wav) => ipcRenderer.invoke("voice:local:transcribe", wav),
    speak: (text) => ipcRenderer.invoke("voice:local:speak", text),
  },
  // "O meu agente": what is read on this PC (electron/connectors)
  connectors: {
    info: () => ipcRenderer.invoke("connectors:info"),
    run: () => ipcRenderer.invoke("connectors:run"),
    connect: (name) => ipcRenderer.invoke("connectors:connect", name),
  },
  // this PC as one of the user's devices: the agent's hands (electron/device)
  device: {
    status: () => ipcRenderer.invoke("device:status"),
    pair: () => ipcRenderer.invoke("device:pair"),
    unpair: () => ipcRenderer.invoke("device:unpair"),
    stop: () => ipcRenderer.invoke("device:stop"),
    chooseFolder: () => ipcRenderer.invoke("device:choose-folder"),
    ollama: () => ipcRenderer.invoke("device:ollama"),
  },
  // the tray and the global talk shortcut (electron/talk.mjs)
  talk: {
    configure: (c) => ipcRenderer.invoke("talk:configure", c),
    onKey: (fn) => {
      const listener = (_e, down) => fn(down);
      ipcRenderer.on("talk:key", listener);
      return () => ipcRenderer.removeListener("talk:key", listener);
    },
    onOpenSettings: (fn) => {
      const listener = () => fn();
      ipcRenderer.on("talk:settings", listener);
      return () => ipcRenderer.removeListener("talk:settings", listener);
    },
    onDay: (fn) => {
      const listener = () => fn();
      ipcRenderer.on("talk:day", listener);
      return () => ipcRenderer.removeListener("talk:day", listener);
    },
  },
});
