"""CR-004 O3: le prove del confronto, come si leggono e quando si cancellano.

Senza dipendenze dal resto della prova: le usano anche le correzioni del testo, la griglia e la cancellazione di una
fonte. Una prova vale solo per le revisioni di turni e griglia da cui viene. Senza la 0021 non c'è niente.
"""

from __future__ import annotations

from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from . import oral_material

RULE_VERSION = "oral-review-1"
COLUMNS = ("id, concept_id, follow_up, turn_id, turns, grid_revision, status, reason, student_quotes, source_quotes, "
           "missing, self_corrected, engine_mode, engine_version, created_at")


def ready(cur: psycopg.Cursor) -> bool:
    """La 0021 è applicata (e con lei le precedenti)."""
    if not oral_material.ready(cur):
        return False
    cur.execute("SELECT to_regclass('app.oral_evidence') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def drop_session(cur: psycopg.Cursor, session_id: UUID) -> None:
    """Materiale, punti o testo se ne vanno: le prove non valgono più."""
    if not ready(cur):
        return
    cur.execute("DELETE FROM app.oral_evidence WHERE session_id = %s", (session_id,))
    cur.execute("UPDATE app.oral_session SET compare_request_id = NULL, source_choices = '[]', "
                "source_conflicts = '[]' WHERE id = %s",
                (session_id,))


def drop_turn(cur: psycopg.Cursor, session_id: UUID, turn_id: UUID) -> None:
    """Il testo di un turno è cambiato: via le prove che lo avevano letto."""
    if not ready(cur):
        return
    cur.execute("DELETE FROM app.oral_evidence WHERE session_id = %s AND turns @> %s",
                (session_id, Jsonb([{"turnId": str(turn_id)}])))
    cur.execute("UPDATE app.oral_session SET compare_request_id = NULL WHERE id = %s", (session_id,))


def turn_states(cur: psycopg.Cursor, session_id: UUID) -> dict[str, dict]:
    cur.execute("SELECT id, ord, role, state, revision, concept_id FROM app.oral_turn WHERE session_id = %s "
                "ORDER BY ord", (session_id,))
    return {str(r["id"]): r for r in cur.fetchall()}


def current(cur: psycopg.Cursor, session_id: UUID, grid_revision: int) -> list[dict]:
    """Le prove ancora valide: griglia di adesso e turni confermati nella revisione letta."""
    cur.execute(f"SELECT {COLUMNS} FROM app.oral_evidence WHERE session_id = %s AND grid_revision = %s",  # noqa: S608
                (session_id, grid_revision))
    rows = cur.fetchall()
    turns = turn_states(cur, session_id)
    ok = lambda t: (s := turns.get(t["turnId"])) and s["state"] == "CONFIRMED" and s["revision"] == t["revision"]  # noqa: E731
    return [r for r in rows if all(ok(t) for t in r["turns"])]


def describe(found: list[dict], concepts: list[dict], sources: list[dict], pasted: str | None,
             choices: list[str]) -> list[dict]:
    """I conflitti tra fonti (solo ID) con le due frasi da mostrare e la scelta dello studente."""
    by_id = {c["concept_id"]: c for c in concepts if not c["excluded"]}
    labels = {str(s["source_id"]): s["label"] for s in sources}
    out = []
    for f in found:
        if any(cid not in by_id for cid in f["concepts"]):
            continue
        options = []
        for cid in f["concepts"]:
            c = by_id[cid]
            ref = next((r for r in c["refs"] if oral_material.ref_available(r, sources, pasted)), c["refs"][0])
            options.append({"conceptId": cid, "title": c["body"]["title"], "sourceId": ref["source_id"],
                            "label": oral_material.PASTED_LABEL if ref["source_id"] == oral_material.PASTED
                            else labels.get(ref["source_id"]), "pageNumber": ref["page_index"] + 1,
                            "printedNumber": ref.get("printed_number"), "quote": ref["quote"]})
        picked = [cid for cid in f["concepts"] if cid in choices]
        out.append({"kind": f["kind"], "options": options, "chosen": picked[0] if len(picked) == 1 else None})
    return out


def view(cur: psycopg.Cursor, session_id: UUID, grid_state: str) -> dict | None:
    """OralComparison per la vista, o None se non c'è un confronto che valga adesso."""
    if grid_state != "CONFIRMED":
        return None
    meta = oral_material.meta(cur, session_id)
    rows = current(cur, session_id, meta["grid_revision"])
    if all(r["follow_up"] for r in rows):  # manca il confronto della risposta: c'è da rifarlo
        return None
    concepts = oral_material.concepts(cur, session_id)
    by_id = {c["concept_id"]: c for c in concepts}
    sources, pasted = oral_material.chosen(cur, session_id), meta["pasted_text"]
    labels = {str(s["source_id"]): s["label"] for s in sources} | {
        oral_material.PASTED: oral_material.PASTED_LABEL}
    cur.execute("SELECT source_choices, source_conflicts FROM app.oral_session WHERE id = %s", (session_id,))
    session = cur.fetchone()
    results = []
    for r in sorted(rows, key=lambda r: (by_id[r["concept_id"]]["ord"], r["follow_up"])):
        c = by_id[r["concept_id"]]
        parts = {x["id"]: x["label"] for x in (*c["body"].get("elements", []), *c["body"].get("relations", []))}
        pages = {(x["source_id"], x["page_index"]): x.get("printed_number") for x in c["refs"]}
        results.append({
            "id": r["id"], "conceptId": r["concept_id"], "title": c["body"]["title"], "status": r["status"],
            "reason": r["reason"], "selfCorrected": r["self_corrected"], "turnId": r["turn_id"],
            "studentQuotes": [q["quote"] for q in r["student_quotes"]],
            "sourceQuotes": [{"sourceId": q["source_id"], "label": labels.get(q["source_id"]),
                              "pageNumber": q["page_index"] + 1,
                              "printedNumber": pages.get((q["source_id"], q["page_index"])), "quote": q["quote"]}
                             for q in r["source_quotes"]],
            "missing": [parts[m] for m in r["missing"] if m in parts], "followUp": r["follow_up"]})
    spontaneous = {t["turnId"] for r in rows if not r["follow_up"] for t in r["turns"]}
    turns = turn_states(cur, session_id)
    outdated = any(t["role"] == "STUDENT" and t["state"] == "CONFIRMED" and not t["concept_id"]
                   and tid not in spontaneous for tid, t in turns.items())
    newest = max(rows, key=lambda r: r["created_at"])
    found = describe(session["source_conflicts"], concepts, sources, pasted, session["source_choices"])
    return {"mode": newest["engine_mode"], "engineVersion": newest["engine_version"], "createdAt": newest["created_at"],
            "outdated": outdated, "results": results, "conflicts": found}
