"""Claude API client using the official Anthropic Python SDK.

Supports streaming responses, prompt caching, and tool execution.
"""

import os
from typing import Any, AsyncIterator, Dict, List, Optional
import structlog
from anthropic import AsyncAnthropic

from llm.base import LLMEvent, ToolDefinition

logger = structlog.get_logger("winny.llm.claude")


class ClaudeClient:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self._client: Optional[AsyncAnthropic] = None
        if self.api_key:
            self._client = AsyncAnthropic(api_key=self.api_key)

    @property
    def is_available(self) -> bool:
        return bool(self._client or os.environ.get("WINNY_MOCK_LLM"))

    async def stream(
        self,
        model: str,
        system_prompt: str,
        tools: List[ToolDefinition],
        messages: List[Dict[str, Any]],
        max_tokens: int = 2048,
    ) -> AsyncIterator[LLMEvent]:
        """Stream response and tool calls from Claude."""
        # Check for mock mode in tests
        if os.environ.get("WINNY_MOCK_LLM") == "1":
            async for ev in self._mock_stream(messages, tools):
                yield ev
            return

        if not self._client:
            yield LLMEvent(
                type="error",
                error="Anthropic API key is not configured. Add it in winny.toml or via Windows Credential Manager.",
            )
            return

        # Prepare tools specification with prompt caching on the last tool
        formatted_tools = [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in tools
        ]
        if formatted_tools:
            # Enable ephemeral caching for the tool definitions
            formatted_tools[-1]["cache_control"] = {"type": "ephemeral"}

        # System prompt with prompt caching
        system_blocks = [
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ]

        try:
            async with self._client.messages.stream(
                model=model,
                max_tokens=max_tokens,
                system=system_blocks,
                messages=messages,
                tools=formatted_tools if formatted_tools else None,
            ) as stream:
                async for text in stream.text_stream:
                    yield LLMEvent(type="text_delta", text=text)

                final_msg = await stream.get_final_message()

                for block in final_msg.content:
                    if block.type == "tool_use":
                        yield LLMEvent(
                            type="tool_use",
                            tool_id=block.id,
                            tool_name=block.name,
                            tool_input=block.input,
                        )

                yield LLMEvent(type="message_done")

        except Exception as e:
            logger.error("claude_stream_error", error=str(e), model=model)
            yield LLMEvent(type="error", error=str(e))

    async def _mock_stream(
        self, messages: List[Dict[str, Any]], tools: List[ToolDefinition]
    ) -> AsyncIterator[LLMEvent]:
        """Deterministic mock stream for testing the agent loop without an API key."""
        last_msg = messages[-1] if messages else {}
        content = last_msg.get("content", "")

        # Check if the last turn was a tool result
        if isinstance(content, list) and any(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in content
        ):
            # The model reads the tool result and produces a final answer
            reply = "I checked your folder: here are your files!"
            for word in reply.split(" "):
                yield LLMEvent(type="text_delta", text=word + " ")
            yield LLMEvent(type="message_done")
            return

        # Handle user text intent
        text = content if isinstance(content, str) else ""
        text_lower = text.lower()

        if "download" in text_lower or "list" in text_lower:
            # Emit tool call for list_directory
            yield LLMEvent(
                type="tool_use",
                tool_id="mock-call-1",
                tool_name="list_directory",
                tool_input={"path": "downloads"},
            )
            yield LLMEvent(type="message_done")
        elif "time" in text_lower:
            # Emit tool call for get_time
            yield LLMEvent(
                type="tool_use",
                tool_id="mock-call-2",
                tool_name="get_time",
                tool_input={},
            )
            yield LLMEvent(type="message_done")
        else:
            reply = f"Hello! Winny is ready to help: {text}"
            for word in reply.split(" "):
                yield LLMEvent(type="text_delta", text=word + " ")
            yield LLMEvent(type="message_done")
