"""Fase 6b · registro della spesa AI nel database (staging senza disco): stesso tetto del registro su file."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import psycopg
import pytest

from passo_ai.budget import BudgetExceeded, PgSpendCap

from .conftest import TEST_DB, _with_db


@pytest.fixture
def ai_dsn(owner_dsn: str) -> str:
    with psycopg.connect(owner_dsn, autocommit=True) as conn:
        conn.execute("DELETE FROM ai.spend_month")
    return _with_db(owner_dsn, TEST_DB, "passo_ai", os.environ.get("PASSO_AI_DB_PASSWORD", "passo_ai_local_only"))


def at(month: int):
    return lambda: datetime(2026, month, 15, 12, 0)


def test_reserve_settle_and_survive_restart(ai_dsn):
    cap = PgSpendCap(1.0, ai_dsn, now=at(12))
    r = cap.reserve(0.4)
    assert cap.spent_eur() == pytest.approx(0.4)
    cap.settle(r, 0.1)
    cap.settle(r, 0.1)  # una volta sola
    assert PgSpendCap(1.0, ai_dsn, now=at(12)).spent_eur() == pytest.approx(0.1)  # «riavvio»
    with pytest.raises(BudgetExceeded):
        cap.reserve(0.95)
    assert cap.spent_eur() == pytest.approx(0.1)  # il rifiuto non registra nulla
    assert PgSpendCap(1.0, ai_dsn, now=at(11)).spent_eur() == 0.0  # mese diverso


def test_unknown_cost_keeps_reservation(ai_dsn):
    cap = PgSpendCap(1.0, ai_dsn, now=at(12))
    cap.settle(cap.reserve(0.3), None)
    assert cap.spent_eur() == pytest.approx(0.3)


def test_concurrent_reservations_never_exceed_cap(ai_dsn):
    cap = PgSpendCap(1.0, ai_dsn, now=at(12))

    def one(_):
        try:
            cap.reserve(0.15)
            return 1
        except BudgetExceeded:
            return 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        ok = sum(pool.map(one, range(20)))
    assert ok == 6 and cap.spent_eur() == pytest.approx(0.9)


def test_passo_ai_sees_only_the_spend_table(ai_dsn):
    with psycopg.connect(ai_dsn) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT count(*) FROM app.household")
