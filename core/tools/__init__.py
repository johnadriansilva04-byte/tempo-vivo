"""Tools module for Winny (Phase 0 - Phase 2)."""

from tools.registry import BaseTool, ToolRegistry
from tools.starter import GetTimeTool, ListDirectoryTool
from tools.files import (
    SearchFilesTool,
    ReadFileTool,
    FileInfoTool,
    CreateFolderTool,
    WriteFileTool,
    AppendFileTool,
    CopyPathTool,
    MovePathTool,
    RenamePathTool,
    DeletePathTool,
    OpenPathTool,
    ZipPathTool,
    UnzipPathTool,
    OrganizeDownloadsTool,
)
from tools.apps import (
    ListRunningAppsTool,
    OpenAppTool,
    CloseAppTool,
    FocusAppTool,
)
from tools.system import (
    SystemStatsTool,
    GetVolumeTool,
    SetVolumeTool,
    AdjustVolumeTool,
    MuteVolumeTool,
    LockPcTool,
    OpenSettingsPageTool,
    NotifyTool,
    GetAutostartTool,
    SetAutostartTool,
    SaveScreenshotTool,
)
from tools.browser import (
    OpenUrlTool,
    OpenUrlDefaultBrowserTool,
    WebSearchTool,
    FetchPageTool,
)
from tools.media import (
    GetClipboardTool,
    SetClipboardTool,
    MediaPlayPauseTool,
    MediaNextTool,
    MediaPrevTool,
    MediaStopTool,
)
from tools.shell import (
    RunPowerShellTool,
    RunCmdTool,
)
from tools.windows_ui import (
    GetActiveWindowTool,
    TypeIntoActiveWindowTool,
    PressHotkeyTool,
    SearchInActiveBrowserTool,
    FindAndClickControlTool,
    CaptureActiveWindowTool,
)
from tools.undo_tool import UndoActionTool
from tools.audit_tool import ViewAuditLogTool
from tools.memory import (
    RememberTool,
    ForgetTool,
    RecallTool,
    CreateNoteTool,
    SearchNotesTool,
    SetReminderTool,
    SetTimerTool,
    ListRemindersTool,
    CancelReminderTool,
)
from tools.proactive_tools import (
    CreateFileRuleTool,
    ListFileRulesTool,
    DeleteFileRuleTool,
    GetMorningBriefingTool,
)
from tools.vision import (
    CaptureScreenTool,
    VisionClickTool,
    VisionTypeTool,
    VisionHotkeyTool,
    VisionScrollTool,
    ResetVisionTaskTool,
)
from tools.science import (
    SearchPapersTool,
    GetWeatherTool,
    GetEarthquakesTool,
    GetIssLocationTool,
    GetSpaceWeatherTool,
    ConvertUnitsTool,
    CalculateTool,
)


def create_default_registry() -> ToolRegistry:
    """Instantiate and register all built-in tools for Winny."""
    registry = ToolRegistry()

    # Starter tools
    registry.register(GetTimeTool())
    registry.register(ListDirectoryTool())

    # Files tools (Phase 2)
    registry.register(SearchFilesTool())
    registry.register(ReadFileTool())
    registry.register(FileInfoTool())
    registry.register(CreateFolderTool())
    registry.register(WriteFileTool())
    registry.register(AppendFileTool())
    registry.register(CopyPathTool())
    registry.register(MovePathTool())
    registry.register(RenamePathTool())
    registry.register(DeletePathTool())
    registry.register(OpenPathTool())
    registry.register(ZipPathTool())
    registry.register(UnzipPathTool())
    registry.register(OrganizeDownloadsTool())

    # Apps tools (Phase 2)
    registry.register(ListRunningAppsTool())
    registry.register(OpenAppTool())
    registry.register(CloseAppTool())
    registry.register(FocusAppTool())

    # System tools (Phase 2 & Phase 10)
    registry.register(SystemStatsTool())
    registry.register(GetVolumeTool())
    registry.register(SetVolumeTool())
    registry.register(AdjustVolumeTool())
    registry.register(MuteVolumeTool())
    registry.register(LockPcTool())
    registry.register(OpenSettingsPageTool())
    registry.register(NotifyTool())
    registry.register(GetAutostartTool())
    registry.register(SetAutostartTool())
    registry.register(SaveScreenshotTool())

    # Browser & Web tools (Phase 2 / Manual Section 7.3 & 7.4)
    registry.register(OpenUrlTool())
    registry.register(OpenUrlDefaultBrowserTool())
    registry.register(WebSearchTool())
    registry.register(FetchPageTool())

    # Media & Clipboard tools (Phase 2 / Manual Section 7.3)
    registry.register(GetClipboardTool())
    registry.register(SetClipboardTool())
    registry.register(MediaPlayPauseTool())
    registry.register(MediaNextTool())
    registry.register(MediaPrevTool())
    registry.register(MediaStopTool())

    # Shell execution tools (Phase 2 / Manual Section 7.3)
    registry.register(RunPowerShellTool())
    registry.register(RunCmdTool())

    # Windows UI Automation & In-Window Typing tools (Phase 4 / Section 7.3)
    registry.register(GetActiveWindowTool())
    registry.register(TypeIntoActiveWindowTool())
    registry.register(PressHotkeyTool())
    registry.register(SearchInActiveBrowserTool())
    registry.register(FindAndClickControlTool())
    registry.register(CaptureActiveWindowTool())

    # Undo tool (Phase 2)
    registry.register(UndoActionTool())

    # Audit log tool (Phase 7 / Section 9)
    registry.register(ViewAuditLogTool())

    # Memory & Productivity tools (Phase 6)
    registry.register(RememberTool())
    registry.register(ForgetTool())
    registry.register(RecallTool())
    registry.register(CreateNoteTool())
    registry.register(SearchNotesTool())
    registry.register(SetReminderTool())
    registry.register(SetTimerTool())
    registry.register(ListRemindersTool())
    registry.register(CancelReminderTool())

    # Proactive tools (Phase 8)
    registry.register(CreateFileRuleTool())
    registry.register(ListFileRulesTool())
    registry.register(DeleteFileRuleTool())
    registry.register(GetMorningBriefingTool())

    # Science & research (free APIs, no key)
    registry.register(SearchPapersTool())
    registry.register(GetWeatherTool())
    registry.register(GetEarthquakesTool())
    registry.register(GetIssLocationTool())
    registry.register(GetSpaceWeatherTool())
    registry.register(ConvertUnitsTool())
    registry.register(CalculateTool())

    # Vision Fallback & Computer Use tools (Phase 5)
    registry.register(CaptureScreenTool())
    registry.register(VisionClickTool())
    registry.register(VisionTypeTool())
    registry.register(VisionHotkeyTool())
    registry.register(VisionScrollTool())
    registry.register(ResetVisionTaskTool())

    return registry


__all__ = [
    "BaseTool",
    "ToolRegistry",
    "create_default_registry",
]
