import React, { useEffect, useRef, useState } from "react";
import { useWinnyStore } from "../store/winnyStore";
import { angerFromPatience, moodFromPatience } from "../lib/patience";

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
  const { mascotState, lipSyncAmplitude, patience } = useWinnyStore();
  const stateRef = useRef({ mascotState, lipSyncAmplitude, cursor, patience });
  stateRef.current = { mascotState, lipSyncAmplitude, cursor, patience };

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
    const scale = wallpaper ? 1.0 : 1;
    const opacity = wallpaper ? 0.95 : 0.95;

    const eyeHalfW = U * 0.105 * scale;
    const eyeDX = U * 0.175 * scale;
    const eyeHBase = U * 0.035 * scale;
    const mouthHalfW = U * 0.17 * scale;
    const mouthHMax = U * 0.035 * scale;

    // Green code rain, wallpaper only. It lives behind the face.
    // Big, sharp glyphs — the user wants readable matrix streams.
    const rainFont = Math.max(18, U * 0.022);
    const rainCols = wallpaper ? Math.min(44, Math.max(14, Math.floor(width / (rainFont * 1.7)))) : 0;
    // ASCII-only: Windows monospace fonts render katakana as tofu boxes.
    const rainGlyphs = "01ABCDEF#$%&@*+=<>/\\|0123456789";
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
      // lastFrame must stay at the last *drawn* frame; updating it before the
      // gate makes every rAF fail the check and leaves the wallpaper blank.
      if (wallpaper && dt < 0.03) {
        raf = requestAnimationFrame(draw);
        return;
      }
      lastFrame = now;
      const t = (now - start) / 1000;
      const st = stateRef.current;
      const amp = Math.min(1, (st.lipSyncAmplitude || 0) * 2.4);
      const speaking = st.mascotState === "speaking" || amp > 0.05;
      const listening = st.mascotState === "listening";
      const thinking = st.mascotState === "thinking" || st.mascotState === "working";
      const happy = st.mascotState === "happy" || st.mascotState === "greeting";
      const error = st.mascotState === "error";
      const mood = moodFromPatience(st.patience ?? 85);
      const anger = angerFromPatience(st.patience ?? 85);

      ctx.clearRect(0, 0, width, height);
      if (wallpaper) {
        ctx.fillStyle = "rgba(3,9,6,0.35)";
        ctx.fillRect(0, 0, width, height);
      }

      // ---------- patience palette ----------
      // Calm is cold green; anger burns through amber into blood red.
      const pal =
        mood === "calm"
          ? { core: "#5ef0c0", hot: "#dcfff4", halo: "94,240,192", tint: "10,80,72", tintA: 0.3 }
          : mood === "annoyed"
            ? { core: "#ffc857", hot: "#fff2c0", halo: "255,200,87", tint: "120,70,10", tintA: 0.34 }
            : mood === "angry"
              ? { core: "#ff6b35", hot: "#ffc2a0", halo: "255,107,53", tint: "150,35,12", tintA: 0.4 }
              : { core: "#ff1a1a", hot: "#ffb8b8", halo: "255,26,26", tint: "120,0,0", tintA: 0.48 };
      const core = error ? "#ff2d55" : happy ? pal.hot : pal.core;
      const hot = error ? "#ff9db0" : happy ? "#ffe0b8" : pal.hot;
      const halo = error ? "255,45,85" : happy ? "255,200,140" : pal.halo;
      const energy = listening ? 1.25 : thinking ? 0.8 : speaking ? 1.45 : 1.0 + anger * 0.25;
      const breathe = 1 + Math.sin(t * 0.8) * (0.04 + anger * 0.02);

      // ---------- full-screen mood tint (patience drives the color) ----------
      if (!size || wallpaper) {
        const pulse = mood === "furious" ? 0.7 + 0.3 * Math.sin(t * 4.2) : 1;
        const alpha = pal.tintA * pulse;
        const tint = ctx.createRadialGradient(cx, cy, U * 0.05, cx, cy, Math.max(width, height) * 0.78);
        tint.addColorStop(0, `rgba(${pal.tint},${(alpha * 0.3).toFixed(3)})`);
        tint.addColorStop(0.55, `rgba(${pal.tint},${(alpha * 0.7).toFixed(3)})`);
        tint.addColorStop(1, `rgba(${pal.tint},${alpha.toFixed(3)})`);
        ctx.fillStyle = tint;
        ctx.fillRect(0, 0, width, height);

        const vig = ctx.createRadialGradient(cx, cy, U * 0.28, cx, cy, Math.max(width, height) * 0.78);
        vig.addColorStop(0, "rgba(0,0,0,0)");
        vig.addColorStop(1, `rgba(0,0,0,${(wallpaper ? 0.55 : 0.35).toFixed(3)})`);
        ctx.fillStyle = vig;
        ctx.fillRect(0, 0, width, height);
      }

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
          const drift = Math.sin(t * 0.18) * rainFont * 0.35;
          for (let c = 0; c < rainCols; c++) {
            const x = (c + 0.5) * (width / rainCols) + drift;
            const head = rainDrops[c];
            for (let k = 0; k < 9; k++) {
              const row = head - k;
              if (row < 0) continue;
              const alpha = (k === 0 ? 1.0 : 0.38 * (1 - k / 10)) * opacity;
              // No shadowBlur here — it is the main GPU killer on fullscreen canvas.
              ctx.fillStyle = k === 0
                ? `rgba(120,255,150,${alpha.toFixed(3)})`
                : `rgba(0,220,80,${alpha.toFixed(3)})`;
              const ch = rainGlyphs[(c * 13 + Math.floor(row) * 7 + step) % rainGlyphs.length];
              ctx.fillText(ch, x, row * rainFont);
            }
            rainDrops[c] += 0.5 + (c % 7) * 0.14;
            if (rainDrops[c] > rows + 7) rainDrops[c] = -Math.random() * 10;
          }
          ctx.textAlign = "left";
        }
      }

      // ---------- scanline sweep ----------
      if (wallpaper) {
        const scanY = (t * 52) % height;
        ctx.globalAlpha = 0.055 * opacity;
        ctx.fillStyle = `rgb(${halo})`;
        ctx.fillRect(0, scanY, width, Math.max(1.5, U * 0.0018));
        ctx.globalAlpha = 0.022 * opacity;
        ctx.fillRect(0, scanY - U * 0.035, width, U * 0.035);
        ctx.globalAlpha = 1;
      }

      // ---------- aura: mood-colored gradient radiating from her ----------
      if (wallpaper) {
        // Big gradient that spills from Pracinha to the screen edges —
        // color follows patience (green calm -> red fury).
        const auraR = Math.hypot(width, height) * 0.55;
        const aura = ctx.createRadialGradient(cx, cy, 0, cx, cy, auraR);
        const centerA = Math.min(0.5, 0.22 + amp * 0.2 + anger * 0.12);
        aura.addColorStop(0, `rgba(${halo},${centerA.toFixed(3)})`);
        aura.addColorStop(0.3, `rgba(${halo},0.10)`);
        aura.addColorStop(0.65, `rgba(${halo},0.03)`);
        aura.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = aura;
        ctx.fillRect(0, 0, width, height);
      } else {
        const auraR = U * 0.34 * scale;
        const aura = ctx.createRadialGradient(cx, cy, 0, cx, cy, auraR);
        aura.addColorStop(0, `rgba(${halo},${(0.05 + amp * 0.08).toFixed(3)})`);
        aura.addColorStop(0.6, `rgba(${halo},0.015)`);
        aura.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = aura;
        ctx.fillRect(cx - auraR, cy - auraR, auraR * 2, auraR * 2);
      }

      // ---------- heartbeat rings ----------
      if (speaking || listening || anger > 0.35) {
        const ringStrength = (speaking ? 0.1 : 0.05) + anger * 0.1;
        ctx.save();
        ctx.globalCompositeOperation = "lighter";
        ctx.strokeStyle = `rgb(${halo})`;
        ctx.lineWidth = Math.max(1, U * 0.0016);
        for (let i = 0; i < 2; i++) {
          const phase = (t * (0.42 + anger * 0.25) + i * 0.5) % 1;
          const r = U * 0.24 * (0.72 + phase * 0.85);
          ctx.globalAlpha = (1 - phase) * ringStrength * opacity;
          ctx.beginPath();
          ctx.arc(cx, cy, r, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.restore();
      }

      if (wallpaper) {
        const shadeR = U * 0.27 * scale;
        const shade = ctx.createRadialGradient(cx, cy, 0, cx, cy, shadeR);
        shade.addColorStop(0, "rgba(2,10,6,0.45)");
        shade.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = shade;
        ctx.fillRect(cx - shadeR, cy - shadeR, shadeR * 2, shadeR * 2);
      }

      // ---------- eyes: almond sockets, glowing iris, slit pupil ----------
      const eyeY = cy - U * 0.05 * scale + gaze.y;
      const eyeH = eyeHBase * (1 + anger * 0.25) * (thinking ? 0.88 : 1);
      const jitterX =
        mood === "furious" && Math.random() < 0.07 ? (Math.random() - 0.5) * U * 0.006 : 0;
      const jitterY =
        mood === "furious" && Math.random() < 0.07 ? (Math.random() - 0.5) * U * 0.004 : 0;

      [-1, 1].forEach((side) => {
        const ex = cx + side * eyeDX + gaze.x + jitterX;
        const ey = eyeY + jitterY;
        const w = eyeHalfW;
        const h = Math.max(1.5, eyeH * lid);
        const outerX = ex + side * w;
        const innerX = ex - side * w;
        const topOuter = ey - h * (1.55 + anger * 0.15);
        const topInner = ey - h * (1.55 - anger * 0.95);
        const bottom = ey + h * 1.05;

        // Deep socket: a skull hollow around the eye, darker as patience burns.
        ctx.globalCompositeOperation = "source-over";
        const socketR = w * 1.55;
        const socket = ctx.createRadialGradient(ex, ey, 0, ex, ey, socketR);
        socket.addColorStop(0, `rgba(0,0,0,${(0.34 + anger * 0.4).toFixed(3)})`);
        socket.addColorStop(0.6, `rgba(0,0,0,${(0.16 + anger * 0.22).toFixed(3)})`);
        socket.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = socket;
        ctx.beginPath();
        ctx.ellipse(ex, ey, socketR, h * (2.8 + anger * 2.2), 0, 0, Math.PI * 2);
        ctx.fill();

        if (lid < 0.22) {
          ctx.globalAlpha = 0.55 * opacity;
          ctx.strokeStyle = core;
          ctx.lineWidth = Math.max(1, U * 0.0018);
          ctx.beginPath();
          ctx.moveTo(outerX, ey);
          ctx.quadraticCurveTo(ex, ey + h * 0.6, innerX, ey);
          ctx.stroke();
          ctx.globalAlpha = 1;
          return;
        }

        const eyePath = () => {
          ctx.beginPath();
          ctx.moveTo(outerX, ey);
          ctx.bezierCurveTo(outerX - side * w * 0.42, topOuter, innerX + side * w * 0.42, topInner, innerX, ey);
          ctx.bezierCurveTo(innerX + side * w * 0.38, bottom, outerX - side * w * 0.38, bottom, outerX, ey);
          ctx.closePath();
        };

        // Sclera: near-black, so the iris and slit are the only light.
        ctx.save();
        eyePath();
        ctx.clip();
        ctx.fillStyle = "rgba(4,6,8,0.98)";
        ctx.fillRect(ex - w, ey - h * 2, w * 2, h * 4);

        // Iris glow.
        ctx.globalCompositeOperation = "lighter";
        const irisR = h * 1.55;
        const iris = ctx.createRadialGradient(ex, ey, 0, ex, ey, irisR);
        iris.addColorStop(0, hot);
        iris.addColorStop(0.35, core);
        iris.addColorStop(0.8, `rgba(${halo},0.35)`);
        iris.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = iris;
        ctx.beginPath();
        ctx.arc(ex, ey, irisR, 0, Math.PI * 2);
        ctx.fill();

        ctx.globalAlpha = (0.55 + anger * 0.35) * opacity;
        ctx.strokeStyle = hot;
        ctx.lineWidth = Math.max(1, U * 0.0016);
        ctx.beginPath();
        ctx.arc(ex, ey, irisR * 0.78, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = 1;

        // The sound-wave signature lives inside the iris.
        const bars = 13;
        const barW = (w * 1.15) / bars;
        for (let i = 0; i < bars; i++) {
          const u = (i / (bars - 1)) * 2 - 1;
          const env = Math.pow(Math.max(0, 1 - u * u), 0.5);
          const wave = 0.5 + 0.5 * Math.sin(t * (3.2 + energy) + i * 0.9 + side);
          const bh = Math.max(0.7, env * h * (0.18 + wave * 0.28 + anger * 0.18) * energy);
          roundedBar(
            ex - w * 0.575 + i * barW + barW / 2, ey, barW * 0.42, bh,
            wave > 0.7 ? hot : core, 0.55, 8 + anger * 10
          );
        }

        // Slit pupil.
        ctx.globalCompositeOperation = "source-over";
        const slitH = Math.max(2, h * (1.25 + anger * 0.45));
        const slitW = Math.max(1.4, w * 0.045);
        ctx.fillStyle = `rgba(${halo},${(0.14 + anger * 0.14).toFixed(3)})`;
        ctx.beginPath();
        ctx.ellipse(ex, ey, slitW * 3.4, slitH * 0.95, 0, 0, Math.PI * 2);
        ctx.fill();

        ctx.globalAlpha = 0.96 * opacity;
        ctx.fillStyle = "#020304";
        ctx.beginPath();
        ctx.ellipse(ex, ey, slitW, slitH, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = (0.4 + 0.5 * anger) * opacity;
        ctx.strokeStyle = hot;
        ctx.lineWidth = Math.max(1, U * 0.0012);
        ctx.beginPath();
        ctx.ellipse(ex, ey, slitW * 1.35, slitH * 1.02, 0, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.restore();

        // Heavy upper lid / lash line.
        ctx.globalCompositeOperation = "source-over";
        ctx.globalAlpha = (0.6 + anger * 0.35) * opacity;
        ctx.strokeStyle = "#020304";
        ctx.lineWidth = Math.max(1.5, U * 0.0035);
        ctx.beginPath();
        ctx.moveTo(outerX, ey);
        ctx.bezierCurveTo(outerX - side * w * 0.42, topOuter, innerX + side * w * 0.42, topInner, innerX, ey);
        ctx.stroke();
        ctx.globalAlpha = 1;

        // Angry brow: outer end high, inner end low.
        if (anger > 0.08) {
          const browOuterX = outerX + side * w * 0.1;
          const browInnerX = innerX - side * w * 0.1;
          const browOuterY = ey - h * (2.0 + anger * 0.8);
          const browInnerY = ey - h * (1.2 - anger * 0.35);
          ctx.globalAlpha = (0.2 + 0.65 * anger) * opacity;
          ctx.strokeStyle = core;
          ctx.lineWidth = Math.max(1.5, U * 0.0042 * scale);
          ctx.beginPath();
          ctx.moveTo(browOuterX, browOuterY);
          ctx.quadraticCurveTo(ex, ey - h * (1.8 + anger * 0.4), browInnerX, browInnerY);
          ctx.stroke();
          ctx.globalAlpha = 1;
        }
      });
      ctx.globalCompositeOperation = "lighter";

      // ---------- mouth: a real frequency spectrum ----------
      // Vertical bars vibrating with her voice amplitude — not a solid bar.
      const mouthY = cy + U * 0.12 * scale + gaze.y * 0.5;
      const BARS = 24;
      const barGap = (mouthHalfW * 2) / BARS;
      const speechEnergy = speaking ? Math.min(1.6, 0.35 + amp * 2.2) : listening ? 0.55 : 0.4;
      for (let i = 0; i < BARS; i++) {
        const u = (i / (BARS - 1)) * 2 - 1;
        const env = Math.pow(Math.max(0, 1 - u * u), 0.5); // softer at the edges
        // pseudo-spectrum: layered sines + per-bar hash so bars don't move in sync
        const hash = Math.sin(i * 12.9898) * 43758.5453;
        const jitter = hash - Math.floor(hash);
        const wave =
          Math.abs(Math.sin(t * (6 + amp * 14) + i * 0.9 + jitter * 6.28)) * 0.6 +
          Math.abs(Math.sin(t * 11.3 + i * 1.7 + jitter * 3.0)) * 0.4;
        const h = Math.max(
          1.2,
          env * mouthHMax * speechEnergy * (0.35 + wave * (0.65 + amp * 1.4)) * breathe
        );
        roundedBar(
          cx - mouthHalfW + (i + 0.5) * barGap,
          mouthY,
          barGap * 0.62,
          h,
          speaking && wave > 0.75 ? hot : core,
          Math.min(1, 0.45 + wave * 0.4) * opacity,
          8
        );
      }

      // ---------- thinking spinner floating above her head ----------
      if (thinking) {
        const sx = cx + gaze.x;
        const sy = cy - U * 0.16 * scale;
        const sr = U * 0.028 * scale;
        ctx.save();
        ctx.globalCompositeOperation = "lighter";
        ctx.strokeStyle = hot;
        ctx.lineWidth = Math.max(2, U * 0.006 * scale);
        ctx.shadowColor = hot;
        ctx.shadowBlur = 8;
        ctx.globalAlpha = 0.9 * opacity;
        ctx.beginPath();
        ctx.arc(sx, sy, sr, t * 5.0, t * 5.0 + 4.2);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(sx, sy, sr * 0.62, -t * 7.0, -t * 7.0 + 3.0);
        ctx.stroke();
        ctx.restore();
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
