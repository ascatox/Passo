"""Import da catalogo: creazione e accodamento atomici, stato in sola lettura, annullamento."""

from __future__ import annotations

import logging
from datetime import timedelta
from uuid import UUID

import psycopg

from passo_contracts.api import ImportView
from passo_contracts.errors import ErrorCode

from . import drafts as drafts_mod
from .catalog import get_case, verified_bytes
from .errors import ApiError
from .settings import Settings

log = logging.getLogger("passo.core.imports")

ACTIVE = ("QUEUED", "RUNNING")


def view(cur: psycopg.Cursor, job_id: UUID, *, preexisting: bool = False) -> ImportView:
    cur.execute(
        "SELECT j.*, s.catalog_id, (now() > j.deadline_at) AS past_deadline, "
        "(SELECT count(*) FROM ingest.job_attempt a WHERE a.job_id = j.id) AS attempts "
        "FROM ingest.import_job j JOIN ingest.source s ON s.id = j.source_id WHERE j.id = %s",
        (job_id,),
    )
    j = cur.fetchone()
    if j is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    rows = drafts_mod.list_rows(cur, job_id=job_id)
    return ImportView(
        id=j["id"], case_id=j["catalog_id"], status=j["status"], error_code=j["error_code"],
        attempts=j["attempts"], previous_job_id=j["previous_job_id"], preexisting=preexisting,
        overdue=j["status"] in ACTIVE and j["past_deadline"], deadline_at=j["deadline_at"],
        created_at=j["created_at"], drafts=[drafts_mod.to_view(r) for r in rows],
    )


def create(cur: psycopg.Cursor, settings: Settings, household_id: UUID, case_id: str, trial_id: UUID | None,
           key: str, fingerprint: str) -> tuple[int, ImportView]:
    """Regola per fonte (S1-02): attivo -> 202 stesso job; READY -> 200 esistente; FAILED/CANCELLED -> nuovo job."""
    case = get_case(cur, case_id)
    verified_bytes(settings.synthetic_dir, case)  # C6: rifiuto prima di accodare e prima dell'AI
    if trial_id is not None:
        cur.execute("SELECT id FROM lab.import_trial WHERE id = %s AND ended_at IS NULL", (trial_id,))
        if cur.fetchone() is None:
            raise ApiError(404, ErrorCode.NOT_FOUND, "Prova inesistente o chiusa")
    cur.execute(
        "INSERT INTO ingest.source (household_id, catalog_id, sha256) VALUES (%s, %s, %s) "
        "ON CONFLICT (household_id, sha256) WHERE status IN ('PENDING_UPLOAD', 'READY') DO NOTHING",
        (household_id, case.id, case.sha256),
    )
    cur.execute("SELECT id FROM ingest.source WHERE household_id = %s AND sha256 = %s "
                "AND status IN ('PENDING_UPLOAD', 'READY') FOR UPDATE",
                (household_id, case.sha256))
    source_id = cur.fetchone()["id"]
    cur.execute("SELECT id, status FROM ingest.import_job WHERE source_id = %s ORDER BY created_at DESC LIMIT 1",
                (source_id,))
    last = cur.fetchone()
    if last and last["status"] in ACTIVE:
        return 202, view(cur, last["id"])
    if last and last["status"] == "READY":
        if trial_id is not None:
            cur.execute(
                "UPDATE lab.import_trial SET preexisting_result = true, exclusion_reason = 'RISULTATO_PREESISTENTE' "
                "WHERE id = %s", (trial_id,))
        return 200, view(cur, last["id"], preexisting=True)
    cur.execute(
        "INSERT INTO ingest.import_job (household_id, source_id, trial_id, previous_job_id, idempotency_key, "
        "request_fingerprint, deadline_at) VALUES (%s, %s, %s, %s, %s, %s, now() + %s) RETURNING id",
        (household_id, source_id, trial_id, last["id"] if last else None, key, fingerprint,
         timedelta(seconds=settings.job_deadline_s)),
    )
    job_id = cur.fetchone()["id"]
    cur.execute("SELECT ingest.enqueue_job(%s)", (job_id,))  # stessa transazione della creazione
    log.info("import accodato")
    return 202, view(cur, job_id)


def cancel(cur: psycopg.Cursor, job_id: UUID) -> ImportView:
    cur.execute("SELECT status FROM ingest.import_job WHERE id = %s FOR UPDATE", (job_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    status = row["status"]
    if status == "READY":
        raise ApiError(409, ErrorCode.JOB_ALREADY_READY, "L'import è già completato")
    if status == "FAILED":
        raise ApiError(409, ErrorCode.JOB_ALREADY_FINISHED, "L'import è già terminato")
    if status in ACTIVE:
        cur.execute(
            "UPDATE ingest.import_job SET status = 'CANCELLED', updated_at = now(), finished_at = now() WHERE id = %s",
            (job_id,))
        cur.execute(
            "UPDATE ingest.job_attempt SET outcome = 'CANCELLED', finished_at = now() "
            "WHERE job_id = %s AND outcome = 'RUNNING'", (job_id,))
    return view(cur, job_id)
