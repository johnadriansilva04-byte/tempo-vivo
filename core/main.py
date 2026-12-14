"""Winny Python Sidecar Entry Point.

Spawns as a sidecar process under Tauri.
Listens on 127.0.0.1 on a specified or dynamically assigned port.
Communicates with Tauri frontend via WebSocket using JSON protocol.
"""

import argparse
import asyncio
import json
import os
import socket
import sys
import time
from typing import Any, Dict, Optional, Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
import structlog
import uvicorn

# Ensure core directory is on sys.path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from protocol import make_message
from direct_commands import match_direct_command
import capabilities
import jokes
import work_mode
from orchestrator import AgentOrchestrator
from presence import presence_monitor
from proactive.engine import proactive_engine
from safety.confirm import confirmation_manager
from safety.kill_switch import kill_switch
from voice.session import VoiceSession
from voice.tts import SentenceSplitter
from voice.wakeword import WakeMode

# Configure structlog
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ],
    logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
)
logger = structlog.get_logger("winny.core")

app = FastAPI(title="Winny Sidecar API", version="0.1.0")

# Global state for server
SESSION_TOKEN: str = ""
ACTIVE_PORT: int = 0
ACTIVE_CONNECTIONS: Set[WebSocket] = set()
ACTIVE_TASK: Optional[asyncio.Task] = None
orchestrator: Optional[AgentOrchestrator] = None
voice_session: Optional[VoiceSession] = None


@app.get("/health")
async def health_check():
    return JSONResponse(
        content={
            "status": "ok",
            "port": ACTIVE_PORT,
            "connections": len(ACTIVE_CONNECTIONS),
            "timestamp": time.time(),
        }
    )


@app.get("/info")
async def get_info():
    return JSONResponse(
        content={
            "name": "Winny",
            "version": "0.1.0",
            "arch": "two-process decoupled",
            "status": "ready",
        }
    )


async def broadcast(message: Dict[str, Any]):
    """Broadcast a protocol message to all authenticated clients."""
    payload_str = json.dumps(message)
    dead_connections = set()
    for ws in ACTIVE_CONNECTIONS:
        try:
            await ws.send_text(payload_str)
        except Exception:
            dead_connections.add(ws)
    ACTIVE_CONNECTIONS.difference_update(dead_connections)


def get_orchestrator() -> AgentOrchestrator:
    global orchestrator
    if orchestrator is None:
        orchestrator = AgentOrchestrator()
    return orchestrator


