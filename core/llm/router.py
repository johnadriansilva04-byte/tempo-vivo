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
from llm.base import ToolDefinition

logger = structlog.get_logger("winny.llm.router")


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
