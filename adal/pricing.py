"""Ценовая аномалия (price_anomaly) и построение market_prices.csv.

Правило ТЗ: полная цена за м² СТРОГО ниже 75% медианы того же микрорайона.
При равенстве порогу признака нет. Сравнение ведётся в рациональных
числах (Fraction), чтобы граничный случай 300 000 = 0.75 · 400 000 не
ломался из-за плавающей точки.

Соглашение о файле: строка (district_id, month = M) содержит медиану по
наблюдениям за 12 полных месяцев, предшествующих M. Такой файл строит
команда `adal build-prices`.
"""
from __future__ import annotations

import csv
import statistics
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import Optional

from .schemas import Listing, MarketPrice

THRESHOLD = Fraction(3, 4)
MIN_OBS = 5


def _frac(x: float) -> Fraction:
    return Fraction(str(x))


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def lookup_median(prices: list[MarketPrice], district_id: Optional[str], d: date) -> Optional[MarketPrice]:
    if not district_id:
        return None
    m = month_key(d)
    for p in prices:
        if p.district_id == district_id and p.month == m and p.median_kzt_m2 and p.median_kzt_m2 > 0:
            return p
    return None


@dataclass
class PriceCheck:
    anomaly: bool
    price_per_m2: float
    threshold: float
    median: float
    month: str
    district_id: str


def check_price(listing: Listing, price_kind: str, prices: list[MarketPrice]) -> Optional[PriceCheck]:
    """None, если расчёт пропускается (нет полной цены, площади или медианы)."""
    if price_kind != "full" or not listing.price_kzt or listing.price_kzt <= 0:
        return None
    if not listing.area_m2 or listing.area_m2 <= 0:
        return None
    row = lookup_median(prices, listing.district_id, listing.date)
    if row is None:
        return None
    price, area, median = _frac(listing.price_kzt), _frac(listing.area_m2), _frac(row.median_kzt_m2)
    per_m2 = price / area
    thr = THRESHOLD * median
    return PriceCheck(
        anomaly=per_m2 < thr,
        price_per_m2=round(float(per_m2), 2),
        threshold=round(float(thr), 2),
        median=float(median),
        month=row.month,
        district_id=row.district_id,
    )


def _prev_months(m: str, n: int = 12) -> list[str]:
    y, mo = map(int, m.split("-"))
    out = []
    for _ in range(n):
        mo -= 1
        if mo == 0:
            y, mo = y - 1, 12
        out.append(f"{y:04d}-{mo:02d}")
    return out


def build_market_prices(listings: list[Listing], kinds: dict[str, str], out: str | Path,
                        months: Optional[list[str]] = None, min_obs: int = MIN_OBS) -> list[dict]:
    """Медианы цены за м² по микрорайонам из объявлений с полной ценой.

    kinds: listing_id -> price_kind (из разметки или из предиктора).
    Для каждого месяца M берутся наблюдения за 12 полных месяцев до M.
    """
    obs: dict[tuple[str, str], list[float]] = {}
    for l in listings:
        if kinds.get(l.listing_id) != "full" or not l.district_id:
            continue
        if not l.price_kzt or not l.area_m2 or l.area_m2 <= 0:
            continue
        obs.setdefault((l.district_id, month_key(l.date)), []).append(l.price_kzt / l.area_m2)
    districts = sorted({k[0] for k in obs})
    months = months or sorted({month_key(l.date) for l in listings})
    rows = []
    for dist in districts:
        for m in months:
            window = _prev_months(m)
            vals = [v for mm in window for v in obs.get((dist, mm), [])]
            rows.append({
                "district_id": dist,
                "month": m,
                "median_kzt_m2": round(statistics.median(vals)) if len(vals) >= min_obs else "",
                "period": f"{window[-1]}..{window[0]}",
                "n_obs": len(vals),
                "source": "listings: медиана полной цены за м², 12 полных месяцев до month",
            })
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else
                           ["district_id", "month", "median_kzt_m2", "period", "n_obs", "source"])
        w.writeheader()
        w.writerows(rows)
    return rows
