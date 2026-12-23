"""CR-003 I9: regole di adattamento e prova iniziale.

Revision ID: 0017_adaptation
Revises: 0016_attempts
Create Date: 2026-12-23
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0017_adaptation"
down_revision = "0016_attempts"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0017_adaptation.sql")


def downgrade() -> None:
    _run("0017_adaptation.down.sql")
