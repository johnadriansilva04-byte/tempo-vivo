const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("pracinha", {
  invoke: (cmd, args) => ipcRenderer.invoke(cmd, args),
  onCursorPos: (cb) => {
    const handler = (_e, pos) => cb(pos);
    ipcRenderer.on("cursor-pos", handler);
    return () => ipcRenderer.removeListener("cursor-pos", handler);
  },
  onVoiceTrigger: (cb) => {
    const handler = () => cb();
    ipcRenderer.on("voice-trigger", handler);
    return () => ipcRenderer.removeListener("voice-trigger", handler);
  },
  onWidgetVisibility: (cb) => {
    const handler = (_e, visible) => cb(!!visible);
    ipcRenderer.on("widget-visibility", handler);
    return () => ipcRenderer.removeListener("widget-visibility", handler);
  },
});
