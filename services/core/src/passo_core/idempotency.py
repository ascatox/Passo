"""Idempotency-Key per famiglia e operazione.

Stessa chiave e stesso corpo: stessa risposta. Stessa chiave e corpo diverso: 409.
La riga è inserita all'inizio della transazione: una richiesta concorrente con la
stessa chiave attende il commit della prima e ne riceve la risposta memorizzata.
Gli errori non vengono memorizzati (la transazione è annullata).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.errors import ErrorCode

from .errors import ApiError


def fingerprint(body: Any) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def require_key(key: str | None) -> str:
    if not key or not (8 <= len(key) <= 200):
        raise ApiError(400, ErrorCode.IDEMPOTENCY_KEY_REQUIRED, "Idempotency-Key mancante o non valida")
    return key


def run(cur: psycopg.Cursor, household_id: UUID, operation: str, key: str, body: Any,
        fn: Callable[[], tuple[int, dict]]) -> tuple[int, dict, bool]:
    """Esegue fn una sola volta per (famiglia, operazione, chiave). Ritorna (status, corpo, replay)."""
    fp = fingerprint(body)
    cur.execute(
        "INSERT INTO ingest.idempotency (household_id, operation, key, fingerprint) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT DO NOTHING RETURNING 1 AS fresh",
        (household_id, operation, key, fp),
    )
    if cur.fetchone() is None:
        cur.execute(
            "SELECT fingerprint, status_code, response FROM ingest.idempotency "
            "WHERE household_id = %s AND operation = %s AND key = %s",
            (household_id, operation, key),
        )
        row = cur.fetchone()
        if row is None or row["fingerprint"] != fp or row["status_code"] is None:
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "Chiave già usata per un'altra richiesta")
        return row["status_code"], row["response"], True
    status, response = fn()
    cur.execute(
        "UPDATE ingest.idempotency SET status_code = %s, response = %s "
        "WHERE household_id = %s AND operation = %s AND key = %s",
        (status, Jsonb(response), household_id, operation, key),
    )
    return status, response, False
