"""Извлечение признаков: отрицания, предупреждения, казахский, точность цитат."""
import pytest

from adal.extract.llm import align_quote
from adal.extract.rules import detect_price_kind, extract_entities, extract_flags


def flags(text):
    return {f.flag for f in extract_flags(text)}


@pytest.mark.parametrize("text,expected", [
    ("ЖК Демо, корпус 1: бронь за 500 000 тенге", {"early_booking"}),
    ("Мы не принимаем бронь, только ДДУ", set()),
    ("Бесплатная бронь на 3 дня", set()),
    ("Успейте забронировать квартиру!", set()),  # без платежа правило молчит, это задача LLM
    ("Задаток 100 000 тг закрепит квартиру", {"early_booking"}),
    ("Прокуратура предупреждает: не покупайте по предварительным договорам!", set()),
    ("Продажа по предварительному договору купли-продажи", {"preliminary_contract"}),
    ("Рассрочка от банка, ипотека Отбасы", set()),
    ("Рассрочка без банка от застройщика", {"direct_installment"}),
    ("Договор долевого участия, гарантия ЕО", set()),
    ("Вступайте в ЖСК, паевые взносы от 5 млн", {"share_scheme"}),
    ("Инвестиционный договор с ТОО", {"share_scheme"}),
    # казахский
    ("Алдын ала сату-сатып алу шарты бойынша рәсімдейміз", {"preliminary_contract"}),
    ("бронь жасау 300 000 теңге", {"early_booking"}),
    ("Бронь қабылдамаймыз", set()),
    ("кепілақы 200 000 теңге", {"early_booking"}),
    ("Бөліп төлеу банксіз", {"direct_installment"}),
    ("Пай жарнасы 3 млн", {"share_scheme"}),
])
def test_flags(text, expected):
    assert flags(text) == expected


def test_quotes_are_exact_substrings():
    text = "ЖК «Демо», 2-блок!\nБронь — 300 000 ₸. Алдын ала шарт бойынша сатамыз; ЖСК."
    for f in extract_flags(text):
        assert f.quote in text
        assert text[f.start:f.end] == f.quote


def test_quotes_are_narrow_per_flag():
    text = ("«Демо Шамшырақ» ТК, пәтерлер сатылады! Алдын ала сату-сатып алу шарты бойынша "
            "рәсімдейміз, бронь жасау 300 000 теңге.")
    q = {f.flag: f.quote for f in extract_flags(text)}
    assert q["preliminary_contract"] == "Алдын ала сату-сатып алу шарты бойынша рәсімдейміз"
    assert q["early_booking"] == "бронь жасау 300 000 теңге"
    q = {f.flag: f.quote for f in extract_flags("Вторая башня, внесите бронь 100 000 тг, квартиры разбирают!")}
    assert q["early_booking"] == "внесите бронь 100 000 тг"
    # короткая часть без суммы: цитата расширяется до клаузы, чтобы подтверждать платёж
    assert [f.quote for f in extract_flags("Бронь, всего 100 000 тг")] == ["Бронь, всего 100 000 тг"]
    # запятая внутри числа не режет цитату
    assert [f.quote for f in extract_flags("Задаток 14,9 тыс тг")] == ["Задаток 14,9 тыс тг"]


def test_naive_baseline_ignores_negation():
    assert {f.flag for f in extract_flags("Мы не принимаем бронь", naive=True)} == {"early_booking"}


@pytest.mark.parametrize("text,price,area,expected", [
    ("Первоначальный взнос 3 млн тенге", 3_000_000, 60, "deposit"),
    ("бронь за 500 000 тенге", 500_000, None, "unknown"),
    ("цена 15 000 000 тенге", 15_000_000, 50, "full"),
    ("ежемесячный платёж 150 000 тг", 150_000, 60, "monthly"),
    ("2-комнатная, 60 м²", 24_000_000, 60, "full"),  # сумма только в карточке, цена за м² правдоподобна
    ("Бағасы 25 000 000 теңге", 25_000_000, 62, "full"),
    ("без цены", None, 60, "unknown"),
])
def test_price_kind(text, price, area, expected):
    assert detect_price_kind(text, price, area)[0] == expected


def test_entities():
    e = extract_entities("ЖК Демо, корпус 1: бронь")
    assert e.block == "1" and "Демо" in e.names_raw
    assert extract_entities("Вторая башня, внесите бронь").block == "2"
    assert extract_entities("Екінші блок, кепілақы").block == "2"
    e = extract_entities("ЖК «Новый Берег», 17 мкр, дом 45")
    assert (e.mkr, e.house) == ("17", "45") and e.has_full_address
    e = extract_entities("Застройщик ТОО «Новый Горизонт», ключи сразу")
    assert e.developer == "Новый Горизонт"


def test_align_quote():
    text = "Квартиры от застройщика, платная бронь 200 000 тг"
    assert align_quote(text, "платная бронь 200 000 тг") is not None
    a, b = align_quote(text, "платная  бронь 200000 тг")  # LLM немного исказил
    assert text[a:b] in text
    assert align_quote(text, "совсем другой текст") is None
