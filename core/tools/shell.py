"""Windows Shell Execution Tools for Winny (Section 7.3 & Phase 2).

Tools:
- run_powershell: Execute a PowerShell command with timeout and output capture.
- run_cmd: Execute a Command Prompt (cmd.exe) command.
"""

import asyncio
import os
import subprocess
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field
import structlog

from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.shell")

MAX_OUTPUT_BYTES = 8192  # 8 KB truncation


def truncate_output(text: str, max_chars: int = 4000) -> str:
    """Truncate shell output to avoid context overflow."""
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return text[:half] + f"\n... [truncated {len(text) - max_chars} characters] ...\n" + text[-half:]


# ============================================================================
# 1. run_powershell
# ============================================================================


class RunPowerShellInput(BaseModel):
    command: str = Field(
        description="PowerShell command or script block to execute (e.g. 'Get-Process | Select-Object -First 5', 'ipconfig /all')."
    )
    timeout_seconds: float = Field(
        default=25.0,
        description="Maximum seconds before the command is terminated (default 25s, max 60s).",
    )


class RunPowerShellTool(BaseTool):
    name = "run_powershell"
    description = (
        "Execute a PowerShell command on Windows and return stdout, stderr, and exit code. "
        "Useful for system inspection, network info, process management, and script execution."
    )
    tier = "T2"  # By default shell execution is Tier 2 for safety
    input_model = RunPowerShellInput

    async def run(self, command: str, timeout_seconds: float = 25.0) -> Dict[str, Any]:
        timeout = min(max(1.0, timeout_seconds), 60.0)
        try:
            cmd = [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                command,
            ]

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    process.communicate(),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                try:
                    process.kill()
                except Exception:
                    pass
                return {
                    "ok": False,
                    "data": None,
                    "error": f"PowerShell command timed out after {timeout} seconds.",
                }

            stdout_str = stdout_bytes.decode("utf-8", errors="replace").strip()
            stderr_str = stderr_bytes.decode("utf-8", errors="replace").strip()
            exit_code = process.returncode

            return {
                "ok": exit_code == 0,
                "data": {
                    "stdout": truncate_output(stdout_str),
                    "stderr": truncate_output(stderr_str) if stderr_str else None,
                    "exit_code": exit_code,
                },
                "error": stderr_str if exit_code != 0 and not stdout_str else None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"PowerShell execution failed: {str(e)}"}


# ============================================================================
# 2. run_cmd
# ============================================================================


class RunCmdInput(BaseModel):
    command: str = Field(description="Command Prompt (cmd.exe) command line to execute.")
    timeout_seconds: float = Field(default=25.0, description="Max execution time in seconds.")


class RunCmdTool(BaseTool):
    name = "run_cmd"
    description = "Execute a Windows Command Prompt (cmd.exe) command and return stdout/stderr."
    tier = "T2"
    input_model = RunCmdInput

    async def run(self, command: str, timeout_seconds: float = 25.0) -> Dict[str, Any]:
        timeout = min(max(1.0, timeout_seconds), 60.0)
        try:
            cmd = ["cmd.exe", "/c", command]

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    process.communicate(),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                try:
                    process.kill()
                except Exception:
                    pass
                return {
                    "ok": False,
                    "data": None,
                    "error": f"Command timed out after {timeout} seconds.",
                }

            stdout_str = stdout_bytes.decode("utf-8", errors="replace").strip()
            stderr_str = stderr_bytes.decode("utf-8", errors="replace").strip()
            exit_code = process.returncode

            return {
                "ok": exit_code == 0,
                "data": {
                    "stdout": truncate_output(stdout_str),
                    "stderr": truncate_output(stderr_str) if stderr_str else None,
                    "exit_code": exit_code,
                },
                "error": stderr_str if exit_code != 0 and not stdout_str else None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"CMD execution failed: {str(e)}"}
