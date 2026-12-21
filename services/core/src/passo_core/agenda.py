"""Agenda (B10): impegni confermati, preparazione delle verifiche, simili e conflitti tra fonti (T09).

Regole (architettura §4.3, Baseline T09):
- due impegni simili di fonti diverse non vengono mai fusi da soli: l'agenda li segnala come simili;
- se l'utente indica che sono lo stesso, resta l'impegno confermato per primo; se le date differiscono si
  apre un conflitto e vale la data già confermata fino alla rettifica esplicita;
- una verifica con data nota ha una preparazione «entro il giorno prima», ipotesi modificabile (RF03).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import TypeAdapter

from passo_contracts.api import (
    Agenda,
    AgendaItem,
    Commitment,
    ConflictChoice,
    ConflictView,
    Preparation,
    SameAsResult,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import Due

from . import drafts as drafts_mod
from .errors import ApiError

_DUE = TypeAdapter(Due)

COMMITMENT_SELECT = (
    "SELECT c.*, cat.label AS source_label FROM app.commitment c "
    "LEFT JOIN ingest.source s ON s.id = c.source_id "
    "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id"
)


# --- conversioni ------------------------------------------------------------------


def due_of(row: dict) -> dict[str, Any]:
    due: dict[str, Any] = {"kind": row["due_kind"]}
    if row["due_kind"] == "KNOWN":
        due["date"] = row["due_date"].isoformat()
        if row["due_time"]:
            due["time"] = row["due_time"]
    return due


def commitment_of(row: dict) -> Commitment:
    return Commitment(
        id=row["id"], draft_id=row["draft_id"], kind=row["kind"], subject=row["subject"], title=row["title"],
        due=_DUE.validate_python(due_of(row)),
        pages={"from": row["pages_from"], "to": row["pages_to"]} if row["pages_from"] else None,
        exercises=row["exercises"], created_at=row["created_at"], status=row["status"], version=row["version"],
        profile_id=row["profile_id"], source_id=row["source_id"],
        source_deleted=row.get("source_deleted_at") is not None,
        variant=row.get("variant"), topic=row.get("topic"), estimate_minutes=row.get("estimate_min"),
        notes=row.get("notes"),
    )


def _conflict_of(row: dict) -> ConflictView:
    values = row["values_json"]
    return ConflictView(
        id=row["id"], commitment_id=row["commitment_id"], other_commitment_id=row["other_commitment_id"],
        field=row["field"], kept=_DUE.validate_python(values["kept"]), other=_DUE.validate_python(values["other"]),
        other_source_label=row.get("other_source_label"), status=row["status"], resolution=row["resolution"],
        created_at=row["created_at"], resolved_at=row["resolved_at"],
    )


CONFLICT_SELECT = (
    "SELECT f.*, cat.label AS other_source_label FROM ingest.conflict f "
    "JOIN app.commitment o ON o.id = f.other_commitment_id "
    "LEFT JOIN ingest.source s ON s.id = o.source_id "
    "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id"
)


# --- letture ----------------------------------------------------------------------


def _get_row(cur: psycopg.Cursor, commitment_id: UUID, *, lock: bool = False) -> dict:
    if lock:
        cur.execute("SELECT id FROM app.commitment WHERE id = %s FOR UPDATE", (commitment_id,))
        if cur.fetchone() is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
    cur.execute(f"{COMMITMENT_SELECT} WHERE c.id = %s", (commitment_id,))  # noqa: S608
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per impegni di un'altra famiglia (RLS)
    return row


def list_commitments(cur: psycopg.Cursor) -> list[Commitment]:
    cur.execute(f"{COMMITMENT_SELECT} ORDER BY c.created_at, c.id")  # noqa: S608
    return [commitment_of(r) for r in cur.fetchall()]


def _preparations(cur: psycopg.Cursor) -> dict[UUID, Preparation]:
    cur.execute("SELECT commitment_id, deadline, deadline_rule, version FROM app.work_item WHERE kind = 'PREPARATION'")
    return {r["commitment_id"]: Preparation(deadline=r["deadline"], rule=r["deadline_rule"], version=r["version"])
            for r in cur.fetchall()}


def _similar_pairs(cur: psycopg.Cursor) -> list[tuple[UUID, UUID]]:
    """Impegni attivi dello stesso tipo e materia ma di fonti diverse, non dichiarati distinti."""
    cur.execute("""
        SELECT a.id AS a_id, b.id AS b_id FROM app.commitment a
          JOIN app.commitment b ON a.id < b.id AND a.kind = b.kind
               AND lower(btrim(a.subject)) = lower(btrim(b.subject))
               AND (a.source_id IS DISTINCT FROM b.source_id OR a.source_id IS NULL)
         WHERE a.status = 'ACTIVE' AND b.status = 'ACTIVE'
           AND NOT EXISTS (SELECT 1 FROM app.commitment_distinct x WHERE x.a_id = a.id AND x.b_id = b.id)
    """)
    return [(r["a_id"], r["b_id"]) for r in cur.fetchall()]


def _open_conflicts(cur: psycopg.Cursor) -> dict[UUID, ConflictView]:
    cur.execute(f"{CONFLICT_SELECT} WHERE f.status = 'OPEN'")  # noqa: S608
    return {r["commitment_id"]: _conflict_of(r) for r in cur.fetchall()}


def _sort_key(item: AgendaItem) -> tuple:
    due = item.commitment.due
    known = getattr(due, "date", None)
    return (0 if known else 1, known or date.max, item.commitment.created_at)


def build(cur: psycopg.Cursor) -> Agenda:
    cur.execute(f"{COMMITMENT_SELECT} WHERE c.status = 'ACTIVE'")  # noqa: S608
    rows = cur.fetchall()
    preps = _preparations(cur)
    conflicts = _open_conflicts(cur)
    similar: dict[UUID, list[UUID]] = {}
    for a, b in _similar_pairs(cur):
        similar.setdefault(a, []).append(b)
        similar.setdefault(b, []).append(a)
    items = [AgendaItem(commitment=commitment_of(r), source_label=r["source_label"], preparation=preps.get(r["id"]),
                        similar=similar.get(r["id"], []), open_conflict=conflicts.get(r["id"])) for r in rows]
    items.sort(key=_sort_key)
    open_drafts = [drafts_mod.to_view(r) for r in drafts_mod.list_rows(cur) if r["status"] == "TO_CONFIRM"]
    return Agenda(items=items, to_clarify=[d for d in open_drafts if d.to_clarify],
                  to_confirm=[d for d in open_drafts if not d.to_clarify])


def item(cur: psycopg.Cursor, commitment_id: UUID) -> AgendaItem:
    for it in build(cur).items:
        if it.commitment.id == commitment_id:
            return it
    raise ApiError(404, ErrorCode.NOT_FOUND)


# --- preparazione (RF03) ------------------------------------------------------------


def sync_preparation(cur: psycopg.Cursor, household_id: UUID, commitment_id: UUID) -> None:
    """Allinea la preparazione alla scadenza: solo verifiche con data nota. Una scelta CUSTOM resta se ancora valida."""
    row = _get_row(cur, commitment_id)
    cur.execute("SELECT deadline, deadline_rule FROM app.work_item WHERE commitment_id = %s FOR UPDATE",
                (commitment_id,))
    prep = cur.fetchone()
    if row["kind"] != "EXAM" or row["due_kind"] != "KNOWN":
        if prep:
            cur.execute("DELETE FROM app.work_item WHERE commitment_id = %s", (commitment_id,))
        return
    proposed = row["due_date"] - timedelta(days=1)
    if prep is None:
        cur.execute("INSERT INTO app.work_item (household_id, commitment_id, deadline, deadline_rule) "
                    "VALUES (%s, %s, %s, 'DAY_BEFORE')", (household_id, commitment_id, proposed))
    elif prep["deadline_rule"] == "DAY_BEFORE" or prep["deadline"] > row["due_date"]:
        if (prep["deadline"], prep["deadline_rule"]) != (proposed, "DAY_BEFORE"):
            cur.execute("UPDATE app.work_item SET deadline = %s, deadline_rule = 'DAY_BEFORE', version = version + 1, "
                        "updated_at = now() WHERE commitment_id = %s", (proposed, commitment_id))


def patch_preparation(cur: psycopg.Cursor, commitment_id: UUID, deadline: date, if_match: int) -> AgendaItem:
    row = _get_row(cur, commitment_id, lock=True)
    cur.execute("SELECT version FROM app.work_item WHERE commitment_id = %s FOR UPDATE", (commitment_id,))
    prep = cur.fetchone()
    if prep is None or row["status"] != "ACTIVE":
        raise ApiError(404, ErrorCode.NOT_FOUND, "Nessuna preparazione per questo impegno")
    if prep["version"] != if_match:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "La preparazione è stata modificata altrove",
                       current_version=prep["version"])
    if deadline > row["due_date"]:
        raise ApiError(422, ErrorCode.PREPARATION_AFTER_DUE, "La preparazione non può finire dopo la verifica",
                       fields=["deadline"])
    rule = "DAY_BEFORE" if deadline == row["due_date"] - timedelta(days=1) else "CUSTOM"
    cur.execute("UPDATE app.work_item SET deadline = %s, deadline_rule = %s, version = version + 1, updated_at = now() "
                "WHERE commitment_id = %s", (deadline, rule, commitment_id))
    return item(cur, commitment_id)


# --- stesso impegno, impegni distinti, conflitti (T09) ---------------------------------


def _comparable(a: dict, b: dict) -> None:
    if a["id"] == b["id"] or a["status"] != "ACTIVE" or b["status"] != "ACTIVE" or a["kind"] != b["kind"]:
        raise ApiError(422, ErrorCode.COMMITMENTS_NOT_COMPARABLE, "Impegni non confrontabili")


def same_as(cur: psycopg.Cursor, household_id: UUID, commitment_id: UUID, other_id: UUID) -> SameAsResult:
    # Lock in ordine di id: due richieste incrociate non si bloccano a vicenda.
    first, second = sorted((commitment_id, other_id))
    rows = {first: _get_row(cur, first, lock=True), second: _get_row(cur, second, lock=True)}
    a, b = rows[commitment_id], rows[other_id]
    _comparable(a, b)
    kept, other = sorted((a, b), key=lambda r: (r["created_at"], str(r["id"])))  # resta il confermato per primo
    cur.execute("SELECT 1 FROM ingest.conflict WHERE commitment_id IN (%s, %s) AND status = 'OPEN'",
                (kept["id"], other["id"]))
    if cur.fetchone() is not None:
        raise ApiError(409, ErrorCode.COMMITMENTS_NOT_COMPARABLE, "C'è già un conflitto aperto da risolvere")
    cur.execute("UPDATE app.commitment SET status = 'MERGED', merged_into = %s, version = version + 1, "
                "updated_at = now() WHERE id = %s", (kept["id"], other["id"]))
    conflict = None
    kept_due, other_due = due_of(kept), due_of(other)
    if kept_due != other_due:
        cur.execute("INSERT INTO ingest.conflict (household_id, commitment_id, other_commitment_id, field, "
                    "values_json) VALUES (%s, %s, %s, 'due', %s) RETURNING id",
                    (household_id, kept["id"], other["id"], Jsonb({"kept": kept_due, "other": other_due})))
        conflict = get_conflict(cur, cur.fetchone()["id"])
    return SameAsResult(kept=item(cur, kept["id"]), conflict=conflict)


def distinct(cur: psycopg.Cursor, household_id: UUID, commitment_id: UUID, other_id: UUID) -> AgendaItem:
    a, b = _get_row(cur, commitment_id), _get_row(cur, other_id)
    if a["id"] == b["id"]:
        raise ApiError(422, ErrorCode.COMMITMENTS_NOT_COMPARABLE, "Impegni non confrontabili")
    lo, hi = sorted((a["id"], b["id"]))
    cur.execute("INSERT INTO app.commitment_distinct (household_id, a_id, b_id) VALUES (%s, %s, %s) "
                "ON CONFLICT DO NOTHING", (household_id, lo, hi))
    return item(cur, commitment_id)


def get_conflict(cur: psycopg.Cursor, conflict_id: UUID) -> ConflictView:
    cur.execute(f"{CONFLICT_SELECT} WHERE f.id = %s", (conflict_id,))  # noqa: S608
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return _conflict_of(row)


def list_conflicts(cur: psycopg.Cursor) -> list[ConflictView]:
    cur.execute(f"{CONFLICT_SELECT} ORDER BY f.created_at, f.id")  # noqa: S608
    return [_conflict_of(r) for r in cur.fetchall()]


def resolve(cur: psycopg.Cursor, household_id: UUID, conflict_id: UUID, choice: ConflictChoice) -> ConflictView:
    """Rettifica esplicita. KEEP conferma la data già valida; OTHER la sostituisce con quella dell'altra fonte."""
    cur.execute("SELECT * FROM ingest.conflict WHERE id = %s FOR UPDATE", (conflict_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["status"] != "OPEN":
        raise ApiError(409, ErrorCode.CONFLICT_ALREADY_RESOLVED, "Conflitto già risolto")
    if choice is ConflictChoice.OTHER:
        due = _DUE.validate_python(row["values_json"]["other"])
        _get_row(cur, row["commitment_id"], lock=True)
        cur.execute("UPDATE app.commitment SET due_kind = %s, due_date = %s, due_time = %s, version = version + 1, "
                    "updated_at = now() WHERE id = %s",
                    (due.kind, getattr(due, "date", None), getattr(due, "time", None), row["commitment_id"]))
        sync_preparation(cur, household_id, row["commitment_id"])
    cur.execute("UPDATE ingest.conflict SET status = 'RESOLVED', resolution = %s, resolved_at = now() WHERE id = %s",
                (choice.value, conflict_id))
    return get_conflict(cur, conflict_id)
