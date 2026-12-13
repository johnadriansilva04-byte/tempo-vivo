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

    if provider in ("9router", "openai-compatible", "openai", "groq", "openrouter", "cloudflare"):
        base_url = cfg.llm.base_url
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
        return OpenAICompatibleClient(base_url=base_url, api_key=api_key)

    logger.info("creating_claude_client")
    return ClaudeClient(api_key=cfg.get_api_key("anthropic"))
