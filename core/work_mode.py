"""Work/leisure mode flow — deterministic, no LLM needed.

Trigger phrases (pt-BR, wake word already stripped by the caller):

    "modo trabalho" / "ativar modo trabalho" / "iniciar modo lazer" ...
        -> she asks which tools he wants today (enters pending state)
    "modo trabalho, github e vercel" / "modo trabalho abrir o curso"
        -> mode + picks in the same breath: opens immediately
    while pending:
        "github, vercel, oracle"  -> opens just those
        "abrir todos" / "todos"   -> opens the whole catalog, staggered
        "cancela" / "deixa"       -> exits pending

Command vs. question rule: the mode bigram only fires at the start of
the utterance or right after an intent verb (ativar, iniciar, entrar,
abrir, bota, coloca, ponha, ligar). If the phrase shows up inside a
question ("me tira uma dúvida sobre modo de trabalho") it is NOT a
trigger — the turn falls through to the normal pipeline.
"""

import difflib
import re
import threading
import time
import webbrowser
from typing import Dict, List, Optional, Tuple

from voice.wakeword import _skeleton

# ---------------------------------------------------------------------------
# Catalogs — add sites/apps here; voice names map to (label, url_or_path).
# ---------------------------------------------------------------------------

TRABALHO: List[Tuple[str, str]] = [
    ("GitHub", "https://github.com"),
    ("OpenHands", "https://app.openhands.dev"),
    ("Supabase", "https://supabase.com/dashboard"),
    ("Vercel", "https://vercel.com"),
    ("Cloudflare", "https://dash.cloudflare.com"),
    ("Oracle Cloud", "https://cloud.oracle.com"),
]

LAZER: List[Tuple[str, str]] = [
    ("Netflix", "https://www.netflix.com"),
    ("Spotify", "https://open.spotify.com"),
    ("YouTube", "https://www.youtube.com"),
    ("Twitch", "https://www.twitch.tv"),
]

PROGRAMACAO: List[Tuple[str, str]] = [
    ("GitHub", "https://github.com"),
    ("Stack Overflow", "https://stackoverflow.com"),
    ("MDN", "https://developer.mozilla.org/pt-BR/"),
    ("OpenHands", "https://app.openhands.dev"),
    ("Vercel", "https://vercel.com"),
    ("Cloudflare", "https://dash.cloudflare.com"),
]

AUTOMACAO: List[Tuple[str, str]] = [
    ("n8n", "https://app.n8n.cloud"),
    ("Make", "https://www.make.com"),
    ("Zapier", "https://zapier.com"),
    ("GitHub Actions", "https://github.com/features/actions"),
    ("OpenHands", "https://app.openhands.dev"),
]

def _build_aliases(sites: List[Tuple[str, str]]) -> Dict[str, int]:
    """Map every spoken alias to a site index for one catalog."""
    table: Dict[str, int] = {}
    for idx, (label, _url) in enumerate(sites):
        base = _skeleton(label)
        table[base] = idx
        for word in base.split():
            if len(word) >= 3:
                table[word] = idx
    return table


TRABALHO_ALIASES = _build_aliases(TRABALHO)
# extra aliases whisper might produce (indexes follow TRABALHO order)
TRABALHO_ALIASES.update({
    "git": 0, "git hub": 0,
    "openhands": 1, "open hands": 1,
    "supa": 2, "supa base": 2,
    "versel": 3, "verssel": 3, "verselzinho": 3, "vercelzinho": 3,
    "verseu": 3,
    "cloud": 4, "cloud flare": 4, "nuvem": 4,
    "clouji": 4, "clody": 4, "cloudy": 4, "clau": 4, "claud": 4,
    "oraculo": 5,
})
# lazer aliases: same builder but indexes restart at 0 for its own list
LAZER_ALIASES: Dict[str, int] = {}
for _idx, (_label, _url) in enumerate(LAZER):
    _base = _skeleton(_label)
    LAZER_ALIASES[_base] = _idx
    for _w in _base.split():
        if len(_w) >= 3:
            LAZER_ALIASES[_w] = _idx
LAZER_ALIASES.update({
    "netflix": 0, "spotify": 1, "youtube": 2, "yt": 2,
    "twitch": 3,
})

PROGRAMACAO_ALIASES = _build_aliases(PROGRAMACAO)
PROGRAMACAO_ALIASES.update({
    "git": 0, "git hub": 0,
    "stack": 1, "stack overflow": 1, "stackover": 1,
    "mdn": 2, "documentacao": 2, "documentação": 2, "docs": 2,
    "openhands": 3, "open hands": 3,
    "versel": 4, "vercel": 4,
    "cloud": 5, "cloudflare": 5,
})

