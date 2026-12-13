"""Text-to-Speech (TTS) engine with sentence streaming and lip-sync amplitude (Phase 3).

Features:
- Sentence-by-sentence streaming for low first-audio latency
- Piper TTS (local ONNX) with Windows SAPI (pyttsx3) fallback
- Worker queue synthesis and audio playback via sounddevice
- RMS amplitude calculation at 30 Hz for mascot mouth lip-sync
- Fast barge-in cancellation (< 150 ms interruption)
"""

from io import BytesIO
import os
from pathlib import Path
import queue
import re
import threading
import time
from typing import Callable, Generator, List, Optional
import numpy as np
import structlog

from voice.audio import calculate_rms

logger = structlog.get_logger("winny.voice.tts")


def clean_text_for_tts(text: str) -> str:
    """Strip markdown formatting, URLs, code blocks, and emojis for smooth, lifelike speech."""
    if not text:
        return ""
    # Strip markdown code blocks
    text = re.sub(r"```[\s\S]*?```", " ", text)
    # Strip inline code snippets
    text = re.sub(r"`[^`]*`", " ", text)
    # Strip URLs
    text = re.sub(r"https?://\S+", " ", text)
    # Strip markdown headers, bold, italics, strikethrough
    text = re.sub(r"[*_~#]+", " ", text)
    # Strip list bullets, pipes, dashes
    text = re.sub(r"[•‣◦⁃∙\-|]+", " ", text)
    # Strip emojis and high unicode symbols
    text = re.sub(
        r"[\U00010000-\U0010ffff]|[☀-➿]|[⌀-⏿]|[⭐-⭕]|[‼-⁉]",
        " ",
        text,
    )
    # Normalize whitespaces
    return re.sub(r"\s+", " ", text).strip()


def cute_pitch_shift(audio: np.ndarray, shift_factor: float = 1.15) -> np.ndarray:
    """Cute cartoon creature formant/pitch shift via subtle interpolation resampling.
    
    Clamped to a gentle factor to avoid chipmunk hyper-speed distortion.
    """
    if len(audio) == 0 or shift_factor <= 1.0:
        return audio
    factor = min(shift_factor, 1.15)
    orig_indices = np.arange(len(audio))
    new_len = max(1, int(len(audio) / factor))
    new_indices = np.linspace(0, len(audio) - 1, new_len)
    shifted = np.interp(new_indices, orig_indices, audio)
    return shifted.astype(np.float32)


class SentenceSplitter:
    """Incremental sentence boundary detector for streaming LLM tokens."""

    # Sentence boundary regex (ending with punctuation followed by space or newline)
    SPLIT_REGEX = re.compile(r"([.!?]+(?:\s+|\n+))")

    def __init__(self):
        self._buffer: str = ""

    def feed(self, chunk: str) -> List[str]:
        """Feed a new streaming text chunk and return any completed sentences."""
        self._buffer += chunk
        parts = self.SPLIT_REGEX.split(self._buffer)

        sentences = []
        # If there are matched delimiters, parts will have: [text1, delim1, text2, delim2, ... remainder]
        if len(parts) > 1:
            for i in range(0, len(parts) - 1, 2):
                sent = (parts[i] + parts[i + 1]).strip()
                if sent:
                    sentences.append(sent)
            self._buffer = parts[-1]

        return sentences

    def flush(self) -> List[str]:
        """Flush any remaining text as the final sentence."""
        remaining = self._buffer.strip()
        self._buffer = ""
        return [remaining] if remaining else []


class BaseTTSEngine:
    """Abstract interface for speech synthesis engines."""

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        """Synthesize text into (audio_float32_array, sample_rate)."""
        raise NotImplementedError


class PiperEngine(BaseTTSEngine):
    """Local neural TTS via Piper ONNX."""

    def __init__(self, model_path: Path, config_path: Optional[Path] = None):
        import piper
        self.model_path = model_path
        self.config_path = config_path or model_path.with_suffix(".onnx.json")
        self.voice = piper.PiperVoice.load(str(model_path), config_path=str(self.config_path) if self.config_path.exists() else None)
        self.sample_rate = self.voice.config.sample_rate
        logger.info("piper_voice_loaded", model=model_path.name, sample_rate=self.sample_rate)

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        chunks = []
        for chunk in self.voice.synthesize_stream_raw(text):
            chunks.append(chunk)
        raw_bytes = b"".join(chunks)
        int16_arr = np.frombuffer(raw_bytes, dtype=np.int16)
        float_arr = int16_arr.astype(np.float32) / 32768.0
        return float_arr, self.sample_rate


