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
from datetime import datetime
from typing import Any, Dict, Optional

from voice.wakeword import _skeleton
import app_launcher


@dataclass
class DirectCommand:
    tool: str
    args: Dict[str, Any]
    reply: str
    reply_fail: str = "Não consegui executar isso agora."


_WEEKDAYS_PT = [
    "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
    "sexta-feira", "sábado", "domingo",
]

_MONTHS_PT = [
    "", "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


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

    # --- YouTube: "abre o youtube", "youtube lofi", "pesquisa no youtube X" ---
    yt_re = re.compile(
        r"(?:^|\b)(?:abre\s+(?:o\s+|a\s+)?|abrir\s+(?:o\s+|a\s+)?)?"
        r"(?:youtube|yt)\b[:\s-]*(.*)$"
    )

    def yt_cmd(m: "re.Match") -> Optional[DirectCommand]:
        query = m.group(1).strip(" ,.!?")
        query = re.sub(r"^(?:por favor|pf|pra mim|para mim)\s+", "", query)
        url = ("youtube " + query) if query else "youtube"
        return DirectCommand(
            tool="open_url_default_browser",
            args={"url": url},
            reply="YouTube aberto." if not query else f"Pesquisando '{query}' no YouTube.",
        )

    rules.append((yt_re, yt_cmd))

    # --- Special folders: "abre a pasta de downloads", "documentos", "área de trabalho" ---
    folder_map = {
        r"downloads?": "Downloads",
        r"documentos?|documents?": "Documents",
        r"area de trabalho|desktop|área de trabalho": "Desktop",
        r"imagens?|pictures?|fotos?": "Pictures",
        r"musicas?|músicas?|music": "Music",
        r"videos?|vídeos?": "Videos",
    }
    folder_re = re.compile(
        r"\b(?:abre|abrir|inicia|iniciar|mostra|mostrar|vai para|ir para|entra em|entrar em)\s+"
        r"(?:o\s+|a\s+|as\s+|os\s+|na\s+|no\s+|em\s+)?(?:pasta\s+(?:de|do|da)\s+|pasta\s+)?(.+?)\s*$"
    )

    def folder_cmd(m: "re.Match") -> Optional[DirectCommand]:
        tail = m.group(1).strip(" ,.!?")
        skel_tail = _skeleton(tail)
        for pat, folder in folder_map.items():
            if re.fullmatch(pat, skel_tail) or re.search(rf"\b{pat}\b", skel_tail):
                return DirectCommand(
                    tool="open_path",
                    args={"path": folder},
                    reply=f"Abrindo a pasta {folder}.",
                )
        return None

    rules.append((folder_re, folder_cmd))

    # --- Time: "que horas são", "horário" ---
    time_re = re.compile(r"\b(?:que horas|hora atual|horario|horário|hora sao|horas são)\b")

    def time_cmd(_m) -> Optional[DirectCommand]:
        now = datetime.now()
        return DirectCommand(
            tool="get_time",
            args={},
            reply=f"São {now.strftime('%H:%M')}, {_WEEKDAYS_PT[now.weekday()]}.",
        )

    rules.append((time_re, time_cmd))

    # --- Date: "que dia é hoje", "data de hoje" ---
    date_re = re.compile(r"\b(?:que dia|data de hoje|dia de hoje|dia é hoje|dia e hoje)\b")

    def date_cmd(_m) -> Optional[DirectCommand]:
        now = datetime.now()
        return DirectCommand(
            tool="get_time",
            args={},
            reply=(
                f"Hoje é {_WEEKDAYS_PT[now.weekday()]}, "
                f"{now.day} de {_MONTHS_PT[now.month]} de {now.year}."
            ),
        )

    rules.append((date_re, date_cmd))

    # --- Universal app opener (LAST): "abre o X", "inicia o X", "executa X" ---
    # Resolves any Start Menu shortcut — CapCut, Cursor, Docker, etc.
    open_re = re.compile(
        r"^\s*(?:abre|abrir|inicia|iniciar|executa|execute|open|launch|sobe|rodar|roda|liga|ligar)"
        r"\s+(?:o\s+|a\s+|as\s+|os\s+|um\s+|uma\s+)?(.+?)\s*$"
    )

    def app_cmd(m: "re.Match") -> Optional[DirectCommand]:
        name = m.group(1).strip(" ,.!?")
        # Never hijack URLs, files or folder-ish phrases
        if re.search(r"(https?://|www\.|\\|\.exe\b|\.lnk\b|pasta|arquivo|file)", name, re.I):
            return None
        found = app_launcher.find_app(name)
        if not found:
            return None
        display, lnk = found
        # Store apps resolve to "uri:spotify:" — pass the bare URI to open_app
        target = lnk[4:] if lnk.startswith("uri:") else lnk
        return DirectCommand(
            tool="open_app",
            args={"app_name_or_path": target},
            reply=f"Abrindo {display}.",
        )

    rules.append((open_re, app_cmd))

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
