"""Интерфейс Adal Baspana: покупатель (RU/KK) и специалист (таблица + Excel).

Запуск: make ui   (нужен pip install -e '.[ui]')
Пути к данным: ADAL_REGISTRY, ADAL_PRICES (по умолчанию data/*, иначе data/demo/*).
"""
from __future__ import annotations

import html
import io as _io
import json
import os
from datetime import date
from pathlib import Path

import streamlit as st

from adal import io
from adal.pipeline import Checker
from adal.report import RISK_RU, rows, write_xlsx
from adal.schemas import Listing

ROOT = Path(__file__).resolve().parent.parent


def _path(env: str, name: str) -> Path:
    if os.environ.get(env):
        return Path(os.environ[env])
    p = ROOT / "data" / name
    return p if p.exists() else ROOT / "data" / "demo" / name


REGISTRY = _path("ADAL_REGISTRY", "registry.csv")
PRICES = _path("ADAL_PRICES", "market_prices.csv")

UI = {
    "ru": {
        "title": "Adal Baspana: проверка объявления о новостройке",
        "text": "Текст объявления", "date": "Дата объявления", "price": "Сумма в карточке, ₸",
        "area": "Площадь, м²", "addr": "Адрес (если есть)", "district": "Микрорайон (district_id)",
        "check": "Проверить", "result": "Результат", "why": "Почему", "advice": "Что спросить у продавца",
        "obj": "Объект", "none": "не определён",
    },
    "kk": {
        "title": "Adal Baspana: жаңа үй туралы хабарландыруды тексеру",
        "text": "Хабарландыру мәтіні", "date": "Хабарландыру күні", "price": "Карточкадағы сома, ₸",
        "area": "Ауданы, м²", "addr": "Мекенжай (бар болса)", "district": "Шағын аудан (district_id)",
        "check": "Тексеру", "result": "Нәтиже", "why": "Неге", "advice": "Сатушыдан не сұрау керек",
        "obj": "Нысан", "none": "анықталмады",
    },
}
RISK_KK = {"red": "қызыл", "yellow": "сары", "insufficient_data": "деректер жеткіліксіз",
           "green": "жасыл", "not_applicable": "үй пайдалануға берілген"}
RISK_COLOR = {"red": "#dc3545", "yellow": "#e0a800", "insufficient_data": "#6c757d",
              "green": "#198754", "not_applicable": "#0d6efd"}


@st.cache_resource
def checker() -> Checker:
    return Checker(io.load_registry(REGISTRY), io.load_prices(PRICES), mode="rules")


def highlight(text: str, quotes: list[str]) -> str:
    spans = []
    for q in quotes:
        i = text.find(q)
        if i >= 0:
            spans.append((i, i + len(q)))
    spans.sort()
    out, pos = [], 0
    for a, b in spans:
        if a < pos:
            continue
        out.append(html.escape(text[pos:a]))
        out.append(f"<mark>{html.escape(text[a:b])}</mark>")
        pos = b
    out.append(html.escape(text[pos:]))
    return "".join(out).replace("\n", "<br>")


def buyer_tab() -> None:
    lang = st.radio("Язык / Тіл", ["ru", "kk"], horizontal=True,
                    format_func=lambda x: "Русский" if x == "ru" else "Қазақша")
    t = UI[lang]
    st.subheader(t["title"])
    text = st.text_area(t["text"], height=140, placeholder="ЖК Демо, корпус 1: бронь за 500 000 тенге")
    c1, c2, c3 = st.columns(3)
    d = c1.date_input(t["date"], value=date.today())
    price = c2.number_input(t["price"], min_value=0.0, step=100000.0, value=0.0)
    area = c3.number_input(t["area"], min_value=0.0, step=1.0, value=0.0)
    c4, c5 = st.columns(2)
    addr = c4.text_input(t["addr"])
    district = c5.text_input(t["district"])
    if not st.button(t["check"], type="primary") or not text.strip():
        return
    listing = Listing(listing_id="web", source="web", date=d, text=text, price_kzt=price or None,
                      area_m2=area or None, address_raw=addr or None, district_id=district or None)
    p = checker().check(listing)
    label = RISK_RU[p.risk] if lang == "ru" else RISK_KK[p.risk]
    st.markdown(
        f"<div style='padding:12px;border-radius:8px;background:{RISK_COLOR[p.risk]};color:white;"
        f"font-weight:600'>{t['result']}: {html.escape(label)}</div>", unsafe_allow_html=True)
    st.write(f"**{t['obj']}:** {p.complex_id or t['none']} ({p.match_status})")
    st.markdown(f"**{t['advice']}**")
    st.write(p.advice_ru if lang == "ru" else p.advice_kk)
    st.markdown(f"**{t['why']}**")
    st.markdown(highlight(text, [e.quote for e in p.evidence if e.type == "text"]), unsafe_allow_html=True)
    for e in p.evidence:
        if e.type != "text":
            st.json(e.model_dump(mode="json"), expanded=False)


def specialist_tab() -> None:
    st.subheader("Объявления для проверки")
    up = st.file_uploader("Файл объявлений (JSONL)", type=["jsonl", "json"])
    if up is None:
        st.caption(f"Реестр: {REGISTRY.relative_to(ROOT)}; медианы: {PRICES.relative_to(ROOT)}")
        return
    listings = [Listing.model_validate(json.loads(l)) for l in up.getvalue().decode("utf-8").splitlines() if l.strip()]
    preds = checker().check_many(listings)
    days = sorted({l.date for l in listings})
    day = st.selectbox("День", [None] + days, format_func=lambda x: "все дни" if x is None else x.isoformat())
    data = rows(listings, preds, day)
    risks = st.multiselect("Риск", list(RISK_RU.values()), default=list(RISK_RU.values()))
    data = [r for r in data if r["Риск"] in risks]
    st.dataframe([{k: v for k, v in r.items() if k not in ("risk", "Текст", "Совет")} for r in data],
                 use_container_width=True, hide_index=True)
    buf = _io.BytesIO()
    write_xlsx(listings, preds, buf, day)
    st.download_button("Скачать Excel", buf.getvalue(), file_name=f"adal_{day or 'all'}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


st.set_page_config(page_title="Adal Baspana", page_icon="🏠", layout="wide")
tab1, tab2 = st.tabs(["Покупатель / Сатып алушы", "Специалист"])
with tab1:
    buyer_tab()
with tab2:
    specialist_tab()
