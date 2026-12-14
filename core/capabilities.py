"""Deterministic capability/help replies.

Keeps "o que você sabe fazer?" out of the LLM: the answer is fixed, fast
and always lists what is actually wired in this build.
"""

import re
from typing import Optional

from voice.wakeword import _skeleton

_HELP_RE = re.compile(
    r"^\s*(?:me\s+)?(?:ajuda|ajude|socorro)\s*[.!?]*\s*$"
    r"|\b(?:quais|que)\s+(?:comandos|funcoes|funções|recursos)\b"
    r"|\bo\s+que\s+(?:voce|você|vc)\s+(?:sabe|pode|consegue)\s+(?:fazer|faz)\b"
    r"|\bo\s+que\s+(?:da|dá)\s+pra\s+(?:fazer|voce fazer|você fazer)\b"
    r"|\b(?:lista|mostra)\s+(?:de\s+)?comandos\b"
    r"|\bcomandos\s+(?:cientificos|científicos)\b"
    r"|\bcomandos\s+de\s+(?:programacao|programação|automacao|automação|voz|pc|sistema|ciencia|ciência|pesquisa)\b"
    r"|\b(?:suas|tuas)\s+(?:funcoes|funções|capacidades)\b"
)

_PROGRAMMING_RE = re.compile(
    r"\b(?:comandos|funcoes|funções|recursos)\s+de\s+"
    r"(?:programacao|programação|codigo|código|dev)\b"
)
_AUTOMATION_RE = re.compile(
    r"\b(?:comandos|funcoes|funções|recursos)\s+de\s+"
    r"(?:automacao|automação|fluxos?|n8n|zapier|make)\b"
)
_VOICE_RE = re.compile(r"\bcomandos\s+de\s+(?:voz|radio|rádio)\b")
_SCIENCE_RE = re.compile(
    r"\b(?:comandos|funcoes|funções|recursos)\s+de\s+(?:ciencia|ciência|pesquisa|cientificos?|científicos?)\b"
)


def is_help_request(text: str) -> bool:
    return bool(_HELP_RE.search(text or ""))


def handle(text: str) -> Optional[str]:
    """Return a short capability briefing, or None when it is not a help request."""
    if not text or not is_help_request(text):
        return None
    skel = _skeleton(text)

    if _PROGRAMMING_RE.search(skel):
        return (
            "Kit de programação: abro VSCode, Cursor, terminal, PowerShell e CMD; "
            "abro GitHub, Stack Overflow, MDN e documentação; pesquiso erro no Google; "
            "leio, crio, movo e organizo arquivos; rodo comandos no terminal com confirmação. "
            "Fala 'modo programação' que eu abro o pacote de dev."
        )
    if _AUTOMATION_RE.search(skel):
        return (
            "Kit de automação: abro n8n, Make, Zapier, GitHub Actions e OpenHands; "
            "organizo downloads, crio pastas, leio e escrevo arquivos, crio regras de arquivo "
            "e disparo lembretes. Fala 'modo automação' que eu abro o kit de fluxos."
        )
    if _VOICE_RE.search(skel):
        return (
            "Na voz: me chama pelo nome, uso códigos de rádio tipo Câmbio-3, "
            "e aceito ordens curtas. Exemplos: 'Pracinha, que horas são?', "
            "'Câmbio-3, abre o bloco de notas', 'modo trabalho', 'conta uma piada'."
        )
    if _SCIENCE_RE.search(skel):
        return (
            "Kit científico: busco artigos no OpenAlex e PubMed, vejo clima com Open-Meteo, "
            "terremotos do USGS, posição da ISS, clima espacial da NOAA, converto unidades "
            "e calculo expressões. Tudo sem chave de API. "
            "Exemplos: 'pesquisa artigos sobre grafeno', 'clima em São Paulo', "
            "'terremotos de hoje', 'onde tá a ISS', 'converte 10 km em milhas'."
        )

    return (
        "Sou a Pracinha, sua copilota de desktop. Eu abro programas, pastas e sites; "
        "pesquiso no Google e no YouTube; controlo volume, mídia, print, timer e lembrete; "
        "leio e organizo arquivos; travo o PC; rodo PowerShell e CMD com confirmação; "
        "e tenho visão pra clicar e digitar quando o resto falha. "
        "Também pesquiso artigos científicos, clima, terremotos, ISS, clima espacial, "
        "converto unidades e faço cálculos. "
        "Tenho modos trabalho, lazer, programação e automação. "
        "Peça 'comandos de programação' ou 'comandos de automação' pra ver o kit. "
        "E se quiser rir, só pedir uma piada."
    )
