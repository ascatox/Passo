"""CR-004 O4: «Ripeti con Passo», contestazione ed esiti conservati.

Revision ID: 0022_oral_review
Revises: 0021_oral_evidence
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0022_oral_review"
down_revision = "0021_oral_evidence"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0022_oral_review.sql")


def downgrade() -> None:
    _run("0022_oral_review.down.sql")
