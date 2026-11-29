"""Нормы и расчёты. Каждый результат ссылается на документ, пункт и страницу PDF,
по которой цифру можно проверить. Модуль не зависит от Telegram и БД."""
from dataclasses import dataclass, field
from math import ceil

PLAN = "СП РК 3.01-101-2013"
FLAT = "СП РК 3.02-101-2012"
PUB = "СП РК 3.02-107-2014"
PARK = "СП РК 3.03-105-2014"


@dataclass(frozen=True)
class Ref:
    doc: str
    label: str            # что показать пользователю
    page: int             # страница PDF
    clause: str | None = None   # номер пункта в БД, если есть

    def __str__(self):
        return f"{self.doc}, {self.label}, стр. {self.page}"


@dataclass
class Finding:
    status: str           # fail | warn | ok | skip
    title: str
    detail: str = ""
    ref: Ref | None = None


@dataclass
class Report:
    tep: list = field(default_factory=list)
    findings: list = field(default_factory=list)

    def add(self, status, title, detail="", ref=None):
        self.findings.append(Finding(status, title, detail, ref))


# Таблица А.1: (название, предельный Кз, нижняя и верхняя граница Кпз)
ZONES = {
    "mf_main": ("Многоэтажная жилая, примагистральная", 0.7, 2.0, 2.5),
    "mf_inner": ("Многоэтажная жилая, межмагистральная до 100 га", 0.6, 1.5, 2.0),
    "mf_big": ("Многоэтажная жилая, межмагистральная >100 га", 0.4, 1.2, 1.2),
    "mf_rec": ("Многоэтажная жилая, реконструируемая", 0.6, 1.6, 1.6),
    "mid": ("Жилая малой и средней этажности", 0.4, 0.8, 0.8),
    "block": ("Блокированная с приквартирными участками", 0.3, 0.6, 0.6),
    "house": ("1-2-квартирные дома с участками", 0.2, 0.4, 0.4),
    "multi": ("Общественно-деловая многофункциональная", 1.0, 3.0, 3.0),
    "spec": ("Специализированная общественная", 0.8, 2.4, 2.4),
    "comm": ("Коммунально-складская", 0.6, 1.8, 1.8),
}
ZONES_BY_TYPE = {
    "flat": ["mf_main", "mf_inner", "mf_big", "mf_rec", "mid", "block", "house"],
    "public": ["multi", "spec"],
    "parking": ["multi", "spec", "comm"],
}

# Таблица Д.1: (название, что вводить, расчётных единиц на 1 машино-место: мин, макс)
PUBLIC_TYPES = {
    "office": ("Офис / бизнес-центр", "расчётная площадь, м²", 9, 17),
    "grocery": ("Продуктовый магазин", "общая площадь, м²", 25, 30),
    "pharmacy": ("Аптека", "общая площадь, м²", 25, 30),
    "salon": ("Салон красоты / ателье", "общая площадь, м²", 25, 30),
    "clinic": ("Специализированная поликлиника", "число посещений", 25, 33),
    "fitness": ("Фитнес / спортзал (для посетителей)", "единовременных посетителей", 6, 8),
    "hotel": ("Гостиница (не 4-5*)", "число номеров", 5, 7),
}

# Таблица 13-1: расстояние от стоянки, м, при вместимости <=10, 11-50, 51-100, 101-300
PARKING_GAP = {
    "house": ("жилых домов", (10, 15, 25, 35)),
    "public": ("общественных зданий", (10, 10, 15, 25)),
    "school": ("участков школ и детсадов", (15, 25, 25, 50)),
}

# Таблица 22: противопожарные расстояния по степеням огнестойкости
FIRE_CLASSES = {"1": "I-II", "3": "III", "5": "IIIа-V"}
FIRE_GAP = {("1", "1"): 6, ("1", "3"): 8, ("1", "5"): 10,
            ("3", "3"): 8, ("3", "5"): 10, ("5", "5"): 15}


def parking_gap(target, places):
    """Минимальное расстояние по таблице 13-1; None, если стоянка > 300 мест."""
    if places > 300:
        return None
    idx = 0 if places <= 10 else 1 if places <= 50 else 2 if places <= 100 else 3
    return PARKING_GAP[target][1][idx]


def min_lifts(floors):
    """Таблица Б.1. 0: по заданию на проектирование, None: расчётом."""
    if floors <= 5:
        return 0
    if floors <= 9:
        return 1
    if floors <= 17:
        return 2
    if floors <= 25:
        return 3
    return None


def fmt(x):
    return f"{x:,.2f}".replace(",", " ").rstrip("0").rstrip(".")