AUTOMACAO_ALIASES = _build_aliases(AUTOMACAO)
AUTOMACAO_ALIASES.update({
    "n8n": 0, "n8": 0, "n oito n": 0, "ene oito ene": 0,
    "make": 1, "makecom": 1, "meik": 1,
    "zapier": 2, "zapi": 2, "zap": 2,
    "actions": 3, "github actions": 3, "git actions": 3,
    "openhands": 4, "open hands": 4,
})

# Whisper mishears "modo" constantly (moto, modelo, modos...).
_MODE_WORDS = {
    "trabalho": "trabalho", "trampo": "trabalho",
    "lazer": "lazer", "folga": "lazer",
    "programacao": "programacao", "programação": "programacao",
    "dev": "programacao", "codigo": "programacao", "código": "programacao",
    "automacao": "automacao", "automação": "automacao",
    "fluxo": "automacao", "fluxos": "automacao",
}
_MODE_RE = re.compile(
    r"\b(?:modos?|motos?|modelos?|modelhos?|modes?)[\s,]+(?:de\s+|do\s+)?"
    r"(trabalho|lazer|trampo|folga|programacao|programação|dev|codigo|código|"
    r"automacao|automação|fluxos?)\b"
)
# "nome de trabalho" only counts at the very start — mid-sentence
# "qual o nome de trabalho" is a question, not a trigger.
_MODE_MISHEAR_RE = re.compile(
    r"^\s*(?:nome|moto|modelo|modos?)\s+de\s+"
    r"(trabalho|lazer|trampo|folga|programacao|programação|dev|codigo|código|"
    r"automacao|automação|fluxos?)\b"
)
_INTENT_RE = re.compile(
    r"\b(?:ativa\w*|inicia\w*|iniciar|entrar?|entrar\s+em|abr\w+|bot\w+|coloc\w+|ponh\w+|lig\w+|modo)\b"
)
_QUESTION_RE = re.compile(
    r"\b(?:d[uú]vida|pergunta|porque|por\s*que|como|quando|onde|qual|quais|"
    r"sera|ser[aá]|me\s+(?:tira|explica|diz|conta|fala)|explica|significa|"
    r"quer\s+dizer|significa)\b"
)
_ALL_RE = re.compile(r"\b(?:todos|todas|everything|all|completo|inteiro)\b")
_CANCEL_RE = re.compile(r"\b(?:cancela\w*|cancelar|deixa|esquece\w*|nada|parar?|sair|fechar\s+modo)\b")

_PENDING_TIMEOUT_S = 90.0

_pending_mode: Optional[str] = None       # "trabalho" | "lazer"
_pending_since: float = 0.0


_CATALOGS = {
    "trabalho": TRABALHO,
    "lazer": LAZER,
    "programacao": PROGRAMACAO,
    "automacao": AUTOMACAO,
}
_ALIASES = {
    "trabalho": TRABALHO_ALIASES,
    "lazer": LAZER_ALIASES,
    "programacao": PROGRAMACAO_ALIASES,
    "automacao": AUTOMACAO_ALIASES,
}


def _sites_for(mode: str) -> List[Tuple[str, str]]:
    return _CATALOGS.get(mode, TRABALHO)


def _aliases_for(mode: str) -> Dict[str, int]:
    return _ALIASES.get(mode, TRABALHO_ALIASES)


def _open_staggered(urls: List[str], interval: float = 1.8) -> None:
    """Open URLs one by one in the background so she answers instantly."""

    def _run() -> None:
        for url in urls:
            try:
                webbrowser.open(url)
            except Exception:
                pass
            time.sleep(interval)

    threading.Thread(target=_run, daemon=True).start()


_FUZZY_STOPWORDS = {
    "modo", "modos", "moto", "motos", "modelo", "modelos", "programacao",
    "programação", "automacao", "automação", "trabalho", "lazer", "trampo",
    "folga", "dev", "codigo", "código", "fluxo", "fluxos", "abre", "abrir",
    "inicia", "iniciar", "ativa", "ativar", "entra", "entrar", "acessa",
    "acessar", "para", "pra", "por", "favor", "com", "sem", "mais", "menos",
    "todos", "todas", "quero", "queria", "agora", "hoje", "tambem", "também",
    "pracinha", "entendeu", "mesmo", "coisa", "aqui", "essa", "esse", "isso",
}


