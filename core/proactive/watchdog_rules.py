"""File Watcher Automation Rules for Winny (Phase 8).

Implements user-defined proactive file rules:
- Watches directories using `watchdog` (e.g. %USERPROFILE%\\Downloads)
- Pattern matching with `fnmatch` (e.g. "*.pdf", "*.zip", "screenshot_*")
- Actions: 'move', 'copy', 'notify'
- Rules stored durably in SQLite `file_watcher_rules` table
- Automatic Undo snapshots recorded with `undo_manager`
- Append-only audit logging with `audit_logger`
"""

import asyncio
from datetime import datetime
import fnmatch
import os
from pathlib import Path
import shutil
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional
import structlog
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileMovedEvent
from watchdog.observers import Observer

from safety.audit import audit_logger
from safety.undo import undo_manager

logger = structlog.get_logger("winny.proactive.watchdog")


class RuleFileSystemHandler(FileSystemEventHandler):
    """Event handler triggered when files land in watched directories."""

    def __init__(self, manager: "FileWatcherManager", source_dir: str):
        super().__init__()
        self.manager = manager
        self.source_dir = source_dir

    def on_created(self, event):
        if event.is_directory:
            return
        self.manager.handle_file_event(event.src_path, self.source_dir)

    def on_moved(self, event):
        if event.is_directory:
            return
        # If moved into this watched folder
        self.manager.handle_file_event(event.dest_path, self.source_dir)