def _at_least(r, d, key, need, title, unit, ref, fail="fail"):
    value = d.get(key)
    if value is None:
        r.add("skip", title, "нет данных", ref)
    elif value + 1e-9 < need:
        r.add(fail, title, f"{fmt(value)} {unit}, требуется не менее {fmt(need)} {unit}", ref)
    else:
        r.add("ok", title, f"{fmt(value)} {unit} (минимум {fmt(need)})", ref)


def _density(r, d):
    plot, built, total = d.get("plot"), d.get("built"), d.get("total")
    zone = ZONES.get(d.get("zone"))
    table = Ref(PLAN, "приложение А, таблица А.1 (рекомендуемые значения)", 232)
    for title, value, limit, low in (
        ("Коэффициент застройки (Кз)", built / plot if plot and built else None,
         zone and zone[1], None),
        ("Коэффициент плотности застройки (Кпз)", total / plot if plot and total else None,
         zone and zone[3], zone and zone[2]),
    ):
        if value is None or not zone:
            r.add("skip", title, "нет данных", table)
            continue
        shown = f"{fmt(value)} при пределе {fmt(limit)}"
        if low and low != limit:
            shown += f" (диапазон {fmt(low)}-{fmt(limit)})"
        r.tep.append(f"{title}: {fmt(value)}")
        if value <= limit + 1e-9:
            r.add("ok", title, shown, table)
        elif value <= limit * 1.1 + 1e-9:
            r.add("warn", title, shown + ". Отклонение до 10 % возможно только при обосновании (п. 4.3.10)", table)
        else:
            r.add("fail", title, shown + ". Превышение больше 10 %", table)
    if plot and built:
        r.tep.append(f"Процент застройки: {fmt(built / plot * 100)} %")
        if built > plot:
            r.add("fail", "Площадь застройки больше площади участка", "проверьте исходные данные")


def _green(r, d):
    plot, green = d.get("plot"), d.get("green")
    ref = Ref(PLAN, "п. 6.5", 164, "6.5")
    if not plot or green is None:
        r.add("skip", "Озеленение", "нет данных", ref)
        return
    share = green / plot * 100
    r.tep.append(f"Озеленение: {fmt(green)} м² ({fmt(share)} % участка)")
    note = f"{fmt(share)} %. Норма 25 % установлена для жилого района в целом, не для отдельного участка"
    r.add("ok" if share >= 25 else "warn", "Озеленение (ориентир)", note, ref)


def _parking_distance(r, d, key, target, places):
    ref = Ref(PLAN, "п. 8.8.9, таблица 13-1", 201, "8.8.9")
    title = f"Расстояние от стоянки до {PARKING_GAP[target][0]}"
    if places is None or d.get(key) is None:
        r.add("skip", title, "нет данных", ref)
        return
    need = parking_gap(target, places)
    if need is None:
        r.add("warn", title, "стоянки более 300 мест размещают вне жилых районов, не ближе 50 м от жилых домов "
              "(примечание 4), расстояние согласуется с санэпиднадзором", ref)
        return
    _at_least(r, d, key, need, title, "м", ref)


def _fire(r, d):
    ref = Ref(PLAN, "раздел 13, таблица 22", 230)
    gap, own, other = d.get("fire_gap"), d.get("fire_own"), d.get("fire_other")
    if gap is None or not own or not other:
        r.add("skip", "Противопожарный разрыв", "нет данных", ref)
        return
    need = FIRE_GAP[tuple(sorted((own, other)))]
    if gap >= need:
        r.add("ok", "Противопожарный разрыв", f"{fmt(gap)} м (минимум {need})", ref)
    else:
        r.add("fail", "Противопожарный разрыв",
              f"{fmt(gap)} м, требуется {need} м. Проверьте примечания к таблице: "
              "противопожарная стена или стены без окон могут менять требование", ref)


