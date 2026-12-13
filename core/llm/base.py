"""Base definitions and interfaces for LLM providers."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional


@dataclass
class LLMEvent:
    type: Literal["text_delta", "tool_use", "message_done", "error"]
    text: Optional[str] = None
    tool_id: Optional[str] = None
    tool_name: Optional[str] = None
    tool_input: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


@dataclass
class ToolDefinition:
    name: str
    description: str
    input_schema: Dict[str, Any]
    tier: str = "T0"


@dataclass
class LLMMessage:
    role: Literal["user", "assistant"]
    content: Any  # str or list of content blocks
