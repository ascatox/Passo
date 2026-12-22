"""Documenti veri con consenso (Fase 7b, decisione D6).

L'interruttore è della famiglia ed è spento di default. Lo accende solo un adulto: consenso registrato (chi, quale
versione della nota informativa, quanti giorni di conservazione, quando) e una password inserita da poco, così un
token rimasto aperto sull'iPad condiviso non basta. Spegnerlo cancella subito i documenti veri.

«Elimina tutti i miei dati» toglie in una transazione tutto ciò che la famiglia ha prodotto. Gli oggetti nel
BlobStore si eliminano dopo il commit; se qualcosa resta, lo sweeper li trova senza fonte viva e li toglie.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import psycopg

from passo_contracts.api import (
    DOCUMENTS_NOTICE_VERSION,
    DOCUMENTS_RETENTION_DAYS,
    DocumentsConsentGrant,
    DocumentsConsentView,
    DocumentsStatus,
)
from passo_contracts.errors import ErrorCode

from .db import Principal
from .errors import ApiError

log = logging.getLogger("passo.core.documents")

REAUTH_WINDOW = timedelta(minutes=10)


def _last(cur: psycopg.Cursor) -> dict | None:
    cur.execute("SELECT action, notice_version, retention_days, at FROM app.document_consent "
                "ORDER BY id DESC LIMIT 1")
    return cur.fetchone()


def active(cur: psycopg.Cursor) -> bool:
    last = _last(cur)
    return last is not None and last["action"] == "GRANTED"


def retention_days(cur: psycopg.Cursor) -> int | None:
    """Giorni di conservazione del consenso in vigore; None se l'interruttore è spento."""
    last = _last(cur)
    return last["retention_days"] if last is not None and last["action"] == "GRANTED" else None


def _real_ids(cur: psycopg.Cursor) -> list[UUID]:
    cur.execute("SELECT id FROM ingest.source WHERE catalog_id IS NULL AND status IN ('PENDING_UPLOAD', 'READY') "
                "ORDER BY created_at")
    return [r["id"] for r in cur.fetchall()]


def view(cur: psycopg.Cursor, *, ai_live: bool) -> DocumentsConsentView:
    last = _last(cur)
    on = last is not None and last["action"] == "GRANTED"
    return DocumentsConsentView(
        status=DocumentsStatus.ON if on else DocumentsStatus.OFF, notice_version=DOCUMENTS_NOTICE_VERSION,
        retention_days=last["retention_days"] if on else DOCUMENTS_RETENTION_DAYS,
        granted_at=last["at"] if on else None, real_sources=len(_real_ids(cur)), ai_live=ai_live)


def require_recent_password(principal: Principal, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    if principal.password_at is None or now - principal.password_at > REAUTH_WINDOW:
        raise ApiError(403, ErrorCode.REAUTH_REQUIRED, "Per questa scelta serve la password dell'adulto")


def grant(cur: psycopg.Cursor, household_id: UUID, principal: Principal, body: DocumentsConsentGrant) -> None:
    require_recent_password(principal)
    if body.notice_version != DOCUMENTS_NOTICE_VERSION:
        raise ApiError(409, ErrorCode.NOTICE_OUTDATED, "La nota informativa è cambiata: rileggila",
                       fields=["noticeVersion"])
    if active(cur):
        return  # ripetere il consenso non aggiunge righe
    cur.execute("INSERT INTO app.document_consent (household_id, action, notice_version, retention_days, user_id) "
                "VALUES (%s, 'GRANTED', %s, %s, %s)",
                (household_id, DOCUMENTS_NOTICE_VERSION, DOCUMENTS_RETENTION_DAYS, principal.user_id))
    log.info("documenti veri: consenso registrato")


def revoke(cur: psycopg.Cursor, household_id: UUID, principal: Principal, *,
           delete_source: Callable[[UUID], object]) -> list[UUID]:
    """Spegne l'interruttore e cancella subito i documenti veri (anche quelli in caricamento). Restituisce le
    fonti da togliere dal BlobStore dopo il commit."""
    last = _last(cur)
    ids = _real_ids(cur)
    for sid in ids:
        delete_source(sid)
    if last is not None and last["action"] == "GRANTED":
        cur.execute("INSERT INTO app.document_consent (household_id, action, notice_version, retention_days, "
                    "user_id) VALUES (%s, 'REVOKED', %s, %s, %s)",
                    (household_id, last["notice_version"], last["retention_days"], principal.user_id))
        log.info("documenti veri: consenso ritirato, %d documenti cancellati", len(ids))
    return ids


def erase(cur: psycopg.Cursor, household_id: UUID, principal: Principal) -> tuple[int, list[UUID]]:
    """Tutti i dati della famiglia. Restituisce le righe tolte e le fonti con un oggetto da eliminare."""
    require_recent_password(principal)
    cur.execute("SELECT id FROM ingest.source WHERE blob_state = 'PRESENT' OR status IN ('PENDING_UPLOAD', 'READY')")
    blobs = [r["id"] for r in cur.fetchall()]
    last = _last(cur)
    if last is not None and last["action"] == "GRANTED":
        cur.execute("INSERT INTO app.document_consent (household_id, action, notice_version, retention_days, "
                    "user_id) VALUES (%s, 'REVOKED', %s, %s, %s)",
                    (household_id, last["notice_version"], last["retention_days"], principal.user_id))
    cur.execute("SELECT app.erase_household_data() AS n")
    rows = cur.fetchone()["n"]
    log.info("famiglia: dati eliminati (%d righe, %d oggetti)", rows, len(blobs))
    return rows, blobs
