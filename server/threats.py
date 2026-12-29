# -*- coding: utf-8 -*-
"""
Розпізнавання попереджень «що куди летить» у дописах Telegram-каналів
(Повітряні сили, ОВА, моніторингові канали).

Допис ділиться на рядки/речення; рядок вважається попередженням, якщо в ньому є
тип загрози (БпЛА, ракета, балістика, КАБ, швидкісна ціль) і місто чи область,
а сам допис не є повідомленням про влучання (ті йдуть у рейтинг).
"""
import re
import time

import rating_core as rc

KINDS = [   # (код, назва, значок, шаблон) — порядок = пріоритет
    ("bal", "балістика", "🚀", r"балістик|балістичн|баллистик|баллистическ|іскандер|искандер|кинджал|кинжал"),
    ("rkt", "ракети", "🚀", r"ракет|крилат|крылат|калібр|калибр|\bх-\d+"),
    ("fast", "швидкісна ціль", "⚡", r"швидкісн(?!\w*\s+(?:інтернет|потяг|поїзд|трас|дорог|ліфт|зарядк))\w*|скоростн(?!\w*\s+(?:интернет|поезд|трасс|дорог|лифт))\w*"),
    ("jet", "реактивний БпЛА", "✈️", r"реактивн\w* (?:бпла|безпілот|беспилот|шахед|дрон)"),
    ("kab", "КАБи", "💣", r"(?-i:\bКАБ(?:и|ів|ами|ам|ах|у|ом)?\b)|авіабомб|авиабомб|керован\w* (?:авіа)?бомб|управляем\w* (?:авиа)?бомб"),
    ("uav", "БпЛА", "🛵", r"бпла|безпілот|беспилот|шахед|дрон|мопед|герань|гербер|🛵|🏍"),
]
KIND_RES = [(k, n, ic, re.compile(rx, re.I)) for k, n, ic, rx in KINDS]
MOVE_RE = re.compile(r"курс\w*|напрям|у бік|в бік|рухає|руха|летить|летять|заход\w*|загроз|в районі|"
                     r"над |повз|прямує|на підльоті|підлітає|в сторону|кружля|маневр|направлени|летит|движ|подлет|в районе|➡|→|⬆|⬇|↗|↘|↙|↖", re.I)
CLEAR_RE = re.compile(r"відбій|відбою|отбой|загроз\w* (?:минула|немає)|чисто\b", re.I)

# офіційні/новинні канали без ОВА-прив'язки, де теж потрібен явний напрямок руху
STRICT_CHANNELS = {"dsns_telegram", "generalstaffzsu", "mvs_ukraine", "ua_national_police", "ukrenergo",
                   "centercounteringdisinformation", "air_alert_ua"}

