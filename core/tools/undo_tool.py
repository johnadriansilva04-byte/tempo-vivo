"""Undo tool for Winny (Section 9 & Phase 2).

Allows the user or LLM agent to undo recent file operations:
- Overwrites restored from local backup snapshots
- Moves and renames reversed
- Newly created files or folders recycled via send2trash
"""

from typing import Any, Dict
from pydantic import BaseModel, Field
import structlog

from safety.undo import undo_manager
from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.undo")


class UndoActionInput(BaseModel):
    count: int = Field(
        default=1,
        description="Number of recent mutating operations to revert (default 1).",
    )


class UndoActionTool(BaseTool):
    name = "undo_action"
    description = (
        "Revert recent file mutations performed by Winny (restores overwritten files from snapshot, "
        "moves renamed files back, and recycles newly created files)."
    )
    tier = "T1"
    input_model = UndoActionInput

    async def run(self, count: int = 1) -> Dict[str, Any]:
        try:
            res = undo_manager.undo_last(n=max(1, count))
            return {
                "ok": res["ok"],
                "data": res,
                "error": None if res["ok"] else res.get("message", "Undo failed"),
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to perform undo: {str(e)}"}
