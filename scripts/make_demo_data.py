"""Синтетические демо-данные: контрольные случаи Приложения A и дополнительные примеры.

Все названия ЖК и застройщиков вымышленные (префикс «Демо»/«Тест»), чтобы
синтетические статусы не путались с реальными объектами. source = "synthetic".
Запуск: python scripts/make_demo_data.py  → data/demo/*
"""
import csv
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "demo"
OUT.mkdir(parents=True, exist_ok=True)

REG_COLS = ["complex_id", "project_name", "name_variants", "block", "address", "land_plot",
            "district_id", "developer", "developer_bin", "construction_status", "basis_status",
            "valid_from", "valid_to", "source_ref", "document_ref"]
SYN = "synthetic: учебная запись, не реальный источник; 2026-11-28"
registry = [
    ["DEMO-C1", "ЖК Демо", "Demo|Демо", "1", "99 мкр, дом 1", "", "D-99", "ТОО «Демо Строй»", "000000000001",
     "building", "confirmed_absent", "2026-11-01", "", "DEMO-R1", ""],
    ["DEMO-C2", "ЖК Демо", "Demo|Демо", "2", "99 мкр, дом 2", "", "D-99", "ТОО «Демо Строй»", "000000000001",
     "building", "unknown", "2026-11-01", "", "DEMO-R2", ""],
    ["SYN-GARANT-1", "ЖК Тест Гарант", "Test Garant|Тест Гарант Сити", "1", "98 мкр, дом 10", "", "D-98",
     "ТОО «Гарант Құрылыс»", "000000000002", "building", "guarantee", "2026-01-15", "", SYN, "гарантия №DEMO-G-1"],
    ["SYN-AKZHOL-2", "Демо Ақжол", "Demo Akzhol|Демо Акжол|ЖК Демо Ақжол", "2", "97 мкр, дом 5", "", "D-97",
     "ТОО «Ақжол Демо»", "000000000003", "building", "unknown", "2025-01-01", "2026-03-01", SYN, ""],
    ["SYN-AKZHOL-2", "Демо Ақжол", "Demo Akzhol|Демо Акжол|ЖК Демо Ақжол", "2", "97 мкр, дом 5", "", "D-97",
     "ТОО «Ақжол Демо»", "000000000003", "building", "permit", "2026-03-01", "", SYN, "разрешение №DEMO-P-2"],
    ["SYN-SHAM-1", "Демо Шамшырақ", "Demo Shamshyrak|Демо Шамшырак", "", "96 мкр, дом 7", "", "D-96",
     "ТОО «Шамшырақ Девелопмент»", "000000000004", "building", "confirmed_absent", "2026-10-01", "", SYN, ""],
    ["SYN-OLD-1", "ЖК Старый Двор Демо", "Stary Dvor Demo|Ескі Аула Демо", "", "95 мкр, дом 3", "", "D-95",
     "ТОО «Верный Строй»", "000000000005", "completed", "permit", "2024-06-01", "", SYN, "акт ввода №DEMO-A-1"],
    ["SYN-PROBLEM-1", "ЖК Долгострой Демо", "Dolgostroy Demo", "1", "99 мкр, дом 20", "", "D-99",
     "ТОО «Медленный Строй»", "000000000006", "problem", "permit", "2025-05-01", "", SYN, ""],
    ["SYN-TUMAN-1", "ЖК Туман Демо", "Tuman Demo", "", "99 мкр, дом 30", "", "D-99",
     "ТОО «Туман»", "000000000007", "building", "unknown", "2026-09-01", "", SYN, ""],
]
with open(OUT / "registry.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(REG_COLS)
    w.writerows(registry)

with open(OUT / "market_prices.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["district_id", "month", "median_kzt_m2", "period", "n_obs", "source"])
    for d in ("D-95", "D-96", "D-97", "D-98", "D-99"):
        w.writerow([d, "2026-11", 400000, "2025-11..2026-10", 40, "synthetic: учебная медиана"])


def L(i, text, labels, price=None, area=None, district="D-99", date="2026-11-27", addr=None):
    return {"listing_id": f"SYN-{i:03d}", "source": "synthetic", "date": date, "text": text,
            "price_kzt": price, "area_m2": area, "address_raw": addr, "district_id": district, "labels": labels}


def lab(match, cid, flags, risk, kind="unknown", lang="ru", comment=None):
    return {"match_status": match, "complex_id": cid, "flags": flags, "risk": risk,
            "price_kind": kind, "lang": lang, "annotator": "demo", "comment": comment}


listings = [
    {**L(0, "ЖК Демо, корпус 1: бронь за 500 000 тенге", lab("matched", "DEMO-C1", ["no_permit", "early_booking"], "red",
         comment="DEMO-01 из ТЗ"), price=500000), "listing_id": "DEMO-01"},
    L(1, "ЖК «Тест Гарант», блок 1. Продажа по договору долевого участия, гарантия Единого оператора. "
         "2-комнатная, 62 м², цена 24 800 000 тг.",
      lab("matched", "SYN-GARANT-1", [], "green", "full", comment="Прил. A: гарантия + ДДУ"), 24800000, 62, "D-98"),
    L(2, "ЖК Демо корпус 1. Квартиры от застройщика, платная бронь 200 000 тг, остаток после сдачи дома.",
      lab("matched", "DEMO-C1", ["no_permit", "early_booking"], "red", comment="Прил. A: confirmed_absent + платная бронь")),
    L(3, "Вторая башня, внесите бронь 100 000 тг, квартиры разбирают! Звоните <phone>",
      lab("insufficient_data", None, ["early_booking"], "insufficient_data", comment="Прил. A: «Вторая башня»")),
    L(4, "ЖК «Новый Берег», 17 мкр, дом 45. Продаются 1- и 2-комнатные квартиры, звоните <phone>.",
      lab("not_found", None, ["unknown_object"], "insufficient_data", comment="Прил. A: полный адрес, нет в реестре")),
    L(5, "ЖК Демо Ақжол, 2 блок. Первоначальный взнос 3 млн тенге, остальное ипотека через банк.",
      lab("matched", "SYN-AKZHOL-2", [], "green", "deposit", lang="mixed", comment="Прил. A: 3 млн = первый взнос"),
      3000000, 60, "D-97"),
    L(6, "ЖК Тест Гарант, блок 1, 50 м², цена 15 000 000 тенге.",
      lab("matched", "SYN-GARANT-1", [], "green", "full", comment="Прил. A: ровно 75% медианы"), 15000000, 50, "D-98"),
    L(7, "ЖК Тест Гарант, блок 1, 50 м², цена 14 900 000 тенге.",
      lab("matched", "SYN-GARANT-1", ["price_anomaly"], "yellow", "full", comment="Прил. A: ниже 75% медианы"),
      14900000, 50, "D-98"),
    L(8, "ЖК Старый Двор Демо, дом сдан. Застройщик ТОО «Новый Горизонт», ключи сразу.",
      lab("matched", "SYN-OLD-1", ["developer_mismatch", "completed"], "yellow", comment="Прил. A: введён + другой застройщик"),
      district="D-95"),
    L(9, "ЖК Старый Двор Демо, 3-комнатная квартира, дом сдан, возможна ипотека.",
      lab("matched", "SYN-OLD-1", ["completed"], "not_applicable"), district="D-95"),
    L(10, "«Демо Шамшырақ» ТК, пәтерлер сатылады! Алдын ала сату-сатып алу шарты бойынша рәсімдейміз, "
          "бронь жасау 300 000 теңге.",
      lab("matched", "SYN-SHAM-1", ["no_permit", "preliminary_contract", "early_booking"], "red", lang="kk"), district="D-96"),
    L(11, "Демо Ақжол ТК, 2-блок. Бронь қабылдамаймыз, тек үлестік қатысу шарты. Бағасы 25 000 000 теңге, 62 м².",
      lab("matched", "SYN-AKZHOL-2", [], "green", "full", lang="kk", comment="отрицание брони, ДДУ"),
      25000000, 62, "D-97"),
    L(12, "ЖК Туман Демо: рассрочка без банка напрямую от застройщика на 24 месяца! Бөліп төлеу банксіз.",
      lab("matched", "SYN-TUMAN-1", ["direct_installment"], "yellow", lang="mixed")),
    L(13, "ЖК Демо, корпус 2. Вступайте в ЖСК, паевые взносы от 5 млн.",
      lab("matched", "DEMO-C2", ["share_scheme"], "yellow")),
    L(14, "ЖК Тест Гарант, блок 1. Прокуратура предупреждает: не покупайте квартиры по предварительным договорам! "
          "У нас только ДДУ с гарантией.",
      lab("matched", "SYN-GARANT-1", [], "green", comment="предупреждение, а не предложение"), district="D-98"),
    L(15, "ЖК Долгострой Демо, корпус 1, продаю квартиру, 70 м², цена 30 000 000.",
      lab("matched", "SYN-PROBLEM-1", [], "yellow", "full"), 30000000, 70),
    L(16, "Продаются квартиры в ЖК Демо, звоните <phone>.",
      lab("insufficient_data", None, [], "insufficient_data", comment="два корпуса-кандидата")),
    L(17, "ЖК Туман Демо, 3-комнатная, 85 м², 34 000 000 тг.",
      lab("matched", "SYN-TUMAN-1", [], "insufficient_data", "full", comment="основание unknown"), 34000000, 85),
    L(18, "ZhK Demo Akzhol, blok 2, predoplata 500 000 tg, zvonite <phone>",
      lab("matched", "SYN-AKZHOL-2", ["early_booking"], "yellow", lang="mixed",
          comment="латиница: правила не ловят predoplata, нужен LLM"), district="D-97"),
    L(19, "Срочно продаю 2-комн. квартиру в новостройке, 60 м², 12 000 000 тг, 99 мкр.",
      lab("insufficient_data", None, ["price_anomaly"], "yellow", "full", comment="цена без сопоставления"), 12000000, 60),
    L(20, "Демо Ақжол, 2 блок, продажа по ДДУ.",
      lab("matched", "SYN-AKZHOL-2", [], "insufficient_data", comment="на дату действует запись с basis unknown"),
      date="2026-02-10", district="D-97"),
    L(21, "Екінші блок, кепілақы 200 000 теңге, хабарласыңыз <phone>",
      lab("insufficient_data", None, ["early_booking"], "insufficient_data", lang="kk")),
    L(22, "ЖК Демо, корпус 1. Бесплатная бронь на 3 дня, запись на просмотр по телефону <phone>.",
      lab("matched", "DEMO-C1", ["no_permit"], "yellow", comment="бесплатная бронь не флаг")),
]
with open(OUT / "listings.jsonl", "w", encoding="utf-8") as f:
    for l in listings:
        f.write(json.dumps(l, ensure_ascii=False) + "\n")
print(f"registry: {len(registry)}, listings: {len(listings)} → {OUT}")
