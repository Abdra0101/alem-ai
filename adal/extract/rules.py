"""Правила извлечения признаков из текста (RU + KK).

Каждое срабатывание возвращает точную цитату: позиции ищутся в строке
lower_same_len(text), длина которой совпадает с исходной, поэтому
text[start:end] всегда точная подстрока исходного объявления.

Правила разметки (раздел 4.1 ТЗ), которые реализованы здесь:
* признак ставится, только если продавец сам предлагает схему;
* отрицания («мы не принимаем бронь», «бронь қабылдамаймыз») флага не дают;
* предупреждения и информационные сообщения о запрещённых схемах флага не дают;
* бесплатная бронь/запись на просмотр флага early_booking не даёт;
* рассрочка/ипотека через банк не даёт direct_installment;
* договор долевого участия (ДДУ) законен и не является share_scheme.

naive=True отключает все эти проверки: это базовый вариант «на ключевых
словах» для сравнения (раздел 9 ТЗ).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from ..normalize import lower_same_len, norm_text

# --- Словари --------------------------------------------------------------

PATTERNS: dict[str, list[str]] = {
    "preliminary_contract": [
        r"предварительн\w*\s+(?:договор|дкп)\w*",
        r"договор\w*\s+предварительн\w*",
        r"\bпдкп\b",
        r"алдын[\s-]+ала\s+(?:сату[\s-]*сатып\s+алу\s+)?(?:шарт|келісімшарт)\w*",
    ],
    "early_booking": [
        r"задат\w*",
        r"предоплат\w*",
        r"кепілақы\w*",
        r"кепіл\s*пұл\w*",
        r"алдын[\s-]+ала\s+төле\w*",
        r"\bброн\w*",
        r"\bзабронир\w*",
        r"\bбронд\w*",
        r"закреп\w*\s+(?:за\s+вами\s+)?(?:эту\s+)?квартир\w*",
        r"пәтерді\s+бекіт\w*",
    ],
    "direct_installment": [
        r"рассрочк\w*",
        r"бөліп\s+төле\w*",
        r"оплат\w*\s+(?:напрямую\s+)?застройщик\w*",
        r"оплата\s+частями",
    ],
    "share_scheme": [
        r"паев\w*\s+взнос\w*",
        r"\bжск\b",
        r"жилищно[\s-]строительн\w*\s+кооператив\w*",
        r"инвестиционн\w*\s+договор\w*",
        r"договор\w*\s+инвестир\w*",
        r"долев\w*\s+участи\w*\s+через\s+тоо",
        r"пай\s+жарна\w*",
        r"пайлық\s+жарна\w*",
        r"инвестициялық\s+шарт\w*",
        r"тұрғын\s+үй[\s-]+құрылыс\s+кооператив\w*",
    ],
}
# для early_booking эти слова сами по себе означают платёж
BOOKING_ALWAYS_PAID = re.compile(r"задат|предоплат|кепілақы|кепіл\s*пұл|алдын[\s-]+ала\s+төле")
PAYMENT_CONTEXT = re.compile(
    r"\d|\bтг\b|тенге|теңге|₸|оплат|внес|внос|плат|төле|ақша|сумм|взнос|деньг"
)
FREE_CONTEXT = re.compile(r"бесплатн|тегін|без\s+(?:пред)?оплат")
BANK_CONTEXT = re.compile(r"банк|ипотек|отбасы|кредит|несие")
NO_BANK = re.compile(r"без\s+(?:участия\s+)?банк|банксіз|без\s+банков")
WARNING = re.compile(
    r"прокуратур|предупрежда|осторожн|мошенн|запрещ|остерега|незаконн|"
    r"будьте\s+бдительн|ескерт|абай\s+бол|алаяқ|тыйым|заңсыз"
)
NEG_BEFORE = re.compile(r"(?:^|[\s,(])(?:не|нет|ни|никаких|никакой|никакие|без)\s+(?:[\w-]+\s+){0,2}$")
NEG_AFTER_RU = re.compile(r"^\s*[-–—:]?\s*(?:не|нет)\b")
KK_NEG_WORD = re.compile(
    r"^\w*(?:ма|ме|ба|бе|па|пе)(?:ймыз|йміз|йды|йді|йсыз|йсіз|ңыз|ңіз|у|уға|уге)$|^(?:жоқ|емес)$"
)

CLAUSE_DELIM = re.compile(r"[.!?;:\n]")
SENTENCE_DELIM = re.compile(r"[.!?\n]")
SUBCLAUSE_DELIM = re.compile(r"[.!?;:\n]|,\s")  # «14,9 млн» не режется: после запятой нет пробела
_STRIP = " \t\r\n,.;:!?-–—«»\"'()"


@dataclass
class TextFlag:
    flag: str
    quote: str
    start: int
    end: int
    source: str = "rules"
    confidence: float = 0.9


@dataclass
class Entities:
    names_raw: list[str] = field(default_factory=list)
    block: Optional[str] = None
    mkr: Optional[str] = None
    house: Optional[str] = None
    street: Optional[str] = None
    developer: Optional[str] = None
    developer_quote: Optional[str] = None

    @property
    def has_full_address(self) -> bool:
        return bool((self.mkr or self.street) and self.house)

    def as_query(self) -> dict:
        return {k: v for k, v in {
            "names": self.names_raw or None, "block": self.block, "mkr": self.mkr,
            "street": self.street, "house": self.house,
        }.items() if v}


# --- Вспомогательные ------------------------------------------------------


def _bounds(text: str, start: int, end: int, delim: re.Pattern) -> tuple[int, int]:
    left = 0
    for m in delim.finditer(text, 0, start):
        left = m.end()
    m = delim.search(text, end)
    right = m.start() if m else len(text)
    return left, right


def _trim(text: str, a: int, b: int) -> tuple[int, int]:
    while a < b and text[a] in _STRIP:
        a += 1
    while b > a and text[b - 1] in _STRIP:
        b -= 1
    return a, b


def _quote_span(text: str, start: int, end: int, flag: Optional[str] = None,
                max_len: int = 200) -> tuple[int, int]:
    """Границы цитаты: часть предложения до запятой, в которой стоит совпадение.

    Узкая цитата даёт каждому признаку своё доказательство («бронь жасау
    300 000 теңге», а не всё предложение). Если часть слишком короткая или
    для брони в ней нет суммы/слов об оплате, берётся вся клауза, чтобы
    цитата сама по себе подтверждала признак.
    """
    a, b = _bounds(text, start, end, CLAUSE_DELIM)
    sa, sb = _bounds(text, start, end, SUBCLAUSE_DELIM)
    sub_low = lower_same_len(text[sa:sb])
    use_sub = len(sub_low.strip(_STRIP)) >= 12
    if use_sub and flag == "early_booking":
        use_sub = bool(BOOKING_ALWAYS_PAID.search(sub_low) or PAYMENT_CONTEXT.search(sub_low))
    if use_sub:
        a, b = max(a, sa), min(b, sb)
    if b - a > max_len:  # слишком длинная клауза: окно вокруг совпадения по словам
        a = max(a, start - 60)
        b = min(b, end + 60)
        while a > 0 and not text[a - 1].isspace() and a < start:
            a += 1
        while b < len(text) and not text[b].isspace() and b > end:
            b -= 1
    return _trim(text, a, b)


def _negated(low: str, clause_a: int, start: int, end: int, clause_b: int) -> bool:
    before = low[clause_a:start]
    if NEG_BEFORE.search(before):
        return True
    after = low[end:clause_b]
    if NEG_AFTER_RU.search(after):
        return True
    for w in re.findall(r"[\w-]+", after)[:3]:
        if KK_NEG_WORD.match(w):
            return True
    return False


# --- Признаки -------------------------------------------------------------


def extract_flags(text: str, naive: bool = False) -> list[TextFlag]:
    low = lower_same_len(text)
    assert len(low) == len(text)
    found: dict[str, TextFlag] = {}
    for flag, pats in PATTERNS.items():
        for pat in pats:
            for m in re.finditer(pat, low):
                s, e = m.start(), m.end()
                ca, cb = _bounds(low, s, e, CLAUSE_DELIM)
                clause = low[ca:cb]
                if not naive:
                    sa, sb = _bounds(low, s, e, SENTENCE_DELIM)
                    if WARNING.search(low[sa:sb]):
                        continue
                    if _negated(low, ca, s, e, cb):
                        continue
                    if flag == "early_booking" and not BOOKING_ALWAYS_PAID.match(m.group(0)):
                        if FREE_CONTEXT.search(clause) or not PAYMENT_CONTEXT.search(clause):
                            continue
                    if flag == "direct_installment":
                        if BANK_CONTEXT.search(clause) and not NO_BANK.search(clause):
                            continue
                qa, qb = _quote_span(text, s, e, flag)
                if flag not in found:
                    found[flag] = TextFlag(flag, text[qa:qb], qa, qb,
                                           source="baseline" if naive else "rules")
    return list(found.values())


# --- Тип цены -------------------------------------------------------------

_NUM = re.compile(
    r"(\d{1,3}(?:[   .,]\d{3})+|\d+(?:[.,]\d+)?)\s*(млрд|млн|миллион\w*|тыс\w*|мың|k)?",
    re.IGNORECASE,
)
_MULT = {"млрд": 1e9, "млн": 1e6, "миллион": 1e6, "тыс": 1e3, "мың": 1e3, "k": 1e3}
KIND_CUES = [
    ("deposit", re.compile(r"перв\w*\s+взнос|первоначальн|взнос\s+от|бастапқы\s+жарна|алғашқы\s+жарна|алғашқы\s+төлем")),
    ("monthly", re.compile(r"в\s+месяц|ежемесячн|/\s*мес|айына|ай\s+сайын|в\s+мес\b")),
    ("booking", re.compile(r"брон|задат|кепіл")),
    ("full", re.compile(r"цен[аеуы]|стоимост|за\s+квартир|бағасы|құны|продаж|прода[ёею]т|сатылады|итого")),
]
PER_M2 = re.compile(r"^\s*(?:тг|тенге|теңге|₸)?\s*(?:/|за|за\s+1)?\s*(?:м2|м²|кв\.?\s*м|метр|шаршы)")


def _parse_amount(m: re.Match) -> Optional[float]:
    raw = re.sub(r"[   ]", "", m.group(1))
    mult = 1.0
    if m.group(2):
        key = m.group(2).lower()
        mult = next((v for k, v in _MULT.items() if key.startswith(k)), 1.0)
    if mult > 1:
        raw = raw.replace(",", ".")
        if raw.count(".") > 1:
            raw = raw.replace(".", "")
    else:
        raw = raw.replace(",", "").replace(".", "") if re.search(r"[.,]\d{3}\b", raw) else raw.replace(",", ".")
    try:
        return float(raw) * mult
    except ValueError:
        return None


def detect_price_kind(text: str, price_kzt: Optional[float], area_m2: Optional[float]) -> tuple[str, Optional[str]]:
    """Возвращает (price_kind, цитата с упоминанием суммы или None)."""
    if not price_kzt or price_kzt <= 0:
        return "unknown", None
    low = lower_same_len(text)
    kinds: set[str] = set()
    quote = None
    for m in _NUM.finditer(low):
        val = _parse_amount(m)
        if not val or abs(val - price_kzt) > 0.01 * price_kzt:
            continue
        if PER_M2.match(low[m.end():m.end() + 15]):
            kinds.add("per_m2")
            continue
        before = low[max(0, m.start() - 45):m.start()]
        after = low[m.end():m.end() + 25]
        ctx = before + " " + after
        local = [k for k, rx in KIND_CUES if rx.search(ctx)]
        # ближайший к сумме признак важнее
        kinds.add(local[0] if local else "full")
        qa, qb = _quote_span(text, m.start(), m.end())
        quote = quote or text[qa:qb]
    kinds.discard("per_m2")
    if len(kinds) == 1:
        k = kinds.pop()
        return ("unknown" if k == "booking" else k), quote
    if len(kinds) > 1:
        return "unknown", quote
    # сумма в тексте не упомянута: судим по правдоподобию цены за м²
    if any(rx.search(low) for k, rx in KIND_CUES if k in ("deposit", "monthly")):
        return "unknown", None
    if area_m2 and area_m2 > 0 and 80_000 <= price_kzt / area_m2 <= 3_000_000:
        return "full", None
    return "unknown", None


# --- Сущности -------------------------------------------------------------

_UP = "A-ZА-ЯӘҒҚҢӨҰҮҺІЁ"
_W = r"[\wәғқңөұүһі\-]"
NAME_PATTERNS = [
    re.compile(r"\b(?i:жк|тк)\s*[«\"“]([^»\"”\n]{2,40})[»\"”]"),
    re.compile(r"[«\"“]([^»\"”\n]{2,40})[»\"”]\s*(?i:жк|тк|тұрғын)"),
    re.compile(rf"\b(?i:жк|тк)\s+([{_UP}0-9]{_W}*(?:\s+[{_UP}0-9]{_W}*){{0,2}})"),
    re.compile(rf"\b([{_UP}][\w\-]*(?:\s+[{_UP}][\w\-]*){{0,2}})\s+(?i:тк|жк)\b"),
]
NAME_STOP_FIRST = {
    "продается", "продаю", "продам", "продаем", "продажа", "сатылады", "сатамыз",
    "квартира", "квартиры", "новыи", "новый", "в", "на", "срочно", "жана", "пәтер", "патер",
}
BLOCK_RX = [
    re.compile(r"(?:корпус|корп|блок|очеред\w*|кезек|башн\w*|литер)\s*№?\s*(\d+[а-я]?)\b"),
    re.compile(r"\b(\d+[а-я]?)\s*-?\s*(?:й|ый|ой|ая|я|ши|шы|инши|ынши)?\s*(?:корпус|блок|очеред\w*|кезек|башн\w*)"),
]
ORDINALS = {
    "перв": "1", "втор": "2", "трет": "3", "четверт": "4", "пят": "5",
    "шест": "6", "седьм": "7", "восьм": "8", "девят": "9", "десят": "10",
    "бирин": "1", "екин": "2", "ушин": "3", "тортин": "4", "бесин": "5",
    "алтын": "6", "жетин": "7", "сегизин": "8", "тогызын": "9", "онын": "10",
}
ORD_RX = re.compile(r"\b(" + "|".join(ORDINALS) + r")\w*\s+(?:корпус|блок|очеред\w*|кезек|башн\w*)")
MKR_RX = [
    re.compile(r"\b(\d+[а-я]?)\s*-?\s*(?:й|ыи|ои|ши|шы)?\s*(?:мкр|микрорайон\w*|шагын\s+аудан\w*)"),
    re.compile(r"(?:мкр|микрорайон\w*|шагын\s+аудан\w*)\s*№?\s*(\d+[а-я]?)\b"),
]
HOUSE_RX = re.compile(r"(?:\bдом|\bд|здание|\bзд|\bуи|\bуч|участок|учаскеси|гимарат)\s*№?\s*(\d+[а-я]?(?:/\d+)?)\b")
STREET_RX = re.compile(r"(?:\bул|улица|кошеси|\bпр|проспект|дангылы)\s+([а-я]+(?:\s+[а-я]+)?)")
DEV_RX = [
    re.compile(r"(?i:застройщик\w*|құрылыс\s+салушы\w*|девелопер\w*)\s*[:\-–—]?\s*(?:(?i:тоо|жшс|ао)\s*)?[«\"“]([^»\"”\n]{2,40})[»\"”]"),
    re.compile(rf"(?i:застройщик\w*|құрылыс\s+салушы\w*)\s*[:\-–—]?\s*(?:(?i:тоо|жшс|ао)\s+)?([{_UP}][\w\-]*(?:\s+[{_UP}][\w\-]*){{0,2}})"),
]


def _norm_num(s: str) -> str:
    return s.strip().lower()


def extract_entities(text: str, address_raw: Optional[str] = None) -> Entities:
    ent = Entities()
    full = text + ("\n" + address_raw if address_raw else "")
    for rx in NAME_PATTERNS:
        for m in rx.finditer(full):
            name = m.group(1).strip()
            first = norm_text(name).split(" ")[0] if name else ""
            if first in NAME_STOP_FIRST:
                continue
            if name and name not in ent.names_raw:
                ent.names_raw.append(name)
    nt = norm_text(full)
    for rx in BLOCK_RX:
        m = rx.search(nt)
        if m:
            ent.block = _norm_num(m.group(1))
            break
    if not ent.block:
        m = ORD_RX.search(nt)
        if m:
            ent.block = ORDINALS[m.group(1)]
    for rx in MKR_RX:
        m = rx.search(nt)
        if m:
            ent.mkr = _norm_num(m.group(1))
            break
    m = HOUSE_RX.search(nt)
    if m:
        ent.house = _norm_num(m.group(1))
    m = STREET_RX.search(nt)
    if m:
        ent.street = m.group(1).strip()
    for rx in DEV_RX:
        m = rx.search(text)
        if m:
            ent.developer = m.group(1).strip()
            ent.developer_quote = m.group(0).strip()
            break
    return ent


def parse_address(address: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """(mkr, street, house) из адресной строки реестра."""
    nt = norm_text(address or "")
    mkr = street = house = None
    for rx in MKR_RX:
        m = rx.search(nt)
        if m:
            mkr = _norm_num(m.group(1))
            break
    m = HOUSE_RX.search(nt)
    if m:
        house = _norm_num(m.group(1))
    m = STREET_RX.search(nt)
    if m:
        street = m.group(1).strip()
    return mkr, street, house
