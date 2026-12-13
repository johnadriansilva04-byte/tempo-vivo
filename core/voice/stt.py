"""Speech-to-Text (STT) transcription via faster-whisper (Phase 3).

Features:
- faster-whisper CTranslate2 runtime
- beam_size=1, vad_filter=False (handled upstream by Silero VAD)
- initial_prompt biased for Winny and Windows desktop commands
- Automatic device selection (CUDA float16 vs CPU int8)
- Lazy loading with keep-warm caching
- Fast mock fallback for headless / test environments
"""

import os
from pathlib import Path
import sys
import threading
import time
from typing import Optional
import numpy as np
import structlog

# The model is already cached locally — never let huggingface_hub hit the
# network on load. A stalled hub check is what made model loading take
# ~3 minutes instead of ~3 seconds.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

logger = structlog.get_logger("winny.voice.stt")

DEFAULT_INITIAL_PROMPT = (
    "Pracinha, Câmbio-3, Câmbio-7, Câmbio-13, sentido pra cima, "
    "Devin, Google, abre o navegador, que horas são, volume, "
    "fecha o bloco de notas, bloco de notas, calculadora, "
    "pesquisa no Google, status do sistema, downloads"
)


def setup_nvidia_dll_paths() -> None:
    """Register site-packages/nvidia/*/bin directories with os.add_dll_directory on Windows."""
    try:
        candidates = []
        try:
            sp = Path(sys.executable).parent.parent / "Lib" / "site-packages"
            if sp.is_dir():
                candidates.append(sp)
        except Exception:
            pass

        for p in sys.path:
            sp = Path(p)
            if sp.name == "site-packages" and sp.is_dir() and sp not in candidates:
                candidates.append(sp)

        for sp in candidates:
            for bin_dir in sp.glob("nvidia/*/bin"):
                if bin_dir.is_dir():
                    try:
                        os.add_dll_directory(str(bin_dir.resolve()))
                    except Exception:
                        pass
                    resolved_str = str(bin_dir.resolve())
                    if resolved_str not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = resolved_str + ";" + os.environ.get("PATH", "")
    except Exception as e:
        logger.debug("nvidia_dll_setup_skipped", error=str(e))


# Set up DLL paths on import
setup_nvidia_dll_paths()


