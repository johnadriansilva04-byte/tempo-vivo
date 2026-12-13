"""Pytest bootstrap: make `core/` importable and isolate local data dirs."""

import os
from pathlib import Path
import sys
import tempfile
import types

CORE_DIR = Path(__file__).resolve().parent.parent
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

_TMP = Path(tempfile.mkdtemp(prefix="pracinha-tests-"))
os.environ.setdefault("LOCALAPPDATA", str(_TMP))

# The desktop tools package imports ctypes.windll/win32 at module load time.
# On non-Windows test hosts, load the package lazily so the cross-platform
# modules (registry, starter) still import cleanly.
if sys.platform != "win32" and "tools" not in sys.modules:
    _pkg = types.ModuleType("tools")
    _pkg.__path__ = [str(CORE_DIR / "tools")]
    sys.modules["tools"] = _pkg

    from tools.registry import ToolRegistry  # noqa: E402
    from tools.starter import GetTimeTool, ListDirectoryTool  # noqa: E402

    def _minimal_registry():
        registry = ToolRegistry()
        registry.register(GetTimeTool())
        registry.register(ListDirectoryTool())
        return registry

    from tools.registry import BaseTool  # noqa: E402

    _pkg.ToolRegistry = ToolRegistry
    _pkg.BaseTool = BaseTool
    _pkg.create_default_registry = _minimal_registry
