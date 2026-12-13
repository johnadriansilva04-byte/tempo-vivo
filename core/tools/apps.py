"""Windows Application Control Tools for Winny (Section 7.4 & Phase 2).

Tools:
- list_running_apps: List active user applications and visible windows with PID, title, memory.
- open_app: Launch applications by name, path, or registered Windows app.
- close_app: Close application gracefully (or force-kill) with rapidfuzz fuzzy matching.
- focus_app: Bring application window to the foreground with fuzzy matching.
"""

import ctypes
from ctypes import wintypes
import os
import subprocess
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
import psutil
from rapidfuzz import process, fuzz
import structlog

from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.apps")

user32 = ctypes.windll.user32

# ============================================================================
# Win32 Helpers for Windows Enumeration & Focusing
# ============================================================================

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

SW_RESTORE = 9
SW_SHOW = 5


def get_visible_windows() -> List[Dict[str, Any]]:
    """Enumerate all top-level visible windows with non-empty titles."""
    windows: List[Dict[str, Any]] = []

    def enum_windows_callback(hwnd: wintypes.HWND, lparam: wintypes.LPARAM) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True

        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value.strip()

        # Skip shell / system utility windows
        if not title or title in ("Program Manager", "Settings", "Windows Input Experience"):
            return True

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

        proc_name = ""
        try:
            proc = psutil.Process(pid.value)
            proc_name = proc.name()
        except Exception:
            pass

        windows.append({
            "hwnd": hwnd,
            "pid": pid.value,
            "title": title,
            "process_name": proc_name,
        })
        return True

    cb = WNDENUMPROC(enum_windows_callback)
    user32.EnumWindows(cb, 0)
    return windows


def bring_window_to_front(hwnd: int) -> bool:
    """Safely bring window to the front, bypassing Windows focus-stealing locks."""
    try:
        # Restore if minimized
        user32.ShowWindow(hwnd, SW_RESTORE)

        # Win32 trick: simulate Alt key press to grant SetForegroundWindow permission
        VK_MENU = 0x12
        KEYEVENTF_KEYUP = 0x0002
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        return True
    except Exception as e:
        logger.error("bring_window_to_front_failed", hwnd=hwnd, error=str(e))
        return False


# ============================================================================
# 1. list_running_apps
# ============================================================================


class ListRunningAppsInput(BaseModel):
    visible_windows_only: bool = Field(
        default=True,
        description="If True, only lists apps with open desktop windows. If False, lists all background processes.",
    )
    max_results: int = Field(default=30, description="Maximum number of apps to return.")


class ListRunningAppsTool(BaseTool):
    name = "list_running_apps"
    description = (
        "List running Windows applications, including process ID (PID), executable name, "
        "window title, and memory usage. By default lists applications with visible windows."
    )
    tier = "T0"
    input_model = ListRunningAppsInput

    async def run(self, visible_windows_only: bool = True, max_results: int = 30) -> Dict[str, Any]:
        try:
            if visible_windows_only:
                windows = get_visible_windows()
                apps: List[Dict[str, Any]] = []
                seen_pids = set()

                for win in windows:
                    pid = win["pid"]
                    if pid in seen_pids:
                        continue
                    seen_pids.add(pid)

                    mem_mb = 0.0
                    try:
                        p = psutil.Process(pid)
                        mem_mb = round(p.memory_info().rss / (1024 * 1024), 1)
                    except Exception:
                        pass

                    apps.append({
                        "pid": pid,
                        "name": win["process_name"] or "Unknown",
                        "window_title": win["title"],
                        "memory_mb": mem_mb,
                    })

                    if len(apps) >= max_results:
                        break

                return {
                    "ok": True,
                    "data": {
                        "total_apps": len(apps),
                        "apps": apps,
                    },
                    "error": None,
                }
            else:
                # All processes
                procs = []
                for p in psutil.process_iter(["pid", "name", "memory_info"]):
                    try:
                        info = p.info
                        mem_mb = round(info["memory_info"].rss / (1024 * 1024), 1) if info["memory_info"] else 0.0
                        procs.append({
                            "pid": info["pid"],
                            "name": info["name"],
                            "memory_mb": mem_mb,
                        })
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        continue

                    if len(procs) >= max_results:
                        break

                return {
                    "ok": True,
                    "data": {"total_apps": len(procs), "apps": procs},
                    "error": None,
                }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to list running apps: {str(e)}"}


