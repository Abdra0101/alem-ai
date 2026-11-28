"""Таблица «Объявления для проверки» для специалиста (Excel)."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import BinaryIO, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .schemas import Listing, Prediction

RISK_ORDER = {"red": 0, "yellow": 1, "insufficient_data": 2, "green": 3, "not_applicable": 4}
RISK_RU = {"red": "красный", "yellow": "жёлтый", "insufficient_data": "мало данных",
           "green": "зелёный", "not_applicable": "дом введён"}
RISK_FILL = {"red": "F8D7DA", "yellow": "FFF3CD", "insufficient_data": "E2E3E5",
             "green": "D1E7DD", "not_applicable": "CFE2FF"}


def rows(listings: list[Listing], preds: list[Prediction], day: Optional[date] = None) -> list[dict]:
    lmap = {l.listing_id: l for l in listings}
    out = []
    for p in preds:
        l = lmap.get(p.listing_id)
        if l is None or (day and l.date != day):
            continue
        quotes = [f"[{e.flag}] «{e.quote}»" for e in p.evidence if e.type == "text"]
        reg = [f"[{e.flag}] {e.complex_id}: {e.field}={e.value} ({e.source_ref})"
               for e in p.evidence if e.type == "registry"]
        calc = [f"[{e.flag}] {e.price_per_m2:,.0f} ₸/м² < {e.threshold_kzt_m2:,.0f} (75% медианы {e.median_kzt_m2:,.0f}, {e.district_id}, {e.month})"
                for e in p.evidence if e.type == "calculation"]
        lookup = [f"[{e.flag}] поиск {e.query} на {e.registry_date}: не найдено"
                  for e in p.evidence if e.type == "lookup"]
        out.append({
            "Приоритет": RISK_ORDER[p.risk] + 1,
            "Риск": RISK_RU[p.risk],
            "risk": p.risk,
            "ID": p.listing_id,
            "Дата": l.date.isoformat(),
            "Источник": l.source,
            "Корпус": p.complex_id or "",
            "Сопоставление": p.match_status,
            "Стадия": p.construction_scope,
            "Признаки": ", ".join(p.flags),
            "Цитаты": "\n".join(quotes),
            "Реестр / расчёт": "\n".join(reg + calc + lookup),
            "Цена, ₸": l.price_kzt,  # None, а не "": колонка должна быть числовой
            "Тип цены": p.price_kind,
            "Площадь, м²": l.area_m2,
            "Текст": l.text,
            "Совет": p.advice_ru,
        })
    out.sort(key=lambda r: (r["Приоритет"], r["Дата"], r["ID"]))
    return out


def write_xlsx(listings: list[Listing], preds: list[Prediction], path: "str | Path | BinaryIO",
               day: Optional[date] = None) -> int:
    data = rows(listings, preds, day)
    wb = Workbook()
    ws = wb.active
    ws.title = "Объявления для проверки"
    headers = [h for h in (data[0].keys() if data else ["Приоритет"]) if h != "risk"]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in data:
        ws.append([r[h] for h in headers])
        fill = PatternFill("solid", fgColor=RISK_FILL[r["risk"]])
        for c in ws[ws.max_row][:2]:
            c.fill = fill
    widths = {"Цитаты": 50, "Реестр / расчёт": 55, "Текст": 70, "Совет": 70, "Признаки": 30}
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(h, 14)
        if h in widths:
            for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    if isinstance(path, (str, Path)):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return len(data)
