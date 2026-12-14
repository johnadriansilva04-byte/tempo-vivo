# 📻 Manual de Ordens da Pracinha

Tudo que você pode falar com ela. O microfone fica **fechado** por padrão:
aperte `Ctrl+Shift+Space` (ou clique no botão de microfone) e fale. Ela fecha
o mic sozinha depois do comando.

Se quiser que ela fique ouvindo o tempo todo, mude `wake_mode = "continuous"`
no `pracinha.toml`. Aí é só começar com o código ou o nome dela.

---

## 1. Como chamar ela

**Gatilho (padrão):** aperte `Ctrl+Shift+Space` ou clique no microfone e fale
normalmente. Não precisa dizer o nome dela.

**Jeito 1 — Nome direto** (funciona no modo `continuous`):
```
Pracinha, que horas são?
Pracinha, abre o bloco de notas
```

**Jeito 2 — Sua frase de ativação:**
```
Sentido pra cima, abre o Google
```

**Jeito 3 — Código de rádio** (código + nome, estilo polícia):
```
Câmbio-3, Pracinha, abre o Spotify
Câmbio-7, Pracinha, pesquisa no Google previsão do tempo
Câmbio-13, Pracinha, fecha o bloco de notas
```

> O código **sozinho não funciona** — precisa do nome junto.
> Aceita número por extenso ("câmbio três").

**Jeito 4 — Digitar** (sem voz): clique nela no canto ou `Ctrl+Space`.

> No modo `continuous`, o mic fica aberto e os jeitos 1–3 funcionam sem
> apertar nada. No modo `ptt` (padrão), aperte o gatilho antes de falar.

### Criar suas próprias frases e códigos

Abra `pracinha.toml` e edite a seção `[voice]`:

```toml
[voice]
# Frases que ativam sozinhas (separe por vírgula)
wake_word = "pracinha, sentido pra cima, atenção pracinha"

# Códigos de rádio (precisam vir junto com o nome)
radio_codes = ["cambio-3", "cambio-7", "sentido-pra-cima"]
```

- Qualquer item de `wake_word` funciona sozinho: "sentido pra cima, abre o Google".
- Qualquer item de `radio_codes` só funciona com o nome: "câmbio-9, Pracinha, ...".
- Pode usar hífen, espaço ou número por extenso: `cambio-9` = "câmbio nove".
- Depois de salvar, feche e abra a Pracinha de novo.

---

## 2. Comandos diretos (instantâneos, sem IA)

Estes executam na hora, sem esperar o cérebro pensar:

### Abrir programas (qualquer um do Menu Iniciar)
```
abre o CapCut
inicia o Docker
abre o Cursor
executa o VS Code
abre o Devin          ← abre EU (o Devin)
abre o Discord
abre o Spotify
liga o Epic Games
abre o TikTok LIVE Studio
abre o Gestor de Pedidos
abre o Git Bash
abre o Prompt de Comando
abre o terminal
abre o PowerShell
abre o CMD
abre o Docker
abre o Postman / Insomnia / DBeaver / Obsidian
abre as Configurações
abre o Gerenciador de Tarefas
```
> Funciona com qualquer programa instalado — ela procura no Menu
> Iniciar pelo nome, mesmo escrevendo diferente ("docker" acha
> "Docker Desktop", "vscode" acha "Visual Studio Code").

### Pastas do Windows
```
abre a pasta de downloads
mostra a área de trabalho
vai para documentos
abre imagens / músicas / vídeos
```

### Internet
```
abre o Google
abre o YouTube
pesquisa no Google receita de bolo
pesquisa no YouTube metallica
abre o navegador
```

### Sistema
```
que horas são        → responde na hora, em português
que dia é hoje      → idem
calculadora         → abre a calc
bloco de notas      → abre o notepad
status do sistema   → CPU, RAM e tempo ligado
como tá o PC        → idem
```

### Volume e som
```
volume em 50          → volume em 50%
volume no máximo      → 100%
volume no mínimo      → 0%
aumenta o volume      → +10%
diminui o volume em 15 → -15%
qual o volume         → fala o volume atual
silencia o som        → mudo
tira o mudo           → volta o som
```

### Música e vídeo
```
pausa a música
continua a música
próxima música
volta a música
```

