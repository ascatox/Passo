"""CR-003 I8: tentativi, aiuti usati e strumenti.

Revision ID: 0016_attempts
Revises: 0015_learning_goal
Create Date: 2026-12-23
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0016_attempts"
down_revision = "0015_learning_goal"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0016_attempts.sql")


def downgrade() -> None:
    _run("0016_attempts.down.sql")
