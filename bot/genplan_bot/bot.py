"""Диалог бота. Транспорт (Telegram) передаётся снаружи функцией send."""
import logging
import sys

from . import rules
from .ai import MAX_QUESTION

SKIP = "Пропустить"
ICONS = {"fail": "❌", "warn": "⚠️", "ok": "✅", "skip": "⏭"}


def q(key, text, kind="float", options=None, when=None):
    return {"key": key, "text": text, "kind": kind, "options": options, "when": when}


def zone_q(btype):
    return q("zone", "Градостроительная зона участка?", "choice",
             {k: rules.ZONES[k][0] for k in rules.ZONES_BY_TYPE[btype]})


AREAS = [q("plot", "Площадь участка, м²?"), q("built", "Площадь застройки, м²?"),
         q("total", "Суммарная площадь всех надземных этажей, м²?")]
FIRE = [q("fire_gap", "Расстояние до ближайшего соседнего здания, м?"),
        q("fire_own", "Степень огнестойкости вашего здания?", "choice", rules.FIRE_CLASSES,
          lambda d: d.get("fire_gap") is not None),
        q("fire_other", "Степень огнестойкости соседнего здания?", "choice", rules.FIRE_CLASSES,
          lambda d: d.get("fire_gap") is not None)]

QUESTIONS = {
    "flat": [zone_q("flat"), *AREAS,
             q("class", "Класс жилья?", "choice", {"1": "I", "2": "II", "3": "III", "4": "IV"}),
             q("floors", "Этажность?", "int"), q("residents", "Число жителей?", "int"),
             q("flats", "Число квартир?", "int"), q("green", "Площадь озеленения, м²?"),
             q("playground", "Площадь площадок (дети, отдых, спорт), м²?"),
             q("public_zone", "Площадь общественной зоны на участке, м²?"),
             q("kids_gap", "От окон до детской площадки, м?"),
             q("parking", "Сколько открытых гостевых машино-мест запроектировано?", "int"),
             q("parking_gap", "От этой стоянки до окон жилого дома, м?"),
             q("ceiling", "Высота жилых комнат, м?"),
             q("kitchen", "Минимальная площадь кухни, м²?", when=lambda d: d.get("class") in ("3", "4")),
             q("lifts", "Число лифтов в секции?", "int",
               when=lambda d: (d.get("floors") or 0) > 5 and d.get("class") in ("3", "4")),
             *FIRE],
    "public": [zone_q("public"),
               q("kind", "Тип объекта?", "choice", {k: v[0] for k, v in rules.PUBLIC_TYPES.items()}),
               *AREAS,
               q("units", "Расчётный показатель для парковки: {unit}?",
                 when=lambda d: d.get("kind") is not None),
               q("green", "Площадь озеленения, м²?"),
               q("parking", "Сколько машино-мест запроектировано?", "int"),
               q("disabled", "Из них мест для инвалидов?", "int"),
               q("parking_gap", "От стоянки до окон ближайшего жилого дома, м?"),
               q("ceiling", "Высота помещений, м?"), *FIRE],
    "parking": [zone_q("parking"), *AREAS, q("parking", "Вместимость стоянки, машино-мест?", "int"),
                q("gap_house", "До окон ближайшего жилого дома, м?"),
                q("gap_public", "До окон общественного здания, м?"),
                q("gap_school", "До участка школы или детсада, м?"),
                q("exits", "Эвакуационных выходов с этажа?", "int"),
                q("under_floors", "Число подземных этажей (0, если нет)?", "int"),
                q("cargo_lifts", "Число грузовых лифтов?", "int",
                  when=lambda d: (d.get("under_floors") or 0) >= 2),
                q("ramp_gap", "От въезда в подземный гараж до окон, м?",
                  when=lambda d: (d.get("under_floors") or 0) >= 1),
                *FIRE],
}

MENU = [["🏗 Проверить участок", "📋 Чек-лист"],
        ["🔎 Поиск по СП", "📚 Каталог АГСК"],
        ["🏙 Генплан Алматы", "🤖 Спросить ИИ"],
        ["ℹ️ Помощь"]]
HELP = ("Предварительная проверка эскиза по СП РК и расчёт ТЭП. 3D-модель не нужна.\n\n"
        "Команды:\n/check — проверить участок\n/list — чек-лист по типу здания\n"
        "/search слова — поиск по сводам правил\n/term слово — определение термина\n"
        "/p код пункт — текст пункта, например /p 3.01-101 4.3.8\n/catalog слово — каталог АГСК-1\n"
        "/genplan [слова] — показатели и текст Генплана Алматы\n"
        "/ask вопрос — вопрос ИИ по нормам и градостроительству (можно просто написать вопрос)\n/cancel — отменить ввод\n\n"
        "Это учебный помощник, а не экспертиза: проверяются не все требования, "
        "цифры сверяйте с официальным текстом документа.")


