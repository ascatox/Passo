"""Piano UX I4: sessioni sul libro (passaggi dai dati confermati dell'impegno).

Revision ID: 0012_book_session
Revises: 0011_capture_attachments
Create Date: 2026-12-21
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0012_book_session"
down_revision = "0011_capture_attachments"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0012_book_session.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "REVOKE DELETE ON app.study_session FROM passo_core; "
        "DELETE FROM app.study_session WHERE book IS NOT NULL; "
        "ALTER TABLE app.study_session DROP CONSTRAINT study_session_book_plan_check, "
        "DROP CONSTRAINT study_session_book_check, DROP COLUMN book, DROP COLUMN commitment_id")
