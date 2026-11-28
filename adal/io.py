"""Загрузка и сохранение файлов входа/выхода."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable

from .schemas import Listing, MarketPrice, Prediction, RegistryRecord


def _empty_to_none(row: dict) -> dict:
    return {k: (v if v not in ("", None) else None) for k, v in row.items() if k}


def load_listings(path: str | Path) -> list[Listing]:
    out = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(Listing.model_validate_json(line))
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"{path}:{n}: некорректное объявление: {e}") from e
    return out


def load_registry(path: str | Path) -> list[RegistryRecord]:
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 2):
            data = _empty_to_none(row)
            # строковые поля с пустым значением оставляем пустой строкой
            for k in ("name_variants", "block", "address", "land_plot", "district_id",
                      "developer", "developer_bin", "document_ref"):
                if data.get(k) is None:
                    data[k] = ""
            for k in ("construction_status", "basis_status"):
                if data.get(k) is None:
                    data[k] = "unknown"
            try:
                out.append(RegistryRecord.model_validate(data))
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"{path}:{n}: некорректная запись реестра: {e}") from e
    _check_no_overlaps(out)
    return out


def _check_no_overlaps(records: list[RegistryRecord]) -> None:
    by_id: dict[str, list[RegistryRecord]] = {}
    for r in records:
        by_id.setdefault(r.complex_id, []).append(r)
    for cid, rows in by_id.items():
        rows = sorted(rows, key=lambda r: r.valid_from)
        for a, b in zip(rows, rows[1:]):
            if a.valid_to is None or a.valid_to > b.valid_from:
                raise ValueError(f"registry: периоды {cid} пересекаются ({a.valid_from} и {b.valid_from})")


def load_prices(path: str | Path | None) -> list[MarketPrice]:
    if not path or not Path(path).exists():
        return []
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            data = _empty_to_none(row)
            if data.get("n_obs") is None:
                data["n_obs"] = 0
            for k in ("period", "source"):
                if data.get(k) is None:
                    data[k] = ""
            out.append(MarketPrice.model_validate(data))
    return out


def write_predictions(preds: Iterable[Prediction], path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for p in preds:
            f.write(json.dumps(p.model_dump(mode="json"), ensure_ascii=False) + "\n")


def load_predictions(path: str | Path) -> list[Prediction]:
    with open(path, encoding="utf-8") as f:
        return [Prediction.model_validate_json(l) for l in f if l.strip()]
