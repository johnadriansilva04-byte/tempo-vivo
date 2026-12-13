"""Starter tools for Winny: get_time and list_directory.

Following Section 7.3:
- Each tool has a Pydantic input model.
- Tier T0 (read-only, no confirmation needed).
- Standard return format: {"ok": bool, "data": ..., "error": str | None}.
"""

from datetime import datetime
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
import structlog
from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.starter")

# Context tracking for the active directory/drive
_last_active_path: Optional[Path] = None


def get_last_active_path() -> Optional[Path]:
    """Retrieve the most recently accessed directory or drive root."""
    return _last_active_path


def set_last_active_path(path: Path) -> None:
    """Set the most recently accessed directory or drive root."""
    global _last_active_path
    try:
        if path.is_file():
            _last_active_path = path.parent.resolve()
        else:
            _last_active_path = path.resolve()
    except Exception:
        _last_active_path = path


# ============================================================================
# get_time Tool
# ============================================================================


class GetTimeInput(BaseModel):
    timezone: Optional[str] = Field(
        default=None,
        description="Optional timezone name (defaults to the local system timezone)",
    )


class GetTimeTool(BaseTool):
    name = "get_time"
    description = (
        "Get the current local date, time, day of the week, and ISO-8601 timestamp. "
        "Use this whenever the user asks for the current time, date, day, or relative schedule."
    )
    tier = "T0"
    input_model = GetTimeInput

    async def run(self, timezone: Optional[str] = None) -> Dict[str, Any]:
        try:
            now = datetime.now().astimezone()
            tz_name = now.tzname() or "Local"
            return {
                "ok": True,
                "data": {
                    "iso": now.isoformat(),
                    "date": now.strftime("%A, %B %d, %Y"),
                    "time": now.strftime("%I:%M:%S %p"),
                    "timezone": tz_name,
                    "day_of_week": now.strftime("%A"),
                    "year": now.year,
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to get current time: {str(e)}"}


# ============================================================================
# list_directory Tool
# ============================================================================


class ListDirectoryInput(BaseModel):
    path: Optional[str] = Field(
        default=None,
        description=(
            "The directory or drive path to list. Supports Windows drives like 'D:\\', 'd drive', 'C:\\', "
            "common folders like 'downloads', 'desktop', 'documents', user home '~', or absolute paths like 'C:\\...'. "
            "If omitted, defaults to the active folder or Downloads."
        ),
    )
    limit: int = Field(
        default=50,
        description="Maximum number of items to return (default 50).",
    )


def resolve_system_path(raw_path: Optional[str]) -> Path:
    """Resolve user-friendly path shortcuts (drives, downloads, desktop, ~, etc.) to absolute Paths."""
    home = Path.home()
    if not raw_path or not str(raw_path).strip():
        if _last_active_path and _last_active_path.exists():
            return _last_active_path
        return home / "Downloads"

    clean = str(raw_path).strip().strip("'\"")
    clean_lower = clean.lower()

    # Explicit downloads check
    if clean_lower in ("downloads", "download"):
        return home / "Downloads"

    # Contextual relative words: "there", "here", "current", "this folder", "in this folder", "active folder"
    if clean_lower in ("there", "here", "current", "this folder", "this directory", "active folder", "in this folder"):
        if _last_active_path and _last_active_path.exists():
            return _last_active_path
        return home / "Downloads"

    # Contextual relative prefix matches: "there/...", "here/...", "in this folder/..."
    for ref_prefix in ("there/", "there\\", "here/", "here\\", "in this folder/", "in this folder\\"):
        if clean_lower.startswith(ref_prefix):
            sub = clean[len(ref_prefix):].strip()
            base = _last_active_path if (_last_active_path and _last_active_path.exists()) else (home / "Downloads")
            return (base / sub).resolve()

    # Windows drive root patterns (e.g. "d drive", "drive d", "d:", "D:", "d:/", "d:\", "local disk d", "c drive")
    drive_only = re.match(r"^(?:local\s+disk\s+|drive\s+)?([a-zA-Z])(?::|\s*drive)?(?:[\\/])?$", clean, re.IGNORECASE)
    if drive_only:
        letter = drive_only.group(1).upper()
        return Path(f"{letter}:\\")

    # Windows drive with subpath (e.g. "d drive/test", "D drive\new folder", "d:/projects", "d:\test", "c drive/docs")
    drive_sub = re.match(r"^(?:local\s+disk\s+|drive\s+)?([a-zA-Z])(?::|\s*drive)?[\\/](.+)$", clean, re.IGNORECASE)
    if drive_sub:
        letter = drive_sub.group(1).upper()
        sub_path = drive_sub.group(2).strip()
        return Path(f"{letter}:\\") / sub_path

    shortcuts: Dict[str, Path] = {
        "desktop": home / "Desktop",
        "downloads": home / "Downloads",
        "download": home / "Downloads",
        "documents": home / "Documents",
        "doc": home / "Documents",
        "pictures": home / "Pictures",
        "music": home / "Music",
        "videos": home / "Videos",
        "home": home,
        "~": home,
    }

    # Check exact shortcut matches or prefix matches like "desktop/folder" or "downloads\file.zip"
    for prefix, target_dir in shortcuts.items():
        if clean_lower == prefix:
            return target_dir
        if clean_lower.startswith(f"{prefix}/") or clean_lower.startswith(f"{prefix}\\"):
            relative_sub = clean[len(prefix) + 1:]
            return (target_dir / relative_sub).resolve()

    # Handle ~/... or ~\...
    if clean.startswith("~"):
        return Path(os.path.expanduser(clean))

    # Handle %VAR% expansion
    expanded = os.path.expandvars(clean)
    candidate = Path(expanded)

    # If it's already an absolute path (e.g. "C:\Users\..." or "D:\Folder"), resolve directly
    if candidate.is_absolute():
        return candidate.resolve()

    # If relative path and we have an active path, resolve relative to active path!
    if _last_active_path and _last_active_path.exists() and _last_active_path.is_dir():
        return (_last_active_path / clean).resolve()

    return candidate.resolve()


class ListDirectoryTool(BaseTool):
    name = "list_directory"
    description = (
        "List files and folders in a specified directory or drive (e.g. 'D:\\', 'downloads', 'desktop'). "
        "Returns item names, whether each is a folder, file size in bytes, and last modified date."
    )
    tier = "T0"
    input_model = ListDirectoryInput

    async def run(self, path: Optional[str] = None, limit: int = 50) -> Dict[str, Any]:
        try:
            target_path = resolve_system_path(path)

            if not target_path.exists():
                return {
                    "ok": False,
                    "data": None,
                    "error": f"Directory not found: '{target_path}'. Please check that the path exists.",
                }

            if not target_path.is_dir():
                return {
                    "ok": False,
                    "data": None,
                    "error": f"Path '{target_path}' is a file, not a directory.",
                }

            # Update active path context
            set_last_active_path(target_path)

            entries: List[Dict[str, Any]] = []
            try:
                # Scandir is much faster and provides metadata without extra stat calls
                with os.scandir(target_path) as it:
                    sorted_entries = sorted(it, key=lambda e: e.name.lower())
                    for entry in sorted_entries[:limit]:
                        try:
                            stat_res = entry.stat()
                            entries.append(
                                {
                                    "name": entry.name,
                                    "is_dir": entry.is_dir(),
                                    "size_bytes": stat_res.st_size if not entry.is_dir() else 0,
                                    "modified": datetime.fromtimestamp(
                                        stat_res.st_mtime
                                    ).strftime("%Y-%m-%d %H:%M"),
                                }
                            )
                        except (PermissionError, OSError):
                            entries.append(
                                {
                                    "name": entry.name,
                                    "is_dir": entry.is_dir(),
                                    "size_bytes": 0,
                                    "modified": "unknown",
                                }
                            )
            except PermissionError:
                return {
                    "ok": False,
                    "data": None,
                    "error": f"Permission denied reading directory: '{target_path}'",
                }

            return {
                "ok": True,
                "data": {
                    "path": str(target_path),
                    "total_returned": len(entries),
                    "entries": entries,
                },
                "error": None,
            }
        except Exception as e:
            logger.error("list_directory_error", path=path, error=str(e))
            return {
                "ok": False,
                "data": None,
                "error": f"Failed to list directory '{path}': {str(e)}",
            }
