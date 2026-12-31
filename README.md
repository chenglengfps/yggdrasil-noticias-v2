# Yggdrasil Notícias — V2

Robô único do canal [@YggdrasilNoticias](https://t.me/YggdrasilNoticias):
notícia com imagem dos portais games/anime/geek + resumo opcional do Gemini.

## Como funciona

- Um robô só: `bot.py`, executado pelo workflow `noticias.yml` a cada 2h
  (e manualmente em Actions → Yggdrasil Notícias → Run workflow).
  O workflow antigo `agendador.yml` chama `bot_autorespost.py`, que virou
  um aviso sem postagem — a integração não edita arquivos de workflow,
  então a limpeza final (apagar `agendador.yml` e `bot_autorespost.py`)
  é manual, na página do GitHub.
- `bot.py` usa só a biblioteca padrão do Python — sem `pip install`.
- Fontes editáveis em `data/fontes.json` (`name`, `url`, `active`).
  Para desligar um portal, mude `"active"` para `false`.
- Histórico anti-repetição em `data/publicados.json` e status da última
  execução em `data/status.json`, salvos pelo próprio workflow.
- O resumo do Gemini é opcional: sem chave ou com erro na API, o post sai
  com a descrição do RSS. Resumo nunca trava a postagem.
- Teste sem postar: localmente com `DRY_RUN=1 python bot.py`.
  Rodar o workflow manualmente posta de verdade no canal.

## GitHub Secrets

Em Settings → Secrets and variables → Actions, crie:

- `BOT_TOKEN` (ou `TELEGRAM_BOT_TOKEN`) — token do bot, obrigatório.
- `TELEGRAM_CHAT_ID` — opcional; sem ele, posta em `@YggdrasilNoticias`.
- `GEMINI_API_KEY` — opcional; liga o resumo com IA.

Nunca coloque token ou chave em arquivo do repositório.

## Painel

`index.html` é o painel estático (GitHub Pages: branch `main`, pasta `/`).
Ele lê `data/fontes.json` e `data/status.json`.
