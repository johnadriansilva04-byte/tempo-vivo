"""Voice session coordinator and pipeline lifecycle (Phase 3).

Coordinates:
- Audio input streaming and ring buffering (AudioInputManager)
- Voice activity detection with 600 ms end-of-speech window (SileroVADDetector)
- Push-to-Talk and Wake word validation (WakeWordManager)
- Speech transcription with desktop biasing (WhisperTranscriber)
- Brain turn execution (AgentOrchestrator)
- Streaming TTS synthesis and 30 Hz RMS amplitude lip-sync (StreamingTTSPlayer)
- Immediate <150 ms barge-in interruption when user speaks during playback
"""

import asyncio
import os
import threading
from typing import Any, Callable, Coroutine, Optional
import numpy as np
import structlog

from orchestrator import AgentOrchestrator
from direct_commands import match_direct_command
from voice.audio import AudioInputManager
from voice.stt import WhisperTranscriber
from voice.tts import SentenceSplitter, StreamingTTSPlayer
from voice.vad import SileroVADDetector, VADState
from voice.wakeword import WakeMode, WakeWordManager

logger = structlog.get_logger("winny.voice.session")


class VoiceSession:
    """End-to-end voice loop coordinator for Winny."""

    def __init__(
        self,
        orchestrator: AgentOrchestrator,
        emit_event: Optional[Callable[[dict[str, Any]], Coroutine[Any, Any, None]]] = None,
        wake_mode: WakeMode = WakeMode.PUSH_TO_TALK,
        wake_words: Optional[list] = None,
        radio_codes: Optional[list] = None,
        tts_voice_path: Optional[str] = None,
        whisper_model_size: str = "small",
        tts_engine: Optional[str] = None,
        tts_pitch: Optional[str] = None,
        tts_rate: Optional[str] = None,
        cute_animal_mode: bool = True,
    ):
        self.orchestrator = orchestrator
        self.emit_event = emit_event

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._is_active = False

        # Initialize voice components
        self.audio_input = AudioInputManager(on_frame=self._on_audio_frame)
        self.vad = SileroVADDetector(
            silence_duration_ms=600.0,
            on_speech_start=self._on_speech_start,
            on_speech_end=self._on_speech_end,
        )
        self.wake_manager = WakeWordManager(mode=wake_mode, wake_words=wake_words, radio_codes=radio_codes)
        self.transcriber = WhisperTranscriber(model_size=whisper_model_size)
        self.tts_player = StreamingTTSPlayer(
            voice_model_path=tts_voice_path,
            on_amplitude=self._on_tts_amplitude,
            on_finished=self._on_tts_finished,
            engine_preference=tts_engine,
            voice_name=tts_voice_path,
            pitch=tts_pitch or "+75Hz",
            rate=tts_rate or "+18%",
            cute_animal_mode=cute_animal_mode,
        )

        self._ptt_buffer: list[np.ndarray] = []
        self._sentence_splitter = SentenceSplitter()
        self._is_processing_turn = False

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind event loop for async WebSocket dispatches from sync audio callbacks."""
        self._loop = loop

    def _safe_dispatch(self, event: dict[str, Any]) -> None:
        """Thread-safe dispatch of WebSocket events to the frontend."""
        if not self.emit_event:
            return
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.emit_event(event), self._loop)

    def start(self) -> bool:
        """Start the continuous audio input stream and TTS player."""
        if self._is_active:
            return True

        self._is_active = True
        self.audio_input.start()
        logger.info("voice_session_started", mode=self.wake_manager.mode)
        return True

    def stop(self) -> None:
        """Stop audio capture, halt TTS playback, and reset state."""
        self._is_active = False
        self.audio_input.stop()
        self.tts_player.interrupt()
        self.vad.reset()
        logger.info("voice_session_stopped")

    # -------------------------------------------------------------------------
    # Audio Frame & VAD Callbacks
    # -------------------------------------------------------------------------

    def _on_audio_frame(self, frame: np.ndarray) -> None:
        """Called for each 20ms incoming microphone audio block."""
        if not self._is_active:
            return

        if self.wake_manager.is_ptt_active:
            self._ptt_buffer.append(frame.copy())

        # Feed frame into Silero VAD
        self.vad.process_frame(frame)

    def _on_speech_start(self) -> None:
        """Triggered at onset of speech. Handles BARGE-IN INTERRUPTION (< 150 ms)."""
        logger.info("voice_user_speech_start")

        # Barge-in: If Winny is currently speaking, cut off TTS immediately!
        if self.tts_player.is_speaking:
            logger.info("barge_in_triggered_halting_tts")
            self.tts_player.interrupt()
            self._safe_dispatch({"type": "amplitude", "value": 0.0})

        # Transition mascot to listening state
        self._safe_dispatch({"type": "mascot", "state": "listening"})

    def _on_speech_end(self, accumulated_speech: np.ndarray) -> None:
        """Triggered when VAD detects 600ms of silence after speech."""
        logger.info("voice_user_speech_end", samples=len(accumulated_speech))

        if self._is_processing_turn:
            logger.warning("speech_end_ignored_already_processing")
            return

        # Capture PTT state BEFORE stopping it so the turn retains PTT authorization
        was_ptt = self.wake_manager.is_ptt_active
        if was_ptt:
            self.wake_manager.stop_ptt()
            if self._ptt_buffer:
                accumulated_speech = np.concatenate(self._ptt_buffer)
                self._ptt_buffer.clear()

        # Launch transcription and agent turn in background thread with PTT status preserved
        threading.Thread(
            target=self._process_speech_turn,
            args=(accumulated_speech, was_ptt),
            daemon=True,
        ).start()

    # -------------------------------------------------------------------------
    # Push-to-Talk (PTT) Handlers
    # -------------------------------------------------------------------------

    def handle_ptt_press(self) -> None:
        """Handle PTT key/button press."""
        logger.info("voice_ptt_press")
        # Barge-in: interrupt Winny if speaking
        if self.tts_player.is_speaking:
            self.tts_player.interrupt()
            self._safe_dispatch({"type": "amplitude", "value": 0.0})

        self._ptt_buffer.clear()
        self.wake_manager.start_ptt()
        self._safe_dispatch({"type": "mascot", "state": "listening"})

    def handle_ptt_release(self) -> None:
        """Handle PTT key/button release."""
        logger.info("voice_ptt_release", frames=len(self._ptt_buffer))
        self.wake_manager.stop_ptt()

        if not self._ptt_buffer:
            self._safe_dispatch({"type": "mascot", "state": "idle"})
            return

        accumulated = np.concatenate(self._ptt_buffer)
        self._ptt_buffer.clear()

        # Launch transcription and agent turn
        threading.Thread(
            target=self._process_speech_turn,
            args=(accumulated, True),
            daemon=True,
        ).start()

    # -------------------------------------------------------------------------
    # Speech Turn Processing & TTS Output
    # -------------------------------------------------------------------------

    def _process_speech_turn(self, audio: np.ndarray, is_ptt: bool = False) -> None:
        """Transcribe speech, validate wake word, run orchestrator, and stream TTS."""
        if audio is None or len(audio) < 1600:  # Less than 100ms
            self._safe_dispatch({"type": "mascot", "state": "idle"})
            return

        self._is_processing_turn = True
        self._safe_dispatch({"type": "mascot", "state": "thinking"})

        try:
            # 1. Transcribe audio with faster-whisper
            raw_text = self.transcriber.transcribe(audio)
            if not raw_text.strip():
                logger.info("voice_transcription_empty")
                self._is_processing_turn = False
                self._safe_dispatch({"type": "mascot", "state": "idle"})
                return

            logger.info("voice_transcribed_text", text=raw_text)

            # 2. Check wake word / PTT acceptance
            is_accepted, command_text = self.wake_manager.check_text_wake_word(raw_text, is_ptt=is_ptt)
            if not is_accepted:
                logger.info("voice_command_rejected_by_wakeword", text=raw_text)
                self._is_processing_turn = False
                self._safe_dispatch({"type": "mascot", "state": "idle"})
                return

            # If accepted but user spoke only the wake word ("Hey Winny!", "Winny")
            if not command_text.strip():
                command_text = "Pracinha!"

            # 3. Emit user speech event to UI
            self._safe_dispatch({
                "type": "user_speech",
                "text": command_text,
            })

            # 4. Execute turn through AgentOrchestrator
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self._run_orchestrator_turn(command_text),
                    self._loop,
                )
            else:
                asyncio.run(self._run_orchestrator_turn(command_text))

        except Exception as e:
            logger.error("voice_turn_processing_error", error=str(e))
            self._is_processing_turn = False
            self._safe_dispatch({"type": "mascot", "state": "error"})

    async def _run_orchestrator_turn(self, command_text: str) -> None:
        """Run agent orchestrator turn with sentence streaming to TTS and UI."""
        self._sentence_splitter = SentenceSplitter()
        self.tts_player.start()

        async def on_delta(chunk: str) -> None:
            # Stream text chunk into sentence splitter
            sentences = self._sentence_splitter.feed(chunk)
            for sentence in sentences:
                self.tts_player.feed_sentence(sentence)

        async def emit_to_ws(msg: Dict[str, Any]):
            # If orchestrator sends state: idle while TTS audio is still actively speaking, defer it
            if msg.get("type") == "state" and msg.get("payload", {}).get("value") == "idle":
                if self.tts_player.is_speaking:
                    return
            self._safe_dispatch(msg)

        try:
            # 0. Fast path: direct commands skip the LLM entirely
            direct = match_direct_command(command_text)
            if direct is not None:
                logger.info("direct_command_matched", tool=direct.tool, text=command_text)
                result = await self.orchestrator.tools.execute(direct.tool, direct.args)
                reply = direct.reply if result.get("ok") else direct.reply_fail
                await emit_to_ws({"type": "assistant_delta", "payload": {"text": reply}})
                for sentence in self._sentence_splitter.feed(reply):
                    self.tts_player.feed_sentence(sentence)
                for sentence in self._sentence_splitter.flush():
                    self.tts_player.feed_sentence(sentence)
                self.tts_player.finish()
                self.wake_manager.mark_interaction()
                await emit_to_ws({"type": "assistant_done", "payload": {}})
                return

            if hasattr(self.orchestrator, "run_turn"):
                await self.orchestrator.run_turn(
                    user_message=command_text,
                    on_delta=on_delta,
                    source="voice",
                    emit=emit_to_ws,
                )
            else:
                async def emit_with_delta(msg: Dict[str, Any]):
                    if msg.get("type") == "assistant_delta":
                        t = msg.get("payload", {}).get("text", "")
                        if t:
                            await on_delta(t)
                    await emit_to_ws(msg)

                await self.orchestrator.handle_user_turn(
                    text=command_text,
                    source="voice",
                    emit=emit_with_delta,
                )

            # Flush final sentence to TTS
            final_sentences = self._sentence_splitter.flush()
            for sentence in final_sentences:
                self.tts_player.feed_sentence(sentence)

            self.tts_player.finish()
            self.wake_manager.mark_interaction()

        except Exception as e:
            logger.error("orchestrator_turn_error", error=str(e))
            self.tts_player.interrupt()
            self._safe_dispatch({"type": "mascot", "state": "error"})
        finally:
            self._is_processing_turn = False
            if not self.tts_player.is_speaking:
                self._safe_dispatch({"type": "mascot", "state": "idle"})

    def _on_tts_amplitude(self, amplitude: float) -> None:
        """Emit 30 Hz RMS amplitude value to WebSocket for mascot lip-sync."""
        self._safe_dispatch({
            "type": "amplitude",
            "value": amplitude,
        })
        if amplitude > 0.05 and self.tts_player.is_speaking:
            self._safe_dispatch({"type": "mascot", "state": "speaking"})
        elif amplitude == 0.0 and not self.tts_player.is_speaking and not self._is_processing_turn:
            self._safe_dispatch({"type": "mascot", "state": "idle"})

    def _on_tts_finished(self) -> None:
        """Called when TTS audio playback finishes."""
        self._safe_dispatch({"type": "amplitude", "value": 0.0})
        if not self._is_processing_turn:
            self._safe_dispatch({"type": "mascot", "state": "idle"})
            self._safe_dispatch({"type": "state", "value": "idle"})
