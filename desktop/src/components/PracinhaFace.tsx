import React, { useEffect, useRef } from "react";
import { useWinnyStore } from "../store/winnyStore";

interface PracinhaFaceProps {
  size?: number;
  cursor?: { x: number; y: number } | null;
}

/**
 * Pracinha presence form — the computer itself comes alive.
 *
 * Not a drawn face: two eyes and a mouth formed by living sound-wave
 * bars (spectrum columns). The waves breathe when idle, surge with her
 * voice, shiver while listening, and drift like embers. The whole
 * screen is her body.
 */
export const PracinhaFace: React.FC<PracinhaFaceProps> = ({ size = 800, cursor = null }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { mascotState, lipSyncAmplitude } = useWinnyStore();
  const stateRef = useRef({ mascotState, lipSyncAmplitude, cursor });
  stateRef.current = { mascotState, lipSyncAmplitude, cursor };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.scale(dpr, dpr);

    const cx = size / 2;
    const cy = size * 0.46;

    const EYE_COLS = 30;
    const MOUTH_COLS = 110;
    const eyeW = size * 0.16;
    const eyeH = size * 0.085;
    const eyeDX = size * 0.155;
    const mouthW = size * 0.34;
    const mouthHMax = size * 0.05;

    let raf = 0;
    const start = performance.now();
    let gaze = { x: 0, y: 0 };
    let nextBlink = start + 2600 + Math.random() * 3000;
    let blinkStart = -1;
    const embers: { x: number; y: number; r: number; vy: number; drift: number; life: number; maxLife: number }[] = [];

    const bar = (
      x: number, yBase: number, h: number, w: number,
      color: string, alpha: number, shadow = 0
    ) => {
      if (h < 0.6 || alpha <= 0.01) return;
      ctx.globalAlpha = alpha;
      ctx.fillStyle = color;
      if (shadow > 0) { ctx.shadowColor = color; ctx.shadowBlur = shadow; }
      ctx.fillRect(x - w / 2, yBase - h / 2, w, h);
      ctx.shadowBlur = 0;
      ctx.globalAlpha = 1;
    };

    const draw = (now: number) => {
      const t = (now - start) / 1000;
      const st = stateRef.current;
      const amp = Math.min(1, (st.lipSyncAmplitude || 0) * 2.2);
      const speaking = st.mascotState === "speaking" || amp > 0.05;
      const listening = st.mascotState === "listening";
      const thinking = st.mascotState === "thinking" || st.mascotState === "working";
      const happy = st.mascotState === "happy" || st.mascotState === "greeting";
      const error = st.mascotState === "error";

      ctx.clearRect(0, 0, size, size);

      // ---------- gaze ----------
      let tx = 0, ty = 0;
      if (st.cursor) {
        const wx = window.screenX + size / 2;
        const wy = window.screenY + size / 2;
        const dx = st.cursor.x - wx;
        const dy = st.cursor.y - wy;
        const d = Math.hypot(dx, dy) || 1;
        const m = size * 0.012;
        tx = (dx / d) * Math.min(m, d * 0.02);
        ty = (dy / d) * Math.min(m, d * 0.02);
      } else {
        const a = t * 0.35;
        tx = Math.cos(a * 0.7) * size * 0.008 + Math.sin(t * 1.1) * size * 0.004;
        ty = Math.sin(a * 0.9) * size * 0.005;
      }
      gaze.x += (tx - gaze.x) * 0.06;
      gaze.y += (ty - gaze.y) * 0.06;

      // ---------- blink ----------
      let lid = 1;
      if (now > nextBlink) { blinkStart = now; nextBlink = now + 3200 + Math.random() * 3800; }
      if (blinkStart > 0) {
        const bt = (now - blinkStart) / 180;
        if (bt >= 1) blinkStart = -1;
        else lid = 1 - Math.sin(bt * Math.PI) * 0.92;
      }

      // ---------- palette ----------
      const core = error ? "#ff2d55" : happy ? "#ff7a3c" : "#ff2d2d";
      const hot = error ? "#ff8095" : happy ? "#ffb066" : "#ff6a5e";
      const dim = error ? "rgba(255,45,85," : happy ? "rgba(255,122,60," : "rgba(255,45,45,";
      const energy = listening ? 1.35 : thinking ? 0.75 : speaking ? 1.6 : 1.0;
      const breathe = 1 + Math.sin(t * 0.9) * 0.04;

      // ---------- faint screen grid (the "computer" body) ----------
      ctx.strokeStyle = "rgba(255,45,45,0.028)";
      ctx.lineWidth = 1;
      const grid = size / 24;
      for (let gx = grid; gx < size; gx += grid) {
        ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, size); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(0, gx); ctx.lineTo(size, gx); ctx.stroke();
      }

      // vignette
      const vg = ctx.createRadialGradient(cx, cy, size * 0.15, cx, cy, size * 0.75);
      vg.addColorStop(0, "rgba(0,0,0,0)");
      vg.addColorStop(1, "rgba(0,0,0,0.55)");
      ctx.fillStyle = vg;
      ctx.fillRect(0, 0, size, size);

      // ---------- eyes: spectrum-bar clusters ----------
      [-1, 1].forEach((side) => {
        const ex = cx + side * eyeDX + gaze.x;
        const ey = cy - size * 0.02 + gaze.y;
        const colW = (eyeW * 2) / EYE_COLS;

        for (let i = 0; i < EYE_COLS; i++) {
          const u = (i / (EYE_COLS - 1)) * 2 - 1; // -1..1 across eye
          // elliptical envelope -> eye silhouette
          const env = Math.sqrt(Math.max(0, 1 - u * u * 0.92));
          const wave =
            Math.sin(t * (2.2 + energy) + i * 0.55 + side * 2.1) * 0.5 +
            Math.sin(t * 3.7 + i * 1.3) * 0.3 +
            Math.sin(t * 0.9 + i * 0.21 + side) * 0.4;
          const speech = speaking ? amp * (0.8 + 0.5 * Math.sin(i * 0.9 + t * 9)) : 0;
          const h = env * eyeH * breathe * energy * (0.35 + 0.45 * (wave * 0.5 + 0.5) + speech * 1.4) * lid;
          const bx = ex - eyeW + i * colW + colW / 2;
          const heat = env * (0.6 + 0.4 * Math.sin(i * 0.7 + t));
          const alpha = Math.min(1, (0.28 + 0.5 * heat) * energy * (listening ? 1.25 : 1));
          bar(bx, ey, Math.max(1.2, h), colW * 0.62, heat > 0.75 ? hot : core, alpha, heat > 0.8 ? 14 : 8);
        }

        // faint eye outline
        ctx.strokeStyle = dim + "0.16)";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.ellipse(ex, ey, eyeW, eyeH * 1.15, 0, 0, Math.PI * 2);
        ctx.stroke();
      });

      // ---------- mouth: wide waveform jaw ----------
      const my = cy + size * 0.16 + gaze.y * 0.6;
      const colW = (mouthW * 2) / MOUTH_COLS;
      const jawEnv = (u: number) => {
        // wider in the middle, tapering at corners — a jawline
        return Math.pow(Math.max(0, 1 - u * u), 0.62);
      };
      for (let i = 0; i < MOUTH_COLS; i++) {
        const u = (i / (MOUTH_COLS - 1)) * 2 - 1;
        const env = jawEnv(u);
        const wave =
          Math.sin(t * (3.1 + amp * 6) + i * 0.32) * 0.45 +
          Math.sin(t * 5.3 + i * 0.71 + 1.7) * 0.3 +
          Math.sin(t * 1.4 + i * 0.13) * 0.35;
        const speech = speaking ? amp * (1.1 + 0.6 * Math.sin(i * 1.4 + t * 11)) : 0;
        const open = listening ? 0.16 + Math.sin(t * 4) * 0.03 : happy ? 0.22 : thinking ? 0.12 : 0.07 + Math.sin(t * 0.8) * 0.02;
        const h = env * mouthHMax * (open * 2.4 + Math.abs(wave) * 0.35 + speech * 2.6) * breathe * energy;
        const bx = cx - mouthW + i * colW + colW / 2;
        const heat = env * (0.5 + 0.5 * Math.abs(Math.sin(i * 0.5 + t * 2)));
        bar(bx, my, Math.max(0.8, h), colW * 0.7, heat > 0.7 ? hot : core, Math.min(1, 0.22 + 0.55 * heat) * (speaking ? 1.2 : 1), heat > 0.75 ? 12 : 6);
      }

      // ---------- embers drifting up ----------
      const emberRate = speaking ? 0.5 : 0.16;
      if (Math.random() < emberRate && embers.length < 40) {
        embers.push({
          x: cx + (Math.random() - 0.5) * size * 0.6,
          y: cy + size * 0.22,
          r: 1 + Math.random() * 2.6,
          vy: 0.25 + Math.random() * 0.7,
          drift: Math.random() * Math.PI * 2,
          life: 1,
          maxLife: 6 + Math.random() * 6,
        });
      }
      for (let i = embers.length - 1; i >= 0; i--) {
        const p = embers[i];
        p.y -= p.vy * (1 + amp * 4);
        p.x += Math.sin(t * 1.6 + p.drift) * 0.4;
        p.life -= 1 / (p.maxLife * 60);
        if (p.life <= 0 || p.y < -10) { embers.splice(i, 1); continue; }
        ctx.globalAlpha = 0.35 * p.life * (speaking ? 1.6 : 1);
        ctx.fillStyle = core;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 1;
      }

      raf = requestAnimationFrame(draw);
    };

    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size]);

  return (
    <div style={{ width: size, height: size, display: "flex", alignItems: "center", justifyContent: "center", pointerEvents: "none" }}>
      <canvas ref={canvasRef} style={{ width: size, height: size }} />
    </div>
  );
};

export default PracinhaFace;
