"""Tests for the voice latency fixes (BUG 2 / BUG 4)."""

import threading
import time

import numpy as np

from voice.audio import AudioInputManager
from voice.turn_queue import SerialTurnQueue


def test_turn_queue_processes_every_utterance_in_order():
    processed = []
    done = threading.Event()

    def handler(audio_id, is_ptt):
        time.sleep(0.02)
        processed.append((audio_id, is_ptt))
        if len(processed) == 3:
            done.set()

    queue = SerialTurnQueue(handler, maxsize=4)
    queue.start()
    try:
        assert queue.submit((1, False)) is True
        assert queue.submit((2, False)) is True
        assert queue.submit((3, True)) is True
        assert done.wait(2.0), f"only processed {processed}"
        assert processed == [(1, False), (2, False), (3, True)]
    finally:
        queue.stop()


def test_turn_queue_keeps_newest_utterance_when_full():
    processed = []
    release = threading.Event()
    started = threading.Event()

    def handler(value):
        started.set()
        release.wait(2.0)
        processed.append(value)

    queue = SerialTurnQueue(handler, maxsize=1)
    queue.start()
    try:
        queue.submit(1)
        assert started.wait(1.0)
        # Worker is blocked; these pile up and the queue keeps only the newest.
        queue.submit(2)
        queue.submit(3)
        release.set()
        deadline = time.time() + 2.0
        while len(processed) < 2 and time.time() < deadline:
            time.sleep(0.01)
        assert processed == [1, 3]
    finally:
        queue.stop()


def test_audio_callback_handoff_does_not_block_on_slow_vad():
    received = []
    done = threading.Event()

    def slow_vad(frame):
        time.sleep(0.002)
        received.append(frame)
        if len(received) == 200:
            done.set()

    manager = AudioInputManager(on_frame=slow_vad)
    manager._start_worker()
    try:
        start = time.perf_counter()
        for i in range(200):
            manager._push_frame(np.zeros(320, dtype=np.float32))
        push_elapsed = time.perf_counter() - start

        # Producer must return immediately even though the consumer is slow.
        assert push_elapsed < 0.2, push_elapsed
        assert done.wait(3.0), f"processed only {len(received)} frames"
        assert manager.dropped_frames == 0
    finally:
        manager._worker_stop.set()
        manager._worker.join(timeout=1.0)


def _ptt_session(monkeypatch):
    monkeypatch.setenv("WINNY_MOCK_VOICE", "1")
    from voice.session import VoiceSession
    from voice.wakeword import WakeMode

    return VoiceSession(orchestrator=object(), wake_mode=WakeMode.PUSH_TO_TALK)


def test_ptt_mode_keeps_mic_closed_until_trigger(monkeypatch):
    vs = _ptt_session(monkeypatch)
    try:
        vs.start(open_mic=False)
        assert vs._is_active is True
        assert vs.audio_input.is_running is False

        vs.start()
        assert vs.audio_input.is_running is True

        vs.stop_listening()
        assert vs.audio_input.is_running is False
        assert vs._is_active is True

        vs.start()
        assert vs.audio_input.is_running is True
    finally:
        vs.stop()


def test_ptt_watchdog_closes_mic_when_vad_never_fires(monkeypatch):
    vs = _ptt_session(monkeypatch)
    vs.ptt_max_seconds = 0.05
    try:
        vs.start()
        vs.handle_ptt_press()
        assert vs.audio_input.is_running is True

        deadline = time.time() + 1.5
        while vs.wake_manager.is_ptt_active and time.time() < deadline:
            time.sleep(0.02)

        assert vs.wake_manager.is_ptt_active is False
        assert vs.audio_input.is_running is False
    finally:
        vs.stop()
