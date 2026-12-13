"""Natural-language timers, alarms, and reminders scheduler for Winny (Phase 8)."""

import asyncio
from datetime import datetime, timedelta
import re
import sqlite3
from typing import Any, Callable, Dict, List, Optional
import dateparser
import structlog

logger = structlog.get_logger("winny.proactive.scheduler")


def parse_natural_time(time_str: str) -> Optional[datetime]:
    """Parse a natural-language time string into a future datetime.

    Supports:
    - Relative offsets: "in 10 seconds", "in 5 minutes", "in 2 hours", "in 3 days"
    - Clock times: "at 3:30 PM", "at 15:45", "10:00 am"
    - Day references: "tomorrow at 9am", "next Monday at noon"
    - Direct ISO/dates: "2026-11-01 14:00"
    """
    clean = str(time_str).strip().lower()
    now = datetime.now()

    # Fast-path regex for simple "in X seconds/minutes/hours"
    rel_match = re.match(r"^in\s+(\d+(?:\.\d+)?)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days)$", clean)
    if rel_match:
        qty = float(rel_match.group(1))
        unit = rel_match.group(2)
        if unit.startswith("s"):
            return now + timedelta(seconds=qty)
        elif unit.startswith("m"):
            return now + timedelta(minutes=qty)
        elif unit.startswith("h"):
            return now + timedelta(hours=qty)
        elif unit.startswith("d"):
            return now + timedelta(days=qty)

    # Use dateparser for sophisticated natural language
    try:
        parsed = dateparser.parse(
            clean,
            settings={
                "PREFER_DATES_FROM": "future",
                "RELATIVE_BASE": now,
                "RETURN_AS_TIMEZONE_AWARE": False,
            },
        )
        if parsed:
            # If parsed time is slightly in the past (e.g. "at 9am" when it's 10am), push to tomorrow
            if parsed <= now and ("at " in clean or ":" in clean):
                parsed += timedelta(days=1)
            return parsed
    except Exception as e:
        logger.warning("dateparser_failed", input=time_str, error=str(e))

    return None


class ReminderScheduler:
    """Background service monitoring SQLite reminders and triggering alerts."""

    def __init__(
        self,
        db_conn: sqlite3.Connection,
        on_trigger: Optional[Callable[[Dict[str, Any]], Any]] = None,
        poll_interval: float = 1.0,
    ):
        self.conn = db_conn
        self.on_trigger = on_trigger
        self.poll_interval = poll_interval
        self._running = False
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        """Start the background scheduler task."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("reminder_scheduler_started", interval=self.poll_interval)

    def stop(self) -> None:
        """Stop the background scheduler task."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            self._task = None
        logger.info("reminder_scheduler_stopped")

    async def _run_loop(self) -> None:
        """Periodic loop checking for due reminders."""
        while self._running:
            try:
                await self.check_and_fire_due_reminders()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("reminder_scheduler_error", error=str(e))

            await asyncio.sleep(self.poll_interval)

    async def check_and_fire_due_reminders(self) -> List[Dict[str, Any]]:
        """Query and fire all due reminders whose trigger time has elapsed."""
        now_str = datetime.now().isoformat()
        fired: List[Dict[str, Any]] = []

        try:
            cursor = self.conn.execute(
                """
                SELECT id, text, trigger_at, created_at
                FROM reminders
                WHERE status = 'pending' AND trigger_at <= ?
                ORDER BY trigger_at ASC
                """,
                (now_str,),
            )
            due_items = [dict(row) for row in cursor.fetchall()]

            for item in due_items:
                rem_id = item["id"]
                # Mark as fired in SQLite
                with self.conn:
                    self.conn.execute(
                        "UPDATE reminders SET status = 'fired' WHERE id = ?",
                        (rem_id,),
                    )

                logger.info("reminder_fired", id=rem_id, text=item["text"], trigger_at=item["trigger_at"])
                fired.append(item)

                if self.on_trigger:
                    try:
                        res = self.on_trigger(item)
                        if asyncio.iscoroutine(res):
                            await res
                    except Exception as e:
                        logger.error("reminder_trigger_callback_failed", id=rem_id, error=str(e))

        except Exception as e:
            logger.error("check_due_reminders_failed", error=str(e))

        return fired

    def schedule(self, text: str, time_str: str) -> Dict[str, Any]:
        """Parse natural-language time and insert a new pending reminder."""
        dt = parse_natural_time(time_str)
        if not dt:
            return {
                "ok": False,
                "error": f"Could not understand time expression: '{time_str}'. Try 'in 5 minutes' or 'at 3:00 PM'.",
            }

        iso_time = dt.isoformat()
        now_iso = datetime.now().isoformat()

        try:
            with self.conn:
                cursor = self.conn.execute(
                    "INSERT INTO reminders (text, trigger_at, status, created_at) VALUES (?, ?, 'pending', ?)",
                    (text.strip(), iso_time, now_iso),
                )
            rem_id = cursor.lastrowid
            readable_time = dt.strftime("%A, %b %d at %I:%M %p")
            return {
                "ok": True,
                "id": rem_id,
                "text": text.strip(),
                "trigger_at": iso_time,
                "readable_time": readable_time,
                "seconds_from_now": max(0, int((dt - datetime.now()).total_seconds())),
                "error": None,
            }
        except Exception as e:
            logger.error("schedule_reminder_failed", error=str(e))
            return {"ok": False, "error": f"Database error: {str(e)}"}
