"""Measure Whisper latency on this PC (BUG 2 evidence).

    cd core
    uv run python scripts/bench_stt.py --seconds 3
    uv run python scripts/bench_stt.py --wav C:\\caminho\\fala.wav

Prints the real-time factor (RTF). Lower is better: RTF 1.0 means
transcription took as long as the audio itself.
"""

import argparse
from pathlib import Path
import sys
import time
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import WinnyConfig
from voice.stt import WhisperTranscriber


def _read_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise SystemExit("Use um WAV mono 16-bit.")
        if wf.getframerate() != 16000:
            raise SystemExit(f"Use 16000 Hz (arquivo tem {wf.getframerate()} Hz).")
        data = wf.readframes(wf.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def _record(seconds: float) -> np.ndarray:
    import sounddevice as sd

    print(f"Gravando {seconds:.0f}s... fale agora.")
    audio = sd.rec(int(seconds * 16000), samplerate=16000, channels=1, dtype="float32")
    sd.wait()
    return audio[:, 0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wav", help="WAV mono 16 kHz 16-bit")
    parser.add_argument("--seconds", type=float, default=3.0)
    args = parser.parse_args()

    cfg = WinnyConfig.load()
    vc = cfg.voice
    transcriber = WhisperTranscriber(
        model_size=vc.stt_model,
        compute_type=vc.stt_compute_type,
        cpu_threads=vc.stt_cpu_threads,
        beam_size=vc.stt_beam_size,
    )

    audio = _read_wav(args.wav) if args.wav else _record(args.seconds)
    audio_len = len(audio) / 16000.0

    load_start = time.perf_counter()
    transcriber.preload()
    load_ms = (time.perf_counter() - load_start) * 1000

    start = time.perf_counter()
    text = transcriber.transcribe(audio)
    elapsed_ms = (time.perf_counter() - start) * 1000
    rtf = (elapsed_ms / 1000.0) / max(audio_len, 0.01)

    print()
    print(f"modelo:       {vc.stt_model} ({vc.stt_compute_type})")
    print(f"audio:        {audio_len:.2f}s")
    print(f"carga:        {load_ms:.0f}ms (só na primeira vez)")
    print(f"transcrição:  {elapsed_ms:.0f}ms")
    print(f"RTF:          {rtf:.2f}x")
    print(f"texto:        {text!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
