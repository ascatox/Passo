"""Fase 3: piani del giorno e blocchi con stato effettivo.

Revision ID: 0003_planning
Revises: 0002_identity_agenda
Create Date: 2026-12-18
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0003_planning"
down_revision = "0002_identity_agenda"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0003_planning.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql("DROP TABLE app.plan_block, app.plan CASCADE;")
