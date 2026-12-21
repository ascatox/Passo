"""PIN del dispositivo condiviso (Fase 7a, architettura v0.2 §3.12).

Il login è dell'adulto e l'iPad è condiviso: il PIN dello studente apre «Note private» e «Domande» per 10 minuti.
Il core conserva solo l'hash (scrypt con sale casuale) e conta i tentativi falliti: dopo 5 errori di fila il PIN
è bloccato per 15 minuti. Un PIN dimenticato si toglie solo cancellando tutte le note private e le domande del
profilo: chi ha l'account dell'adulto non può leggerle togliendo il PIN.

Limite dichiarato: la protezione vale per chi usa l'app. Le API restituiscono ancora le note a chi ha il token
dell'account (le sessioni le ricostruiscono dagli eventi); su iPad, senza strumenti da sviluppatore, non è una via
praticabile.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import PinChange, PinResetResult, PinUnlocked
from passo_contracts.errors import ErrorCode

from . import profiles, study
from .errors import ApiError

UNLOCK_FOR = timedelta(minutes=10)
MAX_FAILURES = 5
LOCK_FOR = timedelta(minutes=15)
_N, _R, _P = 2**14, 8, 1  # scrypt: circa 16 MB e qualche decina di ms per tentativo


def hash_pin(pin: str, *, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b64 = base64.urlsafe_b64encode
    return f"scrypt${_N}${_R}${_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.urlsafe_b64decode(digest)
        got = hashlib.scrypt(pin.encode(), salt=base64.urlsafe_b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Outcome:
    """Esito di un controllo: il conteggio degli errori va salvato anche quando la risposta è un errore."""

    error: ApiError | None = None
    unlocked_until: datetime | None = None


def _state(cur: psycopg.Cursor, profile_id: UUID) -> dict:
    profiles.get(cur, profile_id, lock=True)  # 404 anche per profili di altre famiglie (RLS)
    cur.execute("SELECT pin_hash, pin_failures, pin_locked_until FROM app.student_profile WHERE id = %s",
                (profile_id,))
    return cur.fetchone()


def _check(cur: psycopg.Cursor, profile_id: UUID, row: dict, pin: str | None) -> ApiError | None:
    now = _now()
    if row["pin_locked_until"] and row["pin_locked_until"] > now:
        wait = int((row["pin_locked_until"] - now).total_seconds() // 60) + 1
        return ApiError(429, ErrorCode.PIN_LOCKED, f"Troppi tentativi: riprova tra {wait} minuti",
                        retry_after_minutes=wait)
    if pin is not None and verify_pin(pin, row["pin_hash"]):
        cur.execute("UPDATE app.student_profile SET pin_failures = 0, pin_locked_until = NULL WHERE id = %s",
                    (profile_id,))
        return None
    failures = row["pin_failures"] + 1
    locked = now + LOCK_FOR if failures % MAX_FAILURES == 0 else None
    cur.execute("UPDATE app.student_profile SET pin_failures = %s, pin_locked_until = %s WHERE id = %s",
                (failures, locked, profile_id))
    if locked:
        return ApiError(429, ErrorCode.PIN_LOCKED, "Troppi tentativi: riprova tra 15 minuti",
                        retry_after_minutes=int(LOCK_FOR.total_seconds() // 60))
    return ApiError(403, ErrorCode.PIN_WRONG, "PIN non corretto",
                    attempts_left=MAX_FAILURES - failures % MAX_FAILURES)


def change(cur: psycopg.Cursor, profile_id: UUID, body: PinChange) -> Outcome:
    row = _state(cur, profile_id)
    if row["pin_hash"] is not None:
        error = _check(cur, profile_id, row, body.current_pin)
        if error:
            return Outcome(error=error)
    elif body.pin is None:
        return Outcome()  # nessun PIN da togliere
    cur.execute("UPDATE app.student_profile SET pin_hash = %s, pin_failures = 0, pin_locked_until = NULL "
                "WHERE id = %s", (hash_pin(body.pin) if body.pin else None, profile_id))
    return Outcome()


def unlock(cur: psycopg.Cursor, profile_id: UUID, pin: str) -> Outcome:
    row = _state(cur, profile_id)
    if row["pin_hash"] is None:
        return Outcome(unlocked_until=_now() + UNLOCK_FOR)
    error = _check(cur, profile_id, row, pin)
    return Outcome(error=error) if error else Outcome(unlocked_until=_now() + UNLOCK_FOR)


def unlocked(o: Outcome) -> PinUnlocked:
    assert o.unlocked_until is not None
    return PinUnlocked(unlocked_until=o.unlocked_until)


def reset(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID) -> PinResetResult:
    """PIN dimenticato: toglie il PIN e cancella note private e domande di tutte le sessioni del profilo.

    Le note si ricostruiscono dagli eventi, quindi si aggiunge un NOTE_DELETED per ciascuna e si ricalcola la
    sessione con una nuova revisione: il dispositivo scarta la copia in cache."""
    _state(cur, profile_id)
    cur.execute("SELECT n.session_id, n.id FROM app.note n JOIN app.study_session s ON s.id = n.session_id "
                "WHERE s.profile_id = %s ORDER BY n.session_id, n.id", (profile_id,))
    rows = cur.fetchall()
    now = _now()
    by_session: dict[UUID, list[UUID]] = {}
    for r in rows:
        by_session.setdefault(r["session_id"], []).append(r["id"])
    for session_id, note_ids in by_session.items():
        cur.execute("SELECT coalesce(max(seq), 0) AS seq, max(at) AS at FROM app.session_event "
                    "WHERE session_id = %s", (session_id,))
        last = cur.fetchone()
        at = max(now, last["at"] or now)  # dopo ogni altro evento: nessun salvataggio successivo le fa rinascere
        for i, note_id in enumerate(note_ids, start=1):
            cur.execute("INSERT INTO app.session_event (event_id, household_id, session_id, seq, type, at, payload) "
                        "VALUES (%s, %s, %s, %s, 'NOTE_DELETED', %s, %s)",
                        (uuid.uuid4(), household_id, session_id, last["seq"] + i, at,
                         Jsonb({"noteId": str(note_id)})))
        study.recompute(cur, household_id, session_id, bump=True)
    cur.execute("UPDATE app.student_profile SET pin_hash = NULL, pin_failures = 0, pin_locked_until = NULL "
                "WHERE id = %s", (profile_id,))
    return PinResetResult(deleted_notes=len(rows))
