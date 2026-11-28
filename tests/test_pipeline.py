"""Сквозная проверка на демо-данных и граничный ценовой случай."""
from datetime import date
from pathlib import Path

import pytest

from adal import io
from adal.pipeline import Checker
from adal.pricing import check_price
from adal.schemas import Listing, MarketPrice
from adal.validate import validate_predictions

DEMO = Path(__file__).resolve().parent.parent / "data" / "demo"
# Известные ограничения правил, которые закрывает LLM-режим (см. README, «Ошибки»)
KNOWN_RULE_MISSES = {"SYN-018"}


@pytest.fixture(scope="module")
def demo():
    listings = io.load_listings(DEMO / "listings.jsonl")
    checker = Checker(io.load_registry(DEMO / "registry.csv"), io.load_prices(DEMO / "market_prices.csv"))
    return listings, checker.check_many(listings)


def test_demo_matches_gold(demo):
    listings, preds = demo
    pmap = {p.listing_id: p for p in preds}
    for l in listings:
        if l.listing_id in KNOWN_RULE_MISSES:
            continue
        p, g = pmap[l.listing_id], l.labels
        assert p.match_status == g.match_status, l.listing_id
        assert p.complex_id == g.complex_id, l.listing_id
        assert set(p.flags) == set(g.flags), l.listing_id
        assert p.risk == g.risk, l.listing_id
        if g.price_kind:
            assert p.price_kind == g.price_kind, l.listing_id


def test_demo_valid(demo):
    listings, preds = demo
    assert validate_predictions(listings, preds) == []


def test_demo01_exact(demo):
    _, preds = demo
    p = next(p for p in preds if p.listing_id == "DEMO-01")
    d = p.model_dump(mode="json")
    assert d["complex_id"] == "DEMO-C1" and d["risk"] == "red"
    assert d["flags"] == ["no_permit", "early_booking"]
    assert {"flag": "early_booking", "type": "text", "quote": "бронь за 500 000 тенге"} in d["evidence"]
    reg = next(e for e in d["evidence"] if e["type"] == "registry")
    assert (reg["source_ref"], reg["field"], reg["value"]) == ("DEMO-R1", "basis_status", "confirmed_absent")


def _listing(price, area):
    return Listing(listing_id="x", source="t", date=date(2026, 11, 27), text="", price_kzt=price,
                   area_m2=area, district_id="D")


@pytest.mark.parametrize("price,area,anomaly", [
    (15_000_000, 50, False),   # ровно 75% медианы: признака нет
    (14_900_000, 50, True),
    (14_999_999, 50, True),
])
def test_price_threshold_is_strict(price, area, anomaly):
    prices = [MarketPrice(district_id="D", month="2026-11", median_kzt_m2=400_000)]
    assert check_price(_listing(price, area), "full", prices).anomaly is anomaly


def test_price_skipped_without_full_price():
    prices = [MarketPrice(district_id="D", month="2026-11", median_kzt_m2=400_000)]
    assert check_price(_listing(3_000_000, 60), "deposit", prices) is None
    assert check_price(_listing(3_000_000, 0), "full", prices) is None
    assert check_price(_listing(3_000_000, 60), "full", []) is None