def get_voice_session() -> VoiceSession:
    global voice_session
    if voice_session is None:
        async def voice_emit(event: Dict[str, Any]):
            # If the event is already a valid protocol message envelope with 'payload' and 'type'
            if "type" in event and "payload" in event:
                event_type = event["type"]
                payload = event["payload"]
                if event_type == "mascot":
                    event_type = "state"
                    payload = {"value": payload.get("state") or payload.get("value", "idle")}
                elif event_type == "state" and "value" not in payload and "state" in payload:
                    payload = {"value": payload.get("state")}
                await broadcast(make_message(event_type, payload))
            else:
                event_type = event.get("type", "custom")
                if event_type == "mascot":
                    event_type = "state"
                    val = event.get("state") or event.get("value", "idle")
                    payload = {"value": val}
                elif event_type == "state":
                    val = event.get("value") or event.get("state", "idle")
                    payload = {"value": val}
                else:
                    payload = {k: v for k, v in event.items() if k != "type"}
                await broadcast(make_message(event_type, payload))

        orc = get_orchestrator()
        tts_engine = "edge"
        tts_voice = "pt-BR-FranciscaNeural"
        tts_pitch = "+0Hz"
        tts_rate = "+0%"
        cute_mode = False
        wake_mode = WakeMode.PUSH_TO_TALK
        wake_words = None
        radio_codes = None
        stt_model = "tiny"
        stt_compute_type = "auto"
        stt_cpu_threads = 0
        stt_beam_size = 1
        vad_silence_ms = 400.0
        vad_threshold = 0.5
        try:
            if hasattr(orc, "config") and hasattr(orc.config, "voice"):
                vc = orc.config.voice
                tts_engine = str(vc.tts_engine)
                tts_voice = str(vc.tts_voice)
                tts_pitch = str(getattr(vc, "tts_pitch", "+0Hz"))
                tts_rate = str(getattr(vc, "tts_rate", "+0%"))
                cute_mode = bool(getattr(vc, "cute_animal_mode", False))
                stt_model = str(getattr(vc, "stt_model", "tiny"))
                stt_compute_type = str(getattr(vc, "stt_compute_type", "auto"))
                stt_cpu_threads = int(getattr(vc, "stt_cpu_threads", 0) or 0)
                stt_beam_size = int(getattr(vc, "stt_beam_size", 1) or 1)
                vad_silence_ms = float(getattr(vc, "vad_silence_ms", 400) or 400)
                vad_threshold = float(getattr(vc, "vad_threshold", 0.5) or 0.5)
                wm = str(getattr(vc, "wake_mode", "ptt")).lower()
                wake_mode = WakeMode.ALWAYS_LISTENING if wm == "continuous" else WakeMode.PUSH_TO_TALK
                ww = getattr(vc, "wake_word", None)
                if ww:
                    wake_words = [w.strip().lower() for w in str(ww).split(",") if w.strip()]
                rc = getattr(vc, "radio_codes", None)
                if rc:
                    radio_codes = [str(c).strip() for c in rc if str(c).strip()]
        except Exception:
            pass

        voice_session = VoiceSession(
            orchestrator=orc,
            emit_event=voice_emit,
            wake_mode=wake_mode,
            wake_words=wake_words,
            radio_codes=radio_codes,
            tts_voice_path=tts_voice,
            whisper_model_size=stt_model,
            tts_engine=tts_engine,
            tts_pitch=tts_pitch,
            tts_rate=tts_rate,
            cute_animal_mode=cute_mode,
            vad_silence_ms=vad_silence_ms,
            vad_threshold=vad_threshold,
            stt_compute_type=stt_compute_type,
            stt_cpu_threads=stt_cpu_threads,
            stt_beam_size=stt_beam_size,
        )
    return voice_session


