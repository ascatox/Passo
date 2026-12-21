"""Infrastruttura dei test di integrazione: database effimero, servizi in-process, worker pilotabile.

Richiede PostgreSQL con pgmq (immagine supabase/postgres di compose.yaml):
    PASSO_TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:54322/postgres
Il database `passo_test` viene ricreato da zero e migrato con Alembic a ogni sessione.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from passo_ai.app import create_app as create_ai_app
from passo_ai.replay import ReplayAdapter, Scenario
from passo_core.app import create_internal_app, create_public_app
from passo_core.db import Database
from passo_core.hints import HintHooks
from passo_core.settings import Settings
from passo_db import reset as reset_mod
from passo_db import seed as seed_mod
from passo_worker.worker import Hooks, Worker
from passo_worker.worker import Settings as WorkerSettings

ROOT = Path(__file__).resolve().parents[2]
SYN = ROOT / "synthetic"
MAT = SYN / "materials"
SOURCE_CANARY = "CANARIO-FONTE-5K9"  # nella pagina 2 della scheda sintetica: deve sparire con la fonte
SERVICE_TOKEN = "test-service-token-0123456789"
URL_SECRET = "test-url-signing-secret-0123456789abcdef"
JWT_SECRET = "test-auth-jwt-secret-0123456789abcdef"  # segreto di Supabase Auth nei test (HS256)
AUTH_ISSUER = "passo-local-auth"
ACTOR_IDS = {"profilo-a": "00000000-0000-4000-8000-0000000000a1", "profilo-b": "00000000-0000-4000-8000-0000000000b1"}
PROFILE_A = "00000000-0000-4000-8000-0000000000c1"
PROFILE_B = "00000000-0000-4000-8000-0000000000c2"
CANARY = "CANARY-PASSO-7Q2"
CASE_A = "case_7f3a"
CASE_B = "case_c21b"
CASE_A2 = "case_9d4e"  # Esempio A bis: stessa verifica di A con un'altra data (T09)
TEST_DB = "passo_test"


def _with_db(url: str, dbname: str, user: str | None = None, password: str | None = None) -> str:
    u = urlparse(url)
    netloc = u.netloc
    if user is not None:
        host = netloc.split("@", 1)[-1]
        netloc = f"{user}:{password}@{host}"
    return urlunparse(u._replace(path=f"/{dbname}", netloc=netloc))


@pytest.fixture(scope="session")
def admin_url() -> str:
    return os.environ.get("PASSO_TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:54322/postgres")


@pytest.fixture(scope="session")
def owner_dsn(admin_url: str) -> str:
    try:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=3) as conn:
            conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
            conn.execute(f"CREATE DATABASE {TEST_DB}")
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL di test non raggiungibile (make db-up, PASSO_TEST_DATABASE_URL)")
    dsn = _with_db(admin_url, TEST_DB)
    env = {**os.environ, "PASSO_MIGRATION_DATABASE_URL": dsn}
    subprocess.run([sys.executable, "-m", "alembic", "-c", str(ROOT / "db" / "alembic.ini"), "upgrade", "head"],
                   check=True, env=env, cwd=ROOT)
    seed_mod.seed(dsn)
    return dsn


@pytest.fixture(scope="session")
def core_dsn(owner_dsn: str) -> str:
    return _with_db(owner_dsn, TEST_DB, "passo_core", os.environ.get("PASSO_CORE_DB_PASSWORD",
                                                                     "passo_core_local_only"))


@pytest.fixture(scope="session")
def worker_dsn(owner_dsn: str) -> str:
    return _with_db(owner_dsn, TEST_DB, "passo_worker", os.environ.get("PASSO_WORKER_DB_PASSWORD",
                                                                       "passo_worker_local_only"))


@pytest.fixture(scope="session")
def core_settings(core_dsn: str, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    return Settings(env="test", database_url=core_dsn, synthetic_dir=SYN, auth_jwt_secret=JWT_SECRET,
                    service_token=SERVICE_TOKEN, job_deadline_s=80, retry_base_s=1, max_attempts=3,
                    blob_dir=tmp_path_factory.mktemp("blobs"), url_signing_secret=URL_SECRET)


@pytest.fixture(scope="session")
def db(core_settings: Settings) -> Iterator[Database]:
    database = Database(core_settings.database_url)
    database.pool.open(wait=True, timeout=10)
    yield database
    database.close()


@pytest.fixture(autouse=True)
def clean(request: pytest.FixtureRequest) -> None:
    if "owner_dsn" not in request.fixturenames:
        return
    dsn = request.getfixturevalue("owner_dsn")
    for slug in ("fam-1", "fam-2"):
        reset_mod.reset(slug, dsn)
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("SELECT pgmq.purge_queue('import_jobs')")
        conn.execute("DELETE FROM pgmq.a_import_jobs")
        conn.execute("UPDATE app.member SET revoked_at = NULL")
        conn.execute("DELETE FROM app.availability")
        conn.execute("UPDATE app.student_profile SET block_minutes = 25, break_minutes = 5, text_size = 'NORMAL', "
                     "show_timer = true, show_progress = true, version = 1, availability_version = 1, "
                     "pin_hash = NULL, pin_failures = 0, pin_locked_until = NULL, "
                     "alias = CASE id WHEN %s THEN 'Profilo A' ELSE 'Profilo B' END", (PROFILE_A,))


def owner_query(owner_dsn: str, sql: str, params: tuple = ()) -> list[tuple]:
    with psycopg.connect(owner_dsn, autocommit=True) as conn:
        return conn.execute(sql, params).fetchall()


@dataclass
class Stack:
    settings: Settings
    api: TestClient
    internal: TestClient
    ai: TestClient
    adapter: ReplayAdapter
    scenario_file: Path
    worker: Worker
    owner_dsn: str
    hint_hooks: HintHooks

    def login(self, actor: str = "profilo-a") -> dict[str, str]:
        """Access token con la stessa forma di quelli di Supabase Auth locale (vedi supabase_token)."""
        return {"Authorization": f"Bearer {supabase_token(ACTOR_IDS[actor])}"}

    def scenario(self, text: str) -> None:
        self.scenario_file.write_text(text, encoding="utf-8")

    def start_import(self, headers: dict, case_id: str = CASE_A, key: str | None = None,
                     trial_id: str | None = None):
        body = {"caseId": case_id}
        if trial_id:
            body["trialId"] = trial_id
        return self.api.post("/v1/imports", json=body, headers={**headers, "Idempotency-Key": key or new_key()})

    def drain(self, headers: dict, import_id: str, timeout: float = 20) -> dict:
        """Esegue il worker finché il job non è terminale."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.worker.run_once()
            view = self.api.get(f"/v1/imports/{import_id}", headers=headers).json()
            if view["status"] in ("READY", "FAILED", "CANCELLED"):
                return view
            time.sleep(0.2)
        raise AssertionError("job non terminato in tempo")

    def upload(self, headers: dict, name: str = "scheda-dinamica.pdf", *, data: bytes | None = None,
               mime: str | None = None) -> dict:
        """Caricamento in tre passi di un materiale sintetico (o di byte diversi, per i test di rifiuto)."""
        real = (MAT / name).read_bytes()
        mime = mime or ("application/pdf" if name.endswith(".pdf") else "image/png")
        ticket = self.api.post("/v1/sources/uploads", headers={**headers, "Idempotency-Key": new_key()},
                               json={"mime": mime, "size": len(real), "sha256": hashlib.sha256(real).hexdigest()})
        assert ticket.status_code in (200, 201), ticket.text
        t = ticket.json()
        if t["uploadUrl"]:
            put = self.api.put(t["uploadUrl"], content=real if data is None else data)
            assert put.status_code == 204, put.text
            done = self.api.post(f"/v1/sources/{t['source']['id']}/complete", headers=headers)
            return done.json() | {"_status": done.status_code}
        return t["source"] | {"_status": 200}

    def session(self, headers: dict, exercise: str = "fis-newton-01", sources: list[str] | None = None,
                **extra) -> dict:
        me = self.api.get("/v1/me", headers=headers).json()
        s = self.api.post("/v1/sessions", headers={**headers, "Idempotency-Key": new_key()},
                          json={"profileId": me["profiles"][0]["id"], "exerciseId": exercise, **extra})
        assert s.status_code == 201, s.text
        if sources is not None:
            r = self.api.put(f"/v1/sessions/{s.json()['id']}/sources", headers=headers, json={"sourceIds": sources})
            assert r.status_code == 200, r.text
            return r.json()
        return s.json()

    def hint(self, headers: dict, session_id: str, step: str = "dati", request_id: str | None = None):
        return self.api.post(f"/v1/sessions/{session_id}/help", headers=headers,
                             json={"requestId": request_id or str(uuid.uuid4()), "stepId": step})

    def queue_counts(self) -> tuple[int, int]:
        q = owner_query(self.owner_dsn, "SELECT count(*) FROM pgmq.q_import_jobs")[0][0]
        a = owner_query(self.owner_dsn, "SELECT count(*) FROM pgmq.a_import_jobs")[0][0]
        return q, a


