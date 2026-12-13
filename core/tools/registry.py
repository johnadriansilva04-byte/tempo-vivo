"""Tool registry and base tool abstractions for Winny.

Every tool has:
- A Pydantic input model
- Auto-generated JSON schema
- Assigned safety tier (T0, T1, T2, T3)
- Standardized return format: {"ok": bool, "data": Any, "error": str | None}
"""

import asyncio
from typing import Any, Callable, Dict, List, Optional, Type
from pydantic import BaseModel
import structlog
from llm.base import ToolDefinition

logger = structlog.get_logger("winny.tools.registry")


class BaseTool:
    name: str = ""
    description: str = ""
    tier: str = "T0"  # T0: Read-only, T1: Reversible, T2: Impactful, T3: Locked
    input_model: Type[BaseModel] = BaseModel

    def get_definition(self) -> ToolDefinition:
        """Generate Anthropic tool definition from Pydantic model schema."""
        schema = self.input_model.model_json_schema()
        # Clean schema for Anthropic API tool use
        input_schema = {
            "type": "object",
            "properties": schema.get("properties", {}),
            "required": schema.get("required", []),
        }
        return ToolDefinition(
            name=self.name,
            description=self.description,
            input_schema=input_schema,
            tier=self.tier,
        )

    async def run(self, **kwargs) -> Dict[str, Any]:
        """Execute the tool with validated kwargs."""
        raise NotImplementedError


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """Register a tool instance."""
        if not tool.name:
            raise ValueError(f"Tool {tool.__class__.__name__} must define a non-empty name")
        self._tools[tool.name] = tool
        logger.debug("tool_registered", name=tool.name, tier=tool.tier)

    def get(self, name: str) -> Optional[BaseTool]:
        """Retrieve a tool by name."""
        return self._tools.get(name)

    def list_tools(self) -> List[str]:
        """Return list of all registered tool names."""
        return list(self._tools.keys())

    def list_definitions(self) -> List[ToolDefinition]:
        """Return list of all tool definitions for LLM."""
        return [tool.get_definition() for tool in self._tools.values()]

    async def execute(self, name: str, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Validate input and execute the named tool."""
        tool = self.get(name)
        if not tool:
            return {
                "ok": False,
                "error": f"Tool '{name}' is not recognized. Available tools: {list(self._tools.keys())}",
                "data": None,
            }

        try:
            # Validate input against tool's Pydantic model
            validated = tool.input_model(**input_data)
            # Run in worker thread if blocking, or directly if async
            if asyncio.iscoroutinefunction(tool.run):
                result = await tool.run(**validated.model_dump())
            else:
                loop = asyncio.get_running_loop()
                result = await loop.run_in_executor(None, lambda: tool.run(**validated.model_dump()))

            return result
        except Exception as e:
            logger.error("tool_execution_failed", tool=name, error=str(e))
            return {
                "ok": False,
                "error": f"Execution error in {name}: {str(e)}",
                "data": None,
            }
