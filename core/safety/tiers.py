"""Safety tier definitions and path policy checks for Winny.

Tiers:
- T0: Read-only (list, read, search, get_time). Allowed immediately.
- T1: Reversible actions within user profile. Allowed immediately.
- T2: Impactful actions (delete, modify outside profile, shell commands). Requires confirmation.
- T3: Prohibited/Locked system modifications. Denied by default.
"""

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import structlog
from config import WinnyConfig

logger = structlog.get_logger("winny.safety.tiers")

from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional
import structlog
from config import WinnyConfig
from safety.injection import injection_tracker

logger = structlog.get_logger("winny.safety.tiers")

# Deny-list paths (T3 or restricted)
RESTRICTED_PREFIXES = [
    Path(os.environ.get("SystemRoot", "C:\\Windows")).resolve(),
    Path(os.environ.get("ProgramFiles", "C:\\Program Files")).resolve(),
    Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")).resolve(),
]

# Mutating file tools subject to rate limiting
MUTATING_FILE_TOOLS = {
    "write_file",
    "append_file",
    "delete_path",
    "move_path",
    "rename_path",
    "copy_path",
    "organize_downloads",
}


@dataclass
class SafetyDecision:
    allowed: bool
    needs_confirm: bool = False
    tier: str = "T0"
    reason: Optional[str] = None


class SafetyChecker:
    def __init__(self, config: Optional[WinnyConfig] = None):
        self.config = config or WinnyConfig.load()
        self._mutation_timestamps: deque = deque()
        self._max_mutations_per_minute = 30

    def reset_rate_limits(self) -> None:
        """Clear recorded mutation timestamps."""
        self._mutation_timestamps.clear()

    def check(self, tool_name: str, tier: str, arguments: Dict[str, Any]) -> SafetyDecision:
        """Evaluate whether a tool invocation is allowed, needs confirmation, or is blocked."""
        # 1. Check path arguments against safety policy if any path is passed
        for key in ["path", "destination", "file", "target", "source"]:
            val = arguments.get(key)
            if isinstance(val, str):
                path_decision = self.check_path(val)
                if not path_decision.allowed:
                    return path_decision

        # 1b. Check command strings for shell tools against restricted paths and destructive patterns
        cmd = arguments.get("command")
        if isinstance(cmd, str) and tool_name in ("run_powershell", "run_cmd"):
            cmd_lower = cmd.lower()
            for restricted in RESTRICTED_PREFIXES:
                if str(restricted).lower() in cmd_lower:
                    return SafetyDecision(
                        allowed=False,
                        tier="T3",
                        reason=f"Access to protected Windows directory '{restricted}' is restricted.",
                    )
            destructive_patterns = [
                r"\bformat\s+[a-z]:",
                r"\bbcdedit\b",
                r"\bcipher\s+/w",
                r"\brmdir\s+/[sq]\s+[a-z]:\\",
                r"\bdel\s+/[fsq]+\s+[a-z]:\\windows",
            ]
            for pat in destructive_patterns:
                if re.search(pat, cmd_lower):
                    return SafetyDecision(
                        allowed=False,
                        tier="T3",
                        reason="Destructive system-level command is prohibited by safety policy.",
                    )

        # 2. Rate limiting check for file mutations (max 30 per minute)
        now = time.time()
        while self._mutation_timestamps and now - self._mutation_timestamps[0] > 60.0:
            self._mutation_timestamps.popleft()

        if tool_name in MUTATING_FILE_TOOLS:
            if len(self._mutation_timestamps) >= self._max_mutations_per_minute:
                return SafetyDecision(
                    allowed=False,
                    needs_confirm=False,
                    tier="T2",
                    reason=f"Rate limit exceeded: maximum {self._max_mutations_per_minute} file mutations per minute.",
                )
            self._mutation_timestamps.append(now)

        # 3. Batch file count check (>50 files requires confirmation)
        file_count = arguments.get("count") or arguments.get("file_count")
        if isinstance(file_count, int) and file_count > 50:
            return SafetyDecision(
                allowed=True,
                needs_confirm=True,
                tier="T2",
                reason=f"Batch operation will affect {file_count} files (>50 safety limit).",
            )

        # 4. Prompt injection defense: force confirmation if untrusted content was read
        untrusted_read = injection_tracker.has_read_untrusted_content()

        if tier == "T0":
            return SafetyDecision(allowed=True, needs_confirm=False, tier="T0")

        if tier == "T1":
            return SafetyDecision(allowed=True, needs_confirm=False, tier="T1")

        if tier == "T2":
            if self.config.safety.confirm_t2 or untrusted_read:
                reason = f"Action '{tool_name}' requires user confirmation."
                if untrusted_read:
                    reason += " (Forced due to external untrusted data read in this turn)."
                return SafetyDecision(
                    allowed=True,
                    needs_confirm=True,
                    tier="T2",
                    reason=reason,
                )
            return SafetyDecision(allowed=True, needs_confirm=False, tier="T2")

        if tier == "T3":
            if not self.config.safety.expert_mode:
                return SafetyDecision(
                    allowed=False,
                    needs_confirm=False,
                    tier="T3",
                    reason=f"Action '{tool_name}' is locked (T3) and requires Expert Mode.",
                )
            return SafetyDecision(
                allowed=True,
                needs_confirm=True,
                tier="T3",
                reason=f"Locked action '{tool_name}' requires explicit confirmation phrase.",
            )

        return SafetyDecision(allowed=True, needs_confirm=False, tier=tier)

    def check_path(self, raw_path: str) -> SafetyDecision:
        """Enforce path deny-list and profile boundaries."""
        try:
            resolved = Path(os.path.expandvars(os.path.expanduser(raw_path))).resolve()
        except Exception:
            return SafetyDecision(allowed=True, tier="T0")

        # Check against restricted system directories for write operations
        for restricted in RESTRICTED_PREFIXES:
            try:
                if resolved.is_relative_to(restricted):
                    return SafetyDecision(
                        allowed=False,
                        tier="T3",
                        reason=f"Access to protected Windows directory '{restricted}' is restricted.",
                    )
            except AttributeError:
                # Python < 3.9 compatibility (though we run 3.12)
                if str(resolved).lower().startswith(str(restricted).lower()):
                    return SafetyDecision(
                        allowed=False,
                        tier="T3",
                        reason=f"Access to protected Windows directory '{restricted}' is restricted.",
                    )

        return SafetyDecision(allowed=True, tier="T0")


def get_tool_tier(tool_name: str) -> str:
    """Retrieve the safety tier (T0, T1, T2, T3) for a given tool name."""
    from tools import create_default_registry
    registry = create_default_registry()
    tool = registry.get(tool_name)
    if tool and hasattr(tool, "tier"):
        return tool.tier
    return "T1"


def requires_confirmation(tool_name: str, config: Optional[WinnyConfig] = None) -> bool:
    """Check if invoking this tool requires user confirmation under current config."""
    tier = get_tool_tier(tool_name)
    cfg = config or WinnyConfig.load()
    if tier == "T2" and cfg.safety.confirm_t2:
        return True
    if tier == "T3":
        return True
    return False

