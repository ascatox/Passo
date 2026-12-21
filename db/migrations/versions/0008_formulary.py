"""Fase 7a: B20 formulario generato in bozza con approvazione.

Revision ID: 0008_formulary
Revises: 0007_pin
Create Date: 2026-12-21
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0008_formulary"
down_revision = "0007_pin"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0008_formulary.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP TABLE app.formulary_entry; DROP TABLE app.formulary; "
        "ALTER TABLE lab.ai_usage DROP CONSTRAINT ai_usage_operation_check; "
        "ALTER TABLE lab.ai_usage ADD CONSTRAINT ai_usage_operation_check CHECK (operation IN ('HINT'))")
