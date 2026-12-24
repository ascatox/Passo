"""CR-004 O1: «Ripeti con Passo», prove, turni e segmenti di testo.

Revision ID: 0019_oral
Revises: 0018_training
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0019_oral"
down_revision = "0018_training"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0019_oral.sql")


def downgrade() -> None:
    _run("0019_oral.down.sql")
