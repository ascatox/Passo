"""Schema iniziale: app, ingest, lab, ruoli runtime, RLS, pgmq.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-18
"""

from __future__ import annotations

import os
from pathlib import Path

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0001_initial.sql"
PGMQ_SQL = SQL.parent / "vendor" / "pgmq-1.5.1.sql"


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _install_pgmq(bind) -> None:
    """Estensione dove c'è (Supabase, immagine locale). Neon non la offre: stesse funzioni e tabelle dallo script
    SQL ufficiale, nello schema `pgmq` di proprietà del ruolo di migrazione."""
    offered = bind.exec_driver_sql("SELECT 1 FROM pg_available_extensions WHERE name = 'pgmq'").first()
    if offered:
        bind.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pgmq")
    elif bind.exec_driver_sql("SELECT to_regclass('pgmq.meta')").scalar() is None:
        bind.exec_driver_sql(PGMQ_SQL.read_text(encoding="utf-8").replace("%", "%%"))
        bind.exec_driver_sql("REVOKE ALL ON SCHEMA pgmq FROM PUBLIC")
        bind.exec_driver_sql("REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA pgmq FROM PUBLIC")
    # Lo script di estensione di pgmq lascia search_path vuoto nella sessione: lo ripristiniamo.
    bind.exec_driver_sql("RESET search_path")


def upgrade() -> None:
    bind = op.get_bind()
    _install_pgmq(bind)
    # Lo script contiene %ROWTYPE: il driver richiede di raddoppiare i simboli di percentuale.
    bind.exec_driver_sql(SQL.read_text(encoding="utf-8").replace("%", "%%"))
    # Password dei ruoli runtime: solo da ambiente, mai nel codice di produzione.
    for role, env in (("passo_core", "PASSO_CORE_DB_PASSWORD"), ("passo_worker", "PASSO_WORKER_DB_PASSWORD")):
        password = os.environ.get(env, "")
        if not password:
            # Fuori dal locale (staging, B22) niente password predefinita: la migrazione si ferma.
            if os.environ.get("PASSO_ENV", "local") not in {"local", "test"}:
                raise RuntimeError(f"{env} mancante: obbligatoria fuori dal locale")
            password = f"{role}_local_only"
        elif len(password) < 24 and os.environ.get("PASSO_ENV", "local") not in {"local", "test"}:
            raise RuntimeError(f"{env} troppo corta: almeno 24 caratteri fuori dal locale")
        bind.exec_driver_sql(f"ALTER ROLE {role} PASSWORD {_literal(password)}")


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(
        "SELECT pgmq.drop_queue('import_jobs');"
        "DROP SCHEMA IF EXISTS app, ingest, lab CASCADE;"
    )
