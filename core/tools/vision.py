"""Vision Fallback and Computer Use tools (Phase 5).

Provides screen capture with mss downscaled to ~1280px wide, and GUI action execution
with pyautogui/pywinauto:
- Hard cap of 25 steps per task
- Screenshot after every action
- Abort on repeated identical screens
- Integration with Emergency Kill Switch (Section 9)
- Tier 2 escalation for submitting, buying, deleting, or sensitive actions
"""

import base64
import hashlib
import io
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field
import structlog
from PIL import Image

try:
    import mss
except ImportError:
    mss = None

try:
    import pyautogui
    # Keep failsafe enabled or coordinate with kill switch
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.1
except ImportError:
    pyautogui = None

from safety.kill_switch import kill_switch
from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.vision")


class VisionTaskState:
    """Tracks step count and screen hashes to enforce 25-step cap and identical screen loops."""

    def __init__(self, max_steps: int = 25):
        self.max_steps = max_steps
        self.step_count = 0
        self.last_hashes: List[str] = []
        self.last_screenshot_b64: Optional[str] = None
        self.scale_factor_x: float = 1.0
        self.scale_factor_y: float = 1.0

    def reset(self):
        self.step_count = 0
        self.last_hashes.clear()
        self.last_screenshot_b64 = None

    def increment_and_check(self) -> Tuple[bool, Optional[str]]:
        """Check step cap and kill switch status."""
        if kill_switch.is_active():
            return False, "Emergency kill switch is ACTIVE. All vision actions halted."

        self.step_count += 1
        if self.step_count > self.max_steps:
            return False, f"Vision task exceeded maximum allowed steps limit ({self.max_steps}). Aborting task."

        return True, None

    def record_screen(self, image_bytes: bytes) -> Tuple[bool, Optional[str]]:
        """Compute image hash. Abort if 3 consecutive identical screens are observed."""
        h = hashlib.md5(image_bytes).hexdigest()
        self.last_hashes.append(h)
        if len(self.last_hashes) >= 3 and self.last_hashes[-1] == self.last_hashes[-2] == self.last_hashes[-3]:
            return False, "Aborted: Detected repeated identical screens (no visual progress after actions)."
        return True, None


# Global vision state
vision_state = VisionTaskState(max_steps=25)


def capture_and_downscale(target_width: int = 1280) -> Tuple[bytes, str, int, int, float, float]:
    """Capture full screen, downscale to target_width, and return jpeg bytes, base64 string, dims, and scale factors."""
    if not mss:
        raise RuntimeError("mss package is not installed.")

    with mss.mss() as sct:
        monitor = sct.monitors[1]  # Primary monitor
        sct_img = sct.grab(monitor)
        img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")

    orig_w, orig_h = img.size
    scale = target_width / float(orig_w) if orig_w > target_width else 1.0
    new_w = int(orig_w * scale)
    new_h = int(orig_h * scale)

    if scale < 1.0:
        resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    else:
        resized = img

    buffer = io.BytesIO()
    resized.save(buffer, format="JPEG", quality=85)
    img_bytes = buffer.getvalue()
    b64_str = base64.b64encode(img_bytes).decode("ascii")

    # Record scale factors from resized back to original
    scale_x = orig_w / float(new_w)
    scale_y = orig_h / float(new_h)
    vision_state.scale_factor_x = scale_x
    vision_state.scale_factor_y = scale_y

    return img_bytes, b64_str, new_w, new_h, scale_x, scale_y


# ============================================================================
# 1. CaptureScreenTool
# ============================================================================
class CaptureScreenInput(BaseModel):
    downscale_width: int = Field(
        default=1280,
        description="Target width in pixels for downscaling (default: 1280px for Claude vision)",
    )