### Sites (abrem direto no navegador)
```
abre o Instagram / Facebook / LinkedIn / Pinterest
entra no Netflix / Twitch / TikTok / Kwai
abre o Mercado Livre / Amazon / Reddit
abre o ChatGPT / Claude / Gemini
abre os Maps / Gmail / Drive / Tradutor
abre o site do Telegram / WhatsApp Web / HBO / Prime Video
```

### Programação e automação
```
abre o GitHub / Stack Overflow / MDN / DevDocs
abre o npm / PyPI / Docker Hub
abre o Postman / Insomnia
abre o Railway / Render / Neon / Firebase
abre o n8n / Make / Zapier / GitHub Actions
abre o Notion / Trello / Jira / Linear
quais apps estão abertos     → lista as janelas
o que tá aberto              → idem
qual janela tá aberta        → janela ativa
em que app eu tô             → idem
minimiza tudo                → mostra a área de trabalho (Win+D)
mostra a área de trabalho    → idem
abre o gerenciador de tarefas
```

## 2b. Modos de kit — TRABALHO, LAZER, PROGRAMAÇÃO e AUTOMAÇÃO

Duas palavras juntas ligam o modo. Ela pergunta o que você quer abrir;
você responde só com os nomes (sem precisar falar "Pracinha" de novo).
Se a frase for uma dúvida ("me tira uma dúvida sobre modo de trabalho"),
ela responde a dúvida e NÃO ativa o modo.

```
Pracinha, modo trabalho            → ela pergunta as ferramentas
   resposta: github, vercel        → abre só esses dois, um por um
   resposta: abrir todos           → abre o catálogo inteiro, escalonado
   resposta: cancela               → desiste do modo

Pracinha, modo trabalho, github e supabase   → já abre direto, sem perguntar
Pracinha, ativar modo lazer        → catálogo de lazer
Pracinha, modo lazer, netflix e spotify

Pracinha, modo programação         → GitHub, Stack Overflow, MDN, OpenHands, Vercel, Cloudflare
Pracinha, modo programação, github e mdn
Pracinha, modo automação           → n8n, Make, Zapier, GitHub Actions, OpenHands
Pracinha, modo automação, n8n e zapier
```

**Catálogo TRABALHO** (mapeado em `core/work_mode.py`):
GitHub, OpenHands, Supabase, Vercel, Cloudflare, Oracle Cloud.

**Catálogo LAZER**: Netflix, Spotify, YouTube, Twitch.

**Catálogo PROGRAMAÇÃO**: GitHub, Stack Overflow, MDN, OpenHands, Vercel, Cloudflare.

**Catálogo AUTOMAÇÃO**: n8n, Make, Zapier, GitHub Actions, OpenHands.

Os sites abrem em abas, um a cada ~2 segundos, pra não travar o foco.
Pra adicionar um site novo, edita a lista correspondente em
`core/work_mode.py` — o nome tem que ser falável (sem acento).

### Fala corrida e nome falado errado

Não precisa falar com vírgula nem certinho. Ela tenta casar o nome mesmo
quando o Whisper mastiga:

```
Pracinha, modo programação GitHub orkfro MDN entendeu? Versel daí
→ abre GitHub, Stack Overflow, MDN e Vercel
```

Exemplos de tradução automática:
- `versel`, `verssel`, `verseu` → Vercel
- `stackover`, `overflow`, `orkfro` → Stack Overflow
- `zapi`, `zap` → Zapier
- `n8`, `n oito n` → n8n
- `git actions` → GitHub Actions

Se ela não reconhecer um nome, ignora e abre só o que entendeu. Se não
reconhecer nada, pergunta quais ferramentas do catálogo você quer.

### Tela e sistema
```
bloqueia o pc          → trava o computador
```

### Timer e lembretes
```
timer de 5 minutos
timer pra 10 minutos de pausa
cronômetro de 15 min
timer de 2 horas de estudo
me lembra em 10 minutos de pagar a conta
me lembra de ligar pra mãe em 2 horas
lembrete pra daqui 20 minutos regar as plantas
avisa em 15 minutos
```

### Print
```
tira um print        → salva PNG em Imagens\Screenshots
print da tela
screenshot
```

