"""API interna per il worker (S1-01). Servita su una porta separata, mai pubblicata verso l'host.

Il core resta l'unico scrittore: il worker chiede i byte autorizzati e consegna il
risultato; il core rivalida job, token, famiglia e stato in un'unica transazione.
"""

from __future__ import annotations

import base64
import logging
from uuid import UUID

from pydantic import ValidationError

from passo_contracts.api import CompleteRequest, CompleteResponse, SourcePayload
from passo_contracts.errors import RETRY_POLICY, ErrorCode
from passo_contracts.extraction import validate_extraction

from . import drafts as drafts_mod
from .catalog import get_case, verified_bytes
from .db import Database
from .errors import ApiError
from .settings import Settings

log = logging.getLogger("passo.core.internal")


def _household(db: Database, job_id: UUID, token: UUID) -> UUID:
    with db.tx() as cur:
        cur.execute("SELECT ingest.job_context(%s, %s) AS hh", (job_id, token))
        hh = cur.fetchone()["hh"]
    if hh is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return hh


def _load(cur, job_id: UUID, attempt_no: int) -> tuple[dict, dict]:
    cur.execute("SELECT j.*, s.catalog_id, s.status AS source_status FROM ingest.import_job j "
                "JOIN ingest.source s ON s.id = j.source_id "
                "WHERE j.id = %s FOR UPDATE OF j", (job_id,))
    job = cur.fetchone()
    cur.execute("SELECT *, (deadline_at <= now()) AS expired FROM ingest.job_attempt "
                "WHERE job_id = %s AND attempt_no = %s FOR UPDATE", (job_id, attempt_no))
    attempt = cur.fetchone()
    if job is None or attempt is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return job, attempt


def _require_current(cur, job: dict, attempt: dict, token: UUID) -> None:
    if attempt["token"] != token:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if job["status"] == "CANCELLED" or job["source_status"] == "DELETED":
        # B19: una risposta tardiva dopo l'eliminazione della fonte non ricrea nulla.
        raise ApiError(409, ErrorCode.JOB_CANCELLED, "Import annullato")
    if attempt["outcome"] == "RUNNING" and attempt["expired"]:
        cur.execute("UPDATE ingest.job_attempt SET outcome = 'ABANDONED', finished_at = now(), cost_known = false "
                    "WHERE job_id = %s AND attempt_no = %s", (job["id"], attempt["attempt_no"]))
        raise ApiError(409, ErrorCode.ATTEMPT_SUPERSEDED, "Tentativo scaduto")
    if (attempt["outcome"] != "RUNNING" or job["status"] != "RUNNING"
            or attempt["attempt_no"] != job["current_attempt"]):
        raise ApiError(409, ErrorCode.ATTEMPT_SUPERSEDED, "Tentativo superato")


def source(db: Database, settings: Settings, job_id: UUID, attempt_no: int, token: UUID) -> SourcePayload:
    hh = _household(db, job_id, token)
    integrity_failed = False
    with db.job_tx(hh) as cur:
        job, attempt = _load(cur, job_id, attempt_no)
        _require_current(cur, job, attempt, token)
        case = get_case(cur, job["catalog_id"])
        try:
            data = verified_bytes(settings.synthetic_dir, case, status=409)
        except ApiError:
            # Il file è cambiato dopo l'accettazione: il job fallisce senza invocare l'AI.
            cur.execute("UPDATE ingest.job_attempt SET outcome = 'INVALID_RESPONSE', finished_at = now(), "
                        "cost_known = true, cost_eur = 0 WHERE job_id = %s AND attempt_no = %s", (job_id, attempt_no))
            cur.execute("UPDATE ingest.import_job SET status = 'FAILED', error_code = 'CASE_INTEGRITY_FAILED', "
                        "updated_at = now(), finished_at = now() WHERE id = %s", (job_id,))
            integrity_failed = True
    if integrity_failed:
        raise ApiError(409, ErrorCode.CASE_INTEGRITY_FAILED, "Il campione non corrisponde al catalogo")
    return SourcePayload(mime=case.mime, received_on=case.received_on.isoformat(), page_count=case.page_count,
                         content_b64=base64.b64encode(data).decode())


