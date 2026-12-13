import React, { useEffect, useRef } from "react";
import { useWinnyStore } from "../store/winnyStore";

interface PracinhaCobraProps {
  size?: number;
  cursor?: { x: number; y: number } | null;
  onClick?: () => void;
  onDoubleClick?: () => void;
}

/**
 * A Cobrinha Fumante — the FEB mascot reimagined as a dark AI entity.
 * Coiled serpent silhouette, glowing eyes that track the cursor,
 * a pipe that smolders, and a mouth that moves with her voice.
 */
export const PracinhaCobra: React.FC<PracinhaCobraProps> = ({
  size = 200,
  cursor = null,
  onClick,
  onDoubleClick,
}) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { mascotState, lipSyncAmplitude, pendingConfirmation, activeTools } = useWinnyStore();

  const stateRef = useRef({ mascotState, lipSyncAmplitude, pendingConfirmation, activeTools, cursor });
  stateRef.current = { mascotState, lipSyncAmplitude, pendingConfirmation, activeTools, cursor };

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
    const start = performance.now();
    const smoke: { x: number; y: number; r: number; vy: number; vx: number; life: number; maxLife: number }[] = [];
    let gaze = { x: 0, y: 0 };

    const draw = (now: number) => {
      const t = (now - start) / 1000;
      const st = stateRef.current;
      const w = size;
      const h = size * 1.15;
      const cx = w / 2;

      ctx.clearRect(0, 0, w, h);

      const amp = st.lipSyncAmplitude || 0;
      const speaking = st.mascotState === "speaking" || amp > 0.04;
      const thinking = st.mascotState === "thinking" || st.mascotState === "working";
      const listening = st.mascotState === "listening";
      const error = st.mascotState === "error";
      const happy = st.mascotState === "happy" || st.mascotState === "greeting";

      // ---- gaze ----
      let tx = 0, ty = 0;
      if (st.cursor) {
        const wx = window.screenX + cx;
        const wy = window.screenY + h * 0.35;
        const dx = st.cursor.x - wx;
        const dy = st.cursor.y - wy;
        const d = Math.hypot(dx, dy) || 1;
        const m = w * 0.06;
        tx = (dx / d) * Math.min(m, d * 0.05);
        ty = (dy / d) * Math.min(m, d * 0.05);
      } else {
        tx = Math.sin(t * 0.6) * w * 0.02;
        ty = Math.cos(t * 0.45) * w * 0.015;
      }
      gaze.x += (tx - gaze.x) * 0.15;
      gaze.y += (ty - gaze.y) * 0.15;

      const breathe = 1 + Math.sin(t * 1.6) * 0.012;

      ctx.save();
      ctx.translate(cx, h * 0.92);
      ctx.scale(breathe, breathe);
      ctx.translate(-cx, -h * 0.92);

      const body = "#171320";
      const bodyEdge = "#2b2338";
      const glow = error ? "#ff3355" : happy ? "#ff7733" : "#ff2d2d";

      // ---- coiled body (3 stacked ellipses, bottom to top) ----
      const coils = [
        { y: h * 0.98, rx: w * 0.40, ry: h * 0.075 },
        { y: h * 0.90, rx: w * 0.36, ry: h * 0.068 },
        { y: h * 0.815, rx: w * 0.315, ry: h * 0.060 },
      ];
      coils.forEach((c) => {
        const grad = ctx.createLinearGradient(cx - c.rx, c.y, cx + c.rx, c.y);
        grad.addColorStop(0, "#0d0a14");
        grad.addColorStop(0.5, body);
        grad.addColorStop(1, "#0d0a14");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.ellipse(cx, c.y, c.rx, c.ry, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = bodyEdge;
        ctx.lineWidth = 1.5;
        ctx.stroke();
        // belly stripe hint
        ctx.strokeStyle = "rgba(255,45,45,0.10)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.ellipse(cx, c.y, c.rx * 0.82, c.ry * 0.55, 0, 0, Math.PI);
        ctx.stroke();
      });

      // tail tip curling right
      ctx.strokeStyle = body;
      ctx.lineWidth = w * 0.045;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(cx + w * 0.36, h * 0.985);
      ctx.quadraticCurveTo(cx + w * 0.48, h * 1.02, cx + w * 0.44, h * 0.94);
      ctx.stroke();
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx + w * 0.44, h * 0.93, w * 0.018, 0, Math.PI * 2);
      ctx.fill();

      // ---- neck rising from coils to head ----
      const headY = h * 0.52;
      const headX = cx + Math.sin(t * 0.5) * w * 0.012;
      ctx.strokeStyle = body;
      ctx.lineWidth = w * 0.075;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(cx, h * 0.80);
      ctx.bezierCurveTo(cx - w * 0.02, h * 0.70, headX - w * 0.05, h * 0.62, headX - w * 0.055, headY + w * 0.06);
      ctx.stroke();
      ctx.strokeStyle = bodyEdge;
      ctx.lineWidth = w * 0.078;
      ctx.globalAlpha = 0.4;
      ctx.stroke();
      ctx.globalAlpha = 1;

      // ---- head ----
      const hr = w * 0.115; // head radius-ish
      const headGrad = ctx.createRadialGradient(headX - hr * 0.3, headY - hr * 0.4, hr * 0.2, headX, headY, hr * 1.3);
      headGrad.addColorStop(0, "#241d33");
      headGrad.addColorStop(1, "#100c1a");
      ctx.fillStyle = headGrad;
      ctx.beginPath();
      ctx.ellipse(headX, headY, hr * 1.05, hr * 0.92, -0.08, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = bodyEdge;
      ctx.lineWidth = 1.5;
      ctx.stroke();

      // jaw / mouth — opens with amplitude
      const mouthOpen = speaking ? Math.min(0.7, amp * 2.6) : thinking ? 0.10 + Math.sin(t * 3) * 0.04 : 0.05;
      const jawY = headY + hr * 0.40;
      ctx.fillStyle = "#050308";
      ctx.beginPath();
      ctx.ellipse(headX + hr * 0.12, jawY, hr * 0.62, hr * (0.22 + mouthOpen * 0.6), 0.05, 0, Math.PI);
      ctx.fill();
      // mouth rim
      ctx.strokeStyle = "rgba(150,45,55,0.6)";
      ctx.lineWidth = w * 0.006;
      ctx.beginPath();
      ctx.ellipse(headX + hr * 0.12, jawY, hr * 0.62, hr * (0.22 + mouthOpen * 0.6), 0.05, 0, Math.PI);
      ctx.stroke();
      if (mouthOpen > 0.12) {
        // tongue flick
        ctx.strokeStyle = "#a02030";
        ctx.lineWidth = w * 0.008;
        ctx.beginPath();
        ctx.moveTo(headX + hr * 0.35, jawY + hr * 0.1);
        ctx.quadraticCurveTo(headX + hr * 0.7, jawY - hr * 0.05 + mouthOpen * hr, headX + hr * 0.95, jawY + hr * 0.15);
        ctx.stroke();
      }

      // ---- eyes (two big glowing serpent eyes, track cursor) ----
      const eyeDX = hr * 0.46;
      const eyeY = headY - hr * 0.22;
      const pupilR = hr * (listening ? 0.24 : 0.20);
      [-1, 1].forEach((side) => {
        const ex = headX + side * eyeDX + gaze.x * 0.9;
        const ey = eyeY + gaze.y * 0.9;
        // dark socket
        ctx.fillStyle = "#0a0710";
        ctx.beginPath();
        ctx.ellipse(ex, ey, pupilR * 1.35, pupilR * 1.5, 0, 0, Math.PI * 2);
        ctx.fill();
        // glow halo
        const halo = ctx.createRadialGradient(ex, ey, 0, ex, ey, pupilR * 3.6);
        halo.addColorStop(0, error ? "rgba(255,40,70,0.55)" : happy ? "rgba(255,140,60,0.5)" : "rgba(255,45,45,0.42)");
        halo.addColorStop(1, "rgba(255,45,45,0)");
        ctx.fillStyle = halo;
        ctx.beginPath();
        ctx.arc(ex, ey, pupilR * 3.6, 0, Math.PI * 2);
        ctx.fill();
        // glowing iris
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.ellipse(ex, ey, pupilR * 0.75, pupilR, 0, 0, Math.PI * 2);
        ctx.fill();
        // vertical slit pupil
        ctx.fillStyle = "#000";
        ctx.beginPath();
        ctx.ellipse(ex, ey, pupilR * 0.22, pupilR * 0.85, 0, 0, Math.PI * 2);
        ctx.fill();
        // catchlight
        ctx.fillStyle = "rgba(255,160,160,0.9)";
        ctx.beginPath();
        ctx.arc(ex - pupilR * 0.25, ey - pupilR * 0.3, pupilR * 0.16, 0, Math.PI * 2);
        ctx.fill();
      });

      // ---- pipe ----
      const pipeX = headX + hr * 1.15;
      const pipeY = headY + hr * 0.55;
      ctx.strokeStyle = "#3a2f22";
      ctx.lineWidth = w * 0.028;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(pipeX - w * 0.005, pipeY);
      ctx.lineTo(pipeX + w * 0.02, pipeY - w * 0.055);
      ctx.stroke();
      // bowl
      ctx.fillStyle = "#4a3b28";
      ctx.beginPath();
      ctx.ellipse(pipeX - w * 0.005, pipeY, w * 0.032, w * 0.024, 0.4, 0, Math.PI * 2);
      ctx.fill();
      // ember
      const emberPulse = 0.6 + Math.sin(t * 2.4) * 0.25 + (speaking ? amp * 0.8 : 0);
      ctx.fillStyle = `rgba(255,${Math.floor(90 + emberPulse * 60)},30,${0.5 + emberPulse * 0.4})`;
      ctx.beginPath();
      ctx.arc(pipeX - w * 0.002, pipeY - w * 0.008, w * 0.011 * emberPulse + 1.5, 0, Math.PI * 2);
      ctx.fill();

      ctx.restore();

      // ---- smoke particles (above everything) ----
      const smokeRate = speaking ? 0.5 : thinking ? 0.18 : 0.09;
      if (Math.random() < smokeRate) {
        smoke.push({
          x: pipeX + w * 0.015 + (Math.random() - 0.5) * 3,
          y: pipeY - w * 0.06,
          r: 1.5 + Math.random() * 2.5,
          vy: 0.25 + Math.random() * 0.4,
          vx: (Math.random() - 0.5) * 0.3,
          life: 1,
          maxLife: 90 + Math.random() * 60,
        });
      }
      for (let i = smoke.length - 1; i >= 0; i--) {
        const p = smoke[i];
        p.y -= p.vy;
        p.x += p.vx + Math.sin(t * 1.5 + i * 0.7) * 0.25;
        p.r += 0.045;
        p.life -= 1 / p.maxLife;
        if (p.life <= 0) { smoke.splice(i, 1); continue; }
        const a = 0.16 * p.life * (speaking ? 1.4 : 1);
        ctx.fillStyle = `rgba(190,195,205,${Math.min(0.22, a)})`;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      }

      // thinking indicator dots
      if (thinking && st.mascotState === "thinking") {
        for (let i = 0; i < 3; i++) {
          const phase = (t * 2 + i * 0.33) % 1;
          ctx.fillStyle = `rgba(255,120,60,${0.25 + phase * 0.55})`;
          ctx.beginPath();
          ctx.arc(cx - 14 + i * 14, h * 0.16, 2.2, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      raf = requestAnimationFrame(draw);
    };

    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size]);

  return (
    <div
      onClick={onClick}
      onDoubleClick={onDoubleClick}
      style={{
        width: size,
        height: size * 1.15,
        cursor: "pointer",
        display: "flex",
        alignItems: "flex-end",
        justifyContent: "center",
      }}
    >
      <canvas ref={canvasRef} style={{ width: size, height: size * 1.15 }} />
    </div>
  );
};

export default PracinhaCobra;
