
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
    api("sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "false"
    })


def clean(s):
    return html.unescape(re.sub(r"<[^>]*>", " ", str(s or ""))).strip()


def number_from_text(value):
    value = clean(value).replace("\xa0", " ").replace(",", ".").strip()

    # Форматы: 15000, 15 000, 15к, 15 тыс.
    m = re.search(
        r"(?<!\d)(\d+(?:[\s]\d{3})*(?:[.,]\d+)?)\s*(тыс\.?|тысяч|к|k)?",
        value,
        re.I
    )
    if not m:
        return None

    try:
        number = float(m.group(1).replace(" ", "").replace(",", "."))
        suffix = (m.group(2) or "").lower()

        if suffix in ("к", "k") or suffix.startswith("тыс"):
            number *= 1000

        result = int(number)
        return result if result > 0 else None
    except ValueError:
        return None


def parse_price(text, structured_prices=None):
    # Сначала проверяем отдельные поля цены из RSS/Atom.
    for value in structured_prices or []:
        price = number_from_text(value)
        if price:
            return price

    text = clean(text).replace("\xa0", " ")

    # В обычном тексте ищем цену с валютой или сокращением.
    patterns = [
        r"(?<!\d)(\d[\d\s]*(?:[.,]\d+)?)\s*(?:₽|руб(?:\.|лей)?|рубля|рублей)\b?",
        r"(?<!\d)(\d+(?:[.,]\d+)?)\s*(?:тыс\.?|тысяч|к|k)\b"
    ]

    for pattern in patterns:
        m = re.search(pattern, text, re.I)
        if m:
            price = number_from_text(m.group(0))
            if price:
                return price

    return None


def local_name(tag):
    return tag.split("}")[-1].lower()


def read_feed(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "OrenburgDealHunter/1.1"}
    )

    with urllib.request.urlopen(req, timeout=25) as response:
        raw = response.read()

    root = ET.fromstring(raw)
    items = []

    # RSS
    entries = root.findall(".//item")

    # Atom
    if not entries:
        entries = [
            el for el in root.iter()
            if local_name(el.tag) == "entry"
        ]

    for entry in entries:
        title = ""
        link = ""
        descriptions = []
        prices = []

        for el in entry.iter():
            tag = local_name(el.tag)
            value = "".join(el.itertext()).strip()

            if tag == "title" and not title:
                title = value

            elif tag == "link":
                href = el.attrib.get("href", "")
                rel = el.attrib.get("rel", "alternate")
                if href and rel == "alternate" and not link:
                    link = href
                elif href and not link:
                    link = href
                elif value and not link:
                    link = value

            elif tag in (
                "description", "summary", "content",
                "encoded", "fulltext"
            ):
                if value:
                    descriptions.append(value)

            # Цена может находиться в отдельном XML-поле.
            if any(word in tag for word in ("price", "cost")):
                if value:
                    prices.append(value)

            # Иногда цена передаётся атрибутом XML.
            for attr, attr_value in el.attrib.items():
                if any(word in local_name(attr) for word in ("price", "cost")):
                    prices.append(attr_value)

        items.append({
            "title": title,
            "link": link,
            "description": " ".join(descriptions),
            "prices": prices
        })

    return items


def main():
    updates = api("getUpdates", {
        "offset": state["offset"],
        "timeout": 0
    })

    for update in updates.get("result", []):
        state["offset"] = max(
            state["offset"],
            update["update_id"] + 1
        )

        message = update.get("message") or update.get("edited_message") or {}
        text = (message.get("text") or "").strip()
        chat = message.get("chat", {})
        chat_id = chat.get("id")

        if text.startswith("/start") and chat_id:
            state["chat_id"] = chat_id
            send(
                chat_id,
                "🔎 <b>Оренбург Deal Hunter подключён!</b>\n"
                "Я буду присылать новые объявления из настроенных RSS-источников.\n"
                "Проверка запускается примерно раз в 5 минут."
            )

        elif text.startswith("/help") and chat_id:
            send(
                chat_id,
                "Бот ищет по RSS/Atom-лентам. "
                "Источники добавляются в config.json."
            )

    chat_id = state.get("chat_id")

    if chat_id:
        keywords = [
            x.lower() for x in CONFIG.get("keywords", [])
        ]
        city_terms = [
            x.lower() for x in CONFIG.get(
                "city_terms",
                ["оренбург", "оренбургская область"]
            )
        ]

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

                    if (
                        CONFIG.get("require_city_mention", False)
                        and not any(c in full for c in city_terms)
                    ):
                        continue

                    price = parse_price(
                        f"{title} {desc}",
                        item.get("prices", [])
                    )

                    cap = CONFIG.get("max_price_rub")

                    if cap and price is not None and price > int(cap):
                        continue

                    price_text = (
                        f"{price:,} ₽".replace(",", " ")
                        if price is not None
                        else "не распознана"
                    )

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
                print(
                    f"Feed error ({source.get('name')}): {exc}"
                )

        state["sent"] = list(sent)[-3000:]

    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("Completed at", datetime.now(timezone.utc).isoformat())


if __name__ == "__main__":
    main()
