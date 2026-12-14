"""Start Menu app launcher — resolves app names to .lnk shortcuts.

Builds an index of every shortcut in the user's and all-users' Start
Menu, then resolves fuzzy voice queries ("abre o capcut", "inicia o
docker") to the right .lnk. Opening a .lnk with os.startfile launches
the app — no COM/WScript needed.
"""

import difflib
import os
import re
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import structlog

logger = structlog.get_logger("pracinha.app_launcher")

START_MENU_DIRS = [
    os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
    os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
]

# Names that shouldn't be treated as launchable apps
_SKIP_PATTERNS = re.compile(
    r"(uninstall|desinstal|readme|documentation|docs|help|ajuda|"
    r"release notes|sample|tools for|kit|wizard|setup|instalador|"
    r"\.url$|\.website$)",
    re.IGNORECASE,
)

_INDEX: Dict[str, Tuple[str, str]] = {}  # normalized name -> (display_name, .lnk path)
_NAMES: List[str] = []               # normalized names for fuzzy match
_LOCK = threading.Lock()
_INDEXED = False

_ACCENT = str.maketrans({
    "á": "a", "à": "a", "â": "a", "ã": "a", "ä": "a",
    "é": "e", "ê": "e", "ë": "e",
    "í": "i", "î": "i", "ï": "i",
    "ó": "o", "ô": "o", "õ": "o", "ö": "o",
    "ú": "u", "û": "u", "ü": "u",
    "ç": "c", "ñ": "n",
})


def _norm(s: str) -> str:
    return s.lower().translate(_ACCENT).strip()


def _build_index() -> None:
    global _INDEXED
    with _LOCK:
        if _INDEXED:
            return
        _INDEXED = True
        for base in START_MENU_DIRS:
            base_p = Path(base)
            if not base_p.is_dir():
                continue
            for lnk in base_p.rglob("*.lnk"):
                name = lnk.stem
                if _SKIP_PATTERNS.search(name):
                    continue
                key = _norm(name)
                # Prefer user-level shortcuts on collision
                if key not in _INDEX:
                    _INDEX[key] = (name, str(lnk))
        _NAMES.clear()
        _NAMES.extend(_INDEX.keys())
        logger.info("app_index_built", apps=len(_INDEX))


def refresh() -> None:
    """Force rebuild (e.g. after installing a new app)."""
    global _INDEXED
    with _LOCK:
        _INDEX.clear()
        _INDEXED = False
    _build_index()


def find_app(query: str) -> Optional[Tuple[str, str]]:
    """Resolve a spoken app name to (display_name, lnk_path)."""
    _build_index()
    q = _norm(query)
    if not q:
        return None

    # Nickname alias
    q = ALIASES.get(q, q)

    # Exact match
    if q in _INDEX:
        return _INDEX[q]

    # Substring: query inside name or name inside query
    candidates = [n for n in _NAMES if q in n or n in q]
    if candidates:
        # prefer shortest (most specific) name
        best = min(candidates, key=len)
        return _INDEX[best]

    # Fuzzy match
    match = difflib.get_close_matches(q, _NAMES, n=1, cutoff=0.72)
    if match:
        return _INDEX[match[0]]

    # URI protocol fallback for Store apps (returned as pseudo-path "uri:...")
    for key, uri in URI_PROTOCOLS.items():
        if q == key or q in key or key in q:
            return (key.title(), f"uri:{uri}")

    return None


# Common nicknames -> canonical shortcut names
ALIASES = {
    "vscode": "visual studio code",
    "vs code": "visual studio code",
    "code": "visual studio code",
    "cursor": "cursor",
    "windsurf": "windsurf",
    "docker": "docker desktop",
    "postman": "postman",
    "insomnia": "insomnia",
    "dbeaver": "dbeaver",
    "obsidian": "obsidian",
    "notion": "notion",
    "figma": "figma",
    "edge": "microsoft edge",
    "ie": "internet explorer",
    "bloco de notas": "notepad",
    "calculadora": "calculator",
    "prompt": "command prompt",
    "terminal": "windows terminal",
    "git": "git bash",
    "loja": "microsoft store",
    "store": "microsoft store",
    "painel": "control panel",
    "gerenciador de tarefas": "task manager",
    "explorador": "file explorer",
    "arquivos": "file explorer",
    "este pc": "file explorer",
    "meu computador": "file explorer",
    "config": "settings",
    "configuracoes": "settings",
    "editor": "notepad",
    "word": "word",
    "excel": "excel",
    "powerpoint": "powerpoint",
    "onedrive": "onedrive",
    "steam": "steam",
}

# URI protocols for Store/UWP apps that don't appear as .lnk shortcuts
URI_PROTOCOLS = {
    "spotify": "spotify:",
    "discord": "discord:",
    "whatsapp": "whatsapp:",
    "telegram": "tg:",
    "teams": "msteams:",
    "zoom": "zoommtg:",
    "obs": "obs:",
    "epic games": "com.epicgames.launcher://",
}


def open_app(query: str) -> Tuple[bool, str]:
    """Find and launch an app by spoken name. Returns (ok, message)."""
    found = find_app(query)
    if found:
        name, lnk = found
        if lnk.startswith("uri:"):
            try:
                os.startfile(lnk[4:])
                return True, f"Abrindo {name}."
            except Exception as e:
                logger.warning("uri_launch_failed", uri=lnk, error=str(e))
                return False, f"Não consegui abrir {name}."
        try:
            os.startfile(lnk)
            return True, f"Abrindo {name}."
        except Exception as e:
            logger.warning("app_launch_failed", app=name, lnk=lnk, error=str(e))
            return False, f"Achei {name} mas não consegui abrir."

    return False, f"Não achei nenhum programa chamado '{query}'."
