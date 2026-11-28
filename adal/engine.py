"""Детерминированный движок уровня риска (раздел 4.2 ТЗ).

LLM сюда не допускается: уровень риска всегда вычисляется кодом из
match_status, записи реестра на дату объявления и набора признаков.
Порядок: ввод дома → red → yellow → insufficient_data → green.
"""
from __future__ import annotations

from typing import Optional

from .schemas import INDEPENDENT_FLAGS, SCHEME_FLAGS, RegistryRecord


def registry_status(match_status: str, record: Optional[RegistryRecord]) -> tuple[str, str]:
    """(construction_status, basis_status) на дату объявления."""
    if match_status != "matched" or record is None:
        return "unknown", "unknown"
    return record.construction_status, record.basis_status


def construction_scope(construction_status: str) -> str:
    if construction_status == "completed":
        return "completed"
    if construction_status in ("building", "problem"):
        return "pre_completion"
    return "unknown"


def decide_risk(match_status: str, construction_status: str, basis_status: str, flags: set[str]) -> str:
    matched = match_status == "matched"
    if not matched:
        construction_status, basis_status = "unknown", "unknown"

    # 1. Ввод подтверждён: проверка долевого строительства неприменима,
    #    учитываются только независимые признаки.
    if construction_status == "completed":
        return "yellow" if flags & INDEPENDENT_FLAGS else "not_applicable"

    building = construction_status == "building"
    schemes = flags & SCHEME_FLAGS

    # 2. red: подтверждены стройка, отсутствие обоих оснований и схема оплаты
    if building and "no_permit" in flags and schemes:
        return "red"

    # 3. yellow
    if flags & (INDEPENDENT_FLAGS | {"no_permit"}):
        return "yellow"
    if matched and construction_status == "problem":
        return "yellow"
    if building and schemes:
        return "yellow"

    # 4. insufficient_data: идентификация, стадия или основание не определены
    if not matched or construction_status == "unknown" or basis_status == "unknown":
        return "insufficient_data"

    # 5. green
    if building and basis_status in ("permit", "guarantee"):
        return "green"
    return "insufficient_data"
