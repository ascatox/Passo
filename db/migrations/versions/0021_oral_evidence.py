"""CR-004 O3: «Ripeti con Passo», prove del confronto con il materiale.

Revision ID: 0021_oral_evidence
Revises: 0020_oral_concepts
Create Date: 2026-12-24
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0021_oral_evidence"
down_revision = "0020_oral_concepts"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _run(name: str) -> None:
    op.get_bind().exec_driver_sql((SQL_DIR / name).read_text(encoding="utf-8").replace("%", "%%"))


def upgrade() -> None:
    _run("0021_oral_evidence.sql")


def downgrade() -> None:
    _run("0021_oral_evidence.down.sql")
