"""CR-004 O7: «Ripeti con Passo», mappa come strumento consentito.

Revision ID: 0024_oral_map
Revises: 0023_oral_questions
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0024_oral_map"
down_revision = "0023_oral_questions"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0024_oral_map.sql")


def downgrade() -> None:
    _run("0024_oral_map.down.sql")
