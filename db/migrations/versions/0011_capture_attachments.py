"""CR-002 I3.4: allegati nei messaggi dell'acquisizione (solo metadati, mai i file).

Revision ID: 0011_capture_attachments
Revises: 0010_activities
Create Date: 2026-12-21
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0011_capture_attachments"
down_revision = "0010_activities"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0011_capture_attachments.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    # Un messaggio fatto solo di allegati non ha testo: lo schema precedente non sa rappresentarlo.
    op.get_bind().exec_driver_sql(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM ingest.capture_message WHERE length(text) = 0) "
        "THEN RAISE EXCEPTION 'messaggi fatti solo di allegati: rimuoverli prima del downgrade'; END IF; END $$; "
        "ALTER TABLE ingest.capture_message DROP CONSTRAINT capture_message_attachments_max, "
        "DROP CONSTRAINT capture_message_not_empty, DROP CONSTRAINT capture_message_text_check, "
        "DROP COLUMN attachments; "
        "ALTER TABLE ingest.capture_message ADD CONSTRAINT capture_message_text_check "
        "CHECK (length(text) BETWEEN 1 AND 4000)")