class WhisperTranscriber:
    """Transcription engine wrapping faster-whisper with lazy loading."""

    def __init__(
        self,
        model_size: str = "tiny",
        device: str = "auto",
        compute_type: str = "auto",
        initial_prompt: str = DEFAULT_INITIAL_PROMPT,
        keep_warm_seconds: float = 600.0,
        cpu_threads: int = 0,
        beam_size: int = 1,
    ):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.initial_prompt = initial_prompt
        self.keep_warm_seconds = keep_warm_seconds
        self.cpu_threads = cpu_threads or min(8, os.cpu_count() or 4)
        self.beam_size = max(1, beam_size)

        self._model = None
        self._last_used: float = 0.0
        self._lock = threading.Lock()

    def _determine_device_and_compute(self) -> tuple[str, str]:
        """Auto-detect optimal device and quantization type."""
        device = self.device
        compute = self.compute_type

        if device == "auto":
            try:
                import ctranslate2
                cuda_available = ctranslate2.get_cuda_device_count() > 0
                device = "cuda" if cuda_available else "cpu"
            except Exception:
                device = "cpu"

        if compute == "auto":
            compute = "float16" if device == "cuda" else "int8"

        return device, compute

    def _get_model(self):
        """Lazy-load the faster-whisper model on first use."""
        with self._lock:
            if self._model is not None:
                self._last_used = time.time()
                return self._model

            if os.environ.get("WINNY_MOCK_VOICE") == "1":
                logger.info("whisper_using_mock_engine")
                return "mock"

            from faster_whisper import WhisperModel

            device, compute_type = self._determine_device_and_compute()
            logger.info(
                "whisper_loading_model",
                model=self.model_size,
                device=device,
                compute_type=compute_type,
            )

            start = time.perf_counter()
            try:
                self._model = WhisperModel(
                    self.model_size,
                    device=device,
                    compute_type=compute_type,
                    cpu_threads=self.cpu_threads,
                    num_workers=1,
                )
            except Exception as e:
                if device != "cpu":
                    logger.warning("whisper_cuda_load_failed_falling_back_to_cpu", error=str(e))
                    device = "cpu"
                    compute_type = "int8"
                    self._model = WhisperModel(
                        self.model_size,
                        device="cpu",
                        compute_type="int8",
                        cpu_threads=self.cpu_threads,
                        num_workers=1,
                    )
                else:
                    raise e

            load_time = time.perf_counter() - start
            self._last_used = time.time()
            logger.info("whisper_model_loaded", elapsed_ms=round(load_time * 1000, 1), device=device)
            return self._model

    def transcribe(
        self,
        audio: np.ndarray,
        language: str = "pt",
        prompt: Optional[str] = None,
    ) -> str:
        """Transcribe a 16 kHz mono float32 audio numpy array to text."""
        if audio is None or len(audio) == 0:
            return ""

        if os.environ.get("WINNY_MOCK_VOICE") == "1":
            return "Que horas são, Pracinha?"

        model = self._get_model()
        if model == "mock":
            return "Que horas são, Pracinha?"

        # Ensure float32 format
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        start_time = time.perf_counter()
        initial_prompt = prompt or self.initial_prompt

        try:
            segments, info = model.transcribe(
                audio,
                beam_size=self.beam_size,
                vad_filter=False,  # Upstream Silero VAD already isolated speech
                language=language,
                initial_prompt=initial_prompt,
                condition_on_previous_text=False,
                without_timestamps=True,
            )

            transcribed_parts = [segment.text.strip() for segment in segments]
            full_text = " ".join(transcribed_parts).strip()
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            audio_len_s = len(audio) / 16000.0
            logger.info(
                "whisper_transcription_complete",
                text=full_text,
                duration_ms=round(duration_ms, 1),
                audio_len_s=round(audio_len_s, 2),
                realtime_factor=round(duration_ms / 1000.0 / max(audio_len_s, 0.01), 2),
            )
            return full_text
        except Exception as e:
            err_msg = str(e)
            logger.error("whisper_transcription_failed", error=err_msg)
            # If CUDA library error occurred at runtime, fall back to CPU and retry once
            if "cublas" in err_msg.lower() or "cuda" in err_msg.lower():
                try:
                    logger.info("whisper_retrying_transcription_on_cpu")
                    from faster_whisper import WhisperModel
                    with self._lock:
                        self._model = WhisperModel(
                            self.model_size,
                            device="cpu",
                            compute_type="int8",
                            cpu_threads=self.cpu_threads,
                            num_workers=1,
                        )
                        model = self._model
                    segments, info = model.transcribe(
                        audio,
                        beam_size=self.beam_size,
                        vad_filter=False,
                        language=language,
                        initial_prompt=initial_prompt,
                        condition_on_previous_text=False,
                        without_timestamps=True,
                    )
                    transcribed_parts = [segment.text.strip() for segment in segments]
                    full_text = " ".join(transcribed_parts).strip()
                    logger.info("whisper_cpu_fallback_transcription_complete", text=full_text)
                    return full_text
                except Exception as retry_err:
                    logger.error("whisper_cpu_retry_failed", error=str(retry_err))
            return ""

    def preload(self) -> None:
        """Load the model ahead of the first utterance (avoids first-turn delay)."""
        if os.environ.get("WINNY_MOCK_VOICE") == "1":
            return
        try:
            self._get_model()
        except Exception as e:
            logger.warning("whisper_preload_failed", error=str(e))

    def unload(self) -> None:
        """Unload model from RAM/VRAM to free memory."""
        with self._lock:
            if self._model is not None:
                del self._model
                self._model = None
                logger.info("whisper_model_unloaded")