def keyboard(rows):
    return {"keyboard": [[{"text": t} for t in row] for row in rows], "resize_keyboard": True}


def cut(text, n):
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def parse_number(text, kind):
    value = float(text.replace(" ", "").replace(",", "."))
    if not 0 <= value < 1e9:
        raise ValueError
    if kind == "int":
        if value != int(value):
            raise ValueError
        return int(value)
    return value


class Bot:
    def __init__(self, db, send, ai=None, typing=None):
        self.db = db
        self.send_raw = send
        self.ai = ai
        self.typing = typing
        self.sessions = {}

    def send(self, chat, text, markup=None):
        while len(text) > 4000:
            at = text.rfind("\n", 0, 4000)
            at = at if at > 1000 else 4000
            self.send_raw(chat, text[:at], None)
            text = text[at:].lstrip()
        self.send_raw(chat, text, markup)

    # ---------- диалог ----------
    def handle(self, chat, text):
        text = (text or "").strip()
        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower()
        buttons = {"🏗 Проверить участок": "/check", "📋 Чек-лист": "/list", "🔎 Поиск по СП": "/search",
                   "📚 Каталог АГСК": "/catalog", "🏙 Генплан Алматы": "/genplan", "🤖 Спросить ИИ": "/ask",
                   "ℹ️ Помощь": "/help"}
        if text in buttons:
            cmd, arg = buttons[text], ""
        arg = arg.strip()
        if cmd in ("/start", "/help", "/cancel"):
            self.sessions.pop(chat, None)
            self.send(chat, "Отменено." if cmd == "/cancel" else HELP, keyboard(MENU))
        elif cmd in ("/check", "/list"):
            self.sessions[chat] = {"mode": cmd[1:]}
            self.send(chat, "Тип здания?", keyboard([[v] for v in rules.TYPES.values()]))
        elif cmd in ("/search", "/term", "/catalog"):
            if arg:
                self.sessions.pop(chat, None)
                self.lookup(chat, cmd, arg)
            else:
                self.sessions[chat] = {"mode": "lookup", "cmd": cmd}
                self.send(chat, "Что искать?")
        elif cmd == "/genplan":
            self.sessions.pop(chat, None)
            self.genplan(chat, arg)
        elif cmd == "/ask":
            self.sessions.pop(chat, None)
            if arg:
                self.ask_ai(chat, arg)
            else:
                self.sessions[chat] = {"mode": "ai"}
                self.send(chat, "Задайте вопрос по строительным нормам, проектированию или Генплану Алматы.")
        elif cmd == "/p":
            self.show_clause(chat, arg)
        elif chat in self.sessions:
            self.step(chat, text)
        elif self.ai and not text.startswith("/"):
            self.ask_ai(chat, text)
        else:
            self.send(chat, "Выберите действие в меню или /help.", keyboard(MENU))

    def ask_ai(self, chat, question):
        if not self.ai:
            self.send(chat, "ИИ не подключён: добавьте GEMINI_API_KEY в .env.", keyboard(MENU))
            return
        if len(question) > MAX_QUESTION:
            self.send(chat, f"Вопрос слишком длинный, сократите до {MAX_QUESTION} символов.")
            return
        if self.typing:
            try:
                self.typing(chat)
            except Exception:
                pass
        try:
            sources = [f"[{src}]\n{cut(body, 1200)}" for src, body, _ in self.db.search_context(question)]
        except Exception:
            logging.error("Поиск контекста для ИИ: %s", sys.exc_info()[0].__name__)
            sources = []
        try:
            answer = self.ai.ask(question, sources)
        except Exception:
            logging.error("Ошибка Gemini: %s", sys.exc_info()[0].__name__)
            self.send(chat, "ИИ сейчас недоступен, попробуйте позже.", keyboard(MENU))
            return
        if answer is None:
            self.send(chat, "Я отвечаю только на вопросы о строительных нормах РК, проектировании "
                            "и Генплане Алматы. Переформулируйте вопрос или выберите действие в меню.",
                      keyboard(MENU))
        else:
            self.send(chat, "🤖 " + answer, keyboard(MENU))

    def step(self, chat, text):
        s = self.sessions[chat]
        if s["mode"] == "lookup":
            del self.sessions[chat]
            self.lookup(chat, s["cmd"], text)
            return
        if s["mode"] == "ai":
            del self.sessions[chat]
            self.ask_ai(chat, text)
            return
        if "type" not in s:
            btype = next((k for k, v in rules.TYPES.items() if v == text), None)
            if not btype:
                self.send(chat, "Выберите тип кнопкой.")
                return
            if s["mode"] == "list":
                del self.sessions[chat]
                self.checklist(chat, btype)
                return
            s.update(type=btype, data={}, index=0)
            self.ask(chat)
            return
        question = QUESTIONS[s["type"]][s["index"]]
        if text != SKIP:
            try:
                if question["kind"] == "choice":
                    value = next(k for k, v in question["options"].items() if v == text)
                else:
                    value = parse_number(text, question["kind"])
                    if question["key"] in ("plot", "floors", "residents") and value <= 0:
                        raise ValueError
            except (ValueError, StopIteration):
                self.send(chat, "Не понял ответ. Выберите кнопку или введите число "
                                "(целое там, где речь о штуках).")
                return
            s["data"][question["key"]] = value
        s["index"] += 1
        self.ask(chat)

    def ask(self, chat):
        s = self.sessions[chat]
        questions = QUESTIONS[s["type"]]
        while s["index"] < len(questions):
            item = questions[s["index"]]
            if item["when"] is None or item["when"](s["data"]):
                text = item["text"]
                if "{unit}" in text:
                    text = text.format(unit=rules.PUBLIC_TYPES[s["data"]["kind"]][1])
                rows = [[v] for v in item["options"].values()] if item["options"] else []
                self.send(chat, text, keyboard(rows + [[SKIP], ["/cancel"]]))
                return
            s["index"] += 1
        del self.sessions[chat]
        self.report(chat, s["type"], s["data"])

    # ---------- результаты ----------
    def excerpt(self, ref, n=350):
        if not ref or not ref.clause:
            return ""
        rows = self.db.clause(ref.doc, ref.clause)
        return f"\n   «{cut(rows[0][2], n)}»" if rows else ""

    def report(self, chat, btype, data):
        r = rules.CHECKS[btype](data)
        out = [f"📊 {rules.TYPES[btype]}", "", "ТЭП:"]
        out += [f"• {line}" for line in r.tep] or ["• недостаточно данных"]
        for status, header in (("fail", "Нарушения"), ("warn", "Обратите внимание"),
                               ("ok", "Соответствует"), ("skip", "Не проверено")):
            items = [f for f in r.findings if f.status == status]
            if not items:
                continue
            out += ["", f"{ICONS[status]} {header} ({len(items)}):"]
            for f in items:
                if status == "skip":
                    out.append(f"• {f.title}: {f.detail}")
                    continue
                out.append(f"• {f.title}: {f.detail}")
                if f.ref:
                    out.append(f"   📖 {f.ref}" + (self.excerpt(f.ref) if status == "fail" else ""))
        out += ["", "Проверены только перечисленные пункты. Это не заключение экспертизы.",
                "Полный текст пункта: /p код пункт. Чек-лист: /list"]
        self.send(chat, "\n".join(out), keyboard(MENU))

    def checklist(self, chat, btype):
        out = [f"📋 Чек-лист: {rules.TYPES[btype]}", ""]
        for i, (title, ref) in enumerate(rules.CHECKLISTS[btype], 1):
            out.append(f"☐ {i}. {title}\n   📖 {ref}")
        self.send(chat, "\n".join(out), keyboard(MENU))

    def show_clause(self, chat, arg):
        parts = arg.split()
        if len(parts) != 2:
            self.send(chat, "Формат: /p 3.01-101 4.3.8")
            return
        code, number = parts
        for doc in (rules.PLAN, rules.FLAT, rules.PUB, rules.PARK,
                    "СП РК 2.02-101-2022", "СП РК 2.03-30-2017"):
            if code in doc:
                rows = self.db.clause(doc, number)
                if rows:
                    self.send(chat, f"{doc}, п. {number}, стр. {rows[0][1]}\n\n{rows[0][2]}")
                    return
        self.send(chat, "Такой пункт в базе не найден.")

    def lookup(self, chat, cmd, text):
        if cmd == "/catalog":
            out = [f"• {code} — {title}" for code, title in self.db.search_catalog(text)]
        elif cmd == "/term":
            out = [f"• {term} ({doc}): {cut(definition, 600)}"
                   for doc, term, definition in self.db.search_terms(text)]
        else:
            out = [f"📖 {doc}, {'п. ' + number if number else 'фрагмент'}, стр. {page}\n{cut(body, 600)}\n"
                   for doc, number, page, body in self.db.search_norms(text)]
        self.send(chat, "\n".join(out) if out else "Ничего не найдено. Попробуйте другие слова.",
                  keyboard(MENU))

    def genplan(self, chat, text):
        if text:
            out = [f"🏙 {title}\n{cut(body, 600)}\n" for title, body in self.db.search_genplan(text)]
        else:
            show = lambda v: "—" if v is None else str(v)
            out = ["Генплан Алматы: 2025 → 2030 → 2040", ""]
            out += [f"• {name}, {unit}: {show(a)} → {show(b)} → {show(c)}"
                    for name, unit, a, b, c in self.db.indicators()]
            out += ["", "Поиск по тексту: /genplan метро"]
        self.send(chat, "\n".join(out) if out else "Ничего не найдено.", keyboard(MENU))