REGIONS = {
    "Київщина": r"Київщин|Київськ\w* обл",
    "Полтавщина": r"Полтавщин|Полтавськ\w* обл",
    "Кіровоградщина": r"Кіровоградщин|Кіровоградськ\w* обл",
    "Черкащина": r"Черкащин|Черкаськ\w* обл",
    "Вінниччина": r"Вінниччин|Вінницьк\w* обл",
    "Житомирщина": r"Житомирщин|Житомирськ\w* обл",
    "Хмельниччина": r"Хмельниччин|Хмельницьк\w* обл",
    "Рівненщина": r"Рівненщин|Рівненськ\w* обл",
    "Волинь": r"Волин[ьіюя]|Волинськ\w* обл",
    "Тернопільщина": r"Тернопільщин|Тернопільськ\w* обл",
    "Львівщина": r"Львівщин|Львівськ\w* обл",
    "Прикарпаття": r"Прикарпатт|Івано-Франківщин|Івано-Франківськ\w* обл",
    "Закарпаття": r"Закарпатт|Закарпатськ\w* обл",
    "Буковина": r"Буковин|Чернівецьк\w* обл",
    "Дніпропетровщина": r"Дніпропетровщин|Дніпропетровськ\w* обл|Січеславщин",
    "Одещина": r"Одещин|Одеськ\w* обл",
    "Миколаївщина": r"Миколаївщин|Миколаївськ\w* обл",
    "Харківщина": r"Харківщин|Харківськ\w* обл",
    "Запоріжжя": r"Запорізьк\w* обл|Запоріжжі? області",
    "Сумщина": r"Сумщин|Сумськ\w* обл", "Чернігівщина": r"Чернігівщин|Чернігівськ\w* обл",
    "Херсонщина": r"Херсонщин|Херсонськ\w* обл", "Донеччина": r"Донеччин|Донецьк\w* обл",
    "Луганщина": r"Луганщин|Луганськ\w* обл", "Крим": r"\bКрим\w*",
}
REGION_RES = {n: re.compile(rx, re.I) for n, rx in REGIONS.items()}
# російськомовні назви міст (для моніторингових каналів, що пишуть російською)
RU_CITIES = {
    "Київ": r"\bКиев(?:а|е|у|ом)?\b", "Біла Церква": r"\bБел(?:ая|ой|ую) Церк(?:овь|ви)\b", "Бровари": r"\bБровар(?:ы|ах|ам)\b",
    "Бориспіль": r"\bБориспол(?:ь|е|я|ю)\b", "Полтава": r"\bПолтав(?:а|е|ы|у|ой)\b", "Кременчук": r"\bКременчуг(?:е|а|у|ом)?\b",
    "Горішні Плавні": r"\bГоришни\w* Плавн\w*|Комсомольск\w*", "Миргород": r"\bМиргород(?:е|а|у)?\b", "Лубни": r"\bЛубн(?:ы|ах|ам)\b",
    "Кропивницький": r"\bКропивницк(?:ий|ом|ого|ому)\b", "Олександрія": r"\bАлександри(?:я|и|ю)\b", "Світловодськ": r"\bСветловодск\w*",
    "Знам'янка": r"\bЗнаменк\w*", "Черкаси": r"\bЧеркасс(?:ы|ах|ам)\b", "Умань": r"\bУман(?:ь|и)\b", "Сміла": r"\bСмел(?:а|ой|у|е)\b",
    "Вінниця": r"\bВинниц(?:а|е|у|ы|ей)\b", "Козятин": r"\bКазатин\w*", "Житомир": r"\bЖитомир(?:е|а|у)?\b", "Бердичів": r"\bБердичев\w*",
    "Коростень": r"\bКоростен(?:ь|е|я)\b", "Хмельницький": r"\bХмельницк(?:ий|ом|ого|ому)\b", "Старокостянтинів": r"\bСтароконстантинов\w*",
    "Шепетівка": r"\bШепетовк\w*", "Рівне": r"\bРовн(?:о|ом|ое|ому|ого)\b", "Луцьк": r"\bЛуцк(?:е|а|у)?\b", "Ковель": r"\bКовел(?:ь|е|я)\b",
    "Тернопіль": r"\bТернопол(?:ь|е|я|ю)\b", "Львів": r"\bЛьвов(?:е|а|у)?\b", "Стрий": r"\bСтры(?:й|ю|е)\b", "Дрогобич": r"\bДрогобыч\w*",
    "Івано-Франківськ": r"\bИвано-Франковск\w*", "Калуш": r"\bКалуш\w*", "Ужгород": r"\bУжгород\w*", "Мукачево": r"\bМукачев\w*",
    "Чернівці": r"\bЧерновц(?:ы|ах|ам)\b", "Дніпро": r"\bДнепр(?:е|а|у)?\b(?!о)", "Одеса": r"\bОдесс(?:а|е|ы|у|ой)\b",
    "Миколаїв": r"\bНиколаев(?:е|а|у)?\b", "Харків": r"\bХарьков(?:е|а|у)?\b", "Запоріжжя": r"\bЗапорожь(?:е|я|ю)\b",
    "Кривий Ріг": r"\bКрив(?:ой|ом|ого) Ро?г(?:е|а)?\b",
}
RU_CITY_RES = {c: re.compile(rx, 0 if c in ("Рівне", "Сміла", "Стрий", "Лубни", "Умань") else re.I) for c, rx in RU_CITIES.items()}
# російські назви решти міст України (з Вікіданих)
try:
    import cities_all as _CA
    for _n, _ru in rc.RU_NAMES.items():
        if _n not in RU_CITY_RES and _n not in rc.AMBIGUOUS and len(_ru) >= 5:
            RU_CITY_RES[_n] = re.compile(_CA.ru_regex(_ru))
except Exception:
    pass
# назви, що збігаються зі звичайними словами, лишаються чутливими до регістру
_CASE_SENSITIVE = {"Рівне", "Сміла", "Стрий", "Лубни", "Умань"}


def _ci(city_res):
    """Копія шаблонів міст без урахування регістру (крім неоднозначних назв)."""
    key = id(city_res)
    if key not in _CI_CACHE:
        base = set(rc.CITIES) | set(rc.BORDER_CITIES)      # без регістру — лише основні міста; решта — з великої літери
        _CI_CACHE[key] = {c: (re.compile(rx.pattern, re.I) if c in base and c not in _CASE_SENSITIVE else rx) for c, rx in city_res.items()}
    return _CI_CACHE[key]


