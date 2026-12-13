"""Minimal strict OpenAI-compatible server for exercising the tool loop.

It mimics the Cloudflare Workers AI quirks that broke the second call:
- rejects assistant messages whose ``content`` is null;
- optionally rejects the native ``role: "tool"`` history format.
"""

import json
import socket
import threading
import time
from typing import Any, Dict, List

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse


class FakeOpenAIServer:
    def __init__(self, reject_tool_role: bool = True, refuse_first: bool = False):
        self.reject_tool_role = reject_tool_role
        self.refuse_first = refuse_first
        self.refusal_sent = False
        self.requests: List[Dict[str, Any]] = []
        self.app = FastAPI()
        self._app_setup()

    def _app_setup(self) -> None:
        @self.app.post("/v1/chat/completions")
        async def completions(request: Request):
            body = await request.json()
            self.requests.append(body)
            messages = body.get("messages", [])

            for msg in messages:
                if msg.get("role") == "assistant" and msg.get("content") is None:
                    return JSONResponse(
                        status_code=400,
                        content={
                            "error": {
                                "message": "content must be a string, got null",
                                "type": "invalid_request_error",
                            }
                        },
                    )
                if self.reject_tool_role and msg.get("role") == "tool":
                    return JSONResponse(
                        status_code=400,
                        content={
                            "error": {
                                "message": "tool_call_id is not supported for this model",
                                "type": "invalid_request_error",
                            }
                        },
                    )

            has_tool_followup = any(
                msg.get("role") == "tool"
                or (
                    isinstance(msg.get("content"), str)
                    and "[Resultado da ferramenta" in msg["content"]
                )
                for msg in messages
            )

            nudge = any(
                isinstance(msg.get("content"), str) and "[SISTEMA:" in msg["content"]
                for msg in messages
            )

            if has_tool_followup:
                return self._text_stream("São 10:30, segunda-feira. Pode ir.")
            if self.refuse_first and not nudge and not self.refusal_sent:
                self.refusal_sent = True
                return self._text_stream(
                    "Desculpe, não há comando para essa solicitação."
                )
            return self._tool_call_stream()

        @self.app.get("/health")
        async def health():
            return {"status": "ok"}

    def _tool_call_stream(self) -> StreamingResponse:
        chunks = [
            {
                "id": "chatcmpl-1",
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": "fake",
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_abc",
                                    "type": "function",
                                    "function": {"name": "get_time", "arguments": "{}"},
                                }
                            ],
                        },
                        "finish_reason": None,
                    }
                ],
            },
            {
                "id": "chatcmpl-1",
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": "fake",
                "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
            },
        ]
        return self._sse(chunks)

    def _text_stream(self, text: str) -> StreamingResponse:
        chunks = [
            {
                "id": "chatcmpl-2",
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": "fake",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": text},
                        "finish_reason": None,
                    }
                ],
            },
            {
                "id": "chatcmpl-2",
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": "fake",
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            },
        ]
        return self._sse(chunks)

    @staticmethod
    def _sse(chunks: List[Dict[str, Any]]) -> StreamingResponse:
        async def gen():
            for chunk in chunks:
                yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    def start(self) -> str:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]

        config = uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        self._server = server
        return f"http://127.0.0.1:{port}/v1"

    def stop(self) -> None:
        self._server.should_exit = True
