"""Memory Manager for Winny facts, notes, and reminders (Phase 6)."""

from datetime import datetime
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional
import structlog
from memory.db import init_database, get_db_path
from memory.sanitizer import check_sensitive_content
from proactive.scheduler import parse_natural_time

logger = structlog.get_logger("winny.memory.manager")


class MemoryManager:
    def __init__(self, db_path: Optional[Path] = None):
        self.conn = init_database(db_path)
        self._lock = threading.Lock()

    # ------------------ FACTS & RECALL ------------------

    def remember(self, key: str, value: str, source: str = "user") -> Dict[str, Any]:
        """Store a durable key-value fact into memory."""
        # Sanitize against passwords, card numbers, or IDs
        is_sensitive_key, reason_key = check_sensitive_content(key)
        is_sensitive_val, reason_val = check_sensitive_content(value)
        if is_sensitive_key or is_sensitive_val:
            reason = reason_key or reason_val
            logger.warning("remember_blocked_sensitive_data", key=key, reason=reason)
            return {
                "ok": False,
                "error": f"Refused to store sensitive information: {reason}",
                "stored": False,
            }

        cleaned_key = key.strip()
        cleaned_val = value.strip()
        now = datetime.now().isoformat()

        try:
            with self._lock:
                with self.conn:
                    self.conn.execute(
                        """
                        INSERT INTO facts (key, value, source, updated_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(key) DO UPDATE SET
                            value = excluded.value,
                            source = excluded.source,
                            updated_at = excluded.updated_at
                        """,
                        (cleaned_key, cleaned_val, source, now),
                    )
            logger.info("fact_remembered", key=cleaned_key, value=cleaned_val)
            return {
                "ok": True,
                "key": cleaned_key,
                "value": cleaned_val,
                "error": None,
            }
        except Exception as e:
            logger.error("remember_failed", error=str(e))
            return {"ok": False, "error": f"Database error: {str(e)}"}

    def forget(self, query: str) -> Dict[str, Any]:
        """Remove facts matching the query key."""
        target = query.strip()
        try:
            with self._lock:
                with self.conn:
                    # First try exact match
                    cursor = self.conn.execute("DELETE FROM facts WHERE LOWER(key) = LOWER(?)", (target,))
                    deleted = cursor.rowcount
                    if deleted == 0:
                        # Try LIKE partial match
                        cursor = self.conn.execute("DELETE FROM facts WHERE LOWER(key) LIKE LOWER(?)", (f"%{target}%",))
                        deleted = cursor.rowcount

            logger.info("facts_forgotten", query=target, deleted_count=deleted)
            return {
                "ok": True,
                "deleted": deleted,
                "message": f"Forgot {deleted} memory item(s) matching '{target}'.",
                "error": None,
            }
        except Exception as e:
            logger.error("forget_failed", error=str(e))
            return {"ok": False, "error": str(e)}

    def recall(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Retrieve relevant facts matching keywords in query."""
        terms = [t for t in re.findall(r"\w+", query.lower()) if len(t) > 2]
        with self._lock:
            if not terms:
                cursor = self.conn.execute("SELECT key, value, updated_at FROM facts ORDER BY updated_at DESC LIMIT ?", (limit,))
                return [dict(row) for row in cursor.fetchall()]

            # Score matching facts
            cursor = self.conn.execute("SELECT key, value, updated_at FROM facts")
            all_facts = cursor.fetchall()

        scored: List[tuple[int, dict]] = []
        for row in all_facts:
            item = dict(row)
            text_to_search = f"{item['key']} {item['value']}".lower()
            score = sum(1 for term in terms if term in text_to_search)
            if score > 0:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:limit]]

    def get_all_facts(self) -> Dict[str, str]:
        """Return all remembered facts as a key-value dictionary for system prompt injection."""
        try:
            with self._lock:
                cursor = self.conn.execute("SELECT key, value FROM facts ORDER BY updated_at DESC")
                return {row["key"]: row["value"] for row in cursor.fetchall()}
        except Exception:
            return {}

    # ------------------ NOTES ------------------

    def create_note(self, title: str, content: str) -> Dict[str, Any]:
        """Create a user note in SQLite."""
        now = datetime.now().isoformat()
        try:
            with self._lock:
                with self.conn:
                    cursor = self.conn.execute(
                        "INSERT INTO notes (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
                        (title.strip(), content.strip(), now, now),
                    )
                note_id = cursor.lastrowid
            logger.info("note_created", id=note_id, title=title)
            return {
                "ok": True,
                "id": note_id,
                "title": title,
                "error": None,
            }
        except Exception as e:
            logger.error("create_note_failed", error=str(e))
            return {"ok": False, "error": str(e)}

    def search_notes(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Search notes by title or content."""
        q = f"%{query.strip()}%"
        try:
            with self._lock:
                cursor = self.conn.execute(
                    """
                    SELECT id, title, content, created_at, updated_at
                    FROM notes
                    WHERE title LIKE ? OR content LIKE ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (q, q, limit),
                )
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error("search_notes_failed", error=str(e))
            return []

    # ------------------ REMINDERS ------------------

    def set_reminder(self, text: str, trigger_at: str) -> Dict[str, Any]:
        """Set a scheduled reminder using natural-language or ISO time parsing."""
        dt = parse_natural_time(trigger_at)
        if not dt:
            # Fallback attempt to parse direct ISO format
            try:
                dt = datetime.fromisoformat(trigger_at.strip())
            except Exception:
                return {
                    "ok": False,
                    "error": f"Could not parse reminder time '{trigger_at}'. Try 'in 15 minutes', 'tomorrow at 9am', or 'at 4:30 pm'.",
                }

        iso_trigger = dt.isoformat()
        now = datetime.now()
        now_iso = now.isoformat()
        seconds_from_now = max(0, int((dt - now).total_seconds()))
        readable_time = dt.strftime("%A, %b %d at %I:%M %p")

        try:
            with self._lock:
                with self.conn:
                    cursor = self.conn.execute(
                        "INSERT INTO reminders (text, trigger_at, status, created_at) VALUES (?, ?, 'pending', ?)",
                        (text.strip(), iso_trigger, now_iso),
                    )
                rem_id = cursor.lastrowid
            logger.info("reminder_scheduled", id=rem_id, text=text, trigger_at=iso_trigger)
            return {
                "ok": True,
                "id": rem_id,
                "text": text.strip(),
                "trigger_at": iso_trigger,
                "readable_time": readable_time,
                "seconds_from_now": seconds_from_now,
                "error": None,
            }
        except Exception as e:
            logger.error("set_reminder_failed", error=str(e))
            return {"ok": False, "error": str(e)}

    def list_reminders(self, status: Optional[str] = "pending") -> List[Dict[str, Any]]:
        """List reminders, optionally filtered by status."""
        try:
            with self._lock:
                if status:
                    cursor = self.conn.execute(
                        "SELECT id, text, trigger_at, status, created_at FROM reminders WHERE status = ? ORDER BY trigger_at ASC",
                        (status,),
                    )
                else:
                    cursor = self.conn.execute(
                        "SELECT id, text, trigger_at, status, created_at FROM reminders ORDER BY trigger_at ASC"
                    )
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error("list_reminders_failed", error=str(e))
            return []

    def cancel_reminder(self, reminder_id: int) -> Dict[str, Any]:
        """Cancel a reminder by ID."""
        try:
            with self._lock:
                with self.conn:
                    cursor = self.conn.execute(
                        "UPDATE reminders SET status = 'cancelled' WHERE id = ?",
                        (reminder_id,),
                    )
                affected = cursor.rowcount
            return {
                "ok": affected > 0,
                "id": reminder_id,
                "message": "Reminder cancelled." if affected > 0 else "Reminder not found.",
                "error": None if affected > 0 else "Reminder not found",
            }
        except Exception as e:
            logger.error("cancel_reminder_failed", error=str(e))
            return {"ok": False, "error": str(e)}


# Global singleton instance
memory_manager = MemoryManager()
