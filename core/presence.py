"""Presence monitor: detects real user input idle time and drives the
fullscreen-presence <-> compact-corner mode switching.

Uses Win32 GetLastInputInfo via ctypes — no keylogging, no content capture,
only the timestamp of the last input event.
"""

import asyncio
import ctypes
import os
import time
from typing import Any, Callable, Coroutine, Optional
import structlog

logger = structlog.get_logger("pracinha.presence")


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]


def _get_idle_ms() -> Optional[float]:
    """Return milliseconds since last user input, or None if unavailable."""
    if os.name != "nt":
        return None
    try:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return None
        tick = ctypes.windll.kernel32.GetTickCount()
        # Handle 32-bit tick wraparound (~49.7 days)
        idle = (tick - lii.dwTime) & 0xFFFFFFFF
        return float(idle)
    except Exception as e:
        logger.debug("get_last_input_info_failed", error=str(e))
        return None


class PresenceMonitor:
    """Polls user idle time and emits presence mode changes.

    Modes:
      - "presence": fullscreen — user idle >= idle_seconds_full
      - "compact":   corner widget — user is active
      - "locked":    session locked / monitor off — treated as presence
    """

    def __init__(
        self,
        emit: Optional[Callable[[dict[str, Any]], Coroutine[Any, Any, None]]] = None,
        idle_seconds_full: float = 45.0,
        idle_seconds_compact: float = 8.0,
        enabled: bool = True,
        auto_switch: bool = True,
    ):
        self.emit = emit
        self.idle_seconds_full = idle_seconds_full
        self.idle_seconds_compact = idle_seconds_compact
        self.enabled = enabled
        self.auto_switch = auto_switch

        self.mode = "compact"
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._manual_override: Optional[str] = None
        self._active_streak: float = 0.0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("presence_monitor_started", idle_full=self.idle_seconds_full)

    def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None

    def set_mode(self, mode: str) -> None:
        """Manual override: 'presence' | 'compact' | 'auto'."""
        mode = mode.lower()
        if mode == "auto":
            self._manual_override = None
            logger.info("presence_mode_auto")
        elif mode in ("presence", "compact"):
            self._manual_override = mode
            self._apply_sync(mode, reason="manual")
            self._schedule_emit(mode, "manual")
            logger.info("presence_mode_manual", mode=mode)
        else:
            logger.warning("presence_mode_invalid", mode=mode)

    @property
    def current_mode(self) -> str:
        return self._manual_override or self.mode

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    async def _loop(self) -> None:
        last_emit = ""
        while self._running:
            try:
                await asyncio.sleep(1.0)
                if not self.enabled or not self.auto_switch:
                    continue
                if self._manual_override == "compact":
                    continue

                idle_ms = _get_idle_ms()
                if idle_ms is None:
                    continue

                idle_s = idle_ms / 1000.0

                # Manual "presence" override auto-releases after ~20s of
                # sustained user activity, so the user can always escape
                # fullscreen by simply using the computer.
                if self._manual_override == "presence":
                    if idle_s < 10.0:
                        self._active_streak += 1.0
                        if self._active_streak >= 20.0:
                            self._manual_override = None
                            self._active_streak = 0.0
                            logger.info("presence_manual_released_by_activity")
                            await self._emit("compact", "activity_release")
                            self._apply_sync("compact", reason="activity_release")
                            continue
                    else:
                        self._active_streak = 0.0
                    continue
                self._active_streak = 0.0

                if self._manual_override:
                    continue
                target = "presence" if idle_s >= self.idle_seconds_full else "compact"

                # Hysteresis: require compact debounce before shrinking,
                # and a small extra margin before re-expanding.
                if target == "compact" and self.mode == "presence":
                    # already handled: presence only exits after idle < full - margin
                    if idle_s >= self.idle_seconds_full - 5.0:
                        continue
                elif target == "presence" and self.mode == "compact":
                    pass  # expand immediately once fully idle

                if target != self.mode:
                    self._apply_sync(target, reason=f"idle={idle_s:.0f}s")
                    await self._emit(target, f"idle={idle_s:.0f}s")

                if self.mode != last_emit:
                    last_emit = self.mode
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("presence_loop_error", error=str(e))
                await asyncio.sleep(2.0)

    def _apply_sync(self, mode: str, reason: str = "") -> None:
        self.mode = mode
        logger.info("presence_mode_changed", mode=mode, reason=reason)

    def _schedule_emit(self, mode: str, reason: str = "") -> None:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._emit(mode, reason))
        except RuntimeError:
            pass

    async def _emit(self, mode: str, reason: str = "") -> None:
        if self.emit:
            try:
                await self.emit({
                    "type": "presence",
                    "payload": {
                        "mode": mode,
                        "form": "eye" if mode == "presence" else "cobra",
                        "reason": reason,
                    },
                })
            except Exception as e:
                logger.error("presence_emit_failed", error=str(e))


presence_monitor = PresenceMonitor()