async def handle_client_message(ws: WebSocket, data: Dict[str, Any]):
    """Process incoming client message and respond according to protocol."""
    global ACTIVE_TASK
    msg_type = data.get("type")
    msg_id = data.get("id")
    payload = data.get("payload", {})

    logger.info("received_message", type=msg_type, id=msg_id)
    proactive_engine.idle_tracker.record_activity()

    if msg_type == "ping":
        response = make_message("pong", {"echo": payload.get("data", "pong")}, msg_id=msg_id)
        await ws.send_text(json.dumps(response))

    elif msg_type == "user_text":
        user_text = payload.get("text", "")
        if not user_text.strip():
            return

        vs = get_voice_session()
        # Barge-in: interrupt any currently speaking voice or playing TTS
        if vs and vs.tts_player:
            vs.tts_player.interrupt()

        orc = get_orchestrator()
        speak_replies = True
        try:
            speak_replies = bool(orc.config.voice.speak_replies)
        except Exception:
            pass

        sentence_splitter = SentenceSplitter() if (vs and vs.tts_player and speak_replies) else None
        if sentence_splitter and vs and vs.tts_player:
            vs.tts_player.start()

        async def emit(msg: Dict[str, Any]):
            # If TTS is still actively speaking, do not prematurely reset state to idle
            if msg.get("type") == "state" and msg.get("payload", {}).get("value") == "idle":
                if vs and vs.tts_player and vs.tts_player.is_speaking:
                    return
            await broadcast(msg)

            # Feed streaming text chunks to TTS sentence splitter for spoken audio
            if sentence_splitter and vs and vs.tts_player and msg.get("type") == "assistant_delta":
                delta_text = msg.get("payload", {}).get("text", "")
                if delta_text:
                    sentences = sentence_splitter.feed(delta_text)
                    for sent in sentences:
                        vs.tts_player.feed_sentence(sent)

        async def run_turn():
            try:
                # Fast path 1: jokes, work modes and help never touch the LLM.
                fast_reply = (
                    jokes.handle(user_text)
                    or work_mode.handle(user_text)
                    or capabilities.handle(user_text)
                )
                if fast_reply is not None:
                    logger.info("fast_reply", text=fast_reply[:60])
                    await broadcast(make_message("assistant_delta", {"text": fast_reply}))
                    if sentence_splitter and vs and vs.tts_player:
                        for sent in sentence_splitter.feed(fast_reply):
                            vs.tts_player.feed_sentence(sent)
                        for sent in sentence_splitter.flush():
                            vs.tts_player.feed_sentence(sent)
                        vs.tts_player.finish()
                        while vs.tts_player.is_speaking:
                            await asyncio.sleep(0.03)
                    await broadcast(make_message("amplitude", {"value": 0.0}))
                    await broadcast(make_message("assistant_done", {}))
                    await broadcast(make_message("state", {"value": "idle"}))
                    return

                # Fast path 2: deterministic commands skip the LLM (instant reply).
                direct = match_direct_command(user_text)
                if direct is not None:
                    logger.info("direct_command_matched", tool=direct.tool, source="text")
                    result = await orc.tools.execute(direct.tool, direct.args)
                    reply = direct.render(result)
                    await broadcast(make_message("assistant_delta", {"text": reply}))
                    if sentence_splitter and vs and vs.tts_player:
                        for sent in sentence_splitter.feed(reply):
                            vs.tts_player.feed_sentence(sent)
                        for sent in sentence_splitter.flush():
                            vs.tts_player.feed_sentence(sent)
                        vs.tts_player.finish()
                        while vs.tts_player.is_speaking:
                            await asyncio.sleep(0.03)
                    await broadcast(make_message("amplitude", {"value": 0.0}))
                    await broadcast(make_message("assistant_done", {}))
                    await broadcast(make_message("state", {"value": "idle"}))
                    return

                await orc.handle_user_turn(text=user_text, source="text", emit=emit)
                if sentence_splitter and vs and vs.tts_player:
                    for sent in sentence_splitter.flush():
                        vs.tts_player.feed_sentence(sent)
                    vs.tts_player.finish()
                    while vs.tts_player.is_speaking:
                        await asyncio.sleep(0.03)
                await broadcast(make_message("amplitude", {"value": 0.0}))
                await broadcast(make_message("state", {"value": "idle"}))
            except asyncio.CancelledError:
                logger.info("task_cancelled_by_user")
                if vs and vs.tts_player:
                    vs.tts_player.interrupt()
                await broadcast(make_message("toast", {"level": "info", "text": "Task cancelled."}))
                await broadcast(make_message("state", {"value": "idle"}))
            except Exception as e:
                logger.error("turn_failed", error=str(e))
                if vs and vs.tts_player:
                    vs.tts_player.interrupt()
                await broadcast(make_message("error", {"code": "TURN_ERROR", "message": str(e)}))
                await broadcast(make_message("state", {"value": "idle"}))

        if ACTIVE_TASK and not ACTIVE_TASK.done():
            ACTIVE_TASK.cancel()
        ACTIVE_TASK = asyncio.create_task(run_turn())

    elif msg_type == "ptt":
        action = payload.get("action")
        vs = get_voice_session()
        if action == "start":
            if ACTIVE_TASK and not ACTIVE_TASK.done():
                ACTIVE_TASK.cancel()
            vs.start()
            vs.handle_ptt_press()
        elif action == "stop":
            vs.handle_ptt_release()

    elif msg_type in ("voice_start", "voice_input_start"):
        vs = get_voice_session()
        if ACTIVE_TASK and not ACTIVE_TASK.done():
            ACTIVE_TASK.cancel()
        vs.start()
        vs.handle_ptt_press()
        await broadcast(make_message("toast", {"level": "info", "text": "Voice listening active."}))

    elif msg_type in ("voice_stop", "voice_input_stop"):
        vs = get_voice_session()
        if vs.wake_manager.is_ptt_active and vs._ptt_buffer:
            logger.info("voice_stop_finalizing_audio", frames=len(vs._ptt_buffer))
            vs.handle_ptt_release()
        else:
            vs.stop()
            await broadcast(make_message("state", {"value": "idle"}))
            await broadcast(make_message("toast", {"level": "info", "text": "Voice listening stopped."}))

    elif msg_type == "cancel":
        if ACTIVE_TASK and not ACTIVE_TASK.done():
            ACTIVE_TASK.cancel()
        vs = get_voice_session()
        if vs and vs.tts_player:
            vs.tts_player.interrupt()
        await broadcast(make_message("state", {"value": "idle"}))
        await broadcast(make_message("toast", {"level": "info", "text": "Task cancelled."}))

    elif msg_type in ("clear", "clear_messages", "clear_history"):
        orc = get_orchestrator()
        orc.clear_history()
        await broadcast(make_message("toast", {"level": "info", "text": "Conversation history cleared."}))

    elif msg_type == "confirm_response":
        action_id = payload.get("action_id", "")
        confirmed = payload.get("confirmed", False)
        resolved = confirmation_manager.resolve_request(action_id, confirmed)
        logger.info("confirmation_response_handled", action_id=action_id, confirmed=confirmed, resolved=resolved)

    elif msg_type == "kill":
        kill_switch.trigger("Emergency kill switch activated via client message")
        if ACTIVE_TASK and not ACTIVE_TASK.done():
            ACTIVE_TASK.cancel()
        vs = get_voice_session()
        if vs and vs.tts_player:
            vs.tts_player.interrupt()
        confirmation_manager.cancel_all()
        await broadcast(make_message("state", {"value": "idle"}))
        await broadcast(make_message("toast", {"level": "warning", "text": "Emergency kill switch activated! All operations halted."}))

    elif msg_type == "request_briefing":
        force = payload.get("force", True)
        briefing = await proactive_engine.briefing.generate_briefing(force=force)
        if briefing:
            await broadcast(make_message("morning_briefing", briefing))
            await broadcast(make_message("assistant_delta", {"text": briefing["text"]}))
            await broadcast(make_message("assistant_done", {}))

    elif msg_type in ("set_presence", "presence_mode"):
        mode = str(payload.get("mode", "auto")).lower()
        presence_monitor.set_mode(mode)
        await broadcast(make_message("presence", {
            "mode": presence_monitor.current_mode,
            "form": "eye" if presence_monitor.current_mode == "presence" else "cobra",
        }))

    elif msg_type == "get_presence":
        await ws.send_text(json.dumps(make_message("presence", {
            "mode": presence_monitor.current_mode,
            "form": "eye" if presence_monitor.current_mode == "presence" else "cobra",
        }, msg_id=msg_id)))

    elif msg_type in ("toggle_offline_mode", "set_offline_mode"):
        orc = get_orchestrator()
        enabled = payload.get("enabled")
        if enabled is None:
            enabled = not orc.is_offline
        orc.set_offline_mode(enabled)
        mode_str = "Offline (local Ollama)" if enabled else "Online (Cloud)"
        logger.info("offline_mode_updated", enabled=enabled, mode=mode_str)
        await broadcast(make_message("offline_mode_changed", {"enabled": enabled, "mode": mode_str}))
        await broadcast(make_message("toast", {"level": "info", "text": f"Switched to {mode_str} mode."}))

    elif msg_type == "get_offline_status":
        orc = get_orchestrator()
        status_payload = {
            "is_offline": orc.is_offline,
            "force_local": orc.router.force_local,
            "is_connected": orc.router.is_connected(),
            "local_model": orc.config.llm.local,
            "ollama_base_url": getattr(orc.config.llm, "ollama_base_url", "http://127.0.0.1:11434"),
        }
        await ws.send_text(json.dumps(make_message("offline_status", status_payload, msg_id=msg_id)))

    else:
        logger.warning("unhandled_message_type", type=msg_type)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    logger.info("websocket_connected", client=websocket.client)

    try:
        # Enforce authentication as first message within 5 seconds
        auth_raw = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
        auth_data = json.loads(auth_raw)

        if auth_data.get("type") == "auth" and auth_data.get("payload", {}).get("token") == SESSION_TOKEN:
            ACTIVE_CONNECTIONS.add(websocket)
            logger.info("websocket_authenticated")

            # Send auth confirmation and initial mascot state
            await websocket.send_text(json.dumps(make_message("auth_ok", {"status": "authenticated"})))
            await websocket.send_text(json.dumps(make_message("state", {"value": "idle"})))

            loop = asyncio.get_running_loop()
            vs = get_voice_session()
            vs.set_event_loop(loop)

            async def _bg_start_voice():
                def _start_voice_sync():
                    try:
                        # Continuous mode opens the mic at boot; PTT mode waits
                        # for an explicit trigger (hotkey/button) so the mic is
                        # not on all the time.
                        vs.start(open_mic=vs.wake_manager.mode == WakeMode.ALWAYS_LISTENING)
                    except Exception as e:
                        logger.warning("voice_session_start_failed", error=str(e))

                try:
                    await loop.run_in_executor(None, _start_voice_sync)
                except Exception as e:
                    logger.warning("voice_session_start_executor_failed", error=str(e))

            asyncio.create_task(_bg_start_voice())
        else:
            logger.warning("authentication_failed", received=auth_data.get("payload", {}).get("token"))
            await websocket.send_text(
                json.dumps(make_message("error", {"code": "AUTH_FAILED", "message": "Invalid session token"}))
            )
            await websocket.close(code=4003)
            return

        # Main message loop
        while True:
            text = await websocket.receive_text()
            try:
                data = json.loads(text)
                await handle_client_message(websocket, data)
            except json.JSONDecodeError:
                await websocket.send_text(
                    json.dumps(make_message("error", {"code": "INVALID_JSON", "message": "Malformed JSON payload"}))
                )

    except asyncio.TimeoutError:
        logger.warning("auth_timeout")
        await websocket.close(code=4001)
    except WebSocketDisconnect:
        logger.info("websocket_disconnected")
    except Exception as e:
        logger.error("websocket_error", error=str(e))
    finally:
        if websocket in ACTIVE_CONNECTIONS:
            ACTIVE_CONNECTIONS.remove(websocket)


