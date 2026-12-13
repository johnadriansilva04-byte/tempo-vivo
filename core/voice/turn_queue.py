"""Serial turn queue for voice commands.

Whisper on CPU can take seconds to transcribe, and the old pipeline simply
dropped any speech that ended while a turn was in flight. This queue keeps
those utterances and processes them one at a time, in order.
"""

import queue
import threading
from typing import Any, Callable, Optional
import structlog

logger = structlog.get_logger("winny.voice.turn_queue")


class SerialTurnQueue:
    """Runs submitted items sequentially on a single worker thread."""

    def __init__(self, handler: Callable[..., Any], maxsize: int = 4):
        self._handler = handler
        self._queue: "queue.Queue[Any]" = queue.Queue(maxsize=maxsize)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    @property
    def pending(self) -> int:
        return self._queue.qsize()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="pracinha-turn-queue", daemon=True)
        self._thread.start()

    def submit(self, item: Any) -> bool:
        """Enqueue an item. If full, drop the oldest to make room for the newest."""
        try:
            self._queue.put_nowait(item)
            return True
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
                self._queue.put_nowait(item)
            except queue.Empty:
                pass
            logger.warning("turn_queue_overflow_dropped_oldest")
            return False

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if isinstance(item, tuple):
                    self._handler(*item)
                else:
                    self._handler(item)
            except Exception as e:
                logger.error("turn_queue_handler_error", error=str(e))
            finally:
                self._queue.task_done()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=timeout)
            self._thread = None
