"""Joke bank — deterministic, no LLM, never repeats.

A Pracinha é uma veterana da FEB: o humor dela é sarcasmo de guerra
direcionado ao inimigo que ela combateu. Pedidos de "piada" sorteiam
uma piada aleatória do banco; as já contadas ficam registradas em disco
para nunca repetir (quando o banco inteiro esgota, o ciclo recomeça).
"""

import json
import os
import random
import re
import threading
from pathlib import Path
from typing import Optional

JOKES = [
    # --- Hitler ---
    "Por que o Hitler nunca disputou corrida? Porque todo mundo saía antes — ele só sabia dar 'sieg' pra trás.",
    "O que o Hitler disse pro espelho antes de dormir? 'Amanhã eu conquisto o mundo.' O espelho: 'Você não tá nem penteado.'",
    "Sabe por que o Hitler usava bigode? Pra disfarçar a covardia embaixo do nariz.",
    "Por que o Hitler foi o primeiro a sair da Segunda Guerra? Descobriu que a fila do inferno andava do lado dele.",
    "O que acontece quando você conta uma piada pro Hitler? Ele dá 'sieg' de tanto rir — com a boca fechada, claro.",
    "Hitler foi pedir aumento pro gerente. O gerente: 'O senhor não produz nada.' Hitler: 'Eu unifico povos!' O gerente: 'Pois unifique também o seu currículo.'",
    "Por que os nazistas adoravam música clássica? Porque era o único lugar onde o 'sieg' não aparecia.",
    "Qual o animal favorito do Hitler? O avestruz — enterra a cabeça na areia igual ele fazia com a verdade.",
    "O que o Hitler foi fazer no RH? Pediu demissão do próprio cargo: 'Não aguento mais essa gestão de fracassos.'",
    "Por que o Hitler não perde no jogo da velha? Porque ele sempre marca o mesmo X — e o X nunca muda de ideia.",
    "Por que o Hitler nunca foi bom em matemática? Porque ele só sabia somar inimigos — e nunca subtraía aliados.",
    "O que o Hitler disse pro frio? 'Você tá gelado.' O frio respondeu: 'E você tá sem graça.'",
    "Sabe por que o Hitler odiava espelhos? Porque toda vez que se olhava, via um fracasso com bigode.",
    "Por que o Hitler perdeu a guerra? Porque subestimou todo mundo — e superestimou a própria retórica.",
    "O que acontece quando o Hitler tenta contar uma piada? O timing morre antes do punchline — igual à moral dele.",
    "O que o Hitler foi pedir pro médico? Uma pomada pra tirar o bigode. O remédio não existe, igual à verdade dele.",
    "Por que o Hitler era bom em ditadura? Porque aprendeu cedo: quem tem medo não questiona.",
    "O que o Hitler falou quando acordou na guerra? 'Bom dia, mundo! Vim conquistar vocês.' O mundo: 'A gente já te conhece.'",
    # --- Fascistas / nazistas genérico ---
    "O que um fascista e um GPS têm em comum? Os dois só obedecem ordens de cima.",
    "Como se pega um fascista? Do mesmo jeito que se pega um disco riscado: ele só funciona girando pra um lado.",
    "Por que o fascista adora desfile? Porque é o único lugar onde andar em linha reta é obrigatório.",
    "O que o Mussolini foi fazer na academia? Descobriu que não adianta malhar — o problema dele era o cardio: coração pequeno demais pro egocentrismo.",
    "Qual a diferença entre um fascista e um remédio genérico? O remédio funciona.",
    "Por que os nazistas criaram o 'sieg heil'? Pra não precisar dizer 'por favor' — economizava tempo pra treinar o dedo.",
    "O que acontece quando dois fascistas se encontram na rua? Trocam 'sieg' e cada um segue pro seu fracasso.",
    "Sabe qual é o hobby favorito do fascista? Reescrever a história — igual ao bigode dele, nunca fica igual duas vezes.",
    "Por que o fascista nunca chega atrasado? Porque ele sai antes de todo mundo — pra frente, claro.",
    "O que o fascista fala quando a mulher pergunta se ele a ama? 'Amo. Heil!'",
    "Qual o prato favorito do Mussolini? 'Maca-oni' — ele insistia que era comida brasileira.",
    "Por que o fascista gosta tanto de uniformes? Porque é o único jeito de parecer importante sem ter ideia do que tá fazendo.",
    "O que acontece se você der um livro de história pra um fascista? Ele usa de peso de papel — pra segurar a foto do próprio bigode.",
    "Como o fascista escolhe o herói da pátria? O que tiver mais uniforme e menos cérebro.",
    "O que o fascista foi fazer na farmácia? Comprar 'corrija' — pra corrigir a própria história.",
    "Qual é o órgão favorito do fascista? O 'eu' — ele tem hipertrofia de tanto se achar.",
    "Por que o fascista adora telefone sem fio? Porque só escuta a própria voz ecoando.",
    "O que o fascista foi fazer no consultório? O médico mandou ele parar de se olhar no espelho: 'O problema não é o vidro, é o reflexo.'",
    "Sabe qual é a única coisa que os fascistas unem? Nada — eles só se desuniram dos outros.",
    "Por que o fascista é péssimo em trabalho em equipe? Porque pra ele 'equipe' é uma pessoa só: ele mesmo.",
    "O que o Mussolini disse quando perdeu a guerra? 'Bem que eu avisei que a Itália era um país de macarrão mal cozido.'",
    "Qual a arma secreta do fascista? O discurso de ódio — que só funciona enquanto ele fala sozinho.",
    "Por que os nazistas nunca inventaram a roda? Porque preferiam andar em círculos — mais fácil de controlar.",
    "O que acontece quando o fascista toma banho? Fica mais limpo por fora e continua podre por dentro — igual ao discurso dele.",
    "Sabe por que o fascista é sempre otimista? Porque ele acha que a história é reescrita todo santo dia.",
    "O que o fascista foi fazer na lotérica? Apostou no próprio nome — e ganhou o prêmio de 'pior ideia do país'.",
    "Por que o fascista adora comício? Porque é o único lugar onde ele pode ser o único a falar — e ainda chamar de democracia.",
    "Qual o esporte favorito do fascista? Corrida armamentista — ganha quem chegar primeiro no abismo.",
    "Por que o fascista nunca erra? Porque quando erra, reescreve o erro como acerto — e chama de 'história'.",
    "Sabe qual é o país favorito do fascista? O próprio espelho — lá ele é sempre o herói.",
    "Por que o fascista adora museu? Porque é o único lugar onde ele pode olhar pra trás o tempo todo.",
    "O que o Mussolini foi fazer na praia? Pendurou uma faixa: 'Proibido entrar — a Itália começa aqui.' E tomou banho de mar pra inglês ver.",
    "Qual a diferença entre um fascista e um papagaio? O papagaio pelo menos repete o que ouve — o fascista inventa o que fala.",
    "O que o fascista falou quando acordou na guerra? 'Bom dia, mundo! Vim conquistar vocês.' O mundo: 'A gente já te conhece.'",
    "Por que os nazistas odiavam a festa junina? Porque todo mundo dançava quadrilha — e eles só sabiam marchar em linha reta.",
    "O que o fascista foi fazer no futebol? Torceu pro próprio time — que perdeu 7 a 0 e ele culpou o gramado.",
    "Sabe por que o fascista é péssimo em trabalho em grupo? Porque pra ele o grupo é só ele — os outros são cenário.",
]

