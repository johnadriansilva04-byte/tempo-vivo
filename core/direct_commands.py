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
from typing import Any, Callable, Dict, Optional

from voice.wakeword import _skeleton
import app_launcher


@dataclass
class DirectCommand:
    tool: str
    args: Dict[str, Any]
    reply: str
    reply_fail: str = "Não consegui executar isso agora."
    reply_fn: Optional[Callable[[Dict[str, Any]], str]] = None

    def render(self, result: Dict[str, Any]) -> str:
        """Spoken/printed reply for the tool result."""
        if not result.get("ok"):
            return self.reply_fail
        if self.reply_fn:
            try:
                return self.reply_fn(result)
            except Exception:
                pass
        return self.reply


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
        # "mostra a área de trabalho" means show the desktop, not open the
        # Desktop folder in Explorer. Let the desktop hotkey rule handle it.
        if "area de trabalho" in skel_tail and _skeleton(m.group(0)).lstrip().startswith("mostra"):
            return None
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

    # --- Relative volume: "aumenta o volume", "diminui o volume em 15" ---
    volume_up_re = re.compile(
        r"\b(?:aumenta(?:r)?|sobe(?:r)?|aumenta\s+o\s+volume)\s+(?:o\s+)?volume"
        r"(?:\s+(?:em|para|pra|a)\s*(\d{1,3}))?\b"
        r"|\bvolume\s+mais\s+alto\b"
    )
    volume_down_re = re.compile(
        r"\b(?:diminui(?:r)?|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:o\s+)?volume"
        r"(?:\s+(?:em|para|pra|a)\s*(\d{1,3}))?\b"
        r"|\bvolume\s+mais\s+baixo\b"
    )

    def volume_adjust(delta_sign: int):
        def build(m: "re.Match") -> Optional[DirectCommand]:
            raw = m.group(1) if m.groups() else None
            amount = int(raw) if raw else 10
            delta = delta_sign * max(1, min(100, amount))
            return DirectCommand(
                tool="adjust_volume",
                args={"delta": delta},
                reply="Volume aumentado." if delta > 0 else "Volume abaixado.",
            )

        return build

    rules.append((volume_up_re, volume_adjust(1)))
    rules.append((volume_down_re, volume_adjust(-1)))

    # --- Volume: "volume em 50", "coloca o volume em 70", "volume no máximo" ---
    volume_set_re = re.compile(
        r"\b(?:coloca|deixa|bota|poe|ajusta|define|muda|configura)\s+(?:o\s+)?volume"
        r"\s*(?:em|para|pra|a|no|=|:)?\s*(\d{1,3})\b"
        r"|\bvolume\s*(?:em|para|pra|a|=|:)\s*(\d{1,3})\b"
        r"|\bvolume\s+(\d{1,3})\b"
    )
    volume_max_re = re.compile(r"\bvolume\s+(?:no\s+|ao\s+)?maximo\b|\bvolume\s+100\b")
    volume_min_re = re.compile(r"\bvolume\s+(?:no\s+|ao\s+)?minimo\b|\bvolume\s+0\b")

    def volume_set_cmd(m: "re.Match") -> Optional[DirectCommand]:
        raw = next((g for g in m.groups() if g), None)
        if raw is None:
            return None
        level = max(0, min(100, int(raw)))
        return DirectCommand(
            tool="set_volume",
            args={"level": level},
            reply=f"Volume em {level}%.",
        )

    rules.append((volume_max_re, lambda _m: DirectCommand(
        tool="set_volume", args={"level": 100}, reply="Volume no máximo."
    )))
    rules.append((volume_min_re, lambda _m: DirectCommand(
        tool="set_volume", args={"level": 0}, reply="Volume zerado."
    )))
    rules.append((volume_set_re, volume_set_cmd))

    # --- Volume read: "qual o volume", "como tá o volume" ---
    volume_get_re = re.compile(
        r"\b(?:qual|quanto|como)\s+(?:e\s+|ta\s+|esta\s+)?(?:o\s+)?volume\b"
        r"|\bvolume\s+atual\b"
    )

    def volume_get_cmd(_m) -> Optional[DirectCommand]:
        def render(result: Dict[str, Any]) -> str:
            data = result.get("data") or {}
            if data.get("is_muted"):
                return "O som tá no mudo."
            return f"Volume em {data.get('volume_percent', 0)}%."

        return DirectCommand(
            tool="get_volume", args={}, reply="Consultando volume.", reply_fn=render
        )

    rules.append((volume_get_re, volume_get_cmd))

    # --- Mute / unmute ---
    unmute_re = re.compile(
        r"\b(?:desmuta(?:r)?|tira\s+o\s+mudo|sem\s+mudo|volta\s+o\s+som|"
        r"liga\s+o\s+som|com\s+som|desilencia(?:r)?)\b"
    )
    mute_re = re.compile(
        r"\b(?:silencia(?:r)?|muta(?:r)?|tira\s+o\s+som|desliga\s+o\s+som|"
        r"sem\s+som|poe\s+no\s+mudo|coloca\s+no\s+mudo)\b"
    )

    rules.append((unmute_re, lambda _m: DirectCommand(
        tool="mute_volume", args={"mute": False}, reply="Som de volta."
    )))
    rules.append((mute_re, lambda _m: DirectCommand(
        tool="mute_volume", args={"mute": True}, reply="Som no mudo."
    )))

    # --- Media keys: "pausa a música", "próxima faixa" ---
    media_next_re = re.compile(
        r"\b(?:proxima|proximo)\s+(?:musica|faixa|video)\b|\bpula\s+(?:a\s+)?(?:musica|faixa|essa)\b"
    )
    media_prev_re = re.compile(
        r"\b(?:musica|faixa|video)\s+anterior\b|\bvolta\s+(?:a\s+)?(?:musica|faixa)\b"
    )
    media_pause_re = re.compile(
        r"\b(?:pausa|pausar)\s+(?:a\s+|o\s+)?(?:musica|video|som)\b"
        r"|\b(?:continua|retoma|toca)\s+(?:a\s+|o\s+)?(?:musica|video)\b"
    )

    rules.append((media_next_re, lambda _m: DirectCommand(
        tool="media_next", args={}, reply="Próxima."
    )))
    rules.append((media_prev_re, lambda _m: DirectCommand(
        tool="media_prev", args={}, reply="Voltando."
    )))
    rules.append((media_pause_re, lambda _m: DirectCommand(
        tool="media_play_pause", args={}, reply="Feito."
    )))

    # --- Screenshot: "tira um print", "print da tela", "screenshot" ---
    screenshot_re = re.compile(
        r"\b(?:tira|tirar|faz|fazer)\s+(?:um\s+)?print\b"
        r"|\bprint\s+(?:da|de)\s+tela\b"
        r"|\bprinta(?:r)?\s+(?:a\s+)?tela\b"
        r"|\bscreenshot\b"
        r"|\bcaptura(?:r)?\s+(?:a\s+)?tela\b"
    )

    def screenshot_cmd(_m) -> Optional[DirectCommand]:
        def render(result: Dict[str, Any]) -> str:
            path = (result.get("data") or {}).get("path")
            return f"Print salvo em {path}." if path else "Print salvo."

        return DirectCommand(
            tool="save_screenshot", args={}, reply="Print salvo.", reply_fn=render
        )

    rules.append((screenshot_re, screenshot_cmd))

    # --- System stats: "status do sistema", "como tá o PC" ---
    stats_re = re.compile(
        r"\bstatus\s+do\s+sistema\b"
        r"|\bcomo\s+(?:ta|esta)\s+(?:o\s+)?(?:pc|computador|sistema)\b"
        r"|\buso\s+de\s+(?:cpu|ram|memoria)\b"
        r"|\bestatisticas\s+do\s+(?:pc|sistema)\b"
    )

    def stats_cmd(_m) -> Optional[DirectCommand]:
        def render(result: Dict[str, Any]) -> str:
            data = result.get("data") or {}
            cpu = (data.get("cpu") or {}).get("usage_percent", 0)
            mem = data.get("memory") or {}
            return (
                f"CPU em {cpu}%, RAM {mem.get('percent', 0)}% "
                f"({mem.get('free_gb', 0)} GB livres). De pé há {data.get('uptime', '?')}."
            )

        return DirectCommand(
            tool="system_stats", args={}, reply="PC de pé.", reply_fn=render
        )

    rules.append((stats_re, stats_cmd))

    # --- Websites que são sempre no navegador ---
    SITE_URLS = {
        "instagram": "https://www.instagram.com",
        "facebook": "https://www.facebook.com",
        "meta": "https://www.meta.com",
        "linkedin": "https://www.linkedin.com",
        "telegram": "https://web.telegram.org",
        "whatsapp web": "https://web.whatsapp.com",
        "disney": "https://www.disneyplus.com",
        "prime video": "https://www.primevideo.com",
        "prime": "https://www.primevideo.com",
        "hbo": "https://www.max.com",
        "crunchyroll": "https://www.crunchyroll.com",
        "tiktok": "https://www.tiktok.com",
        "pinterest": "https://br.pinterest.com",
        "kwai": "https://www.kwai.com",
        "netflix": "https://www.netflix.com",
        "twitch": "https://www.twitch.tv",
        "reddit": "https://www.reddit.com",
        "amazon": "https://www.amazon.com.br",
        "mercado livre": "https://www.mercadolivre.com.br",
        "chatgpt": "https://chatgpt.com",
        "claude": "https://claude.ai",
        "gemini": "https://gemini.google.com",
        "maps": "https://maps.google.com",
        "gmail": "https://mail.google.com",
        "drive": "https://drive.google.com",
        "tradutor": "https://translate.google.com",
        "stackoverflow": "https://stackoverflow.com",
        "stack overflow": "https://stackoverflow.com",
        "stackover": "https://stackoverflow.com",
        "stack over": "https://stackoverflow.com",
        "overflow": "https://stackoverflow.com",
        "orkfro": "https://stackoverflow.com",
        "mdn": "https://developer.mozilla.org/pt-BR/",
        "em de ene": "https://developer.mozilla.org/pt-BR/",
        "devdocs": "https://devdocs.io",
        "npm": "https://www.npmjs.com",
        "pypi": "https://pypi.org",
        "docker hub": "https://hub.docker.com",
        "postman": "https://www.postman.com",
        "insomnia": "https://insomnia.rest",
        "railway": "https://railway.app",
        "render": "https://render.com",
        "neon": "https://neon.tech",
        "firebase": "https://console.firebase.google.com",
        "n8n": "https://app.n8n.cloud",
        "n8": "https://app.n8n.cloud",
        "n oito n": "https://app.n8n.cloud",
        "make": "https://www.make.com",
        "meik": "https://www.make.com",
        "zapier": "https://zapier.com",
        "zapi": "https://zapier.com",
        "github actions": "https://github.com/features/actions",
        "git actions": "https://github.com/features/actions",
        "notion": "https://www.notion.so",
        "trello": "https://trello.com",
        "jira": "https://www.atlassian.com/software/jira",
        "linear": "https://linear.app",
        # work-mode catalog — same sites, also work as plain commands
        "github": "https://github.com",
        "git hub": "https://github.com",
        "openhands": "https://app.openhands.dev",
        "open hands": "https://app.openhands.dev",
        "supabase": "https://supabase.com/dashboard",
        "supa base": "https://supabase.com/dashboard",
        "vercel": "https://vercel.com",
        "versel": "https://vercel.com",
        "verssel": "https://vercel.com",
        "verseu": "https://vercel.com",
        "cloudflare": "https://dash.cloudflare.com",
        "cloud flare": "https://dash.cloudflare.com",
        "cloud": "https://dash.cloudflare.com",
        "oracle": "https://cloud.oracle.com",
        "oracle cloud": "https://cloud.oracle.com",
        "oraculo": "https://cloud.oracle.com",
    }
    site_alts = "|".join(sorted(SITE_URLS, key=len, reverse=True))
    site_re = re.compile(
        rf"\b(?:abre|abrir|entra|entrar|vai|ir|acessa|acessar|open)\s+"
        rf"(?:(?:o|a|no|na|em)\s+)?(?:site\s+(?:d[aeo]\s+|do\s+|da\s+|de\s+)?)?"
        rf"({site_alts})\b[:\s-]*(.*)$"
    )

    def site_cmd(m: "re.Match") -> Optional[DirectCommand]:
        name = _skeleton(m.group(1)).strip()
        url = SITE_URLS.get(name) or SITE_URLS.get(m.group(1).lower())
        if not url:
            return None
        query = m.group(2).strip(" ,.!?")
        if query:
            url = f"{url}/search?q={query.replace(' ', '+')}"
        return DirectCommand(
            tool="open_url_default_browser",
            args={"url": url},
            reply=f"Abrindo {name.title()}.",
        )

    rules.append((site_re, site_cmd))

    # --- Lock PC ---
    lock_re = re.compile(
        r"\b(?:bloqueia|bloquear|trava|travar|lock)\s+(?:o\s+|a\s+)?"
        r"(?:pc|computador|maquina|máquina|tela|windows|notebook|laptop)\b|"
        r"\b(?:bloqueia|trava)\s*$"
    )

    def lock_cmd(_m):
        return DirectCommand("lock_pc", {}, "Bloqueando.")

    rules.append((lock_re, lock_cmd))

    # --- Desktop / task manager ---
    desktop_re = re.compile(
        r"\b(?:minimiza|minimizar|esconde|esconder)\s+(?:tudo|todas\s+as\s+janelas|as\s+janelas)\b"
        r"|\b(?:mostra|mostrar)\s+(?:a\s+)?area\s+de\s+trabalho\b"
    )

    rules.append((desktop_re, lambda _m: DirectCommand(
        "press_hotkey", {"hotkey": "win+d"}, "Área de trabalho."
    )))

    taskmgr_re = re.compile(
        r"\b(?:abre|abrir|inicia|iniciar|mostra|mostrar)\s+"
        r"(?:o\s+|a\s+)?(?:gerenciador\s+de\s+tarefas|task\s+manager)\b"
    )

    rules.append((taskmgr_re, lambda _m: DirectCommand(
        "open_app", {"app_name_or_path": "taskmgr"}, "Gerenciador de tarefas aberto."
    )))

    # --- Timer: "timer de 5 minutos", "cronômetro de 10 min" ---
    _NUM_WORDS_PT = {
        "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3,
        "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
        "nove": 9, "dez": 10, "quinze": 15, "vinte": 20, "trinta": 30,
        "quarenta": 40, "cinquenta": 50, "sessenta": 60,
    }

    def _parse_minutes(text: str) -> Optional[float]:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:min|minutos?|m\b)", text)
        if m:
            return float(m.group(1).replace(",", "."))
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:hora|horas|h\b)", text)
        if m:
            return float(m.group(1).replace(",", ".")) * 60
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:seg|segundos?|s\b)", text)
        if m:
            return float(m.group(1).replace(",", ".")) / 60
        for w, v in _NUM_WORDS_PT.items():
            if re.search(rf"\b{w}\b", text):
                if re.search(r"hora", text):
                    return v * 60.0
                if re.search(r"segundo", text):
                    return v / 60.0
                return float(v)
        return None

    timer_re = re.compile(
        r"\b(?:timer|cronometro|cronômetro|temporizador|countdown|contagem)\b.*|"
        r"\b(?:em|daqui a)\s+\d+\s*(?:min|minutos?|seg|segundos?)\b.*(?:avisa|avise|me avisa|alarme|alerta|timer|bip|som)"
    )

    _DURATION_RE = re.compile(
        r"(?:de|pra|para|em|daqui(?:\s+a)?)?\s*\d+[\d.,]*\s*"
        r"(?:minutos?|min|horas?|segundos?|m|h|s)\b"
    )

    def _strip_duration(text: str) -> str:
        return _DURATION_RE.sub(" ", text)

    def timer_cmd(m: "re.Match") -> Optional[DirectCommand]:
        mins = _parse_minutes(m.group(0))
        if not mins or mins <= 0:
            return None
        # label = text after "de/pra/para", minus the duration itself
        cleaned = _strip_duration(m.group(0))
        label_m = re.search(r"(?:de|pra|para)\s+(.+)$", cleaned)
        label = label_m.group(1).strip(" ,.!?") if label_m else "Timer"
        if not label or re.fullmatch(r"(?:timer|cronometro|cronômetro|temporizador|countdown|contagem)", label):
            label = "Timer"
        return DirectCommand(
            "set_timer",
            {"minutes": mins, "label": label[:60]},
            f"Timer de {mins:g} minutos ligado.",
        )

    rules.append((timer_re, timer_cmd))

    # --- Reminder: "me lembra em 10 minutos de pagar conta" ---
    remind_re = re.compile(r"\b(?:me lembra|me lembre|lembra|lembrete|avisa|avise)\b(.*)$")

    def remind_cmd(m: "re.Match") -> Optional[DirectCommand]:
        text = m.group(0)
        mins = _parse_minutes(text)
        if mins is None or mins <= 0:
            return None
        task_m = re.search(r"(?:de|pra|para|que)\s+(.+)$", _strip_duration(text))
        task = task_m.group(1).strip(" ,.!?") if task_m else "Lembrete"
        if len(task) < 3:
            task = "Lembrete"
        hours = mins / 60.0
        unit = "hours" if hours >= 1 else "minutes"
        amount = hours if hours >= 1 else mins
        return DirectCommand(
            "set_reminder",
            {"text": task, "trigger_at": f"in {amount:g} {unit}"},
            f"Lembrete marcado: {task}.",
        )

    rules.append((remind_re, remind_cmd))

    # --- Running apps: "quais apps estão abertos", "o que tá aberto" ---
    running_re = re.compile(
        r"\b(?:quais|que)\s+(?:apps?|programas?|janelas?)\s+"
        r"(?:estao|estão|tao|tão|tem)\s+(?:abertos?|abertas?|rodando)\b"
        r"|\bo\s+que\s+(?:ta|tá|esta|está)\s+(?:aberto|rodando)\b"
    )

    def running_cmd(_m) -> Optional[DirectCommand]:
        def render(result: Dict[str, Any]) -> str:
            data = result.get("data") or {}
            apps = data.get("apps") or []
            names = []
            for app in apps:
                name = app.get("name") or app.get("window_title") or ""
                if name and name not in names:
                    names.append(name)
            if not names:
                return "Nenhuma janela visível agora."
            shown = ", ".join(names[:8])
            total = data.get("total_apps", len(apps))
            return f"{total} janelas abertas: {shown}."

        return DirectCommand(
            tool="list_running_apps",
            args={"visible_windows_only": True, "max_results": 30},
            reply="Olhando as janelas.",
            reply_fn=render,
        )

    rules.append((running_re, running_cmd))

    # --- Active window: "qual janela tá aberta", "em que app eu tô" ---
    active_re = re.compile(
        r"\b(?:qual|que)\s+(?:janela|app|programa)\s+"
        r"(?:ta|tá|esta|está)\s+(?:aberto|aberta|ativo|ativa|em\s+foco)\b"
        r"|\bem\s+que\s+(?:app|janela|programa)\s+eu\s+(?:to|tô|estou)\b"
    )

    def active_cmd(_m) -> Optional[DirectCommand]:
        def render(result: Dict[str, Any]) -> str:
            data = result.get("data") or {}
            title = data.get("title") or "sem título"
            proc = data.get("process_name") or "processo desconhecido"
            return f"Você está em {proc}: {title}."

        return DirectCommand(
            tool="get_active_window",
            args={},
            reply="Olhando a janela ativa.",
            reply_fn=render,
        )

    rules.append((active_re, active_cmd))

    # --- Dev/automation apps: explicit aliases beat fuzzy Start Menu lookup ---
    dev_apps = {
        r"vscode|vs\s*code|visual\s+studio\s+code": ("code", "VS Code"),
        r"cursor": ("cursor", "Cursor"),
        r"windsurf": ("windsurf", "Windsurf"),
        r"terminal(?:\s+do\s+windows)?|windows\s+terminal": ("wt", "terminal"),
        r"powershell": ("powershell", "PowerShell"),
        r"cmd|prompt\s+de\s+comando|command\s+prompt": ("cmd", "Prompt de Comando"),
        r"docker(?:\s+desktop)?": ("docker desktop", "Docker"),
        r"postman": ("postman", "Postman"),
        r"insomnia": ("insomnia", "Insomnia"),
        r"dbeaver": ("dbeaver", "DBeaver"),
        r"obsidian": ("obsidian", "Obsidian"),
    }
    dev_app_re = re.compile(
        r"^\s*(?:abre|abrir|inicia|iniciar|executa|executar|roda|rodar|open|launch)\s+"
        r"(?:o\s+|a\s+|um\s+|uma\s+)?(" + "|".join(dev_apps) + r")\s*$"
    )

    def dev_app_cmd(m: "re.Match") -> Optional[DirectCommand]:
        key = _skeleton(m.group(1))
        for pat, (target, display) in dev_apps.items():
            if re.fullmatch(pat, key):
                return DirectCommand(
                    tool="open_app",
                    args={"app_name_or_path": target},
                    reply=f"Abrindo {display}.",
                )
        return None

    rules.append((dev_app_re, dev_app_cmd))

    # --- Science & research fast paths (read-only, no LLM) ---
    def weather_reply(result: Dict[str, Any]) -> str:
        d = result.get("data") or {}
        temp = d.get("temperature")
        if temp is None:
            return "Não consegui ver o clima agora."
        return (
            f"{d.get('city', 'Aqui')}: {temp}°C, {d.get('condition', 'tempo indefinido')}. "
            f"Máxima {d.get('max', '--')}°C, mínima {d.get('min', '--')}°C."
        )

    weather_re = re.compile(
        r"\b(?:como\s+(?:ta|esta)\s+(?:o\s+)?(?:tempo|clima)"
        r"|(?:qual\s+)?(?:o\s+)?clima|temperatura)\b"
        r"(?:\s+(?:em|no|na|de)\s+(.+))?$"
    )

    def weather_cmd(m: "re.Match") -> Optional[DirectCommand]:
        text = _skeleton(m.string)
        if re.search(r"\b(?:cpu|processador|gpu|placa|hardware)\b", text):
            return None
        city = (m.group(1) or "").strip(" ,.!?")
        city = re.sub(r"^(?:por favor|pf|pra mim|para mim)\s+", "", city)
        return DirectCommand(
            tool="get_weather",
            args={"city": city},
            reply="Vendo o clima.",
            reply_fail="Não consegui ver o clima agora.",
            reply_fn=weather_reply,
        )

    rules.append((weather_re, weather_cmd))

    def papers_reply(result: Dict[str, Any]) -> str:
        d = result.get("data") or {}
        items = d.get("results") or []
        if not items:
            return "Não achei artigos agora."
        parts = ["Achei estes artigos:"]
        for i, paper in enumerate(items[:3], 1):
            authors = ", ".join((paper.get("authors") or [])[:2])
            year = paper.get("year") or "s/ data"
            cites = paper.get("citations")
            cite_text = f"; {cites} citações" if cites else ""
            parts.append(f"{i}. {paper.get('title')} ({year}){(' — ' + authors) if authors else ''}{cite_text}.")
        if items[0].get("url"):
            parts.append(f"Link do primeiro: {items[0]['url']}")
        return " ".join(parts)

    papers_re = re.compile(
        r"\b(?:pesquisa|pesquisar|pesquise|busca|buscar|procura|procurar|acha|achar"
        r"|me\s+(?:mostra|manda|traz))\s+(?:por\s+)?(?:"
        r"(?:artigos?|papers?|estudos?|pesquisas?)(?:\s+(?:cientific[oa]s?|academic[oa]s?))?"
        r"|(?:cientific[oa]s?|academic[oa]s?)"
        r")\s*(?:sobre|de|em|a\s+respeito\s+de)?\s*(.+)$"
    )

    def papers_cmd(m: "re.Match") -> Optional[DirectCommand]:
        query = m.group(1).strip(" ,.!?")
        query = re.sub(r"^(?:por favor|pf|pra mim|para mim)\s+", "", query)
        if not query:
            return None
        return DirectCommand(
            tool="search_papers",
            args={"query": query, "limit": 3},
            reply="Procurando artigos.",
            reply_fail="Não achei artigos agora.",
            reply_fn=papers_reply,
        )

    rules.append((papers_re, papers_cmd))

    papers_bare_re = re.compile(
        r"^(?:me\s+)?(?:mostra|manda|traz|busca)?\s*"
        r"(?:(?:artigos?|papers?|estudos?)(?:\s+(?:cientific[oa]s?|academic[oa]s?))?"
        r"|(?:cientific[oa]s?|academic[oa]s?))\s+"
        r"(?:sobre|de|em)\s+(.+)$"
    )
    rules.append((papers_bare_re, papers_cmd))

    def quake_reply(result: Dict[str, Any]) -> str:
        d = result.get("data") or {}
        events = d.get("events") or []
        if not events:
            return "Nenhum sismo acima do limite agora."
        parts = [f"{len(events)} sismos recentes:"]
        for event in events[:3]:
            parts.append(f"{event['magnitude']} em {event['place']}.")
        return " ".join(parts)

    quake_re = re.compile(r"\b(?:terremotos?|sismos?|abalos?\s+sismicos?)\b")

    def quake_cmd(m: "re.Match") -> DirectCommand:
        text = _skeleton(m.string)
        period = "week" if "semana" in text else "month" if re.search(r"\bmes\b", text) else "day"
        mag = 4.5
        mag_match = re.search(r"(?:magnitude|acima\s+de)\s*(\d+(?:[.,]\d+)?)", text)
        if mag_match:
            mag = float(mag_match.group(1).replace(",", "."))
        return DirectCommand(
            tool="get_earthquakes",
            args={"period": period, "min_magnitude": mag, "limit": 5},
            reply="Vendo os sismos.",
            reply_fail="Não consegui consultar os sismos.",
            reply_fn=quake_reply,
        )

    rules.append((quake_re, quake_cmd))

    def iss_reply(result: Dict[str, Any]) -> str:
        d = result.get("data") or {}
        if d.get("latitude") is None:
            return "Não consegui achar a ISS."
        return (
            f"ISS em {d['latitude']}, {d['longitude']} — "
            f"{d.get('altitude_km')} km de altitude, {d.get('velocity_kmh')} km/h."
        )

    iss_re = re.compile(r"\b(?:iss|estacao\s+espacial)\b")

    rules.append((iss_re, lambda _m: DirectCommand(
        tool="get_iss_location", args={}, reply="Procurando a ISS.",
        reply_fail="Não consegui falar com a ISS.", reply_fn=iss_reply,
    )))

    def space_reply(result: Dict[str, Any]) -> str:
        d = result.get("data") or {}
        if d.get("kp") is None:
            return "Não consegui ler o clima espacial."
        return f"Kp {d['kp']}: {d.get('level', 'sem leitura')}."

    space_re = re.compile(r"\b(?:clima\s+espacial|tempestades?\s+solar(?:es)?|aurora\s+boreal|kp\s*index)\b")

    rules.append((space_re, lambda _m: DirectCommand(
        tool="get_space_weather", args={}, reply="Lendo o clima espacial.",
        reply_fail="Não consegui ler o clima espacial.", reply_fn=space_reply,
    )))

    def convert_reply(result: Dict[str, Any]) -> str:
        d = result.get("data") or {}
        if d.get("result") is None:
            return "Não consegui converter."
        return f"{d['value']} {d['from']} = {d['formatted']}."

    unit_re = re.compile(
        r"\b(?:converte|converter|transforma|transformar)\s+"
        r"(-?\d+(?:[.,]\d+)?)\s*([a-z°µ/²³]+)\s+(?:em|para|pra)\s+([a-z°µ/²³]+)"
    )

    def unit_cmd(m: "re.Match") -> DirectCommand:
        return DirectCommand(
            tool="convert_units",
            args={
                "value": float(m.group(1).replace(",", ".")),
                "from_unit": m.group(2),
                "to_unit": m.group(3),
            },
            reply="Convertendo.",
            reply_fail="Não consegui converter essas unidades.",
            reply_fn=convert_reply,
        )

    rules.append((unit_re, unit_cmd))

    def calc_reply(result: Dict[str, Any]) -> str:
        d = result.get("data") or {}
        if d.get("formatted") is None:
            return "Não consegui calcular."
        return f"{d.get('expression', '')} = {d['formatted']}."

    calc_re = re.compile(
        r"\b(?:quanto\s+(?:e|eh)|calcula|calcular|resultado\s+de)\s+(.+)$"
    )

    def calc_cmd(m: "re.Match") -> Optional[DirectCommand]:
        expr = m.group(1).strip(" ,.!?")
        if not re.search(r"\d", expr):
            return None
        if not re.fullmatch(r"[0-9a-z\s+\-*/().,^%]+", expr):
            return None
        return DirectCommand(
            tool="calculate",
            args={"expression": expr},
            reply="Calculando.",
            reply_fail="Não consegui calcular essa expressão.",
            reply_fn=calc_reply,
        )

    rules.append((calc_re, calc_cmd))

    bare_math_re = re.compile(r"^\s*(-?\d+(?:\.\d+)?(?:\s*[+\-*/^%]\s*-?\d+(?:\.\d+)?)+)\s*$")

    rules.append((bare_math_re, calc_cmd))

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