def supabase_token(sub: str | None, *, secret: str = JWT_SECRET, ttl: int = 3600, **claims) -> str:
    """Token come lo emette GoTrue: HS256, aud authenticated, role authenticated, iss configurato."""
    now = int(time.time())
    payload = {"aud": "authenticated", "iss": AUTH_ISSUER, "role": "authenticated", "iat": now, "exp": now + ttl,
               "session_id": str(uuid.uuid4()), "aal": "aal1"}
    if sub is not None:
        payload["sub"] = sub
    payload.update(claims)
    return jwt.encode({k: v for k, v in payload.items() if v is not None}, secret, algorithm="HS256")


def new_key() -> str:
    return f"k-{uuid.uuid4()}"


@pytest.fixture
def stack(owner_dsn: str, core_settings: Settings, db: Database, worker_dsn: str, tmp_path: Path) -> Iterator[Stack]:
    for child in core_settings.blob_dir.iterdir():  # BlobStore locale: vuoto all'inizio di ogni test
        shutil.rmtree(child)
    scenario_file = tmp_path / "replay-scenario.txt"
    adapter = ReplayAdapter(SYN, Scenario(scenario_file, enabled=True))
    ai = TestClient(create_ai_app(adapter, SERVICE_TOKEN))
    hint_hooks = HintHooks()
    api = TestClient(create_public_app(core_settings, db, ai=ai, hint_hooks=hint_hooks))
    internal = TestClient(create_internal_app(core_settings, db))
    ws = WorkerSettings(database_url=worker_dsn, service_token=SERVICE_TOKEN, vt_s=2, ai_timeout_s=5, poll_s=0.1)
    conn = psycopg.connect(worker_dsn, autocommit=True)
    worker = Worker(ws, internal, ai, conn, Hooks())
    yield Stack(core_settings, api, internal, ai, adapter, scenario_file, worker, owner_dsn, hint_hooks)
    conn.close()


@pytest.fixture
def make_stack(stack: Stack, db: Database):
    """Stack con impostazioni del core diverse (es. cartella sintetica alterata)."""

    def _make(**overrides) -> Stack:
        s = replace(stack.settings, **overrides)
        return replace(stack, settings=s, api=TestClient(create_public_app(s, db, ai=stack.ai,
                                                                           hint_hooks=stack.hint_hooks)),
                       internal=TestClient(create_internal_app(s, db)))

    return _make


@pytest.fixture
def all_logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.DEBUG)
    return caplog
