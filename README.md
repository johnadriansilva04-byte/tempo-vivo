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
- STT: faster-whisper `small` multilíngue (pt) — baixa ~500MB na 1ª fala
- TTS: Edge-TTS `pt-BR-FranciscaNeural` (nuvem, grátis) — troque `tts_voice` no toml
- Wake word: diga **"Pracinha"** (ou "ei Pracinha") — funciona por texto transcrito
- PTT manual: `Ctrl+Space` no input ou botão de mic

## Presença
- `presence.idle_seconds_full` (padrão 45s) → olho fullscreen
- Qualquer input de mouse/teclado → volta pro canto
- Manual: `set_presence` via WS ou diga "Pracinha, modo presença"

## Segurança
- Ferramentas em tiers T0 (leitura) / T1 (escrita segura) / T2 (destrutivo → confirmação na tela)
- `Ctrl+Shift+F12` = kill switch global
- Nada de keylogging: presença usa só timestamp do último input
