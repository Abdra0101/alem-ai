"""Нормализация текста: регистр, казахские буквы, латиница/транслит.

Две функции с разными гарантиями:
* lower_same_len  сохраняет длину строки, поэтому позиции совпадений в
  нормализованном тексте совпадают с позициями в исходном (нужно для
  точных цитат evidence.quote);
* norm_name  агрессивная нормализация для сопоставления названий
  (Batys Park, Батыс парк, «Батыс Парк» ЖК → "батыс парк").
"""
from __future__ import annotations

import re

KK_TO_RU = str.maketrans({
    "ә": "а", "ғ": "г", "қ": "к", "ң": "н", "ө": "о",
    "ұ": "у", "ү": "у", "һ": "х", "і": "и", "ё": "е",
})

_LAT_MULTI = [
    ("shch", "щ"), ("zh", "ж"), ("sh", "ш"), ("ch", "ч"), ("kh", "х"),
    ("ts", "ц"), ("yu", "ю"), ("ya", "я"), ("yo", "е"),
]
_LAT_SINGLE = str.maketrans({
    "a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г",
    "h": "х", "i": "и", "j": "ж", "k": "к", "l": "л", "m": "м", "n": "н",
    "o": "о", "p": "п", "q": "к", "r": "р", "s": "с", "t": "т", "u": "у",
    "v": "в", "w": "у", "x": "кс", "y": "ы", "z": "з",
})
_LAT_WORD = re.compile(r"[a-z]+")

NAME_STOPWORDS = {
    "жк", "жилои", "жилой", "комплекс", "тк", "тургын", "уи", "кешени",
    "zhk", "residential", "complex", "мкр",
}


def lower_same_len(text: str) -> str:
    """Нижний регистр без изменения длины строки (ё → е)."""
    out = []
    for ch in text:
        low = ch.lower()
        out.append(low if len(low) == 1 else ch)
    return "".join(out).replace("ё", "е")


def translit_latin(text: str) -> str:
    def conv(m: re.Match) -> str:
        w = m.group(0)
        for a, b in _LAT_MULTI:
            w = w.replace(a, b)
        return w.translate(_LAT_SINGLE)

    return _LAT_WORD.sub(conv, text)


def norm_text(text: str) -> str:
    """Нормализация всего текста для поиска сущностей (длина может меняться)."""
    t = text.lower().translate(KK_TO_RU)
    t = translit_latin(t)
    t = re.sub(r"[«»\"'`’“”„()\[\]]", " ", t)
    t = re.sub(r"[^\w№\-\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def norm_name(name: str) -> str:
    t = norm_text(name).replace("-", " ")
    words = [w for w in t.split() if w not in NAME_STOPWORDS]
    return " ".join(words)


def norm_org(name: str) -> str:
    """Нормализация названия организации: без ТОО/ЖШС/АО и кавычек."""
    t = norm_text(name)
    t = re.sub(r"\b(тоо|жшс|ао|ак|ип|too|llp|ltd)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def contains_phrase(haystack_norm: str, needle_norm: str) -> bool:
    if not needle_norm:
        return False
    return f" {needle_norm} " in f" {haystack_norm.replace('-', ' ')} "
