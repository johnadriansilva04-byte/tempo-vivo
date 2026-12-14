import { useEffect } from "react";
import { useWinnyStore } from "../store/winnyStore";

export type Mood = "calm" | "annoyed" | "angry" | "furious";

const PATIENCE_KEY = "pracinha_patience";
const LAST_KEY = "pracinha_patience_last";
const EVENT = "pracinha-patience";
export const DEFAULT_PATIENCE = 85;

export function clampPatience(value: number): number {
  return Math.max(0, Math.min(100, value));
}

export function moodFromPatience(patience: number): Mood {
  if (patience >= 75) return "calm";
  if (patience >= 45) return "annoyed";
  if (patience >= 20) return "angry";
  return "furious";
}

/** 0 = calm, 1 = furious. Used to drive eye/brow/mouth intensity. */
export function angerFromPatience(patience: number): number {
  return Math.max(0, Math.min(1, (75 - patience) / 75));
}

export function readStoredPatience(): number {
  try {
    const raw = localStorage.getItem(PATIENCE_KEY);
    const value = raw === null ? NaN : Number(raw);
    return Number.isFinite(value) ? clampPatience(value) : DEFAULT_PATIENCE;
  } catch (_err) {
    return DEFAULT_PATIENCE;
  }
}

export function writePatience(value: number): number {
  const next = clampPatience(value);
  try {
    localStorage.setItem(PATIENCE_KEY, String(next));
  } catch (_err) {}
  useWinnyStore.getState().setPatience(next);
  try {
    window.dispatchEvent(new CustomEvent(EVENT, { detail: next }));
  } catch (_err) {}
  return next;
}

export function adjustPatience(delta: number): number {
  return writePatience(readStoredPatience() + delta);
}

/** A command or an error wears her patience down. */
export function noteInteraction(delta = -6): number {
  try {
    localStorage.setItem(LAST_KEY, String(Date.now()));
  } catch (_err) {}
  return adjustPatience(delta);
}

/**
 * Keeps the patience value shared between the main window and the wallpaper
 * layer. Only the owner window decays/recovers it; viewers just listen.
 */
export function usePatienceSync(owner: boolean): void {
  useEffect(() => {
    const apply = () => useWinnyStore.getState().setPatience(readStoredPatience());
    apply();

    const onStorage = (event: StorageEvent) => {
      if (event.key === PATIENCE_KEY) apply();
    };
    const onLocal = () => apply();
    window.addEventListener("storage", onStorage);
    window.addEventListener(EVENT, onLocal);

    let timer: number | null = null;
    if (owner) {
      try {
        if (!localStorage.getItem(LAST_KEY)) {
          localStorage.setItem(LAST_KEY, String(Date.now()));
        }
      } catch (_err) {}
      timer = window.setInterval(() => {
        let last = 0;
        try {
          last = Number(localStorage.getItem(LAST_KEY)) || 0;
        } catch (_err) {}
        // Left alone for a while: she cools down slowly.
        if (Date.now() - last > 45000) adjustPatience(3);
      }, 15000);
    } else {
      // Storage events are not guaranteed between Electron windows; poll the
      // shared value so the wallpaper always follows the main window.
      timer = window.setInterval(apply, 2000);
    }

    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener(EVENT, onLocal);
      if (timer !== null) window.clearInterval(timer);
    };
  }, [owner]);
}
