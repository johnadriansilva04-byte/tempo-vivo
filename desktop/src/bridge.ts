// Drop-in replacement for @tauri-apps/api/core `invoke`.
// Routes to the Electron preload bridge (window.pracinha) when running
// inside Electron, and no-ops gracefully in a plain browser.

declare global {
  interface Window {
    pracinha?: {
      invoke: (cmd: string, args?: any) => Promise<any>;
      onCursorPos: (cb: (pos: { x: number; y: number }) => void) => () => void;
      onVoiceTrigger?: (cb: () => void) => () => void;
      onWidgetVisibility?: (cb: (visible: boolean) => void) => () => void;
    };
  }
}

export async function invoke<T = any>(cmd: string, args?: Record<string, any>): Promise<T> {
  if (typeof window !== "undefined" && window.pracinha?.invoke) {
    return window.pracinha.invoke(cmd, args);
  }
  // Browser dev fallback: nothing to call
  return undefined as T;
}
