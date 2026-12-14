"""LLM Router for picking models, checking connectivity, and routing to Ollama when offline (Phase 9).

Features:
- Fast vs Smart model routing based on query complexity heuristics
- Automatic connectivity health check (socket probe to 1.1.1.1:53 with TTL caching)
- Seamless offline mode routing to local Ollama when disconnected or on API failures
- Support for "Local only" manual toggle
- Tool scoping: Offline mode restricts available tools to Tier 0 (read-only) and Tier 1 (safe actions)
"""

from dataclasses import dataclass
import os
import re
import socket
import time
from typing import Any, List, Optional
import structlog
from config import WinnyConfig

logger = structlog.get_logger("winny.llm.router")

_ACCENTS = str.maketrans({
    "á": "a", "à": "a", "â": "a", "ã": "a", "ä": "a",
    "é": "e", "ê": "e", "ë": "e", "í": "i", "î": "i", "ï": "i",
    "ó": "o", "ô": "o", "õ": "o", "ö": "o", "ú": "u", "û": "u", "ü": "u",
    "ç": "c", "ñ": "n",
})


def _norm(text: str) -> str:
    return (text or "").lower().translate(_ACCENTS)


# Tools the model always sees: everyday actions plus anything needed to
# answer or to recover when the user's intent is vague.
CORE_TOOL_NAMES = (
    "get_time", "list_directory", "open_path", "open_app", "open_url",
    "open_url_default_browser", "web_search", "system_stats", "get_volume",
    "set_volume", "adjust_volume", "mute_volume", "media_play_pause",
    "media_next", "media_prev", "save_screenshot", "capture_screen",
    "get_active_window", "type_into_active_window", "press_hotkey",
    "get_clipboard", "set_clipboard", "remember", "recall", "set_reminder",
    "set_timer", "notify", "create_folder", "write_file", "read_file",
    "search_files", "close_app", "focus_app",
)

_FILE_TOOLS = (
    "search_files", "read_file", "file_info", "create_folder", "write_file",
    "append_file", "copy_path", "move_path", "rename_path", "delete_path",
    "open_path", "list_directory", "zip_path", "unzip_path", "organize_downloads",
)
_MEMORY_TOOLS = ("remember", "forget", "recall", "create_note", "search_notes")
_REMINDER_TOOLS = ("set_reminder", "set_timer", "list_reminders", "cancel_reminder")
_WEB_TOOLS = ("open_url", "open_url_default_browser", "web_search", "fetch_page")
_WINDOW_TOOLS = (
    "get_active_window", "type_into_active_window", "press_hotkey",
    "search_in_active_browser", "find_and_click_control", "capture_active_window",
)
_MEDIA_TOOLS = ("media_play_pause", "media_next", "media_prev", "media_stop")
_SCREEN_TOOLS = ("save_screenshot", "capture_screen", "vision_click", "vision_type", "vision_scroll")
_APP_TOOLS = ("open_app", "close_app", "focus_app", "list_running_apps")
_SHELL_TOOLS = ("run_powershell", "run_cmd")
_RULE_TOOLS = ("create_file_rule", "list_file_rules", "delete_file_rule")
_SYSTEM_TOOLS = ("system_stats", "get_volume", "set_volume", "adjust_volume", "mute_volume", "lock_pc", "open_settings_page", "notify")
_SETTINGS_TOOLS = ("open_settings_page", "get_autostart", "set_autostart")
_AUDIT_TOOLS = ("view_audit_log", "undo_action")

