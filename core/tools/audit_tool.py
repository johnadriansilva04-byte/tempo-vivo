"""Tool to view Winny's append-only audit log."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from safety.audit import audit_logger
from tools.registry import BaseTool


class ViewAuditLogInput(BaseModel):
    date: Optional[str] = Field(None, description="Optional date string in YYYY-MM-DD format (defaults to today)")
    limit: int = Field(20, description="Maximum number of log entries to retrieve (default: 20)")
    tool_filter: Optional[str] = Field(None, description="Optional tool name to filter by")


class ViewAuditLogTool(BaseTool):
    name = "view_audit_log"
    description = "View recent entries from Winny's append-only audit log (tools executed, safety decisions, arguments, and outcomes)."
    tier = "T0"
    input_model = ViewAuditLogInput

    async def run(
        self,
        date: Optional[str] = None,
        limit: int = 20,
        tool_filter: Optional[str] = None,
    ) -> Dict[str, Any]:
        records = audit_logger.query_logs(date_str=date, limit=limit, tool_filter=tool_filter)
        return {
            "ok": True,
            "count": len(records),
            "records": records,
            "error": None,
        }
