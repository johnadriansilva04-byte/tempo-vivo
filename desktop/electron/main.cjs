// Pracinha — Electron main process.
// Supervises the Python sidecar (core/main.py) and owns the transparent
// always-on-top overlay window.

const { app, BrowserWindow, ipcMain, screen, nativeImage, globalShortcut } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const crypto = require("crypto");
const fs = require("fs");
const readline = require("readline");

const PROJECT_ROOT = path.resolve(__dirname, "..", "..");
const IS_DEV = !app.isPackaged && process.env.PRACINHA_DEV !== "0";
const CORE_DIR = app.isPackaged
  ? path.join(process.resourcesPath, "sidecar")
  : path.join(PROJECT_ROOT, "core");

let mainWindow = null;
let wallpaperWindow = null;
let wallpaperKeepBottomTimer = null;
let sidecar = null;
let sidecarInfo = { port: 0, token: "", status: "initializing" };
let cursorPollTimer = null;

function resolveSidecar() {
  if (app.isPackaged) {
    const exe = path.join(CORE_DIR, "pracinha-core.exe");
    if (fs.existsSync(exe)) {
      return { command: exe, args: [], cwd: process.resourcesPath };
    }
  }
  const venvPy = path.join(CORE_DIR, ".venv", "Scripts", "python.exe");
  const py = fs.existsSync(venvPy) ? venvPy : "python";
  return { command: py, args: ["main.py"], cwd: CORE_DIR };
}

function appLoginCommand() {
  if (app.isPackaged) return `"${process.execPath}"`;
  // In dev, process.execPath is electron.exe; point it at the desktop app.
  return `"${process.execPath}" "${path.resolve(__dirname, "..")}"`;
}

function startSidecar() {
  const token = `pracinha-tok-${crypto.randomUUID()}`;
  const sidecarCmd = resolveSidecar();
  const child = spawn(
    sidecarCmd.command,
    [...sidecarCmd.args, "--port", "0", "--token", token],
    {
      cwd: sidecarCmd.cwd,
      env: {
        ...process.env,
        HF_HUB_DISABLE_XET: "1",
        PRACINHA_APP_EXE: appLoginCommand(),
      },
      stdio: ["ignore", "pipe", "inherit"],
    }
  );
  sidecar = child;
  sidecarInfo = { port: 0, token, status: "starting" };

  const rl = readline.createInterface({ input: child.stdout });
  rl.on("line", (line) => {
    const t = line.trim();
    if (t.startsWith("WINNY_PORT=")) {
      sidecarInfo.port = parseInt(t.slice("WINNY_PORT=".length), 10);
      sidecarInfo.status = "running";
      console.log("[Pracinha] sidecar ready on port", sidecarInfo.port);
    } else {
      console.log("[sidecar]", t);
    }
  });

  child.on("exit", (code) => {
    console.error(`[Pracinha] sidecar exited (${code}), restarting in 2s`);
    sidecarInfo.status = "crashed";
    sidecar = null;
    if (!app.isQuitting) setTimeout(startSidecar, 2000);
  });
  child.on("error", (err) => {
    console.error("[Pracinha] sidecar spawn error:", err);
    sidecarInfo.status = "failed";
  });
}

