"""Bozze e impegni: correzione, conferma esplicita, rinvio, scarto."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import TypeAdapter

from passo_contracts.api import (
    EDITABLE_FIELDS,
    REQUIRED_TO_CONFIRM,
    Commitment,
    DraftFields,
    DraftPatch,
    DraftView,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import Due, ExtractionResult

from .errors import ApiError

_DUE = TypeAdapter(Due)

DRAFT_COLUMNS = (
    "d.id, d.origin, d.status, d.deferred_at, d.version, d.slot, d.job_id, d.trial_id, d.fields, d.provenance, "
    "d.sources, d.issues, d.updated_at, c.id AS commitment_id"
)
DRAFT_FROM = "ingest.draft d LEFT JOIN app.commitment c ON c.draft_id = d.id"


def missing_fields(fields: dict) -> list[str]:
    return [f for f in REQUIRED_TO_CONFIRM if fields.get(f) in (None, "")]


def to_view(row: dict) -> DraftView:
    fields = row["fields"] or {}
    missing = missing_fields(fields)
    due = fields.get("due") or {}
    open_ = row["status"] == "TO_CONFIRM"
    return DraftView(
        id=row["id"],
        origin=row["origin"],
        status=row["status"],
        deferred=row["deferred_at"] is not None,
        to_clarify=open_ and (row["deferred_at"] is not None or bool(missing) or due.get("kind") == "UNKNOWN"),
        missing_fields=missing,
        version=row["version"],
        slot=row["slot"],
        import_id=row["job_id"],
        trial_id=row["trial_id"],
        fields=DraftFields.model_validate(fields),
        provenance=row["provenance"] or {},
        sources=row["sources"] or {},
        issues=list(row["issues"] or []),
        commitment_id=row.get("commitment_id"),
        updated_at=row["updated_at"],
    )


def dump_view(view: DraftView) -> dict:
    return view.model_dump(mode="json", by_alias=True)


def get_row(cur: psycopg.Cursor, draft_id: UUID, *, lock: bool = False) -> dict:
    if lock:
        cur.execute("SELECT id FROM ingest.draft WHERE id = %s FOR UPDATE", (draft_id,))
        if cur.fetchone() is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
    cur.execute(f"SELECT {DRAFT_COLUMNS} FROM {DRAFT_FROM} WHERE d.id = %s", (draft_id,))  # noqa: S608
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per bozze di un'altra famiglia (RLS)
    return row


def list_rows(cur: psycopg.Cursor, *, job_id: UUID | None = None, trial_id: UUID | None = None) -> list[dict]:
    where, params = [], []
    if job_id is not None:
        where.append("d.job_id = %s")
        params.append(job_id)
    if trial_id is not None:
        where.append("d.trial_id = %s")
        params.append(trial_id)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    cur.execute(f"SELECT {DRAFT_COLUMNS} FROM {DRAFT_FROM} {clause} "  # noqa: S608
                "ORDER BY d.created_at, d.slot NULLS LAST, d.id", params)
    return cur.fetchall()


def _fields_json(fields: DraftFields, only: set[str] | None = None) -> dict[str, Any]:
    data = fields.model_dump(mode="json", by_alias=True)
    return {k: v for k, v in data.items() if only is None or k in only}


def parse_if_match(value: str | None, *, required: bool) -> int | None:
    if value is None:
        if required:
            raise ApiError(428, ErrorCode.IF_MATCH_REQUIRED, "If-Match obbligatorio")
        return None
    raw = value.strip().removeprefix("W/").strip('"')
    try:
        return int(raw)
    except ValueError as exc:
        raise ApiError(428, ErrorCode.IF_MATCH_REQUIRED, "If-Match non valido") from exc


def _check_open(row: dict) -> None:
    if row["status"] != "TO_CONFIRM":
        raise ApiError(409, ErrorCode.DRAFT_ALREADY_DECIDED, "Bozza già decisa",
                       commitment_id=str(row["commitment_id"]) if row.get("commitment_id") else None)


def _check_version(row: dict, expected: int | None) -> None:
    if expected is not None and expected != row["version"]:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "La bozza è stata modificata altrove",
                       current_version=row["version"])


# --- operazioni ---------------------------------------------------------------


def create_manual(cur: psycopg.Cursor, household_id: UUID, trial_id: UUID | None, fields: DraftFields) -> DraftView:
    data = _fields_json(fields)
    provenance = {k: "USER" for k, v in data.items() if v is not None}
    cur.execute(
        "INSERT INTO ingest.draft (household_id, origin, trial_id, fields, provenance) "
        "VALUES (%s, 'MANUAL', %s, %s, %s) RETURNING id",
        (household_id, trial_id, Jsonb(data), Jsonb(provenance)),
    )
    return to_view(get_row(cur, cur.fetchone()["id"]))


def patch(cur: psycopg.Cursor, household_id: UUID, draft_id: UUID, body: DraftPatch, if_match: int) -> DraftView:
    row = get_row(cur, draft_id, lock=True)
    _check_open(row)
    _check_version(row, if_match)
    incoming = _fields_json(body, only=set(body.model_fields_set) & set(EDITABLE_FIELDS))
    fields = dict(row["fields"] or {})
    provenance = dict(row["provenance"] or {})
    changed = [k for k, v in incoming.items() if fields.get(k) != v]
    if not changed:
        return to_view(row)
    for name in changed:
        cur.execute(
            "INSERT INTO ingest.draft_change (household_id, draft_id, field, had_value) VALUES (%s, %s, %s, %s)",
            (household_id, draft_id, name, fields.get(name) not in (None, "", [])),
        )
        fields[name] = incoming[name]
        provenance[name] = "USER"
    cur.execute(
        "UPDATE ingest.draft SET fields = %s, provenance = %s, version = version + 1, updated_at = now() "
        "WHERE id = %s",
        (Jsonb(fields), Jsonb(provenance), draft_id),
    )
    return to_view(get_row(cur, draft_id))


def confirm(cur: psycopg.Cursor, household_id: UUID, draft_id: UUID, if_match: int) -> tuple[DraftView, Commitment]:
    """Ordine dei controlli (S1-06b): idempotenza (a monte), stato, versione, completezza."""
    row = get_row(cur, draft_id, lock=True)
    _check_open(row)
    _check_version(row, if_match)
    fields = row["fields"] or {}
    missing = missing_fields(fields)
    if missing:
        raise ApiError(422, ErrorCode.MISSING_FIELDS, "Mancano dati per confermare", fields=missing)
    due = _DUE.validate_python(fields["due"])
    if due.kind == "UNKNOWN":
        raise ApiError(422, ErrorCode.DUE_TO_CLARIFY, "La data è ancora da chiarire", fields=["due"])
    pages = fields.get("pages") or None
    cur.execute(
        "INSERT INTO app.commitment (household_id, draft_id, kind, subject, title, due_kind, due_date, due_time, "
        "pages_from, pages_to, exercises) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "RETURNING id, created_at",
        (
            household_id, draft_id, fields["kind"], fields["subject"].strip(), fields["title"].strip(), due.kind,
            getattr(due, "date", None), getattr(due, "time", None),
            pages["from"] if pages else None, pages["to"] if pages else None, fields.get("exercises"),
        ),
    )
    c = cur.fetchone()
    cur.execute(
        "UPDATE ingest.draft SET status = 'CONFIRMED', version = version + 1, updated_at = now() WHERE id = %s",
        (draft_id,),
    )
    commitment = Commitment(
        id=c["id"], draft_id=draft_id, kind=fields["kind"], subject=fields["subject"].strip(),
        title=fields["title"].strip(), due=due, pages=pages, exercises=fields.get("exercises"),
        created_at=c["created_at"],
    )
    return to_view(get_row(cur, draft_id)), commitment


def discard(cur: psycopg.Cursor, draft_id: UUID, if_match: int | None) -> DraftView:
    row = get_row(cur, draft_id, lock=True)
    _check_open(row)
    _check_version(row, if_match)
    cur.execute(
        "UPDATE ingest.draft SET status = 'DISCARDED', version = version + 1, updated_at = now() WHERE id = %s",
        (draft_id,),
    )
    return to_view(get_row(cur, draft_id))


def defer(cur: psycopg.Cursor, draft_id: UUID, if_match: int | None) -> DraftView:
    """«Lascia da chiarire» (S1-06c): resta TO_CONFIRM, compare in «Da chiarire»."""
    row = get_row(cur, draft_id, lock=True)
    _check_open(row)
    _check_version(row, if_match)
    if row["deferred_at"] is not None:
        return to_view(row)
    cur.execute(
        "UPDATE ingest.draft SET deferred_at = now(), version = version + 1, updated_at = now() WHERE id = %s",
        (draft_id,),
    )
    return to_view(get_row(cur, draft_id))


def materialize(cur: psycopg.Cursor, household_id: UUID, job: dict, result: ExtractionResult) -> int:
    """Crea le bozze AI di un job. Chiamata nella stessa transazione che porta il job a READY."""
    for d in result.drafts:
        fields: dict[str, Any] = {}
        provenance: dict[str, str] = {}
        sources: dict[str, Any] = {}
        for name in EDITABLE_FIELDS:
            f = getattr(d, name)
            value = f.value
            if hasattr(value, "model_dump"):
                value = value.model_dump(mode="json", by_alias=True)
            fields[name] = value
            if value is not None:
                provenance[name] = "AI"
            sources[name] = {
                "basis": f.basis.value,
                "evidence": [e.model_dump(mode="json") for e in f.evidence],
                "inferenceNote": f.inference_note,
            }
        cur.execute(
            "INSERT INTO ingest.draft (household_id, origin, source_id, job_id, trial_id, slot, fields, provenance, "
            "sources, issues) VALUES (%s, 'AI', %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (job_id, slot) DO NOTHING",
            (household_id, job["source_id"], job["id"], job["trial_id"], d.slot, Jsonb(fields), Jsonb(provenance),
             Jsonb(sources), [i.value for i in d.issues]),
        )
    return len(result.drafts)


def list_commitments(cur: psycopg.Cursor) -> list[Commitment]:
    cur.execute("SELECT * FROM app.commitment ORDER BY created_at, id")
    out = []
    for r in cur.fetchall():
        due: dict[str, Any] = {"kind": r["due_kind"]}
        if r["due_kind"] == "KNOWN":
            due["date"] = r["due_date"].isoformat()
            if r["due_time"]:
                due["time"] = r["due_time"]
        out.append(Commitment(
            id=r["id"], draft_id=r["draft_id"], kind=r["kind"], subject=r["subject"], title=r["title"],
            due=_DUE.validate_python(due),
            pages={"from": r["pages_from"], "to": r["pages_to"]} if r["pages_from"] else None,
            exercises=r["exercises"], created_at=r["created_at"],
        ))
    return out
