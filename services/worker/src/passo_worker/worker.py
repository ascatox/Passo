"""passo-worker: consegna dei job, tentativi e retry.

Il worker riceve dalla coda solo un jobId. Non legge tabelle di famiglia: prende in
carico il job con una funzione circoscritta (ingest.claim_job), chiede al core i byte
autorizzati, invoca passo-ai e consegna il risultato al core. Nessuna transazione
resta aperta durante la chiamata AI. Archivia il messaggio solo dopo il commit del core.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx
import psycopg
from pydantic import ValidationError

from passo_contracts.api import CompleteResponse, SourcePayload
from passo_contracts.extraction import ExtractMeta

log = logging.getLogger("passo.worker")


class SimulatedCrash(Exception):
    """Usata dai test per interrompere il worker in un punto preciso (C8)."""


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get(
        "PASSO_WORKER_DATABASE_URL", "postgresql://passo_worker:passo_worker_local_only@localhost:54322/postgres"))
    core_internal_url: str = field(default_factory=lambda: os.environ.get("PASSO_CORE_INTERNAL_URL",
                                                                          "http://127.0.0.1:8001"))
    ai_url: str = field(default_factory=lambda: os.environ.get("PASSO_AI_URL", "http://127.0.0.1:8100"))
    service_token: str = field(default_factory=lambda: os.environ.get("PASSO_SERVICE_TOKEN", ""))
    vt_s: int = field(default_factory=lambda: int(os.environ.get("PASSO_QUEUE_VT_S", "30")))
    ai_timeout_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_AI_TIMEOUT_S", "20")))
    poll_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_WORKER_POLL_S", "1")))
    max_attempts: int = field(default_factory=lambda: int(os.environ.get("PASSO_MAX_ATTEMPTS", "3")))
    # Sweeper delle fonti (B19, §3.5): ogni ora, e all'avvio.
    sweep_interval_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_SWEEP_INTERVAL_S", "3600")))


@dataclass
class Hooks:
    after_ai_response: Callable[[str], None] = lambda job_id: None
    after_complete: Callable[[str], None] = lambda job_id: None


class Worker:
    def __init__(self, settings: Settings, core: httpx.Client, ai: httpx.Client,
                 conn: psycopg.Connection | None = None, hooks: Hooks | None = None) -> None:
        self.s = settings
        self.core = core
        self.ai = ai
        self.conn = conn
        self.hooks = hooks or Hooks()
        self.headers = {"X-Passo-Service-Token": settings.service_token}

    # --- database (solo funzioni circoscritte) ---------------------------------

    def connect(self) -> None:
        if self.conn is None or self.conn.closed:
            self.conn = psycopg.connect(self.s.database_url, autocommit=True, application_name="passo-worker")

    def ready(self) -> bool:
        try:
            self.connect()
            self.conn.execute("SELECT ingest.worker_ready()")
            return True
        except psycopg.Error:
            if self.conn is not None and not self.conn.closed:
                self.conn.close()
            return False

    def read(self, qty: int = 5) -> list[tuple[int, int, str]]:
        rows = self.conn.execute("SELECT msg_id, read_ct, job_id FROM ingest.worker_read(%s, %s)",
                                 (self.s.vt_s, qty)).fetchall()
        return [(r[0], r[1], str(r[2])) for r in rows]

    def archive(self, msg_id: int) -> None:
        self.conn.execute("SELECT ingest.worker_archive(%s)", (msg_id,))

    def delay(self, msg_id: int, seconds: int) -> None:
        self.conn.execute("SELECT ingest.worker_delay(%s, %s)", (msg_id, seconds))

    def claim(self, job_id: str) -> tuple[str, int | None, str | None]:
        row = self.conn.execute("SELECT outcome, attempt_no, token FROM ingest.claim_job(%s, %s, %s)",
                                (job_id, self.s.vt_s, self.s.max_attempts)).fetchone()
        return row[0], row[1], (str(row[2]) if row[2] else None)

    # --- ciclo -----------------------------------------------------------------

    def run_once(self) -> int:
        messages = self.read()
        for msg_id, _read_ct, job_id in messages:
            self.process(msg_id, job_id)
        return len(messages)

    def process(self, msg_id: int, job_id: str) -> str:
        outcome, attempt, token = self.claim(job_id)
        if outcome == "TERMINAL":
            # Job concluso (anche riconsegnato dopo il commit): archivia senza chiamare l'AI.
            self.archive(msg_id)
            return "archived"
        if outcome == "BUSY":
            return "busy"

        src = self.core.post(f"/internal/v1/jobs/{job_id}/source", json={"attempt": attempt, "token": token},
                             headers=self.headers)
        if src.status_code == 409:
            code = src.json().get("code")
            if code in ("JOB_CANCELLED", "CASE_INTEGRITY_FAILED"):
                self.archive(msg_id)
                return "archived"
            return "superseded"
        src.raise_for_status()
        source = SourcePayload.model_validate(src.json())

        ai_outcome, envelope, meta = self.call_ai(job_id, attempt, source)
        self.hooks.after_ai_response(job_id)

        body = {"attempt": attempt, "token": token, "outcome": ai_outcome, "envelope": envelope,
                "meta": meta.model_dump(mode="json") if meta else None}
        res = self.core.post(f"/internal/v1/jobs/{job_id}/complete", json=body, headers=self.headers)
        if res.status_code == 409:
            code = res.json().get("code")
            if code == "JOB_CANCELLED":
                self.archive(msg_id)
                return "cancelled"
            return "superseded"  # il messaggio tornerà visibile allo scadere del vt
        res.raise_for_status()
        done = CompleteResponse.model_validate(res.json())
        self.hooks.after_complete(job_id)
        if done.retry:
            self.delay(msg_id, done.retry_in_s or 1)
            return "retry"
        self.archive(msg_id)
        return done.status.value.lower()

    def call_ai(self, job_id: str, attempt: int, source: SourcePayload) -> tuple[str, dict | None, ExtractMeta | None]:
        req = {"job_id": job_id, "attempt": attempt, "received_on": source.received_on, "mime": source.mime,
               "page_count": source.page_count, "content_b64": source.content_b64}
        try:
            r = self.ai.post("/internal/v1/extract", json=req, headers=self.headers, timeout=self.s.ai_timeout_s)
        except httpx.TimeoutException:
            return "TIMEOUT", None, None
        except httpx.TransportError:
            return "AI_UNAVAILABLE", None, None
        if r.status_code == 504:
            return "TIMEOUT", None, None
        if r.status_code == 502:
            return "INVALID_RESPONSE", None, None
        if r.status_code == 429:
            return "BUDGET_EXCEEDED", None, None
        if r.status_code != 200:
            return "AI_UNAVAILABLE", None, None
        try:
            data = r.json()
            meta = ExtractMeta.model_validate(data["meta"])
            return "OK", data["result"], meta
        except (ValueError, KeyError, TypeError, ValidationError):
            return "INVALID_RESPONSE", None, None

    def sweep(self) -> dict:
        """Prenotazioni di caricamento scadute, oggetti rimasti di fonti eliminate, job su fonti eliminate.
        Lo fa il core (unico a scrivere e a vedere i file): il worker gli dà solo il ritmo."""
        r = self.core.post("/internal/v1/sweep", headers=self.headers)
        r.raise_for_status()
        return r.json()

    def run_forever(self) -> None:
        log.info("worker avviato (vt=%ss)", self.s.vt_s)
        waiting_logged = False
        next_sweep = 0.0
        while True:
            if time.monotonic() >= next_sweep:
                try:
                    self.sweep()
                    next_sweep = time.monotonic() + self.s.sweep_interval_s
                except httpx.HTTPError as exc:
                    log.warning("sweeper non riuscito: %s", type(exc).__name__)
                    next_sweep = time.monotonic() + 30
            if not self.ready():
                if not waiting_logged:
                    log.info("in attesa delle migrazioni: nessun job elaborato")
                    waiting_logged = True
                time.sleep(2)
                continue
            waiting_logged = False
            try:
                if self.run_once() == 0:
                    time.sleep(self.s.poll_s)
            except (httpx.HTTPError, psycopg.Error) as exc:
                log.warning("errore temporaneo: %s", type(exc).__name__)
                time.sleep(self.s.poll_s)
