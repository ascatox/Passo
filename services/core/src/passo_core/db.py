"""Accesso al database con il ruolo passo_core.

Ogni unità di lavoro è una transazione. Il contesto di famiglia si imposta con
set_config(..., true), locale alla transazione: dopo commit o rollback la
connessione torna al pool senza contesto (TI07).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from passo_contracts.errors import ErrorCode

from .errors import ApiError

log = logging.getLogger("passo.core.db")


class MissingHouseholdContext(RuntimeError):
    """L05: unità di lavoro senza contesto di famiglia (es. sessione in autocommit)."""


@dataclass(frozen=True)
class Principal:
    """Identità verificata: `sub` del token di Supabase Auth."""

    user_id: UUID
    password_at: datetime | None = None  # ultimo accesso con password (claim amr), per le azioni dell'adulto
    email: str | None = None  # claim email di Supabase Auth: solo per l'invito a creare la prima famiglia


@dataclass(frozen=True)
class HouseholdContext:
    user_id: UUID
    actor: str
    household_id: UUID
    household_label: str
    synthetic: bool = False  # famiglia di prova del seed (scritta «Simulazione», esempi sintetici)


class Database:
    def __init__(self, dsn: str) -> None:
        self.pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=10,
            open=False,
            kwargs={"row_factory": dict_row, "application_name": "passo-core"},
            reconnect_timeout=3600,
        )

    def open(self) -> None:
        self.pool.open(wait=False)

    def close(self) -> None:
        self.pool.close()

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        try:
            with self.pool.connection(timeout=5) as conn:
                yield conn
        except PoolTimeout as exc:
            raise ApiError(503, ErrorCode.NOT_READY, "Database non raggiungibile") from exc
        except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedFunction,
                psycopg.errors.InvalidSchemaName) as exc:
            raise ApiError(503, ErrorCode.NOT_READY, "Migrazioni non applicate") from exc

    @contextmanager
    def tx(self) -> Iterator[psycopg.Cursor]:
        """Transazione senza contesto di famiglia (catalogo, risoluzione membership)."""
        with self.connection() as conn, conn.transaction(), conn.cursor() as cur:
            yield cur

    @contextmanager
    def household_tx(self, principal: Principal) -> Iterator[tuple[psycopg.Cursor, HouseholdContext]]:
        """Risolve la membership dall'identità verificata, poi entra nel contesto della famiglia."""
        with self.connection() as conn, conn.transaction(), conn.cursor() as cur:
            ctx = resolve_membership(cur, principal.user_id)
            enter_household(cur, ctx.household_id)
            yield cur, ctx

    @contextmanager
    def job_tx(self, household_id: UUID) -> Iterator[psycopg.Cursor]:
        """Transazione interna già risolta tramite ingest.job_context (token di tentativo)."""
        with self.connection() as conn, conn.transaction(), conn.cursor() as cur:
            enter_household(cur, household_id)
            yield cur


def resolve_membership(cur: psycopg.Cursor, user_id: UUID) -> HouseholdContext:
    """Membership letta a ogni richiesta: nessuna riga attiva (revocata o mai concessa) = 403 (TI06)."""
    cur.execute("SELECT household_id, household_label, actor_handle, household_synthetic FROM app.resolve_member(%s)",
                (user_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(403, ErrorCode.FORBIDDEN, "Nessuna famiglia attiva per questo account")
    return HouseholdContext(user_id=user_id, actor=row["actor_handle"], household_id=row["household_id"],
                            household_label=row["household_label"], synthetic=row["household_synthetic"])


def enter_household(cur: psycopg.Cursor, household_id: UUID) -> None:
    cur.execute("SELECT set_config('passo.household_id', %s, true)", (str(household_id),))
    assert_household_context(cur, household_id)


def assert_household_context(cur: psycopg.Cursor, expected: UUID | None = None) -> UUID:
    """L05: verifica esplicita del contesto. In autocommit set_config(..., true) dura una sola istruzione."""
    cur.execute("SELECT current_setting('passo.household_id', true) AS hh")
    row = cur.fetchone()
    value = row["hh"] if isinstance(row, dict) else row[0]
    if not value:
        raise MissingHouseholdContext("contesto di famiglia assente")
    if expected is not None and UUID(value) != UUID(str(expected)):
        raise MissingHouseholdContext("contesto di famiglia inatteso")
    return UUID(value)