def complete(db: Database, settings: Settings, job_id: UUID, body: CompleteRequest) -> CompleteResponse:
    hh = _household(db, job_id, body.token)
    # Gli esiti 409 che registrano un abbandono devono comunque fare commit: li solleviamo fuori dalla transazione.
    pending_error: ApiError | None = None
    with db.job_tx(hh) as cur:
        job, attempt = _load(cur, job_id, body.attempt)
        if attempt["token"] != body.token:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        # Idempotenza su (jobId, attempt): lo stesso complete già applicato restituisce lo stesso esito.
        if attempt["outcome"] == "OK" and job["status"] == "READY":
            return CompleteResponse(status="READY", retry=False)
        already_failed = job["status"] == "FAILED" and job["current_attempt"] == body.attempt
        if attempt["outcome"] != "RUNNING" and already_failed:
            return CompleteResponse(status="FAILED", retry=False)
        try:
            _require_current(cur, job, attempt, body.token)
        except ApiError as exc:
            if job["status"] == "CANCELLED" and attempt["outcome"] in ("RUNNING", "CANCELLED"):
                _record_meta(cur, job_id, body, outcome="CANCELLED")
            pending_error = exc
        if pending_error is None:
            response = _apply(cur, settings, hh, job, attempt, body)
    if pending_error is not None:
        raise pending_error
    return response


def _record_meta(cur, job_id: UUID, body: CompleteRequest, outcome: str) -> None:
    meta = body.meta
    mode = meta.mode.value if meta else "REPLAY"
    cost_known = bool(meta and meta.usage.cost_known)
    cost = meta.usage.cost_eur if meta else None
    latency = meta.latency_ms if meta else None
    cur.execute(
        "UPDATE ingest.job_attempt SET outcome = %s, finished_at = now(), mode = %s, cost_known = %s, cost_eur = %s, "
        "latency_ms = %s WHERE job_id = %s AND attempt_no = %s",
        (outcome, mode, cost_known, cost, latency, job_id, body.attempt),
    )


def _apply(cur, settings: Settings, hh: UUID, job: dict, attempt: dict, body: CompleteRequest) -> CompleteResponse:
    outcome = body.outcome
    if outcome == "OK":
        cur.execute("SELECT page_count FROM lab.synthetic_catalog WHERE id = %s", (job["catalog_id"],))
        page_count = cur.fetchone()["page_count"]
        try:
            result = validate_extraction(body.envelope, page_count=page_count)
        except ValidationError as exc:
            # Mai il messaggio dell'eccezione nei log (S1-10): solo il numero di errori.
            log.warning("risultato AI non valido: %d errori", exc.error_count())
            outcome = "INVALID_RESPONSE"
        else:
            _record_meta(cur, job["id"], body, outcome="OK")
            drafts_mod.materialize(cur, hh, job, result)
            cur.execute("UPDATE ingest.import_job SET status = 'READY', error_code = NULL, updated_at = now(), "
                        "finished_at = now() WHERE id = %s", (job["id"],))
            log.info("import completato: %d bozze", len(result.drafts))
            return CompleteResponse(status="READY", retry=False)

    _record_meta(cur, job["id"], body, outcome=outcome)
    code = ErrorCode(outcome)
    max_for_code = min(RETRY_POLICY.get(code, 1), settings.max_attempts)
    delay = settings.retry_base_s * (2 ** (attempt["attempt_no"] - 1))
    cur.execute("SELECT now() + make_interval(secs => %s) < deadline_at AS in_time FROM ingest.import_job "
                "WHERE id = %s", (delay, job["id"]))
    in_time = cur.fetchone()["in_time"]
    if attempt["attempt_no"] < max_for_code and in_time:
        log.info("tentativo %d fallito (%s): nuovo tentativo tra %d s", attempt["attempt_no"], code.value, delay)
        return CompleteResponse(status="RUNNING", retry=True, retry_in_s=delay)
    final = code if (attempt["attempt_no"] >= max_for_code or in_time) else ErrorCode.DEADLINE_EXCEEDED
    cur.execute("UPDATE ingest.import_job SET status = 'FAILED', error_code = %s, updated_at = now(), "
                "finished_at = now() WHERE id = %s", (final.value, job["id"]))
    log.info("import fallito: %s", final.value)
    return CompleteResponse(status="FAILED", retry=False)
