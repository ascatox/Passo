"""CR-004 O9: trascrizione con un modello esterno, scelto dalla famiglia.

Revision ID: 0026_oral_stt
Revises: 0025_oral_memory
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0026_oral_stt"
down_revision = "0025_oral_memory"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0026_oral_stt.sql")


def downgrade() -> None:
    _run("0026_oral_stt.down.sql")
