"""Voice Activity Detection (VAD) using Silero VAD (Phase 3).

Detects speech start and speech end events with a ~600 ms trailing silence window.
"""

from enum import Enum
from pathlib import Path
import time
from typing import Callable, List, Optional
import numpy as np
import structlog

logger = structlog.get_logger("winny.voice.vad")

VAD_WINDOW_SAMPLES = 512  # Silero VAD chunk size at 16kHz (~32ms)
DEFAULT_THRESHOLD = 0.5
DEFAULT_SILENCE_MS = 600.0  # End-of-speech after 600ms of silence
MIN_SPEECH_DURATION_MS = 250.0  # Ignore short noise bursts under 250ms


class VADState(str, Enum):
    SILENCE = "silence"
    SPEECH = "speech"


class SileroVADDetector:
    """Detects speech and silence segments using Silero VAD ONNX model."""

    def __init__(
        self,
        threshold: float = DEFAULT_THRESHOLD,
        silence_duration_ms: float = DEFAULT_SILENCE_MS,
        min_speech_duration_ms: float = MIN_SPEECH_DURATION_MS,
        on_speech_start: Optional[Callable[[], None]] = None,
        on_speech_end: Optional[Callable[[np.ndarray], None]] = None,
    ):
        self.threshold = threshold
        self.silence_duration_ms = silence_duration_ms
        self.min_speech_duration_ms = min_speech_duration_ms
        self.on_speech_start = on_speech_start
        self.on_speech_end = on_speech_end

        self.state = VADState.SILENCE
        self._model = None
        self._speech_buffer: List[np.ndarray] = []
        self._speech_start_time: float = 0.0
        self._silence_start_time: float = 0.0
        self._leftover = np.zeros(0, dtype=np.float32)

        self._init_model()

    def _init_model(self) -> None:
        """Initialize Silero VAD ONNX model."""
        try:
            from faster_whisper.vad import get_vad_model
            self._model = get_vad_model()
            logger.info("silero_vad_initialized_via_faster_whisper")
        except Exception as e:
            logger.warning("silero_vad_init_failed_fallback_energy", error=str(e))
            self._model = None

    def reset(self) -> None:
        """Reset internal speech accumulation state."""
        self.state = VADState.SILENCE
        self._speech_buffer.clear()
        self._speech_start_time = 0.0
        self._silence_start_time = 0.0
        self._leftover = np.zeros(0, dtype=np.float32)

    def process_frame(self, frame: np.ndarray) -> Optional[VADState]:
        """Process an incoming audio frame and return current VAD state."""
        if frame is None or len(frame) == 0:
            return self.state

        # Combine with any leftover samples from previous frame
        full_chunk = np.concatenate([self._leftover, frame])
        num_usable = (len(full_chunk) // VAD_WINDOW_SAMPLES) * VAD_WINDOW_SAMPLES

        if num_usable == 0:
            self._leftover = full_chunk
            return self.state

        to_process = full_chunk[:num_usable]
        self._leftover = full_chunk[num_usable:]

        # Run model inference or energy fallback
        is_speech = False
        if self._model is not None:
            try:
                probs = self._model(to_process)
                # Average probability across processed windows
                prob = float(np.mean(probs))
                is_speech = prob >= self.threshold
            except Exception as e:
                logger.error("vad_inference_error", error=str(e))
                # Fallback to energy
                rms = np.sqrt(np.mean(to_process**2))
                is_speech = rms > 0.015
        else:
            rms = np.sqrt(np.mean(to_process**2))
            is_speech = rms > 0.015

        now = time.time()

        if self.state == VADState.SILENCE:
            if is_speech:
                self.state = VADState.SPEECH
                self._speech_start_time = now
                self._silence_start_time = 0.0
                self._speech_buffer = [to_process.copy()]
                logger.info("vad_speech_start")
                if self.on_speech_start:
                    try:
                        self.on_speech_start()
                    except Exception as e:
                        logger.error("vad_on_speech_start_error", error=str(e))
        else:
            # Currently in SPEECH state
            self._speech_buffer.append(to_process.copy())

            if is_speech:
                self._silence_start_time = 0.0
            else:
                if self._silence_start_time == 0.0:
                    self._silence_start_time = now
                else:
                    silence_elapsed_ms = (now - self._silence_start_time) * 1000.0
                    speech_duration_ms = (now - self._speech_start_time) * 1000.0

                    if silence_elapsed_ms >= self.silence_duration_ms:
                        # End-of-speech detected!
                        self.state = VADState.SILENCE
                        logger.info(
                            "vad_speech_end",
                            duration_ms=speech_duration_ms,
                            silence_ms=silence_elapsed_ms,
                        )

                        if speech_duration_ms >= self.min_speech_duration_ms and self._speech_buffer:
                            accumulated = np.concatenate(self._speech_buffer)
                            if self.on_speech_end:
                                try:
                                    self.on_speech_end(accumulated)
                                except Exception as e:
                                    logger.error("vad_on_speech_end_error", error=str(e))

                        self._speech_buffer.clear()
                        self._silence_start_time = 0.0
                        self._speech_start_time = 0.0

        return self.state
