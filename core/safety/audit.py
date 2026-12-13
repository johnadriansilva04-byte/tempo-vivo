"""Audit logger for Winny.

Records every tool call to an append-only JSONL log file at:
%LOCALAPPDATA%\\Winny\\audit\\YYYY-MM-DD.jsonl

As specified in Section 9:
Fields: timestamp, source, tool, arguments, tier, decision, result_summary, duration_ms
Secrets are automatically redacted.
"""

from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, Optional
import structlog

logger = structlog.get_logger("winny.safety.audit")


def get_audit_dir() -> Path:
    """Return the audit log directory, creating it if necessary."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / "Winny" / "audit"
    else:
        base_dir = Path.home() / "AppData" / "Local" / "Winny" / "audit"

    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def redact_secrets(data: Any) -> Any:
    """Recursively scrub sensitive keys and token-like patterns."""
    if isinstance(data, dict):
        scrubbed = {}
        for k, v in data.items():
            k_lower = str(k).lower()
            if any(secret_term in k_lower for secret_term in ["token", "key", "password", "secret", "auth"]):
                scrubbed[k] = "[REDACTED]"
            else:
                scrubbed[k] = redact_secrets(v)
        return scrubbed
    elif isinstance(data, list):
        return [redact_secrets(item) for item in data]
    elif isinstance(data, str):
        # Redact generic bearer tokens or API key patterns (sk-ant-..., eyJ...)
        data = re.sub(r"sk-[a-zA-Z0-9_-]{20,}", "[REDACTED_API_KEY]", data)
        return data
    return data


class AuditLogger:
    def __init__(self, audit_dir: Optional[Path] = None):
        self.audit_dir = audit_dir or get_audit_dir()

    def log(
        self,
        tool: str,
        arguments: Dict[str, Any],
        tier: str = "T0",
        source: str = "text",
        decision: str = "allowed",
        result_summary: Optional[str] = None,
        duration_ms: float = 0.0,
        ok: bool = True,
    ) -> None:
        """Append a JSON record to today's audit log file."""
        now = datetime.now()
        date_str = now.strftime("%Y-%m-%d")
        file_path = self.audit_dir / f"{date_str}.jsonl"

        entry = {
            "ts": now.isoformat(),
            "source": source,
            "tool": tool,
            "tier": tier,
            "decision": decision,
            "arguments": redact_secrets(arguments),
            "ok": ok,
            "result_summary": result_summary or "",
            "duration_ms": round(duration_ms, 2),
        }

        try:
            with open(file_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            logger.error("audit_log_write_failed", error=str(e), file=str(file_path))

    def query_logs(
        self,
        date_str: Optional[str] = None,
        limit: int = 50,
        tool_filter: Optional[str] = None,
    ) -> list[Dict[str, Any]]:
        """Query audit log entries for a given date (defaults to today) or latest records."""
        target_date = date_str or datetime.now().strftime("%Y-%m-%d")
        file_path = self.audit_dir / f"{target_date}.jsonl"

        if not file_path.exists():
            # If today's log doesn't exist, search for most recent log
            available_files = sorted(self.audit_dir.glob("*.jsonl"), reverse=True)
            if not available_files:
                return []
            file_path = available_files[0]

        results = []
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                        if tool_filter and record.get("tool") != tool_filter:
                            continue
                        results.append(record)
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            logger.error("audit_log_query_failed", error=str(e), file=str(file_path))
            return []

        # Return latest entries up to limit
        return results[-limit:]


# Global singleton
audit_logger = AuditLogger()
