"""Configuration loader for Pracinha.

Reads settings from pracinha.toml and secrets from Windows Credential Manager (keyring).
"""

import os
from pathlib import Path
from typing import List, Optional
import tomllib
from pydantic import BaseModel, Field
import keyring


def find_config_path() -> Path:
    """Locate pracinha.toml (or legacy winny.toml) by walking up from cwd or module root."""
    cwd = Path.cwd()
    module_root = Path(__file__).resolve().parent.parent
    names = ["pracinha.toml", "winny.toml"]
    candidates = []
    for base in (cwd, cwd.parent, cwd.parent.parent, module_root):
        for name in names:
            candidates.append(base / name)
    for c in candidates:
        if c.exists():
            return c
    return cwd / "pracinha.toml"


class UserConfig(BaseModel):
    name: str = "João"


class LLMConfig(BaseModel):
    provider: str = "openai-compatible"  # "claude", "cloudflare", "9router", "groq", "ollama", "openai-compatible"
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    fast: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    smart: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    local: str = "qwen2.5:7b-instruct"
    max_steps: int = 12
    local_only: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    # Ordered fallback brains tried when the primary provider fails
    # (401, 429 quota, 5xx, timeout). Names: groq, gemini, openrouter.
    # Each needs its API key stored (env <NAME>_API_KEY or Credential Manager).
    fallbacks: List[str] = Field(default_factory=list)


class VoiceConfig(BaseModel):
    wake_word: str = "pracinha"
    radio_codes: List[str] = Field(default_factory=lambda: ["cambio-3"])
    wake_mode: str = "ptt"  # "ptt" = mic opens only on trigger; "continuous" = wake word always on
    language: str = "pt"
    ptt_hotkey: str = "Ctrl+Shift+Space"
    stt_model: str = "tiny"
    stt_compute_type: str = "auto"   # auto -> int8 on CPU, float16 on CUDA
    stt_cpu_threads: int = 0         # 0 = auto (min(8, os.cpu_count()))
    stt_beam_size: int = 1           # 1 is the fastest usable setting
    vad_silence_ms: int = 400        # trailing silence that ends an utterance
    vad_threshold: float = 0.5
    tts_voice: str = "pt-BR-FranciscaNeural"
    tts_engine: str = "edge"
    tts_pitch: str = "+0Hz"
    tts_rate: str = "+0%"
    cute_animal_mode: bool = False
    speak_replies: bool = True


class SafetyConfig(BaseModel):
    allow_roots: List[str] = Field(default_factory=lambda: ["~"])
    expert_mode: bool = False
    confirm_t2: bool = True
    undo_retention_days: int = 7


class PathsConfig(BaseModel):
    data_dir: str = "%LOCALAPPDATA%/Pracinha"


class ProactiveConfig(BaseModel):
    enabled: bool = True
    morning_briefing: bool = True
    morning_briefing_time: str = "08:30"
    file_watchers: bool = True
    idle_sleep_seconds: int = 300
    weather_city: str = "auto"


class PresenceConfig(BaseModel):
    enabled: bool = True
    auto_switch: bool = True
    idle_seconds_full: int = 45      # inactivity before fullscreen presence
    idle_seconds_compact: int = 8    # debounce before shrinking on activity
    fullscreen_form: str = "eye"     # "eye" | "cobra" | "auto"


class WinnyConfig(BaseModel):
    user: UserConfig = Field(default_factory=UserConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    paths: PathsConfig = Field(default_factory=PathsConfig)
    proactive: ProactiveConfig = Field(default_factory=ProactiveConfig)
    presence: PresenceConfig = Field(default_factory=PresenceConfig)

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "WinnyConfig":
        cfg_path = path or find_config_path()
        if not cfg_path.exists():
            return cls()

        with open(cfg_path, "rb") as f:
            data = tomllib.load(f)
        return cls(**data)

    def get_api_key(self, service: str = "anthropic") -> Optional[str]:
        """Retrieve API key from env or Windows Credential Manager."""
        env_var = f"{service.upper()}_API_KEY"
        val = os.environ.get(env_var)
        if val:
            return val

        try:
            return keyring.get_password("pracinha", f"{service}_api_key")
        except Exception:
            return None

    def set_api_key(self, service: str, key: str) -> None:
        """Store an API key into Windows Credential Manager."""
        keyring.set_password("pracinha", f"{service}_api_key", key)
