"""Командная строка `adal`.

    adal check --listings data/listings_val.jsonl --registry data/registry.csv \
               --prices data/market_prices.csv --out predictions_val.jsonl
    adal validate --listings ... --predictions ...
    adal metrics  --listings ... --predictions ... [--out-md metrics.md]
    adal report   --listings ... --predictions ... --out report.xlsx [--date 2026-11-28]
    adal build-prices --listings ... --out data/market_prices.csv
    adal schemas --out schemas/
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

from . import io
from .extract.llm import LLMExtractor
from .extract.rules import detect_price_kind
from .metrics import compute_all, errors_table, to_markdown
from .pipeline import MODES, Checker
from .pricing import build_market_prices
from .report import write_xlsx
from .schemas import Listing, MarketPrice, Prediction, RegistryRecord
from .validate import validate_predictions


def cmd_check(a: argparse.Namespace) -> int:
    t0 = time.time()
    listings = io.load_listings(a.listings)
    registry = io.load_registry(a.registry)
    prices = io.load_prices(a.prices)
    llm = LLMExtractor(cache_dir=a.llm_cache) if a.mode == "hybrid" else None
    if llm is not None and llm.offline:
        print("[adal] hybrid: ключ LLM не задан, используется только кэш data/llm_cache", file=sys.stderr)
    checker = Checker(registry, prices, mode=a.mode, llm=llm)
    preds = checker.check_many(listings, workers=a.workers)
    io.write_predictions(preds, a.out)
    dt = time.time() - t0
    risks: dict[str, int] = {}
    for p in preds:
        risks[p.risk] = risks.get(p.risk, 0) + 1
    print(f"[adal] {len(preds)} объявлений за {dt:.1f} с, режим {a.mode} → {a.out}", file=sys.stderr)
    print(f"[adal] риски: {json.dumps(risks, ensure_ascii=False)}", file=sys.stderr)
    if llm is not None:
        print(f"[adal] LLM: {json.dumps(llm.cost_report(), ensure_ascii=False)}", file=sys.stderr)
    errs = validate_predictions(listings, preds)
    if errs:
        print(f"[adal] ВНИМАНИЕ: {len(errs)} ошибок валидации, первая: {errs[0]}", file=sys.stderr)
        return 1 if a.strict else 0
    return 0


def cmd_validate(a: argparse.Namespace) -> int:
    errs = validate_predictions(io.load_listings(a.listings), io.load_predictions(a.predictions))
    for e in errs:
        print(e)
    print(f"[adal] ошибок: {len(errs)}", file=sys.stderr)
    return 1 if errs else 0


def cmd_metrics(a: argparse.Namespace) -> int:
    listings = io.load_listings(a.listings)
    preds = io.load_predictions(a.predictions)
    res = compute_all(listings, preds)
    md = to_markdown(res)
    print(md)
    if a.out_json:
        Path(a.out_json).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.out_md:
        errs = errors_table(listings, preds)
        body = md + "\n\n## Ошибки\n\n" + "\n".join(
            f"- `{e['listing_id']}`: риск {e['gold_risk']} → {e['pred_risk']}, "
            f"пропущены {e['missed_flags']}, лишние {e['extra_flags']}, "
            f"матч {e['gold_match']} → {e['pred_match']}. «{e['text']}»" for e in errs)
        Path(a.out_md).write_text(body + "\n", encoding="utf-8")
    return 0


def cmd_report(a: argparse.Namespace) -> int:
    day = date.fromisoformat(a.date) if a.date else None
    n = write_xlsx(io.load_listings(a.listings), io.load_predictions(a.predictions), a.out, day)
    print(f"[adal] {n} строк → {a.out}", file=sys.stderr)
    return 0


def cmd_build_prices(a: argparse.Namespace) -> int:
    listings: list[Listing] = []
    for p in a.listings:
        listings += io.load_listings(p)
    kinds = {}
    for l in listings:
        if l.labels and l.labels.price_kind and not a.ignore_labels:
            kinds[l.listing_id] = l.labels.price_kind
        else:
            kinds[l.listing_id] = detect_price_kind(l.text, l.price_kzt, l.area_m2)[0]
    rows = build_market_prices(listings, kinds, a.out, months=a.months, min_obs=a.min_obs)
    print(f"[adal] {len(rows)} строк → {a.out}", file=sys.stderr)
    return 0


def cmd_schemas(a: argparse.Namespace) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, model in {
        "listing": Listing, "registry_record": RegistryRecord,
        "market_price": MarketPrice, "prediction": Prediction,
    }.items():
        (out / f"{name}.schema.json").write_text(
            json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[adal] схемы → {out}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="adal", description="Adal Baspana: проверка объявлений о новостройках")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="предсказания по файлу объявлений")
    c.add_argument("--listings", required=True)
    c.add_argument("--registry", required=True)
    c.add_argument("--prices", default=None)
    c.add_argument("--out", required=True)
    c.add_argument("--mode", choices=MODES, default="rules")
    c.add_argument("--workers", type=int, default=8)
    c.add_argument("--llm-cache", default="data/llm_cache")
    c.add_argument("--strict", action="store_true", help="код 1 при ошибках валидации")
    c.set_defaults(func=cmd_check)

    v = sub.add_parser("validate", help="проверка формата и цитат")
    v.add_argument("--listings", required=True)
    v.add_argument("--predictions", required=True)
    v.set_defaults(func=cmd_validate)

    m = sub.add_parser("metrics", help="метрики по разметке")
    m.add_argument("--listings", required=True)
    m.add_argument("--predictions", required=True)
    m.add_argument("--out-json")
    m.add_argument("--out-md")
    m.set_defaults(func=cmd_metrics)

    r = sub.add_parser("report", help="Excel-таблица для специалиста")
    r.add_argument("--listings", required=True)
    r.add_argument("--predictions", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--date", help="только объявления за день YYYY-MM-DD")
    r.set_defaults(func=cmd_report)

    b = sub.add_parser("build-prices", help="market_prices.csv из объявлений")
    b.add_argument("--listings", nargs="+", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--months", nargs="*")
    b.add_argument("--min-obs", type=int, default=5)
    b.add_argument("--ignore-labels", action="store_true")
    b.set_defaults(func=cmd_build_prices)

    s = sub.add_parser("schemas", help="JSON-схемы входа и выхода")
    s.add_argument("--out", default="schemas")
    s.set_defaults(func=cmd_schemas)

    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())
