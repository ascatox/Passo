"""CR-004 O8: «Ripeti con Passo», memoria tra le prove, ripasso in agenda e condivisione.

Revision ID: 0025_oral_memory
Revises: 0024_oral_map
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0025_oral_memory"
down_revision = "0024_oral_map"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0025_oral_memory.sql")


def downgrade() -> None:
    _run("0025_oral_memory.down.sql")
