"""Alembic: unica autorità sulle migrazioni. URL da PASSO_MIGRATION_DATABASE_URL."""

from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine, pool


def _url() -> str:
    url = os.environ.get("PASSO_MIGRATION_DATABASE_URL", "postgresql://postgres:postgres@localhost:54322/postgres")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None, transaction_per_migration=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Modalità offline non supportata: le migrazioni usano SQL esplicito.")
run_migrations_online()
