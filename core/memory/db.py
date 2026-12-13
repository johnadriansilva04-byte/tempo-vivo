"""SQLite database initialization for Winny Memory and Productivity (Phase 6).

Tables created under %LOCALAPPDATA%\\Winny\\winny.db:
- facts: key-value user preferences and system memories
- episodes: conversation summaries
- notes: user notes
- reminders: scheduled timers and alerts
"""

import os
from pathlib import Path
import sqlite3
from typing import Optional
import structlog

logger = structlog.get_logger("winny.memory.db")


def get_db_path() -> Path:
    """Return the SQLite database path."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / "Pracinha"
    else:
        base_dir = Path.home() / "AppData" / "Local" / "Pracinha"

    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir / "pracinha.db"


def init_database(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Initialize SQLite tables and return an open connection."""
    target_path = db_path or get_db_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(target_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row

    # Performance & Concurrency: Enable WAL mode and 5s busy timeout
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA synchronous = NORMAL;")

    with conn:
        # 1. Facts Table (User preferences & knowledge)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS facts (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                source TEXT DEFAULT 'user',
                updated_at TEXT NOT NULL
            )
        """)

        # 2. Episodes Table (Conversation summaries)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS episodes (
                id TEXT PRIMARY KEY,
                ts TEXT NOT NULL,
                summary TEXT NOT NULL,
                tags TEXT DEFAULT ''
            )
        """)

        # 3. Notes Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 4. Reminders Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                trigger_at TEXT NOT NULL,
                status TEXT DEFAULT 'pending', -- 'pending', 'fired', 'cancelled'
                created_at TEXT NOT NULL
            )
        """)

        # 5. File Watcher Rules Table (Phase 8 Proactive Automation)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS file_watcher_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT DEFAULT '',
                source_dir TEXT NOT NULL,
                pattern TEXT NOT NULL,
                action TEXT DEFAULT 'move', -- 'move', 'copy', 'notify'
                destination_dir TEXT,
                enabled INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            )
        """)

        # 6. Proactive State Table (e.g. last_briefing_date)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS proactive_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

    logger.info("memory_database_initialized", path=str(target_path))
    return conn
