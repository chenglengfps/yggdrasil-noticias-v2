"""Yggdrasil Notícias — robô único (modelo C).

Junta os dois robôs antigos:
- imagens + 22 portais games/anime/geek (antigo bot_autorespost.py)
- resumo opcional com Gemini (antigo bot.py da pasta duplicada)

Só usa a biblioteca padrão do Python: sem pip, sem dependência externa.
O resumo do Gemini é opcional de verdade: sem chave, ou se a API falhar,
a notícia sai com a descrição do RSS e a postagem não trava.

Variáveis de ambiente (GitHub Secrets):
- BOT_TOKEN ou TELEGRAM_BOT_TOKEN: token do bot (obrigatório)
- TELEGRAM_CHAT_ID ou CHAT_ID: canal de destino (padrão @YggdrasilNoticias)
- GEMINI_API_KEY: opcional, liga o resumo com IA
- GEMINI_MODEL: opcional (padrão gemini-3.8-flash)
- DRY_RUN=1: só mostra o post que sairia, sem enviar nem salvar histórico
"""

import hashlib
import html
import json
import os
import random
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
FEEDS_FILE = DATA / "fontes.json"
SEEN_FILE = DATA / "publicados.json"
STATUS_FILE = DATA / "status.json"

TOKEN = os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or ""
CHAT_ID = (
    os.environ.get("TELEGRAM_CHAT_ID")
    or os.environ.get("CHAT_ID")
    or "@YggdrasilNoticias"
)
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
DRY_RUN = os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) YggdrasilNoticias/2.0"
CAPTION_LIMIT = 1024  # limite de legenda de foto do Telegram


# ---------------------------------------------------------------- utilidades

