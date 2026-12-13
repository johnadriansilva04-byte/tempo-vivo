import React, { useRef, useState, useEffect, useCallback } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { useWinnyStore } from "../store/winnyStore";
import { WINNY_SPRITES, WINNY_META, MascotStateKey } from "../assets/sprites";

gsap.registerPlugin(useGSAP);

interface WinnyMascotProps {
  size?: number;
  onClick?: () => void;
  onDoubleClick?: () => void;
  onHoverChange?: (hovered: boolean) => void;
}

export const WinnyMascot: React.FC<WinnyMascotProps> = ({
  size = 140,
  onClick,
  onDoubleClick,
  onHoverChange,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const shadowRef = useRef<HTMLDivElement>(null);
  const emoteRef = useRef<HTMLDivElement>(null);

  const {
    mascotState,
    setMascotState,
    activeTools,
    lipSyncAmplitude,
    pendingConfirmation,
  } = useWinnyStore();

  const [isHovered, setIsHovered] = useState(false);
  const [isSleeping, setIsSleeping] = useState(false);

  // Strip images cache
  const stripImagesRef = useRef<Partial<Record<MascotStateKey, HTMLImageElement>>>({});
  const [imagesLoaded, setImagesLoaded] = useState(false);

  // Inactivity sleep timer (15 seconds of no interaction -> falls asleep, as in demo.html)
  const sleepTimerRef = useRef<number | null>(null);

  const poke = useCallback(() => {
    if (sleepTimerRef.current) {
      window.clearTimeout(sleepTimerRef.current);
      sleepTimerRef.current = null;
    }

    if (isSleeping) {
      setIsSleeping(false);
      if (useWinnyStore.getState().mascotState === "sleeping") {
        setMascotState("idle");
      }
    }

    // Schedule sleeping after 15s of idle inactivity
    sleepTimerRef.current = window.setTimeout(() => {
      const current = useWinnyStore.getState();
      const isBusy =
        current.mascotState === "thinking" ||
        current.mascotState === "working" ||
        current.mascotState === "speaking" ||
        current.mascotState === "listening" ||
        current.activeTools.some((t) => t.status === "running") ||
        !!current.currentStreamingText ||
        !!current.pendingConfirmation;

      if (!isBusy && current.mascotState === "idle") {
        setIsSleeping(true);
        setMascotState("sleeping");
      }
    }, 15000);
  }, [isSleeping, setMascotState]);

  // Preload all 320x320 sprite strips
  useEffect(() => {
    const strips = WINNY_SPRITES.strips;
    const entries = Object.entries(strips) as [MascotStateKey, string][];
    let loadedCount = 0;

    entries.forEach(([stateKey, src]) => {
      const img = new Image();
      img.onload = () => {
        loadedCount++;
        if (loadedCount >= entries.length) {
          setImagesLoaded(true);
        }
      };
      img.onerror = () => {
        loadedCount++;
        if (loadedCount >= entries.length) {
          setImagesLoaded(true);
        }
      };
      img.src = src;
      stripImagesRef.current[stateKey] = img;
    });

    poke();

    return () => {
      if (sleepTimerRef.current) {
        window.clearTimeout(sleepTimerRef.current);
      }
    };
  }, [poke]);

  // Determine current effective sprite state
  const getActiveStateKey = useCallback((): MascotStateKey => {
    if (pendingConfirmation) {
      return "approval";
    }

    if (isHovered && (mascotState === "idle" || isSleeping)) {
      return "hover";
    }

    if (isSleeping || mascotState === "sleeping") {
      return "sleeping";
    }

    switch (mascotState) {
      case "greeting":
        return "greeting";
      case "happy":
        return "happy";
      case "thinking":
        return "thinking";
      case "listening":
        return "listening";
      case "speaking":
        return lipSyncAmplitude > 0.02 ? "talking" : "idle";
      case "working":
        return "working";
      case "error":
        return "error";
      case "idle":
      default:
        return "idle";
    }
  }, [pendingConfirmation, isHovered, isSleeping, mascotState, lipSyncAmplitude]);

  // Core Canvas Sprite Animation Engine (exact implementation of winny_assistant.js)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let frameIdx = 0;
    let timerId: number | null = null;
    let isCancelled = false;

    const stateKey = getActiveStateKey();
    const meta = WINNY_META.states[stateKey] || WINNY_META.states.idle;
    const frameSize = WINNY_META.frameSize; // 320
    const stripImg = stripImagesRef.current[stateKey];

    // Ensure pristine pixel-art rendering with no blurring
    canvas.width = size;
    canvas.height = size;
    canvas.style.imageRendering = "pixelated";
    ctx.imageSmoothingEnabled = false;

    const renderFrame = (f: number) => {
      ctx.clearRect(0, 0, size, size);
      if (stripImg && stripImg.complete && stripImg.naturalWidth > 0) {
        // Draw frame from horizontal sprite strip
        ctx.drawImage(
          stripImg,
          f * frameSize,
          0,
          frameSize,
          frameSize,
          0,
          0,
          size,
          size
        );
      }
    };

    const tick = () => {
      if (isCancelled) return;

      // Special handling for talking with lipSyncAmplitude
      if (stateKey === "talking") {
        if (lipSyncAmplitude < 0.04) {
          // Closed mouth pause
          frameIdx = 0;
        } else {
          // Rapid phoneme alternation
          frameIdx = (frameIdx + 1) % meta.frames;
          if (frameIdx === 0 && lipSyncAmplitude > 0.15) {
            frameIdx = 1; // keep mouth open during strong vocal volume
          }
        }
      } else {
        frameIdx = (frameIdx + 1) % meta.frames;
      }

      renderFrame(frameIdx);

      // Frame duration: use exact millisecond duration from winny.json
      let duration: number = meta.durations[frameIdx] || 200;
      if (stateKey === "talking") {
        duration = lipSyncAmplitude > 0.2 ? 100 : 130;
      }

      timerId = window.setTimeout(tick, duration);
    };

    // Render initial frame immediately
    renderFrame(frameIdx);
    const initialDuration = meta.durations[0] || 200;
    timerId = window.setTimeout(tick, initialDuration);

    return () => {
      isCancelled = true;
      if (timerId !== null) {
        window.clearTimeout(timerId);
      }
    };
  }, [getActiveStateKey, size, imagesLoaded, lipSyncAmplitude]);

  // GSAP Breathing Float & Ground Shadow
  useGSAP(
    () => {
      if (!canvasRef.current || !shadowRef.current) return;

      const isHappy = mascotState === "happy" || mascotState === "greeting";

      const floatTween = gsap.to(canvasRef.current, {
        y: isHappy ? -10 : -4,
        duration: isHappy ? 0.35 : 1.25,
        repeat: -1,
        yoyo: true,
        ease: isHappy ? "power2.out" : "sine.inOut",
      });

      const shadowTween = gsap.to(shadowRef.current, {
        scaleX: 0.88,
        opacity: 0.28,
        duration: isHappy ? 0.35 : 1.25,
        repeat: -1,
        yoyo: true,
        ease: "sine.inOut",
      });

      return () => {
        floatTween.kill();
        shadowTween.kill();
      };
    },
    {
      dependencies: [mascotState, isHovered, isSleeping],
      scope: containerRef,
      revertOnUpdate: true,
    }
  );

  // Pop-in animation for emote action signs
  useGSAP(
    () => {
      if (!emoteRef.current) return;
      gsap.fromTo(
        emoteRef.current,
        { scale: 0.7, y: 6, opacity: 0 },
        {
          scale: 1,
          y: 0,
          opacity: 1,
          duration: 0.22,
          ease: "back.out(2)",
        }
      );
    },
    {
      dependencies: [mascotState, isHovered, pendingConfirmation, activeTools.length],
      scope: containerRef,
    }
  );

  const handleMouseEnter = () => {
    poke();
    setIsHovered(true);
    if (onHoverChange) onHoverChange(true);
  };

  const handleMouseLeave = () => {
    setIsHovered(false);
    if (onHoverChange) onHoverChange(false);
  };

  const handleClick = () => {
    poke();
    if (canvasRef.current) {
      gsap.fromTo(
        canvasRef.current,
        { scaleY: 0.88, scaleX: 1.12 },
        {
          scaleY: 1,
          scaleX: 1,
          duration: 0.36,
          ease: "elastic.out(1.4, 0.4)",
          transformOrigin: "center bottom",
        }
      );
    }
    if (onClick) onClick();
  };

  // Get action sign emote details with pixel icons
  const getEmoteContent = () => {
    if (pendingConfirmation) {
      return {
        iconImg: WINNY_SPRITES.ui.exclamationMarks,
        label: "Confirm Action",
        color: "#FFA94D",
      };
    }

    const runningTool = activeTools.find((t) => t.status === "running");
    if (runningTool) {
      switch (runningTool.name) {
        case "get_time":
          return { iconImg: WINNY_SPRITES.ui.sparkleMedium, label: "Checking Time", color: "#5689FF" };
        case "list_directory":
        case "read_file":
          return { iconImg: WINNY_SPRITES.props.bookOpen, label: "Scanning Files", color: "#B8B9FF" };
        case "get_system_info":
          return { iconImg: WINNY_SPRITES.props.laptop, label: "Checking PC", color: "#43D78B" };
        case "organize_downloads":
          return { iconImg: WINNY_SPRITES.ui.sparklesCluster, label: "Sorting Files", color: "#FFC45B" };
        case "capture_screenshot":
          return { iconImg: WINNY_SPRITES.ui.lightbulbSpark, label: "Screen Vision", color: "#F18DCB" };
        default:
          return {
            iconImg: WINNY_SPRITES.props.laptop,
            label: runningTool.name.replace(/_/g, " "),
            color: "#5689FF",
          };
      }
    }

    if (isSleeping || mascotState === "sleeping") {
      return { iconImg: WINNY_SPRITES.ui.zzzSleep, label: "Sleeping...", color: "#B8AEBC" };
    }

    if (isHovered && mascotState === "idle") {
      return { iconImg: WINNY_SPRITES.ui.sparkleTiny, label: "Hey there!", color: "#FFC45B" };
    }

    switch (mascotState) {
      case "listening":
        return { iconImg: WINNY_SPRITES.props.microphone, label: "Listening...", color: "#5689FF" };
      case "thinking":
        return { iconImg: WINNY_SPRITES.ui.lightbulbOn, label: "Thinking...", color: "#FFC45B" };
      case "speaking":
        if (lipSyncAmplitude <= 0.02) return null;
        return { iconImg: WINNY_SPRITES.ui.doubleMusicNote, label: "Speaking", color: "#B8B9FF" };
      case "working":
        return { iconImg: WINNY_SPRITES.props.laptop, label: "Working!", color: "#43D78B" };
      case "happy":
        return { iconImg: WINNY_SPRITES.ui.sparklesCluster, label: "Yay! Done!", color: "#F18DCB" };
      case "error":
        return { iconImg: WINNY_SPRITES.ui.sweatDrops, label: "Oops!", color: "#FF6F88" };
      case "greeting":
        return { iconImg: WINNY_SPRITES.ui.sparkleTiny, label: "Welcome!", color: "#F4963C" };
      case "idle":
      default:
        return null;
    }
  };

  const emote = getEmoteContent();

  return (
    <div
      ref={containerRef}
      className={`winny-mascot-container relative flex flex-col items-center justify-end select-none cursor-pointer ${
        isHovered ? "hovered" : ""
      } ${mascotState}`}
      style={{
        width: `${size}px`,
        height: `${size * 1.05}px`,
        touchAction: "none",
      }}
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      onClick={handleClick}
      onDoubleClick={onDoubleClick}
      data-tauri-drag-region
    >
      {/* Cute Action Sign Emote Bubble */}
      {emote && (
        <div
          ref={emoteRef}
          className="mascot-action-sign"
          style={{
            position: "absolute",
            top: "-14px",
            left: "50%",
            transform: "translateX(-50%)",
            background: "rgba(42, 36, 47, 0.94)",
            backdropFilter: "blur(12px)",
            WebkitBackdropFilter: "blur(12px)",
            color: emote.color,
            border: "1.5px solid #443B4B",
            borderRadius: "12px",
            padding: "3px 9px",
            fontSize: "11px",
            fontWeight: "800",
            fontFamily: "'Courier New', monospace, sans-serif",
            display: "flex",
            alignItems: "center",
            gap: "5px",
            boxShadow: "0 8px 24px rgba(30, 26, 34, 0.75), 0 0 12px rgba(244, 150, 60, 0.15)",
            zIndex: 35,
            whiteSpace: "nowrap",
          }}
        >
          {emote.iconImg && (
            <img
              src={emote.iconImg}
              alt=""
              style={{
                width: "14px",
                height: "14px",
                objectFit: "contain",
                imageRendering: "pixelated",
              }}
            />
          )}
          <span
            style={{
              textTransform: "uppercase",
              letterSpacing: "0.5px",
              fontSize: "9px",
              color: "#F1E9F3",
            }}
          >
            {emote.label}
          </span>
          {/* Subtle Pointer notch */}
          <div
            style={{
              position: "absolute",
              bottom: "-4px",
              left: "50%",
              transform: "translateX(-50%) rotate(45deg)",
              width: "6px",
              height: "6px",
              background: "rgba(42, 36, 47, 0.94)",
              borderBottom: "1.5px solid #443B4B",
              borderRight: "1.5px solid #443B4B",
            }}
          />
        </div>
      )}

      {/* Ground Shadow */}
      <div
        ref={shadowRef}
        className="rounded-full bg-slate-950/40 blur-[2px]"
        style={{
          position: "absolute",
          bottom: "2px",
          width: `${size * 0.7}px`,
          height: "10px",
          zIndex: 1,
        }}
      />

      {/* Main 16-Bit Pixel-Art Canvas Sprite Player */}
      <canvas
        ref={canvasRef}
        width={size}
        height={size}
        style={{
          width: `${size}px`,
          height: `${size}px`,
          imageRendering: "pixelated",
          position: "relative",
          zIndex: 2,
          filter: isHovered
            ? "drop-shadow(0 6px 14px rgba(244, 150, 60, 0.35))"
            : "drop-shadow(0 4px 10px rgba(0, 0, 0, 0.28))",
          transition: "filter 0.2s ease",
        }}
      />
    </div>
  );
};

export default WinnyMascot;
