import React, { useEffect, useRef, useState } from "react";
import { useWinnyStore } from "../store/winnyStore";

interface PracinhaFaceProps {
  /** Optional fixed size. When omitted the face fills the whole window. */
  size?: number;
  cursor?: { x: number; y: number } | null;
  /** "wallpaper" is fainter/smaller and sits behind app windows. */
  variant?: "presence" | "wallpaper";
}

/**
 * Pracinha presence form — two thin eyes and a mouth made of sound.
 *
 * No drawn eyeballs: each eye is a horizontal frequency line, like an ECG.
 * The lines breathe when idle, spike with her voice, and stay dark/ember
 * instead of bright. The wallpaper variant is fainter and smaller so it can
 * live on the desktop without competing with real windows.
 */
export const PracinhaFace: React.FC<PracinhaFaceProps> = ({
  size,
  cursor = null,
  variant = "presence",
}) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { mascotState, lipSyncAmplitude } = useWinnyStore();
  const stateRef = useRef({ mascotState, lipSyncAmplitude, cursor });
  stateRef.current = { mascotState, lipSyncAmplitude, cursor };

  const [viewport, setViewport] = useState(() => ({
    w: typeof window === "undefined" ? 800 : window.innerWidth,
    h: typeof window === "undefined" ? 800 : window.innerHeight,
  }));

  useEffect(() => {
    if (size) return;
    const onResize = () => setViewport({ w: window.innerWidth, h: window.innerHeight });
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [size]);

  const width = size ?? viewport.w;
  const height = size ?? viewport.h;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const wallpaper = variant === "wallpaper";
    // Fullscreen wallpaper does not need retina density; it saves a lot of CPU.
    const dpr = Math.min(window.devicePixelRatio || 1, wallpaper ? 1 : 2);
    canvas.width = Math.max(1, Math.floor(width * dpr));
    canvas.height = Math.max(1, Math.floor(height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const U = Math.min(width, height);
    const cx = width / 2;
    const cy = height * (wallpaper ? 0.5 : 0.47);
    const scale = wallpaper ? 0.85 : 1;
    const opacity = wallpaper ? 0.8 : 0.95;

    const EYE_COLS = 34;
    const MOUTH_COLS = 56;
    const eyeHalfW = U * 0.085 * scale;
    const eyeH = U * 0.021 * scale; // thin line, not a lens
    const eyeDX = U * 0.155 * scale;
    const mouthHalfW = U * 0.2 * scale;
    const mouthH = U * 0.023 * scale;

    // Green code rain, wallpaper only. It lives behind the face.
    const rainFont = Math.max(10, U * 0.010);
    const rainCols = wallpaper ? Math.min(96, Math.max(24, Math.floor(width / (rainFont * 0.95)))) : 0;
    const rainGlyphs = "01アイウエオカキクケコサシスセソタチツテトナニヌネノ0123456789";
    const rainDrops = Array.from({ length: rainCols }, () => Math.random() * (height / rainFont));
    let lastRainStep = -1;

    let raf = 0;
    const start = performance.now();
    const gaze = { x: 0, y: 0 };
    let nextBlink = start + 2600 + Math.random() * 2600;
    let blinkStart = -1;
    let lastFrame = start;
    const embers: {
      x: number; y: number; r: number; vy: number; drift: number; life: number; maxLife: number;
    }[] = [];

    const roundedBar = (
      x: number, y: number, w: number, h: number,
      color: string, alpha: number, glow: number
    ) => {
      if (h < 0.4 || alpha <= 0.01) return;
      ctx.globalAlpha = Math.min(1, alpha * opacity);
      ctx.fillStyle = color;
      ctx.shadowColor = color;
      ctx.shadowBlur = glow;
      const r = Math.min(w / 2, h / 2);
      ctx.beginPath();
      if (typeof ctx.roundRect === "function") {
        ctx.roundRect(x - w / 2, y - h / 2, w, h, r);
      } else {
        ctx.rect(x - w / 2, y - h / 2, w, h);
      }
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.globalAlpha = 1;
    };

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - lastFrame) / 1000);
      lastFrame = now;
      if (wallpaper && dt < 0.03) {
        raf = requestAnimationFrame(draw);
        return;
      }
      const t = (now - start) / 1000;
      const st = stateRef.current;
      const amp = Math.min(1, (st.lipSyncAmplitude || 0) * 2.4);
      const speaking = st.mascotState === "speaking" || amp > 0.05;
      const listening = st.mascotState === "listening";
      const thinking = st.mascotState === "thinking" || st.mascotState === "working";
      const happy = st.mascotState === "happy" || st.mascotState === "greeting";
      const error = st.mascotState === "error";

      ctx.clearRect(0, 0, width, height);

      // ---------- somber ember palette ----------
      const core = error ? "#ff2d55" : happy ? "#e8894f" : listening ? "#f05a3a" : "#e03a2f";
      const hot = error ? "#ff9db0" : happy ? "#ffd0a3" : listening ? "#ffb08a" : "#ff9a7a";
      const halo = error ? "255,45,85" : happy ? "232,137,79" : listening ? "240,90,58" : "224,58,47";
      const energy = listening ? 1.25 : thinking ? 0.8 : speaking ? 1.45 : 1.0;
      const breathe = 1 + Math.sin(t * 0.8) * 0.04;

      // ---------- gaze ----------
      let tx = 0, ty = 0;
      if (st.cursor) {
        const wx = window.screenX + width / 2;
        const wy = window.screenY + height / 2;
        const dx = st.cursor.x - wx;
        const dy = st.cursor.y - wy;
        const d = Math.hypot(dx, dy) || 1;
        const m = U * 0.012 * scale;
        tx = (dx / d) * Math.min(m, d * 0.02);
        ty = (dy / d) * Math.min(m, d * 0.02);
      } else {
        tx = Math.sin(t * 0.45) * U * 0.006 * scale;
        ty = Math.cos(t * 0.33) * U * 0.003 * scale;
      }
      gaze.x += (tx - gaze.x) * Math.min(1, dt * 6);
      gaze.y += (ty - gaze.y) * Math.min(1, dt * 6);

      // ---------- blink ----------
      let lid = 1;
      if (now > nextBlink) {
        blinkStart = now;
        nextBlink = now + 3200 + Math.random() * 3600;
      }
      if (blinkStart > 0) {
        const bt = (now - blinkStart) / 170;
        if (bt >= 1) blinkStart = -1;
        else lid = 1 - Math.sin(bt * Math.PI) * 0.94;
      }

      // ---------- Matrix code rain (wallpaper layer only) ----------
      if (wallpaper && rainCols > 0) {
        const step = Math.floor(now / 45);
        if (step !== lastRainStep) {
          lastRainStep = step;
          const rows = height / rainFont;
          ctx.font = `${rainFont}px monospace`;
          ctx.textAlign = "center";
          for (let c = 0; c < rainCols; c++) {
            const x = (c + 0.5) * (width / rainCols);
            const head = rainDrops[c];
            for (let k = 0; k < 9; k++) {
              const row = head - k;
              if (row < 0) continue;
              const alpha = (k === 0 ? 0.95 : 0.3 * (1 - k / 10)) * opacity;
              ctx.fillStyle = `rgba(0,255,90,${alpha.toFixed(3)})`;
              if (k === 0) {
                ctx.shadowColor = "rgba(0,255,90,0.75)";
                ctx.shadowBlur = 6;
              }
              const ch = rainGlyphs[(c * 13 + Math.floor(row) * 7 + step) % rainGlyphs.length];
              ctx.fillText(ch, x, row * rainFont);
              ctx.shadowBlur = 0;
            }
            rainDrops[c] += 0.5 + (c % 7) * 0.14;
            if (rainDrops[c] > rows + 9) rainDrops[c] = -Math.random() * 12;
          }
          ctx.textAlign = "left";
        }
      }

      // ---------- faint aura (no full-screen darkening) ----------
      const auraR = U * 0.34 * scale;
      const aura = ctx.createRadialGradient(cx, cy, 0, cx, cy, auraR);
      aura.addColorStop(0, `rgba(${halo},${(0.05 + amp * 0.08).toFixed(3)})`);
      aura.addColorStop(0.6, `rgba(${halo},0.015)`);
      aura.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = aura;
      ctx.fillRect(cx - auraR, cy - auraR, auraR * 2, auraR * 2);

      if (wallpaper) {
        const shadeR = U * 0.27 * scale;
        const shade = ctx.createRadialGradient(cx, cy, 0, cx, cy, shadeR);
        shade.addColorStop(0, "rgba(2,10,6,0.45)");
        shade.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = shade;
        ctx.fillRect(cx - shadeR, cy - shadeR, shadeR * 2, shadeR * 2);
      }

      // ---------- eyes: two thin frequency lines ----------
      const eyeY = cy - U * 0.035 * scale + gaze.y;
      const eyeColW = (eyeHalfW * 2) / EYE_COLS;
      ctx.globalCompositeOperation = "lighter";

      [-1, 1].forEach((side) => {
        const ex = cx + side * eyeDX + gaze.x;

        // ECG baseline
        ctx.globalAlpha = 0.16 * opacity;
        ctx.strokeStyle = core;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(ex - eyeHalfW, eyeY);
        ctx.lineTo(ex + eyeHalfW, eyeY);
        ctx.stroke();
        ctx.globalAlpha = 1;

        for (let i = 0; i < EYE_COLS; i++) {
          const u = (i / (EYE_COLS - 1)) * 2 - 1;
          // Nearly flat line with tapered ends: reads as a thin eye.
          const env = Math.pow(Math.max(0, 1 - u * u), 0.35);
          const wave =
            Math.sin(t * (2.2 + energy) + i * 0.55 + side * 1.7) * 0.5 +
            Math.sin(t * 3.7 + i * 1.3) * 0.25 +
            Math.sin(t * 0.9 + i * 0.21 + side) * 0.25;
          const speech = speaking ? amp * (0.7 + 0.5 * Math.sin(i * 0.9 + t * 9)) : 0;
          const h = Math.max(
            0.8,
            env * eyeH * breathe * energy * (0.55 + 0.45 * wave + speech * 1.1) * lid
          );
          const bx = ex - eyeHalfW + i * eyeColW + eyeColW / 2;
          const heat = env * (0.5 + 0.5 * Math.sin(i * 0.7 + t * 1.4));
          roundedBar(
            bx, eyeY, eyeColW * 0.5, h,
            heat > 0.72 ? hot : core,
            Math.min(1, (0.35 + 0.5 * heat) * energy),
            heat > 0.8 ? 10 : 5
          );
        }
      });

      // ---------- mouth: a single somber waveform ----------
      const mouthY = cy + U * 0.11 * scale + gaze.y * 0.5;
      const mouthColW = (mouthHalfW * 2) / MOUTH_COLS;
      const open = listening ? 0.18 : happy ? 0.22 : thinking ? 0.12 : 0.08 + Math.sin(t * 0.7) * 0.015;

      ctx.globalAlpha = 0.14 * opacity;
      ctx.strokeStyle = core;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(cx - mouthHalfW, mouthY);
      ctx.lineTo(cx + mouthHalfW, mouthY);
      ctx.stroke();
      ctx.globalAlpha = 1;

      for (let i = 0; i < MOUTH_COLS; i++) {
        const u = (i / (MOUTH_COLS - 1)) * 2 - 1;
        const env = Math.pow(Math.max(0, 1 - u * u), 0.45);
        const smile = u * u * U * 0.012 * scale;
        const wave =
          Math.sin(t * (2.8 + amp * 5) + i * 0.32) * 0.45 +
          Math.sin(t * 4.6 + i * 0.71 + 1.3) * 0.25 +
          Math.sin(t * 1.3 + i * 0.13) * 0.3;
        const speech = speaking ? amp * (1 + 0.55 * Math.sin(i * 1.2 + t * 10)) : 0;
        const h = Math.max(
          0.7,
          env * mouthH * (open * 2.0 + Math.abs(wave) * 0.35 + speech * 2.0) * breathe * energy
        );
        const bx = cx - mouthHalfW + i * mouthColW + mouthColW / 2;
        const heat = env * (0.5 + 0.5 * Math.abs(Math.sin(i * 0.42 + t * 1.7)));
        roundedBar(
          bx, mouthY + smile, mouthColW * 0.55, h,
          heat > 0.7 ? hot : core,
          Math.min(1, 0.3 + 0.5 * heat) * (speaking ? 1.15 : 1),
          heat > 0.72 ? 8 : 4
        );
      }
      ctx.globalCompositeOperation = "source-over";

      // ---------- a few embers, no smoke clouds ----------
      const emberRate = speaking ? 0.18 : 0.05;
      if (Math.random() < emberRate && embers.length < 14) {
        embers.push({
          x: cx + (Math.random() - 0.5) * U * 0.36 * scale,
          y: cy + U * 0.16 * scale,
          r: 0.6 + Math.random() * 1.6,
          vy: 0.2 + Math.random() * 0.5,
          drift: Math.random() * Math.PI * 2,
          life: 1,
          maxLife: 5 + Math.random() * 5,
        });
      }
      ctx.globalCompositeOperation = "lighter";
      for (let i = embers.length - 1; i >= 0; i--) {
        const p = embers[i];
        p.y -= p.vy * (1 + amp * 4);
        p.x += Math.sin(t * 1.4 + p.drift) * 0.3;
        p.life -= dt / p.maxLife;
        if (p.life <= 0 || p.y < -10) {
          embers.splice(i, 1);
          continue;
        }
        ctx.globalAlpha = 0.2 * p.life * opacity * (speaking ? 1.4 : 1);
        ctx.fillStyle = core;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";

      raf = requestAnimationFrame(draw);
    };

    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [width, height, variant]);

  return (
    <div
      style={{
        width: size ?? "100vw",
        height: size ?? "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        pointerEvents: "none",
        overflow: "hidden",
      }}
    >
      <canvas
        ref={canvasRef}
        style={{ width: size ?? "100vw", height: size ?? "100vh", display: "block" }}
      />
    </div>
  );
};

export default PracinhaFace;
