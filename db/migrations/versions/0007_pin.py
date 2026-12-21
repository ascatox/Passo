"""Fase 7a: PIN del dispositivo condiviso per note private e domande.

Revision ID: 0007_pin
Revises: 0006_ai_spend
Create Date: 2026-12-21
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0007_pin"
down_revision = "0006_ai_spend"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0007_pin.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE app.student_profile DROP COLUMN pin_hash, DROP COLUMN pin_failures, "
        "DROP COLUMN pin_locked_until")
