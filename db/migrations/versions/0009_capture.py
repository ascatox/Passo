"""CR-001: acquisizione conversazionale (aggiungere i compiti in linguaggio naturale).

Revision ID: 0009_capture
Revises: 0008_formulary
Create Date: 2026-12-21
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0009_capture"
down_revision = "0008_formulary"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0009_capture.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DELETE FROM ingest.draft WHERE origin = 'CAPTURE'; "
        "DROP INDEX ingest.draft_capture_item; "
        "ALTER TABLE ingest.draft DROP CONSTRAINT draft_capture_fk, DROP COLUMN capture_id, DROP COLUMN capture_item; "
        "ALTER TABLE ingest.draft DROP CONSTRAINT draft_origin_check; "
        "ALTER TABLE ingest.draft ADD CONSTRAINT draft_origin_check CHECK (origin IN ('AI', 'MANUAL')); "
        "DROP TABLE ingest.capture_message; DROP TABLE ingest.capture; "
        "DELETE FROM lab.ai_usage WHERE operation = 'CAPTURE'; "
        "ALTER TABLE lab.ai_usage DROP CONSTRAINT ai_usage_operation_check; "
        "ALTER TABLE lab.ai_usage ADD CONSTRAINT ai_usage_operation_check CHECK (operation IN ('HINT', 'FORMULARY'))")
