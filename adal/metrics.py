"""Метрики раздела 10 ТЗ на собственной валидации.

* точность сопоставления: совпали match_status и complex_id;
* recall(red) и FPR(red);
* macro-F1 по девяти признакам;
* взвешенный F1 риска: (2·F1_red + F1_yellow + F1_green + F1_insufficient_data + F1_not_applicable) / 6;
* всё то же отдельно для казахских и смешанных текстов, реальных и синтетических.

F1 = 2TP / (2TP + FP + FN). Если у класса нет ни эталонов, ни
предсказаний, F1 не определён и в среднее не входит (помечается null).
"""
from __future__ import annotations

from typing import Optional

from .schemas import FLAGS, RISKS, Listing, Prediction


def _f1(tp: int, fp: int, fn: int) -> Optional[float]:
    den = 2 * tp + fp + fn
    return None if den == 0 else 2 * tp / den


def _mean(xs: list[Optional[float]]) -> Optional[float]:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def compute(listings: list[Listing], preds: list[Prediction]) -> dict:
    pmap = {p.listing_id: p for p in preds}
    pairs = [(l.labels, pmap[l.listing_id]) for l in listings if l.labels and l.listing_id in pmap]
    n = len(pairs)
    if n == 0:
        return {"n": 0}

    match_ok = sum(1 for g, p in pairs if g.match_status == p.match_status and
                   (g.complex_id or None) == (p.complex_id or None))

    flag_f1 = {}
    for f in FLAGS:
        tp = sum(1 for g, p in pairs if f in g.flags and f in p.flags)
        fp = sum(1 for g, p in pairs if f not in g.flags and f in p.flags)
        fn = sum(1 for g, p in pairs if f in g.flags and f not in p.flags)
        flag_f1[f] = _f1(tp, fp, fn)

    risk_f1 = {}
    for r in RISKS:
        tp = sum(1 for g, p in pairs if g.risk == r and p.risk == r)
        fp = sum(1 for g, p in pairs if g.risk != r and p.risk == r)
        fn = sum(1 for g, p in pairs if g.risk == r and p.risk != r)
        risk_f1[r] = _f1(tp, fp, fn)

    red_tp = sum(1 for g, p in pairs if g.risk == "red" and p.risk == "red")
    red_fn = sum(1 for g, p in pairs if g.risk == "red" and p.risk != "red")
    red_fp = sum(1 for g, p in pairs if g.risk != "red" and p.risk == "red")
    red_tn = sum(1 for g, p in pairs if g.risk != "red" and p.risk != "red")

    weights = {"red": 2, "yellow": 1, "green": 1, "insufficient_data": 1, "not_applicable": 1}
    # На полной валидации все пять классов присутствуют и знаменатель равен 6,
    # как в ТЗ. В подвыборках (например, только казахские тексты) класс может
    # отсутствовать совсем: тогда он исключается, а веса перенормируются.
    defined = [r for r in RISKS if risk_f1[r] is not None]
    den = sum(weights[r] for r in defined)
    weighted = sum(weights[r] * risk_f1[r] for r in defined) / den if den else None

    price_ok = [g.price_kind == p.price_kind for g, p in pairs if g.price_kind]
    return {
        "n": n,
        "match_accuracy": match_ok / n,
        "recall_red": red_tp / (red_tp + red_fn) if red_tp + red_fn else None,
        "fpr_red": red_fp / (red_fp + red_tn) if red_fp + red_tn else None,
        "flags_macro_f1": _mean(list(flag_f1.values())),
        "risk_weighted_f1": weighted,
        "risk_accuracy": sum(1 for g, p in pairs if g.risk == p.risk) / n,
        "price_kind_accuracy": sum(price_ok) / len(price_ok) if price_ok else None,
        "flag_f1": flag_f1,
        "risk_f1": risk_f1,
    }


def compute_all(listings: list[Listing], preds: list[Prediction]) -> dict:
    subsets = {
        "all": listings,
        "ru": [l for l in listings if l.labels and l.labels.lang == "ru"],
        "kk+mixed": [l for l in listings if l.labels and l.labels.lang in ("kk", "mixed")],
        "real": [l for l in listings if l.source != "synthetic"],
        "synthetic": [l for l in listings if l.source == "synthetic"],
    }
    return {name: compute(ls, preds) for name, ls in subsets.items()}


def errors_table(listings: list[Listing], preds: list[Prediction]) -> list[dict]:
    pmap = {p.listing_id: p for p in preds}
    out = []
    for l in listings:
        g, p = l.labels, pmap.get(l.listing_id)
        if not g or not p:
            continue
        if g.risk != p.risk or set(g.flags) != set(p.flags) or g.match_status != p.match_status:
            out.append({
                "listing_id": l.listing_id,
                "gold_risk": g.risk, "pred_risk": p.risk,
                "missed_flags": sorted(set(g.flags) - set(p.flags)),
                "extra_flags": sorted(set(p.flags) - set(g.flags)),
                "gold_match": g.match_status, "pred_match": p.match_status,
                "text": l.text[:160],
            })
    return out


def _fmt(x) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def to_markdown(res: dict) -> str:
    keys = ["n", "match_accuracy", "recall_red", "fpr_red", "flags_macro_f1", "risk_weighted_f1",
            "risk_accuracy", "price_kind_accuracy"]
    cols = list(res.keys())
    lines = ["| метрика | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for k in keys:
        row = []
        for c in cols:
            v = res[c].get(k)
            row.append(str(v) if k == "n" else _fmt(v))
        lines.append(f"| {k} | " + " | ".join(row) + " |")
    return "\n".join(lines)