_REQUEST_RE = re.compile(
    r"\b(?:piada|piadas|engracad\w*|me\s+faz\s+rir|faz\s+eu\s+rir|quero\s+rir|"
    r"causo|hist[oó]ria\s+graciosa|conta\s+(?:uma\s+)?(?:piada|causo|hist[oó]ria))\b",
    re.IGNORECASE,
)

_INTROS = [
    "Ó, essa é das boas:",
    "Anota essa:",
    "Manda ver:",
    "Escuta só:",
    "Essa eu aprendi na FEB:",
]

_lock = threading.Lock()
_told: set = set()
_loaded = False


def _told_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Pracinha" / "jokes_told.json"


def _ensure_loaded() -> None:
    global _told, _loaded
    if _loaded:
        return
    _loaded = True
    try:
        path = _told_path()
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            _told = {int(i) for i in data.get("told", [])}
    except Exception:
        _told = set()


def _save() -> None:
    try:
        path = _told_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"told": sorted(_told)}), encoding="utf-8")
    except Exception:
        pass


def is_joke_request(text: str) -> bool:
    return bool(_REQUEST_RE.search(text or ""))


def handle(text: str) -> Optional[str]:
    """Return a random untold joke, or None when the utterance is not a
    joke request."""
    if not is_joke_request(text):
        return None

    with _lock:
        _ensure_loaded()
        available = [i for i in range(len(JOKES)) if i not in _told]
        if not available:
            # Bank exhausted — start a fresh cycle.
            _told.clear()
            available = list(range(len(JOKES)))
        idx = random.choice(available)
        _told.add(idx)
        _save()

    return f"{random.choice(_INTROS)} {JOKES[idx]}"
