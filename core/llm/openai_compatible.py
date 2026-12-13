"""OpenAI-compatible LLM client for 9Router, Groq, Ollama, and OpenRouter.

Exposes the exact same `stream(...) -> AsyncIterator[LLMEvent]` interface
as ClaudeClient so the orchestrator can switch seamlessly between providers.
"""

import json
import os
from pathlib import Path
import sqlite3
from typing import Any, AsyncIterator, Dict, List, Optional
import structlog
from openai import AsyncOpenAI

from llm.base import LLMEvent, ToolDefinition

logger = structlog.get_logger("winny.llm.openai_compatible")


def auto_discover_9router_key() -> Optional[str]:
    """Attempt to read 9Router's local API key from its Roaming database."""
    try:
        db_path = Path.home() / "AppData" / "Roaming" / "9router" / "db" / "data.sqlite"
        if db_path.exists():
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            cur.execute("SELECT key FROM apiKeys LIMIT 1;")
            row = cur.fetchone()
            if row and row[0]:
                return row[0]
    except Exception as e:
        logger.debug("9router_key_autodiscovery_failed", error=str(e))
    return None


class OpenAICompatibleClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:20128/v1",
        api_key: Optional[str] = None,
    ):
        self.base_url = base_url
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")

        # Auto-discover 9Router key if connecting to local 9Router instance
        if not self.api_key and self.base_url and "20128" in self.base_url:
            self.api_key = auto_discover_9router_key()

        if not self.api_key:
            self.api_key = "dummy-local-key"

        self.client = AsyncOpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=30.0,
        )

    def _convert_tools(self, tools: List[ToolDefinition]) -> Optional[List[Dict[str, Any]]]:
        if not tools:
            return None

        converted = []
        for t in tools:
            converted.append(
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
            )
        return converted

    def _convert_messages(
        self, system_prompt: str, messages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        converted: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt}
        ]

        for msg in messages:
            role = msg.get("role")
            content = msg.get("content")

            if role == "user":
                if isinstance(content, str):
                    converted.append({"role": "user", "content": content})
                elif isinstance(content, list):
                    # Check for tool_result blocks (Anthropic format)
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "tool_result":
                            converted.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": block.get("tool_use_id"),
                                    "content": str(block.get("content", "")),
                                }
                            )
                        elif isinstance(block, dict) and block.get("type") == "text":
                            converted.append({"role": "user", "content": block.get("text", "")})
                else:
                    converted.append({"role": "user", "content": str(content)})

            elif role == "assistant":
                if isinstance(content, str):
                    converted.append({"role": "assistant", "content": content})
                elif isinstance(content, list):
                    # Check for tool_use blocks (Anthropic format)
                    text_parts = []
                    tool_calls = []
                    for block in content:
                        if isinstance(block, dict):
                            if block.get("type") == "text":
                                text_parts.append(block.get("text", ""))
                            elif block.get("type") == "tool_use":
                                tool_calls.append(
                                    {
                                        "id": block.get("id"),
                                        "type": "function",
                                        "function": {
                                            "name": block.get("name"),
                                            "arguments": json.dumps(block.get("input", {})),
                                        },
                                    }
                                )
                    assistant_msg: Dict[str, Any] = {
                        "role": "assistant",
                        "content": "".join(text_parts) if text_parts else None,
                    }
                    if tool_calls:
                        assistant_msg["tool_calls"] = tool_calls
                    converted.append(assistant_msg)
                else:
                    converted.append({"role": "assistant", "content": str(content)})

        return converted

    async def stream(
        self,
        model: str,
        system_prompt: str,
        tools: List[ToolDefinition],
        messages: List[Dict[str, Any]],
        max_tokens: int = 2048,
    ) -> AsyncIterator[LLMEvent]:
        """Stream completion from an OpenAI-compatible endpoint with tool call support."""
        # Support mock testing when WINNY_MOCK_LLM=1
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            from llm.claude import ClaudeClient
            mock_client = ClaudeClient()
            async for ev in mock_client._mock_stream(messages, tools):
                yield ev
            return

        openai_tools = self._convert_tools(tools)
        openai_messages = self._convert_messages(system_prompt, messages)

        try:
            kwargs: Dict[str, Any] = {
                "model": model,
                "messages": openai_messages,
                "stream": True,
            }
            if max_tokens:
                kwargs["max_tokens"] = max_tokens
            if openai_tools:
                kwargs["tools"] = openai_tools

            stream = await self.client.chat.completions.create(**kwargs)

            accumulated_tool_calls: Dict[int, Dict[str, Any]] = {}

            async for chunk in stream:
                if not chunk.choices:
                    continue

                delta = chunk.choices[0].delta

                # Text delta
                if delta.content:
                    yield LLMEvent(type="text_delta", text=delta.content)

                # Tool calls streaming chunks
                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in accumulated_tool_calls:
                            accumulated_tool_calls[idx] = {
                                "id": tc.id or "",
                                "name": "",
                                "arguments": "",
                            }
                        if tc.id:
                            accumulated_tool_calls[idx]["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                accumulated_tool_calls[idx]["name"] += tc.function.name
                            if tc.function.arguments:
                                accumulated_tool_calls[idx]["arguments"] += tc.function.arguments

            # Emit accumulated tool calls once stream completes
            for idx, tc in sorted(accumulated_tool_calls.items()):
                tool_id = tc["id"] or f"call_{idx}"
                tool_name = tc["name"]
                args_str = tc["arguments"] or "{}"
                try:
                    tool_input = json.loads(args_str)
                except Exception:
                    tool_input = {}

                yield LLMEvent(
                    type="tool_use",
                    tool_id=tool_id,
                    tool_name=tool_name,
                    tool_input=tool_input,
                )

            yield LLMEvent(type="message_done")

        except Exception as e:
            logger.error("openai_compatible_stream_error", error=str(e), model=model)
            yield LLMEvent(type="error", error=str(e))
