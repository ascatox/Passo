"""CR-003 I10: allenamento 3-8-4 dentro Oggi.

Revision ID: 0018_training
Revises: 0017_adaptation
Create Date: 2026-12-23
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0018_training"
down_revision = "0017_adaptation"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0018_training.sql")


def downgrade() -> None:
    _run("0018_training.down.sql")
