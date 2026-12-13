"""Undo management for Winny file operations (Section 9).

Stores before-state before any mutating or destructive file operation:
- For overwritten files: saves previous copy in %LOCALAPPDATA%\\Winny\\undo\\<id>_<name>
- For moved/renamed files: records original path and new path
- For created files: records created path (undo = recycle)
- Retention: 7 days retention cleanup
- Tool: undo_last(n=1) reverts the last n operations
"""

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any, Dict, List, Optional
import send2trash
import structlog

logger = structlog.get_logger("winny.safety.undo")


def get_undo_dir() -> Path:
    """Return the undo directory under %LOCALAPPDATA%\\Winny\\undo."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / "Winny" / "undo"
    else:
        base_dir = Path.home() / "AppData" / "Local" / "Winny" / "undo"

    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


@dataclass
class UndoRecord:
    id: str
    action: str  # "overwrite", "move", "create", "delete"
    timestamp: str
    original_path: str
    target_path: Optional[str] = None
    backup_file: Optional[str] = None


class UndoManager:
    def __init__(self, undo_dir: Optional[Path] = None):
        self.undo_dir = undo_dir or get_undo_dir()
        self.undo_dir.mkdir(parents=True, exist_ok=True)
        self.index_file = self.undo_dir / "undo_index.json"
        self._records: List[UndoRecord] = self._load_index()
        self.clean_expired()

    def _load_index(self) -> List[UndoRecord]:
        if not self.index_file.exists():
            return []
        try:
            with open(self.index_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return [UndoRecord(**item) for item in data]
        except Exception as e:
            logger.error("undo_index_load_failed", error=str(e))
            return []

    def _save_index(self) -> None:
        try:
            with open(self.index_file, "w", encoding="utf-8") as f:
                json.dump([asdict(r) for r in self._records], f, indent=2)
        except Exception as e:
            logger.error("undo_index_save_failed", error=str(e))

    def record_overwrite(self, file_path: Path) -> Optional[UndoRecord]:
        """Snapshot an existing file before it is overwritten."""
        if not file_path.exists() or not file_path.is_file():
            return None

        record_id = f"{int(time.time() * 1000)}_{file_path.name}"
        backup_path = self.undo_dir / record_id

        try:
            shutil.copy2(file_path, backup_path)
            record = UndoRecord(
                id=record_id,
                action="overwrite",
                timestamp=datetime.now().isoformat(),
                original_path=str(file_path.resolve()),
                backup_file=str(backup_path.resolve()),
            )
            self._records.append(record)
            self._save_index()
            return record
        except Exception as e:
            logger.error("undo_record_overwrite_failed", file=str(file_path), error=str(e))
            return None

    def record_move(self, source_path: Path, target_path: Path) -> UndoRecord:
        """Record a move or rename operation so it can be moved back."""
        record_id = f"{int(time.time() * 1000)}_move"
        record = UndoRecord(
            id=record_id,
            action="move",
            timestamp=datetime.now().isoformat(),
            original_path=str(source_path.resolve()),
            target_path=str(target_path.resolve()),
        )
        self._records.append(record)
        self._save_index()
        return record

    def record_create(self, file_or_dir_path: Path) -> UndoRecord:
        """Record a created file or directory (undo will recycle it)."""
        record_id = f"{int(time.time() * 1000)}_create"
        record = UndoRecord(
            id=record_id,
            action="create",
            timestamp=datetime.now().isoformat(),
            original_path=str(file_or_dir_path.resolve()),
        )
        self._records.append(record)
        self._save_index()
        return record

    def undo_last(self, n: int = 1) -> Dict[str, Any]:
        """Revert the last n recorded operations."""
        if not self._records:
            return {"ok": False, "undone": 0, "message": "No actions available to undo."}

        undone_count = 0
        details: List[str] = []

        for _ in range(min(n, len(self._records))):
            record = self._records.pop()
            try:
                if record.action == "overwrite" and record.backup_file:
                    backup = Path(record.backup_file)
                    original = Path(record.original_path)
                    if backup.exists():
                        shutil.copy2(backup, original)
                        backup.unlink(missing_ok=True)
                        details.append(f"Restored overwritten file: {original.name}")
                        undone_count += 1

                elif record.action == "move" and record.target_path:
                    target = Path(record.target_path)
                    original = Path(record.original_path)
                    if target.exists():
                        original.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(target), str(original))
                        details.append(f"Moved back: {target.name} -> {original.name}")
                        undone_count += 1

                elif record.action == "create":
                    created = Path(record.original_path)
                    if created.exists():
                        send2trash.send2trash(str(created))
                        details.append(f"Recycled created item: {created.name}")
                        undone_count += 1

            except Exception as e:
                logger.error("undo_execution_failed", record=record.id, error=str(e))
                details.append(f"Failed to undo {record.action}: {str(e)}")

        self._save_index()
        return {
            "ok": undone_count > 0,
            "undone": undone_count,
            "details": details,
        }

    def clean_expired(self, max_age_days: int = 7) -> None:
        """Purge backup files older than max_age_days."""
        cutoff = datetime.now() - timedelta(days=max_age_days)
        surviving_records: List[UndoRecord] = []

        for r in self._records:
            try:
                record_time = datetime.fromisoformat(r.timestamp)
                if record_time < cutoff:
                    if r.backup_file and Path(r.backup_file).exists():
                        Path(r.backup_file).unlink(missing_ok=True)
                else:
                    surviving_records.append(r)
            except Exception:
                surviving_records.append(r)

        if len(surviving_records) != len(self._records):
            self._records = surviving_records
            self._save_index()


# Global singleton instance
undo_manager = UndoManager()
