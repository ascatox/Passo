"""Fase 6b: registro della spesa AI nel database, ruolo passo_ai.

Revision ID: 0006_ai_spend
Revises: 0005_sources
Create Date: 2026-12-21
"""

from __future__ import annotations

import os
from pathlib import Path

from alembic import op

revision = "0006_ai_spend"
down_revision = "0005_sources"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0006_ai_spend.sql"


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))
    local = os.environ.get("PASSO_ENV", "local") in {"local", "test"}
    password = os.environ.get("PASSO_AI_DB_PASSWORD", "")
    if not password:
        if not local:
            raise RuntimeError("PASSO_AI_DB_PASSWORD mancante: obbligatoria fuori dal locale")
        password = "passo_ai_local_only"  # noqa: S105 (solo locale)
    elif len(password) < 24 and not local:
        raise RuntimeError("PASSO_AI_DB_PASSWORD troppo corta: almeno 24 caratteri fuori dal locale")
    bind.exec_driver_sql(f"ALTER ROLE passo_ai PASSWORD {_literal(password)}")


def downgrade() -> None:
    op.get_bind().exec_driver_sql("DROP SCHEMA ai CASCADE; DROP ROLE IF EXISTS passo_ai;")
