"""Проверка файла предсказаний (раздел 5.3 ТЗ, требование 2 раздела 7).

* все listing_id входа присутствуют ровно один раз;
* коды признаков и рисков только из таксономии (гарантирует pydantic);
* каждая evidence.quote является точной подстрокой текста объявления;
* у каждого признака есть доказательство нужного типа;
* для insufficient_data/not_found complex_id = null;
* в советах 3–5 вопросов на обоих языках.
"""
from __future__ import annotations

from .schemas import Listing, Prediction, SCHEME_FLAGS

REQUIRED_EVIDENCE = {
    **{f: {"text"} for f in SCHEME_FLAGS},
    "no_permit": {"registry"},
    "completed": {"registry"},
    "developer_mismatch": {"registry", "text"},
    "unknown_object": {"lookup"},
    "price_anomaly": {"calculation"},
}


def validate_predictions(listings: list[Listing], preds: list[Prediction]) -> list[str]:
    errors: list[str] = []
    by_id = {l.listing_id: l for l in listings}
    seen: dict[str, int] = {}
    for p in preds:
        seen[p.listing_id] = seen.get(p.listing_id, 0) + 1
    for lid in by_id:
        if lid not in seen:
            errors.append(f"{lid}: нет предсказания")
    for lid, n in seen.items():
        if lid not in by_id:
            errors.append(f"{lid}: предсказание для неизвестного объявления")
        elif n > 1:
            errors.append(f"{lid}: предсказание повторяется {n} раз")

    for p in preds:
        l = by_id.get(p.listing_id)
        if l is None:
            continue
        for ev in p.evidence:
            if ev.type == "text" and ev.quote not in l.text:
                errors.append(f"{p.listing_id}: цитата не является подстрокой текста: {ev.quote!r}")
            if ev.flag not in p.flags:
                errors.append(f"{p.listing_id}: доказательство для отсутствующего признака {ev.flag}")
        for f in p.flags:
            types = {ev.type for ev in p.evidence if ev.flag == f}
            need = REQUIRED_EVIDENCE.get(f, set())
            if not need <= types:
                errors.append(f"{p.listing_id}: признак {f} без доказательства типа {sorted(need - types)}")
        if p.match_status != "matched" and p.complex_id is not None:
            errors.append(f"{p.listing_id}: complex_id должен быть null при {p.match_status}")
        if p.match_status == "matched" and not p.complex_id:
            errors.append(f"{p.listing_id}: matched без complex_id")
        for lang, adv in (("ru", p.advice_ru), ("kk", p.advice_kk)):
            q = adv.count("?")
            if not 3 <= q <= 5:
                errors.append(f"{p.listing_id}: advice_{lang} содержит {q} вопросов (нужно 3–5)")
    return errors