_CI_CACHE = {}
RU_REGIONS = {
    "Київщина": r"Киевщин|Киевск\w* обл", "Полтавщина": r"Полтавск\w* обл", "Кіровоградщина": r"Кировоградщин|Кировоградск\w* обл",
    "Черкащина": r"Черкасск\w* обл", "Вінниччина": r"Винничин|Винницк\w* обл", "Житомирщина": r"Житомирск\w* обл",
    "Хмельниччина": r"Хмельничин|Хмельницк\w* обл", "Рівненщина": r"Ровенск\w* обл", "Волинь": r"Волын|Волынск\w* обл",
    "Тернопільщина": r"Тернопольщин|Тернопольск\w* обл", "Львівщина": r"Львовщин|Львовск\w* обл",
    "Прикарпаття": r"Ивано-Франковск\w* обл|Прикарпать", "Закарпаття": r"Закарпать|Закарпатск\w* обл",
    "Буковина": r"Черновицк\w* обл", "Дніпропетровщина": r"Днепропетровщин|Днепропетровск\w* обл",
    "Одещина": r"Одесск\w* обл|Одесчин|Одещин", "Миколаївщина": r"Николаевщин|Николаевск\w* обл",
    "Харківщина": r"Харьковщин|Харьковск\w* обл", "Запоріжжя": r"Запорожск\w* обл",
}
for _r, _rx in RU_REGIONS.items():
    REGION_RES[_r] = re.compile(REGIONS[_r] + "|" + _rx, re.I)

# рядок про вже наслідки (вибух, приліт), а не про рух цілі
AFTER_RE = re.compile(r"наслідк|\bвпа(?:в|ла|ли)\b|\bупа(?:л|ла|ли)\b|последств|вибух|влучан|приліт|прильот|уламк|пожеж|постражд|загин|поранен|"
                      r"взрыв|прил[её]т|попадан|обломк|пожар|пострадав|погиб|ранен", re.I)

CAPTION_RE = re.compile(r"^\W*(?:фото|відео|фото/відео|джерело|джерела|ілюстрац|скріншот|фото й відео|фото та відео|читайте|деталі|подробиці|фото|видео|источник)\b", re.I)

# «Решетилівська громада», «Кобеляцька міська громада» -> місто
_HROMADA_RE = re.compile(r"\b([А-ЯІЇЄҐ][а-яіїєґʼ'’-]{2,}?)(?:ськ|цьк|зьк)(?:а|ій|ої|у)\s+(?:(?:міськ|селищн|сільськ|територіальн)\w*\s+)?громад")
_HSTEMS = None


def _hromada(line):
    global _HSTEMS
    if _HSTEMS is None:
        _HSTEMS = {}
        for c in set(rc.CITY_REGION) | set(rc.CITIES):
            if " " in c:
                continue
            key = re.sub(r"[аиіяоеь]+$", "", c.lower())
            _HSTEMS.setdefault(key, []).append(c)
    out = []
    for m in _HROMADA_RE.finditer(line):
        st = m.group(1).lower().replace("’", "ʼ").replace("'", "ʼ").rstrip("ь")
        if len(st) < 3:
            continue
        cands = [c for k, cs in _HSTEMS.items() for c in cs
                 if (k == st or (k.startswith(st) and len(k) - len(st) <= 2) or (st.startswith(k) and len(st) - len(k) <= 2)
                     or (k[:-1] == st[:-1] and k[-1] == "к" and st[-1] == "ц")) and len(k) >= 4]
        if len(cands) == 1:
            out.append(cands[0])
    return out


# підпис каналу внизу допису («🔄 Моніторинг Полтава | Підписатись», «Радар Вінниця | Тривога | Ракети»)
FOOTER_RE = re.compile(r"підпис|подпис|subscribe|\bтут\b\W*$|без цензури|t\.me/|👉|👇|⮕|\|.*\||@\w{4,}|^\W*(?:ппо|радар|моніторинг|тривога|повітряна тривога|інформатор)\b.{0,30}$|"
                       r"(?:радар|моніторинг|monitoring|онлайн|alerts|тривога)\W*$", re.I)

