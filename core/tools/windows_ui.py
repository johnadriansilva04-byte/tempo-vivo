"""Windows UI Automation, Active Window Inspection, and Keystroke Injection (Phase 4 / Section 7.3).

Tools:
- get_active_window: Inspect the foreground window title, process name, PID, and focused UI element (T0).
- type_into_active_window: Type text directly into the active input cursor with optional clearing and Enter key (T1).
- press_hotkey: Send system or browser keyboard shortcuts like Ctrl+L, Ctrl+T, Ctrl+W, Enter, Esc (T1).
- search_in_active_browser: Search YouTube, Google, or the web by directly typing into the browser's search or URL bar (T1).
- find_and_click_control: Locate a UI control (button, search bar, link) by name using Windows UI Automation and click or focus it (T1).
- capture_active_window: Take a snapshot of the active window for visual inspection (T0).
"""

import asyncio
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional
import urllib.parse
from pydantic import BaseModel, Field
from PIL import ImageGrab
import psutil
import structlog

from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.windows_ui")

user32 = ctypes.windll.user32

# ============================================================================
# Win32 SendInput Data Structures
# ============================================================================

INPUT_KEYBOARD = 1
INPUT_MOUSE = 0

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


# Virtual Key Codes Mapping
VK_MAPPINGS = {
    "enter": 0x0D,
    "return": 0x0D,
    "backspace": 0x08,
    "bksp": 0x08,
    "tab": 0x09,
    "escape": 0x1B,
    "esc": 0x1B,
    "space": 0x20,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "windows": 0x5B,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "delete": 0x2E,
    "del": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "slash": 0xBF,
    "/": 0xBF,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}


def send_vk_event(vk_code: int, key_up: bool = False) -> None:
    """Send a virtual key event."""
    flags = KEYEVENTF_KEYUP if key_up else 0
    ki = KEYBDINPUT(wVk=vk_code, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
    inp = INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=ki))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def send_unicode_char(ch: str) -> None:
    """Send a Unicode character (works for any language, symbol, or case)."""
    code = ord(ch)
    # Key down
    ki_down = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
    inp_down = INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=ki_down))
    # Key up
    ki_up = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
    inp_up = INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=ki_up))

    inputs = (INPUT * 2)(inp_down, inp_up)
    user32.SendInput(2, inputs, ctypes.sizeof(INPUT))


def type_string(text: str, delay_sec: float = 0.005) -> None:
    """Type a string into the active window using Unicode keystrokes."""
    for ch in text:
        if ch == "\n":
            send_vk_event(VK_MAPPINGS["enter"], key_up=False)
            send_vk_event(VK_MAPPINGS["enter"], key_up=True)
        elif ch == "\t":
            send_vk_event(VK_MAPPINGS["tab"], key_up=False)
            send_vk_event(VK_MAPPINGS["tab"], key_up=True)
        else:
            send_unicode_char(ch)

        if delay_sec > 0:
            time.sleep(delay_sec)


def execute_hotkey(hotkey_str: str) -> bool:
    """Press a key combination like 'ctrl+l', 'ctrl+shift+t', 'alt+tab', 'enter'."""
    tokens = [t.strip().lower() for t in hotkey_str.replace("-", "+").split("+") if t.strip()]
    if not tokens:
        return False

    modifiers_down = []
    normal_key_vk = None

    for token in tokens:
        if token in ("ctrl", "control"):
            modifiers_down.append(VK_MAPPINGS["ctrl"])
        elif token == "alt":
            modifiers_down.append(VK_MAPPINGS["alt"])
        elif token == "shift":
            modifiers_down.append(VK_MAPPINGS["shift"])
        elif token in ("win", "windows", "super"):
            modifiers_down.append(VK_MAPPINGS["win"])
        else:
            if token in VK_MAPPINGS:
                normal_key_vk = VK_MAPPINGS[token]
            elif len(token) == 1:
                normal_key_vk = ord(token.upper())

    try:
        # 1. Press modifiers down
        for mod_vk in modifiers_down:
            send_vk_event(mod_vk, key_up=False)
            time.sleep(0.01)

        # 2. Press and release normal key
        if normal_key_vk:
            send_vk_event(normal_key_vk, key_up=False)
            time.sleep(0.02)
            send_vk_event(normal_key_vk, key_up=True)
            time.sleep(0.01)

        # 3. Release modifiers in reverse order
        for mod_vk in reversed(modifiers_down):
            send_vk_event(mod_vk, key_up=True)
            time.sleep(0.01)

        return True
    except Exception as e:
        logger.error("hotkey_execution_failed", hotkey=hotkey_str, error=str(e))
        return False


