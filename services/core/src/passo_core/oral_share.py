"""CR-004 O8: condividere un riepilogo con la famiglia o con chi segue lo studio (OR24).

Si conserva solo ciò che si è scelto: titoli, esiti, aiuti e numeri di pagina. Niente audio, frasi, note o
contestazioni.
Non parte nessun messaggio: l'adulto lo guarda su questo dispositivo (un account per famiglia). Ogni lettura
ricontrolla famiglia, revoca e scadenza; di una condivisione chiusa il contenuto si cancella davvero.
"""

from __future__ import annotations

from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import OralShare, OralShareCreate, OralShareDraft, OralShareSnapshot
from passo_contracts.errors import ErrorCode

from . import learning, oral, oral_review, profiles
from .db import Database
from .errors import ApiError

COLUMNS = "id, session_id, audience, created_at, expires_at, revoked_at, snapshot, (expires_at <= now()) AS due"


def _gone() -> ApiError:
    return ApiError(410, ErrorCode.ORAL_SHARE_GONE, "Questa condivisione non è più disponibile")


def _view(row: dict, content: bool = True) -> OralShare:
    return OralShare.model_validate({
        "id": row["id"], "sessionId": row["session_id"], "audience": row["audience"], "createdAt": row["created_at"],
        "expiresAt": row["expires_at"], "snapshot": row["snapshot"] if content else None})


def snapshot(cur: psycopg.Cursor, body: OralShareDraft) -> OralShareSnapshot:
    """L'anteprima, ed esattamente ciò che verrebbe conservato."""
    s = oral._session(cur, body.session_id, lock=False)
    if s["state"] != "COMPLETED":
        raise ApiError(409, ErrorCode.ORAL_QUESTION, "Si condivide una prova conclusa")
    found = {o["conceptId"]: o for o in oral_review.outcomes(cur, body.session_id)}
    wanted = list(dict.fromkeys(body.concept_ids))
    if any(c not in found for c in wanted):
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if any(found[c]["contested"] for c in wanted):
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "I punti che hai contestato non si condividono")
    return OralShareSnapshot.model_validate({
        "subject": s["subject"], "topic": s["topic"], "day": s["created_at"].astimezone(learning.today().tzinfo).date(),
        "items": [{"title": o["title"], "first": o["first"], "after": o["after"], "autonomy": o["autonomy"],
                   "pages": sorted({p["printedNumber"] or p["pageNumber"] for p in o["pages"]
                                    if p["sourceId"] != "pasted"})}
                  for o in (found[c] for c in wanted)]})


def create(cur: psycopg.Cursor, household_id: UUID, body: OralShareCreate) -> tuple[int, OralShare]:
    cur.execute(f"SELECT {COLUMNS} FROM app.oral_share WHERE id = %s", (body.id,))  # noqa: S608
    old = cur.fetchone()
    if old:
        if (old["session_id"], old["audience"]) != (body.session_id, body.audience):
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un'altra condivisione")
        if old["revoked_at"] or old["due"] or old["snapshot"] is None:
            raise _gone()
        return 200, _view(old)
    content = snapshot(cur, body)
    cur.execute("SELECT profile_id FROM app.oral_session WHERE id = %s", (body.session_id,))
    profile_id = cur.fetchone()["profile_id"]
    cur.execute("INSERT INTO app.oral_share (id, household_id, profile_id, session_id, audience, snapshot, expires_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, now() + make_interval(days => %s)) ON CONFLICT (id) DO NOTHING",
                (body.id, household_id, profile_id, body.session_id, body.audience,
                 Jsonb(content.model_dump(mode="json", by_alias=True)), body.days))
    if not cur.rowcount:  # ID di un'altra famiglia
        raise ApiError(404, ErrorCode.NOT_FOUND)
    cur.execute(f"SELECT {COLUMNS} FROM app.oral_share WHERE id = %s", (body.id,))  # noqa: S608
    return 201, _view(cur.fetchone())


def _row(cur: psycopg.Cursor, share_id: UUID) -> dict:
    cur.execute(f"SELECT {COLUMNS} FROM app.oral_share WHERE id = %s", (share_id,))  # noqa: S608
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche di un'altra famiglia (RLS)
    return row


def expire(cur: psycopg.Cursor, share_id: UUID) -> int:
    """Oltre la scadenza il contenuto si cancella: resta la riga, per dire che non c'è più."""
    cur.execute("UPDATE app.oral_share SET snapshot = NULL WHERE id = %s AND expires_at <= now() "
                "AND snapshot IS NOT NULL", (share_id,))
    return cur.rowcount


def get(cur: psycopg.Cursor, share_id: UUID) -> OralShare:
    row = _row(cur, share_id)
    if row["revoked_at"] or row["due"] or row["snapshot"] is None:
        raise _gone()
    return _view(row)


def revoke(cur: psycopg.Cursor, share_id: UUID) -> OralShare:
    _row(cur, share_id)
    cur.execute("UPDATE app.oral_share SET revoked_at = coalesce(revoked_at, now()), snapshot = NULL WHERE id = %s",
                (share_id,))
    return _view(_row(cur, share_id))


def set_expiry(cur: psycopg.Cursor, share_id: UUID, days: int) -> OralShare:
    """La scadenza si cambia finché la condivisione c'è: una chiusa non si riapre."""
    get(cur, share_id)
    cur.execute("UPDATE app.oral_share SET expires_at = now() + make_interval(days => %s) WHERE id = %s",
                (days, share_id))
    return _view(_row(cur, share_id))


def listing(cur: psycopg.Cursor, profile_id: UUID) -> list[OralShare]:
    """Le condivisioni ancora aperte del profilo, senza contenuto."""
    profiles.get(cur, profile_id)
    cur.execute(f"SELECT {COLUMNS} FROM app.oral_share WHERE profile_id = %s AND snapshot IS NOT NULL "  # noqa: S608
                "AND expires_at > now() ORDER BY created_at DESC", (profile_id,))
    return [_view(r, content=False) for r in cur.fetchall()]


def sweep(db: Database) -> int:
    with db.tx() as cur:
        cur.execute("SELECT to_regprocedure('app.oral_shares_due()') IS NOT NULL AS ready")
        if not cur.fetchone()["ready"]:
            return 0
        cur.execute("SELECT household_id, share_id FROM app.oral_shares_due()")
        due = cur.fetchall()
    n = 0
    for d in due:
        with db.job_tx(d["household_id"]) as cur:
            n += expire(cur, d["share_id"])
    return n
