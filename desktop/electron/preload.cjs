const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("pracinha", {
  invoke: (cmd, args) => ipcRenderer.invoke(cmd, args),
  onCursorPos: (cb) => {
    const handler = (_e, pos) => cb(pos);
    ipcRenderer.on("cursor-pos", handler);
    return () => ipcRenderer.removeListener("cursor-pos", handler);
  },
});