# ============================================================================
# 2. open_app
# ============================================================================


class OpenAppInput(BaseModel):
    app_name_or_path: str = Field(
        description="Application name (e.g. 'notepad', 'calc', 'chrome', 'spotify', 'code') or full executable path."
    )
    arguments: Optional[str] = Field(default=None, description="Optional command-line arguments to pass to the app.")


class OpenAppTool(BaseTool):
    name = "open_app"
    description = (
        "Launch a Windows application by name, common alias, or executable path. "
        "Supports standard tools like notepad, calc, explorer, code, chrome, edge, spotify, terminal."
    )
    tier = "T1"
    input_model = OpenAppInput

    # Common Windows app aliases
    ALIASES = {
        "calculator": "calc",
        "calc": "calc",
        "notepad": "notepad",
        "notes": "notepad",
        "explorer": "explorer",
        "files": "explorer",
        "chrome": "chrome",
        "google chrome": "chrome",
        "edge": "msedge",
        "microsoft edge": "msedge",
        "vscode": "code",
        "code": "code",
        "terminal": "wt",
        "windows terminal": "wt",
        "powershell": "powershell",
        "cmd": "cmd",
        "task manager": "taskmgr",
        "paint": "mspaint",
        "spotify": "spotify",
    }

    BROWSER_LOCATIONS = {
        "chrome": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ],
        "msedge": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "brave": [
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        ],
        "firefox": [
            r"C:\Program Files\Mozilla Firefox\firefox.exe",
            r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
        ],
    }

    async def run(self, app_name_or_path: str, arguments: Optional[str] = None) -> Dict[str, Any]:
        try:
            target = app_name_or_path.strip()
            target_lower = target.lower()

            # 1. Check if the app requested is actually a website or URL
            WEB_DOMAINS = ("youtube", "google", "github", "reddit", "twitter", "x", "spotify", "netflix")
            is_url = (
                target_lower.startswith(("http://", "https://", "www."))
                or (target_lower in WEB_DOMAINS and not arguments)
                or (target_lower.endswith((".com", ".org", ".net", ".io", ".dev", ".tv", ".app")))
            )

            if is_url:
                import webbrowser
                url = target
                if target_lower in WEB_DOMAINS:
                    url = f"https://www.{target_lower}.com"
                elif not url.startswith(("http://", "https://")):
                    url = f"https://{url}"

                try:
                    os.startfile(url)
                    opened = True
                except Exception:
                    opened = webbrowser.open(url)

                return {
                    "ok": opened,
                    "data": {"app": app_name_or_path, "url": url, "status": "opened_in_browser"},
                    "error": None if opened else "Failed to open URL in browser",
                }

            # 2. Check if a browser executable was targeted
            resolved_cmd = self.ALIASES.get(target_lower, target)
            browser_key = None
            if resolved_cmd.lower() in ("chrome", "google chrome"):
                browser_key = "chrome"
            elif resolved_cmd.lower() in ("msedge", "edge", "microsoft edge"):
                browser_key = "msedge"
            elif resolved_cmd.lower() in ("brave",):
                browser_key = "brave"
            elif resolved_cmd.lower() in ("firefox",):
                browser_key = "firefox"

            # If it's a browser, check if we have a known binary on disk
            if browser_key and browser_key in self.BROWSER_LOCATIONS:
                for exe_path in self.BROWSER_LOCATIONS[browser_key]:
                    if os.path.exists(exe_path):
                        resolved_cmd = f'"{exe_path}"'
                        break
                else:
                    # If browser exe not found in standard paths, fallback to default browser / os.startfile
                    if arguments and (arguments.startswith("http://") or arguments.startswith("https://") or "youtube" in arguments or "google" in arguments):
                        import webbrowser
                        url = arguments.strip()
                        try:
                            os.startfile(url)
                        except Exception:
                            webbrowser.open(url)
                        return {
                            "ok": True,
                            "data": {"app": app_name_or_path, "arguments": arguments, "status": "opened_in_default_browser"},
                            "error": None,
                        }

            # 3. Attempt launch via subprocess.Popen or os.startfile
            if arguments:
                cmd_line = f"{resolved_cmd} {arguments}"
                proc = subprocess.Popen(cmd_line, shell=True)
            else:
                try:
                    os.startfile(resolved_cmd.strip('"'))
                    proc = None
                except Exception:
                    proc = subprocess.Popen(resolved_cmd, shell=True)

            return {
                "ok": True,
                "data": {
                    "app": app_name_or_path,
                    "command": resolved_cmd,
                    "status": "launched",
                    "pid": proc.pid if proc else None,
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to open '{app_name_or_path}': {str(e)}"}


# ============================================================================
# 3. close_app
# ============================================================================


class CloseAppInput(BaseModel):
    query: str = Field(description="Name or title of the app to close (e.g. 'notepad', 'Spotify', 'Chrome').")
    force: bool = Field(default=False, description="Whether to forcefully terminate instead of graceful close.")


class CloseAppTool(BaseTool):
    name = "close_app"
    description = (
        "Close a running application. Uses fuzzy matching to find the best process or window "
        "matching the query. Gracefully asks the app to close, or force kills if force=True."
    )
    tier = "T2"
    input_model = CloseAppInput

    async def run(self, query: str, force: bool = False) -> Dict[str, Any]:
        try:
            # Gather candidates from running processes
            candidates = []
            for p in psutil.process_iter(["pid", "name"]):
                try:
                    candidates.append((p.info["name"], p.info["pid"]))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            if not candidates:
                return {"ok": False, "data": None, "error": "No running processes found."}

            names = [c[0] for c in candidates]
            # Rapidfuzz match
            match = process.extractOne(query, names, scorer=fuzz.WRatio)
            if not match or match[1] < 60:
                # Also check visible window titles
                windows = get_visible_windows()
                win_titles = [w["title"] for w in windows]
                win_match = process.extractOne(query, win_titles, scorer=fuzz.WRatio) if win_titles else None
                if win_match and win_match[1] >= 60:
                    matched_win = windows[win_titles.index(win_match[0])]
                    matched_pid = matched_win["pid"]
                    matched_name = matched_win["process_name"] or win_match[0]
                else:
                    return {
                        "ok": False,
                        "data": None,
                        "error": f"Could not find any running app closely matching '{query}'.",
                    }
            else:
                matched_name = match[0]
                matched_pid = candidates[match[2]][1]

            target_proc = psutil.Process(matched_pid)
            if force:
                target_proc.kill()
                status = "force_killed"
            else:
                target_proc.terminate()
                status = "terminated_gracefully"

            return {
                "ok": True,
                "data": {
                    "app_name": matched_name,
                    "pid": matched_pid,
                    "status": status,
                    "match_score": match[1] if match else None,
                },
                "error": None,
            }
        except psutil.NoSuchProcess:
            return {"ok": True, "data": {"message": "Process already exited."}, "error": None}
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to close app '{query}': {str(e)}"}


# ============================================================================
# 4. focus_app
# ============================================================================


class FocusAppInput(BaseModel):
    query: str = Field(description="Name of the app or window title to bring to the front.")


class FocusAppTool(BaseTool):
    name = "focus_app"
    description = (
        "Bring an open application window to the foreground and give it focus. "
        "Uses rapidfuzz fuzzy matching against window titles and process names."
    )
    tier = "T1"
    input_model = FocusAppInput

    async def run(self, query: str) -> Dict[str, Any]:
        try:
            windows = get_visible_windows()
            if not windows:
                return {"ok": False, "data": None, "error": "No visible windows found on desktop."}

            # Prepare search keys: combination of title and process_name
            search_items = [f"{w['title']} {w['process_name']}" for w in windows]
            match = process.extractOne(query, search_items, scorer=fuzz.WRatio)

            if not match or match[1] < 50:
                return {
                    "ok": False,
                    "data": None,
                    "error": f"No open window found matching '{query}'. Open windows: {[w['title'] for w in windows[:6]]}",
                }

            best_win = windows[match[2]]
            success = bring_window_to_front(best_win["hwnd"])

            return {
                "ok": success,
                "data": {
                    "window_title": best_win["title"],
                    "process_name": best_win["process_name"],
                    "pid": best_win["pid"],
                    "focused": success,
                },
                "error": None if success else "Failed to bring window to foreground.",
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Focus failed: {str(e)}"}
