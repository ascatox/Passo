"""CR-004 O8: «Metti un ripasso in agenda» (OR23). Anteprima senza scritture, poi una conferma esplicita.

Si crea un impegno di studio normale (activities.create): nessun piano cambia finché lo studente non lo ripianifica.
L'ID viene dal dispositivo: due conferme, un solo impegno. Se il ripasso di quei punti in quel giorno c'è già, si dice.
"""

from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

import psycopg

from passo_contracts.api import ActivityCreate, OralReviewCreate, OralReviewLink, OralReviewPreview
from passo_contracts.errors import ErrorCode

from . import activities, oral, oral_memory, profiles
from .errors import ApiError

MINUTES = 10
MAX_AHEAD = 60


def _points(cur: psycopg.Cursor, session_id: UUID) -> tuple[dict, list]:
    """La prova conclusa e i suoi punti che risultano ancora da rivedere."""
    oral._session(cur, session_id, lock=False)
    cur.execute("SELECT profile_id, household_id, subject, state FROM app.oral_session WHERE id = %s", (session_id,))
    s = cur.fetchone()
    cur.execute("SELECT concept_id FROM app.oral_result WHERE session_id = %s", (session_id,))
    mine = {r["concept_id"] for r in cur.fetchall()}
    found = [p for p, _ in oral_memory.proposals(cur, s["profile_id"], oral_memory.today()) if p.concept_id in mine]
    if s["state"] != "COMPLETED" or not found:
        raise ApiError(409, ErrorCode.ORAL_QUESTION, "Di questa prova non ci sono punti da rimettere in agenda")
    return s, found


def _title(points: list) -> str:
    text = "Ripasso a voce: " + "; ".join(p.title for p in points)
    return text if len(text) <= 200 else text[:199] + "…"


def _existing(cur: psycopg.Cursor, profile_id: UUID, day: date, concepts: list[str]) -> dict | None:
    cur.execute("SELECT a.commitment_id, a.day, a.minutes, c.title FROM app.oral_agenda a "
                "JOIN app.commitment c ON c.id = a.commitment_id AND c.status = 'ACTIVE' "
                "WHERE a.profile_id = %s AND c.due_date = %s AND a.concept_ids && %s ORDER BY a.created_at LIMIT 1",
                (profile_id, day, concepts))
    row = cur.fetchone()
    return row and row | {"day": day}


def preview(cur: psycopg.Cursor, session_id: UUID) -> OralReviewPreview:
    s, points = _points(cur, session_id)
    day = max(min(p.due for p in points), oral_memory.today())
    block = profiles.get(cur, s["profile_id"]).block_minutes
    old = _existing(cur, s["profile_id"], day, [p.concept_id for p in points])
    return OralReviewPreview(
        session_id=session_id, subject=s["subject"], title=_title(points), day=day, minutes=min(MINUTES, block),
        max_minutes=block,
        existing=old and {"commitmentId": old["commitment_id"], "day": old["day"], "minutes": old["minutes"]})


def create(cur: psycopg.Cursor, household_id: UUID, body: OralReviewCreate) -> tuple[int, OralReviewLink]:
    cur.execute("SELECT profile_id FROM app.oral_session WHERE id = %s", (body.session_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    profiles.get(cur, row["profile_id"], lock=True)  # due conferme insieme si mettono in fila
    cur.execute("SELECT a.session_id, a.commitment_id, a.day, a.minutes, c.title FROM app.oral_agenda a "
                "LEFT JOIN app.commitment c ON c.id = a.commitment_id WHERE a.id = %s", (body.id,))
    sent = cur.fetchone()
    if sent:
        if sent["session_id"] != body.session_id:
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un altro ripasso")
        return 200, OralReviewLink(commitment_id=sent["commitment_id"], day=sent["day"], minutes=sent["minutes"],
                                   title=sent["title"] or "", existing=True)
    s, points = _points(cur, body.session_id)
    now = oral_memory.today()
    if not now <= body.day <= now + timedelta(days=MAX_AHEAD):
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Scegli un giorno da oggi in avanti", fields=["day"])
    if body.minutes > profiles.get(cur, s["profile_id"]).block_minutes:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Il ripasso sta in un solo blocco", fields=["minutes"])
    concepts = [p.concept_id for p in points]
    old = _existing(cur, s["profile_id"], body.day, concepts)
    if old:
        return 200, OralReviewLink(commitment_id=old["commitment_id"], day=old["day"], minutes=old["minutes"],
                                   title=old["title"], existing=True)
    activity = ActivityCreate.model_validate({
        "kind": "STUDY", "subject": s["subject"], "title": _title(points),
        "due": {"kind": "KNOWN", "date": body.day.isoformat()}, "estimateMinutes": body.minutes})
    duplicate = activities.find_duplicate(cur, activity)
    if duplicate:
        commitment_id, title, existing = duplicate["id"], duplicate["title"], True
    else:
        made = activities.create(cur, household_id, activity)
        commitment_id, title, existing = made.id, made.title, False
        cur.execute("UPDATE app.commitment SET profile_id = %s WHERE id = %s", (s["profile_id"], commitment_id))
    cur.execute("INSERT INTO app.oral_agenda (id, household_id, profile_id, session_id, day, minutes, concept_ids, "
                "commitment_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                (body.id, household_id, s["profile_id"], body.session_id, body.day, body.minutes, concepts,
                 commitment_id))
    if not cur.rowcount:  # ID di un'altra famiglia
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return (200 if existing else 201), OralReviewLink(commitment_id=commitment_id, day=body.day, minutes=body.minutes,
                                                      title=title, existing=existing)
