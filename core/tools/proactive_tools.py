"""Tools for Phase 8 Proactive Features (File Rules, Morning Briefing)."""

from typing import Any, Dict, Optional
from pydantic import BaseModel, Field
from tools.registry import BaseTool


# ------------------ CREATE FILE RULE ------------------
class CreateFileRuleInput(BaseModel):
    source_dir: str = Field(..., description="Directory to watch (e.g. 'Downloads', 'Desktop', or 'D:\\Inbound')")
    pattern: str = Field(..., description="File pattern to match (e.g. '*.pdf', '*.png', '*.zip', 'invoice*')")
    action: str = Field("move", description="Action to take when file lands: 'move', 'copy', or 'notify'")
    destination_dir: Optional[str] = Field(None, description="Target destination directory (required for 'move' and 'copy')")
    name: Optional[str] = Field(None, description="Optional friendly name for this rule")


class CreateFileRuleTool(BaseTool):
    name = "create_file_rule"
    description = (
        "Create an automated background file rule that watches a folder and automatically moves, copies, or notifies "
        "when matching files land there (e.g., 'when a PDF lands in Downloads, move it to Documents\\PDFs')."
    )
    tier = "T1"  # Tier 1 action confirmed once upon rule creation
    input_model = CreateFileRuleInput

    async def run(
        self,
        source_dir: str,
        pattern: str,
        action: str = "move",
        destination_dir: Optional[str] = None,
        name: Optional[str] = None,
    ) -> Dict[str, Any]:
        from proactive.engine import proactive_engine
        return proactive_engine.file_watchers.add_rule(
            source_dir=source_dir,
            pattern=pattern,
            action=action,
            destination_dir=destination_dir,
            name=name,
        )


# ------------------ LIST FILE RULES ------------------
class ListFileRulesInput(BaseModel):
    enabled_only: bool = Field(False, description="Filter to enabled rules only")


class ListFileRulesTool(BaseTool):
    name = "list_file_rules"
    description = "List all active background file watcher automation rules."
    tier = "T0"
    input_model = ListFileRulesInput

    async def run(self, enabled_only: bool = False) -> Dict[str, Any]:
        from proactive.engine import proactive_engine
        rules = proactive_engine.file_watchers.list_rules(enabled_only=enabled_only)
        return {
            "ok": True,
            "count": len(rules),
            "rules": rules,
            "error": None,
        }


# ------------------ DELETE FILE RULE ------------------
class DeleteFileRuleInput(BaseModel):
    rule_id: int = Field(..., description="ID of the file watcher rule to delete")


class DeleteFileRuleTool(BaseTool):
    name = "delete_file_rule"
    description = "Delete or cancel an automated file watcher rule."
    tier = "T1"
    input_model = DeleteFileRuleInput

    async def run(self, rule_id: int) -> Dict[str, Any]:
        from proactive.engine import proactive_engine
        return proactive_engine.file_watchers.delete_rule(rule_id=rule_id)


# ------------------ GET MORNING BRIEFING ------------------
class GetMorningBriefingInput(BaseModel):
    force: bool = Field(True, description="Force generate briefing even if already delivered today")


class GetMorningBriefingTool(BaseTool):
    name = "get_morning_briefing"
    description = "Generate and deliver the daily morning briefing (weather, scheduled reminders, top notes)."
    tier = "T0"
    input_model = GetMorningBriefingInput

    async def run(self, force: bool = True) -> Dict[str, Any]:
        from proactive.engine import proactive_engine
        briefing = await proactive_engine.briefing.generate_briefing(force=force)
        if briefing:
            return {"ok": True, "briefing": briefing, "error": None}
        return {"ok": False, "error": "Morning briefing is disabled or could not be generated."}
