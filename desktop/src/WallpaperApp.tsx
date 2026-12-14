import React, { useEffect } from "react";
import { invoke } from "./bridge";
import { wsClient } from "./ws/client";
import { useWinnyStore } from "./store/winnyStore";
import { PracinhaFace } from "./components/PracinhaFace";
import { usePatienceSync } from "./lib/patience";

interface SidecarConnectionInfo {
  port: number;
  token: string;
  status: string;
}

/**
 * Desktop-wallpaper layer: the same face, faint and small, behind app windows.
 * It only listens (state/amplitude) and never sends commands.
 */
export const WallpaperApp: React.FC = () => {
  const setCursorPos = useWinnyStore((s) => s.setCursorPos);

  // Viewer only: the main window owns the patience clock.
  usePatienceSync(false);

  useEffect(() => {
    if (window.pracinha?.onCursorPos) {
      return window.pracinha.onCursorPos((pos) => setCursorPos(pos));
    }
  }, [setCursorPos]);

  useEffect(() => {
    let cancelled = false;
    let timer: number | null = null;

    async function checkSidecar() {
      try {
        const info = await invoke<SidecarConnectionInfo>("get_sidecar_connection");
        if (cancelled || !info?.port || !info?.token) return;
        const store = useWinnyStore.getState();
        if (
          store.port !== info.port ||
          store.status === "disconnected" ||
          store.status === "error"
        ) {
          wsClient.connect(info.port, info.token);
        }
      } catch (_err) {}
    }

    checkSidecar();
    timer = window.setInterval(checkSidecar, 2500);
    return () => {
      cancelled = true;
      if (timer !== null) window.clearInterval(timer);
    };
  }, []);

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        // Semi-transparent so desktop icons stay visible "behind" her —
        // a normal window can never go below the icon layer, but icons
        // show through translucent pixels just fine.
        background: "rgba(3,9,6,0.35)",
        pointerEvents: "none",
        overflow: "hidden",
      }}
    >
      <PracinhaFace variant="wallpaper" />
    </div>
  );
};

export default WallpaperApp;
