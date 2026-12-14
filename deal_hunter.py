import json
import os
import re
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone

TOKEN = os.environ["BOT_TOKEN"]
API = f"https://api.telegram.org/bot{TOKEN}"
CONFIG = json.loads(Path("config.json").read_text(encoding="utf-8"))
STATE_PATH = Path("state.json")
state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {"sent": [], "offset": 0}
state.setdefault("sent", [])
state.setdefault("offset", 0)

def api(method, data=None):
    payload = urllib.parse.urlencode(data or {}).encode()
    req = urllib.request.Request(f"{API}/{method}", data=payload)
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.loads(response.read().decode())

def send(chat_id, text):
    api("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "false"})

def clean(s):
    return html.unescape(re.sub(r"<[^>]*>", " ", s or "")).strip()

def parse_price(text):
    text = (text or "").replace("\xa0", " ")
    m = re.search(r"(\d[\d\s]{2,})\s*(?:₽|руб(?:\.|лей)?)", text, re.I)
    if not m:
        return None
    try:
        return int(re.sub(r"\s", "", m.group(1)))
    except ValueError:
        return None

def read_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": "OrenburgDealHunter/1.0"})
    with urllib.request.urlopen(req, timeout=25) as response:
        raw = response.read()
    root = ET.fromstring(raw)
    items = []
    # RSS
    for item in root.findall(".//item"):
        items.append({
            "title": item.findtext("title", ""),
            "link": item.findtext("link", ""),
            "description": item.findtext("description", "")
        })
    # Atom
    ns = {"a": "http://www.w3.org/2005/Atom"}
    if not items:
        for entry in root.findall(".//a:entry", ns):
            link_el = entry.find("a:link", ns)
            items.append({
                "title": entry.findtext("a:title", default="", namespaces=ns),
                "link": link_el.get("href", "") if link_el is not None else "",
                "description": entry.findtext("a:summary", default="", namespaces=ns)
            })
    return items

def main():
    # Find the user who started the bot. No chat ID needs to be copied manually.
    updates = api("getUpdates", {"offset": state["offset"], "timeout": 0})
    for update in updates.get("result", []):
        state["offset"] = max(state["offset"], update["update_id"] + 1)
        message = update.get("message") or update.get("edited_message") or {}
        text = (message.get("text") or "").strip()
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        if text.startswith("/start") and chat_id:
            state["chat_id"] = chat_id
            send(chat_id,
                 "🔎 <b>Оренбург Deal Hunter подключён!</b>\n"
                 "Я буду присылать новые объявления из настроенных RSS-источников.\n"
                 "Проверка запускается примерно раз в 5 минут.")
        elif text.startswith("/help") and chat_id:
            send(chat_id, "Бот ищет по RSS/Atom-лентам. Для подключения источников добавьте их URL в config.json.")

    chat_id = state.get("chat_id")
    if chat_id:
        keywords = [x.lower() for x in CONFIG.get("keywords", [])]
        city_terms = [x.lower() for x in CONFIG.get("city_terms", ["оренбург", "оренбургская область"])]
        sent = set(state["sent"])
        for source in CONFIG.get("feeds", []):
            try:
                for item in read_feed(source["url"]):
                    title = clean(item["title"])
                    desc = clean(item["description"])
                    link = item["link"].strip()
                    if not link or link in sent:
                        continue
                    full = f"{title} {desc}".lower()
                    if keywords and not any(k in full for k in keywords):
                        continue
                    if CONFIG.get("require_city_mention", False) and not any(c in full for c in city_terms):
                        continue
                    price = parse_price(f"{title} {desc}")
                    cap = CONFIG.get("max_price_rub")
                    if cap and price is not None and price > int(cap):
                        continue
                    price_text = f"{price:,} ₽".replace(",", " ") if price else "не распознана"
                    msg = (
                        f"🆕 <b>{html.escape(title[:250])}</b>\n"
                        f"📍 {html.escape(CONFIG.get('city', 'Оренбург'))}\n"
                        f"💰 Цена: {price_text}\n"
                        f"Источник: {html.escape(source.get('name', 'RSS'))}\n"
                        f'<a href="{html.escape(link, quote=True)}">Открыть объявление</a>\n\n'
                        "<i>Проверьте состояние, комплектность и продавца перед покупкой.</i>"
                    )
                    send(chat_id, msg)
                    sent.add(link)
            except Exception as exc:
                print(f"Feed error ({source.get('name')}): {exc}")
        state["sent"] = list(sent)[-3000:]

    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Completed at", datetime.now(timezone.utc).isoformat())

if __name__ == "__main__":
    main()