def parse_args():
    parser = argparse.ArgumentParser(description="Winny Python Sidecar")
    parser.add_argument("--port", type=int, default=0, help="Port to listen on (0 for random)")
    parser.add_argument("--token", type=str, required=True, help="Per-session secret token")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host interface (127.0.0.1)")
    return parser.parse_args()


async def main_async():
    global SESSION_TOKEN, ACTIVE_PORT

    args = parse_args()
    SESSION_TOKEN = args.token

    # Bind socket to allocate port
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((args.host, args.port))
    ACTIVE_PORT = sock.getsockname()[1]

    # Crucial for Tauri sidecar discovery: print port and ready signal to stdout and flush immediately
    print(f"WINNY_PORT={ACTIVE_PORT}", flush=True)
    print(f"WINNY_TOKEN={SESSION_TOKEN}", flush=True)
    print(f"WINNY_READY port={ACTIVE_PORT}", flush=True)
    sys.stdout = sys.stderr

    logger.info("sidecar_started", host=args.host, port=ACTIVE_PORT)

    # Initialize and start Proactive Engine (Phase 8)
    proactive_engine.set_emitter(broadcast)
    proactive_engine.start()

    # Configure and start Presence Monitor (fullscreen <-> compact modes)
    try:
        orc_cfg = get_orchestrator().config
        pc = getattr(orc_cfg, "presence", None)
        if pc is not None:
            presence_monitor.enabled = bool(getattr(pc, "enabled", True))
            presence_monitor.auto_switch = bool(getattr(pc, "auto_switch", True))
            presence_monitor.idle_seconds_full = float(getattr(pc, "idle_seconds_full", 45))
            presence_monitor.idle_seconds_compact = float(getattr(pc, "idle_seconds_compact", 8))
    except Exception as e:
        logger.warning("presence_config_load_failed", error=str(e))

    async def _presence_emit(event: Dict[str, Any]):
        await broadcast(make_message(event.get("type", "presence"), event.get("payload", {})))

    presence_monitor.emit = _presence_emit
    presence_monitor.start()

    config = uvicorn.Config(
        app=app,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)

    try:
        await server.serve(sockets=[sock])
    finally:
        presence_monitor.stop()
        proactive_engine.stop()


def main():
    try:
        asyncio.run(main_async())
    except (KeyboardInterrupt, SystemExit):
        logger.info("sidecar_exiting")


if __name__ == "__main__":
    main()