function calcBounds(win, width, height, position) {
  const display = screen.getDisplayMatching(win.getBounds());
  const wa = display.workArea; // excludes taskbar
  const scale = display.scaleFactor || 1;
  const w = Math.round(width * scale);
  const h = Math.round(height * scale);
  const marginX = Math.round(20 * scale);
  const marginY = Math.round(24 * scale);

  let x, y;
  switch (position) {
    case "center":
      x = wa.x + Math.round((wa.width - w) / 2);
      y = wa.y + Math.round((wa.height - h) / 2);
      break;
    case "bottom_left":
      x = wa.x + marginX;
      y = wa.y + wa.height - h - marginY;
      break;
    case "bottom_center":
      x = wa.x + Math.round((wa.width - w) / 2);
      y = wa.y + wa.height - h - marginY;
      break;
    case "top_right":
      x = wa.x + wa.width - w - marginX;
      y = wa.y + marginY;
      break;
    case "top_left":
      x = wa.x + marginX;
      y = wa.y + marginY;
      break;
    case "fullscreen":
      x = wa.x; y = wa.y;
      return { x, y, width: wa.width, height: wa.height };
    default: // bottom_right
      x = wa.x + wa.width - w - marginX;
      y = wa.y + wa.height - h - marginY;
  }
  return { x, y, width: w, height: h };
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 220,
    height: 240,
    frame: false,
    transparent: true,
    hasShadow: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: true,
    movable: true,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    backgroundColor: "#00000000",
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  // Start bottom-right like the original supervisor did. The window is
  // click-through until the renderer finds the cursor over a control.
  const b = calcBounds(mainWindow, 220, 240, "bottom_right");
  mainWindow.setBounds(b);
  mainWindow.setIgnoreMouseEvents(true, { forward: true });

  if (IS_DEV) {
    mainWindow.loadURL("http://localhost:1420");
  } else {
    mainWindow.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }

  // Global cursor polling for the fullscreen eye (works even when
  // the window ignores mouse events).
  cursorPollTimer = setInterval(() => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    try {
      const p = screen.getCursorScreenPoint();
      mainWindow.webContents.send("cursor-pos", { x: p.x, y: p.y });
    } catch (_) {}
  }, 50);

  mainWindow.on("closed", () => {
    mainWindow = null;
    if (cursorPollTimer) clearInterval(cursorPollTimer);
  });
}

function createWallpaperWindow() {
  if (wallpaperWindow && !wallpaperWindow.isDestroyed()) return;
  const b = screen.getPrimaryDisplay().bounds;
  wallpaperWindow = new BrowserWindow({
    x: b.x,
    y: b.y,
    width: b.width,
    height: b.height,
    frame: false,
    transparent: false,
    hasShadow: false,
    alwaysOnTop: false,
    skipTaskbar: true,
    focusable: false,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    show: false,
    backgroundColor: "#04070d",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      backgroundThrottling: false,
    },
  });

  // It is decoration, never a click target.
  wallpaperWindow.setIgnoreMouseEvents(true);
  wallpaperWindow.setMenuBarVisibility(false);

  if (IS_DEV) {
    wallpaperWindow.loadURL("http://localhost:1420/?wallpaper=1");
  } else {
    wallpaperWindow.loadFile(path.join(__dirname, "..", "dist", "index.html"), {
      query: { wallpaper: "1" },
    });
  }

  wallpaperWindow.webContents.once("did-finish-load", () => {
    if (wallpaperWindow && !wallpaperWindow.isDestroyed()) {
      wallpaperWindow.showInactive();
      // Keep it under real app windows, like a wallpaper.
      try { wallpaperWindow.moveBottom(); } catch (_) {}
    }
  });
  // Re-assert bottom z-order periodically so no app ever ends up under her.
  wallpaperKeepBottomTimer = setInterval(() => {
    if (wallpaperWindow && !wallpaperWindow.isDestroyed()) {
      try { wallpaperWindow.moveBottom(); } catch (_) {}
    }
  }, 4000);
  wallpaperWindow.on("closed", () => {
    wallpaperWindow = null;
    if (wallpaperKeepBottomTimer) {
      clearInterval(wallpaperKeepBottomTimer);
      wallpaperKeepBottomTimer = null;
    }
  });
}

function closeWallpaperWindow() {
  if (wallpaperWindow && !wallpaperWindow.isDestroyed()) wallpaperWindow.close();
  wallpaperWindow = null;
}

// ---- IPC: mirrors the Tauri commands the frontend already calls ----

ipcMain.handle("get_sidecar_connection", () => sidecarInfo);
ipcMain.handle("ping_sidecar_supervisor", () =>
  `Supervisor active. Sidecar status: ${sidecarInfo.status}, port: ${sidecarInfo.port}`
);

ipcMain.handle("set_window_bounds", (_e, { width, height, position }) => {
  if (!mainWindow) return;
  const bounds = calcBounds(mainWindow, width, height, position || "bottom_right");
  mainWindow.setBounds(bounds);
});