def get_foreground_window_info() -> Dict[str, Any]:
    """Retrieve details about the currently active foreground window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"hwnd": 0, "title": "", "process_name": "", "pid": 0, "is_browser": False}

    length = user32.GetWindowTextLengthW(hwnd)
    buff = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buff, length + 1)
    title = buff.value.strip()

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

    proc_name = ""
    try:
        proc = psutil.Process(pid.value)
        proc_name = proc.name()
    except Exception:
        pass

    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    bounds = {
        "x": rect.left,
        "y": rect.top,
        "width": max(0, rect.right - rect.left),
        "height": max(0, rect.bottom - rect.top),
    }

    # Browser detection
    browser_names = ("chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe")
    is_browser = proc_name.lower() in browser_names

    # Detect focused element via Windows UI Automation (UIA)
    focused_name = ""
    focused_type = ""
    try:
        import comtypes.client
        mod = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)
        focused = uia.GetFocusedElement()
        if focused:
            focused_name = focused.CurrentName or ""
            focused_type = str(focused.CurrentControlType)
    except Exception:
        pass

    return {
        "hwnd": hwnd,
        "title": title,
        "process_name": proc_name,
        "pid": pid.value,
        "bounds": bounds,
        "is_browser": is_browser,
        "focused_control": {
            "name": focused_name,
            "control_type": focused_type,
        },
    }


# ============================================================================
# 1. get_active_window
# ============================================================================


class GetActiveWindowInput(BaseModel):
    pass


class GetActiveWindowTool(BaseTool):
    name = "get_active_window"
    description = (
        "Inspect the currently active desktop window. Returns the window title, "
        "executable process name (e.g. chrome.exe, code.exe, discord.exe), PID, "
        "window coordinates, whether it is a web browser, and what UI control has focus."
    )
    tier = "T0"
    input_model = GetActiveWindowInput

    async def run(self) -> Dict[str, Any]:
        try:
            info = get_foreground_window_info()
            return {
                "ok": True,
                "data": info,
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to get active window: {str(e)}"}


# ============================================================================
# 2. type_into_active_window
# ============================================================================


class TypeIntoActiveWindowInput(BaseModel):
    text: str = Field(description="The text string to type into the current cursor or input field.")
    clear_first: bool = Field(
        default=False,
        description="Whether to clear existing text in the field first (sends Ctrl+A followed by Backspace).",
    )
    press_enter: bool = Field(
        default=False,
        description="Whether to press Enter after typing the text (e.g. to submit a search or send a chat).",
    )
    delay_between_keys: float = Field(
        default=0.005,
        description="Delay in seconds between keystrokes (default 5ms for fast human-like typing).",
    )


class TypeIntoActiveWindowTool(BaseTool):
    name = "type_into_active_window"
    description = (
        "Type text directly into the focused input field of the active desktop window (e.g. Chrome search bar, "
        "Notepad, Discord chat box, Google Docs, terminal). Supports clear_first and pressing Enter."
    )
    tier = "T1"
    input_model = TypeIntoActiveWindowInput

    async def run(
        self,
        text: str,
        clear_first: bool = False,
        press_enter: bool = False,
        delay_between_keys: float = 0.005,
    ) -> Dict[str, Any]:
        try:
            target_info = get_foreground_window_info()

            if clear_first:
                # Select all and delete
                execute_hotkey("ctrl+a")
                time.sleep(0.04)
                send_vk_event(VK_MAPPINGS["backspace"], key_up=False)
                send_vk_event(VK_MAPPINGS["backspace"], key_up=True)
                time.sleep(0.04)

            # Type the text
            type_string(text, delay_sec=delay_between_keys)

            if press_enter:
                time.sleep(0.05)
                send_vk_event(VK_MAPPINGS["enter"], key_up=False)
                send_vk_event(VK_MAPPINGS["enter"], key_up=True)

            return {
                "ok": True,
                "data": {
                    "characters_typed": len(text),
                    "cleared_first": clear_first,
                    "pressed_enter": press_enter,
                    "target_window": target_info.get("title", ""),
                    "target_process": target_info.get("process_name", ""),
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Typing failed: {str(e)}"}


# ============================================================================
# 3. press_hotkey
# ============================================================================


class PressHotkeyInput(BaseModel):
    hotkey: str = Field(
        description=(
            "Keyboard shortcut combination to press. Examples: 'ctrl+l' (focus browser address bar), "
            "'ctrl+t' (new tab), 'ctrl+w' (close tab), 'ctrl+f' (find on page), 'enter', 'tab', 'esc', "
            "'win+d' (show desktop), 'alt+tab', 'ctrl+shift+t' (reopen closed tab)."
        )
    )


class PressHotkeyTool(BaseTool):
    name = "press_hotkey"
    description = (
        "Send a keyboard shortcut or navigation key to the active window. "
        "Commonly used to control browsers (Ctrl+L, Ctrl+T, Ctrl+W), dialogs (Esc, Enter), "
        "and applications."
    )
    tier = "T1"
    input_model = PressHotkeyInput

    async def run(self, hotkey: str) -> Dict[str, Any]:
        try:
            success = execute_hotkey(hotkey)
            return {
                "ok": success,
                "data": {"hotkey": hotkey, "status": "executed" if success else "failed"},
                "error": None if success else f"Failed to execute hotkey '{hotkey}'.",
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Error executing hotkey '{hotkey}': {str(e)}"}


# ============================================================================
# 4. search_in_active_browser
# ============================================================================


class SearchInActiveBrowserInput(BaseModel):
    query: str = Field(description="Search query to type (e.g. 'Avengers Doomsday trailer', 'lofi beats').")
    site: Optional[str] = Field(
        default=None,
        description="Optional site target (e.g. 'youtube', 'google', 'github'). If on YouTube or specified as youtube, uses YouTube search.",
    )


class SearchInActiveBrowserTool(BaseTool):
    name = "search_in_active_browser"
    description = (
        "Search for a video, topic, or query by typing directly into the active browser's search bar. "
        "If YouTube is currently open, jumps to YouTube's search bar ('/' key), types the query, "
        "and presses Enter. If a general webpage is open, focuses the address bar (Ctrl+L), types the query, and searches."
    )
    tier = "T1"
    input_model = SearchInActiveBrowserInput

    async def run(self, query: str, site: Optional[str] = None) -> Dict[str, Any]:
        try:
            q_clean = query.strip()
            if not q_clean:
                return {"ok": False, "data": None, "error": "Search query cannot be empty."}

            info = get_foreground_window_info()
            title_lower = info.get("title", "").lower()
            proc_lower = info.get("process_name", "").lower()

            target_site = (site or "").lower().strip()
            is_youtube = (
                target_site in ("youtube", "yt")
                or "youtube" in title_lower
                or "youtube.com" in title_lower
            )

            # Check if active window is a web browser
            if info.get("is_browser"):
                # Case A: User is currently on YouTube in the browser
                if is_youtube and ("youtube" in title_lower or "youtube.com" in title_lower):
                    # YouTube's native key to jump into search box is '/'
                    send_vk_event(VK_MAPPINGS["/"], key_up=False)
                    send_vk_event(VK_MAPPINGS["/"], key_up=True)
                    time.sleep(0.08)

                    # Clear anything existing in the YouTube search box
                    execute_hotkey("ctrl+a")
                    time.sleep(0.03)
                    send_vk_event(VK_MAPPINGS["backspace"], key_up=False)
                    send_vk_event(VK_MAPPINGS["backspace"], key_up=True)
                    time.sleep(0.04)

                    # Type search query and press Enter
                    type_string(q_clean, delay_sec=0.008)
                    time.sleep(0.05)
                    send_vk_event(VK_MAPPINGS["enter"], key_up=False)
                    send_vk_event(VK_MAPPINGS["enter"], key_up=True)

                    return {
                        "ok": True,
                        "data": {
                            "action": "typed_in_youtube_search_bar",
                            "query": q_clean,
                            "browser": info.get("process_name"),
                            "window_title": info.get("title"),
                        },
                        "error": None,
                    }

                # Case B: In a browser, but wants YouTube specifically (navigates via Omnibox Ctrl+L)
                elif is_youtube:
                    execute_hotkey("ctrl+l")
                    time.sleep(0.08)
                    yt_search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q_clean)}"
                    type_string(yt_search_url, delay_sec=0.003)
                    time.sleep(0.05)
                    send_vk_event(VK_MAPPINGS["enter"], key_up=False)
                    send_vk_event(VK_MAPPINGS["enter"], key_up=True)

                    return {
                        "ok": True,
                        "data": {
                            "action": "navigated_omnibox_to_youtube_search",
                            "query": q_clean,
                            "url": yt_search_url,
                            "browser": info.get("process_name"),
                        },
                        "error": None,
                    }

                # Case C: General browser search via Omnibox (Ctrl+L -> types query -> Enter)
                else:
                    execute_hotkey("ctrl+l")
                    time.sleep(0.08)
                    type_string(q_clean, delay_sec=0.005)
                    time.sleep(0.05)
                    send_vk_event(VK_MAPPINGS["enter"], key_up=False)
                    send_vk_event(VK_MAPPINGS["enter"], key_up=True)

                    return {
                        "ok": True,
                        "data": {
                            "action": "typed_in_browser_address_bar",
                            "query": q_clean,
                            "browser": info.get("process_name"),
                        },
                        "error": None,
                    }

            # Case D: Active window is not a browser; launch browser search URL directly
            else:
                import webbrowser
                target_url = (
                    f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q_clean)}"
                    if is_youtube
                    else f"https://www.google.com/search?q={urllib.parse.quote_plus(q_clean)}"
                )
                try:
                    os.startfile(target_url)
                except Exception:
                    webbrowser.open(target_url)

                return {
                    "ok": True,
                    "data": {
                        "action": "launched_browser_search",
                        "query": q_clean,
                        "url": target_url,
                    },
                    "error": None,
                }

        except Exception as e:
            return {"ok": False, "data": None, "error": f"Browser search failed: {str(e)}"}


# ============================================================================
# 5. find_and_click_control (Windows UI Automation)
# ============================================================================


class FindAndClickControlInput(BaseModel):
    control_name: str = Field(
        description="Name or label of the control to find (e.g. 'Search', 'Play', 'Submit', 'Next', 'Close')."
    )
    action: str = Field(
        default="click",
        description="Action to perform: 'click' (default) or 'focus' (brings cursor to field without clicking).",
    )


class FindAndClickControlTool(BaseTool):
    name = "find_and_click_control"
    description = (
        "Locate a button, edit box, search bar, or link by name inside the active window "
        "using Windows UI Automation (UIA) accessibility tree, and click or focus it."
    )
    tier = "T1"
    input_model = FindAndClickControlInput

    async def run(self, control_name: str, action: str = "click") -> Dict[str, Any]:
        try:
            import comtypes.client

            mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia = comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)

            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return {"ok": False, "data": None, "error": "No active window found."}

            element = uia.ElementFromHandle(hwnd)
            target_str = control_name.strip().lower()

            # Create true condition to walk descendants
            cond = uia.CreateTrueCondition()
            all_elements = element.FindAll(mod.TreeScope_Descendants, cond)

            best_match = None
            if all_elements:
                count = all_elements.Length
                for i in range(count):
                    try:
                        el = all_elements.GetElement(i)
                        name = (el.CurrentName or "").strip().lower()
                        auto_id = (el.CurrentAutomationId or "").strip().lower()

                        if target_str == name or target_str in name or target_str == auto_id:
                            best_match = el
                            break
                    except Exception:
                        continue

            if not best_match:
                return {
                    "ok": False,
                    "data": None,
                    "error": f"Could not find control matching '{control_name}' in the active window.",
                }

            matched_name = best_match.CurrentName or control_name

            if action.lower() == "focus":
                best_match.SetFocus()
                return {
                    "ok": True,
                    "data": {"control": matched_name, "action": "focused"},
                    "error": None,
                }
            else:
                # Attempt InvokePattern first
                invoked = False
                try:
                    invoke_pat = best_match.GetCurrentPattern(mod.UIA_InvokePatternId)
                    if invoke_pat:
                        invoke_pat.QueryInterface(mod.IUIAutomationInvokePattern).Invoke()
                        invoked = True
                except Exception:
                    pass

                # If invoke not supported, click via mouse coordinates
                if not invoked:
                    try:
                        clickable_point = wintypes.POINT()
                        if best_match.GetClickablePoint(ctypes.byref(clickable_point)):
                            user32.SetCursorPos(clickable_point.x, clickable_point.y)
                            time.sleep(0.02)
                            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                            time.sleep(0.02)
                            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                            invoked = True
                    except Exception:
                        pass

                return {
                    "ok": invoked,
                    "data": {
                        "control": matched_name,
                        "action": "clicked" if invoked else "failed_to_click",
                    },
                    "error": None if invoked else "Failed to click control.",
                }

        except Exception as e:
            return {"ok": False, "data": None, "error": f"Control automation failed: {str(e)}"}


# ============================================================================
# 6. capture_active_window
# ============================================================================


class CaptureActiveWindowInput(BaseModel):
    save_to_desktop: bool = Field(
        default=False,
        description="If True, saves screenshot as 'active_window.png' on the user's Desktop. Otherwise saves in app temp cache.",
    )


class CaptureActiveWindowTool(BaseTool):
    name = "capture_active_window"
    description = (
        "Capture a clean screenshot image of the active foreground window for visual inspection, "
        "layout verification, or reading displayed errors."
    )
    tier = "T0"
    input_model = CaptureActiveWindowInput

    async def run(self, save_to_desktop: bool = False) -> Dict[str, Any]:
        try:
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return {"ok": False, "data": None, "error": "No foreground window to capture."}

            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))

            left = max(0, rect.left)
            top = max(0, rect.top)
            right = rect.right
            bottom = rect.bottom

            if right <= left or bottom <= top:
                return {"ok": False, "data": None, "error": "Invalid window dimensions."}

            # Grab image using Pillow
            bbox = (left, top, right, bottom)
            img = ImageGrab.grab(bbox=bbox)

            if save_to_desktop:
                out_path = Path.home() / "Desktop" / "active_window.png"
            else:
                app_data = Path(os.path.expandvars(r"%LOCALAPPDATA%\Winny\screenshots"))
                app_data.mkdir(parents=True, exist_ok=True)
                out_path = app_data / "active_window.png"

            img.save(str(out_path), "PNG")

            info = get_foreground_window_info()

            return {
                "ok": True,
                "data": {
                    "saved_path": str(out_path.resolve()),
                    "dimensions": f"{img.width}x{img.height}",
                    "window_title": info.get("title", ""),
                    "process_name": info.get("process_name", ""),
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to capture active window: {str(e)}"}
