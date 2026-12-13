"""Windows System Control Tools for Winny (Section 7.5 & Phase 2).

Tools:
- system_stats: CPU, Memory, Disk, Battery, and Uptime metrics
- get_volume: Read current master audio volume percentage and mute state
- set_volume: Set master audio volume percentage (0 - 100)
- mute_volume: Set or toggle mute state
- lock_pc: Instantly lock the Windows desktop workstation
- open_settings_page: Open Windows 10/11 Settings pages directly (e.g. bluetooth, display, sound)
- notify: Dispatch Windows desktop notification / toast
- save_screenshot: Save a PNG screenshot to Pictures\\Screenshots
"""

import ctypes
from datetime import datetime
import os
from pathlib import Path
import subprocess
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field
import psutil
import structlog

from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.system")


# ============================================================================
# 1. system_stats
# ============================================================================


class SystemStatsInput(BaseModel):
    pass


class SystemStatsTool(BaseTool):
    name = "system_stats"
    description = (
        "Get live system resource utilization: CPU load percentage, core count, "
        "RAM usage, primary drive disk space, battery status, and system uptime."
    )
    tier = "T0"
    input_model = SystemStatsInput

    async def run(self) -> Dict[str, Any]:
        try:
            # CPU
            cpu_pct = psutil.cpu_percent(interval=0.1)
            cpu_count_logical = psutil.cpu_count(logical=True)
            cpu_count_physical = psutil.cpu_count(logical=False)

            # RAM
            vm = psutil.virtual_memory()
            ram_total_gb = round(vm.total / (1024**3), 1)
            ram_used_gb = round(vm.used / (1024**3), 1)
            ram_free_gb = round(vm.available / (1024**3), 1)

            # Disk
            disk = psutil.disk_usage("C:\\")
            disk_total_gb = round(disk.total / (1024**3), 1)
            disk_free_gb = round(disk.free / (1024**3), 1)

            # Battery
            battery_info = None
            try:
                bat = psutil.sensors_battery()
                if bat:
                    battery_info = {
                        "percent": bat.percent,
                        "power_plugged": bat.power_plugged,
                        "time_left_minutes": round(bat.secsleft / 60) if bat.secsleft > 0 else "Charging/Unknown",
                    }
            except Exception:
                pass

            # Boot / Uptime
            boot_timestamp = psutil.boot_time()
            uptime_seconds = int(datetime.now().timestamp() - boot_timestamp)
            hours = uptime_seconds // 3600
            minutes = (uptime_seconds % 3600) // 60

            return {
                "ok": True,
                "data": {
                    "cpu": {
                        "usage_percent": cpu_pct,
                        "logical_cores": cpu_count_logical,
                        "physical_cores": cpu_count_physical,
                    },
                    "memory": {
                        "percent": vm.percent,
                        "total_gb": ram_total_gb,
                        "used_gb": ram_used_gb,
                        "free_gb": ram_free_gb,
                    },
                    "disk_c": {
                        "percent": disk.percent,
                        "total_gb": disk_total_gb,
                        "free_gb": disk_free_gb,
                    },
                    "battery": battery_info,
                    "uptime": f"{hours}h {minutes}m",
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to gather system stats: {str(e)}"}


# ============================================================================
# 2. Audio Control: get_volume, set_volume, mute_volume (via pycaw)
# ============================================================================


def _get_speakers_endpoint():
    from pycaw.pycaw import AudioUtilities
    speakers = AudioUtilities.GetSpeakers()
    return speakers


class GetVolumeInput(BaseModel):
    pass


class GetVolumeTool(BaseTool):
    name = "get_volume"
    description = "Get current master audio volume percentage and whether sound is muted."
    tier = "T0"
    input_model = GetVolumeInput

    async def run(self) -> Dict[str, Any]:
        try:
            speakers = _get_speakers_endpoint()
            scalar = speakers.EndpointVolume.GetMasterVolumeLevelScalar()
            muted = bool(speakers.EndpointVolume.GetMute())
            vol_pct = round(scalar * 100)
            return {
                "ok": True,
                "data": {
                    "volume_percent": vol_pct,
                    "is_muted": muted,
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to get audio volume: {str(e)}"}


class SetVolumeInput(BaseModel):
    level: int = Field(description="Volume level percentage between 0 and 100.")


class SetVolumeTool(BaseTool):
    name = "set_volume"
    description = "Set master audio volume level (0 to 100). Automatically unmutes if level > 0."
    tier = "T1"
    input_model = SetVolumeInput

    async def run(self, level: int) -> Dict[str, Any]:
        try:
            clamped = max(0, min(100, level))
            scalar = clamped / 100.0

            speakers = _get_speakers_endpoint()
            speakers.EndpointVolume.SetMasterVolumeLevelScalar(scalar, None)
            if clamped > 0 and speakers.EndpointVolume.GetMute():
                speakers.EndpointVolume.SetMute(0, None)

            return {
                "ok": True,
                "data": {
                    "new_volume_percent": clamped,
                    "is_muted": False if clamped > 0 else bool(speakers.EndpointVolume.GetMute()),
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to set volume to {level}%: {str(e)}"}


class AdjustVolumeInput(BaseModel):
    delta: int = Field(description="Relative volume change in percentage points, e.g. +10 or -15.")


class AdjustVolumeTool(BaseTool):
    name = "adjust_volume"
    description = (
        "Change master volume by a relative amount (e.g. +10 for louder, -10 for quieter). "
        "Use this for 'aumenta o volume' / 'diminui o volume'."
    )
    tier = "T1"
    input_model = AdjustVolumeInput

    async def run(self, delta: int) -> Dict[str, Any]:
        try:
            speakers = _get_speakers_endpoint()
            current = round(speakers.EndpointVolume.GetMasterVolumeLevelScalar() * 100)
            target = max(0, min(100, current + delta))
            speakers.EndpointVolume.SetMasterVolumeLevelScalar(target / 100.0, None)
            if target > 0 and speakers.EndpointVolume.GetMute():
                speakers.EndpointVolume.SetMute(0, None)
            return {
                "ok": True,
                "data": {"previous_percent": current, "new_volume_percent": target},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to adjust volume: {str(e)}"}


class MuteVolumeInput(BaseModel):
    mute: Optional[bool] = Field(
        default=None,
        description="True to mute, False to unmute. If omitted, toggles current mute state.",
    )


class MuteVolumeTool(BaseTool):
    name = "mute_volume"
    description = "Mute, unmute, or toggle system master audio."
    tier = "T1"
    input_model = MuteVolumeInput

    async def run(self, mute: Optional[bool] = None) -> Dict[str, Any]:
        try:
            speakers = _get_speakers_endpoint()
            current_mute = bool(speakers.EndpointVolume.GetMute())

            target_mute = not current_mute if mute is None else mute
            speakers.EndpointVolume.SetMute(int(target_mute), None)

            return {
                "ok": True,
                "data": {
                    "is_muted": target_mute,
                    "message": "Audio muted" if target_mute else "Audio unmuted",
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to modify audio mute state: {str(e)}"}


# ============================================================================
# 3. lock_pc
# ============================================================================


class LockPcInput(BaseModel):
    pass


class LockPcTool(BaseTool):
    name = "lock_pc"
    description = "Instantly lock the Windows desktop workstation (requires Windows login to resume)."
    tier = "T2"
    input_model = LockPcInput

    async def run(self) -> Dict[str, Any]:
        try:
            res = ctypes.windll.user32.LockWorkStation()
            return {
                "ok": bool(res),
                "data": {"locked": bool(res)},
                "error": None if res else "LockWorkStation call returned failure.",
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to lock workstation: {str(e)}"}


# ============================================================================
# 4. open_settings_page
# ============================================================================


class OpenSettingsPageInput(BaseModel):
    page: str = Field(
        description=(
            "Windows Settings page name or URI slug (e.g. 'bluetooth', 'display', 'sound', "
            "'network', 'wifi', 'windowsupdate', 'apps', 'powersleep', 'storage', 'notifications', 'dateandtime')."
        )
    )


class OpenSettingsPageTool(BaseTool):
    name = "open_settings_page"
    description = (
        "Open a specific Windows 10/11 Settings page directly using ms-settings URIs. "
        "Supports bluetooth, display, sound, wifi, network, windowsupdate, apps, powersleep, storage, etc."
    )
    tier = "T1"
    input_model = OpenSettingsPageInput

    SETTINGS_MAP = {
        "bluetooth": "ms-settings:bluetooth",
        "display": "ms-settings:display",
        "sound": "ms-settings:sound",
        "audio": "ms-settings:sound",
        "wifi": "ms-settings:network-wifi",
        "network": "ms-settings:network",
        "internet": "ms-settings:network",
        "windowsupdate": "ms-settings:windowsupdate",
        "update": "ms-settings:windowsupdate",
        "updates": "ms-settings:windowsupdate",
        "apps": "ms-settings:appsfeatures",
        "powersleep": "ms-settings:powersleep",
        "battery": "ms-settings:powersleep",
        "power": "ms-settings:powersleep",
        "storage": "ms-settings:storagesense",
        "notifications": "ms-settings:notifications",
        "dateandtime": "ms-settings:dateandtime",
        "time": "ms-settings:dateandtime",
        "personalization": "ms-settings:personalization",
        "background": "ms-settings:personalization-background",
        "colors": "ms-settings:personalization-colors",
    }

    async def run(self, page: str) -> Dict[str, Any]:
        try:
            cleaned = page.strip().lower()
            uri = self.SETTINGS_MAP.get(cleaned, f"ms-settings:{cleaned}" if not cleaned.startswith("ms-settings:") else cleaned)

            os.startfile(uri)

            return {
                "ok": True,
                "data": {"page": page, "uri": uri, "status": "opened"},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to open settings page '{page}': {str(e)}"}


# ============================================================================
# 5. notify (Windows desktop toast notification)
# ============================================================================


class NotifyInput(BaseModel):
    title: str = Field(default="Winny", description="Notification title.")
    message: str = Field(description="Body text of the notification.")


class NotifyTool(BaseTool):
    name = "notify"
    description = "Send a native Windows desktop toast or balloon notification to the user."
    tier = "T1"
    input_model = NotifyInput

    async def run(self, title: str = "Winny", message: str = "") -> Dict[str, Any]:
        try:
            # Safe PowerShell script that uses Windows Forms notify balloon
            safe_title = title.replace("'", "''")
            safe_msg = message.replace("'", "''")
            ps_script = (
                f"[void][System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms'); "
                f"$n = New-Object System.Windows.Forms.NotifyIcon; "
                f"$n.Icon = [System.Drawing.SystemIcons]::Information; "
                f"$n.BalloonTipTitle = '{safe_title}'; "
                f"$n.BalloonTipText = '{safe_msg}'; "
                f"$n.Visible = $true; "
                f"$n.ShowBalloonTip(3500); "
                f"Start-Sleep -Milliseconds 600; "
                f"$n.Dispose()"
            )

            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script])

            return {
                "ok": True,
                "data": {"title": title, "message": message, "dispatched": True},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to send notification: {str(e)}"}


# ============================================================================
# 6. autostart (Windows Run registry key: HKCU\Software\Microsoft\Windows\CurrentVersion\Run)
# ============================================================================
import sys
import winreg

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "Pracinha"
LEGACY_APP_NAMES = ("Winny",)


def _autostart_command(custom_path: Optional[str] = None) -> str:
    """Build the login command: explicit path, Electron-provided exe, or python."""
    if custom_path:
        return f'"{custom_path}"'
    app_exe = os.environ.get("PRACINHA_APP_EXE")
    if app_exe:
        return app_exe
    return f'"{os.path.abspath(sys.argv[0])}"'


class GetAutostartInput(BaseModel):
    pass


class GetAutostartTool(BaseTool):
    name = "get_autostart"
    description = "Check if Winny is configured to automatically launch at Windows login (HKCU Run key)."
    tier = "T0"
    input_model = GetAutostartInput

    async def run(self) -> Dict[str, Any]:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
                for name in (APP_NAME, *LEGACY_APP_NAMES):
                    try:
                        val, _ = winreg.QueryValueEx(key, name)
                        return {
                            "ok": True,
                            "data": {"enabled": True, "command": val, "registry_name": name},
                            "error": None,
                        }
                    except FileNotFoundError:
                        continue
                return {
                    "ok": True,
                    "data": {"enabled": False, "command": None},
                    "error": None,
                }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to read autostart registry: {str(e)}"}


class SetAutostartInput(BaseModel):
    enabled: bool = Field(description="True to enable autostart on Windows login; False to disable.")
    custom_path: Optional[str] = Field(default=None, description="Optional custom executable path to set in registry.")


class SetAutostartTool(BaseTool):
    name = "set_autostart"
    description = "Enable or disable Winny launching automatically at Windows login via HKCU Run registry."
    tier = "T1"
    input_model = SetAutostartInput

    async def run(self, enabled: bool, custom_path: Optional[str] = None) -> Dict[str, Any]:
        try:
            if enabled:
                cmd_str = _autostart_command(custom_path)
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd_str)
                return {
                    "ok": True,
                    "data": {"enabled": True, "command": cmd_str},
                    "error": None,
                }
            else:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
                    for name in (APP_NAME, *LEGACY_APP_NAMES):
                        try:
                            winreg.DeleteValue(key, name)
                        except FileNotFoundError:
                            pass
                return {
                    "ok": True,
                    "data": {"enabled": False, "command": None},
                    "error": None,
                }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to set autostart: {str(e)}"}



# ============================================================================
# 9. save_screenshot
# ============================================================================


class SaveScreenshotInput(BaseModel):
    folder: Optional[str] = Field(
        default=None,
        description="Destination folder. Defaults to Pictures\\Screenshots.",
    )
    name: Optional[str] = Field(
        default=None,
        description="Optional file name without extension.",
    )


class SaveScreenshotTool(BaseTool):
    name = "save_screenshot"
    description = (
        "Take a screenshot of the whole desktop and save it as a PNG file. "
        "Use this when the user asks to 'tirar um print' or save a screenshot."
    )
    tier = "T1"
    input_model = SaveScreenshotInput

    async def run(self, folder: Optional[str] = None, name: Optional[str] = None) -> Dict[str, Any]:
        try:
            from PIL import ImageGrab

            if folder:
                dest = Path(os.path.expandvars(os.path.expanduser(folder)))
            else:
                dest = Path.home() / "Pictures" / "Screenshots"
            dest.mkdir(parents=True, exist_ok=True)

            file_name = name or f"pracinha_{datetime.now():%Y%m%d_%H%M%S}"
            path = dest / f"{file_name}.png"

            img = ImageGrab.grab(all_screens=True)
            img.save(str(path), "PNG")
            return {
                "ok": True,
                "data": {"path": str(path), "width": img.width, "height": img.height},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to save screenshot: {str(e)}"}
