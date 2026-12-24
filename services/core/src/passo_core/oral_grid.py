"""CR-004 O2: materiale della prova e griglia dei concetti attesi (OR04-OR06).

Il motore propone i punti dalle sole pagine scelte; il core controlla ogni citazione prima di salvarla. La chiamata
al motore avviene fuori dalla transazione: al ritorno si scrive solo se materiale e fonti sono ancora quelli di prima.
Ogni modifica alla griglia aumenta grid_revision e richiede una nuova conferma del perimetro.

Ordine dei blocchi: prima le fonti (FOR SHARE), poi la prova, come nella cancellazione di una fonte.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx
import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from passo_contracts.api import (
    OralConceptAdd,
    OralConceptPatch,
    OralMaterials,
    OralMaterialsPut,
    OralSessionView,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.hint import squash
from passo_contracts.oral import (
    MAX_CONCEPTS,
    ConceptsEnvelope,
    ConceptsRequest,
    OralRejected,
    validate_concepts,
)

from . import documents, oral, oral_evidence, oral_material, profiles
from .errors import ApiError
from .settings import Settings

log = logging.getLogger("passo.core.oral")

MAX_PAGES = 20
MAX_ROWS = 14  # punti in griglia, esclusi compresi


def require(cur: psycopg.Cursor) -> None:
    if not oral_material.ready(cur):
        raise ApiError(404, ErrorCode.NOT_FOUND)


def _lock_sources(cur: psycopg.Cursor, ids: list[UUID]) -> dict[UUID, dict]:
    """Le fonti pronte di questa famiglia, ferme fino alla fine della transazione."""
    if not ids:
        return {}
    cur.execute("SELECT id, sha256, page_count FROM ingest.source WHERE id = ANY(%s) AND status = 'READY' "
                "ORDER BY id FOR SHARE", (ids,))
    return {r["id"]: r for r in cur.fetchall()}


def _session_sources(cur: psycopg.Cursor, session_id: UUID) -> list[UUID]:
    cur.execute("SELECT source_id FROM app.oral_source WHERE session_id = %s", (session_id,))
    return [r["source_id"] for r in cur.fetchall()]


# --- materiale disponibile --------------------------------------------------------------------------------------------


def _same(a: str | None, b: str) -> bool:
    return a is not None and a.strip().casefold() == b.strip().casefold()


def materials(cur: psycopg.Cursor, profile_id: UUID, subject: str, plan_id: UUID | None,
              block_seq: int | None) -> OralMaterials:
    """Fonti della famiglia con le loro pagine e, se il legame è affidabile, quella già pronta.

    Affidabile: fonte già usata nelle sessioni dello stesso impegno, pagine del compito presenti in una fonte della
    stessa materia, oppure l'ultima usata per ripetere la stessa materia. Mai una fonte di un'altra materia."""
    profiles.get(cur, profile_id)
    cur.execute("SELECT s.id, coalesce(s.label, cat.label) AS label, cat.subject FROM ingest.source s "
                "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id WHERE s.status = 'READY' "
                "ORDER BY s.created_at DESC LIMIT 100")
    sources = []
    for r in cur.fetchall():
        pages = oral_material.source_pages(cur, r["id"])
        if not pages:
            continue
        sources.append({"sourceId": r["id"], "label": r["label"], "subject": r["subject"],
                        "sameSubject": _same(r["subject"], subject),
                        "pages": [{"pageNumber": p["page_index"] + 1, "printedNumber": p["printed_number"],
                                   "hasText": bool((p["text"] or "").strip())} for p in pages]})
    sources.sort(key=lambda s: not s["sameSubject"])
    by_id = {s["sourceId"]: s for s in sources}
    suggested: list[dict] = []

    def suggest(source_id: UUID, pages: list[int] | None, reason: str, *, linked: bool = False) -> None:
        s = by_id.get(source_id)
        if s is None or any(x["sourceId"] == source_id for x in suggested):
            return
        # Senza materia nota vale solo un legame esplicito con lo stesso impegno.
        if not (s["sameSubject"] or (linked and s["subject"] is None)):
            return
        readable = [p["pageNumber"] for p in s["pages"] if p["hasText"]]
        wanted = [p for p in readable if pages is None or p in pages]
        if wanted:
            suggested.append({"sourceId": source_id, "pages": wanted[:MAX_PAGES], "reason": reason})

    commitment = None
    if plan_id is not None and block_seq is not None:
        cur.execute("SELECT c.id, c.subject, c.pages_from, c.pages_to FROM app.plan p "
                    "JOIN app.plan_block b ON b.plan_id = p.id JOIN app.commitment c ON c.id = b.commitment_id "
                    "WHERE p.id = %s AND p.profile_id = %s AND b.seq = %s", (plan_id, profile_id, block_seq))
        commitment = cur.fetchone()
        if commitment is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        if not _same(commitment["subject"], subject):
            commitment = None
    if commitment is not None:
        cur.execute("SELECT ss.source_id FROM app.session_source ss JOIN app.study_session s ON s.id = ss.session_id "
                    "LEFT JOIN app.plan_block b ON b.plan_id = s.plan_id AND b.seq = s.block_seq "
                    "WHERE s.profile_id = %s AND (b.commitment_id = %s OR s.commitment_id = %s) "
                    "ORDER BY ss.added_at DESC", (profile_id, commitment["id"], commitment["id"]))
        for r in cur.fetchall():
            suggest(r["source_id"], None, "PLAN_SESSION", linked=True)
        cur.execute("SELECT o.source_id, o.page_index FROM app.oral_source o "
                    "JOIN app.oral_session s ON s.id = o.session_id "
                    "JOIN app.plan_block b ON b.plan_id = s.plan_id AND b.seq = s.block_seq "
                    "WHERE s.profile_id = %s AND b.commitment_id = %s ORDER BY s.created_at DESC",
                    (profile_id, commitment["id"]))
        for r in cur.fetchall():
            suggest(r["source_id"], [i + 1 for i in r["page_index"]], "PLAN_SESSION", linked=True)
        if commitment["pages_from"] is not None:
            for s in sources:
                wanted = [p["pageNumber"] for p in s["pages"] if p["printedNumber"] is not None
                          and commitment["pages_from"] <= p["printedNumber"] <= commitment["pages_to"]]
                if wanted:
                    suggest(s["sourceId"], wanted, "COMMITMENT_PAGES")
    cur.execute("SELECT o.source_id, o.page_index FROM app.oral_source o "
                "JOIN app.oral_session s ON s.id = o.session_id "
                "WHERE s.profile_id = %s AND lower(btrim(s.subject)) = lower(btrim(%s)) "
                "ORDER BY s.created_at DESC LIMIT 20", (profile_id, subject))
    for r in cur.fetchall():
        suggest(r["source_id"], [i + 1 for i in r["page_index"]], "SAME_SUBJECT_LAST_USED")
    return OralMaterials.model_validate({"suggested": suggested[:3], "sources": sources})


def put_materials(cur: psycopg.Cursor, settings: Settings, household_id: UUID, session_id: UUID,
                  body: OralMaterialsPut) -> OralSessionView:
    wanted = {s.source_id: sorted({p - 1 for p in s.pages}) for s in body.sources}
    if len(wanted) != len(body.sources) or sum(map(len, wanted.values())) > MAX_PAGES:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, f"Al massimo {MAX_PAGES} pagine, ogni fonte una volta")
    oral._session(cur, session_id, lock=False)  # prova di un'altra famiglia: 404 prima di guardare le fonti
    ready = _lock_sources(cur, list(wanted))
    for source_id, pages in wanted.items():
        source = ready.get(source_id)
        if source is None:
            raise ApiError(422, ErrorCode.SOURCE_NOT_READY, "Materiale non disponibile")
        if pages[-1] >= max(1, len(oral_material.source_pages(cur, source_id))):
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Pagina inesistente")
    s = oral._open(cur, session_id)
    m = oral_material.meta(cur, session_id)
    pasted = (body.pasted_text or "").strip() or None
    cur.execute("SELECT source_id, source_sha, page_index FROM app.oral_source WHERE session_id = %s ORDER BY ord",
                (session_id,))
    old = {r["source_id"]: (r["source_sha"], r["page_index"]) for r in cur.fetchall()}
    new = {sid: (ready[sid]["sha256"], pages) for sid, pages in wanted.items()}
    if old == new and m["pasted_text"] == pasted:  # invio ripetuto: nulla da fare
        return oral.view(cur, settings, session_id)
    if body.revision != s["revision"]:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "La prova è cambiata: rileggila prima di salvare",
                       current_revision=s["revision"])
    cur.execute("DELETE FROM app.oral_source WHERE session_id = %s", (session_id,))
    for ord_, (source_id, (sha256, pages)) in enumerate(new.items()):
        cur.execute("INSERT INTO app.oral_source (household_id, session_id, ord, source_id, source_sha, page_index) "
                    "VALUES (%s, %s, %s, %s, %s, %s)", (household_id, session_id, ord_, source_id, sha256, pages))
    # Materiale nuovo, griglia nuova: i punti di prima non valgono più.
    cur.execute("DELETE FROM app.oral_concept WHERE session_id = %s", (session_id,))
    oral_evidence.drop_session(cur, session_id)
    cur.execute("UPDATE app.oral_session SET pasted_text = %s, materials_revision = materials_revision + 1, "
                "grid_request_id = NULL, grid_revision = grid_revision + (grid_state <> 'NONE')::int, "
                "grid_state = CASE WHEN grid_state = 'NONE' THEN 'NONE' ELSE 'STALE' END WHERE id = %s",
                (pasted, session_id))
    oral._touch(cur, session_id)
    return oral.view(cur, settings, session_id)


# --- proposta ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Pending:
    request: ConceptsRequest
    materials_revision: int
    grid_revision: int
    source_ids: list[UUID]


def prepare(cur: psycopg.Cursor, session_id: UUID, request_id: UUID, synthetic: bool = False) -> Pending | None:
    """None: questa richiesta ha già scritto la griglia (doppio invio)."""
    s = oral._open(cur, session_id)
    m = oral_material.meta(cur, session_id)
    if m["grid_request_id"] == request_id:
        return None
    pages = oral_material.readable(oral_material.chosen(cur, session_id), m["pasted_text"])
    if not pages:
        raise ApiError(409, ErrorCode.ORAL_GRID, "Aggiungi il materiale per confrontare la tua spiegazione")
    for p in pages:
        p["text"] = p["text"][:20000]
    allow = synthetic or documents.active(cur)  # famiglie vere: nulla a terzi senza il consenso ai documenti
    request = ConceptsRequest.model_validate({
        "request_id": request_id, "allow_provider": allow, "subject": s["subject"], "topic": s["topic"],
        "pages": pages[:MAX_PAGES]})
    return Pending(request, m["materials_revision"], m["grid_revision"], _session_sources(cur, session_id))


def ask(settings: Settings, ai: httpx.Client, pending: Pending) -> ConceptsEnvelope:
    """Il motore propone; si accetta solo una risposta in cui ogni frase sta davvero nella pagina indicata."""
    try:
        r = ai.post("/internal/v1/oral/concepts", json=pending.request.model_dump(mode="json"),
                    timeout=settings.hint_timeout_s, headers={"X-Passo-Service-Token": settings.service_token})
        r.raise_for_status()
        envelope = ConceptsEnvelope.model_validate(r.json())
        validate_concepts(envelope.output, pending.request)
    except (httpx.HTTPError, ValueError, ValidationError, OralRejected) as exc:
        log.warning("punti non proposti: %s", type(exc).__name__)
        raise ApiError(503, ErrorCode.ORAL_GRID_UNAVAILABLE,
                       "Non riesco a proporre i punti adesso: riprova, oppure aggiungili tu") from None
    return envelope


def _changed_material() -> ApiError:
    return ApiError(409, ErrorCode.ORAL_MATERIAL_CHANGED,
                    "Il materiale è cambiato mentre preparavo i punti: controlla le pagine e riprova")


def store(cur: psycopg.Cursor, settings: Settings, household_id: UUID, session_id: UUID, pending: Pending,
          envelope: ConceptsEnvelope) -> OralSessionView:
    _lock_sources(cur, pending.source_ids)
    oral._open(cur, session_id)  # scartata nel frattempo: 410, non si ricrea niente
    m = oral_material.meta(cur, session_id)
    if m["grid_request_id"] == pending.request.request_id:
        return oral.view(cur, settings, session_id)
    if m["materials_revision"] != pending.materials_revision or m["grid_revision"] != pending.grid_revision:
        raise _changed_material()
    now = oral_material.readable(oral_material.chosen(cur, session_id), m["pasted_text"])
    if {(p["source_id"], p["page_index"], p["source_sha"]) for p in now} != {
            (p.source_id, p.page_index, p.source_sha) for p in pending.request.pages} and len(now) <= MAX_PAGES:
        raise _changed_material()
    cur.execute("DELETE FROM app.oral_concept WHERE session_id = %s", (session_id,))
    oral_evidence.drop_session(cur, session_id)
    for ord_, c in enumerate(envelope.output.concepts):
        data = c.model_dump(mode="json")
        refs = data.pop("refs")
        concept_id = data.pop("concept_id")
        cur.execute("INSERT INTO app.oral_concept (household_id, session_id, concept_id, ord, body, refs, origin) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (household_id, session_id, concept_id, ord_, Jsonb(data), Jsonb(refs), c.origin.value))
    cur.execute("UPDATE app.oral_session SET grid_state = 'DRAFT', grid_revision = grid_revision + 1, "
                "grid_request_id = %s WHERE id = %s", (pending.request.request_id, session_id))
    oral._touch(cur, session_id)
    return oral.view(cur, settings, session_id)


# --- correzioni e conferma --------------------------------------------------------------------------------------------


def _expect(m: dict, revision: int) -> None:
    if revision != m["grid_revision"]:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "I punti sono cambiati: rileggili prima di salvare",
                       current_revision=m["grid_revision"])


def _bump(cur: psycopg.Cursor, session_id: UUID, state: str) -> None:
    oral_evidence.drop_session(cur, session_id)
    cur.execute("UPDATE app.oral_session SET grid_state = %s, grid_revision = grid_revision + 1 WHERE id = %s",
                (state, session_id))
    oral._touch(cur, session_id)


def patch(cur: psycopg.Cursor, settings: Settings, session_id: UUID, concept_id: str,
          body: OralConceptPatch) -> OralSessionView:
    oral._open(cur, session_id)
    m = oral_material.meta(cur, session_id)
    row = next((c for c in oral_material.concepts(cur, session_id) if c["concept_id"] == concept_id), None)
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    data = dict(row["body"])
    excluded = row["excluded"] if body.excluded is None else body.excluded
    title = data["title"] if body.title is None else body.title.strip()
    idea = data.get("idea", "") if body.idea is None else body.idea.strip()
    if (excluded, title, idea) == (row["excluded"], data["title"], data.get("idea", "")):
        return oral.view(cur, settings, session_id)  # ripetizione: nulla cambia
    _expect(m, body.revision)
    if row["excluded"] and not excluded:
        _room(cur, session_id)
    edited = row["edited"] or (title, idea) != (data["title"], data.get("idea", ""))
    if idea != data.get("idea", ""):
        data["idea_edited"] = True
    data.update(title=title, idea=idea)
    cur.execute("UPDATE app.oral_concept SET body = %s, excluded = %s, edited = %s "
                "WHERE session_id = %s AND concept_id = %s", (Jsonb(data), excluded, edited, session_id, concept_id))
    _bump(cur, session_id, "STALE" if m["grid_state"] == "STALE" else "DRAFT")
    return oral.view(cur, settings, session_id)


def _room(cur: psycopg.Cursor, session_id: UUID) -> None:
    rows = oral_material.concepts(cur, session_id)
    if sum(not c["excluded"] for c in rows) >= MAX_CONCEPTS:
        raise ApiError(409, ErrorCode.ORAL_GRID, f"Al massimo {MAX_CONCEPTS} punti: prima escludine uno")


def add(cur: psycopg.Cursor, settings: Settings, household_id: UUID, session_id: UUID,
        body: OralConceptAdd) -> OralSessionView:
    """Un punto aggiunto dallo studente: la frase deve stare davvero in una pagina scelta."""
    _lock_sources(cur, _session_sources(cur, session_id))
    oral._open(cur, session_id)
    m = oral_material.meta(cur, session_id)
    pages = oral_material.readable(oral_material.chosen(cur, session_id), m["pasted_text"])
    quote = squash(body.quote)
    page = next((p for p in pages if p["source_id"] == body.source_id and p["page_index"] == body.page_number - 1
                 and quote in squash(p["text"])), None)
    if page is None or len(quote) < 3:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "La frase deve essere copiata da una pagina scelta")
    rows = oral_material.concepts(cur, session_id)
    for c in rows:
        if any((r["source_id"], r["page_index"], r["quote"]) == (body.source_id, body.page_number - 1, quote)
               for r in c["refs"]):
            return oral.view(cur, settings, session_id)  # quella frase è già un punto
    _expect(m, body.revision)
    _room(cur, session_id)
    if len(rows) >= MAX_ROWS:
        raise ApiError(409, ErrorCode.ORAL_GRID, "Troppi punti in questa prova")
    title = (body.title or "").strip() or (quote if len(quote) <= 60 else quote[:57].rsplit(" ", 1)[0] + "…")
    data = {"title": title, "idea": quote[:500], "elements": [], "relations": [], "relevance": 2, "questions": [],
            "hints": [], "links": [], "origin": "STUDENT"}
    ref = {"source_id": page["source_id"], "source_sha": page["source_sha"], "page_index": page["page_index"],
           "printed_number": page["printed_number"], "paragraph": None, "quote": quote}
    cur.execute("INSERT INTO app.oral_concept (household_id, session_id, concept_id, ord, body, refs, origin) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'STUDENT')",
                (household_id, session_id, f"s-{uuid4().hex[:10]}", max((c["ord"] for c in rows), default=-1) + 1,
                 Jsonb(data), Jsonb([ref])))
    stale = m["grid_state"] == "STALE" and bool(rows)
    _bump(cur, session_id, "STALE" if stale else "DRAFT")
    return oral.view(cur, settings, session_id)


def confirm(cur: psycopg.Cursor, settings: Settings, session_id: UUID, grid_revision: int) -> OralSessionView:
    """«Confermo questi punti»: il perimetro del confronto."""
    oral._open(cur, session_id)
    m = oral_material.meta(cur, session_id)
    _expect(m, grid_revision)
    sources, pasted = oral_material.chosen(cur, session_id), m["pasted_text"]
    if any(not s["available"] for s in sources):
        raise ApiError(409, ErrorCode.ORAL_GRID, "Il materiale è cambiato: scegli di nuovo le pagine")
    active = [c for c in oral_material.concepts(cur, session_id) if not c["excluded"]]
    if not active:
        raise ApiError(409, ErrorCode.ORAL_GRID, "Serve almeno un punto da confrontare")
    if any(not any(oral_material.ref_available(r, sources, pasted) for r in c["refs"]) for c in active):
        raise ApiError(409, ErrorCode.ORAL_GRID, "Un punto non ha più il suo passo: escludilo prima di confermare")
    if m["grid_state"] == "CONFIRMED" and m["grid_confirmed_revision"] == grid_revision:
        return oral.view(cur, settings, session_id)  # ripetizione
    cur.execute("UPDATE app.oral_session SET grid_state = 'CONFIRMED', grid_confirmed_revision = grid_revision "
                "WHERE id = %s", (session_id,))
    oral._touch(cur, session_id)
    return oral.view(cur, settings, session_id)