def clean_html(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def make_id(link, title):
    return hashlib.sha256((link or title).encode("utf-8")).hexdigest()


def http_get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_post_json(url, payload, timeout=30, headers=None):
    data = json.dumps(payload).encode("utf-8")
    all_headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if headers:
        all_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=all_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ------------------------------------------------------------------- fontes

def load_feeds():
    try:
        raw = json.loads(FEEDS_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Erro lendo fontes.json: {e}")
        return []
    feeds = []
    for item in raw:
        name = item.get("name") or item.get("nome")
        url = item.get("url")
        if name and url and item.get("active", True):
            feeds.append({"name": name, "url": url})
    return feeds


def load_seen():
    if not SEEN_FILE.exists():
        return []
    try:
        raw = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        return [str(x) for x in raw] if isinstance(raw, list) else []
    except Exception:
        return []


def save_seen(seen):
    DATA.mkdir(exist_ok=True)
    SEEN_FILE.write_text(
        json.dumps(seen[-3000:], ensure_ascii=False, indent=2), encoding="utf-8"
    )


def write_status(message, posts):
    DATA.mkdir(exist_ok=True)
    STATUS_FILE.write_text(
        json.dumps(
            {
                "last_run": datetime.now(timezone.utc).isoformat(),
                "message": message,
                "last_posts": posts,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


# ------------------------------------------------------------------- imagens

def otimizar_url_imagem(url):
    if not url:
        return None
    url = re.sub(r"/s\d+(-c)?/", "/s1600/", url)
    url = re.sub(r"/w\d+-h\d+(-[a-z0-9]+)?/", "/s1600/", url)
    url = re.sub(r"-\d+x\d+(\.(jpg|jpeg|png|webp))", r"\1", url, flags=re.IGNORECASE)
    url = re.sub(r"\?(resize|fit|strip|quality)=[^&]+", "", url)
    return url


def extrair_og_image(url_pagina):
    try:
        page = http_get(url_pagina, timeout=10).decode("utf-8", errors="ignore")
        for pattern in (
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        ):
            match = re.search(pattern, page, re.IGNORECASE)
            if match:
                return html.unescape(match.group(1))
    except Exception:
        pass
    return None


def extrair_imagens_item(item, description_html, link):
    """URLs candidatas de imagem, na ordem de tentativa.

    A URL original vem antes da "otimizada": otimizar (tirar o tamanho do
    nome, trocar para s1600) pode gerar URL que não existe — foi o 404 do
    teste de 31/12/2026. Se uma candidata falhar, tenta a próxima, e a
    og:image da matéria entra como última reserva.
    """
    urls = []
    for elem in item.iter():
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag in ("content", "thumbnail", "enclosure"):
            url = elem.attrib.get("url", "")
            type_attr = elem.attrib.get("type", "")
            if url.startswith("http") and (
                tag != "enclosure" or "image" in type_attr or not type_attr
            ):
                urls.append(html.unescape(url))
    match = re.search(r'<img [^>]*src=["\']([^"\']+)["\']', description_html or "")
    if match:
        urls.append(html.unescape(match.group(1)))
    if link:
        og = extrair_og_image(link)
        if og:
            urls.append(og)
    candidates = []
    for url in urls:
        for candidate in (url, otimizar_url_imagem(url)):
            if candidate and candidate not in candidates:
                candidates.append(candidate)
    return candidates


def extrair_imagem_item(item, description_html, link):
    candidates = extrair_imagens_item(item, description_html, link)
    return candidates[0] if candidates else None


# ----------------------------------------------------------------------- RSS

def _text(elem, *names):
    for name in names:
        for child in elem:
            if child.tag.rsplit("}", 1)[-1] == name and child.text:
                return child.text.strip()
    return ""


def _link(elem):
    for child in elem:
        if child.tag.rsplit("}", 1)[-1] == "link":
            if child.text and child.text.strip():
                return child.text.strip()
            href = child.attrib.get("href", "")
            if href:
                return href.strip()
    return ""


def parse_feed(xml_data, source_name):
    root = ET.fromstring(xml_data)
    items = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] in ("item", "entry")]
    parsed = []
    for item in items[:5]:
        # Título não passa por clean_html: "<algo>" no título é texto, não tag.
        # Ele é escapado na hora de montar o post.
        title = re.sub(r"\s+", " ", html.unescape(_text(item, "title"))).strip()
        link = _link(item)
        if not title or not link:
            continue
        description_html = _text(item, "description", "summary", "content")
        parsed.append(
            {
                "id": make_id(link, title),
                "title": title,
                "link": link,
                "description": clean_html(description_html),
                "source": source_name,
                "_item": item,
                "_description_html": description_html,
            }
        )
    return parsed


def fetch_candidates(feeds, seen_ids):
    """Percorre os portais em ordem aleatória e devolve a 1ª notícia nova."""
    shuffled = feeds[:]
    random.shuffle(shuffled)
    for feed in shuffled:
        try:
            xml_data = http_get(feed["url"], timeout=15)
            for entry in parse_feed(xml_data, feed["name"]):
                if entry["id"] not in seen_ids:
                    entry["images"] = extrair_imagens_item(
                        entry.pop("_item"), entry.pop("_description_html"), entry["link"]
                    )
                    return entry
                entry.pop("_item", None)
                entry.pop("_description_html", None)
        except Exception as e:
            print(f"Erro no portal {feed['name']}: {e}")
    return None


# -------------------------------------------------------------------- resumo

def summarize(title, description):
    """Resumo com Gemini se houver chave; senão, a descrição do RSS.

    Nunca levanta exceção: resumo é extra, não pode travar a postagem.
    """
    # Descrição do RSS costuma vir cortada com "[...]" e repetir o título no
    # fim (visto no post de teste): limpa e corta numa frase/palavra inteira.
    fallback = re.sub(r"\[\s*\.\.\.\s*\].*$", "", description or "").strip()
    if len(fallback) > 320:
        cut = fallback[:320]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        fallback = cut[: end + 1].strip() if end > 120 else cut.rsplit(" ", 1)[0].rstrip(",;:") + "…"
    if not GEMINI_KEY:
        return fallback
    prompt = (
        "Você é editor de um canal brasileiro de notícias sobre games, anime, "
        "mangá e cultura pop. Faça um resumo jornalístico, claro e atraente, "
        "em no máximo 2 frases curtas. Não invente informações.\n\n"
        f"Título: {title}\nContexto: {description}"
    )
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{urllib.parse.quote(GEMINI_MODEL)}:generateContent"
        f"?key={urllib.parse.quote(GEMINI_KEY)}"
    )
    try:
        result = http_post_json(
            url, {"contents": [{"parts": [{"text": prompt}]}]}, timeout=45
        )
        text = result["candidates"][0]["content"]["parts"][0]["text"].strip()
        return text[:500] if text else fallback
    except Exception as e:
        print(f"Gemini falhou, usando descrição do RSS: {e}")
        return fallback


# -------------------------------------------------------------------- postar

def format_post(item, summary, limit=None):
    tag_fonte = "#" + re.sub(r"[^0-9A-Za-zÀ-ÿ]", "", item["source"])
    header = (
        f"🗞️ <b>PORTAL YGGDRASIL | {html.escape(item['source'])}</b>\n\n"
        f"🔥 <b>{html.escape(item['title'])}</b>\n\n"
    )
    footer = (
        f"📖 <a href=\"{html.escape(item['link'], quote=True)}\">"
        "Leia a matéria completa no site!</a>\n\n"
        f"💡 <i>Créditos ao portal {html.escape(item['source'])}</i>\n───\n"
        "🌳 Faça parte do nosso canal principal: @YggdrasilAnimes\n\n"
        f"#YggdrasilNoticias #YggdrasilAnimes #Geek #Otaku {tag_fonte}"
    )
    summary = (summary or "").strip()
    if limit:
        room = limit - len(header) - len(footer) - 2
        if room <= 0:
            summary = ""
        elif len(html.escape(summary)) > room:
            summary = summary[: max(0, room - 1)].rstrip() + "…"
    body = f"{html.escape(summary)}\n\n" if summary else ""
    return header + body + footer


def send_photo_upload(text, image_url):
    """Baixa a imagem e envia o arquivo ao Telegram.

    Mandar só a URL falha em portal com proteção anti-hotlink
    ("failed to get HTTP URL content", visto no teste de 31/12/2026).
    """
    image_data = http_get(image_url, timeout=20)
    if not image_data or len(image_data) > 9 * 1024 * 1024:
        raise RuntimeError("imagem vazia ou maior que 9 MB")
    boundary = "----YggdrasilNoticiasBoundary"
    parts = []
    for name, value in (
        ("chat_id", str(CHAT_ID)),
        ("caption", text),
        ("parse_mode", "HTML"),
    ):
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; "
            'name="photo"; filename="noticia.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode("utf-8")
        + image_data
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
        data=b"".join(parts),
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")[:300]
        raise RuntimeError(f"Telegram recusou a foto ({e.code}): {detail}") from None
    if not result.get("ok"):
        raise RuntimeError(f"Telegram recusou a foto: {result.get('description', result)}")
    return True


def send_telegram(text, image_url=None):
    if image_url:
        return send_photo_upload(text, image_url)
    else:
        payload = {
            "chat_id": CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        method = "sendMessage"
    try:
        result = http_post_json(
            f"https://api.telegram.org/bot{TOKEN}/{method}", payload, timeout=30
        )
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")[:300]
        raise RuntimeError(f"Telegram recusou ({e.code}): {detail}") from None
    if not result.get("ok"):
        raise RuntimeError(f"Telegram recusou: {result.get('description', result)}")
    return True


def publish(item):
    summary = summarize(item["title"], item["description"])
    caption = format_post(item, summary, limit=CAPTION_LIMIT)
    for image_url in item.get("images") or []:
        try:
            return send_telegram(caption, image_url=image_url)
        except Exception as e:
            print(f"Foto falhou em {image_url} ({e}); tentando a próxima.")
    if item.get("images"):
        print("Nenhuma imagem funcionou; postando só texto.")
    return send_telegram(format_post(item, summary))


# ---------------------------------------------------------------------- main

def main():
    feeds = load_feeds()
    if not feeds:
        if not DRY_RUN:
            write_status("Nenhuma fonte ativa configurada.", [])
        print("Nenhuma fonte ativa em data/fontes.json.")
        return 1

    if not TOKEN and not DRY_RUN:
        write_status("Erro: token do bot ausente (BOT_TOKEN/TELEGRAM_BOT_TOKEN).", [])
        print("Erro: BOT_TOKEN/TELEGRAM_BOT_TOKEN ausente nos Secrets.")
        return 1

    seen = load_seen()
    item = fetch_candidates(feeds, set(seen))
    if not item:
        if not DRY_RUN:
            write_status("Sistema ativo — nenhuma notícia nova encontrada.", [])
        print("Nenhuma notícia nova.")
        return 0

    if DRY_RUN:
        summary = summarize(item["title"], item["description"])
        print("=== DRY RUN — nada foi enviado ===")
        print(f"Portal: {item['source']}")
        print(f"Imagens candidatas: {item.get('images') or '(sem imagem)'}")
        print(format_post(item, summary, limit=CAPTION_LIMIT if item.get("images") else None))
        return 0

    publish(item)
    seen.append(item["id"])
    save_seen(seen)
    write_status(
        "Sistema ativo — 1 notícia publicada nesta execução.",
        [{"title": item["title"], "link": item["link"], "source": item["source"]}],
    )
    print(f"Publicado ({item['source']}): {item['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