class FileWatcherManager:
    """Manages SQLite-backed file watcher rules and watchdog background observers."""

    def __init__(
        self,
        db_conn: sqlite3.Connection,
        on_action: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ):
        self.conn = db_conn
        self.on_action = on_action
        self._observer: Optional[Observer] = None
        self._watches: Dict[str, Any] = {}
        self._running = False
        self._processed_cache: Dict[str, float] = {}  # Deduplicate duplicate events

    def start(self) -> None:
        """Start watchdog observer and load enabled rules from database."""
        if self._running:
            return
        try:
            self._observer = Observer()
            self._observer.start()
            self._running = True
            self.reload_rules()
            logger.info("file_watcher_manager_started")
        except Exception as e:
            logger.error("file_watcher_start_failed", error=str(e))

    def stop(self) -> None:
        """Stop watchdog observer cleanly."""
        self._running = False
        if self._observer:
            try:
                self._observer.stop()
                self._observer.join(timeout=2.0)
            except Exception as e:
                logger.warning("file_watcher_stop_warning", error=str(e))
            self._observer = None
        self._watches.clear()
        logger.info("file_watcher_manager_stopped")

    def reload_rules(self) -> None:
        """Sync watchdog watchers with currently enabled rules in SQLite."""
        if not self._running or not self._observer:
            return

        # Clear existing watches
        self._observer.unschedule_all()
        self._watches.clear()

        rules = self.list_rules(enabled_only=True)
        distinct_sources = set(r["source_dir"] for r in rules)

        for src in distinct_sources:
            try:
                src_path = Path(src).resolve()
                if src_path.exists() and src_path.is_dir():
                    handler = RuleFileSystemHandler(self, str(src_path))
                    watch = self._observer.schedule(handler, str(src_path), recursive=False)
                    self._watches[str(src_path)] = watch
                    logger.info("file_watcher_scheduled", path=str(src_path))
                else:
                    logger.warning("file_watcher_source_missing", path=str(src_path))
            except Exception as e:
                logger.error("file_watcher_schedule_failed", path=src, error=str(e))

    # ------------------ RULE CRUD ------------------

    def add_rule(
        self,
        source_dir: str,
        pattern: str,
        action: str = "move",
        destination_dir: Optional[str] = None,
        name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Add a new file watcher rule to SQLite."""
        from tools.starter import resolve_system_path
        src_resolved = resolve_system_path(source_dir)
        if not src_resolved.exists():
            try:
                src_resolved.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                return {"ok": False, "error": f"Source directory '{source_dir}' does not exist and could not be created: {str(e)}"}

        dest_resolved_str = None
        if action in ("move", "copy"):
            if not destination_dir or not str(destination_dir).strip():
                return {"ok": False, "error": f"Action '{action}' requires a destination_dir."}
            dest_p = resolve_system_path(destination_dir)
            if not dest_p.exists():
                try:
                    dest_p.mkdir(parents=True, exist_ok=True)
                except Exception as e:
                    return {"ok": False, "error": f"Failed to create destination directory '{destination_dir}': {str(e)}"}
            dest_resolved_str = str(dest_p.resolve())

        rule_name = name.strip() if name and name.strip() else f"{action.capitalize()} {pattern} to {Path(destination_dir or '').name}"
        now = datetime.now().isoformat()

        try:
            with self.conn:
                cursor = self.conn.execute(
                    """
                    INSERT INTO file_watcher_rules (name, source_dir, pattern, action, destination_dir, enabled, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                    """,
                    (rule_name, str(src_resolved.resolve()), pattern.strip(), action.lower().strip(), dest_resolved_str, now),
                )
            rule_id = cursor.lastrowid
            logger.info("file_rule_added", id=rule_id, name=rule_name, pattern=pattern)

            # Reload watchers
            self.reload_rules()

            return {
                "ok": True,
                "id": rule_id,
                "name": rule_name,
                "source_dir": str(src_resolved.resolve()),
                "pattern": pattern.strip(),
                "action": action.lower().strip(),
                "destination_dir": dest_resolved_str,
                "enabled": True,
                "error": None,
            }
        except Exception as e:
            logger.error("add_rule_failed", error=str(e))
            return {"ok": False, "error": f"Database error: {str(e)}"}

    def list_rules(self, enabled_only: bool = False) -> List[Dict[str, Any]]:
        """List file automation rules."""
        try:
            if enabled_only:
                cursor = self.conn.execute(
                    "SELECT id, name, source_dir, pattern, action, destination_dir, enabled, created_at FROM file_watcher_rules WHERE enabled = 1"
                )
            else:
                cursor = self.conn.execute(
                    "SELECT id, name, source_dir, pattern, action, destination_dir, enabled, created_at FROM file_watcher_rules"
                )
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error("list_rules_failed", error=str(e))
            return []

    def delete_rule(self, rule_id: int) -> Dict[str, Any]:
        """Delete a file watcher rule."""
        try:
            with self.conn:
                cursor = self.conn.execute("DELETE FROM file_watcher_rules WHERE id = ?", (rule_id,))
            deleted = cursor.rowcount > 0
            if deleted:
                self.reload_rules()
            return {
                "ok": deleted,
                "id": rule_id,
                "message": f"Rule {rule_id} deleted." if deleted else "Rule not found.",
                "error": None if deleted else "Rule not found",
            }
        except Exception as e:
            logger.error("delete_rule_failed", error=str(e))
            return {"ok": False, "error": str(e)}

    def toggle_rule(self, rule_id: int, enabled: bool) -> Dict[str, Any]:
        """Enable or disable a file watcher rule."""
        try:
            with self.conn:
                cursor = self.conn.execute(
                    "UPDATE file_watcher_rules SET enabled = ? WHERE id = ?",
                    (1 if enabled else 0, rule_id),
                )
            updated = cursor.rowcount > 0
            if updated:
                self.reload_rules()
            return {
                "ok": updated,
                "id": rule_id,
                "enabled": enabled,
                "error": None if updated else "Rule not found",
            }
        except Exception as e:
            logger.error("toggle_rule_failed", error=str(e))
            return {"ok": False, "error": str(e)}

    # ------------------ EVENT PROCESSING ------------------

    def handle_file_event(self, file_path_str: str, source_dir: str) -> None:
        """Handle detected file in watched directory against enabled rules."""
        file_path = Path(file_path_str)
        if not file_path.exists() or not file_path.is_file():
            return

        # Deduplicate rapid events for the same file within 2.0s
        now_ts = time.time()
        if file_path_str in self._processed_cache:
            if now_ts - self._processed_cache[file_path_str] < 2.0:
                return
        self._processed_cache[file_path_str] = now_ts

        # Wait briefly for file download/writing to finish (avoid partial read locks)
        time.sleep(0.3)

        filename = file_path.name
        rules = self.list_rules(enabled_only=True)

        for r in rules:
            if str(Path(r["source_dir"]).resolve()) != str(Path(source_dir).resolve()):
                continue

            pattern = r["pattern"]
            if fnmatch.fnmatch(filename.lower(), pattern.lower()):
                self._execute_rule(r, file_path)
                break

    def _execute_rule(self, rule: Dict[str, Any], file_path: Path) -> None:
        """Execute a matched rule action on a file."""
        action = rule["action"].lower()
        dest_dir = rule.get("destination_dir")
        filename = file_path.name

        try:
            if action == "move" and dest_dir:
                dest_path = Path(dest_dir) / filename
                # If target exists, rename with counter
                counter = 1
                stem = file_path.stem
                suffix = file_path.suffix
                while dest_path.exists():
                    dest_path = Path(dest_dir) / f"{stem} ({counter}){suffix}"
                    counter += 1

                # Record undo entry
                undo_manager.record_move(source_path=file_path, target_path=dest_path)
                shutil.move(str(file_path), str(dest_path))
                logger.info("file_rule_moved", file=filename, destination=str(dest_path))

                # Audit log
                audit_logger.log(
                    tool="file_watcher_move",
                    arguments={"file": str(file_path), "dest": str(dest_path), "rule_id": rule["id"]},
                    tier="T1",
                    source="proactive_rule",
                    decision="allowed",
                    result_summary=f"Moved {filename} to {dest_dir}",
                    ok=True,
                )

                if self.on_action:
                    self.on_action({
                        "type": "file_rule_executed",
                        "rule_id": rule["id"],
                        "action": "move",
                        "filename": filename,
                        "destination": str(dest_path),
                        "message": f"Winny sorted '{filename}' into {Path(dest_dir).name}! 📂",
                    })

            elif action == "copy" and dest_dir:
                dest_path = Path(dest_dir) / filename
                shutil.copy2(str(file_path), str(dest_path))
                logger.info("file_rule_copied", file=filename, destination=str(dest_path))

                if self.on_action:
                    self.on_action({
                        "type": "file_rule_executed",
                        "rule_id": rule["id"],
                        "action": "copy",
                        "filename": filename,
                        "destination": str(dest_path),
                        "message": f"Winny copied '{filename}' to {Path(dest_dir).name}!",
                    })

            elif action == "notify":
                logger.info("file_rule_notified", file=filename)
                if self.on_action:
                    self.on_action({
                        "type": "file_rule_executed",
                        "rule_id": rule["id"],
                        "action": "notify",
                        "filename": filename,
                        "destination": str(file_path),
                        "message": f"New file landed: '{filename}'! ✨",
                    })

        except Exception as e:
            logger.error("execute_file_rule_failed", rule_id=rule.get("id"), error=str(e))
