"""CR-004 O5: «Ripeti con Passo», domande e indizi.

Revision ID: 0023_oral_questions
Revises: 0022_oral_review
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0023_oral_questions"
down_revision = "0022_oral_review"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0023_oral_questions.sql")


def downgrade() -> None:
    _run("0023_oral_questions.down.sql")