def check_flat(d):
    r = Report()
    _density(r, d)
    _green(r, d)
    residents, places = d.get("residents"), d.get("parking")
    guest_ref = Ref(FLAT, "п. 4.4.7.5", 38, "4.4.7.5")
    if residents:
        need = ceil(residents * 40 / 1000)
        r.tep.append(f"Гостевые машино-места: не менее {need} (40 на 1000 жителей)")
        _at_least(r, d, "parking", need, "Гостевые машино-места", "мест", guest_ref)
        r.add("warn", "Места постоянного хранения", "таблица 13 с нормой для жилья исключена из редакции "
              "в базе: число принимайте по заданию и действующим актам", Ref(PLAN, "п. 8.8.1", 198, "8.8.1"))
        if d.get("plot"):
            r.tep.append(f"Участок на 1 жителя: {fmt(d['plot'] / residents)} м²")
        if d.get("total"):
            r.tep.append(f"Надземная площадь на 1 жителя: {fmt(d['total'] / residents)} м²")
    else:
        r.add("skip", "Гостевые машино-места", "нет числа жителей", guest_ref)

    plot = d.get("plot")
    playground_ref = Ref(PLAN, "п. 4.3.8", 157, "4.3.8")
    if plot and d.get("playground") is not None:
        share = d["playground"] / plot * 100
        r.tep.append(f"Площадки (дети, отдых, спорт): {fmt(share)} %")
        r.add("ok" if share >= 10 else "warn", "Площадки не менее 10 % квартала",
              f"{fmt(share)} %. Норма относится к жилому кварталу (микрорайону)", playground_ref)
    else:
        r.add("skip", "Площадь площадок", "нет данных", playground_ref)
    _at_least(r, d, "kids_gap", 12, "От окон до детской площадки", "м", playground_ref)

    public_ref = Ref(FLAT, "п. 4.3.4", 21, "4.3.4")
    if plot and d.get("public_zone") is not None:
        share = d["public_zone"] / plot * 100
        flats = d.get("flats")
        if share >= 20:
            r.add("ok", "Общественная зона участка", f"{fmt(share)} % (минимум 20)", public_ref)
        elif flats is not None and flats < 20:
            r.add("ok", "Общественная зона участка", f"{fmt(share)} %; при менее 20 квартирах допускается", public_ref)
        else:
            r.add("fail", "Общественная зона участка",
                  f"{fmt(share)} %, требуется 20 % (есть исключения, см. пункт)", public_ref)
    else:
        r.add("skip", "Общественная зона участка", "нет данных", public_ref)

    _parking_distance(r, d, "parking_gap", "house", places)

    cls = d.get("class")
    height_need = 3.0 if cls == "2" else 2.7
    height_ref = (Ref(FLAT, "таблица 1", 11) if cls in ("2", "3", "4")
                  else Ref(FLAT, "п. 4.4.4.6", 32, "4.4.4.6"))
    _at_least(r, d, "ceiling", height_need, "Высота жилых комнат", "м", height_ref)
    if cls in ("3", "4"):
        _at_least(r, d, "kitchen", 9, "Площадь кухни", "м²", Ref(FLAT, "таблица 1", 11))

    floors = d.get("floors")
    lift_ref = Ref(FLAT, "приложение Б, таблица Б.1", 63)
    if floors is None:
        r.add("skip", "Число лифтов", "нет этажности", lift_ref)
    elif cls not in ("3", "4"):
        r.add("warn", "Число лифтов", "для I-II классов принимается по заданию на проектирование",
              Ref(FLAT, "п. 4.4.3.17", 29, "4.4.3.17"))
    else:
        need = min_lifts(floors)
        if need is None:
            r.add("warn", "Число лифтов", "выше 25 этажей определяется расчётом", lift_ref)
        elif need == 0:
            r.add("ok", "Число лифтов", "до 5 этажей: по заданию на проектирование", lift_ref)
        else:
            _at_least(r, d, "lifts", need, "Число лифтов", "шт.", lift_ref)
    _fire(r, d)
    return r


def check_public(d):
    r = Report()
    _density(r, d)
    _green(r, d)
    kind = PUBLIC_TYPES.get(d.get("kind"))
    places, units = d.get("parking"), d.get("units")
    ref = Ref(PLAN, "приложение Д, таблица Д.1", 258)
    if kind and units:
        low, high = ceil(units / kind[3]), ceil(units / kind[2])
        r.tep.append(f"Машино-места: {low}-{high} (1 на {kind[2]}-{kind[3]}; {kind[1]})")
        if places is None:
            r.add("skip", "Машино-места", "не указано проектное число", ref)
        elif places < low:
            r.add("fail", "Машино-места", f"{places}, минимум по таблице {low}", ref)
        elif places < high:
            r.add("warn", "Машино-места", f"{places}: внутри диапазона {low}-{high}", ref)
        else:
            r.add("ok", "Машино-места", f"{places} (диапазон {low}-{high})", ref)
    else:
        r.add("skip", "Машино-места", "нет расчётных единиц", ref)

    disabled_ref = Ref(PLAN, "п. 8.8.6", 200, "8.8.6")
    if places and d.get("disabled") is not None:
        need = ceil(places * 0.1)
        r.add("ok" if d["disabled"] >= need else "warn", "Места для инвалидов",
              f"{d['disabled']} из {places}; 10 % = {need} (норма для специализированных зданий)", disabled_ref)
    else:
        r.add("skip", "Места для инвалидов", "нет данных", disabled_ref)
    _parking_distance(r, d, "parking_gap", "house", places)

    height = d.get("ceiling")
    height_ref = Ref(PUB, "п. 4.1.6", 108, "4.1.6")
    if height is None:
        r.add("skip", "Высота помещений", "нет данных", height_ref)
    elif height >= 3.0:
        r.add("ok", "Высота помещений", f"{fmt(height)} м (минимум 3)", height_ref)
    else:
        r.add("fail", "Высота помещений", f"{fmt(height)} м, требуется 3 м. Исключения: вместимость до 40 чел. "
              "или розница до 250 м² (п. 4.1.8)", height_ref)
    _fire(r, d)
    return r


