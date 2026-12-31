# Yggdrasil Notícias — V2

Robô único do canal [@YggdrasilNoticias](https://t.me/YggdrasilNoticias):
notícia com imagem dos portais games/anime/geek + resumo opcional do Gemini.

## Como funciona

- Um workflow só: `.github/workflows/agendador.yml`, a cada 1h30
  (e manualmente em Actions → Yggdrasil Notícias → Run workflow).
- `bot.py` usa só a biblioteca padrão do Python — sem `pip install`.
- Fontes editáveis em `data/fontes.json` (`name`, `url`, `active`).
  Para desligar um portal, mude `"active"` para `false`.
- Histórico anti-repetição em `data/publicados.json` e status da última
  execução em `data/status.json`, salvos pelo próprio workflow.
- O resumo do Gemini é opcional: sem chave ou com erro na API, o post sai
  com a descrição do RSS. Resumo nunca trava a postagem.
- Teste sem postar: rode o workflow manualmente marcando `dry_run`,
  ou localmente com `DRY_RUN=1 python bot.py`.

## GitHub Secrets

Em Settings → Secrets and variables → Actions, crie:

- `BOT_TOKEN` (ou `TELEGRAM_BOT_TOKEN`) — token do bot, obrigatório.
- `TELEGRAM_CHAT_ID` — opcional; sem ele, posta em `@YggdrasilNoticias`.
- `GEMINI_API_KEY` — opcional; liga o resumo com IA.

Nunca coloque token ou chave em arquivo do repositório.

## Painel

`index.html` é o painel estático (GitHub Pages: branch `main`, pasta `/`).
Ele lê `data/fontes.json` e `data/status.json`.
