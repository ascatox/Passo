"""Uscita dalla simulazione: famiglie vere (synthetic = false) create dall'adulto invitato.

Revision ID: 0014_real_household
Revises: 0013_real_documents
Create Date: 2026-12-23
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0014_real_household"
down_revision = "0013_real_documents"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0014_real_household.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP FUNCTION app.create_household(uuid, text, text); "
        "DROP FUNCTION app.resolve_member(uuid); "
        "CREATE FUNCTION app.resolve_member(p_user uuid) "
        "RETURNS TABLE (household_id uuid, household_label text, actor_handle text) "
        "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$ "
        "SELECT m.household_id, h.label, a.handle FROM app.actor a "
        "JOIN app.member m ON m.actor_id = a.id AND m.revoked_at IS NULL "
        "JOIN app.household h ON h.id = m.household_id WHERE a.id = p_user $$; "
        "REVOKE ALL ON FUNCTION app.resolve_member(uuid) FROM PUBLIC; "
        "GRANT EXECUTE ON FUNCTION app.resolve_member(uuid) TO passo_core; "
        "ALTER TABLE app.household DROP COLUMN synthetic")
