"""Proactive Engine coordinating timers, morning briefing, file watchers, and idle behaviors (Phase 8)."""

import asyncio
import sqlite3
from typing import Any, Callable, Dict, Optional
import structlog

from config import WinnyConfig
from memory.db import init_database
from .briefing import MorningBriefingService
from .idle import IdleBehaviorTracker
from .scheduler import ReminderScheduler
from .watchdog_rules import FileWatcherManager

logger = structlog.get_logger("winny.proactive.engine")


class ProactiveEngine:
    """Master coordinator for all proactive background services."""

    def __init__(self, config: Optional[WinnyConfig] = None, db_conn: Optional[sqlite3.Connection] = None):
        self.config = config or WinnyConfig.load()
        self.conn = db_conn or init_database()
        self._emit_fn: Optional[Callable[[Dict[str, Any]], Any]] = None

        self.scheduler = ReminderScheduler(
            db_conn=self.conn,
            on_trigger=self._on_reminder_triggered,
            poll_interval=1.0,
        )
        self.briefing = MorningBriefingService(
            db_conn=self.conn,
            config=self.config,
            emit_fn=self._emit_event,
        )
        self.file_watchers = FileWatcherManager(
            db_conn=self.conn,
            on_action=self._on_file_rule_action,
        )
        self.idle_tracker = IdleBehaviorTracker(
            idle_sleep_seconds=self.config.proactive.idle_sleep_seconds,
            emit_fn=self._emit_event,
        )
        self._started = False

    def set_emitter(self, emit_fn: Callable[[Dict[str, Any]], Any]) -> None:
        """Register WebSocket emitter for outbound proactive events."""
        self._emit_fn = emit_fn
        self.briefing.emit_fn = emit_fn
        self.idle_tracker.emit_fn = emit_fn

    async def _emit_event(self, msg: Dict[str, Any]) -> None:
        if self._emit_fn:
            try:
                res = self._emit_fn(msg)
                if asyncio.iscoroutine(res):
                    await res
            except Exception as e:
                logger.error("proactive_emit_failed", error=str(e))

    def _on_reminder_triggered(self, reminder: Dict[str, Any]) -> None:
        """Handle due reminder alert."""
        text = reminder.get("text", "Reminder")
        logger.info("handling_reminder_trigger", id=reminder.get("id"), text=text)

        # Dispatch UI events: Toast alert, message box notification, and happy/speaking mascot
        asyncio.create_task(self._emit_event({
            "type": "toast",
            "payload": {
                "level": "info",
                "text": f"⏰ Reminder: {text}",
            },
        }))
        asyncio.create_task(self._emit_event({
            "type": "reminder_alert",
            "payload": {
                "id": reminder.get("id"),
                "text": text,
            },
        }))

    def _on_file_rule_action(self, event_data: Dict[str, Any]) -> None:
        """Handle file watcher rule action."""
        logger.info("handling_file_rule_action", event=event_data)
        asyncio.create_task(self._emit_event({
            "type": "toast",
            "payload": {
                "level": "info",
                "text": event_data.get("message", "File rule executed."),
            },
        }))

    def start(self) -> None:
        """Start all proactive background services."""
        if self._started or not self.config.proactive.enabled:
            return
        self._started = True

        # 1. Start Reminders Scheduler
        self.scheduler.start()

        # 2. Start File Watchers (if enabled)
        if self.config.proactive.file_watchers:
            self.file_watchers.start()

        # 3. Start Idle Tracker
        self.idle_tracker.start()

        # 4. Schedule Morning Briefing check
        if self.config.proactive.morning_briefing:
            asyncio.create_task(self._run_morning_briefing_check())

        logger.info("proactive_engine_started")

    def stop(self) -> None:
        """Stop all proactive background services."""
        self._started = False
        self.scheduler.stop()
        self.file_watchers.stop()
        self.idle_tracker.stop()
        logger.info("proactive_engine_stopped")

    async def _run_morning_briefing_check(self) -> None:
        """Delay slightly after startup then trigger morning briefing if eligible."""
        await asyncio.sleep(4.0)
        try:
            briefing = await self.briefing.generate_briefing(force=False)
            if briefing:
                await self._emit_event({
                    "type": "morning_briefing",
                    "payload": briefing,
                })
                # Display in assistant message box
                await self._emit_event({
                    "type": "assistant_delta",
                    "payload": {"text": briefing["text"]},
                })
                await self._emit_event({"type": "assistant_done", "payload": {}})
        except Exception as e:
            logger.error("morning_briefing_startup_check_failed", error=str(e))


# Global singleton instance
proactive_engine = ProactiveEngine()
