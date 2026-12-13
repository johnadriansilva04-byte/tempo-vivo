import React, { useCallback, useState, useEffect, useRef } from "react";
import { invoke } from "./bridge";
import { MessageSquare, Eye, Repeat, Mic, MicOff, Monitor } from "lucide-react";
import { wsClient } from "./ws/client";
import { useWinnyStore } from "./store/winnyStore";
import { PracinhaCobra } from "./components/PracinhaCobra";
import { PracinhaEye } from "./components/PracinhaEye";
import { PracinhaFace } from "./components/PracinhaFace";
import { MinimalMessageBox } from "./components/MinimalMessageBox";
import { CompactInputBar } from "./components/CompactInputBar";
import { OnboardingWizard } from "./components/OnboardingWizard";
import { useClickThrough } from "./lib/useClickThrough";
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
    isAwaitingResponse,
    presenceMode,
    compactForm,
    cycleCompactForm,
    cursorPos,
    setCursorPos,
  } = useWinnyStore();

  const [isMessageBoxOpen, setIsMessageBoxOpen] = useState(false);
  const [wallpaperMode, setWallpaperMode] = useState(
    () => localStorage.getItem("pracinha_wallpaper") !== "false"
  );
  const [isOnboardingOpen, setIsOnboardingOpen] = useState(() => {
    return localStorage.getItem("pracinha_onboarding_completed") !== "true";
  });
  const collapseTimerRef = useRef<number | null>(null);
  const wasBusyRef = useRef(false);

  // Global cursor feed for eye tracking (Electron main polls OS cursor)
  useEffect(() => {
    if (window.pracinha?.onCursorPos) {
      return window.pracinha.onCursorPos((pos) => setCursorPos(pos));
    }
  }, [setCursorPos]);

  // ---- Window management per presence mode ----
  // presence: fullscreen transparent overlay, click-through, giant eye
  // compact:  small corner widget with cobra / mini-eye
  // onboarding: large centered window for first-run setup
  // ?presence=1 forces the fullscreen form (useful for design previews).
  const forcePresence =
    typeof window !== "undefined" &&
    new URLSearchParams(window.location.search).get("presence") === "1";
  const isPresence = presenceMode === "presence" || forcePresence;

  // The transparent window must never swallow desktop clicks. Presence is
  // fully click-through; compact mode only captures the mouse over controls.
  useClickThrough(isOnboardingOpen ? "capture" : isPresence ? "through" : "hover");

  useEffect(() => {
    if (isPresence) {
      invoke("set_presence_fullscreen", { enabled: true }).catch(() => {});
      invoke("set_window_bounds", { width: 0, height: 0, position: "fullscreen" }).catch(() => {});
    } else if (isOnboardingOpen) {
      invoke("set_presence_fullscreen", { enabled: false }).catch(() => {});
      // near-fullscreen centered card for setup
      invoke("set_window_bounds", { width: 900, height: 760, position: "center" }).catch(() => {});
    } else {
      invoke("set_presence_fullscreen", { enabled: false }).catch(() => {});
      const size = isChatOpen || isMessageBoxOpen ? { w: 480, h: 720 } : { w: 280, h: 340 };
      invoke("set_window_bounds", { width: size.w, height: size.h, position: "bottom_right" }).catch(() => {});
    }
  }, [isPresence, isChatOpen, isMessageBoxOpen, isOnboardingOpen]);

  // Desktop wallpaper layer: face behind apps + small edge widget on top.
  // Hidden while the fullscreen presence form is showing (avoids a double face).
  useEffect(() => {
    localStorage.setItem("pracinha_wallpaper", String(wallpaperMode));
    invoke("set_wallpaper_mode", { enabled: wallpaperMode && !isPresence }).catch(() => {});
  }, [wallpaperMode, isPresence]);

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

  // Hotkeys: Ctrl+Space toggles input, Escape closes panels, F8 cycles form
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && !e.shiftKey && e.code === "Space") {
        e.preventDefault();
        setChatOpen(!isChatOpen);
      } else if (e.key === "Escape") {
        if (isChatOpen) setChatOpen(false);
        if (isMessageBoxOpen) setIsMessageBoxOpen(false);
      } else if (e.key === "F8") {
        cycleCompactForm();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isChatOpen, setChatOpen, isMessageBoxOpen, cycleCompactForm]);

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

  // ================= FULLSCREEN PRESENCE: the giant eye =================
  if (isPresence) {
    return (
      <div className="pracinha-presence">
        <PracinhaFace cursor={cursorPos} />
        {/* discreet exit hint */}
        <div className="presence-hint">mexa o mouse para a Pracinha se recolher</div>
      </div>
    );
  }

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
      <div className="flex items-end justify-end gap-2 w-full">
        <MinimalMessageBox
          isVisible={isMessageBoxOpen}
          onDismiss={handleMessageBoxCollapse}
          onCollapse={handleMessageBoxCollapse}
          onBoxClick={handleMessageBoxCollapse}
          onQuickAction={(prompt) => wsClient.sendUserText(prompt)}
        />

        <div className="relative z-40 flex flex-col items-center justify-end shrink-0">
          {!isMessageBoxOpen && (
            <button
              type="button"
              onClick={handleOpenMessageBox}
              title="Ver mensagem"
              className="absolute bottom-1 -left-2 z-50 size-6 rounded-full bg-[#1c1722]/95 backdrop-blur-md border border-[#3a3044] hover:border-[#ff2d2d] text-[#8f8499] hover:text-[#ff2d2d] flex items-center justify-center cursor-pointer shadow-lg"
            >
              <MessageSquare className="size-3" />
            </button>
          )}

          {compactForm === "eyes" && (
            <div data-pracinha-interactive onMouseDown={onMascotMouseDown} onDoubleClick={handleMascotDoubleClick} style={{ cursor: "grab" }}>
              <PracinhaFace size={isChatOpen ? 170 : 220} cursor={cursorPos} />
            </div>
          )}
          {compactForm === "cobra" && (
            <div data-pracinha-interactive onMouseDown={onMascotMouseDown} style={{ cursor: "grab" }}>
              <PracinhaCobra
                size={isChatOpen ? 150 : 185}
                cursor={cursorPos}
                onDoubleClick={handleMascotDoubleClick}
              />
            </div>
          )}
          {compactForm !== "cobra" && compactForm !== "eyes" && (
            <div data-pracinha-interactive onMouseDown={onMascotMouseDown} onDoubleClick={handleMascotDoubleClick} style={{ cursor: "grab" }}>
              <PracinhaEye size={compactForm === "eye" ? 140 : 84} cursor={cursorPos} variant={compactForm === "eye" ? "eye" : "mini"} />
            </div>
          )}

          {/* form cycler + presence toggle */}
          <div className="flex gap-1 mt-1">
            <button
              type="button"
              onClick={toggleMic}
              title={mascotState === "listening" ? "Fechar microfone" : "Falar (Ctrl+Shift+Space)"}
              className={`size-5 rounded border flex items-center justify-center transition-colors ${
                mascotState === "listening"
                  ? "bg-[#43D78B]/20 border-[#43D78B]/50 text-[#43D78B] voice-active-pulse"
                  : "bg-[#1c1722]/80 border-[#3a3044] text-[#8f8499] hover:text-[#ff2d2d]"
              }`}
            >
              {mascotState === "listening" ? <MicOff className="size-3" /> : <Mic className="size-3" />}
            </button>
            <button
              type="button"
              onClick={() => setWallpaperMode((v) => !v)}
              title={wallpaperMode ? "Desligar papel de parede" : "Ligar papel de parede"}
              className={`size-5 rounded border flex items-center justify-center transition-colors ${
                wallpaperMode
                  ? "bg-[#ff2d2d]/15 border-[#ff2d2d]/50 text-[#ff6b5c]"
                  : "bg-[#1c1722]/80 border-[#3a3044] text-[#8f8499] hover:text-[#ff2d2d]"
              }`}
            >
              <Monitor className="size-3" />
            </button>
            <button
              type="button"
              onClick={cycleCompactForm}
              title="Trocar forma (F8)"
              className="size-5 rounded bg-[#1c1722]/80 border border-[#3a3044] text-[#8f8499] hover:text-[#ff2d2d] flex items-center justify-center"
            >
              <Repeat className="size-3" />
            </button>
            <button
              type="button"
              onClick={() => wsClient.send("set_presence", { mode: "presence" })}
              title="Forçar modo presença"
              className="size-5 rounded bg-[#1c1722]/80 border border-[#3a3044] text-[#8f8499] hover:text-[#ff2d2d] flex items-center justify-center"
            >
              <Eye className="size-3" />
            </button>
          </div>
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
