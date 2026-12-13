"""Winny Proactive Engine (Phase 8).

Implements:
- Natural-language timers, alarms, and reminders via dateparser
- Background proactive scheduler loop
- Morning briefing on first login of the day
- File watcher automation rules via watchdog
- Mascot idle behaviors
"""

from .scheduler import ReminderScheduler, parse_natural_time
from .briefing import MorningBriefingService
from .watchdog_rules import FileWatcherManager
from .engine import ProactiveEngine, proactive_engine

__all__ = [
    "ReminderScheduler",
    "parse_natural_time",
    "MorningBriefingService",
    "FileWatcherManager",
    "ProactiveEngine",
    "proactive_engine",
]
