"""Ollama Local LLM Client for Winny (Phase 9: Offline Mode).

Provides:
- Seamless local inference via Ollama (http://127.0.0.1:11434/v1)
- Identical `stream(...) -> AsyncIterator[LLMEvent]` interface as ClaudeClient and OpenAICompatibleClient
- Health checking and connectivity detection for the local Ollama daemon
- Model inspection (/api/tags) and pull capabilities
- Deterministic mock support for offline unit tests (WINNY_MOCK_LLM=1)
"""

import asyncio
import json
import os
from typing import Any, AsyncIterator, Callable, Dict, List, Optional
import httpx
import structlog
from openai import AsyncOpenAI

from llm.base import LLMEvent, ToolDefinition
from llm.openai_compatible import OpenAICompatibleClient

logger = structlog.get_logger("winny.llm.ollama")

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_MODEL = "llama3.2:3b"


class OllamaClient(OpenAICompatibleClient):
    """Client for local Ollama instances supporting tool use and streaming."""

    def __init__(
        self,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        api_key: str = "ollama",
        timeout: float = 60.0,
    ):
        # Normalize base URL
        clean_base = base_url.rstrip("/")
        self.raw_base_url = clean_base
        v1_url = f"{clean_base}/v1" if not clean_base.endswith("/v1") else clean_base

        super().__init__(base_url=v1_url, api_key=api_key)
        self.timeout = timeout
        self.client = AsyncOpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=self.timeout,
        )

    # -------------------------------------------------------------------------
    # Health and Model Management
    # -------------------------------------------------------------------------

    async def is_available(self, timeout: float = 1.0) -> bool:
        """Check if local Ollama daemon is reachable and responding."""
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            return True

        url = f"{self.raw_base_url}/api/version"
        try:
            async with httpx.AsyncClient(timeout=timeout) as http:
                resp = await http.get(url)
                return resp.status_code == 200
        except Exception as e:
            logger.debug("ollama_health_check_failed", url=url, error=str(e))
            return False

    def is_available_sync(self, timeout: float = 0.8) -> bool:
        """Synchronously check if Ollama daemon is active (useful in fast routing)."""
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            return True

        import urllib.request
        url = f"{self.raw_base_url}/api/version"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Winny-Sidecar"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status == 200
        except Exception:
            return False

    async def list_models(self, timeout: float = 2.0) -> List[str]:
        """List model tags currently installed in local Ollama daemon."""
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            return ["llama3.2:3b", "qwen2.5:7b-instruct", "qwen3:4b"]

        url = f"{self.raw_base_url}/api/tags"
        try:
            async with httpx.AsyncClient(timeout=timeout) as http:
                resp = await http.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except Exception as e:
            logger.warning("ollama_list_models_failed", error=str(e))
        return []

    async def has_model(self, model_name: str) -> bool:
        """Check if a specific model is already downloaded locally."""
        installed = await self.list_models()
        target = model_name.strip().lower()
        return any(
            target == m.lower() or target in m.lower() or m.lower().startswith(target)
            for m in installed
        )

    async def pull_model(
        self,
        model_name: str,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> bool:
        """Pull a model into Ollama with streaming progress updates."""
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            if on_progress:
                on_progress({"status": "downloading", "completed": 100, "total": 100})
            return True

        url = f"{self.raw_base_url}/api/pull"
        try:
            async with httpx.AsyncClient(timeout=600.0) as http:
                async with http.stream("POST", url, json={"name": model_name}) as resp:
                    if resp.status_code != 200:
                        logger.error("ollama_pull_status_error", status=resp.status_code)
                        return False

                    async for line in resp.aiter_lines():
                        if not line or not line.strip():
                            continue
                        try:
                            payload = json.loads(line)
                            if on_progress:
                                on_progress(payload)
                        except Exception:
                            pass
            return True
        except Exception as e:
            logger.error("ollama_pull_failed", model=model_name, error=str(e))
            return False

    # -------------------------------------------------------------------------
    # Streaming Inference with Tool Calling
    # -------------------------------------------------------------------------

    async def stream(
        self,
        model: str,
        system_prompt: str,
        tools: List[ToolDefinition],
        messages: List[Dict[str, Any]],
    ) -> AsyncIterator[LLMEvent]:
        """Stream chat completions from local Ollama model with tool calling."""
        # Check mock environment
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            user_text = ""
            for m in reversed(messages):
                if m.get("role") == "user":
                    content = m.get("content")
                    if isinstance(content, str):
                        user_text = content.lower()
                    elif isinstance(content, list):
                        for b in content:
                            if isinstance(b, dict) and b.get("type") == "text":
                                user_text = b.get("text", "").lower()
                    break

            # If user asks to open Notepad, emit tool_use open_app
            if "notepad" in user_text and ("open" in user_text or "launch" in user_text):
                yield LLMEvent(
                    type="tool_use",
                    tool_id="mock-ollama-tool-notepad-1",
                    tool_name="open_app",
                    tool_input={"app_name": "notepad"},
                )
                yield LLMEvent(type="message_done")
                return

            # Default offline mock response
            yield LLMEvent(
                type="text_delta",
                text="[Offline Mode via Ollama] Winny is ready to help you with local tasks! ✨",
            )
            yield LLMEvent(type="message_done")
            return

        # Forward to OpenAI-compatible client implementation
        async for ev in super().stream(
            model=model,
            system_prompt=system_prompt,
            tools=tools,
            messages=messages,
        ):
            yield ev