TOOL_KEYWORDS = {
    "arquivo": _FILE_TOOLS, "arquivos": _FILE_TOOLS, "pasta": _FILE_TOOLS,
    "download": _FILE_TOOLS + ("organize_downloads",), "documento": _FILE_TOOLS,
    "pdf": _FILE_TOOLS, "zip": ("zip_path", "unzip_path"),
    "compacta": ("zip_path", "unzip_path"), "descompacta": ("unzip_path",),
    "web": _WEB_TOOLS, "site": _WEB_TOOLS, "pagina": _WEB_TOOLS,
    "pesquisa": ("web_search", "fetch_page"), "busca": ("web_search", "fetch_page"),
    "internet": _WEB_TOOLS, "noticia": _WEB_TOOLS,
    "musica": _MEDIA_TOOLS + ("open_url",), "video": _MEDIA_TOOLS + ("open_url",),
    "pausa": _MEDIA_TOOLS, "faixa": _MEDIA_TOOLS, "play": _MEDIA_TOOLS,
    "print": _SCREEN_TOOLS, "tela": _SCREEN_TOOLS, "screenshot": _SCREEN_TOOLS,
    "janela": _WINDOW_TOOLS, "digita": _WINDOW_TOOLS, "atalho": _WINDOW_TOOLS,
    "clica": _WINDOW_TOOLS, "tecla": _WINDOW_TOOLS,
    "lembra": _MEMORY_TOOLS, "memoria": _MEMORY_TOOLS, "nota": _MEMORY_TOOLS,
    "lembrete": _REMINDER_TOOLS, "timer": _REMINDER_TOOLS, "alarme": _REMINDER_TOOLS,
    "cpu": _SYSTEM_TOOLS, "ram": _SYSTEM_TOOLS, "disco": _SYSTEM_TOOLS,
    "bateria": _SYSTEM_TOOLS, "desempenho": _SYSTEM_TOOLS, "status": _SYSTEM_TOOLS,
    "shell": _SHELL_TOOLS, "powershell": _SHELL_TOOLS, "cmd": _SHELL_TOOLS,
    "script": _SHELL_TOOLS, "comando": _SHELL_TOOLS,
    "configuracoes": _SETTINGS_TOOLS, "settings": _SETTINGS_TOOLS,
    "bluetooth": _SETTINGS_TOOLS, "autostart": _SETTINGS_TOOLS,
    "desfaz": _AUDIT_TOOLS, "undo": _AUDIT_TOOLS, "auditoria": _AUDIT_TOOLS,
    "clima": ("get_weather", "get_morning_briefing"), "briefing": ("get_morning_briefing",),
    "tempo": ("get_weather",), "temperatura": ("get_weather",), "chuva": ("get_weather",),
    "chover": ("get_weather",), "chovera": ("get_weather",), "previsao": ("get_weather",),
    "artigo": ("search_papers",), "artigos": ("search_papers",), "paper": ("search_papers",),
    "papers": ("search_papers",), "cientifico": ("search_papers",), "cientifica": ("search_papers",),
    "ciencia": ("search_papers", "web_search"), "pesquise": ("search_papers", "web_search"),
    "estudo": ("search_papers",), "estudos": ("search_papers",), "literatura": ("search_papers",),
    "terremoto": ("get_earthquakes",), "terremotos": ("get_earthquakes",), "sismo": ("get_earthquakes",),
    "sismos": ("get_earthquakes",), "abalo": ("get_earthquakes",),
    "iss": ("get_iss_location",), "estacao espacial": ("get_iss_location",),
    "espaco": ("get_iss_location", "get_space_weather"), "espacial": ("get_iss_location", "get_space_weather"),
    "solar": ("get_space_weather",), "aurora": ("get_space_weather",), "kp": ("get_space_weather",),
    "converte": ("convert_units",), "converter": ("convert_units",), "unidade": ("convert_units",),
    "milhas": ("convert_units",), "celsius": ("convert_units",), "fahrenheit": ("convert_units",),
    "calcula": ("calculate",), "calcular": ("calculate",), "raiz": ("calculate",),
    "regra": _RULE_TOOLS, "monitorar": _RULE_TOOLS,
    "app": _APP_TOOLS, "programa": _APP_TOOLS, "fecha": _APP_TOOLS,
    "focar": _APP_TOOLS, "spotify": _APP_TOOLS,
}


@dataclass
class RouteDecision:
    """Routing decision specifying target model, provider, and offline status."""
    model: str
    provider: str  # "cloud" or "ollama"
    is_offline: bool
    reason: str


