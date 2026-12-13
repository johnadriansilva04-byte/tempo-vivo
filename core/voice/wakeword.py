"""Wake word and Push-to-Talk (PTT) management (Phase 3).

Supports:
- Push-to-Talk (PTT) triggered via keyboard shortcut or WebSocket event
- Continuous VAD listening with wake word ("Winny", "Hey Winny") detection
- Conversational follow-up mode (stays active for follow-up turns without repeating wake word)
"""

from enum import Enum
import re
import time
from typing import Callable, Optional
import structlog

logger = structlog.get_logger("winny.voice.wakeword")

DEFAULT_WAKE_WORDS = [
    "pracinha",
    "ei pracinha",
    "e ai pracinha",
    "e aí pracinha",
    "hey pracinha",
    "hi pracinha",
    "opa pracinha",
    "fala pracinha",
]

# pt-BR number words -> digits, so "câmbio três" matches code "cambio-3"
_NUM_WORDS = {
    "zero": "0", "um": "1", "uma": "1", "dois": "2", "duas": "2",
    "tres": "3", "quatro": "4", "cinco": "5", "seis": "6",
    "sete": "7", "oito": "8", "nove": "9",
}

_ACCENT_MAP = str.maketrans({
    "á": "a", "à": "a", "â": "a", "ã": "a", "ä": "a",
    "é": "e", "ê": "e", "ë": "e",
    "í": "i", "î": "i", "ï": "i",
    "ó": "o", "ô": "o", "õ": "o", "ö": "o",
    "ú": "u", "û": "u", "ü": "u",
    "ç": "c", "ñ": "n",
})


def _skeleton(text: str) -> str:
    """Lowercase, accent-stripped, length-preserving text for matching.

    Every accented char maps to exactly one ASCII char, so match indices
    still align with the original string.
    """
    return text.lower().translate(_ACCENT_MAP)


def _code_regex(code: str) -> "re.Pattern":
    """Build a regex for a radio code like 'cambio-3'.

    Tolerates separators (space, dash, dot) and spelled-out digits.
    """
    tokens = [t for t in re.split(r"[\s\-_.,]+", code.strip().lower()) if t]
    parts = []
    for tok in tokens:
        tok = tok.translate(_ACCENT_MAP)
        if tok.isdigit() and tok in _NUM_WORDS.values():
            digit = tok
            word = next((w for w, d in _NUM_WORDS.items() if d == digit), None)
            alts = [re.escape(tok)] + ([re.escape(word)] if word else [])
            parts.append("(?:" + "|".join(alts) + ")")
        else:
            parts.append(re.escape(tok))
    return re.compile(r"[\s\-_.,!?]*".join(parts), re.IGNORECASE)


class WakeMode(str, Enum):
    PUSH_TO_TALK = "ptt"
    ALWAYS_LISTENING = "continuous"
    CONVERSATION_FOLLOWUP = "followup"


class WakeWordManager:
    """Manages wake triggers, Push-to-Talk state, and conversation timeout."""

    def __init__(
        self,
        mode: WakeMode = WakeMode.PUSH_TO_TALK,
        wake_words: Optional[list[str]] = None,
        radio_codes: Optional[list[str]] = None,
        followup_timeout_seconds: float = 8.0,
        on_wake: Optional[Callable[[], None]] = None,
    ):
        self.mode = mode
        self.wake_words = [w.lower() for w in (wake_words or DEFAULT_WAKE_WORDS)]
        self.radio_codes = [c for c in (radio_codes or []) if c and c.strip()]
        self._code_res = {c: _code_regex(c) for c in self.radio_codes}
        self.followup_timeout_seconds = followup_timeout_seconds
        self.on_wake = on_wake

        self._ptt_active = False
        self._last_interaction_time: float = 0.0

    @property
    def is_ptt_active(self) -> bool:
        return self._ptt_active

    @property
    def is_in_followup(self) -> bool:
        """True if within the follow-up window after an assistant response."""
        if self._last_interaction_time <= 0:
            return False
        return (time.time() - self._last_interaction_time) < self.followup_timeout_seconds

    def start_ptt(self) -> None:
        """Triggered when Push-to-Talk button or hotkey is pressed."""
        self._ptt_active = True
        logger.info("ptt_started")
        if self.on_wake:
            try:
                self.on_wake()
            except Exception as e:
                logger.error("on_wake_callback_failed", error=str(e))

    def stop_ptt(self) -> None:
        """Triggered when Push-to-Talk button or hotkey is released."""
        self._ptt_active = False
        logger.info("ptt_stopped")

    def mark_interaction(self) -> None:
        """Extend the follow-up conversation window."""
        self._last_interaction_time = time.time()

    def clear_followup(self) -> None:
        """Reset the follow-up window."""
        self._last_interaction_time = 0.0

    def check_text_wake_word(self, text: str, is_ptt: bool = False) -> tuple[bool, str]:
        """Check if transcribed text contains a wake word or should be accepted.

        Returns:
            (is_accepted, cleaned_command_text)
        """
        cleaned = text.strip()
        lower = cleaned.lower()

        # If Push-to-Talk was used, accept any command directly
        if is_ptt or self._ptt_active:
            # Strip accidental wake word prefix or suffix if user said it anyway
            for ww in self.wake_words:
                if lower.startswith(ww):
                    cleaned = cleaned[len(ww):].lstrip(" ,.!?")
                    break
                elif lower.endswith(ww):
                    cleaned = cleaned[:-len(ww)].rstrip(" ,.!?")
                    break
            return True, cleaned

        # If in active follow-up conversation window, accept without wake word
        if self.is_in_followup:
            self.mark_interaction()
            return True, cleaned

        # In continuous listening mode, check for wake word prefix or suffix
        for ww in self.wake_words:
            # Match wake word at start of sentence: "Hey Winny, open Spotify"
            pattern_start = rf"^{re.escape(ww)}[\s,!?]*(.*)"
            match_start = re.match(pattern_start, lower, re.IGNORECASE)
            if match_start:
                remainder = cleaned[len(ww):].lstrip(" ,.!?")
                self.mark_interaction()
                return True, remainder

            # Match wake word at end of sentence: "What's the time, Winny?"
            pattern_end = rf"^(.*?)[\s,!?]*{re.escape(ww)}[\s.!?]*$"
            match_end = re.match(pattern_end, lower, re.IGNORECASE)
            if match_end:
                remainder = match_end.group(1).strip(" ,.!?")
                self.mark_interaction()
                return True, remainder

        # Radio-code mode: "Câmbio-3, Pracinha, abre o bloco de notas".
        # Requires BOTH a code and the name — code alone never activates.
        if self._code_res:
            skel = _skeleton(cleaned)
            for code, code_re in self._code_res.items():
                code_m = code_re.search(skel)
                if not code_m:
                    continue
                for ww in self.wake_words:
                    ww_m = re.search(rf"\b{re.escape(ww)}\b", skel)
                    if not ww_m:
                        continue
                    end = max(code_m.end(), ww_m.end())
                    remainder = cleaned[end:].lstrip(" ,.!?")
                    # If nothing follows, try text before the earlier match
                    if not remainder:
                        start = min(code_m.start(), ww_m.start())
                        remainder = cleaned[:start].rstrip(" ,.!?")
                    self.mark_interaction()
                    logger.info("radio_code_activated", code=code)
                    return True, remainder

        return False, cleaned
