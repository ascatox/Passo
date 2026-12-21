"""CR-002 I3.2: inserimento manuale reale (attività modificabili ed eliminabili).

Revision ID: 0010_activities
Revises: 0009_capture
Create Date: 2026-12-21
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0010_activities"
down_revision = "0009_capture"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0010_activities.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    # Il ritorno indietro si rifiuta se esistono attività eliminate o con data da comunicare: lo schema precedente
    # non sa rappresentarle e cancellarle in silenzio perderebbe dati della famiglia.
    op.get_bind().exec_driver_sql(
        "REVOKE DELETE ON app.work_item FROM passo_core; "
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM app.commitment WHERE due_kind = 'UNKNOWN' OR status = 'DELETED') "
        "THEN RAISE EXCEPTION 'attività con data da comunicare o eliminate: rimuoverle prima del downgrade'; "
        "END IF; END $$; "
        "ALTER TABLE app.commitment DROP CONSTRAINT commitment_deleted_consistent, "
        "DROP CONSTRAINT commitment_status_check, DROP CONSTRAINT commitment_variant_kind, "
        "DROP CONSTRAINT commitment_due_kind_check, "
        "DROP COLUMN deleted_at, DROP COLUMN notes, DROP COLUMN estimate_min, DROP COLUMN topic, DROP COLUMN variant; "
        "ALTER TABLE app.commitment ADD CONSTRAINT commitment_status_check CHECK (status IN ('ACTIVE', 'MERGED')), "
        "ADD CONSTRAINT commitment_due_kind_check CHECK (due_kind IN ('KNOWN', 'NONE'))")
