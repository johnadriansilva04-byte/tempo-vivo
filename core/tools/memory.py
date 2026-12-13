"""Memory & Productivity Tools for Winny (Phase 6).

Implements:
- remember: store key-value fact
- forget: remove fact
- recall: search facts
- create_note: save text note
- search_notes: search notes by query
- set_reminder: schedule reminder
- list_reminders: list reminders
- cancel_reminder: cancel reminder
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from memory.manager import memory_manager
from tools.registry import BaseTool


# ------------------ REMEMBER ------------------
class RememberInput(BaseModel):
    key: str = Field(..., description="The key or topic for this memory (e.g., 'favorite_editor', 'user_birthday')")
    value: str = Field(..., description="The fact or preference to remember")
    source: Optional[str] = Field("user", description="Source of information (default: user)")


class RememberTool(BaseTool):
    name = "remember"
    description = (
        "Store a durable user preference or fact into long-term memory. "
        "Use this when the user tells you personal preferences, configurations, or facts to remember."
    )
    tier = "T0"
    input_model = RememberInput

    async def run(self, key: str, value: str, source: Optional[str] = "user") -> Dict[str, Any]:
        res = memory_manager.remember(key=key, value=value, source=source or "user")
        return res


# ------------------ FORGET ------------------
class ForgetInput(BaseModel):
    query: str = Field(..., description="Key or keyword of facts to remove from memory")


class ForgetTool(BaseTool):
    name = "forget"
    description = "Remove a fact or preference from long-term memory."
    tier = "T1"
    input_model = ForgetInput

    async def run(self, query: str) -> Dict[str, Any]:
        return memory_manager.forget(query)


# ------------------ RECALL ------------------
class RecallInput(BaseModel):
    query: str = Field(..., description="Keyword or question to search memory facts for")
    limit: int = Field(5, description="Maximum number of facts to return")


class RecallTool(BaseTool):
    name = "recall"
    description = "Retrieve relevant saved user preferences and facts from long-term memory."
    tier = "T0"
    input_model = RecallInput

    async def run(self, query: str, limit: int = 5) -> Dict[str, Any]:
        results = memory_manager.recall(query, limit=limit)
        return {
            "ok": True,
            "count": len(results),
            "facts": results,
            "error": None,
        }


# ------------------ CREATE NOTE ------------------
class CreateNoteInput(BaseModel):
    title: str = Field(..., description="Title of the note")
    content: str = Field(..., description="Body/content of the note")


class CreateNoteTool(BaseTool):
    name = "create_note"
    description = "Create and save a note for the user."
    tier = "T0"
    input_model = CreateNoteInput

    async def run(self, title: str, content: str) -> Dict[str, Any]:
        return memory_manager.create_note(title=title, content=content)


# ------------------ SEARCH NOTES ------------------
class SearchNotesInput(BaseModel):
    query: str = Field(..., description="Search keyword for note titles and contents")
    limit: int = Field(10, description="Maximum number of notes to return")


class SearchNotesTool(BaseTool):
    name = "search_notes"
    description = "Search through saved user notes."
    tier = "T0"
    input_model = SearchNotesInput

    async def run(self, query: str, limit: int = 10) -> Dict[str, Any]:
        results = memory_manager.search_notes(query, limit=limit)
        return {
            "ok": True,
            "count": len(results),
            "notes": results,
            "error": None,
        }


# ------------------ SET REMINDER ------------------
class SetReminderInput(BaseModel):
    text: str = Field(..., description="Reminder message or reminder task description")
    trigger_at: str = Field(..., description="When to trigger the reminder (e.g. ISO-8601 timestamp, or relative time description)")


class SetReminderTool(BaseTool):
    name = "set_reminder"
    description = "Schedule a reminder or alert for the user."
    tier = "T0"
    input_model = SetReminderInput

    async def run(self, text: str, trigger_at: str) -> Dict[str, Any]:
        return memory_manager.set_reminder(text=text, trigger_at=trigger_at)


# ------------------ LIST REMINDERS ------------------
class ListRemindersInput(BaseModel):
    status: Optional[str] = Field("pending", description="Filter by status: 'pending', 'fired', 'cancelled', or None for all")


class ListRemindersTool(BaseTool):
    name = "list_reminders"
    description = "List scheduled user reminders."
    tier = "T0"
    input_model = ListRemindersInput

    async def run(self, status: Optional[str] = "pending") -> Dict[str, Any]:
        results = memory_manager.list_reminders(status=status)
        return {
            "ok": True,
            "count": len(results),
            "reminders": results,
            "error": None,
        }


# ------------------ CANCEL REMINDER ------------------
class CancelReminderInput(BaseModel):
    reminder_id: int = Field(..., description="ID of the reminder to cancel")


class CancelReminderTool(BaseTool):
    name = "cancel_reminder"
    description = "Cancel a scheduled reminder."
    tier = "T1"
    input_model = CancelReminderInput

    async def run(self, reminder_id: int) -> Dict[str, Any]:
        return memory_manager.cancel_reminder(reminder_id=reminder_id)


# ------------------ SET TIMER ------------------
class SetTimerInput(BaseModel):
    duration_seconds: Optional[int] = Field(None, description="Timer duration in seconds (e.g. 60, 300)")
    minutes: Optional[float] = Field(None, description="Timer duration in minutes (e.g. 5, 2.5)")
    label: Optional[str] = Field("Timer", description="Label or purpose of the timer (e.g. 'Tea', 'Break')")


class SetTimerTool(BaseTool):
    name = "set_timer"
    description = "Start a countdown timer or alarm that alerts the user when the time is up."
    tier = "T0"
    input_model = SetTimerInput

    async def run(
        self,
        duration_seconds: Optional[int] = None,
        minutes: Optional[float] = None,
        label: Optional[str] = "Timer",
    ) -> Dict[str, Any]:
        secs = 0
        if duration_seconds is not None:
            secs += int(duration_seconds)
        if minutes is not None:
            secs += int(minutes * 60)

        if secs <= 0:
            return {"ok": False, "error": "Please provide a positive duration in seconds or minutes."}

        timer_label = (label or "Timer").strip()
        time_expr = f"in {secs} seconds"
        res = memory_manager.set_reminder(text=f"⏰ {timer_label} is up!", trigger_at=time_expr)
        if res.get("ok"):
            res["duration_seconds"] = secs
            res["label"] = timer_label
        return res

