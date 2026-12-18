"""Fase 2: identità Supabase, profilo, disponibilità, agenda, conflitti.

Revision ID: 0002_identity_agenda
Revises: 0001_initial
Create Date: 2026-12-18
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0002_identity_agenda"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0002_identity_agenda.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP TABLE app.commitment_distinct, ingest.conflict, app.work_item, app.availability CASCADE;"
        "ALTER TABLE app.commitment DROP COLUMN profile_id, DROP COLUMN source_id, DROP COLUMN status,"
        " DROP COLUMN merged_into, DROP COLUMN version, DROP COLUMN updated_at,"
        " DROP CONSTRAINT IF EXISTS commitment_id_household;"
        "DROP TABLE app.student_profile CASCADE;"
        "DROP FUNCTION app.resolve_member(uuid);"
    )
    # Ripristina l'identità demo dello Sprint 1 (stessa definizione di 0001).
    op.get_bind().exec_driver_sql("""
        CREATE FUNCTION app.resolve_membership(p_actor text)
        RETURNS TABLE (household_id uuid, household_label text, actor_known boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
          SELECT m.household_id, h.label, true
            FROM app.actor a
            JOIN app.member m ON m.actor_id = a.id AND m.revoked_at IS NULL
            JOIN app.household h ON h.id = m.household_id
           WHERE a.handle = p_actor
          UNION ALL
          SELECT NULL::uuid, NULL::text, true
            FROM app.actor a
           WHERE a.handle = p_actor
             AND NOT EXISTS (SELECT 1 FROM app.member m WHERE m.actor_id = a.id AND m.revoked_at IS NULL)
        $$;
        REVOKE ALL ON FUNCTION app.resolve_membership(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.resolve_membership(text) TO passo_core;
    """)
