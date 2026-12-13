import { useEffect } from "react";
import { invoke } from "../bridge";

export type ClickThroughMode = "capture" | "hover" | "through";

const INTERACTIVE_SELECTOR =
  "button, a, input, textarea, select, label, [role='button'], [data-pracinha-interactive]";

function setIgnore(ignore: boolean, forward: boolean) {
  invoke("set_ignore_cursor_events", { ignore, forward }).catch(() => {});
}

/**
 * Keeps the transparent parts of the window click-through.
 *
 * - capture: window receives all mouse events (onboarding/setup).
 * - hover:   click-through until the cursor is over a control, so the eye and
 *            the empty corners never steal clicks from the desktop.
 * - through: always click-through (fullscreen presence).
 */
export function useClickThrough(mode: ClickThroughMode) {
  useEffect(() => {
    if (mode === "capture") {
      setIgnore(false, false);
      return;
    }
    if (mode === "through") {
      setIgnore(true, false);
      return;
    }

    let ignoring = true;
    let raf = 0;
    let lastX = -1;
    let lastY = -1;

    const apply = (ignore: boolean) => {
      if (ignore === ignoring) return;
      ignoring = ignore;
      setIgnore(ignore, ignore);
    };

    const check = () => {
      raf = 0;
      if (lastX < 0 || lastY < 0) return;
      const stack = document.elementsFromPoint(lastX, lastY);
      const overControl = stack.some((el) => !!el.closest(INTERACTIVE_SELECTOR));
      apply(!overControl);
    };

    const onMove = (e: MouseEvent) => {
      lastX = e.clientX;
      lastY = e.clientY;
      if (!raf) raf = requestAnimationFrame(check);
    };

    const onLeave = () => apply(true);

    setIgnore(true, true);
    window.addEventListener("mousemove", onMove, { passive: true });
    window.addEventListener("mouseleave", onLeave);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseleave", onLeave);
      if (raf) cancelAnimationFrame(raf);
      setIgnore(false, false);
    };
  }, [mode]);
}
