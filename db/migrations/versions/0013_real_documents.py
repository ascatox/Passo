"""Fase 7b: documenti veri con consenso, scadenza e cancellazione di tutti i dati.

Revision ID: 0013_real_documents
Revises: 0012_book_session
Create Date: 2026-12-22
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0013_real_documents"
down_revision = "0012_book_session"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0013_real_documents.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP FUNCTION app.erase_household_data(); "
        "DELETE FROM ingest.source WHERE catalog_id IS NULL; "
        "DROP INDEX ingest.source_expiring; "
        "ALTER TABLE ingest.source DROP CONSTRAINT source_real_expires, DROP CONSTRAINT source_real_is_upload, "
        "DROP COLUMN expires_at, ALTER COLUMN catalog_id SET NOT NULL; "
        "DROP TABLE app.document_consent")
