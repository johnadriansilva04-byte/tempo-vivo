import React, { useEffect, useRef } from "react";
import { useWinnyStore } from "../store/winnyStore";

interface PracinhaEyeProps {
  /** Rendered size in px (square). */
  size?: number;
  /** External cursor position override {x,y} in screen coords. */
  cursor?: { x: number; y: number } | null;
  /** Visual variant: "eye" giant watcher or "mini" corner widget. */
  variant?: "eye" | "mini";
}

/**
 * The watcher: a single dark eye with a glowing red iris.
 * - Pupil tracks the cursor (or performs slow security-camera saccades when idle)
 * - Blink every ~4s
 * - Pulse + smoke wisps while speaking
 */
export const PracinhaEye: React.FC<PracinhaEyeProps> = ({
  size = 400,
  cursor = null,
  variant = "eye",
}) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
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

    let raf = 0;
    let start = performance.now();
    let nextBlink = start + 2500 + Math.random() * 2500;
    let blinkStart = -1;
    let gaze = { x: 0, y: 0 };
    let saccadeTarget = { x: 0, y: 0 };
    let nextSaccade = start + 1200;
    const particles: { x: number; y: number; r: number; vy: number; life: number }[] = [];

    const draw = (now: number) => {
      const t = (now - start) / 1000;
      const st = stateRef.current;
      const cx = size / 2;
      const cy = size / 2;
      const R = size * (variant === "mini" ? 0.46 : 0.42); // eye radius

      ctx.clearRect(0, 0, size, size);

      // ---- gaze target ----
      let tx = 0, ty = 0;
      if (st.cursor) {
        // cursor is in screen coords; window pos via screenX/Y
        const wx = window.screenX + size / 2;
        const wy = window.screenY + size / 2;
        const dx = st.cursor.x - wx;
        const dy = st.cursor.y - wy;
        const dist = Math.hypot(dx, dy) || 1;
        const max = R * 0.55;
        tx = (dx / dist) * Math.min(max, dist * 0.06);
        ty = (dy / dist) * Math.min(max, dist * 0.06);
      } else {
        // idle saccades: dart around like a security camera
        if (now > nextSaccade) {
          nextSaccade = now + 1400 + Math.random() * 2600;
          const a = Math.random() * Math.PI * 2;
          const r = Math.random() * R * 0.45;
          saccadeTarget = { x: Math.cos(a) * r, y: Math.sin(a) * r * 0.6 };
        }
        tx = saccadeTarget.x;
        ty = saccadeTarget.y;
      }
      // smooth pursuit
      gaze.x += (tx - gaze.x) * 0.12;
      gaze.y += (ty - gaze.y) * 0.12;

      // ---- blink ----
      let lidScale = 1;
      if (now > nextBlink) {
        blinkStart = now;
        nextBlink = now + 3200 + Math.random() * 3200;
      }
      if (blinkStart > 0) {
        const bt = (now - blinkStart) / 180;
        if (bt >= 1) blinkStart = -1;
        else lidScale = 1 - Math.sin(bt * Math.PI) * 0.92;
      }

      // ---- speaking pulse ----
      const amp = st.lipSyncAmplitude || 0;
      const speaking = st.mascotState === "speaking" || amp > 0.04;
      const pulse = speaking ? 1 + amp * 0.06 * Math.sin(t * 22) : 1 + Math.sin(t * 0.9) * 0.008;

      ctx.save();
      ctx.translate(cx, cy);
      ctx.scale(1, Math.max(0.06, lidScale));

      // sclera — dark socket
      const socket = ctx.createRadialGradient(0, 0, R * 0.2, 0, 0, R * 1.25);
      socket.addColorStop(0, "rgba(24,20,28,0.98)");
      socket.addColorStop(0.75, "rgba(12,10,16,0.9)");
      socket.addColorStop(1, "rgba(8,7,12,0)");
      ctx.fillStyle = socket;
      ctx.beginPath();
      ctx.ellipse(0, 0, R * 1.18, R * 1.28, 0, 0, Math.PI * 2);
      ctx.fill();

      // iris
      const irisR = R * 0.62 * pulse;
      const ig = ctx.createRadialGradient(gaze.x * 0.4, gaze.y * 0.4, irisR * 0.1, gaze.x * 0.4, gaze.y * 0.4, irisR);
      ig.addColorStop(0, "#ff2d2d");
      ig.addColorStop(0.45, "#c4001a");
      ig.addColorStop(0.8, "#5c0010");
      ig.addColorStop(1, "#2a0008");
      ctx.fillStyle = ig;
      ctx.beginPath();
      ctx.arc(gaze.x * 0.35, gaze.y * 0.35, irisR, 0, Math.PI * 2);
      ctx.fill();

      // iris striations
      ctx.save();
      ctx.beginPath();
      ctx.arc(gaze.x * 0.35, gaze.y * 0.35, irisR, 0, Math.PI * 2);
      ctx.clip();
      ctx.strokeStyle = "rgba(0,0,0,0.35)";
      ctx.lineWidth = 1;
      for (let i = 0; i < 24; i++) {
        const a = (i / 24) * Math.PI * 2 + t * 0.05;
        ctx.beginPath();
        ctx.moveTo(gaze.x * 0.35 + Math.cos(a) * irisR * 0.55, gaze.y * 0.35 + Math.sin(a) * irisR * 0.55);
        ctx.lineTo(gaze.x * 0.35 + Math.cos(a) * irisR, gaze.y * 0.35 + Math.sin(a) * irisR);
        ctx.stroke();
      }
      ctx.restore();

      // pupil
      const pr = irisR * 0.42;
      ctx.fillStyle = "#050308";
      ctx.beginPath();
      ctx.arc(gaze.x, gaze.y, pr, 0, Math.PI * 2);
      ctx.fill();

      // catchlight
      ctx.fillStyle = "rgba(255,80,80,0.85)";
      ctx.beginPath();
      ctx.arc(gaze.x - pr * 0.35, gaze.y - pr * 0.4, pr * 0.22, 0, Math.PI * 2);
      ctx.fill();

      // upper lid rim
      ctx.strokeStyle = "rgba(120,30,40,0.5)";
      ctx.lineWidth = R * 0.05;
      ctx.beginPath();
      ctx.ellipse(0, 0, R * 1.02, R * 1.12, 0, Math.PI * 1.05, Math.PI * 1.95);
      ctx.stroke();

      ctx.restore();

      // ---- smoke wisps while speaking (drawn unscaled by lid) ----
      if (speaking && particles.length < 26) {
        particles.push({
          x: cx + gaze.x + (Math.random() - 0.5) * R * 0.5,
          y: cy - R * 0.7,
          r: 2 + Math.random() * 4,
          vy: 0.4 + Math.random() * 0.8,
          life: 1,
        });
      }
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i];
        p.y -= p.vy * (1 + amp * 4);
        p.x += Math.sin(t * 2 + i) * 0.3;
        p.r += 0.05;
        p.life -= 0.012;
        if (p.life <= 0) { particles.splice(i, 1); continue; }
        ctx.fillStyle = `rgba(200,200,210,${0.10 * p.life})`;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      }

      raf = requestAnimationFrame(draw);
    };

    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size, variant]);

  return (
    <div
      ref={wrapRef}
      style={{
        width: size,
        height: size,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        pointerEvents: "none",
      }}
    >
      <canvas ref={canvasRef} style={{ width: size, height: size }} />
    </div>
  );
};

export default PracinhaEye;