# прогнози й аналітика («можуть запускати», «під загрозою в ніч на 20 листопада») — не поточний рух цілі
FORECAST_RE = re.compile(r"прогноз|можуть\s+(?:запуск|атак|завда|застосув)|може\s+(?:бути|завда|атакув|запуст)|ймовірн\w*\s+(?:атак|удар|масован)|"
                         r"план(?:ує|ують)|готу(?:є|ють)|очіку(?:єть|ють|ван)|найближч\w*\s+(?:дн|доб|ноч|тиж)|"
                         r"\b\d{1,2}\s+(?:або|чи|-|–)\s+\d{1,2}\b|"
                         r"\b\d{1,2}\s+(?:січня|лютого|березня|квітня|травня|червня|липня|серпня|вересня|жовтня|листопада|грудня)|"
                         r"прогноз|планирует|готовит|ожида|могут\s+(?:запуст|атак)|\b\d{1,2}\s+(?:ноября|декабря|января)", re.I)
# підсумки («збито/подавлено 69 цілей», «противник атакував») — це звіт, а не попередження
REPORT_RE = re.compile(r"\bзбит[оіи]|\bзбили\b|подавлен|знищен|ліквідован|\bатакува(?:в|ла|ли)\b|запусти(?:в|ла|ли)\b|випусти(?:в|ла|ли)\b|"
                       r"\bсбит|уничтож|атаковал|запустил", re.I)

_ORIGIN_PRE = re.compile(r"(?:^|[\s(])(?:з|із|зі|с|со)\s+(?:[\w'-]+\s+)?$", re.I)
_PREFIX_PRE = re.compile(r"(?:^|\s)(?:нов\w*|велик\w*|мал\w*|стар\w*|верхн\w*|нижн\w*|кримськ\w*)\s+$", re.I)


def _roles(rx, line):
    """Як згадано місце: 'target' — ціль, 'origin' — звідки летить («з Криму»), None — частина іншої назви («Нова Одеса»)."""
    roles, found = set(), False
    for m in rx.finditer(line):
        found = True
        pre = line[max(0, m.start() - 40):m.start()]
        if _PREFIX_PRE.search(pre):
            continue
        roles.add("origin" if _ORIGIN_PRE.search(pre) else "target")
    return roles if found else None


# новини про спорт, культуру, нагороди тощо — навіть із назвою міста це не попередження
NEWS_RE = re.compile(r"змаган|нагород|чемпіонат|турнір|конкурс|фестивал|олімпіад|кубок|медал|концерт|виставк|переможц|спортсмен|"
                     r"орієнтувальн|учні|школяр|студент|вистав[аи]|прем.?єр|ярмар|свят[оа]|благодійн|урочист", re.I)

_SPLIT = re.compile(r"\n+|(?<=[.!;])\s+")


