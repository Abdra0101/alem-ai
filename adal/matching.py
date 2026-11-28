"""Сопоставление объявления с реестром (раздел 4, «Порядок применения правил»).

Итог:
* matched            ровно один корпус, привязка к блоку достоверна;
* insufficient_data  неполные реквизиты, несколько кандидатов или
                     единственный кандидат без достоверной привязки к блоку;
* not_found          реквизитов достаточно (полный адрес), совпадений нет.

Идентичность корпуса ищется по всем строкам реестра, а статусы берутся
из строки, действующей на дату объявления (valid_from <= date < valid_to).
Если такой строки нет, статусы считаются unknown.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from rapidfuzz import fuzz

from .extract.rules import Entities, parse_address
from .normalize import contains_phrase, norm_name, norm_text
from .schemas import RegistryRecord

FUZZY_NAME_THRESHOLD = 92


@dataclass
class ComplexEntry:
    complex_id: str
    names_norm: list[str]
    block: str
    mkr: Optional[str]
    street: Optional[str]
    house: Optional[str]
    project_key: str
    records: list[RegistryRecord]

    def record_on(self, d: date) -> Optional[RegistryRecord]:
        for r in self.records:
            if r.is_valid_on(d):
                return r
        return None

    @property
    def developer(self) -> str:
        return next((r.developer for r in reversed(self.records) if r.developer), "")


@dataclass
class MatchResult:
    status: str
    complex_id: Optional[str] = None
    confidence: float = 0.0
    entry: Optional[ComplexEntry] = None
    record: Optional[RegistryRecord] = None
    candidates: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    query: dict = field(default_factory=dict)
    method: str = ""


class RegistryIndex:
    def __init__(self, records: list[RegistryRecord]):
        by_id: dict[str, list[RegistryRecord]] = {}
        for r in records:
            by_id.setdefault(r.complex_id, []).append(r)
        self.entries: list[ComplexEntry] = []
        for cid, rows in by_id.items():
            rows.sort(key=lambda r: r.valid_from)
            names: list[str] = []
            for r in rows:
                for n in r.all_names():
                    nn = norm_name(n)
                    if nn and nn not in names:
                        names.append(nn)
            last = rows[-1]
            mkr, street, house = parse_address(last.address)
            self.entries.append(ComplexEntry(
                complex_id=cid, names_norm=names, block=norm_text(last.block),
                mkr=mkr, street=street, house=house,
                project_key=norm_name(last.project_name), records=rows,
            ))

    # -- поиск кандидатов --------------------------------------------------

    def _by_name(self, text_norm: str) -> tuple[list[ComplexEntry], bool]:
        hits: dict[str, list[str]] = {}
        for e in self.entries:
            found = [n for n in e.names_norm if contains_phrase(text_norm, n)]
            if found:
                hits[e.complex_id] = found
        if hits:
            # «Демо» не должен перехватывать «Демо Ақжол»: если все найденные
            # названия корпуса входят в более длинное найденное название, отбросить
            all_found = {n for ns in hits.values() for n in ns}
            exact = [
                e for e in self.entries if e.complex_id in hits and not all(
                    any(o != n and contains_phrase(o, n) for o in all_found) for n in hits[e.complex_id])
            ]
            return exact, False
        fuzzy = [
            e for e in self.entries
            if any(len(n) >= 5 and fuzz.partial_ratio(n, text_norm) >= FUZZY_NAME_THRESHOLD for n in e.names_norm)
        ]
        return fuzzy, bool(fuzzy)

    def _by_address(self, ent: Entities) -> list[ComplexEntry]:
        if not ent.house:
            return []
        out = []
        for e in self.entries:
            if not e.house or e.house != ent.house:
                continue
            if ent.mkr and e.mkr and ent.mkr == e.mkr:
                out.append(e)
            elif ent.street and e.street and fuzz.ratio(ent.street, e.street) >= 85:
                out.append(e)
        return out

    def match(self, text: str, address_raw: Optional[str], ent: Entities, d: date) -> MatchResult:
        text_norm = norm_text(text + " " + (address_raw or ""))
        query = ent.as_query()
        by_name, fuzzy_used = self._by_name(text_norm)
        by_addr = self._by_address(ent)

        method = ""
        if by_name and by_addr:
            inter = [e for e in by_name if e in by_addr]
            cands, method = (inter, "name+address") if inter else (by_name, "name")
        elif by_addr:
            cands, method = by_addr, "address"
        else:
            cands, method = by_name, "name"

        # уточнение по номеру корпуса/блока/очереди
        if cands and ent.block:
            with_block = [e for e in cands if e.block and e.block == ent.block]
            no_block = [e for e in cands if not e.block]
            if with_block:
                cands = with_block
                method += "+block"
            elif no_block:
                cands = no_block  # источник не делит ЖК на корпуса
            else:
                # такого корпуса у найденного ЖК в реестре нет
                return self._not_found_or_insufficient(ent, query, d, [e.complex_id for e in cands],
                                                       missing=["registry_block"])

        if len(cands) == 1:
            e = cands[0]
            # единственный кандидат без достоверной привязки к блоку
            siblings = [x for x in self.entries if x.project_key == e.project_key]
            needs_block = bool(e.block) and not ent.block and "address" not in method and len(siblings) > 1
            if needs_block:
                return MatchResult("insufficient_data", None, 0.5, candidates=[e.complex_id],
                                   missing=["block"], query=query, method=method)
            conf = 1.0 if not fuzzy_used else 0.85
            if method == "address":
                conf = 0.9
            return MatchResult("matched", e.complex_id, conf, entry=e, record=e.record_on(d),
                               candidates=[e.complex_id], query=query, method=method)
        if len(cands) > 1:
            return MatchResult("insufficient_data", None, round(1 / len(cands), 2),
                               candidates=[e.complex_id for e in cands],
                               missing=["block"] if not ent.block else ["address"],
                               query=query, method=method)
        return self._not_found_or_insufficient(ent, query, d, [])

    @staticmethod
    def _not_found_or_insufficient(ent: Entities, query: dict, d: date, cands: list[str],
                                   missing: Optional[list[str]] = None) -> MatchResult:
        if ent.has_full_address:
            return MatchResult("not_found", None, 0.0, candidates=cands, query=query,
                               method="lookup", missing=missing or [])
        miss = list(missing or [])
        if not ent.names_raw and not cands:
            miss.append("complex_name")
        if not ent.has_full_address:
            miss.append("address")
        if not ent.block:
            miss.append("block")
        return MatchResult("insufficient_data", None, 0.0, candidates=cands, query=query,
                           method="lookup", missing=miss)
