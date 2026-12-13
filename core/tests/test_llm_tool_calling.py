"""Regression tests for the Cloudflare tool-calling bug (BUG 1)."""

import asyncio

from config import LLMConfig, WinnyConfig
from llm.base import ToolDefinition
from llm.openai_compatible import OpenAICompatibleClient
from orchestrator import AgentOrchestrator

from fake_openai import FakeOpenAIServer


def _tool_only_assistant_message():
    return [
        {"role": "user", "content": "que horas são"},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "call_abc",
                    "name": "get_time",
                    "input": {},
                }
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "call_abc",
                    "content": '{"ok": true, "data": {"time": "10:30"}}',
                }
            ],
        },
    ]


def test_tool_only_assistant_message_uses_empty_string():
    client = OpenAICompatibleClient(base_url="http://127.0.0.1:9/v1", api_key="test")
    converted = client._convert_messages("sys", _tool_only_assistant_message())

    assistant = next(m for m in converted if m["role"] == "assistant")
    assert assistant["content"] == ""
    assert assistant["content"] is not None
    assert assistant["tool_calls"][0]["function"]["name"] == "get_time"


def test_flattened_history_uses_plain_user_text():
    client = OpenAICompatibleClient(base_url="http://127.0.0.1:9/v1", api_key="test")
    converted = client._convert_messages(
        "sys", _tool_only_assistant_message(), flatten_tool_history=True
    )

    assert all(m["role"] != "tool" for m in converted)
    assistant = next(m for m in converted if m["role"] == "assistant")
    assert assistant["content"] == "[Chamei a ferramenta: get_time]"
    assert "tool_calls" not in assistant
    assert "[Resultado da ferramenta get_time]" in converted[-1]["content"]


def test_stream_retries_flattened_when_provider_rejects_tool_role():
    server = FakeOpenAIServer(reject_tool_role=True)
    base_url = server.start()
    try:
        client = OpenAICompatibleClient(base_url=base_url, api_key="test")

        async def collect():
            events = []
            async for ev in client.stream(
                model="fake",
                system_prompt="sys",
                tools=[
                    ToolDefinition(
                        name="get_time",
                        description="current time",
                        input_schema={"type": "object", "properties": {}},
                    )
                ],
                messages=_tool_only_assistant_message(),
            ):
                events.append(ev)
            return events

        events = asyncio.run(collect())
        text = "".join(ev.text for ev in events if ev.type == "text_delta")
        assert "10:30" in text

        # First request used native tool history and was rejected, second was flat.
        assert any(
            any(m.get("role") == "tool" for m in req["messages"])
            for req in server.requests
        )
        assert any(
            any("[Resultado da ferramenta get_time]" in str(m.get("content")) for m in req["messages"])
            for req in server.requests
        )
        # The client remembers the provider quirk and skips the doomed request.
        assert client._flatten_tool_history is True
    finally:
        server.stop()


def test_orchestrator_completes_second_call_after_tool_result():
    server = FakeOpenAIServer(reject_tool_role=True)
    base_url = server.start()
    try:
        config = WinnyConfig(
            llm=LLMConfig(
                provider="cloudflare",
                base_url=base_url,
                api_key="test",
                fast="fake",
                smart="fake",
                max_steps=4,
            )
        )
        client = OpenAICompatibleClient(base_url=base_url, api_key="test")
        orchestrator = AgentOrchestrator(config=config, llm_client=client)
        orchestrator.router.is_connected = lambda *args, **kwargs: True

        events = []

        async def emit(msg):
            events.append(msg)

        reply = asyncio.run(
            orchestrator.handle_user_turn("Pracinha, que horas são?", source="test", emit=emit)
        )

        assert "10:30" in reply
        event_types = [e.get("type") for e in events]
        assert "tool_call" in event_types
        assert "tool_result" in event_types

        # Two chat completions at minimum: tool call, then final answer.
        assert len(server.requests) >= 2
        followup = server.requests[-1]["messages"]
        assert any(
            isinstance(m.get("content"), str)
            and "[Resultado da ferramenta get_time]" in m["content"]
            for m in followup
        )
    finally:
        server.stop()


def test_orchestrator_retries_when_model_refuses_to_call_tool():
    server = FakeOpenAIServer(reject_tool_role=True, refuse_first=True)
    base_url = server.start()
    try:
        config = WinnyConfig(
            llm=LLMConfig(
                provider="cloudflare",
                base_url=base_url,
                api_key="test",
                fast="fake",
                smart="fake",
                max_steps=5,
            )
        )
        client = OpenAICompatibleClient(base_url=base_url, api_key="test")
        orchestrator = AgentOrchestrator(config=config, llm_client=client)
        orchestrator.router.is_connected = lambda *args, **kwargs: True

        events = []

        async def emit(msg):
            events.append(msg)

        reply = asyncio.run(
            orchestrator.handle_user_turn("Pracinha, que horas são?", source="test", emit=emit)
        )

        assert "10:30" in reply
        spoken = "".join(
            e["payload"]["text"] for e in events if e.get("type") == "assistant_delta"
        )
        assert "Desculpe" not in spoken
        assert "não há comando" not in spoken
        assert any(
            "[SISTEMA:" in str(m.get("content"))
            for req in server.requests
            for m in req["messages"]
        )
    finally:
        server.stop()
