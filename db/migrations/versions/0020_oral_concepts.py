"""CR-004 O2: «Ripeti con Passo», pagine scelte e griglia dei concetti.

Revision ID: 0020_oral_concepts
Revises: 0019_oral
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0020_oral_concepts"
down_revision = "0019_oral"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0020_oral_concepts.sql")


def downgrade() -> None:
    _run("0020_oral_concepts.down.sql")
