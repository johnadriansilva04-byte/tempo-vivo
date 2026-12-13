"""UI <-> Sidecar WebSocket Protocol definitions (Pydantic models).

As defined in Section 8 of the Winny Build Manual:
Every message: {"type": str, "id": str, "ts": float, "payload": {...}}
"""

import time
import uuid
from typing import Any, Dict, Literal, Optional
from pydantic import BaseModel, Field


class BaseMessage(BaseModel):
    """Envelope for all WebSocket messages between UI and Sidecar."""
    type: str
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    ts: float = Field(default_factory=time.time)
    payload: Dict[str, Any] = Field(default_factory=dict)


# Client -> Server Payloads
class AuthPayload(BaseModel):
    token: str


class UserTextPayload(BaseModel):
    text: str


class PttPayload(BaseModel):
    action: Literal["start", "stop"]


class ConfirmResponsePayload(BaseModel):
    request_id: str
    approved: bool
    remember_for_session: bool = False


class SettingsUpdatePayload(BaseModel):
    settings: Dict[str, Any]


# Server -> Client Payloads
MascotState = Literal[
    "idle", "listening", "thinking", "speaking", "working", "happy", "error", "sleeping"
]


class StatePayload(BaseModel):
    value: MascotState


class TranscriptPayload(BaseModel):
    text: str


class AssistantDeltaPayload(BaseModel):
    text: str


class ToolCallPayload(BaseModel):
    name: str
    summary: str


class ToolResultPayload(BaseModel):
    name: str
    ok: bool
    summary: str


class ConfirmRequestPayload(BaseModel):
    request_id: str
    tool: str
    description: str
    tier: str
    details: Dict[str, Any] = Field(default_factory=dict)


class AmplitudePayload(BaseModel):
    rms: float


class ToastPayload(BaseModel):
    level: Literal["info", "warning", "error", "success"]
    text: str


class ErrorPayload(BaseModel):
    code: str
    message: str


def make_message(msg_type: str, payload: Optional[Dict[str, Any]] = None, msg_id: Optional[str] = None) -> Dict[str, Any]:
    """Helper to construct a serialized message envelope."""
    msg = BaseMessage(
        type=msg_type,
        id=msg_id or str(uuid.uuid4()),
        ts=time.time(),
        payload=payload or {}
    )
    return msg.model_dump()
