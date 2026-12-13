"""Windows Clipboard & Media Control Tools for Winny (Section 7.3 & Phase 2).

Tools:
- get_clipboard: Read text content from the Windows clipboard (T0).
- set_clipboard: Copy text to the Windows clipboard (T1).
- media_play_pause: Send system media key Play/Pause (T1).
- media_next: Send system media key Next Track (T1).
- media_prev: Send system media key Previous Track (T1).
- media_stop: Send system media key Stop (T1).
"""

import ctypes
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field
import structlog
import win32clipboard
import win32con

from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.media")

user32 = ctypes.windll.user32

# Virtual key codes for Windows multimedia keys
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002


def send_media_key(vk_code: int) -> bool:
    """Simulate Windows multimedia key press and release."""
    try:
        user32.keybd_event(vk_code, 0, KEYEVENTF_EXTENDEDKEY, 0)
        user32.keybd_event(vk_code, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)
        return True
    except Exception as e:
        logger.error("media_key_failed", vk=hex(vk_code), error=str(e))
        return False


# ============================================================================
# 1. get_clipboard
# ============================================================================


class GetClipboardInput(BaseModel):
    max_chars: int = Field(default=5000, description="Max characters to read from clipboard.")


class GetClipboardTool(BaseTool):
    name = "get_clipboard"
    description = "Read current plain text from the Windows clipboard."
    tier = "T0"
    input_model = GetClipboardInput

    async def run(self, max_chars: int = 5000) -> Dict[str, Any]:
        try:
            win32clipboard.OpenClipboard()
            try:
                if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                    text = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                    truncated = text[:max_chars] if text else ""
                    return {
                        "ok": True,
                        "data": {
                            "content": truncated,
                            "length": len(truncated),
                            "total_chars": len(text) if text else 0,
                            "truncated": len(text) > max_chars if text else False,
                        },
                        "error": None,
                    }
                else:
                    return {
                        "ok": True,
                        "data": {
                            "content": "",
                            "length": 0,
                            "message": "Clipboard contains no text data (might contain an image, file list, or be empty).",
                        },
                        "error": None,
                    }
            finally:
                win32clipboard.CloseClipboard()
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to read clipboard: {str(e)}"}


# ============================================================================
# 2. set_clipboard
# ============================================================================


class SetClipboardInput(BaseModel):
    text: str = Field(description="The text content to copy to the Windows clipboard.")


class SetClipboardTool(BaseTool):
    name = "set_clipboard"
    description = "Copy text to the Windows clipboard so the user can paste it anywhere."
    tier = "T1"
    input_model = SetClipboardInput

    async def run(self, text: str) -> Dict[str, Any]:
        try:
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
            finally:
                win32clipboard.CloseClipboard()

            return {
                "ok": True,
                "data": {
                    "length": len(text),
                    "status": "copied_to_clipboard",
                },
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Failed to set clipboard: {str(e)}"}


# ============================================================================
# 3. media_play_pause
# ============================================================================


class EmptyMediaInput(BaseModel):
    pass


class MediaPlayPauseTool(BaseTool):
    name = "media_play_pause"
    description = (
        "Toggle media playback (Play/Pause) on Windows. Controls Spotify, YouTube in browser, "
        "VLC, Apple Music, and other media players listening to system media keys."
    )
    tier = "T1"
    input_model = EmptyMediaInput

    async def run(self) -> Dict[str, Any]:
        success = send_media_key(VK_MEDIA_PLAY_PAUSE)
        return {
            "ok": success,
            "data": {"action": "play_pause", "dispatched": success},
            "error": None if success else "Failed to send media play/pause key event.",
        }


# ============================================================================
# 4. media_next
# ============================================================================


class MediaNextTool(BaseTool):
    name = "media_next"
    description = "Skip to the next media track on Windows."
    tier = "T1"
    input_model = EmptyMediaInput

    async def run(self) -> Dict[str, Any]:
        success = send_media_key(VK_MEDIA_NEXT_TRACK)
        return {
            "ok": success,
            "data": {"action": "next_track", "dispatched": success},
            "error": None if success else "Failed to send media next key event.",
        }


# ============================================================================
# 5. media_prev
# ============================================================================


class MediaPrevTool(BaseTool):
    name = "media_prev"
    description = "Return to the previous media track on Windows."
    tier = "T1"
    input_model = EmptyMediaInput

    async def run(self) -> Dict[str, Any]:
        success = send_media_key(VK_MEDIA_PREV_TRACK)
        return {
            "ok": success,
            "data": {"action": "prev_track", "dispatched": success},
            "error": None if success else "Failed to send media prev key event.",
        }


# ============================================================================
# 6. media_stop
# ============================================================================


class MediaStopTool(BaseTool):
    name = "media_stop"
    description = "Stop media playback on Windows."
    tier = "T1"
    input_model = EmptyMediaInput

    async def run(self) -> Dict[str, Any]:
        success = send_media_key(VK_MEDIA_STOP)
        return {
            "ok": success,
            "data": {"action": "stop", "dispatched": success},
            "error": None if success else "Failed to send media stop key event.",
        }
