"""Real-API smoke test for the two-call tool loop (BUG 1).

Run on the Windows machine, where the Cloudflare key is configured:

    cd core
    uv run python scripts/verify_tool_calling.py

Exit code 0 means: first call returned a tool call AND the follow-up call
accepted the tool result and produced a final text answer.
"""

import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import WinnyConfig
from llm.base import ToolDefinition
from llm.factory import create_llm_client


TOOLS = [
    ToolDefinition(
        name="get_time",
        description="Return the current local time.",
        input_schema={"type": "object", "properties": {}},
        tier="T0",
    )
]

SYSTEM = (
    "Você é a Pracinha. Quando o usuário perguntar as horas, chame a ferramenta "
    "get_time. Nunca diga que não há ferramenta."
)


async def _collect(client, model, messages):
    events = []
    async for ev in client.stream(
        model=model,
        system_prompt=SYSTEM,
        tools=TOOLS,
        messages=messages,
    ):
        events.append(ev)
    return events


async def main() -> int:
    cfg = WinnyConfig.load()
    client = create_llm_client(cfg)
    model = cfg.llm.fast

    print(f"provider={cfg.llm.provider} model={model}")

    first = await _collect(client, model, [{"role": "user", "content": "Que horas são?"}])
    errors = [e for e in first if e.type == "error"]
    tool_calls = [e for e in first if e.type == "tool_use"]
    if errors:
        print("ERRO na 1ª chamada:", errors[0].error)
        return 1
    if not tool_calls:
        print("FALHA: o modelo não chamou get_time.")
        return 1

    call = tool_calls[0]
    print(f"1ª chamada OK: tool={call.tool_name} id={call.tool_id}")

    messages = [
        {"role": "user", "content": "Que horas são?"},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": call.tool_id,
                    "name": call.tool_name,
                    "input": call.tool_input or {},
                }
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": call.tool_id,
                    "content": '{"ok": true, "data": {"time": "10:30"}}',
                }
            ],
        },
    ]

    second = await _collect(client, model, messages)
    errors = [e for e in second if e.type == "error"]
    text = "".join(e.text for e in second if e.type == "text_delta").strip()
    if errors:
        print("ERRO na 2ª chamada:", errors[0].error)
        return 1
    if not text:
        print("FALHA: a 2ª chamada não devolveu texto.")
        return 1

    print("2ª chamada OK:", text[:300])
    print("RESULTADO: tool calling em duas chamadas funcionando.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