class LLMRouter:
    def __init__(self, config: Optional[WinnyConfig] = None):
        self.config = config or WinnyConfig.load()
        self.force_local = self.config.llm.local_only
        self._cached_connected: Optional[bool] = None
        self._last_connectivity_check: float = 0.0
        self._cache_ttl_seconds: float = 5.0

    # -------------------------------------------------------------------------
    # Connectivity & Offline Detection
    # -------------------------------------------------------------------------

    def set_force_local(self, enabled: bool) -> None:
        """Toggle manual 'Local only' mode forcing all requests to Ollama."""
        self.force_local = enabled
        logger.info("llm_force_local_set", enabled=enabled)

    def is_connected(self, timeout: float = 0.8) -> bool:
        """Check whether internet connectivity is active with caching.

        Uses a lightweight DNS probe to 1.1.1.1:53 or 8.8.8.8:53.
        Respects environment overrides for testing:
        - WINNY_FORCE_OFFLINE=1 -> returns False
        """
        # Testing overrides
        if os.environ.get("WINNY_FORCE_OFFLINE") == "1":
            return False

        now = time.time()
        if self._cached_connected is not None and (now - self._last_connectivity_check < self._cache_ttl_seconds):
            return self._cached_connected

        # If running in mock test mode without force_offline, treat as connected
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            self._cached_connected = True
            self._last_connectivity_check = now
            return True

        # Perform fast socket connection probe to public DNS resolver
        connected = False
        for host, port in [("1.1.1.1", 53), ("8.8.8.8", 53)]:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(timeout)
                s.connect((host, port))
                s.close()
                connected = True
                break
            except Exception:
                continue

        self._cached_connected = connected
        self._last_connectivity_check = now
        return connected

    # -------------------------------------------------------------------------
    # Routing Logic
    # -------------------------------------------------------------------------

    def route(self, text: str, force_offline: bool = False) -> RouteDecision:
        """Determine target model, provider, and offline state for a query."""
        # 1. Check if user configured local-only or manually forced local
        if self.force_local or self.config.llm.local_only:
            return RouteDecision(
                model=self.config.llm.local,
                provider="ollama",
                is_offline=True,
                reason="local_only_enabled",
            )

        # 2. Check connectivity / force_offline
        if force_offline or not self.is_connected():
            logger.info("routing_to_offline_ollama", reason="no_connectivity")
            return RouteDecision(
                model=self.config.llm.local,
                provider="ollama",
                is_offline=True,
                reason="network_offline",
            )

        # 3. Online routing: Fast vs Smart model
        text_clean = text.strip().lower()

        smart_triggers = [
            r"\band\s+then\b",
            r"\bafter\s+that\b",
            r"\bfirst\b.*\bthen\b",
            r"\bcode\b",
            r"\bscript\b",
            r"\bdebug\b",
            r"\banalyze\b",
            r"\bsummarize\b",
            r"\bcompare\b",
            r"\bexplain\b",
            r"\bwhy\b",
            r"\bsearch\s+for\s+content\b",
        ]

        for pattern in smart_triggers:
            if re.search(pattern, text_clean):
                return RouteDecision(
                    model=self.config.llm.smart,
                    provider="cloud",
                    is_offline=False,
                    reason="smart_complexity_match",
                )

        if len(text_clean) > 120:
            return RouteDecision(
                model=self.config.llm.smart,
                provider="cloud",
                is_offline=False,
                reason="smart_length_escalation",
            )

        return RouteDecision(
            model=self.config.llm.fast,
            provider="cloud",
            is_offline=False,
            reason="fast_default",
        )

    def pick(self, text: str) -> str:
        """Backward-compatible model string picker."""
        return self.route(text).model

    def get_offline_fallback(self, reason: str = "api_error") -> RouteDecision:
        """Construct an immediate fallback decision to local Ollama on runtime error."""
        logger.warning("fallback_to_local_ollama", reason=reason)
        return RouteDecision(
            model=self.config.llm.local,
            provider="ollama",
            is_offline=True,
            reason=f"fallback_{reason}",
        )

    # -------------------------------------------------------------------------
    # Tool Filtering for Offline Mode
    # -------------------------------------------------------------------------

    @staticmethod
    def select_tools_for_text(tools: List[Any], text: str, max_tools: int = 40) -> List[Any]:
        """Trim the tool list to a core set plus tools relevant to the request.

        Cloudflare's llama can lose the plot with ~55 tool definitions. Sending
        a focused list improves tool-call accuracy; the orchestrator retries
        with the full list if the model still refuses.
        """
        if len(tools) <= max_tools:
            return tools

        by_name = {getattr(t, "name", ""): t for t in tools}
        selected: List[Any] = []
        seen = set()

        def add(name: str) -> None:
            tool = by_name.get(name)
            if tool is not None and name not in seen:
                seen.add(name)
                selected.append(tool)

        for name in CORE_TOOL_NAMES:
            add(name)

        normalized = _norm(text)
        for keyword, names in TOOL_KEYWORDS.items():
            if keyword in normalized:
                for name in names:
                    add(name)

        if not selected:
            return tools
        logger.debug("tools_selected_for_text", total=len(tools), selected=len(selected))
        return selected

    @staticmethod
    def filter_tools_for_offline(tools: List[Any]) -> List[Any]:
        """Restrict tools to Tier 0 (read-only) and Tier 1 (safe actions) in Offline mode.

        Tier 2 (destructive, process termination, arbitrary shell scripts) are
        filtered out for safety when using smaller local models.
        """
        allowed = []
        for t in tools:
            tier = getattr(t, "tier", None)
            if tier is None and isinstance(t, dict):
                tier = t.get("tier") or t.get("function", {}).get("tier")
            if tier in ("T0", "T1"):
                allowed.append(t)
        logger.debug(
            "tools_filtered_for_offline",
            original_count=len(tools),
            allowed_count=len(allowed),
        )
        return allowed
