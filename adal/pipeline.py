"""Полная обработка объявления: извлечение → матчинг → цены → правила → советы."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Iterable, Optional

from rapidfuzz import fuzz

from .advice import build_advice
from .engine import construction_scope, decide_risk, registry_status
from .extract.llm import LLMExtractor
from .extract.rules import detect_price_kind, extract_entities, extract_flags
from .matching import MatchResult, RegistryIndex
from .normalize import norm_org, norm_text
from .pricing import check_price
from .schemas import (
    FLAGS,
    CalculationEvidence,
    Listing,
    LookupEvidence,
    MarketPrice,
    Prediction,
    RegistryEvidence,
    RegistryRecord,
    TextEvidence,
)

DEVELOPER_MATCH_THRESHOLD = 80
MODES = ("rules", "hybrid", "baseline")


def _reg_ev(flag: str, cid: str, rec: RegistryRecord, fld: str, value: str) -> RegistryEvidence:
    return RegistryEvidence(flag=flag, complex_id=cid, source_ref=rec.source_ref, field=fld,
                            value=value, valid_from=rec.valid_from.isoformat())


class Checker:
    def __init__(self, registry: list[RegistryRecord], prices: list[MarketPrice],
                 mode: str = "rules", llm: Optional[LLMExtractor] = None):
        if mode not in MODES:
            raise ValueError(f"mode должен быть одним из {MODES}")
        self.index = RegistryIndex(registry)
        self.prices = prices
        self.mode = mode
        self.llm = llm if mode == "hybrid" else None

    # ------------------------------------------------------------------
    def check(self, listing: Listing) -> Prediction:
        text = listing.text
        d = listing.date

        # 1. Текстовые признаки
        text_flags = extract_flags(text, naive=self.mode == "baseline")
        ent = extract_entities(text, listing.address_raw)
        price_kind, _ = detect_price_kind(text, listing.price_kzt, listing.area_m2)

        if self.llm is not None:
            res = self.llm.extract(text)
            if res is not None:
                have = {f.flag for f in text_flags}
                text_flags += [f for f in res.flags if f.flag not in have]
                if not ent.block and res.block:
                    ent.block = norm_text(str(res.block))
                if price_kind == "unknown" and res.price_kind in ("full", "deposit", "monthly"):
                    price_kind = res.price_kind

        flags: set[str] = {f.flag for f in text_flags}
        evidence: list = [TextEvidence(flag=f.flag, quote=f.quote) for f in text_flags]

        # 2. Сопоставление с реестром
        m: MatchResult = self.index.match(text, listing.address_raw, ent, d)
        cstatus, basis = registry_status(m.status, m.record)
        missing = list(m.missing)
        if m.status == "matched" and m.record is None:
            missing.append("registry_record")

        if m.status == "not_found":
            flags.add("unknown_object")
            evidence.append(LookupEvidence(flag="unknown_object", query=m.query or {"text": text[:80]},
                                           match_status="not_found", registry_date=d.isoformat()))

        if m.status == "matched" and m.record is not None:
            rec, cid = m.record, m.complex_id
            if cstatus == "completed":
                flags.add("completed")
                evidence.append(_reg_ev("completed", cid, rec, "construction_status", "completed"))
            elif basis == "confirmed_absent":
                flags.add("no_permit")
                evidence.append(_reg_ev("no_permit", cid, rec, "basis_status", "confirmed_absent"))

        # 3. Застройщик в тексте ≠ застройщик корпуса
        if m.status == "matched" and ent.developer and m.entry is not None:
            reg_dev = (m.record.developer if m.record and m.record.developer else m.entry.developer)
            if reg_dev:
                score = fuzz.token_set_ratio(norm_org(ent.developer), norm_org(reg_dev))
                if score < DEVELOPER_MATCH_THRESHOLD and ent.developer_quote and ent.developer_quote in text:
                    flags.add("developer_mismatch")
                    rec_for_ev = m.record or m.entry.records[-1]
                    evidence.append(TextEvidence(flag="developer_mismatch", quote=ent.developer_quote))
                    evidence.append(_reg_ev("developer_mismatch", m.complex_id, rec_for_ev, "developer", reg_dev))

        # 4. Ценовая аномалия (только полная цена)
        pc = check_price(listing, price_kind, self.prices)
        if pc is not None and pc.anomaly:
            flags.add("price_anomaly")
            evidence.append(CalculationEvidence(
                flag="price_anomaly", price_kzt=float(listing.price_kzt), area_m2=float(listing.area_m2),
                price_per_m2=pc.price_per_m2, median_kzt_m2=pc.median, threshold_kzt_m2=pc.threshold,
                district_id=pc.district_id, month=pc.month,
            ))

        # 5. Риск (детерминированно) и советы
        risk = decide_risk(m.status, cstatus, basis, flags)
        scope = construction_scope(cstatus)
        advice_ru, advice_kk = build_advice(risk, flags, m.status, cstatus, basis, missing,
                                            d.strftime("%d.%m.%Y"))
        ordered = [f for f in FLAGS if f in flags]
        return Prediction(
            listing_id=listing.listing_id,
            complex_id=m.complex_id if m.status == "matched" else None,
            match_status=m.status,
            match_confidence=round(m.confidence, 2),
            construction_scope=scope,
            price_kind=price_kind,
            flags=ordered,
            risk=risk,
            evidence=evidence,
            advice_ru=advice_ru,
            advice_kk=advice_kk,
        )

    def check_many(self, listings: Iterable[Listing], workers: int = 8) -> list[Prediction]:
        listings = list(listings)
        if self.llm is None or workers <= 1:
            return [self.check(l) for l in listings]
        with ThreadPoolExecutor(max_workers=workers) as ex:
            return list(ex.map(self.check, listings))
