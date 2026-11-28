"""Необязательный LLM-экстрактор (гибрид правил и LLM, раздел 9 ТЗ).

LLM только ИЗВЛЕКАЕТ признаки и цитаты, уровень риска он не решает.
Каждая цитата проходит проверку: точная подстрока текста или точный
фрагмент, найденный выравниванием (rapidfuzz). Признак без валидной
цитаты отбрасывается.

Подключение (OpenAI-совместимый Chat Completions API, например AlemLLM
через alem.plus или любой другой провайдер):
    ADAL_LLM_BASE_URL=https://.../v1
    ADAL_LLM_API_KEY=...
    ADAL_LLM_MODEL=...
    ADAL_LLM_PRICE_IN / ADAL_LLM_PRICE_OUT   цена за 1M токенов, USD (для отчёта о стоимости)

Ответы кэшируются в data/llm_cache/ по хешу (модель, версия промпта,
текст). Кэш коммитится, поэтому метрики на своей валидации
воспроизводятся без ключа.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from rapidfuzz import fuzz

from .rules import TextFlag

PROMPT_VERSION = "v1"
TEXT_FLAGS = ("preliminary_contract", "early_booking", "direct_installment", "share_scheme")

SYSTEM_PROMPT = """Ты помогаешь проверять объявления о продаже квартир в новостройках Казахстана (тексты на русском, казахском, смешанные).
Найди в тексте ТОЛЬКО те схемы оплаты, которые продавец САМ ПРЕДЛАГАЕТ покупателю:
- preliminary_contract: продажа по предварительному договору купли-продажи до ввода дома;
- early_booking: платная бронь, задаток, предоплата или иной платёж за закрепление квартиры (бесплатная бронь и запись на просмотр НЕ считаются);
- direct_installment: оплата или рассрочка напрямую застройщику до ввода дома (рассрочка/ипотека через банк НЕ считается);
- share_scheme: паевые взносы, ЖСК, инвестиционный договор, долевое участие через ТОО (договор долевого участия, ДДУ, законен и НЕ считается).
Отрицания («не берём бронь», «бронь қабылдамаймыз»), предупреждения и цитаты чужих слов признаков НЕ дают.
Также извлеки: название ЖК, номер корпуса/блока/очереди, адрес, застройщика (только если прямо назван), и что означает сумма в карточке: full (полная цена), deposit (первый взнос), monthly (ежемесячный платёж), unknown.
Для каждого признака верни quote: ТОЧНЫЙ фрагмент исходного текста, символ в символ, без изменений.
Ответь только JSON:
{"flags":[{"flag":"...","quote":"..."}],"complex_name":null,"block":null,"address":null,"developer":null,"price_kind":"unknown"}"""


@dataclass
class LLMResult:
    flags: list[TextFlag] = field(default_factory=list)
    complex_name: Optional[str] = None
    block: Optional[str] = None
    address: Optional[str] = None
    developer: Optional[str] = None
    price_kind: Optional[str] = None
    cached: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    rejected_quotes: int = 0


def align_quote(text: str, quote: str, min_score: float = 90.0) -> Optional[tuple[int, int]]:
    """Позиция точной подстроки для цитаты LLM или None."""
    if not quote:
        return None
    i = text.find(quote)
    if i >= 0:
        return i, i + len(quote)
    low_i = text.lower().find(quote.lower())
    if low_i >= 0:
        return low_i, low_i + len(quote)
    al = fuzz.partial_ratio_alignment(quote, text)
    if al and al.score >= min_score and al.dest_end > al.dest_start:
        return al.dest_start, al.dest_end
    return None


class LLMExtractor:
    def __init__(self, cache_dir: str | Path = "data/llm_cache", offline: bool = False):
        self.base_url = os.environ.get("ADAL_LLM_BASE_URL", "").rstrip("/")
        self.api_key = os.environ.get("ADAL_LLM_API_KEY", "")
        self.model = os.environ.get("ADAL_LLM_MODEL", "")
        self.timeout = float(os.environ.get("ADAL_LLM_TIMEOUT", "60"))
        self.cache_dir = Path(cache_dir)
        self.offline = offline or not (self.base_url and self.api_key and self.model)
        self.stats = {"calls": 0, "cache_hits": 0, "errors": 0, "tokens_in": 0, "tokens_out": 0, "rejected_quotes": 0}
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return not self.offline or self.cache_dir.exists()

    def _key(self, text: str) -> str:
        h = hashlib.sha256(f"{self.model or 'any'}|{PROMPT_VERSION}|{text}".encode()).hexdigest()
        return h[:32]

    def _cache_path(self, text: str) -> Path:
        return self.cache_dir / f"{self._key(text)}.json"

    def _call(self, text: str) -> dict:
        body = json.dumps({
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        }).encode()
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body, method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode())
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
                last_err = e
                time.sleep(2 ** attempt)
        raise RuntimeError(f"LLM недоступен: {last_err}")

    def extract(self, text: str) -> Optional[LLMResult]:
        path = self._cache_path(text)
        raw: Optional[dict] = None
        cached = False
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            cached = True
        elif not self.offline:
            try:
                resp = self._call(text)
                content = resp["choices"][0]["message"]["content"]
                usage = resp.get("usage", {})
                raw = {"content": json.loads(content), "usage": usage, "model": self.model}
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception:  # noqa: BLE001  отказ API → работаем на правилах
                with self._lock:
                    self.stats["errors"] += 1
                return None
        if raw is None:
            return None
        res = self._parse(text, raw.get("content", {}))
        res.cached = cached
        usage = raw.get("usage", {}) or {}
        with self._lock:
            self.stats["calls"] += 0 if cached else 1
            self.stats["cache_hits"] += 1 if cached else 0
            self.stats["tokens_in"] += int(usage.get("prompt_tokens", 0))
            self.stats["tokens_out"] += int(usage.get("completion_tokens", 0))
            self.stats["rejected_quotes"] += res.rejected_quotes
        return res

    @staticmethod
    def _parse(text: str, c: dict) -> LLMResult:
        res = LLMResult(
            complex_name=c.get("complex_name"), block=c.get("block"), address=c.get("address"),
            developer=c.get("developer"), price_kind=c.get("price_kind"),
        )
        seen = set()
        for item in c.get("flags", []) or []:
            flag = item.get("flag")
            if flag not in TEXT_FLAGS or flag in seen:
                continue
            span = align_quote(text, item.get("quote", ""))
            if span is None:
                res.rejected_quotes += 1
                continue
            a, b = span
            res.flags.append(TextFlag(flag, text[a:b], a, b, source="llm", confidence=0.75))
            seen.add(flag)
        return res

    def cost_report(self) -> dict:
        pin = float(os.environ.get("ADAL_LLM_PRICE_IN", "0") or 0)
        pout = float(os.environ.get("ADAL_LLM_PRICE_OUT", "0") or 0)
        s = dict(self.stats)
        n = s["calls"] + s["cache_hits"]
        s["usd_total"] = round((s["tokens_in"] * pin + s["tokens_out"] * pout) / 1e6, 4)
        s["usd_per_1000_listings"] = round(s["usd_total"] / n * 1000, 4) if n else None
        return s