class EdgeTTSEngine(BaseTTSEngine):
    """Natural, expressive mascot TTS via Edge TTS (Ana cute cartoon/child neural voice)."""

    def __init__(self, voice: str = "en-US-AnaNeural", rate: str = "+18%", pitch: str = "+75Hz"):
        self.voice = voice
        self.rate = rate
        self.pitch = pitch
        self.sample_rate = 24000
        logger.info("edge_tts_engine_initialized", voice=self.voice, rate=self.rate, pitch=self.pitch)

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        import asyncio
        import edge_tts
        import av
        import io

        clean_text = clean_text_for_tts(text)
        if not clean_text:
            return np.zeros(0, dtype=np.float32), self.sample_rate

        async def _synth():
            communicate = edge_tts.Communicate(clean_text, self.voice, rate=self.rate, pitch=self.pitch)
            mp3_data = bytearray()
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    mp3_data.extend(chunk.get("data", b""))
            return mp3_data

        try:
            # Check if there is already a running event loop in the current thread
            has_running_loop = False
            try:
                loop = asyncio.get_running_loop()
                has_running_loop = loop.is_running()
            except RuntimeError:
                has_running_loop = False

            if has_running_loop:
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    mp3_bytes = pool.submit(lambda: asyncio.run(_synth())).result(timeout=10.0)
            else:
                # Direct async execution from dedicated synthesis thread
                mp3_bytes = asyncio.run(_synth())

            if not mp3_bytes:
                return np.zeros(0, dtype=np.float32), self.sample_rate

            container = av.open(io.BytesIO(mp3_bytes))
            frames = []
            sr = self.sample_rate
            for frame in container.decode(audio=0):
                sr = frame.sample_rate
                arr = frame.to_ndarray()
                if arr.ndim == 2:
                    arr = arr.mean(axis=0) if arr.shape[0] > 1 else arr[0]
                frames.append(arr)

            if not frames:
                return np.zeros(0, dtype=np.float32), sr

            audio = np.concatenate(frames)
            return audio.astype(np.float32), sr

        except Exception as e:
            logger.warning("edge_tts_synth_failed", error=str(e))
            raise e


class SAPIEngine(BaseTTSEngine):
    """Windows SAPI TTS engine via pyttsx3 (built-in fallback with cute pitch shift)."""

    def __init__(self, rate: int = 155, cute_mode: bool = True):
        self.rate = rate
        self.cute_mode = cute_mode
        self.sample_rate = 22050
        logger.info("sapi_engine_initialized", rate=self.rate, cute_mode=self.cute_mode)

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        clean_text = clean_text_for_tts(text)
        if not clean_text:
            return np.zeros(0, dtype=np.float32), self.sample_rate

        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass

        import pyttsx3
        import wave
        import tempfile

        # Generate audio into a temporary WAV file to extract raw float32 samples
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name

        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", self.rate)

            # Prefer female voice (like Zira, Eva) for higher base frequency
            try:
                voices = engine.getProperty("voices")
                for v in voices:
                    if any(k in v.name.lower() for k in ("zira", "female", "eva", "hazel", "helen")):
                        engine.setProperty("voice", v.id)
                        break
            except Exception:
                pass

            engine.save_to_file(clean_text, tmp_path)
            engine.runAndWait()

            with wave.open(tmp_path, "rb") as wf:
                sr = wf.getframerate()
                n_frames = wf.getnframes()
                raw_bytes = wf.readframes(n_frames)
                n_channels = wf.getnchannels()

            int16_arr = np.frombuffer(raw_bytes, dtype=np.int16)
            if n_channels > 1:
                # Average stereo to mono
                int16_arr = int16_arr.reshape(-1, n_channels).mean(axis=1).astype(np.int16)

            float_arr = int16_arr.astype(np.float32) / 32768.0

            # Pitch shift up for cute creature timbre if enabled
            if self.cute_mode:
                float_arr = cute_pitch_shift(float_arr, shift_factor=1.32)

            return float_arr, sr
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass


class StreamingTTSPlayer:
    """Orchestrates sentence synthesis queue and real-time audio playback with lip-sync."""

    def __init__(
        self,
        voice_model_path: Optional[str] = None,
        on_amplitude: Optional[Callable[[float], None]] = None,
        on_finished: Optional[Callable[[], None]] = None,
        engine_preference: Optional[str] = None,
        voice_name: Optional[str] = None,
        pitch: str = "+75Hz",
        rate: str = "+18%",
        cute_animal_mode: bool = True,
    ):
        self.on_amplitude = on_amplitude
        self.on_finished = on_finished
        self.pitch = pitch
        self.rate = rate
        self.cute_animal_mode = cute_animal_mode
        self.engine = self._init_engine(voice_model_path, engine_preference, voice_name=voice_name)
        self._fallback_engine = SAPIEngine(rate=155, cute_mode=cute_animal_mode)

        self._sentence_queue: queue.Queue[Optional[str]] = queue.Queue()
        self._audio_queue: queue.Queue[Optional[tuple[np.ndarray, int]]] = queue.Queue()

        self._interrupted = threading.Event()
        self._is_speaking = False
        self._playback_thread: Optional[threading.Thread] = None
        self._synthesis_thread: Optional[threading.Thread] = None
        self._stream = None

    def _init_engine(
        self,
        voice_model_path: Optional[str],
        engine_preference: Optional[str] = None,
        voice_name: Optional[str] = None,
    ) -> BaseTTSEngine:
        if os.environ.get("WINNY_MOCK_VOICE") == "1":
            return SAPIEngine(cute_mode=self.cute_animal_mode)

        pref = (engine_preference or os.environ.get("WINNY_TTS_ENGINE", "edge")).lower()

        # 1. Edge TTS default: adorable, expressive cartoon mascot voice
        if pref in ("edge", "edge_tts", "cloud", "natural", "cute", "cute_animal", "mascot"):
            voice = voice_name or "en-US-AnaNeural"
            try:
                return EdgeTTSEngine(voice=voice, rate=self.rate, pitch=self.pitch)
            except Exception as e:
                logger.warning("edge_tts_init_failed_fallback_sapi", error=str(e))

        # 2. Piper ONNX model if specified
        if voice_model_path and Path(voice_model_path).exists():
            try:
                return PiperEngine(Path(voice_model_path))
            except Exception as e:
                logger.warning("piper_init_failed_fallback_sapi", error=str(e))

        # 3. Piper model in localappdata
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            default_piper = Path(local_app) / "Winny" / "models" / "piper" / "en_US-amy-medium.onnx"
            if default_piper.exists():
                try:
                    return PiperEngine(default_piper)
                except Exception:
                    pass

        # 4. SAPI engine with cute pitch shift
        logger.info("tts_engine_selected", engine="sapi", rate=155, cute_mode=self.cute_animal_mode)
        return SAPIEngine(rate=155, cute_mode=self.cute_animal_mode)

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking or not self._sentence_queue.empty() or not self._audio_queue.empty()

    def start(self) -> None:
        """Start worker threads for synthesis and playback."""
        self._interrupted.clear()
        self._synthesis_thread = threading.Thread(target=self._synthesis_worker, daemon=True)
        self._playback_thread = threading.Thread(target=self._playback_worker, daemon=True)
        self._synthesis_thread.start()
        self._playback_thread.start()

    def feed_sentence(self, sentence: str) -> None:
        """Queue a sentence for synthesis."""
        cleaned = clean_text_for_tts(sentence)
        if not cleaned:
            return
        self._sentence_queue.put(cleaned)

    def finish(self) -> None:
        """Signal that no more sentences will arrive for this turn."""
        self._sentence_queue.put(None)

    def interrupt(self) -> None:
        """Immediately abort playback and clear queues (Barge-in under 150ms)."""
        logger.info("tts_barge_in_interruption")
        self._interrupted.set()

        # Clear sentence queue
        while not self._sentence_queue.empty():
            try:
                self._sentence_queue.get_nowait()
            except queue.Empty:
                break

        # Clear audio queue
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break

        # Abort sounddevice stream if active
        if self._stream:
            try:
                self._stream.abort()
            except Exception:
                pass

        self._is_speaking = False
        if self.on_amplitude:
            try:
                self.on_amplitude(0.0)
            except Exception:
                pass
        if self.on_finished:
            try:
                self.on_finished()
            except Exception:
                pass

    def _synthesis_worker(self) -> None:
        """Synthesize sentences sequentially in background."""
        while not self._interrupted.is_set():
            try:
                sentence = self._sentence_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if sentence is None:
                self._audio_queue.put(None)
                break

            if self._interrupted.is_set():
                break

            try:
                audio_arr, sr = self.engine.synthesize(sentence)
                if not self._interrupted.is_set():
                    self._audio_queue.put((audio_arr, sr))
            except Exception as e:
                logger.error("tts_synthesis_failed", sentence=sentence, error=str(e))
                # Fallback to SAPI if primary engine fails
                try:
                    if hasattr(self, "_fallback_engine") and self._fallback_engine:
                        audio_arr, sr = self._fallback_engine.synthesize(sentence)
                        if not self._interrupted.is_set():
                            self._audio_queue.put((audio_arr, sr))
                except Exception as fallback_e:
                    logger.error("tts_fallback_failed", error=str(fallback_e))

    def _playback_worker(self) -> None:
        """Play synthesized audio chunks with 30Hz amplitude calculation."""
        try:
            import sounddevice as sd
        except ImportError:
            sd = None

        while not self._interrupted.is_set():
            try:
                item = self._audio_queue.get(timeout=0.1)
            except queue.Empty:
                if self.on_amplitude:
                    try:
                        self.on_amplitude(0.0)
                    except Exception:
                        pass
                continue

            if item is None:
                self._is_speaking = False
                if self.on_amplitude:
                    try:
                        self.on_amplitude(0.0)
                    except Exception:
                        pass
                if self.on_finished:
                    try:
                        self.on_finished()
                    except Exception:
                        pass
                break

            audio_arr, sr = item
            if self._interrupted.is_set():
                break

            self._is_speaking = True
            chunk_size = int(sr / 30.0)  # 30 Hz updates (~33ms blocks)

            # Play audio block by block to compute real-time amplitude
            if sd and os.environ.get("WINNY_MOCK_VOICE") != "1":
                try:
                    with sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as stream:
                        self._stream = stream
                        for i in range(0, len(audio_arr), chunk_size):
                            if self._interrupted.is_set():
                                break
                            block = audio_arr[i : i + chunk_size]
                            if len(block) < chunk_size:
                                block = np.pad(block, (0, chunk_size - len(block)))

                            # Compute RMS amplitude for lip-sync
                            rms = calculate_rms(block)
                            if self.on_amplitude:
                                try:
                                    self.on_amplitude(rms)
                                except Exception:
                                    pass

                            stream.write(block)
                except Exception as e:
                    logger.error("playback_stream_error", error=str(e))
                finally:
                    self._stream = None
                    if self.on_amplitude:
                        try:
                            self.on_amplitude(0.0)
                        except Exception:
                            pass
            else:
                # Virtual / mock playback (simulate time progression for tests)
                for i in range(0, len(audio_arr), chunk_size):
                    if self._interrupted.is_set():
                        break
                    block = audio_arr[i : i + chunk_size]
                    rms = calculate_rms(block)
                    if self.on_amplitude:
                        self.on_amplitude(rms)
                    if os.environ.get("WINNY_MOCK_VOICE") == "1":
                        time.sleep(0.005)
                    else:
                        time.sleep(chunk_size / sr)
                if self.on_amplitude:
                    try:
                        self.on_amplitude(0.0)
                    except Exception:
                        pass

        self._is_speaking = False
        if self.on_amplitude:
            try:
                self.on_amplitude(0.0)
            except Exception:
                pass
