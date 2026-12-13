"""LLM fallback chain — tries providers in order until one answers.

Wraps several OpenAI-compatible clients behind the same
`stream(...) -> AsyncIterator[LLMEvent]` interface the orchestrator uses.
A provider is skipped when it fails BEFORE emitting any content
(401, 429 quota, 5xx, timeout). Once text/tool events have been emitted
the stream is committed and errors propagate normally.
"""

import asyncio
from typing import Any, AsyncIterator, Dict, List, NamedTuple, Optional
import structlog

from llm.base import LLMEvent, ToolDefinition

logger = structlog.get_logger("winny.llm.fallback")

# Provider specs for fallback brains. Keys are resolved via
# WinnyConfig.get_api_key(<key_service>) -> env var or Windows Credential
# Manager (service "pracinha", key "<key_service>_api_key").
FALLBACK_PROVIDERS: Dict[str, Dict[str, str]] = {
    "cloudflare": {
        # base_url is taken from cfg.llm.base_url (the account URL lives in
        # pracinha.toml); model/key_service are fixed here.
        "base_url": "",
        "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "key_service": "cloudflare",
        "base_url_from_cfg": "true",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "key_service": "groq",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-2.5-flash",
        "key_service": "gemini",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "key_service": "openrouter",
    },
}

PER_PROVIDER_TIMEOUT_S = 35.0


class ProviderSlot(NamedTuple):
    name: str
    client: Any
    fast_model: str
    smart_model: str


class FallbackLLMClient:
    """Streams from the first healthy provider in the chain."""

    def __init__(self, providers: List[ProviderSlot], smart_marker: str = ""):
        self.providers = providers
        self.smart_marker = smart_marker

    def _model_for(self, slot: ProviderSlot, requested_model: str) -> str:
        # The orchestrator/router picks "fast" vs "smart" using the primary
        # provider's model names; translate that choice per provider.
        if self.smart_marker and requested_model == self.smart_marker:
            return slot.smart_model
        return slot.fast_model

    async def stream(
        self,
        model: str,
        system_prompt: str,
        tools: List[ToolDefinition],
        messages: List[Dict[str, Any]],
        max_tokens: int = 2048,
    ) -> AsyncIterator[LLMEvent]:
        last_error = "no provider available"

        for slot in self.providers:
            emitted = False
            provider_model = self._model_for(slot, model)
            agen = slot.client.stream(
                model=provider_model,
                system_prompt=system_prompt,
                tools=tools,
                messages=messages,
                max_tokens=max_tokens,
            )
            try:
                ait = agen.__aiter__()
                while True:
                    try:
                        ev = await asyncio.wait_for(
                            ait.__anext__(), timeout=PER_PROVIDER_TIMEOUT_S
                        )
                    except StopAsyncIteration:
                        return
                    except asyncio.TimeoutError:
                        raise TimeoutError(f"{slot.name} timeout")

                    if ev.type == "error" and not emitted:
                        last_error = ev.error or "provider error"
                        logger.warning(
                            "llm_fallback_provider_failed",
                            provider=slot.name,
                            error=last_error,
                        )
                        break

                    emitted = True
                    yield ev
                    if ev.type == "message_done":
                        return
                # Pre-content failure -> close this stream and try next.
                try:
                    await agen.aclose()
                except Exception:
                    pass
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    "llm_fallback_provider_exception",
                    provider=slot.name,
                    error=last_error,
                )
                continue

        yield LLMEvent(
            type="error",
            error=f"Todos os cérebros falharam. Último erro: {last_error}",
        )
