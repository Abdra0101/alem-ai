"""Модели данных входа и выхода (раздел 5 ТЗ).

Единый источник правды для форматов: JSON-схемы в schemas/ генерируются
из этих моделей командой `make schemas`.
"""
from __future__ import annotations

from datetime import date
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

# --- Таксономия (раздел 4) -------------------------------------------------

FLAGS = (
    "no_permit",
    "unknown_object",
    "preliminary_contract",
    "early_booking",
    "direct_installment",
    "share_scheme",
    "developer_mismatch",
    "price_anomaly",
    "completed",
)
SCHEME_FLAGS = frozenset(
    {"preliminary_contract", "early_booking", "direct_installment", "share_scheme"}
)
INDEPENDENT_FLAGS = frozenset({"developer_mismatch", "price_anomaly"})
RISKS = ("red", "yellow", "insufficient_data", "green", "not_applicable")

Flag = Literal[
    "no_permit",
    "unknown_object",
    "preliminary_contract",
    "early_booking",
    "direct_installment",
    "share_scheme",
    "developer_mismatch",
    "price_anomaly",
    "completed",
]
Risk = Literal["red", "yellow", "insufficient_data", "green", "not_applicable"]
MatchStatus = Literal["matched", "not_found", "insufficient_data"]
ConstructionScope = Literal["pre_completion", "completed", "unknown"]
PriceKind = Literal["full", "deposit", "monthly", "unknown"]
ConstructionStatus = Literal["building", "problem", "completed", "unknown"]
BasisStatus = Literal["permit", "guarantee", "confirmed_absent", "unknown"]


# --- Вход -----------------------------------------------------------------


class Labels(BaseModel):
    """Эталонная разметка объявления (только в train/val, предиктор её не читает)."""

    model_config = ConfigDict(extra="allow")

    match_status: MatchStatus
    complex_id: Optional[str] = None
    flags: list[Flag] = Field(default_factory=list)
    risk: Risk
    price_kind: Optional[PriceKind] = None
    lang: Literal["ru", "kk", "mixed"] = "ru"
    annotator: Optional[str] = None
    comment: Optional[str] = None


class Listing(BaseModel):
    model_config = ConfigDict(extra="allow")

    listing_id: str
    source: str
    date: date
    text: str
    price_kzt: Optional[float] = None
    area_m2: Optional[float] = None
    address_raw: Optional[str] = None
    district_id: Optional[str] = None
    labels: Optional[Labels] = None


class RegistryRecord(BaseModel):
    """Строка registry.csv: один корпус/очередь за один период действия."""

    model_config = ConfigDict(extra="allow")

    complex_id: str
    project_name: str
    name_variants: str = ""  # варианты названия через "|"
    block: str = ""  # номер корпуса/блока/очереди; пусто = источник не уточняет
    address: str = ""
    land_plot: str = ""
    district_id: str = ""
    developer: str = ""
    developer_bin: str = ""
    construction_status: ConstructionStatus = "unknown"
    basis_status: BasisStatus = "unknown"
    valid_from: date
    valid_to: Optional[date] = None  # пусто = открытый период
    source_ref: str  # ссылка на открытый источник + дата обращения
    document_ref: str = ""

    def is_valid_on(self, d: date) -> bool:
        return self.valid_from <= d and (self.valid_to is None or d < self.valid_to)

    def all_names(self) -> list[str]:
        names = [self.project_name] + [n for n in self.name_variants.split("|")]
        return [n.strip() for n in names if n and n.strip()]


class MarketPrice(BaseModel):
    """Строка market_prices.csv.

    Соглашение: строка с month = M хранит медиану цены за м² по
    наблюдениям за 12 полных месяцев, предшествующих M (см. README).
    """

    model_config = ConfigDict(extra="allow")

    district_id: str
    month: str  # YYYY-MM
    median_kzt_m2: Optional[float] = None
    period: str = ""
    n_obs: int = 0
    source: str = ""


# --- Выход ----------------------------------------------------------------


class TextEvidence(BaseModel):
    flag: Flag
    type: Literal["text"] = "text"
    quote: str


class RegistryEvidence(BaseModel):
    flag: Flag
    type: Literal["registry"] = "registry"
    complex_id: str
    source_ref: str
    field: str
    value: str
    valid_from: Optional[str] = None


class LookupEvidence(BaseModel):
    flag: Flag
    type: Literal["lookup"] = "lookup"
    query: dict
    match_status: MatchStatus
    registry_date: str


class CalculationEvidence(BaseModel):
    flag: Flag
    type: Literal["calculation"] = "calculation"
    price_kzt: float
    area_m2: float
    price_per_m2: float
    median_kzt_m2: float
    threshold_kzt_m2: float
    district_id: str
    month: str


Evidence = Union[TextEvidence, RegistryEvidence, LookupEvidence, CalculationEvidence]


class Prediction(BaseModel):
    listing_id: str
    complex_id: Optional[str]
    match_status: MatchStatus
    match_confidence: float = Field(ge=0, le=1)
    construction_scope: ConstructionScope
    price_kind: PriceKind
    flags: list[Flag]
    risk: Risk
    evidence: list[Evidence]
    advice_ru: str
    advice_kk: str