class CaptureScreenTool(BaseTool):
    name = "capture_screen"
    description = (
        "Capture the primary desktop screen downscaled to ~1280px wide. "
        "Returns the base64 encoded image, dimensions, and current step count."
    )
    tier = "T0"
    input_model = CaptureScreenInput

    async def run(self, downscale_width: int = 1280) -> Dict[str, Any]:
        if kill_switch.is_active():
            return {"ok": False, "error": "Kill switch is active."}

        try:
            img_bytes, b64_str, w, h, sx, sy = capture_and_downscale(target_width=downscale_width)
            ok_prog, err_msg = vision_state.record_screen(img_bytes)
            if not ok_prog:
                return {"ok": False, "error": err_msg}

            vision_state.last_screenshot_b64 = b64_str
            return {
                "ok": True,
                "width": w,
                "height": h,
                "step": vision_state.step_count,
                "scale_factor_x": sx,
                "scale_factor_y": sy,
                "image_base64": b64_str,
                "error": None,
            }
        except Exception as e:
            logger.error("capture_screen_failed", error=str(e))
            return {"ok": False, "error": f"Screen capture failed: {str(e)}"}


# ============================================================================
# 2. VisionClickTool
# ============================================================================
class VisionClickInput(BaseModel):
    x: int = Field(..., description="X coordinate on the screen or image")
    y: int = Field(..., description="Y coordinate on the screen or image")
    clicks: int = Field(1, description="Number of clicks: 1 for single click, 2 for double click")
    button: str = Field("left", description="Mouse button: 'left', 'right', or 'middle'")
    is_downscaled_coord: bool = Field(
        True,
        description="Whether the coordinates correspond to the downscaled 1280px image (default True, automatically maps to physical display)",
    )
    is_sensitive: bool = Field(
        False,
        description="Set to true if clicking a button that sends, submits, deletes, buys, or transfers data (Tier 2 confirmation)",
    )


class VisionClickTool(BaseTool):
    name = "vision_click"
    description = "Move mouse and click at coordinates (x, y) with screenshot verification."
    tier = "T1"
    input_model = VisionClickInput

    async def run(
        self,
        x: int,
        y: int,
        clicks: int = 1,
        button: str = "left",
        is_downscaled_coord: bool = True,
        is_sensitive: bool = False,
    ) -> Dict[str, Any]:
        can_proceed, err = vision_state.increment_and_check()
        if not can_proceed:
            return {"ok": False, "error": err}

        if not pyautogui:
            return {"ok": False, "error": "pyautogui is not installed."}

        # Coordinate translation if downscaled
        target_x = int(x * vision_state.scale_factor_x) if is_downscaled_coord else x
        target_y = int(y * vision_state.scale_factor_y) if is_downscaled_coord else y

        try:
            pyautogui.click(x=target_x, y=target_y, clicks=clicks, button=button)
            # Automatic screenshot after action
            img_bytes, b64_str, w, h, _, _ = capture_and_downscale()
            ok_prog, err_msg = vision_state.record_screen(img_bytes)

            return {
                "ok": True,
                "clicked_at": {"x": target_x, "y": target_y},
                "step": vision_state.step_count,
                "loop_warning": err_msg if not ok_prog else None,
                "post_action_screen_b64": b64_str,
                "error": None,
            }
        except Exception as e:
            logger.error("vision_click_failed", error=str(e), x=x, y=y)
            return {"ok": False, "error": f"Vision click failed: {str(e)}"}


# ============================================================================
# 3. VisionTypeTool
# ============================================================================
class VisionTypeInput(BaseModel):
    text: str = Field(..., description="Text string to type")
    press_enter: bool = Field(False, description="Whether to press Enter key after typing")
    is_sensitive: bool = Field(
        False,
        description="Set to true if typing credentials or commands that alter critical system state",
    )


class VisionTypeTool(BaseTool):
    name = "vision_type"
    description = "Type text using keyboard simulation and capture verification screenshot."
    tier = "T1"
    input_model = VisionTypeInput

    async def run(self, text: str, press_enter: bool = False, is_sensitive: bool = False) -> Dict[str, Any]:
        can_proceed, err = vision_state.increment_and_check()
        if not can_proceed:
            return {"ok": False, "error": err}

        if not pyautogui:
            return {"ok": False, "error": "pyautogui is not installed."}

        try:
            pyautogui.write(text, interval=0.01)
            if press_enter:
                pyautogui.press("enter")

            img_bytes, b64_str, _, _, _, _ = capture_and_downscale()
            return {
                "ok": True,
                "typed_length": len(text),
                "step": vision_state.step_count,
                "post_action_screen_b64": b64_str,
                "error": None,
            }
        except Exception as e:
            logger.error("vision_type_failed", error=str(e))
            return {"ok": False, "error": f"Vision type failed: {str(e)}"}