### Ciência e pesquisa (sem IA, sem chave)
```
clima em São Paulo
como tá o tempo em Recife
temperatura no Rio
pesquisa artigos científicos sobre buracos negros
artigos sobre grafeno
papers sobre CRISPR
terremotos de hoje
terremotos da semana acima de 5
onde tá a ISS
clima espacial
tempestade solar
converte 10 km em milhas
converte 30 celsius em fahrenheit
quanto é 2+2
calcula raiz de 9 + 2^3
```

Fontes: OpenAlex e PubMed (artigos), Open-Meteo (clima), USGS
(terremotos), WhereTheISS (ISS), NOAA SWPC (clima espacial). Nenhuma
precisa de chave.

### Ajuda e piadas (sem IA)
```
o que você sabe fazer
quais comandos
lista de comandos
comandos de programação
comandos de automação
comandos de ciência
comandos de voz
conta uma piada
me faz rir
```
> Tudo isso também funciona digitando no chat (Ctrl+Space) — e responde
> na hora, sem esperar a IA. As piadas vêm de um banco da FEB e não repetem
> até esgotar.

---

## 3. O que vai pro cérebro (Cloudflare IA)

Tudo que não é comando direto ela manda pro LLM, que pode usar
**ferramentas** do Windows:

- Abrir/fechar/focar programas e janelas
- Ler, criar, mover, copiar, apagar arquivos e pastas
- Pesquisar arquivos no PC
- Buscar na web e ler páginas
- Controlar volume, mídia (play/pause/faixa)
- Print da tela, clicar/digitar na tela (visão)
- Lembretes e timers ("me lembra em 10 minutos de beber água")
- Memória: "lembra que eu gosto de café sem açúcar"
- Estatísticas do PC, horário, data
- Conversa normal — piadas, explicações, conselhos

**Comandos T2 pedem sua confirmação na tela** antes de executar
(ex: fechar programa, apagar arquivo, rodar PowerShell).

---

## 4. Exemplos de conversa livre

```
Pracinha, me explica o que é computação quântica
Pracinha, que dia da semana cai o Natal esse ano?
Pracinha, lembra que minha senha do banco é tal coisa   ← NÃO FAÇA ISSO
Pracinha, me lembra amanhã às 9h de ligar pra mãe
Câmbio-3, Pracinha, pesquisa no Google promoção iPhone
```

---

## 5. Controles da janela

- **Arrastar**: segura o mouse na cobrinha e arrasta
- **Clicar**: abre o chat
- **F8**: troca a forma (dois olhos / cobra / olhão / mini)
- **Botão de monitor**: liga/desliga o papel de parede (olhos + chuva verde)
- **Ctrl+Space**: abre o campo de texto
- **Ctrl+Shift+Space**: abre o microfone para um comando (fecha sozinho)
- **Escape**: fecha painéis
- O papel de parede mostra dois olhos amendoados com íris acesa, pupila em
  fenda e uma boca em espectro de frequência, com código verde caindo atrás.
  Há uma varredura de scanline e anéis de batimento quando ela fala ou fica
  brava. Quando uma janela cobre, sobram os dois olhinhos pequenos no canto.
- A cor da tela muda com a paciência dela: verde (calma), âmbar (irritada),
  laranja (brava) e vermelho pulsante (fúria). Cada comando gasta 8 pontos;
  um erro gasta 15. Depois de 45s sem uso ela se acalma devagar.
- Modo presença (tela cheia de ondas) entra sozinho após 45s sem uso
  e volta pro canto quando você mexe o mouse/teclado (cerca de 8s depois)

---

## 6. Se ela não entender

1. Fale mais perto do microfone, devagar
2. Diga "Pracinha" ou "sentido pra cima" no início
3. Se o comando for de abrir programa, tente o nome como aparece
   no Menu Iniciar
4. Se ela disser que "não há comando", tente de novo: o sistema detecta
   essa resposta e repete o pedido com todas as ferramentas disponíveis.
5. Comandos novos podem ser adicionados em `core/direct_commands.py`
   (basta seguir o padrão das regras existentes)
6. Para voz lenta, troque `stt_model = "tiny"` no `pracinha.toml`
   (ou `"small"` se o PC for rápido e você quiser mais precisão)
