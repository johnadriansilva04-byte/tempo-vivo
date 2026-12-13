"""Direct voice commands — fast path that skips the LLM entirely.

Matches normalized pt-BR command text against a small set of reliable
patterns and maps them straight to tool calls. Anything that doesn't
match falls through to the full orchestrator/LLM pipeline.

Add new commands by appending rules to RULES — keep them specific so
they never shadow real conversation.
"""

import os
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

from voice.wakeword import _skeleton


@dataclass
class DirectCommand:
    tool: str
    args: Dict[str, Any]
    reply: str
    reply_fail: str = "Não consegui executar isso agora."


def _devin_path() -> str:
    return os.path.expandvars(
        r"%LOCALAPPDATA%\Programs\Devin\Devin.exe"
    )


# Each rule: (compiled regex on skeleton text, builder(match) -> DirectCommand|None)
def _build_rules():
    rules = []

    # --- Google: "abre o google", "google", "pesquisa no google X", "google X" ---
    google_re = re.compile(
        r"(?:^|\b)(?:abre\s+(?:o\s+|a\s+)?|abrir\s+(?:o\s+|a\s+)?)?"
        r"(?:google|googlar|googles?)\b[:\s-]*(.*)$"
    )

    def google_cmd(m: "re.Match") -> Optional[DirectCommand]:
        query = m.group(1).strip(" ,.!?")
        # strip filler words whisper often adds
        query = re.sub(r"^(?:por favor|pf|pra mim|para mim|no|na)\s+", "", query)
        # "abre o google chrome" -> just open the browser, don't search "chrome"
        query = re.sub(r"^(?:chrome|chromium|navegador|browser|edge)\b[:\s-]*", "", query).strip(" ,.!?")
        if query and not re.match(r"^(pesquisa|search|procura|procurar|busca|buscar)\b", query):
            query = "search " + query
        url = query if query else "google"
        return DirectCommand(
            tool="open_url_default_browser",
            args={"url": url},
            reply="Já abri o Google pra você.",
        )

    rules.append((google_re, google_cmd))

    # --- Devin: "abre o devin", "devin", "abre você", "sua janela" ---
    devin_re = re.compile(
        r"(?:^|\b)(?:abre\s+(?:o\s+|a\s+)?|abrir\s+(?:o\s+|a\s+)?)?"
        r"(?:devin|devím|devin ai)\b|"
        r"\b(?:abre|abrir)\s+(?:voce|você|vc|a si|o programa)\b"
    )

    def devin_cmd(_m) -> Optional[DirectCommand]:
        path = _devin_path()
        if not os.path.exists(path):
            return DirectCommand(
                tool="open_app",
                args={"app_name_or_path": "devin"},
                reply="Abri o Devin.",
            )
        return DirectCommand(
            tool="open_app",
            args={"app_name_or_path": path},
            reply="Abri o Devin pra você.",
        )

    rules.append((devin_re, devin_cmd))

    # --- Browser: "abre o navegador", "chrome", "edge" ---
    browser_re = re.compile(
        r"\b(?:abre|abrir)\s+(?:o\s+|a\s+)?(?:navegador|browser|internet)\b|"
        r"\b(?:abre|abrir)\s+(?:o\s+|a\s+)?(?:chrome|chromium|edge)\b"
    )

    def browser_cmd(_m) -> Optional[DirectCommand]:
        return DirectCommand(
            tool="open_url_default_browser",
            args={"url": "google"},
            reply="Navegador aberto.",
        )

    rules.append((browser_re, browser_cmd))

    # --- Notepad: "abre o bloco de notas", "notepad" ---
    notepad_re = re.compile(
        r"\b(?:abre|abrir|inicia|iniciar)\s+(?:o\s+|a\s+)?"
        r"(?:bloco\s+de\s+notas|notepad|bloco)\b|\bnotepad\b"
    )

    def notepad_cmd(_m) -> Optional[DirectCommand]:
        return DirectCommand(
            tool="open_app",
            args={"app_name_or_path": "notepad"},
            reply="Bloco de notas aberto.",
        )

    rules.append((notepad_re, notepad_cmd))

    # --- Calculator ---
    calc_re = re.compile(
        r"\b(?:abre|abrir|inicia|iniciar)\s+(?:o\s+|a\s+)?calculadora\b|\bcalculadora\b"
    )

    def calc_cmd(_m) -> Optional[DirectCommand]:
        return DirectCommand(
            tool="open_app",
            args={"app_name_or_path": "calc"},
            reply="Calculadora aberta.",
        )

    rules.append((calc_re, calc_cmd))

    # --- Time/date handled by LLM (get_time tool) — keep out of fast path ---

    return rules


_RULES = _build_rules()


def match_direct_command(text: str) -> Optional[DirectCommand]:
    """Return a DirectCommand if the text matches a fast-path rule."""
    if not text:
        return None
    skel = _skeleton(text)
    for regex, builder in _RULES:
        m = regex.search(skel)
        if m:
            cmd = builder(m)
            if cmd:
                return cmd
    return None
