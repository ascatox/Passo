"""CR-004 O4: riscontro, «Ripeti solo questo punto», contestazione ed esiti conservati (OR10-OR12).

Le regole del riscontro sono in domain/oral_review.py. Senza la 0022 non c'è niente di tutto questo.
"""

from __future__ import annotations

from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.errors import ErrorCode

from . import oral_evidence, oral_hint, oral_material
from .domain import oral_ask as ask_rules
from .domain import oral_review as rules
from .errors import ApiError


def ready(cur: psycopg.Cursor) -> bool:
    """La 0022 è applicata (e con lei le precedenti)."""
    if not oral_evidence.ready(cur):
        return False
    cur.execute("SELECT to_regclass('app.oral_outcome') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def require(cur: psycopg.Cursor) -> None:
    if not ready(cur):
        raise ApiError(404, ErrorCode.NOT_FOUND)


# --- domanda su un punto ----------------------------------------------------------------------------------------------


def question(body: dict, used: set[str]) -> dict | None:
    """La domanda del materiale per questo punto, una non ancora fatta. Un'idea riscritta non ne ha di valide."""
    if body.get("idea_edited"):
        return None
    ordered = sorted(body.get("questions") or [], key=lambda q: q["variant"])
    return next((q for q in ordered if q["id"] not in used), ordered[0] if ordered else None)


def used_questions(cur: psycopg.Cursor, session_id: UUID) -> set[str]:
    cur.execute("SELECT question->>'id' AS id FROM app.oral_turn WHERE session_id = %s AND question IS NOT NULL",
                (session_id,))
    return {r["id"] for r in cur.fetchall()}


def turn_question(cur: psycopg.Cursor, session_id: UUID, concept_id: str) -> dict | None:
    """Il punto da ripetere dev'essere tra quelli confermati. Restituisce la domanda da salvare con il turno."""
    meta = oral_material.meta(cur, session_id)
    row = next((c for c in oral_material.concepts(cur, session_id)
                if c["concept_id"] == concept_id and not c["excluded"]), None)
    if meta["grid_state"] != "CONFIRMED" or row is None:
        raise ApiError(409, ErrorCode.ORAL_COMPARE, "Questo punto non è tra quelli da confrontare")
    return question(row["body"], used_questions(cur, session_id))


# --- riscontro --------------------------------------------------------------------------------------------------------


def contests(cur: psycopg.Cursor, session_id: UUID) -> dict[UUID, tuple[bool, str | None]]:
    cur.execute("SELECT id, contested, contest_note FROM app.oral_evidence WHERE session_id = %s", (session_id,))
    return {r["id"]: (r["contested"], r["contest_note"]) for r in cur.fetchall()}


def _page(concept: dict) -> int | None:
    ref = next((r for r in concept["refs"] if r["source_id"] != oral_material.PASTED), None)
    return (ref.get("printed_number") or ref["page_index"] + 1) if ref else None


def _points(cur: psycopg.Cursor, session_id: UUID, rows: list[dict]) -> list[rules.Point]:
    concepts = {c["concept_id"]: c for c in oral_material.concepts(cur, session_id)}
    flags = contests(cur, session_id)
    used = used_questions(cur, session_id)
    helps = oral_hint.by_evidence(cur, session_id, rows) if oral_hint.ready(cur) else {}
    by_concept: dict[str, dict[bool, dict]] = {}
    for r in rows:
        by_concept.setdefault(r["concept_id"], {})[r["follow_up"]] = r
    out = []
    for cid, pair in by_concept.items():
        first, after, c = pair.get(False), pair.get(True), concepts[cid]
        if first is None:
            continue  # senza il primo esito non c'è un confronto da completare
        latest = after or first
        # Il titolo può contenere la risposta: senza una domanda sicura se ne fa una generica.
        q = question(c["body"], used) or ask_rules.questions(c["body"], cid, _page(c))[0]
        out.append(rules.Point(
            concept_id=cid, title=c["body"]["title"], relevance=c["body"].get("relevance", 2), ord=c["ord"],
            first=first["status"], after=after["status"] if after else None, reason=latest["reason"],
            contested=flags.get(latest["id"], (False, None))[0],
            mentioned=any(r["student_quotes"] for r in pair.values()), question=q["text"],
            help=helps.get(latest["id"]) if latest["student_quotes"] else None))
    return out


def _item(p: rules.Point) -> dict:
    return {"conceptId": p.concept_id, "title": p.title, "first": p.first, "after": p.after, "reason": p.reason,
            "help": p.help if p.help != ask_rules.ALONE else None}


def view(cur: psycopg.Cursor, session_id: UUID) -> dict | None:
    """OralReview dalle prove valide, o None."""
    rows = oral_evidence.current(cur, session_id, oral_material.meta(cur, session_id)["grid_revision"])
    points = _points(cur, session_id, rows)
    if not points:
        return None
    out = rules.build(points)
    return {"headline": out["headline"], "next": out["next"],
            **{k: [_item(p) for p in out[k]] for k in ("good", "priorities", "others", "contested")}}


def contest(cur: psycopg.Cursor, session_id: UUID, evidence_id: UUID, contested: bool, note: str | None) -> None:
    """Contestare sospende gli effetti dell'osservazione: resta visibile, ma non conta."""
    cur.execute("UPDATE app.oral_evidence SET contested = %s, contest_note = %s WHERE id = %s AND session_id = %s",
                (contested, (note or "").strip() or None if contested else None, evidence_id, session_id))
    if not cur.rowcount:
        raise ApiError(404, ErrorCode.NOT_FOUND)


# --- esiti conservati -------------------------------------------------------------------------------------------------


def keep(cur: psycopg.Cursor, household_id: UUID, session_id: UUID, concept_ids: list[str]) -> None:
    """Alla chiusura: solo i punti scelti, senza frasi."""
    meta = oral_material.meta(cur, session_id)
    if meta["grid_state"] != "CONFIRMED":
        return
    rows = oral_evidence.current(cur, session_id, meta["grid_revision"])
    concepts = {c["concept_id"]: c for c in oral_material.concepts(cur, session_id)}
    for p in _points(cur, session_id, rows):
        if p.concept_id not in concept_ids:
            continue
        refs = [{k: r.get(k) for k in ("source_id", "source_sha", "page_index", "printed_number")}
                for r in concepts[p.concept_id]["refs"]]
        with_help = oral_hint.ready(cur)
        cur.execute("INSERT INTO app.oral_outcome (household_id, session_id, concept_id, ord, title, first_status, "
                    "after_status, contested, refs, rule_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (session_id, concept_id) DO NOTHING",
                    (household_id, session_id, p.concept_id, p.ord, p.title, p.first, p.after, p.contested,
                     Jsonb(refs), oral_evidence.RULE_VERSION))
        if with_help and p.help:
            cur.execute("UPDATE app.oral_outcome SET autonomy = %s WHERE session_id = %s AND concept_id = %s",
                        (p.help, session_id, p.concept_id))


def outcomes(cur: psycopg.Cursor, session_id: UUID) -> list[dict]:
    cur.execute("SELECT concept_id, title, first_status, after_status, contested, refs, created_at "
                "FROM app.oral_outcome WHERE session_id = %s ORDER BY ord", (session_id,))
    found = cur.fetchall()
    helps: dict[str, str] = {}
    if oral_hint.ready(cur):
        cur.execute("SELECT concept_id, autonomy FROM app.oral_outcome WHERE session_id = %s", (session_id,))
        helps = {r["concept_id"]: r["autonomy"] for r in cur.fetchall()}
    out = []
    for r in found:
        pages = []
        for ref in r["refs"]:
            label, available = oral_material.PASTED_LABEL, False
            if ref["source_id"] != oral_material.PASTED:
                cur.execute("SELECT coalesce(s.label, cat.label) AS label, "
                            "(s.status = 'READY' AND s.sha256 = %s) AS available FROM ingest.source s "
                            "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id WHERE s.id = %s",
                            (ref["source_sha"], ref["source_id"]))
                source = cur.fetchone()
                label = source["label"] if source else None
                available = bool(source and source["available"])
            pages.append({"sourceId": ref["source_id"], "label": label, "pageNumber": ref["page_index"] + 1,
                          "printedNumber": ref.get("printed_number"), "available": available})
        out.append({"conceptId": r["concept_id"], "title": r["title"], "first": r["first_status"],
                    "after": r["after_status"], "contested": r["contested"], "pages": pages,
                    "autonomy": helps.get(r["concept_id"]),
                    "createdAt": r["created_at"]})
    return out


def drop(cur: psycopg.Cursor, session_id: UUID) -> None:
    if ready(cur):
        cur.execute("DELETE FROM app.oral_outcome WHERE session_id = %s", (session_id,))
