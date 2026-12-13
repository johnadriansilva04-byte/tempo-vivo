"""LLM Client Factory for Winny.

Instantiates either ClaudeClient, OpenAICompatibleClient (for 9Router, Groq, etc.),
or OllamaClient (for local offline mode) based on the settings in winny.toml.
"""

import os
from typing import Optional
import structlog
from config import WinnyConfig
from llm.claude import ClaudeClient
from llm.ollama import OllamaClient, DEFAULT_OLLAMA_BASE_URL
from llm.openai_compatible import OpenAICompatibleClient

logger = structlog.get_logger("winny.llm.factory")


def create_ollama_client(config: Optional[WinnyConfig] = None) -> OllamaClient:
    """Instantiate the dedicated local Ollama client."""
    cfg = config or WinnyConfig.load()
    base_url = getattr(cfg.llm, "ollama_base_url", None) or DEFAULT_OLLAMA_BASE_URL
    return OllamaClient(base_url=base_url)


def create_llm_client(config: Optional[WinnyConfig] = None):
    cfg = config or WinnyConfig.load()
    provider = cfg.llm.provider.lower().strip()

    if cfg.llm.local_only or provider == "ollama":
        logger.info("creating_ollama_client", base_url=getattr(cfg.llm, "ollama_base_url", DEFAULT_OLLAMA_BASE_URL))
        return create_ollama_client(cfg)

    if provider in ("9router", "openai-compatible", "openai", "groq", "openrouter", "cloudflare", "gemini"):
        from llm.fallback import FALLBACK_PROVIDERS

        # Providers with a fixed public endpoint ignore cfg.llm.base_url
        # (which may hold another provider's URL, e.g. Cloudflare's).
        provider_base = FALLBACK_PROVIDERS.get(provider, {}).get("base_url") or None
        base_url = provider_base or cfg.llm.base_url
        if not base_url:
            if provider == "cloudflare":
                account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
                base_url = (
                    f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1"
                    if account_id
                    else None
                )
            elif provider == "9router":
                base_url = "http://127.0.0.1:20128/v1"
            elif provider == "groq":
                base_url = "https://api.groq.com/openai/v1"
            else:
                base_url = "http://127.0.0.1:20128/v1"

        if provider == "cloudflare" and not base_url:
            logger.warning(
                "cloudflare_not_configured",
                hint="Set llm.base_url or CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_KEY",
            )

        api_key = cfg.llm.api_key or cfg.get_api_key(provider)
        logger.info("creating_openai_compatible_client", provider=provider, base_url=base_url)
        primary = OpenAICompatibleClient(base_url=base_url, api_key=api_key)

        # Optional fallback chain: if the primary provider fails before
        # emitting content (bad key, quota exhausted, 5xx), the next
        # configured provider with a stored API key takes over.
        from llm.fallback import FALLBACK_PROVIDERS, FallbackLLMClient, ProviderSlot

        # Primary slot models: spec providers carry their own model names;
        # legacy providers (cloudflare primary) use cfg.llm.fast/smart.
        primary_spec = FALLBACK_PROVIDERS.get(provider)
        primary_fast = primary_spec["model"] if primary_spec else cfg.llm.fast
        primary_smart = primary_spec["model"] if primary_spec else cfg.llm.smart
        slots = [
            ProviderSlot(
                name=provider,
                client=primary,
                fast_model=primary_fast,
                smart_model=primary_smart,
            )
        ]
        for fb_name in getattr(cfg.llm, "fallbacks", []) or []:
            fb_key = ""
            spec = FALLBACK_PROVIDERS.get(fb_name.strip().lower())
            if not spec:
                logger.warning("llm_fallback_unknown_provider", provider=fb_name)
                continue
            fb_base = spec["base_url"]
            if spec.get("base_url_from_cfg"):
                fb_base = cfg.llm.base_url or fb_base
            if not fb_base:
                logger.info("llm_fallback_skipped_no_base_url", provider=fb_name)
                continue
            fb_key = cfg.get_api_key(spec["key_service"])
            if not fb_key:
                logger.info(
                    "llm_fallback_skipped_no_key",
                    provider=fb_name,
                    key_service=spec["key_service"],
                )
                continue
            slots.append(
                ProviderSlot(
                    name=fb_name.strip().lower(),
                    client=OpenAICompatibleClient(base_url=fb_base, api_key=fb_key),
                    fast_model=spec["model"],
                    smart_model=spec["model"],
                )
            )

        if len(slots) > 1:
            logger.info(
                "creating_fallback_llm_client",
                chain=[s.name for s in slots],
            )
            return FallbackLLMClient(slots, smart_marker=cfg.llm.smart)
        return primary

    logger.info("creating_claude_client")
    return ClaudeClient(api_key=cfg.get_api_key("anthropic"))
