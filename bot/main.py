"""Запуск: python main.py. Настройки берутся из файла .env рядом с этим файлом."""
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from genplan_bot.bot import Bot


def load_config():
    cfg = {}
    env = Path(__file__).with_name(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                    value = value[1:-1]  # BOT_TOKEN='...' или "..."
                cfg[key.strip()] = value
    cfg.update({k: v for k, v in os.environ.items() if k == "BOT_TOKEN" or k.startswith(("DB_", "GEMINI_"))})
    return cfg


class Telegram:
    def __init__(self, token, base="https://api.telegram.org"):
        self.url = f"{base}/bot{token}/"
        try:
            # сертификаты из хранилища Windows: работает, когда антивирус/прокси
            # подменяет HTTPS своим сертификатом (CERTIFICATE_VERIFY_FAILED)
            import ssl
            import truststore
            self.context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except ImportError:
            self.context = None

    def call(self, method, **params):
        request = urllib.request.Request(
            self.url + method, data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=70, context=self.context) as response:
            return json.load(response)["result"]

    def send(self, chat, text, markup):
        params = {"chat_id": chat, "text": text}
        if markup:
            params["reply_markup"] = markup
        self.call("sendMessage", **params)


def process(bot, update):
    message = update.get("message") or {}
    if "text" not in message:
        return
    chat = message["chat"]["id"]
    try:
        bot.handle(chat, message["text"])
    except Exception:
        # без текста исключения: в нём может оказаться адрес запроса с токеном
        logging.error("Ошибка при обработке сообщения: %s", sys.exc_info()[0].__name__)
        try:
            bot.send(chat, "Произошла ошибка. Проверьте, что PostgreSQL запущен, и попробуйте /start.")
        except Exception:
            logging.error("Не удалось отправить сообщение об ошибке")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    cfg = load_config()
    if not cfg.get("BOT_TOKEN"):
        sys.exit("Нет BOT_TOKEN. Скопируйте .env.example в .env и заполните.")
    from genplan_bot.db import Database
    db = Database(cfg)
    api = Telegram(cfg["BOT_TOKEN"])
    try:
        me = api.call("getMe")
    except urllib.error.HTTPError as e:
        sys.exit(f"Telegram отклонил запрос (HTTP {e.code}). Проверьте BOT_TOKEN.")
    except urllib.error.URLError as e:
        sys.exit(f"Нет связи с api.telegram.org: {e.reason}")
    logging.info("База подключена (порт %s). Бот @%s запущен. Остановка: Ctrl+C", db.port, me["username"])
    ai = None
    if cfg.get("GEMINI_API_KEY"):
        from genplan_bot.ai import Gemini
        model = cfg.get("GEMINI_MODEL") or "gemini-3.5-flash"
        ai = Gemini(cfg["GEMINI_API_KEY"], model)
        logging.info("ИИ Gemini подключён (%s)", model)
    else:
        logging.info("GEMINI_API_KEY не задан: ИИ-ответы выключены")
    bot = Bot(db, api.send, ai, lambda chat: api.call("sendChatAction", chat_id=chat, action="typing"))
    offset = 0
    while True:
        try:
            for update in api.call("getUpdates", offset=offset, timeout=50):
                offset = update["update_id"] + 1
                process(bot, update)
        except KeyboardInterrupt:
            break
        except Exception:
            logging.error("Нет связи с Telegram (%s), повтор через 5 с", sys.exc_info()[0].__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
