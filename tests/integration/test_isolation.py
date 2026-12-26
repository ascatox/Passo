"""C8 · TI07, permessi di default (S1-09), contesto esplicito (L05), 404 tra famiglie."""

from __future__ import annotations

import psycopg
import pytest
from psycopg.rows import dict_row

from passo_core.db import MissingHouseholdContext, assert_household_context, enter_household

from .conftest import CASE_A, Stack, new_key, owner_query

FAM1 = "00000000-0000-4000-8000-0000000000f1"
FAM2 = "00000000-0000-4000-8000-0000000000f2"


def _insert_trial(cur, household: str) -> None:
    cur.execute("INSERT INTO lab.import_trial (household_id, catalog_id, method, mode, order_index) "
                "VALUES (%s, %s, 'MANUAL', 'MANUAL', 1)", (household, CASE_A))


def test_ti07_same_connection_commit_and_rollback(core_dsn: str) -> None:
    """Un collegamento fisico usato in sequenza da due famiglie: ognuna vede solo le proprie righe."""
    with psycopg.connect(core_dsn, row_factory=dict_row) as conn:
        pid = conn.info.backend_pid
        with conn.transaction(), conn.cursor() as cur:
            enter_household(cur, FAM1)
            _insert_trial(cur, FAM1)
        with conn.transaction(), conn.cursor() as cur:
            enter_household(cur, FAM2)
            _insert_trial(cur, FAM2)
            _insert_trial(cur, FAM2)
        # rollback esplicito: il contesto non sopravvive
        try:
            with conn.transaction(), conn.cursor() as cur:
                enter_household(cur, FAM1)
                _insert_trial(cur, FAM1)
                raise RuntimeError("rollback")
        except RuntimeError:
            pass
        with conn.transaction(), conn.cursor() as cur:
            enter_household(cur, FAM1)
            cur.execute("SELECT household_id::text AS h FROM lab.import_trial")
            assert {r["h"] for r in cur.fetchall()} == {FAM1}
            cur.execute("SELECT count(*) AS n FROM lab.import_trial")
            assert cur.fetchone()["n"] == 1
        with conn.transaction(), conn.cursor() as cur:
            enter_household(cur, FAM2)
            cur.execute("SELECT count(*) AS n FROM lab.import_trial")
            assert cur.fetchone()["n"] == 2
        # senza contesto: nessuna riga e nessuna scrittura
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM lab.import_trial")
            assert cur.fetchone()["n"] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction(), conn.cursor() as cur:
            _insert_trial(cur, FAM1)
        assert conn.info.backend_pid == pid


def test_context_cannot_target_other_household(core_dsn: str) -> None:
    with psycopg.connect(core_dsn) as conn, conn.transaction(), conn.cursor() as cur:
        enter_household(cur, FAM1)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            _insert_trial(cur, FAM2)


def test_l05_autocommit_session_raises_explicitly(core_dsn: str) -> None:
    with psycopg.connect(core_dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT set_config('passo.household_id', %s, true)", (FAM1,))
        with pytest.raises(MissingHouseholdContext):
            assert_household_context(cur)


def test_core_role_cannot_read_identity_tables(core_dsn: str) -> None:
    with psycopg.connect(core_dsn) as conn:
        for table in ("app.member", "app.actor", "app.household", "pgmq.q_import_jobs"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute(f"SELECT * FROM {table}")


def test_worker_role_has_no_table_access(worker_dsn: str) -> None:
    with psycopg.connect(worker_dsn) as conn:
        for table in ("ingest.import_job", "ingest.draft", "ingest.source", "pgmq.q_import_jobs"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute(f"SELECT * FROM {table}")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("SELECT * FROM app.resolve_member('00000000-0000-4000-8000-0000000000a1')")


def test_runtime_roles_do_not_bypass_rls(owner_dsn: str) -> None:
    rows = owner_query(owner_dsn, "SELECT rolname, rolbypassrls, rolsuper FROM pg_roles "
                                  "WHERE rolname IN ('passo_core', 'passo_worker')")
    assert len(rows) == 2 and all(not r[1] and not r[2] for r in rows)
    owners = owner_query(owner_dsn, "SELECT DISTINCT tableowner FROM pg_tables "
                                    "WHERE schemaname IN ('app', 'ingest', 'lab', 'search')")
    assert {o[0] for o in owners}.isdisjoint({"passo_core", "passo_worker"})
    forced = owner_query(owner_dsn, "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                                    "WHERE n.nspname IN ('app', 'ingest', 'lab', 'search') AND c.relkind = 'r' "
                                    "AND NOT (c.relrowsecurity AND c.relforcerowsecurity) "
                                    "AND c.relname <> 'synthetic_catalog'")
    assert forced == []


def test_s1_09_default_privileges(owner_dsn: str) -> None:
    """Nessun oggetto di app, ingest, lab, search è accessibile a PUBLIC, anon o authenticated.

    Su un Postgres senza i ruoli di Supabase (Neon) resta il controllo su PUBLIC."""
    leaks = owner_query(owner_dsn, """
        WITH roles(r) AS (SELECT rolname::text FROM pg_roles WHERE rolname IN ('anon', 'authenticated')
                          UNION ALL SELECT 'public_probe')
        SELECT 'table', n.nspname || '.' || c.relname, r FROM pg_class c
          JOIN pg_namespace n ON n.oid = c.relnamespace, roles
         WHERE n.nspname IN ('app', 'ingest', 'lab', 'search') AND c.relkind IN ('r', 'v', 'S')
           AND r <> 'public_probe'
           AND (has_table_privilege(r, c.oid, 'SELECT') OR has_table_privilege(r, c.oid, 'INSERT')
                OR has_table_privilege(r, c.oid, 'UPDATE') OR has_table_privilege(r, c.oid, 'DELETE'))
        UNION ALL
        SELECT 'function', p.oid::regprocedure::text, r FROM pg_proc p
          JOIN pg_namespace n ON n.oid = p.pronamespace, roles
         WHERE n.nspname IN ('app', 'ingest', 'lab', 'search') AND r <> 'public_probe'
           AND has_function_privilege(r, p.oid, 'EXECUTE')
        UNION ALL
        SELECT 'function-public', p.oid::regprocedure::text, 'PUBLIC' FROM pg_proc p
          JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname IN ('app', 'ingest', 'lab', 'search')
           AND EXISTS (SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                        WHERE a.grantee = 0 AND a.privilege_type = 'EXECUTE')
        UNION ALL
        SELECT 'schema', nspname, r FROM pg_namespace, roles
         WHERE nspname IN ('app', 'ingest', 'lab', 'search') AND r <> 'public_probe' AND has_schema_privilege(r, oid, 'USAGE')
    """)
    assert leaks == []


def test_other_household_gets_404(stack: Stack) -> None:
    a, b = stack.login("profilo-a"), stack.login("profilo-b")
    imp = stack.start_import(a).json()
    view = stack.drain(a, imp["id"])
    draft = view["drafts"][0]
    assert stack.api.get(f"/v1/imports/{imp['id']}", headers=b).status_code == 404
    assert stack.api.get(f"/v1/drafts/{draft['id']}", headers=b).status_code == 404
    r = stack.api.post(f"/v1/drafts/{draft['id']}/confirm",
                       headers={**b, "Idempotency-Key": new_key(), "If-Match": str(draft["version"])})
    assert r.status_code == 404
    assert stack.api.delete(f"/v1/imports/{imp['id']}", headers=b).status_code == 404
    assert stack.api.get("/v1/drafts", headers=b).json() == []
