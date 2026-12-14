# Pracinha 🐍

IA de desktop para Windows 11 — a Cobrinha Fumante da FEB como entidade digital.

Três formas:
- **Olho gigante** — tela cheia quando você está idle (45s sem input)
- **Cobrinha mascote** — canto da tela quando você está ativo
- **Olho mini** — widget compacto alternativo (botão F8 ou ícone de repeat cicla as formas)

## Stack
- `core/` — Python sidecar (FastAPI + WebSocket): orquestrador, voz (faster-whisper + Silero VAD + Edge-TTS/SAPI/Piper), ferramentas de desktop com confirmação, memória SQLite, monitor de presença
- `desktop/` — Electron + React + Vite: janela transparente always-on-top, cobra e olho em canvas
- Base: adaptado de [Siphon18/Winny](https://github.com/Siphon18/Winny)

📖 Lista completa de comandos: **[MANUAL_DE_ORDENS.md](MANUAL_DE_ORDENS.md)**

## Rodar (dev)
```bash
cd desktop
npm install
cd ../core
uv sync --python 3.12   # ou: python -m venv .venv && pip install -e .
cd ../desktop
npm run dev
```

## Configurar a IA (Cloudflare Workers AI)
1. Crie conta em dash.cloudflare.com → Workers AI
2. Anote o **Account ID** (barra lateral direita na home)
3. Crie um **API Token** com permissão "Workers AI"
4. No PowerShell:
```powershell
[Environment]::SetEnvironmentVariable("CLOUDFLARE_ACCOUNT_ID","SEU_ID","User")
[Environment]::SetEnvironmentVariable("CLOUDFLARE_API_KEY","SEU_TOKEN","User")
```
Ou edite `pracinha.toml` → `llm.base_url = "https://api.cloudflare.com/client/v4/accounts/SEU_ID/ai/v1"` e `llm.api_key`.

Sem Cloudflare configurado, o router cai pro Ollama local se instalado (`ollama pull qwen2.5:7b`).

## Voz
- STT: faster-whisper `tiny` multilíngue (pt) — baixa ~75MB na 1ª fala (troque em `pracinha.toml` se quiser mais qualidade)
- TTS: Edge-TTS `pt-BR-FranciscaNeural` (nuvem, grátis) — troque `tts_voice` no toml
- **Microfone com gatilho (padrão)**: aperte `Ctrl+Shift+Space` ou clique no
  botão de microfone. O mic abre só para aquele comando e fecha sozinho depois
  (ou após 12s, por segurança). Nada de microfone ligado o tempo todo.
- Wake word sempre ligada (opcional): em `pracinha.toml`, mude
  `wake_mode = "continuous"` para ela ouvir **"Pracinha"** / "sentido pra cima"
  sem apertar nada.
- `Ctrl+Space` abre o campo de texto (sem voz).

## Presença
- **Papel de parede (padrão)**: uma camada atrás das janelas mostra dois olhos
  amendoados com íris acesa, pupila em fenda e uma boca em espectro de
  frequência, com chuva de código verde estilo Matrix. O botão de monitor no
  canto liga/desliga.
- A tela muda de cor conforme a **paciência** dela: verde frio (calma),
  âmbar (irritada), laranja (brava) e vermelho pulsante (fúria). Cada comando
  gasta 8 pontos; um erro gasta 15. Depois de 45s sem uso ela se acalma
  devagar. A paciência fica salva entre reinícios.
- No canto fica a presença pequena (dois olhos) sempre por cima; `F8` alterna
  olhos → cobra → mini-olho.
- `presence.idle_seconds_full` (padrão 45s) → rosto fullscreen
- Qualquer input de mouse/teclado → volta pro canto
- A janela é **click-through**: só captura o mouse quando o cursor está em cima
  de um botão, da cobrinha/olhão ou da caixa de mensagem. O resto do desktop
  continua clicável normalmente.
- Manual: `set_presence` via WS ou diga "Pracinha, modo presença"

## Segurança
- Ferramentas em tiers T0 (leitura) / T1 (escrita segura) / T2 (destrutivo → confirmação na tela)
- `Ctrl+Shift+F12` = kill switch global
- Nada de keylogging: presença usa só timestamp do último input

## Códigos de ativação e palavras de chamada (personalizáveis)

A Pracinha aceita **qualquer frase de ativação** que você quiser, além do nome
dela. Tudo fica em `pracinha.toml`:

```toml
[voice]
# várias palavras/frases separadas por vírgula
wake_word = "pracinha, sentido pra cima, e aí pracinha"

# códigos de rádio: precisam vir JUNTO com o nome ("Câmbio-3, Pracinha, ...")
radio_codes = ["cambio-3", "cambio-7", "cambio-13", "sentido-pra-cima"]
```

Regras:
- `wake_word` aceita lista separada por vírgula. Qualquer uma delas ativa sozinha.
- `radio_codes` **só ativa junto com o nome** (código + "Pracinha"). Código sozinho não faz nada.
- Números por extenso funcionam: `cambio-3` também reconhece "câmbio três".
- Depois de editar, reinicie a Pracinha (`npm run dev`).

Exemplos:
```
Câmbio-7, Pracinha, abre o Spotify
Sentido pra cima, que horas são?
Câmbio-13, Pracinha, tira um print
```

## Comandos diretos (instantâneos, sem IA)

Estes não passam pelo LLM — respondem na hora, por voz ou por texto:

| Você fala | Ela faz |
|---|---|
| "que horas são" / "que dia é hoje" | horário/data |
| "abre o Google" / "pesquisa no Google X" | navegador |
| "abre o YouTube" / "pesquisa no YouTube X" | YouTube |
| "abre o bloco de notas" / "calculadora" | apps |
| "abre a pasta de downloads" / "vai para documentos" | pastas |
| "abre o CapCut" (qualquer app do Menu Iniciar) | abre o app |
| "abre o VS Code" / "Cursor" / "terminal" / "PowerShell" / "CMD" / "Docker" | apps de dev |
| "abre o GitHub" / "Stack Overflow" / "MDN" / "DevDocs" | sites de dev |
| "abre o n8n" / "Zapier" / "Make" / "GitHub Actions" | automação |
| "quais apps estão abertos" / "o que tá aberto" | lista janelas |
| "qual janela tá aberta" / "em que app eu tô" | janela ativa |
| "minimiza tudo" / "mostra a área de trabalho" | atalho Win+D |
| "abre o gerenciador de tarefas" | Task Manager |
| "volume em 50" / "volume no máximo" | volume |
| "aumenta o volume" / "diminui o volume em 15" | volume relativo |
| "qual o volume" | lê o volume |
| "silencia o som" / "tira o mudo" | mudo |
| "pausa a música" / "próxima música" / "volta a música" | mídia |
| "tira um print" / "print da tela" / "screenshot" | salva PNG em `Imagens\Screenshots` |
| "status do sistema" / "como tá o PC" | CPU/RAM/uptime |
| "conta uma piada" | piada da FEB, sem repetir |
| "o que você sabe fazer" / "quais comandos" | lista de capacidades |
| "comandos de programação" / "comandos de automação" | kit de dev/fluxos |
| "clima em São Paulo" / "como tá o tempo" | clima atual + máxima/mínima |
| "pesquisa artigos sobre grafeno" | artigos científicos com link |
| "terremotos de hoje" / "últimos sismos" | sismos do USGS |
| "onde tá a ISS" | posição, altitude e velocidade |
| "clima espacial" / "tempestade solar" | índice Kp da NOAA |
| "converte 10 km em milhas" | conversão de unidades |
| "quanto é 2+2" / "raiz de 9" | cálculo seguro |

Qualquer coisa fora dessa lista vai para o cérebro (LLM) com as ferramentas de desktop.

### Modos de kit

Além de `modo trabalho` e `modo lazer`, agora existem:

```
modo programação    → GitHub, Stack Overflow, MDN, OpenHands, Vercel, Cloudflare
modo automação      → n8n, Make, Zapier, GitHub Actions, OpenHands
modo programação, github e mdn   → abre só os escolhidos
```

Ela pergunta quais ferramentas abrir; responda com os nomes, `todos` ou
`cancela`. O catálogo fica em `core/work_mode.py`.

### Ciência e pesquisa (sem chave de API)

Ela consulta fontes científicas de graça, sem token:

- **OpenAlex** e **PubMed** — artigos com título, autores, ano, citações e link.
- **Open-Meteo** — clima atual, sensação, umidade, vento e máxima/mínima.
- **USGS** — terremotos recentes por período e magnitude.
- **WhereTheISS** — posição, altitude e velocidade da Estação Espacial.
- **NOAA SWPC** — índice Kp e nível de tempestade geomagnética.
- **Conversor local** — comprimento, massa, temperatura, velocidade, volume, energia, pressão, dados, ângulo e tempo.
- **Calculadora segura** — raiz, potência, trigonometria, log, fatorial, pi e e.

Tudo isso é T0 (só leitura) e responde na hora, sem passar pelo LLM.

### Fala corrida e nome falado errado

Ela tolera frase sem vírgula e nome mastigado pelo Whisper:

```
Pracinha, modo programação GitHub orkfro MDN entendeu? Versel daí
→ abre GitHub, Stack Overflow, MDN e Vercel
```

`versel` vira Vercel, `stackover`/`orkfro` viram Stack Overflow, `zapi` vira
Zapier, `n oito n` vira n8n. Se o nome não parecer nenhum site do catálogo,
ela ignora e abre só o que reconheceu.

## Voz mais rápida (latência)

A transcrição roda em CPU. Se a resposta estiver demorando, ajuste em `pracinha.toml`:

```toml
[voice]
stt_model = "tiny"        # "tiny" = rápido; "small"/"base" = melhor qualidade, mais lento
stt_compute_type = "auto" # int8 no CPU, float16 na GPU
stt_cpu_threads = 0       # 0 = usa até 8 núcleos
stt_beam_size = 1         # 1 é o mais rápido
vad_silence_ms = 400      # silêncio que encerra a fala
```

Outras melhorias já ativas:
- O modelo Whisper é pré-carregado no boot (primeira fala não paga o carregamento).
- Fala durante processamento **não é mais descartada**: entra numa fila e é processada em ordem.
- A captura de áudio roda numa thread separada (sem "input overflow").
- Comandos diretos nunca esperam o LLM.

## Iniciar com o Windows (autostart)

Já existe a ferramenta `set_autostart` (T1). Basta pedir:

```
Pracinha, ativa o autostart
Pracinha, desativa o autostart
```

Ela grava a entrada `Pracinha` em `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
No app empacotado, o caminho do `.exe` é passado pelo Electron via `PRACINHA_APP_EXE`.
Para checar: peça "o autostart tá ligado?" (ferramenta `get_autostart`).

## Empacotar o .exe

Pré-requisitos no Windows: Node 20+, Python 3.12, `uv`.

```powershell
# 1. build do sidecar Python (PyInstaller, one-folder)
cd core
uv sync --python 3.12
uv run pyinstaller --noconfirm --name pracinha-core --onedir main.py `
  --add-data "prompts;prompts" `
  --collect-all faster_whisper --collect-all ctranslate2 --collect-all edge_tts

# 2. build do app Electron (copia core/dist/pracinha-core para resources/sidecar)
cd ..\desktop
npm install
npm run build
```

O resultado fica em `desktop/release/`. O `electron-builder.yml` já copia o
sidecar para `resources/sidecar` e o Electron procura o executável em
`resources/sidecar/pracinha-core.exe` (fallback: `core\.venv\Scripts\python.exe`
em dev).

> A API key da Cloudflare continua no Windows Credential Manager — nada de
> segredo no pacote.

## Testes

```bash
cd core
uv run pytest -q
```

Cobrem: tool calling em duas chamadas (incluindo o fallback de formato da
Cloudflare), recusa do LLM com retry, seleção de ferramentas, comandos diretos,
fila de turnos de voz e handoff do áudio.

### Verificação na sua máquina (com a API real)

```powershell
cd core
uv run python scripts/verify_tool_calling.py   # BUG 1: duas chamadas com tool call
uv run python scripts/bench_stt.py --seconds 3 # BUG 2: latência/RTF do Whisper
```

O primeiro deve terminar com `RESULTADO: tool calling em duas chamadas funcionando.`
O segundo mostra `RTF` — abaixo de 1.0 significa transcrição mais rápida que o áudio.

### Pré-visualizar a forma de presença

```bash
cd desktop
npm run build:renderer
npx vite preview --port 12001
# abra http://localhost:12001/?presence=1
```