def detect(text, ch, city_res, msg_time):
    """Допис -> список загроз [{c, r, k, kn, ic, x}]; порожньо, якщо це не попередження."""
    if not text or len(text) > 3000:
        return []
    text = re.sub(r"[ʼ’`´]", "'", text)
    if rc.is_ad(text):                       # реклама («Увага, Полтава! Чорна п'ятниця…») — не загроза
        return []
    if rc.classify(text, city_res):          # це повідомлення про влучання — не попередження
        return []
    ch_reg = rc.CHANNEL_REGION.get(ch.lower())
    # 2) допис про наслідки (вибух, влучання, постраждалі) без жодного напрямку руху — не попередження
    if AFTER_RE.search(text) and not MOVE_RE.search(text):
        return []
    # підсумок ночі («ЗБИТО/ПОДАВЛЕНО 69 ворожих цілей») — увесь допис не попередження
    if re.search(r"(?:збито|подавлено|знешкоджено|сбито)\W+(?:\w+\W+){0,1}\d{2,}", text, re.I):
        return []
    # 3) ОВА й медіа («Суспільне» тощо) переважно звітують про наслідки — від них беремо лише рядки з напрямком
    strict = bool(ch_reg) or "suspilne" in ch.lower() or ch.lower() in STRICT_CHANNELS
    out, seen = [], set()
    kind_ctx = None                          # тип, згаданий у попередньому рядку («Шахеди:\nПолтава\nКременчук»)
    reg_ctx = None                           # область із рядка-заголовка («Черкащина:»)
    for line in _SPLIT.split(text):
        line = line.strip()
        if line and re.search(r"підпис|подпис|subscribe", line, re.I):
            break                            # далі — лише підпис каналу й реклама
        if line and FOOTER_RE.search(line) and not re.search(r"курс|напрям|летить|летять|прямує|повз|➡|→", line, re.I):
            continue
        if not line or CLEAR_RE.search(line) or CAPTION_RE.search(line):
            kind_ctx = None if line else kind_ctx
            continue
        _h = re.match(r"^\W*([^:\d]{3,25}):?\W*$", line)
        if _h and not any(rx.search(line) for _k, _n, _ic, rx in KIND_RES):
            _hr = [r for r, rx in REGION_RES.items() if rx.search(_h.group(1))]
            if len(_hr) == 1:
                reg_ctx = _hr[0]
                continue
        own = next(((k, n, ic) for k, n, ic, rx in KIND_RES if rx.search(line)), None)
        # тип із попереднього короткого рядка-заголовка («Шахеди:») переносимо лише на короткі рядки списку
        # тип зі «Шахеди:» вище — лише для рядків-списку («Полтава», «Кременчук → Глобине»), а не для речень-новин
        kind = own or (kind_ctx if (len(line) < 45 or MOVE_RE.search(line)) and not NEWS_RE.search(line) else None)
        if not own and len(line) >= 80:
            kind_ctx = None
        if not kind:
            continue
        cities = [c for c, rx in _ci(city_res).items() if rx.search(line)]
        cities += [c for c, rx in RU_CITY_RES.items() if c not in cities and rx.search(line)]
        cities += [c for c in _hromada(line) if c not in cities]
        # однойменні зі звичайними словами («Щастя», «Долина», «Південне») — лише з каналів своєї області
        regs = [r for r, rx in REGION_RES.items() if rx.search(line)]
        # «Полтавщина: БпЛА на Семенівку» або заголовок «Черкащина:» над списком — область рядка
        _pre = re.match(r"^\W*([^:]{3,30}):", line)
        _pr = [r for r, rx in REGION_RES.items() if rx.search(_pre.group(1))] if _pre else []
        _pr = _pr or ([reg_ctx] if reg_ctx else [])
        cities = [c for c in cities if c not in rc.AMBIGUOUS or rc.CITY_REGION.get(c) in ([ch_reg] if ch_reg else []) + _pr]
        if _pr:
            cities = [c for c in cities if c in rc.CITIES or rc.CITY_REGION.get(c) in _pr]
        if ch_reg:                           # канал ОВА — лише своя область
            cities = [c for c in cities if rc.CITY_REGION.get(c) == ch_reg]
            regs = [r for r in regs if r == ch_reg]
        short = len(line) < 60               # моніторингові «Полтава — шахед»
        if not (cities or regs):
            kind_ctx = kind if len(line) < 120 else None
            continue
        if len(line) > 400:                  # довгий абзац — це новина чи звіт, а не попередження
            continue
        if NEWS_RE.search(line) and not MOVE_RE.search(line):
            continue
        if strict and not (MOVE_RE.search(line) or re.search(r"атак|загроз|укритт", line, re.I)):   # ОВА — лише з напрямком руху чи закликом в укриття
            continue
        if not (MOVE_RE.search(line) or short or (kind_ctx and not own)):
            continue
        if AFTER_RE.search(line) and not MOVE_RE.search(line):
            continue
        if FORECAST_RE.search(line) or (REPORT_RE.search(line) and not re.search(r"курс|напрям|летить|летять|прямує|→|➡", line, re.I)):
            continue
        # «Нова Одеса» — не Одеса; «з Криму», «з Харківщини» — звідки летить, а не куди
        _cr = {c: _roles(_ci(city_res).get(c) or RU_CITY_RES.get(c) or re.compile(re.escape(c)), line) for c in cities}
        _cr = {c: ({"target"} if r is None else r) for c, r in _cr.items()}     # місто з «… громада»
        _rr = {r: (_roles(REGION_RES[r], line) or set()) for r in regs}
        if re.search(r"кримськ\w*\s+м[іо]ст", line, re.I):
            _rr.pop("Крим", None)
            regs = [r for r in regs if r != "Крим"]
        tc = [c for c in cities if "target" in _cr[c]]
        tr = [r for r in regs if "target" in _rr[r]]
        if tc or tr:
            cities, regs = tc, tr
        else:
            if kind[0] != "bal":            # лише «звідки», без цілі — не попередження (крім балістики «з Криму»)
                continue
            cities = [c for c in cities if _cr[c]]
            regs = [r for r in regs if _rr[r]]
        for c in cities:
            key = ("c", c)
            if key not in seen:
                seen.add(key)
                out.append({"c": c, "r": rc.CITY_REGION.get(c, ""), "k": kind[0], "kn": kind[1], "ic": kind[2], "x": line[:220]})
        if not cities:
            for r in regs:
                key = ("r", r)
                if key not in seen:
                    seen.add(key)
                    out.append({"c": "", "r": r, "k": kind[0], "kn": kind[1], "ic": kind[2], "x": line[:220]})
    return out
