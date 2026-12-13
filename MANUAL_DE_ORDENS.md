# 📻 Manual de Ordens da Pracinha

Tudo que você pode falar com ela. Ela fica ouvindo o microfone o tempo
todo — é só começar com o código ou o nome dela.

---

## 1. Como chamar ela

**Jeito 1 — Nome direto:**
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
> Pra criar seus próprios códigos, edite `radio_codes` no
> `pracinha.toml`. Aceita número por extenso ("câmbio três").

**Jeito 4 — Digitar** (sem voz): clique nela no canto ou `Ctrl+Space`.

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
```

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
- **F8**: troca a forma (cobra / olhão / mini)
- **Ctrl+Space**: abre o campo de texto
- **Escape**: fecha painéis
- Modo presença (tela cheia de ondas) entra sozinho após 45s sem uso
  e sai quando você mexe o mouse/teclado por ~20s

---

## 6. Se ela não entender

1. Fale mais perto do microfone, devagar
2. Diga "Pracinha" ou "sentido pra cima" no início
3. Se o comando for de abrir programa, tente o nome como aparece
   no Menu Iniciar
4. Comandos novos podem ser adicionados em `core/direct_commands.py`
   (basta seguir o padrão das regras existentes)
