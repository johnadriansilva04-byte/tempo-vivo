import React, { useCallback, useState, useEffect, useRef } from "react";
import { invoke } from "./bridge";
import { wsClient } from "./ws/client";
import { useWinnyStore } from "./store/winnyStore";
import { PracinhaFace } from "./components/PracinhaFace";
import { CompactInputBar } from "./components/CompactInputBar";
import { OnboardingWizard } from "./components/OnboardingWizard";
import { useClickThrough } from "./lib/useClickThrough";
import { usePatienceSync, noteInteraction } from "./lib/patience";
import "./styles/winny.css";

interface SidecarConnectionInfo {
  port: number;
  token: string;
  status: string;
}

export const App: React.FC = () => {
  const {
    isChatOpen,
    setChatOpen,
    setMascotState,
    currentStreamingText,
    activeTools,
    mascotState,
    pendingConfirmation,
    setPendingConfirmation,
    isAwaitingResponse,
    cursorPos,
    setCursorPos,
    messages,
    lastError,
  } = useWinnyStore();

  const [isMessageBoxOpen, setIsMessageBoxOpen] = useState(false);
  const [wallpaperMode] = useState(
    () => localStorage.getItem("pracinha_wallpaper") !== "false"
  );
  const [isOnboardingOpen, setIsOnboardingOpen] = useState(() => {
    return localStorage.getItem("pracinha_onboarding_completed") !== "true";
  });
  const collapseTimerRef = useRef<number | null>(null);
  const wasBusyRef = useRef(false);

  // Every command (typed or spoken) wears her patience down. The store adds a
  // user message for both paths, so this is the single place to count them.
  const userMessageCount = messages.filter((m) => m.sender === "user").length;
  const prevUserCount = useRef(userMessageCount);
  useEffect(() => {
    if (userMessageCount > prevUserCount.current) noteInteraction(-8);
    prevUserCount.current = userMessageCount;
  }, [userMessageCount]);

  useEffect(() => {
    if (lastError) noteInteraction(-15);
  }, [lastError]);

  usePatienceSync(true);

  // Global cursor feed for eye tracking (Electron main polls OS cursor)
  useEffect(() => {
    if (window.pracinha?.onCursorPos) {
      return window.pracinha.onCursorPos((pos) => setCursorPos(pos));
    }
  }, [setCursorPos]);

  // ---- Window management ----
  // The fullscreen face lives in the dedicated wallpaper window behind
  // all apps. This window is always the small corner widget (or the
  // onboarding card on first run) — it never takes over the screen.
  useClickThrough(isOnboardingOpen ? "capture" : "hover");

  useEffect(() => {
    if (isOnboardingOpen) {
      invoke("show_widget").catch(() => {});
      // near-fullscreen centered card for setup
      invoke("set_window_bounds", { width: 900, height: 760, position: "center" }).catch(() => {});
    } else if (isChatOpen) {
      invoke("show_widget").catch(() => {});
      invoke("set_window_bounds", { width: 360, height: 420, position: "bottom_right" }).catch(() => {});
    } else {
      // compact face only — tiny and still, bottom-right corner
      invoke("set_window_bounds", { width: 150, height: 170, position: "bottom_right" }).catch(() => {});
    }
  }, [isChatOpen, isOnboardingOpen]);

  // Visibility: the wallpaper face IS her on the desktop — she reacts
  // there (eyes, mouth, mood color) without the corner widget ever
  // appearing. The widget only shows when the user explicitly summons
  // it (Ctrl+P), opens chat, finishes onboarding, or a T2 confirmation
  // needs an answer. It auto-hides ~10s after going idle.
  const ACTIVE_STATES = new Set([
    "listening", "thinking", "speaking", "working", "happy", "error",
  ]);
  useEffect(() => {
    if (isOnboardingOpen || isChatOpen) {
      invoke("show_widget").catch(() => {});
    }
  }, [isOnboardingOpen, isChatOpen]);

  // Main reports every show/hide so the auto-hide timer can arm even
  // when the widget was summoned manually (Ctrl+P) while she is idle.
  const [widgetVisible, setWidgetVisible] = useState(false);
  useEffect(() => {
    if (!window.pracinha?.onWidgetVisibility) return;
    return window.pracinha.onWidgetVisibility(setWidgetVisible);
  }, []);

  // A pending T2 confirmation keeps her on screen — no auto-hide.
  useEffect(() => {
    if (pendingConfirmation) invoke("show_widget").catch(() => {});
  }, [pendingConfirmation]);

  useEffect(() => {
    if (isOnboardingOpen || isChatOpen || !widgetVisible || pendingConfirmation) return;
    if (ACTIVE_STATES.has(mascotState)) return;
    const t = window.setTimeout(() => {
      invoke("hide_widget").catch(() => {});
    }, 10000);
    return () => window.clearTimeout(t);
  }, [mascotState, isOnboardingOpen, isChatOpen, widgetVisible, pendingConfirmation]);

  // Clear the chip when the sidecar's own timeout fires (~30s) so it
  // never lingers after the request is already dead.
  useEffect(() => {
    if (!pendingConfirmation) return;
    const t = window.setTimeout(() => {
      const cur = useWinnyStore.getState().pendingConfirmation;
      if (cur && cur.actionId === pendingConfirmation.actionId) {
        setPendingConfirmation(null);
      }
    }, (pendingConfirmation.timeoutSeconds || 30) * 1000);
    return () => window.clearTimeout(t);
  }, [pendingConfirmation, setPendingConfirmation]);

  // Desktop wallpaper layer: permanent — face + green code rain behind
  // every app window, click-through, never closes on its own.
  useEffect(() => {
    localStorage.setItem("pracinha_wallpaper", String(wallpaperMode));
    invoke("set_wallpaper_mode", { enabled: wallpaperMode }).catch(() => {});
  }, [wallpaperMode]);

  // Connect to sidecar supervisor & poll status
  useEffect(() => {
    let pollInterval: number | null = null;
    let isCancelled = false;

    async function checkSidecar() {
      try {
        const info = await invoke<SidecarConnectionInfo>("get_sidecar_connection");
        if (isCancelled) return;
        if (info && info.port > 0 && info.token) {
          const currentStore = useWinnyStore.getState();
          if (
            currentStore.port !== info.port ||
            currentStore.status === "disconnected" ||
            currentStore.status === "error"
          ) {
            wsClient.connect(info.port, info.token);
          }
        }
      } catch (_err) {}
    }

    checkSidecar();
    pollInterval = window.setInterval(checkSidecar, 2000);
    return () => {
      isCancelled = true;
      if (pollInterval) clearInterval(pollInterval);
    };
  }, []);

  // Hotkeys: Escape closes panels, Enter/Escape answer her confirmation
  // prompt. Ctrl+Space is the GLOBAL mic trigger (Electron main).
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const typing = !!target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA");

      const conf = useWinnyStore.getState().pendingConfirmation;
      if (conf && !typing) {
        if (e.key === "Enter") {
          e.preventDefault();
          wsClient.sendConfirmResponse(conf.actionId, true);
          setPendingConfirmation(null);
          return;
        }
        if (e.key === "Escape") {
          e.preventDefault();
          wsClient.sendConfirmResponse(conf.actionId, false);
          setPendingConfirmation(null);
          return;
        }
      }
      if (e.key === "Escape") {
        if (isChatOpen) setChatOpen(false);
        if (isMessageBoxOpen) setIsMessageBoxOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isChatOpen, setChatOpen, isMessageBoxOpen, setPendingConfirmation]);

  const toggleMic = useCallback(() => {
    const state = useWinnyStore.getState();
    if (state.mascotState === "listening") {
      wsClient.sendVoicePttRelease();
      state.setMascotState("idle");
    } else {
      wsClient.sendVoicePttPress();
      state.setMascotState("listening");
    }
  }, []);

  // Global Ctrl+Shift+Space trigger from Electron (works when unfocused).
  useEffect(() => {
    if (!window.pracinha?.onVoiceTrigger) return;
    return window.pracinha.onVoiceTrigger(toggleMic);
  }, [toggleMic]);

  // Greeting on launch
  useEffect(() => {
    setIsMessageBoxOpen(true);
    setMascotState("greeting");
    const greetingTimer = window.setTimeout(() => {
      if (useWinnyStore.getState().mascotState === "greeting") setMascotState("idle");
    }, 3200);
    const introCollapseTimer = window.setTimeout(() => {
      const current = useWinnyStore.getState();
      const isBusy =
        current.mascotState === "thinking" ||
        current.mascotState === "working" ||
        current.activeTools.some((t) => t.status === "running") ||
        !!current.currentStreamingText ||
        !!current.pendingConfirmation;
      if (!isBusy) setIsMessageBoxOpen(false);
    }, 5000);
    return () => {
      window.clearTimeout(greetingTimer);
      window.clearTimeout(introCollapseTimer);
    };
  }, [setMascotState]);

  // Message box visibility logic (same as Winny: only when busy)
  useEffect(() => {
    const isBusy =
      isAwaitingResponse ||
      mascotState === "thinking" ||
      mascotState === "working" ||
      mascotState === "speaking" ||
      activeTools.some((t) => t.status === "running") ||
      !!currentStreamingText ||
      !!pendingConfirmation;

    if (isBusy) {
      if (collapseTimerRef.current) {
        window.clearTimeout(collapseTimerRef.current);
        collapseTimerRef.current = null;
      }
      setIsMessageBoxOpen(true);
      wasBusyRef.current = true;
    } else if (wasBusyRef.current) {
      wasBusyRef.current = false;
      if (collapseTimerRef.current) window.clearTimeout(collapseTimerRef.current);
      collapseTimerRef.current = window.setTimeout(() => {
        setIsMessageBoxOpen(false);
        collapseTimerRef.current = null;
      }, 8500);
    }
    return () => {
      if (collapseTimerRef.current) window.clearTimeout(collapseTimerRef.current);
    };
  }, [
    isAwaitingResponse,
    mascotState,
    activeTools,
    currentStreamingText,
    pendingConfirmation,
  ]);

  const handleMascotClick = () => setChatOpen(!isChatOpen);

  // Drag-to-move: press on mascot, move >5px drags the window, release <5px = click
  const dragRef = useRef<{
    active: boolean;
    startSX: number;
    startSY: number;
    winX: number;
    winY: number;
    moved: boolean;
  } | null>(null);

  const onMascotMouseDown = (e: React.MouseEvent) => {
    if (e.button !== 0) return;
    dragRef.current = {
      active: true,
      startSX: e.screenX,
      startSY: e.screenY,
      winX: window.screenX,
      winY: window.screenY,
      moved: false,
    };
    const onMove = (ev: MouseEvent) => {
      const d = dragRef.current;
      if (!d?.active) return;
      const dx = ev.screenX - d.startSX;
      const dy = ev.screenY - d.startSY;
      if (!d.moved && Math.hypot(dx, dy) > 5) d.moved = true;
      if (d.moved) {
        invoke("set_window_position", { x: d.winX + dx, y: d.winY + dy }).catch(() => {});
      }
    };
    const onUp = () => {
      const d = dragRef.current;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      if (d?.active && !d.moved) handleMascotClick();
      dragRef.current = null;
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };
  const handleMascotDoubleClick = () => {
    setMascotState("happy");
    wsClient.sendUserText("Pracinha!");
    setTimeout(() => {
      if (useWinnyStore.getState().mascotState === "happy") setMascotState("idle");
    }, 4000);
  };
  const handleMessageBoxCollapse = () => {
    if (collapseTimerRef.current) {
      window.clearTimeout(collapseTimerRef.current);
      collapseTimerRef.current = null;
    }
    wasBusyRef.current = false;
    setIsMessageBoxOpen(false);
  };
  const handleOpenMessageBox = () => {
    if (collapseTimerRef.current) {
      window.clearTimeout(collapseTimerRef.current);
      collapseTimerRef.current = null;
    }
    wasBusyRef.current = false;
    setIsMessageBoxOpen(true);
    collapseTimerRef.current = window.setTimeout(() => {
      setIsMessageBoxOpen(false);
      collapseTimerRef.current = null;
    }, 15000);
  };
  const handleToggleMessageBox = () => {
    if (isMessageBoxOpen) handleMessageBoxCollapse();
    else handleOpenMessageBox();
  };

  // ================= COMPACT: corner widget =================
  return (
    <div className="pracinha-desktop-window flex flex-col justify-end items-end p-2 select-none">
      {/* drag handle strip */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: "50%",
          transform: "translateX(-50%)",
          width: 46,
          height: 8,
          borderRadius: 4,
          background: "rgba(255,45,45,0.28)",
          WebkitAppRegion: "drag",
        } as React.CSSProperties}
        data-pracinha-interactive
        title="Arrastar"
      />
      {/* Just her face — no message box, no button row, no form cycler.
          Thinking/speaking states live inside the face itself. */}
      <div className="flex items-end justify-end w-full">
        <div
          className="relative z-40 flex flex-col items-center justify-end shrink-0"
          data-pracinha-interactive
          onMouseDown={onMascotMouseDown}
          onDoubleClick={handleMascotDoubleClick}
          style={{ cursor: "grab" }}
        >
          {pendingConfirmation && (
            <div
              data-pracinha-interactive
              className="absolute left-1/2 -translate-x-1/2 z-50 whitespace-nowrap rounded-lg border px-3 py-1.5 text-[11px] leading-tight shadow-lg"
              style={{
                bottom: "100%",
                marginBottom: 6,
                background: "rgba(10,6,6,0.92)",
                borderColor: pendingConfirmation.dangerLevel === "high" ? "#ff2d55" : "#e03a2f",
                color: "#ffd9d0",
              }}
            >
              <div className="font-semibold">{pendingConfirmation.summary}</div>
              <div className="opacity-80">
                [Enter] autorizar · [Esc] negar
              </div>
            </div>
          )}
          <PracinhaFace size={isChatOpen ? 170 : 150} cursor={cursorPos} />
        </div>
      </div>

      <div className="flex justify-end w-full mt-1 z-50">
        <CompactInputBar
          isOpen={isChatOpen}
          onClose={() => setChatOpen(false)}
          onToggleMessageBox={handleToggleMessageBox}
          isMessageBoxOpen={isMessageBoxOpen}
        />
      </div>

      <OnboardingWizard
        isOpen={isOnboardingOpen}
        onClose={() => {
          setIsOnboardingOpen(false);
          localStorage.setItem("pracinha_onboarding_completed", "true");
        }}
      />
    </div>
  );
};

export default App;
