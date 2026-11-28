"""Правила риска: контрольные случаи Приложения A и порядок раздела 4.2."""
import pytest

from adal.engine import construction_scope, decide_risk


@pytest.mark.parametrize("match,cstatus,basis,flags,expected", [
    # Приложение A
    ("matched", "building", "guarantee", set(), "green"),
    ("matched", "building", "confirmed_absent", {"no_permit", "early_booking"}, "red"),
    ("insufficient_data", "unknown", "unknown", {"early_booking"}, "insufficient_data"),
    ("not_found", "unknown", "unknown", {"unknown_object"}, "insufficient_data"),
    ("matched", "building", "permit", set(), "green"),
    ("matched", "building", "permit", {"price_anomaly"}, "yellow"),
    ("matched", "completed", "permit", {"completed", "developer_mismatch"}, "yellow"),
    ("matched", "completed", "permit", {"completed"}, "not_applicable"),
    # введённый дом: схемы оплаты на риск не влияют
    ("matched", "completed", "permit", {"completed", "early_booking"}, "not_applicable"),
    ("matched", "completed", "permit", {"completed", "price_anomaly"}, "yellow"),
    # no_permit без схемы оплаты → yellow
    ("matched", "building", "confirmed_absent", {"no_permit"}, "yellow"),
    # стройка + схема при неизвестном основании → yellow
    ("matched", "building", "unknown", {"direct_installment"}, "yellow"),
    # стройка + схема при разрешении → yellow
    ("matched", "building", "permit", {"preliminary_contract"}, "yellow"),
    # проблемный объект
    ("matched", "problem", "permit", set(), "yellow"),
    # red требует подтверждённой стройки: при unknown стадии только yellow (из-за no_permit)
    ("matched", "unknown", "confirmed_absent", {"no_permit", "early_booking"}, "yellow"),
    # основание неизвестно, признаков нет
    ("matched", "building", "unknown", set(), "insufficient_data"),
    # стадия неизвестна
    ("matched", "unknown", "permit", set(), "insufficient_data"),
    # ценовая аномалия без сопоставления — независимый повод для yellow
    ("insufficient_data", "unknown", "unknown", {"price_anomaly"}, "yellow"),
    # статусы реестра не используются, если корпус не сопоставлен
    ("insufficient_data", "building", "permit", set(), "insufficient_data"),
])
def test_decide_risk(match, cstatus, basis, flags, expected):
    assert decide_risk(match, cstatus, basis, flags) == expected


def test_scope():
    assert construction_scope("completed") == "completed"
    assert construction_scope("problem") == "pre_completion"
    assert construction_scope("building") == "pre_completion"
    assert construction_scope("unknown") == "unknown"
