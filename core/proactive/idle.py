"""Mascot Idle Behaviors & Sleep Tracker for Winny (Phase 8).

Tracks user inactivity and triggers subtle desktop animations:
- Blinking, stretching micro-states
- Sleepy / sleeping animation after 5 minutes of inactivity
- Strict rule: NO unprompted speech outside user-enabled proactive features!
"""

import asyncio
import time
from typing import Any, Callable, Dict, Optional
import structlog

logger = structlog.get_logger("winny.proactive.idle")


class IdleBehaviorTracker:
    def __init__(
        self,
        idle_sleep_seconds: int = 300,
        emit_fn: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ):
        self.idle_sleep_seconds = idle_sleep_seconds
        self.emit_fn = emit_fn
        self.last_interaction_time = time.time()
        self.current_state = "idle"  # "idle", "sleeping"
        self._running = False
        self._task: Optional[asyncio.Task] = None

    def record_activity(self) -> None:
        """Call whenever user interacts (types, speaks, clicks, or task runs)."""
        self.last_interaction_time = time.time()
        if self.current_state == "sleeping":
            self.current_state = "idle"
            self._notify_state_change("idle")

    def get_idle_seconds(self) -> float:
        """Return number of seconds since last user interaction."""
        return time.time() - self.last_interaction_time

    def start(self) -> None:
        """Start periodic background idle check loop."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("idle_tracker_started", sleep_threshold=self.idle_sleep_seconds)

    def stop(self) -> None:
        """Stop background idle check loop."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            self._task = None
        logger.info("idle_tracker_stopped")

    async def _run_loop(self) -> None:
        """Check idle time periodically every 10 seconds."""
        while self._running:
            try:
                await asyncio.sleep(10.0)
                idle_sec = self.get_idle_seconds()

                if idle_sec >= self.idle_sleep_seconds and self.current_state != "sleeping":
                    self.current_state = "sleeping"
                    logger.info("mascot_entered_sleep_state", idle_seconds=int(idle_sec))
                    self._notify_state_change("sleeping")

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("idle_loop_error", error=str(e))

    def _notify_state_change(self, new_state: str) -> None:
        """Emit state change to UI without playing unprompted speech."""
        if self.emit_fn:
            try:
                msg = {
                    "type": "state",
                    "payload": {"value": new_state},
                }
                res = self.emit_fn(msg)
                if asyncio.iscoroutine(res):
                    asyncio.create_task(res)
            except Exception as e:
                logger.error("notify_idle_state_failed", error=str(e))