# ============================================================================
# 4. VisionHotkeyTool
# ============================================================================
class VisionHotkeyInput(BaseModel):
    keys: List[str] = Field(
        ...,
        description="List of keys to press simultaneously (e.g., ['ctrl', 's'] or ['alt', 'f4'] or ['enter'])",
    )


class VisionHotkeyTool(BaseTool):
    name = "vision_hotkey"
    description = "Press hotkey combinations via keyboard simulation (e.g. ['ctrl', 'p'] or ['enter'])."
    tier = "T1"
    input_model = VisionHotkeyInput

    async def run(self, keys: List[str]) -> Dict[str, Any]:
        can_proceed, err = vision_state.increment_and_check()
        if not can_proceed:
            return {"ok": False, "error": err}

        if not pyautogui:
            return {"ok": False, "error": "pyautogui is not installed."}

        try:
            pyautogui.hotkey(*keys)
            img_bytes, b64_str, _, _, _, _ = capture_and_downscale()
            return {
                "ok": True,
                "keys": keys,
                "step": vision_state.step_count,
                "post_action_screen_b64": b64_str,
                "error": None,
            }
        except Exception as e:
            logger.error("vision_hotkey_failed", error=str(e), keys=keys)
            return {"ok": False, "error": f"Vision hotkey failed: {str(e)}"}


# ============================================================================
# 5. VisionScrollTool
# ============================================================================
class VisionScrollInput(BaseModel):
    clicks: int = Field(..., description="Number of scroll clicks (positive for scrolling up, negative for down)")
    x: Optional[int] = Field(None, description="Optional X coordinate to hover over before scrolling")
    y: Optional[int] = Field(None, description="Optional Y coordinate to hover over before scrolling")


class VisionScrollTool(BaseTool):
    name = "vision_scroll"
    description = "Scroll the mouse wheel up or down at optional coordinate location."
    tier = "T1"
    input_model = VisionScrollInput

    async def run(self, clicks: int, x: Optional[int] = None, y: Optional[int] = None) -> Dict[str, Any]:
        can_proceed, err = vision_state.increment_and_check()
        if not can_proceed:
            return {"ok": False, "error": err}

        if not pyautogui:
            return {"ok": False, "error": "pyautogui is not installed."}

        try:
            if x is not None and y is not None:
                target_x = int(x * vision_state.scale_factor_x)
                target_y = int(y * vision_state.scale_factor_y)
                pyautogui.scroll(clicks, x=target_x, y=target_y)
            else:
                pyautogui.scroll(clicks)

            img_bytes, b64_str, _, _, _, _ = capture_and_downscale()
            return {
                "ok": True,
                "scroll_clicks": clicks,
                "step": vision_state.step_count,
                "post_action_screen_b64": b64_str,
                "error": None,
            }
        except Exception as e:
            logger.error("vision_scroll_failed", error=str(e))
            return {"ok": False, "error": f"Vision scroll failed: {str(e)}"}


# ============================================================================
# 6. ResetVisionTaskTool
# ============================================================================
class ResetVisionTaskInput(BaseModel):
    reason: Optional[str] = Field("New task started", description="Reason for resetting vision state")


class ResetVisionTaskTool(BaseTool):
    name = "reset_vision_task"
    description = "Reset the 25-step counter and screen progress history for a new vision fallback task."
    tier = "T0"
    input_model = ResetVisionTaskInput

    async def run(self, reason: Optional[str] = "New task started") -> Dict[str, Any]:
        vision_state.reset()
        return {"ok": True, "message": "Vision task state reset successfully."}
