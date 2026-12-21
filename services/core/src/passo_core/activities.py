"""Inserimento manuale reale (CR-002 I3.2): attività create da zero, modificate ed eliminate senza AI.

Un'attività è un impegno dell'agenda (app.commitment) con la sua bozza MANUAL già confermata, così riusa agenda,
preparazione delle verifiche (RF03) e planner. La data può essere nota, da comunicare (UNKNOWN, in agenda ma fuori dal
planner) o assente per scelta (NONE). Modifica ed eliminazione controllano la versione (If-Match): una scheda vecchia
non sovrascrive una modifica più recente. Eliminare non tocca i piani già accettati: l'impegno esce da agenda e
prossimi piani.
"""

from __future__ import annotations

import logging
import unicodedata
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import ActivityCreate, ActivityFields, Commitment
from passo_contracts.errors import ErrorCode

from . import agenda, profiles
from .errors import ApiError

log = logging.getLogger("passo.core.activities")


def _values(body: ActivityFields) -> dict[str, Any]:
    due = body.due
    pages = body.pages
    return {
        "kind": body.kind.value, "variant": body.variant.value if body.variant else None,
        "subject": body.subject.strip(), "title": body.title.strip(), "due_kind": due.kind,
        "due_date": getattr(due, "date", None), "due_time": getattr(due, "time", None),
        "pages_from": pages.from_ if pages else None, "pages_to": pages.to if pages else None,
        "exercises": list(body.exercises) if body.exercises else None,
        "topic": body.topic.strip() if body.topic else None, "estimate_min": body.estimate_minutes,
        "notes": body.notes.strip() if body.notes else None,
    }


def _draft_fields(body: ActivityFields) -> dict[str, Any]:
    return body.model_dump(mode="json", by_alias=True, include={"kind", "subject", "title", "due", "pages",
                                                                 "exercises"})


def get(cur: psycopg.Cursor, commitment_id: UUID) -> Commitment:
    cur.execute(f"{agenda.COMMITMENT_SELECT} WHERE c.id = %s", (commitment_id,))  # noqa: S608
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per attività di un'altra famiglia (RLS)
    return agenda.commitment_of(row)


def _norm(text: str | None) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c if c.isalnum() else " " for c in t if not unicodedata.combining(c))
    return " ".join(t.split())


def find_duplicate(cur: psycopg.Cursor, body: ActivityFields) -> dict | None:
    """Stessa attività già in agenda (CR-002 I3.5): stessa materia, stesso tipo, stessa scadenza e stesso titolo
    (maiuscole, accenti e punteggiatura a parte). Un titolo diverso scritto dallo studente è un'altra attività.
    Serve a evitare il doppio inserimento, non a fondere: decide lo studente."""
    v = _values(body)
    cur.execute("SELECT id, subject, title FROM app.commitment WHERE status = 'ACTIVE' AND kind = %s "
                "AND due_kind = %s AND due_date IS NOT DISTINCT FROM %s", (v["kind"], v["due_kind"], v["due_date"]))
    subject, title = _norm(body.subject), _norm(body.title)
    for row in cur.fetchall():
        if _norm(row["subject"]) == subject and _norm(row["title"]) == title:
            return row
    return None


def create(cur: psycopg.Cursor, household_id: UUID, body: ActivityCreate) -> Commitment:
    if not body.allow_duplicate:
        dup = find_duplicate(cur, body)
        if dup is not None:
            raise ApiError(409, ErrorCode.ACTIVITY_DUPLICATE, "C'è già questa attività in agenda",
                           commitment_id=str(dup["id"]))
    fields = _draft_fields(body)
    cur.execute("INSERT INTO ingest.draft (household_id, origin, fields, provenance, status, version) "
                "VALUES (%s, 'MANUAL', %s, %s, 'CONFIRMED', 2) RETURNING id",
                (household_id, Jsonb(fields), Jsonb({k: "USER" for k, v in fields.items() if v is not None})))
    draft_id = cur.fetchone()["id"]
    v = _values(body)
    cur.execute(
        "INSERT INTO app.commitment (household_id, draft_id, profile_id, kind, variant, subject, title, due_kind, "
        "due_date, due_time, pages_from, pages_to, exercises, topic, estimate_min, notes) "
        "VALUES (%(hh)s, %(draft)s, %(profile)s, %(kind)s, %(variant)s, %(subject)s, %(title)s, %(due_kind)s, "
        "%(due_date)s, %(due_time)s, %(pages_from)s, %(pages_to)s, %(exercises)s, %(topic)s, %(estimate_min)s, "
        "%(notes)s) RETURNING id",
        {**v, "hh": household_id, "draft": draft_id, "profile": profiles.default_profile_id(cur)})
    commitment_id = cur.fetchone()["id"]
    agenda.sync_preparation(cur, household_id, commitment_id)
    log.info("attività manuale creata (%s)", v["kind"])
    return get(cur, commitment_id)


def _locked(cur: psycopg.Cursor, commitment_id: UUID, if_match: int) -> dict:
    cur.execute("SELECT id, status, version FROM app.commitment WHERE id = %s FOR UPDATE", (commitment_id,))
    row = cur.fetchone()
    if row is None or row["status"] != "ACTIVE":
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["version"] != if_match:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "L'attività è stata modificata altrove",
                       current_version=row["version"])
    return row


def update(cur: psycopg.Cursor, household_id: UUID, commitment_id: UUID, body: ActivityFields,
           if_match: int) -> Commitment:
    _locked(cur, commitment_id, if_match)
    v = _values(body)
    cur.execute(
        "UPDATE app.commitment SET kind = %(kind)s, variant = %(variant)s, subject = %(subject)s, title = %(title)s, "
        "due_kind = %(due_kind)s, due_date = %(due_date)s, due_time = %(due_time)s, pages_from = %(pages_from)s, "
        "pages_to = %(pages_to)s, exercises = %(exercises)s, topic = %(topic)s, estimate_min = %(estimate_min)s, "
        "notes = %(notes)s, version = version + 1, updated_at = now() WHERE id = %(id)s",
        {**v, "id": commitment_id})
    agenda.sync_preparation(cur, household_id, commitment_id)
    return get(cur, commitment_id)


def delete(cur: psycopg.Cursor, commitment_id: UUID, if_match: int) -> None:
    _locked(cur, commitment_id, if_match)
    cur.execute("DELETE FROM app.work_item WHERE commitment_id = %s", (commitment_id,))
    cur.execute("UPDATE app.commitment SET status = 'DELETED', deleted_at = now(), version = version + 1, "
                "updated_at = now() WHERE id = %s", (commitment_id,))
