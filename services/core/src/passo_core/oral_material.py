"""CR-004 O2: ciò che una prova orale conserva del materiale (pagine scelte, appunti incollati, griglia).

Qui stanno le letture e la pulizia, senza dipendenze dal resto della prova: le usano anche la cancellazione di una
fonte e la scadenza. Con la sola 0019 applicata non c'è niente di tutto questo (ready() è falso).
"""

from __future__ import annotations

import hashlib
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.hint import squash

PASTED = "pasted"  # ID degli appunti incollati nei riferimenti
PASTED_LABEL = "Appunti incollati"


def ready(cur: psycopg.Cursor) -> bool:
    """La 0020 è applicata."""
    cur.execute("SELECT to_regclass('app.oral_source') IS NOT NULL AND to_regclass('app.oral_concept') IS NOT NULL "
                "AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def meta(cur: psycopg.Cursor, session_id: UUID) -> dict:
    cur.execute("SELECT materials_revision, pasted_text, grid_revision, grid_state, grid_confirmed_revision, "
                "grid_request_id FROM app.oral_session WHERE id = %s", (session_id,))
    return cur.fetchone()


def chosen(cur: psycopg.Cursor, session_id: UUID) -> list[dict]:
    """Le fonti scelte con lo stato di oggi: disponibile solo se è la stessa versione di quando è stata scelta."""
    cur.execute("SELECT o.source_id, o.source_sha, o.page_index, coalesce(s.label, cat.label) AS label, "
                "(s.status = 'READY' AND s.sha256 = o.source_sha) AS available "
                "FROM app.oral_source o LEFT JOIN ingest.source s ON s.id = o.source_id "
                "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id "
                "WHERE o.session_id = %s ORDER BY o.ord", (session_id,))
    out = cur.fetchall()
    for row in out:
        row["available"] = bool(row["available"])
        row["pages"] = source_pages(cur, row["source_id"], row["page_index"]) if row["available"] else [
            {"page_index": i, "printed_number": None, "text": None} for i in row["page_index"]]
    return out


def source_pages(cur: psycopg.Cursor, source_id: UUID, indexes: list[int] | None = None) -> list[dict]:
    cur.execute("SELECT page_index, printed_number, text FROM ingest.source_page WHERE source_id = %s "
                "ORDER BY page_index", (source_id,))
    rows = {r["page_index"]: r for r in cur.fetchall()}
    wanted = sorted(rows) if indexes is None else indexes
    # Una foto del catalogo non ha righe di pagina: c'è, ma senza testo.
    return [rows.get(i, {"page_index": i, "printed_number": None, "text": None}) for i in wanted]


def readable(sources: list[dict], pasted: str | None) -> list[dict]:
    """Le pagine con testo, nel formato che riceve il motore. Niente testo, niente confronto."""
    out = [{"source_id": str(s["source_id"]), "source_sha": s["source_sha"], "page_index": p["page_index"],
            "printed_number": p["printed_number"], "text": p["text"]}
           for s in sources if s["available"] for p in s["pages"] if (p["text"] or "").strip()]
    if pasted:
        out.append({"source_id": PASTED, "source_sha": sha(pasted), "page_index": 0, "printed_number": None,
                    "text": pasted})
    return out


def concepts(cur: psycopg.Cursor, session_id: UUID) -> list[dict]:
    cur.execute("SELECT concept_id, ord, body, refs, excluded, edited, origin FROM app.oral_concept "
                "WHERE session_id = %s ORDER BY ord", (session_id,))
    return cur.fetchall()


def ref_available(ref: dict, sources: list[dict], pasted: str | None) -> bool:
    """Il passo citato c'è ancora, nella stessa versione e dentro le pagine scelte."""
    if ref.get("gone"):
        return False
    if ref["source_id"] == PASTED:
        return bool(pasted) and ref["source_sha"] == sha(pasted) and squash(ref["quote"]) in squash(pasted)
    return any(str(s["source_id"]) == ref["source_id"] and s["available"] and s["source_sha"] == ref["source_sha"]
               and ref["page_index"] in s["page_index"] for s in sources)


def view_fields(cur: psycopg.Cursor, session_id: UUID) -> dict:
    """I campi O2 di OralSessionView."""
    m = meta(cur, session_id)
    sources, pasted = chosen(cur, session_id), m["pasted_text"]
    by_id = {str(s["source_id"]): s for s in sources}
    items, lost = [], False
    for c in concepts(cur, session_id):
        refs = []
        for r in c["refs"]:
            # Di una prova chiusa restano solo titolo e pagina (quote vuota): non è un passo perso.
            ok = not r.get("gone") and (not r["quote"] or ref_available(r, sources, pasted))
            refs.append({
                "sourceId": r["source_id"],
                "label": PASTED_LABEL if r["source_id"] == PASTED else (by_id.get(r["source_id"]) or {}).get("label"),
                "pageNumber": r["page_index"] + 1, "printedNumber": r.get("printed_number"),
                "quote": r["quote"] or None, "available": ok})
        lost = lost or (not c["excluded"] and not any(r["available"] for r in refs))
        items.append({"id": c["concept_id"], "title": c["body"]["title"], "idea": c["body"].get("idea", ""),
                      "excluded": c["excluded"], "edited": c["edited"], "origin": c["origin"], "refs": refs})
    state = m["grid_state"]
    if state in ("DRAFT", "CONFIRMED") and (lost or any(not s["available"] for s in sources)):
        state = "STALE"
    blocked = None
    if not sources and not pasted:
        blocked = "NO_SOURCE"
    elif not readable(sources, pasted):
        blocked = "NO_TEXT" if all(s["available"] for s in sources) else "GRID_STALE"
    elif state == "STALE":
        blocked = "GRID_STALE"
    elif state != "CONFIRMED":
        blocked = "GRID_NOT_CONFIRMED"
    return {
        "grid": {"state": state, "revision": m["grid_revision"],
                 "reconfirm": m["grid_confirmed_revision"] is not None and state != "CONFIRMED", "concepts": items},
        "materials": [{"sourceId": s["source_id"], "label": s["label"], "available": s["available"],
                       "pages": [{"pageNumber": p["page_index"] + 1, "printedNumber": p["printed_number"],
                                  "hasText": bool((p["text"] or "").strip())} for p in s["pages"]]}
                      for s in sources],
        "pastedText": pasted, "compareReady": blocked is None, "compareBlocked": blocked}


# --- pulizia ----------------------------------------------------------------------------------------------------------


def _strip(body: dict) -> dict:
    """Toglie tutto ciò che viene dalla fonte. Resta il titolo; l'idea solo se l'ha riscritta lo studente."""
    return {"title": body["title"], "idea": body.get("idea", "") if body.get("idea_edited") else "",
            "idea_edited": bool(body.get("idea_edited"))}


def drop_texts(cur: psycopg.Cursor, session_id: UUID) -> None:
    """Il testo della prova se ne va: restano solo i riferimenti minimi (titolo, pagina, sha)."""
    cur.execute("DELETE FROM app.oral_concept WHERE session_id = %s AND excluded", (session_id,))
    for c in concepts(cur, session_id):
        cur.execute("UPDATE app.oral_concept SET body = %s, refs = %s WHERE session_id = %s AND concept_id = %s",
                    (Jsonb({"title": c["body"]["title"], "idea": ""}),
                     Jsonb([{k: r.get(k) for k in ("source_id", "source_sha", "page_index", "printed_number", "gone")}
                            | {"quote": ""} for r in c["refs"]]), session_id, c["concept_id"]))
    cur.execute("UPDATE app.oral_session SET pasted_text = NULL, grid_request_id = NULL WHERE id = %s", (session_id,))


def drop_all(cur: psycopg.Cursor, session_id: UUID) -> None:
    cur.execute("DELETE FROM app.oral_concept WHERE session_id = %s", (session_id,))
    cur.execute("DELETE FROM app.oral_source WHERE session_id = %s", (session_id,))
    cur.execute("UPDATE app.oral_session SET pasted_text = NULL, grid_request_id = NULL, grid_state = 'NONE', "
                "grid_confirmed_revision = NULL WHERE id = %s", (session_id,))


def forget_source(cur: psycopg.Cursor, source_id: UUID, *, dry_run: bool) -> int:
    """B19: eliminando una fonte spariscono le sue citazioni dalle griglie. Restituisce quanti punti la citavano."""
    if not ready(cur):
        return 0
    cites = Jsonb([{"source_id": str(source_id)}])
    cur.execute("SELECT count(*) AS n FROM app.oral_concept WHERE refs @> %s", (cites,))
    found = cur.fetchone()["n"]
    if dry_run:
        return found
    cur.execute("SELECT session_id FROM app.oral_source WHERE source_id = %s UNION "
                "SELECT session_id FROM app.oral_concept WHERE refs @> %s ORDER BY 1", (source_id, cites))
    for session_id in [r["session_id"] for r in cur.fetchall()]:
        # Prima la riga della prova: proposte e correzioni in corso aspettano.
        cur.execute("UPDATE app.oral_session SET revision = revision + 1, grid_request_id = NULL, "
                    "grid_revision = grid_revision + (grid_state <> 'NONE')::int, "
                    "grid_state = CASE WHEN grid_state = 'NONE' THEN 'NONE' ELSE 'STALE' END WHERE id = %s",
                    (session_id,))
        cur.execute("SELECT to_regclass('app.oral_evidence') IS NOT NULL AS ready")
        if cur.fetchone()["ready"]:  # le prove citano la fonte
            cur.execute("DELETE FROM app.oral_evidence WHERE session_id = %s", (session_id,))
            cur.execute("UPDATE app.oral_session SET compare_request_id = NULL, source_choices = '[]', "
                        "source_conflicts = '[]' WHERE id = %s",
                        (session_id,))
        for c in concepts(cur, session_id):
            if not any(r["source_id"] == str(source_id) for r in c["refs"]):
                continue
            refs = [r | {"quote": "", "gone": True} if r["source_id"] == str(source_id) else r for r in c["refs"]]
            cur.execute("UPDATE app.oral_concept SET body = %s, refs = %s WHERE session_id = %s AND concept_id = %s",
                        (Jsonb(_strip(c["body"])), Jsonb(refs), session_id, c["concept_id"]))
    return found
