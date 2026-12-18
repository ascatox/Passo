"""Fase 5: fonti caricate, pagine, ricerca testuale, indizi con fonte, cancellazione completa.

Revision ID: 0005_sources
Revises: 0004_study
Create Date: 2026-12-18
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0005_sources"
down_revision = "0004_study"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0005_sources.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP FUNCTION ingest.sweep_candidates(int), ingest.blob_is_live(uuid, uuid);"
        "DROP TABLE lab.ai_usage, app.help_event, app.session_source, search.chunk, ingest.source_page CASCADE;"
        "DROP SCHEMA search;"
        "ALTER TABLE app.commitment DROP COLUMN source_deleted_at;"
        "ALTER TABLE app.note DROP COLUMN source_ids; ALTER TABLE app.study_session DROP COLUMN revision;"
        "DELETE FROM ingest.source WHERE status <> 'READY';"
        "DROP INDEX ingest.source_one_live_per_hash;"
        "ALTER TABLE ingest.source DROP CONSTRAINT source_deleted_is_empty, DROP COLUMN origin, DROP COLUMN status,"
        " DROP COLUMN label, DROP COLUMN mime, DROP COLUMN size_bytes, DROP COLUMN page_count,"
        " DROP COLUMN reject_code, DROP COLUMN upload_expires_at, DROP COLUMN ready_at, DROP COLUMN deleted_at,"
        " DROP COLUMN blob_state, ADD CONSTRAINT source_household_id_sha256_key UNIQUE (household_id, sha256);"
        "DELETE FROM lab.synthetic_catalog WHERE purpose = 'MATERIAL';"
        "ALTER TABLE lab.synthetic_catalog DROP CONSTRAINT synthetic_catalog_purpose_fields,"
        " DROP COLUMN purpose, DROP COLUMN printed_from, DROP COLUMN subject, DROP COLUMN size_bytes;"
    )
