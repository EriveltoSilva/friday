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
});
