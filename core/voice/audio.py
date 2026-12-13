"""Audio stream capture and ring buffer management for Winny (Phase 3).

Captures 16 kHz mono audio frames with low-latency callback, computes RMS
amplitude for mouth lip-sync, and maintains a circular buffer for VAD/STT.
"""

from collections import deque
import os
import queue
import threading
from typing import Callable, Optional
import numpy as np
import structlog

logger = structlog.get_logger("winny.voice.audio")

SAMPLE_RATE = 16000
CHANNELS = 1
FRAME_MS = 20  # 20ms standard frame duration
FRAME_SAMPLES = int(SAMPLE_RATE * (FRAME_MS / 1000.0))  # 320 samples


def calculate_rms(frame: np.ndarray) -> float:
    """Calculate normalized RMS amplitude (0.0 to 1.0) of an audio frame."""
    if frame is None or len(frame) == 0:
        return 0.0
    if frame.dtype != np.float32:
        frame = frame.astype(np.float32) / 32768.0
    rms = np.sqrt(np.mean(frame**2))
    # Scale and clamp to [0.0, 1.0] with perceptual threshold
    scaled = float(min(1.0, max(0.0, rms * 4.0)))
    return round(scaled, 3)


def int16_to_float32(audio_bytes: bytes) -> np.ndarray:
    """Convert int16 byte stream to normalized float32 array in [-1.0, 1.0]."""
    int16_arr = np.frombuffer(audio_bytes, dtype=np.int16)
    return int16_arr.astype(np.float32) / 32768.0


def float32_to_int16(audio_float: np.ndarray) -> bytes:
    """Convert normalized float32 array to int16 PCM bytes."""
    clipped = np.clip(audio_float, -1.0, 1.0)
    int16_arr = (clipped * 32767.0).astype(np.int16)
    return int16_arr.tobytes()


class AudioRingBuffer:
    """Thread-safe ring buffer storing recent audio frames."""

    def __init__(self, max_frames: int = 150):
        # 150 frames * 20ms = 3 seconds of rolling audio buffer
        self.max_frames = max_frames
        self._buffer: deque = deque(maxlen=max_frames)
        self._lock = threading.Lock()

    def append(self, frame: np.ndarray) -> None:
        with self._lock:
            self._buffer.append(frame.copy())

    def get_all(self) -> np.ndarray:
        """Concatenate all frames currently in the buffer."""
        with self._lock:
            if not self._buffer:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(list(self._buffer))

    def clear(self) -> None:
        with self._lock:
            self._buffer.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._buffer)


class AudioInputManager:
    """Manages audio capture from microphone via sounddevice."""

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        frame_samples: int = FRAME_SAMPLES,
        on_frame: Optional[Callable[[np.ndarray], None]] = None,
    ):
        self.sample_rate = sample_rate
        self.frame_samples = frame_samples
        self.on_frame = on_frame

        self.ring_buffer = AudioRingBuffer(max_frames=150)
        self._stream = None
        self._is_running = False
        self._lock = threading.Lock()

        # VAD/STT callbacks run on their own thread so the PortAudio callback
        # returns immediately; slow inference there caused input overflows.
        self._frame_queue: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=256)
        self._worker: Optional[threading.Thread] = None
        self._worker_stop = threading.Event()
        self.dropped_frames = 0

    @property
    def is_running(self) -> bool:
        return self._is_running

    def _push_frame(self, flat: np.ndarray) -> None:
        """Non-blocking handoff from the audio callback to the worker thread."""
        self.ring_buffer.append(flat)
        if not self.on_frame:
            return
        try:
            self._frame_queue.put_nowait(flat)
        except queue.Full:
            # Keep the newest audio; losing the oldest frame beats blocking PortAudio.
            try:
                self._frame_queue.get_nowait()
                self._frame_queue.task_done()
                self._frame_queue.put_nowait(flat)
            except queue.Empty:
                pass
            self.dropped_frames += 1
            if self.dropped_frames % 50 == 1:
                logger.warning("audio_frame_queue_overflow", dropped=self.dropped_frames)

    def _drain_frames(self) -> None:
        while not self._worker_stop.is_set():
            try:
                flat = self._frame_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if self.on_frame:
                    self.on_frame(flat)
            except Exception as e:
                logger.error("audio_frame_callback_error", error=str(e))
            finally:
                self._frame_queue.task_done()

    def _start_worker(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._worker_stop.clear()
        self._worker = threading.Thread(target=self._drain_frames, name="pracinha-audio", daemon=True)
        self._worker.start()

    def start(self) -> bool:
        """Start microphone audio stream."""
        with self._lock:
            if self._is_running:
                return True

            self._start_worker()

            if os.environ.get("WINNY_MOCK_VOICE") == "1":
                self._is_running = True
                logger.info("audio_input_started_mock_mode")
                return True

            try:
                import sounddevice as sd

                def audio_callback(indata, frames, time_info, status):
                    if status:
                        logger.warning("audio_stream_status", status=str(status))
                        if "overflow" in str(status).lower():
                            logger.warning("audio_input_overflow_detected")
                    # indata shape is (frames, 1) float32
                    self._push_frame(indata[:, 0].copy())

                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=CHANNELS,
                    dtype="float32",
                    blocksize=self.frame_samples,
                    callback=audio_callback,
                )
                self._stream.start()
                self._is_running = True
                logger.info("audio_input_started", sample_rate=self.sample_rate)
                return True
            except Exception as e:
                logger.error("audio_input_start_failed", error=str(e))
                # Fallback to mock running mode if no physical audio device is present
                self._is_running = True
                return True

    def stop(self) -> None:
        """Stop microphone audio stream."""
        with self._lock:
            if not self._is_running:
                return
            if self._stream:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception as e:
                    logger.warning("audio_stream_close_error", error=str(e))
                self._stream = None
            self._is_running = False

            self._worker_stop.set()
            if self._worker:
                self._worker.join(timeout=1.0)
                self._worker = None
            self._frame_queue = queue.Queue(maxsize=256)
            logger.info("audio_input_stopped", dropped_frames=self.dropped_frames)

    def read_buffer(self) -> np.ndarray:
        """Retrieve all currently buffered audio and clear the buffer."""
        audio = self.ring_buffer.get_all()
        self.ring_buffer.clear()
        return audio