ipcMain.handle("set_screen_position", (_e, { position }) => {
  if (!mainWindow) return;
  const [w, h] = mainWindow.getSize();
  const scale = mainWindow.webContents.getZoomFactor() || 1;
  const bounds = calcBounds(mainWindow, w / scale, h / scale, position);
  mainWindow.setPosition(bounds.x, bounds.y);
});

ipcMain.handle("set_window_position", (_e, { x, y }) => {
  if (!mainWindow) return;
  mainWindow.setPosition(Math.round(x), Math.round(y));
});

ipcMain.handle("set_wallpaper_mode", (_e, { enabled }) => {
  if (enabled) createWallpaperWindow();
  else closeWallpaperWindow();
});

// The corner widget is hidden until Pracinha is actually called
// (hotkey, wake word, onboarding). The renderer drives show/hide.
function notifyWidgetVisibility() {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("widget-visibility", mainWindow.isVisible());
  }
}

ipcMain.handle("show_widget", () => {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const b = calcBounds(mainWindow, 150, 170, "bottom_right");
  mainWindow.setBounds(b);
  mainWindow.showInactive();
  // One face at a time: the wallpaper face steps aside while the
  // corner widget is on screen, and comes back when it hides.
  if (wallpaperWindow && !wallpaperWindow.isDestroyed() && wallpaperWindow.isVisible()) {
    wallpaperWindow.hide();
  }
  notifyWidgetVisibility();
});

ipcMain.handle("hide_widget", () => {
  if (!mainWindow || mainWindow.isDestroyed() || isQuitting) return;
  mainWindow.hide();
  if (wallpaperWindow && !wallpaperWindow.isDestroyed() && !wallpaperWindow.isVisible()) {
    wallpaperWindow.showInactive();
  }
  notifyWidgetVisibility();
});

ipcMain.handle("set_ignore_cursor_events", (_e, { ignore, forward }) => {
  if (!mainWindow) return;
  mainWindow.setIgnoreMouseEvents(!!ignore, { forward: !!forward });
});

ipcMain.handle("set_presence_fullscreen", (_e, { enabled }) => {
  if (!mainWindow) return;
  if (enabled) {
    const b = calcBounds(mainWindow, 0, 0, "fullscreen");
    mainWindow.setBounds(b);
    mainWindow.setAlwaysOnTop(true, "screen-saver");
  } else {
    mainWindow.setAlwaysOnTop(true, "floating");
  }
});

function registerVoiceHotkey() {
  // Ctrl+Space (and legacy Ctrl+Shift+Space): toggle the mic / call Pracinha.
  for (const accel of ["Control+Space", "Control+Shift+Space"]) {
    const ok = globalShortcut.register(accel, () => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send("voice-trigger");
      }
    });
    if (!ok) {
      console.warn(`[pracinha] ${accel} is already used by another app.`);
    }
  }

  // Ctrl+P: show/hide the corner widget on demand.
  const okP = globalShortcut.register("Control+P", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (mainWindow.isVisible()) {
      mainWindow.hide();
      if (wallpaperWindow && !wallpaperWindow.isDestroyed() && !wallpaperWindow.isVisible()) {
        wallpaperWindow.showInactive();
      }
    } else {
      const b = calcBounds(mainWindow, 150, 170, "bottom_right");
      mainWindow.setBounds(b);
      mainWindow.showInactive();
      if (wallpaperWindow && !wallpaperWindow.isDestroyed() && wallpaperWindow.isVisible()) {
        wallpaperWindow.hide();
      }
    }
    notifyWidgetVisibility();
  });
  if (!okP) {
    console.warn("[pracinha] Control+P is already used by another app.");
  }
}

app.whenReady().then(() => {
  // Pracinha is a companion: she boots with Windows once packaged.
  if (app.isPackaged) {
    try { app.setLoginItemSettings({ openAtLogin: true }); } catch (_) {}
  }
  startSidecar();
  createWindow();
  registerVoiceHotkey();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  // Keep running in background like a companion should — hide instead of quit
  if (mainWindow === null) app.quit();
});

let isQuitting = false;
app.on("will-quit", () => {
  globalShortcut.unregisterAll();
});
app.on("before-quit", () => {
  isQuitting = true;
  closeWallpaperWindow();
  if (sidecar) {
    try { sidecar.kill(); } catch (_) {}
  }
});