def check_parking(d):
    r = Report()
    _density(r, d)
    places = d.get("parking")
    if places is not None:
        r.tep.append(f"Вместимость: {places} машино-мест")
    for key, target in (("gap_house", "house"), ("gap_public", "public"), ("gap_school", "school")):
        _parking_distance(r, d, key, target, places)
    exits_ref = Ref(PARK, "п. 4.1.6", 61, "4.1.6")
    _at_least(r, d, "exits", 2, "Эвакуационные выходы с этажа", "шт.", exits_ref)
    under = d.get("under_floors")
    lift_ref = Ref(PARK, "п. 4.1.5", 61, "4.1.5")
    if under is None:
        r.add("skip", "Грузовые лифты", "не указано число подземных этажей", lift_ref)
    elif under >= 2:
        _at_least(r, d, "cargo_lifts", 2, "Грузовые лифты (подземная стоянка)", "шт.", lift_ref)
    if under:
        _at_least(r, d, "ramp_gap", 15, "От въезда в подземный гараж до окон", "м",
                  Ref(PLAN, "п. 8.8.8", 200))
    _fire(r, d)
    return r


CHECKS = {"flat": check_flat, "public": check_public, "parking": check_parking}
TYPES = {"flat": "Многоквартирный жилой дом", "public": "Общественное здание", "parking": "Автостоянка"}

# Чек-листы: (что проверить, ссылка)
COMMON = [
    ("Кз и Кпз в пределах значений для зоны", Ref(PLAN, "приложение А", 232)),
    ("Противопожарные разрывы между зданиями", Ref(PLAN, "таблица 22", 230)),
    ("Площадка не относится к неблагоприятным в сейсмическом отношении",
     Ref("СП РК 2.03-30-2017", "п. 6.4.2", 145, "6.4.2")),
    ("На склонах круче 15° контур здания вне плоскости скольжения",
     Ref("СП РК 2.03-30-2017", "п. 6.4.5", 145, "6.4.5")),
]
CHECKLISTS = {
    "flat": COMMON + [
        ("Гостевые стоянки: 40 мест на 1000 жителей, до 200 м от подъездов", Ref(FLAT, "п. 4.4.7.5", 38, "4.4.7.5")),
        ("Площадки не менее 10 % квартала; от окон до детских не менее 12 м", Ref(PLAN, "п. 4.3.8", 157, "4.3.8")),
        ("Мусорные площадки не ближе 25 м к детским и спортивным", Ref(PLAN, "п. 4.3.9", 157, "4.3.9")),
        ("Общественная зона не менее 20 % участка", Ref(FLAT, "п. 4.3.4", 21, "4.3.4")),
        ("Дворовые площадки освещены и отгорожены от парковки", Ref(FLAT, "п. 4.3.5", 21, "4.3.5")),
        ("Высота жилых комнат не менее 2,7 м (II класс: 3 м)", Ref(FLAT, "п. 4.4.4.6", 32, "4.4.4.6")),
        ("Число лифтов соответствует этажности", Ref(FLAT, "приложение Б", 63)),
    ],
    "public": COMMON + [
        ("Машино-места по таблице Д.1", Ref(PLAN, "приложение Д", 258)),
        ("Места для инвалидов на парковке", Ref(PLAN, "п. 8.8.6", 200, "8.8.6")),
        ("Пешеходный подход от временной стоянки в пределах нормы", Ref(PLAN, "п. 8.8.3", 199, "8.8.3")),
        ("Высота помещений не менее 3 м", Ref(PUB, "п. 4.1.6", 108, "4.1.6")),
        ("Ширина эвакуационных выходов", Ref("СП РК 2.02-101-2022", "п. 5.2.2", 9, "5.2.2")),
        ("Число эвакуационных выходов", Ref("СП РК 2.02-101-2022", "п. 5.2.4", 9, "5.2.4")),
    ],
    "parking": COMMON + [
        ("Расстояния до зданий по таблице 13-1", Ref(PLAN, "п. 8.8.9", 201, "8.8.9")),
        ("Не менее двух эвакуационных выходов с этажа", Ref(PARK, "п. 4.1.6", 61, "4.1.6")),
        ("При 2+ подземных этажах не менее двух грузовых лифтов", Ref(PARK, "п. 4.1.5", 61, "4.1.5")),
        ("Проёмы встроенной стоянки: 4 м до окон выше или противопожарное заполнение",
         Ref(PARK, "п. 4.2.4", 62, "4.2.4")),
    ],
}
