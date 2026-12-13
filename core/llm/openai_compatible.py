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
        # Set after the provider rejects the native tool-call history once, so
        # later turns skip the doomed request and go straight to flat text.
        self._flatten_tool_history = False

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

    @staticmethod
    def _has_tool_history(messages: List[Dict[str, Any]]) -> bool:
        """True when the conversation contains tool calls or tool results."""
        for msg in messages:
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") in ("tool_use", "tool_result"):
                        return True
        return False

    @staticmethod
    def _is_format_rejection(error: Exception) -> bool:
        """Detect an HTTP 400-style schema rejection from the provider."""
        status = getattr(error, "status_code", None)
        if status == 400:
            return True
        text = str(error).lower()
        return any(
            marker in text
            for marker in (
                "400",
                "invalid_request_error",
                "bad request",
                "must be a string",
                "content must",
                "tool_call_id",
            )
        )

    def _convert_messages(
        self,
        system_prompt: str,
        messages: List[Dict[str, Any]],
        flatten_tool_history: bool = False,
    ) -> List[Dict[str, Any]]:
        """Convert internal Anthropic-style messages to OpenAI chat format.

        Cloudflare Workers AI rejects ``content: null`` on assistant messages,
        so empty text is always serialized as ``""``. When
        ``flatten_tool_history`` is set, tool calls and tool results are folded
        into plain assistant/user text (no ``tool_calls`` / ``role: "tool"``)
        for providers that reject the native tool-call history format.
        """
        converted: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt}
        ]
        tool_names: Dict[str, str] = {}

        for msg in messages:
            role = msg.get("role")
            content = msg.get("content")

            if role == "user":
                if isinstance(content, str):
                    converted.append({"role": "user", "content": content})
                elif isinstance(content, list):
                    for block in content:
                        if not isinstance(block, dict):
                            continue
                        if block.get("type") == "tool_result":
                            result_text = str(block.get("content", ""))
                            if flatten_tool_history:
                                tool_name = tool_names.get(block.get("tool_use_id"), "desconhecida")
                                converted.append(
                                    {
                                        "role": "user",
                                        "content": f"[Resultado da ferramenta {tool_name}]: {result_text}",
                                    }
                                )
                            else:
                                converted.append(
                                    {
                                        "role": "tool",
                                        "tool_call_id": block.get("tool_use_id"),
                                        "content": result_text,
                                    }
                                )
                        elif block.get("type") == "text":
                            converted.append({"role": "user", "content": block.get("text", "")})
                elif content is not None:
                    converted.append({"role": "user", "content": str(content)})

            elif role == "assistant":
                if isinstance(content, str):
                    converted.append({"role": "assistant", "content": content})
                elif isinstance(content, list):
                    text_parts: List[str] = []
                    tool_calls: List[Dict[str, Any]] = []
                    for block in content:
                        if not isinstance(block, dict):
                            continue
                        if block.get("type") == "text":
                            text_parts.append(block.get("text", ""))
                        elif block.get("type") == "tool_use":
                            tool_id = block.get("id")
                            tool_name = block.get("name") or ""
                            if tool_id:
                                tool_names[tool_id] = tool_name
                            tool_calls.append(
                                {
                                    "id": tool_id,
                                    "type": "function",
                                    "function": {
                                        "name": tool_name,
                                        "arguments": json.dumps(block.get("input", {})),
                                    },
                                }
                            )

                    text = "".join(text_parts)
                    if flatten_tool_history and tool_calls:
                        names = ", ".join(tc["function"]["name"] for tc in tool_calls)
                        content_str = text or f"[Chamei a ferramenta: {names}]"
                        converted.append({"role": "assistant", "content": content_str})
                    else:
                        assistant_msg: Dict[str, Any] = {
                            "role": "assistant",
                            "content": text,
                        }
                        if tool_calls:
                            assistant_msg["tool_calls"] = tool_calls
                        converted.append(assistant_msg)
                elif content is not None:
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

        kwargs: Dict[str, Any] = {
            "model": model,
            "stream": True,
        }
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        if openai_tools:
            kwargs["tools"] = openai_tools

        # Some OpenAI-compatible providers (Cloudflare Workers AI among them)
        # reject the native tool-call history format. If the first request is
        # rejected before any text arrives, retry with the tool history folded
        # into plain text — tool calling itself keeps working.
        if self._flatten_tool_history:
            attempts = [True]
        elif self._has_tool_history(messages):
            attempts = [False, True]
        else:
            attempts = [False]

        for flatten in attempts:
            emitted_any = False
            try:
                kwargs["messages"] = self._convert_messages(
                    system_prompt, messages, flatten_tool_history=flatten
                )
                stream = await self.client.chat.completions.create(**kwargs)

                accumulated_tool_calls: Dict[int, Dict[str, Any]] = {}

                async for chunk in stream:
                    if not chunk.choices:
                        continue

                    delta = chunk.choices[0].delta

                    # Text delta
                    if delta.content:
                        emitted_any = True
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
                return

            except Exception as e:
                if not flatten and not emitted_any and self._is_format_rejection(e):
                    logger.warning(
                        "openai_compatible_tool_history_rejected_retrying_flat",
                        error=str(e),
                        model=model,
                    )
                    self._flatten_tool_history = True
                    continue
                logger.error("openai_compatible_stream_error", error=str(e), model=model)
                yield LLMEvent(type="error", error=str(e))
                return