def _match_sites(text: str, mode: str) -> List[Tuple[str, str]]:
    """Find catalog sites mentioned in the utterance, in catalog order.

    Exact aliases win. If the user is speaking fast (or Whisper mangles a
    name), a conservative fuzzy pass catches words like "orkfro" -> overflow
    or "versel" -> vercel without turning normal conversation into a launch.
    """
    skel = " " + _skeleton(text) + " "
    sites = _sites_for(mode)
    aliases = _aliases_for(mode)
    found: List[Tuple[str, str]] = []
    seen = set()
    # longest aliases first so "open hands" beats "open"
    for alias in sorted(aliases, key=len, reverse=True):
        idx = aliases[alias]
        if idx in seen:
            continue
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", skel):
            seen.add(idx)
            found.append(sites[idx])

    # Conservative fuzzy pass for rushed/misheard names. Only long tokens,
    # only long aliases, same initial, and a high-ish similarity floor.
    fuzzy_aliases = [a for a in aliases if len(a) >= 5 and a not in _FUZZY_STOPWORDS]
    for word in skel.split():
        if len(word) < 5 or word in _FUZZY_STOPWORDS:
            continue
        match = difflib.get_close_matches(word, fuzzy_aliases, n=1, cutoff=0.55)
        if not match:
            continue
        alias = match[0]
        idx = aliases[alias]
        if idx in seen:
            continue
        if word[0] != alias[0] and not word.startswith(alias[:2]):
            continue
        seen.add(idx)
        found.append(sites[idx])

    found.sort(key=lambda item: sites.index(item))
    return found


def is_pending() -> bool:
    """True while she waits for the user to pick tools for a mode."""
    global _pending_mode, _pending_since
    if _pending_mode is None:
        return False
    if time.monotonic() - _pending_since > _PENDING_TIMEOUT_S:
        _pending_mode = None
        return False
    return True


def _catalog_names(mode: str) -> str:
    seen = []
    for label, _ in _sites_for(mode):
        if label not in seen:
            seen.append(label)
    return ", ".join(seen)


def handle(text: str) -> Optional[str]:
    """Process one utterance. Returns a reply to speak, or None to pass on."""
    global _pending_mode, _pending_since
    if not text:
        return None
    skel = _skeleton(text)

    # ---- 1. explicit mode trigger ----
    m = _MODE_RE.search(skel) or _MODE_MISHEAR_RE.search(skel)
    if m:
        raw_mode = m.group(1)
        mode = _MODE_WORDS.get(raw_mode, "trabalho")

        # question guard: any doubt/question wording wins over the mode
        # trigger — "pra iniciar modo de trabalho, mas antes me tire uma
        # dúvida" is a question first, mode never activates.
        intent = bool(_INTENT_RE.search(skel))
        question = bool(_QUESTION_RE.search(skel))
        compact = len(skel.split()) <= 6

        is_command = (intent or compact) and not question
        if not is_command:
            return None

        # same-utterance picks: "modo trabalho, github e vercel"
        picks = _match_sites(text, mode)
        wants_all = bool(_ALL_RE.search(skel)) or re.search(r"\babrir\s+(?:tudo|todos|todas)\b", skel)

        if wants_all and not picks:
            _pending_mode = None
            urls = []
            seen = set()
            for _label, url in _sites_for(mode):
                if url not in seen:
                    seen.add(url)
                    urls.append(url)
            _open_staggered(urls)
            return "Abrindo tudo, um por um. Vai mexendo."

        if picks:
            _pending_mode = None
            _open_staggered([u for _l, u in picks])
            names = ", ".join(label for label, _url in picks)
            return f"Abrindo {names}."

        # bare trigger -> enter pending and ask
        _pending_mode = mode
        _pending_since = time.monotonic()
        return (
            f"Modo {_mode_name(mode)}. Quais ferramentas? "
            f"{_catalog_names(mode)}. "
            "Fala os nomes, 'todos', ou 'cancela'."
        )

    # ---- 2. pending mode: parse the answer ----
    if _pending_mode is not None:
        if time.monotonic() - _pending_since > _PENDING_TIMEOUT_S:
            _pending_mode = None
            return None
        mode = _pending_mode

        if _CANCEL_RE.search(skel):
            _pending_mode = None
            return f"Beleza, saindo do modo {_mode_name(mode)}."

        picks = _match_sites(text, mode)
        wants_all = bool(_ALL_RE.search(skel))

        if wants_all and not picks:
            _pending_mode = None
            urls = []
            seen = set()
            for _label, url in _sites_for(mode):
                if url not in seen:
                    seen.add(url)
                    urls.append(url)
            _open_staggered(urls)
            return "Abrindo tudo, um por um. Vai mexendo."

        if picks:
            _pending_mode = None
            _open_staggered([u for _l, u in picks])
            names = ", ".join(label for label, _url in picks)
            return f"Abrindo {names}."

        return (
            "Não peguei. Fala os nomes que eu tenho mapeados: "
            f"{_catalog_names(mode)}. Ou 'abrir todos', ou 'cancela'."
        )

    return None


def _mode_name(mode: str) -> str:
    return {
        "trabalho": "trabalho",
        "lazer": "lazer",
        "programacao": "programação",
        "automacao": "automação",
    }.get(mode, "trabalho")
