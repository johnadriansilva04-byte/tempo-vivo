import React, { useEffect, useRef, useState } from "react";
import { useWinnyStore } from "../store/winnyStore";

interface PracinhaFaceProps {
  /** Optional fixed size. When omitted the face fills the whole window. */
  size?: number;
  cursor?: { x: number; y: number } | null;
}

/**
 * Pracinha presence form — the computer itself comes alive.
 *
 * Not a drawn face: two eyes and a mouth formed by living sound-wave bars.
 * The face is drawn from a single unit (the smaller viewport dimension) so it
 * stays centered and proportional on any screen. Waves breathe when idle,
 * surge with her voice, and glow warmer while she listens.
 */
export const PracinhaFace: React.FC<PracinhaFaceProps> = ({ size, cursor = null }) => {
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

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.floor(width * dpr));
    canvas.height = Math.max(1, Math.floor(height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const U = Math.min(width, height);
    const cx = width / 2;
    const cy = height * 0.47;

    const EYE_COLS = 26;
    const MOUTH_COLS = 72;
    const eyeHalfW = U * 0.08;
    const eyeH = U * 0.072;
    const eyeDX = U * 0.158;
    const mouthHalfW = U * 0.215;
    const mouthH = U * 0.052;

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
      if (h < 0.6 || alpha <= 0.01) return;
      ctx.globalAlpha = alpha;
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
      const t = (now - start) / 1000;
      const st = stateRef.current;
      const amp = Math.min(1, (st.lipSyncAmplitude || 0) * 2.4);
      const speaking = st.mascotState === "speaking" || amp > 0.05;
      const listening = st.mascotState === "listening";
      const thinking = st.mascotState === "thinking" || st.mascotState === "working";
      const happy = st.mascotState === "happy" || st.mascotState === "greeting";
      const error = st.mascotState === "error";

      ctx.clearRect(0, 0, width, height);

      // ---------- palette ----------
      const core = error ? "#ff2d55" : happy ? "#ff9a4d" : listening ? "#ffb347" : "#ff3b30";
      const hot = error ? "#ff9db0" : happy ? "#ffd0a3" : listening ? "#ffe0b0" : "#ff9a72";
      const halo = error ? "rgba(255,45,85," : happy ? "rgba(255,154,77," : listening ? "rgba(255,179,71," : "rgba(255,59,48,";
      const energy = listening ? 1.3 : thinking ? 0.8 : speaking ? 1.5 : 1.0;
      const breathe = 1 + Math.sin(t * 0.8) * 0.045;

      // ---------- gaze ----------
      let tx = 0, ty = 0;
      if (st.cursor) {
        const wx = window.screenX + width / 2;
        const wy = window.screenY + height / 2;
        const dx = st.cursor.x - wx;
        const dy = st.cursor.y - wy;
        const d = Math.hypot(dx, dy) || 1;
        const m = U * 0.014;
        tx = (dx / d) * Math.min(m, d * 0.02);
        ty = (dy / d) * Math.min(m, d * 0.02);
      } else {
        tx = Math.sin(t * 0.45) * U * 0.007;
        ty = Math.cos(t * 0.33) * U * 0.004;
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

      // ---------- ambient aura ----------
      const auraR = U * (0.5 + amp * 0.06);
      const aura = ctx.createRadialGradient(cx, cy, U * 0.02, cx, cy, auraR);
      aura.addColorStop(0, halo + (0.07 + amp * 0.1).toFixed(3) + ")");
      aura.addColorStop(0.45, halo + "0.025)");
      aura.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = aura;
      ctx.fillRect(0, 0, width, height);

      // ---------- radio dial ring ----------
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(t * 0.06);
      ctx.strokeStyle = halo + "0.10)";
      ctx.lineWidth = 1;
      ctx.setLineDash([U * 0.004, U * 0.03]);
      ctx.beginPath();
      ctx.arc(0, 0, U * 0.34, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.restore();

      // corner ticks — small FEB-radio frame
      const tick = U * 0.02;
      const pad = U * 0.035;
      ctx.strokeStyle = halo + "0.16)";
      ctx.lineWidth = 1.5;
      const corners: [number, number, number, number][] = [
        [pad, pad, 1, 1],
        [width - pad, pad, -1, 1],
        [pad, height - pad, 1, -1],
        [width - pad, height - pad, -1, -1],
      ];
      corners.forEach(([x, y, sx, sy]) => {
        ctx.beginPath();
        ctx.moveTo(x, y + sy * tick);
        ctx.lineTo(x, y);
        ctx.lineTo(x + sx * tick, y);
        ctx.stroke();
      });

      // ---------- eyes ----------
      const eyeY = cy - U * 0.05 + gaze.y;
      const colW = (eyeHalfW * 2) / EYE_COLS;
      ctx.globalCompositeOperation = "lighter";
      [-1, 1].forEach((side) => {
        const ex = cx + side * eyeDX + gaze.x;
        for (let i = 0; i < EYE_COLS; i++) {
          const u = (i / (EYE_COLS - 1)) * 2 - 1;
          // Lens-shaped envelope: tall in the middle, closing at the corners.
          const env = Math.pow(Math.max(0, 1 - u * u), 0.72);
          const wave =
            Math.sin(t * (1.8 + energy) + i * 0.42 + side * 1.7) * 0.5 +
            Math.sin(t * 3.1 + i * 1.1) * 0.22 +
            Math.sin(t * 0.7 + i * 0.17 + side) * 0.35;
          const speech = speaking ? amp * (0.7 + 0.5 * Math.sin(i * 0.8 + t * 9)) : 0;
          const h = env * eyeH * breathe * energy * (0.62 + 0.32 * wave + speech * 1.1) * lid;
          const bx = ex - eyeHalfW + i * colW + colW / 2;
          const heat = env * (0.55 + 0.45 * Math.sin(i * 0.6 + t));
          roundedBar(
            bx, eyeY, colW * 0.56, Math.max(1.4, h),
            heat > 0.72 ? hot : core,
            Math.min(1, (0.3 + 0.5 * heat) * energy),
            heat > 0.8 ? 16 : 8
          );
        }

        // iris spark
        if (lid > 0.35) {
          const iris = ctx.createRadialGradient(ex, eyeY, 0, ex, eyeY, eyeHalfW * 0.55);
          iris.addColorStop(0, hot);
          iris.addColorStop(1, "rgba(0,0,0,0)");
          ctx.globalAlpha = 0.14 * lid;
          ctx.fillStyle = iris;
          ctx.beginPath();
          ctx.ellipse(ex, eyeY, eyeHalfW * 0.55, eyeH * 0.9, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.globalAlpha = 1;
        }
      });

      // ---------- mouth ----------
      const mouthY = cy + U * 0.155 + gaze.y * 0.5;
      const mouthColW = (mouthHalfW * 2) / MOUTH_COLS;
      const open = listening ? 0.2 : happy ? 0.28 : thinking ? 0.13 : 0.1 + Math.sin(t * 0.7) * 0.02;
      for (let i = 0; i < MOUTH_COLS; i++) {
        const u = (i / (MOUTH_COLS - 1)) * 2 - 1;
        const env = Math.pow(Math.max(0, 1 - u * u), 0.6);
        // gentle smile: corners sit a touch lower than the center
        const smile = u * u * U * 0.02;
        const wave =
          Math.sin(t * (2.6 + amp * 5) + i * 0.28) * 0.4 +
          Math.sin(t * 4.4 + i * 0.63 + 1.3) * 0.25 +
          Math.sin(t * 1.2 + i * 0.11) * 0.3;
        const speech = speaking ? amp * (1 + 0.55 * Math.sin(i * 1.2 + t * 10)) : 0;
        const h = env * mouthH * (open * 2.1 + Math.abs(wave) * 0.3 + speech * 2.2) * breathe * energy;
        const bx = cx - mouthHalfW + i * mouthColW + mouthColW / 2;
        const heat = env * (0.5 + 0.5 * Math.abs(Math.sin(i * 0.42 + t * 1.7)));
        roundedBar(
          bx, mouthY + smile, mouthColW * 0.62, Math.max(0.9, h),
          heat > 0.7 ? hot : core,
          Math.min(1, 0.2 + 0.5 * heat) * (speaking ? 1.15 : 1),
          heat > 0.72 ? 12 : 5
        );
      }
      ctx.globalCompositeOperation = "source-over";

      // ---------- embers ----------
      const emberRate = speaking ? 0.45 : 0.12;
      if (Math.random() < emberRate && embers.length < 28) {
        embers.push({
          x: cx + (Math.random() - 0.5) * U * 0.5,
          y: cy + U * 0.2,
          r: 0.8 + Math.random() * 2.2,
          vy: 0.2 + Math.random() * 0.6,
          drift: Math.random() * Math.PI * 2,
          life: 1,
          maxLife: 6 + Math.random() * 6,
        });
      }
      ctx.globalCompositeOperation = "lighter";
      for (let i = embers.length - 1; i >= 0; i--) {
        const p = embers[i];
        p.y -= p.vy * (1 + amp * 4);
        p.x += Math.sin(t * 1.4 + p.drift) * 0.35;
        p.life -= dt / p.maxLife;
        if (p.life <= 0 || p.y < -10) {
          embers.splice(i, 1);
          continue;
        }
        ctx.globalAlpha = 0.28 * p.life * (speaking ? 1.5 : 1);
        ctx.fillStyle = core;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";

      // ---------- vignette ----------
      const vg = ctx.createRadialGradient(cx, cy, U * 0.25, cx, cy, U * 0.78);
      vg.addColorStop(0, "rgba(0,0,0,0)");
      vg.addColorStop(1, "rgba(0,0,0,0.55)");
      ctx.fillStyle = vg;
      ctx.fillRect(0, 0, width, height);

      raf = requestAnimationFrame(draw);
    };

    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [width, height]);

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
