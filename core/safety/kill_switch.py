"""Emergency kill switch manager for Winny (Section 9 & Phase 7).

Global emergency coordinator:
- Triggered via Ctrl+Shift+F12 hotkey, tray menu 'Stop everything', or WebSocket 'kill' message.
- Immediately cancels the running orchestrator turn.
- Stops TTS synthesis and playback.
- Halts any vision computer-use loop immediately.
- Drops any pending user confirmation requests.
"""

import asyncio
from typing import Callable, List, Optional
import structlog

logger = structlog.get_logger("winny.safety.kill_switch")


class KillSwitchManager:
    def __init__(self):
        self._is_active: bool = False
        self._listeners: List[Callable[[], None]] = []

    def is_active(self) -> bool:
        """Check if kill switch has been activated."""
        return self._is_active

    def assert_healthy(self) -> None:
        """Raise RuntimeError if kill switch has been triggered."""
        if self._is_active:
            raise RuntimeError("Kill switch active: operations halted.")

    def trigger(self, reason: str = "User triggered emergency kill switch") -> None:
        """Activate the kill switch, cancelling all running work."""
        self._is_active = True
        logger.warning("emergency_kill_switch_activated", reason=reason)

        for listener in list(self._listeners):
            try:
                listener()
            except Exception as e:
                logger.error("kill_switch_listener_failed", error=str(e))

    def reset(self) -> None:
        """Reset the kill switch state for a new turn."""
        if self._is_active:
            logger.info("emergency_kill_switch_reset")
        self._is_active = False

    def register_listener(self, callback: Callable[[], None]) -> None:
        """Register a callback to run on kill (e.g. stop audio, cancel task)."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unregister_listener(self, callback: Callable[[], None]) -> None:
        """Unregister a kill switch callback."""
        if callback in self._listeners:
            self._listeners.remove(callback)


# Alias
EmergencyKillSwitch = KillSwitchManager

# Global singleton instance
kill_switch = KillSwitchManager()
