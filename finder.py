"""Ищет небольшие проекты на Freelancer.com и присылает новые в Telegram.

Запускается по расписанию в GitHub Actions (бесплатно, компьютер не нужен).
Секреты берёт из переменных окружения: TELEGRAM_TOKEN и, по желанию, CHAT_ID.
"""
import html
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

QUERIES = ["data entry", "copy typing", "translation russian",
           "translation polish", "translation ukrainian"]
MAX_USD = 50
MAX_PER_RUN = 10
BAD_WORDS = ["deposit", "registration fee", "investment", "casino", "betting",
             "crypto", "telegram", "whatsapp"]

API = "https://www.freelancer.com/api/projects/0.1/projects/active/"
SEEN_FILE = Path(__file__).with_name("seen.json")


def get_json(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "task-finder/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def telegram(token, method, **params):
    return get_json(f"https://api.telegram.org/bot{token}/{method}", params)["result"]


def check(project):
    """(мин, макс) в долларах, если задание подходит, иначе None."""
    budget = project.get("budget") or {}
    rate = (project.get("currency") or {}).get("exchange_rate")
    if project.get("type") != "fixed" or not rate or not budget.get("maximum"):
        return None
    low = (budget.get("minimum") or 0) * rate
    high = budget["maximum"] * rate
    text = (project.get("title", "") + " " + project.get("preview_description", "")).lower()
    if high > MAX_USD or any(word in text for word in BAD_WORDS):
        return None
    return round(low), round(high)


def find_tasks(seen):
    found = []
    for query in QUERIES:
        try:
            data = get_json(API, {"query": query, "limit": 30, "compact": "true",
                                  "project_types[]": "fixed",
                                  "sort_field": "time_updated"})
        except Exception as error:
            print("Ошибка Freelancer:", error)
            continue
        for project in data["result"]["projects"]:
            price = check(project)
            if price and project["id"] not in seen:
                seen.append(project["id"])
                found.append((project, price))
        time.sleep(1)
    return found


def main():
    token = os.environ["TELEGRAM_TOKEN"]
    chat_id = os.environ.get("CHAT_ID")
    if not chat_id:
        updates = telegram(token, "getUpdates")
        chats = [u["message"]["chat"]["id"] for u in updates if "message" in u]
        if not chats:
            print("Напишите боту /start в Telegram и запустите снова.")
            return
        chat_id = chats[0]
        print("CHAT_ID =", chat_id)

    seen = json.loads(SEEN_FILE.read_text()) if SEEN_FILE.exists() else []
    tasks = find_tasks(seen)[:MAX_PER_RUN]
    for project, (low, high) in tasks:
        bids = (project.get("bid_stats") or {}).get("bid_count", "?")
        text = (f"<b>{html.escape(project.get('title', ''))}</b>\n"
                f"Бюджет: ${low}–{high}. Откликов: {bids}\n"
                f"{html.escape(project.get('preview_description', ''))}\n"
                f"https://www.freelancer.com/projects/{project.get('seo_url', project['id'])}")
        telegram(token, "sendMessage", chat_id=chat_id, text=text, parse_mode="HTML")
    SEEN_FILE.write_text(json.dumps(seen[-2000:]))
    print("Отправлено заданий:", len(tasks))


if __name__ == "__main__":
    main()
