"""CR-003 I7: obiettivo di apprendimento del profilo.

Revision ID: 0015_learning_goal
Revises: 0014_real_household
Create Date: 2026-12-23
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0015_learning_goal"
down_revision = "0014_real_household"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0015_learning_goal.sql")


def downgrade() -> None:
    _run("0015_learning_goal.down.sql")
