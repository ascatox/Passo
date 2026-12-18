"""Fase 4: sessioni di studio, eventi (anche offline), note e riepiloghi.

Revision ID: 0004_study
Revises: 0003_planning
Create Date: 2026-12-18
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0004_study"
down_revision = "0003_planning"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0004_study.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql("DROP TABLE app.summary, app.note, app.session_event, app.study_session CASCADE;")
