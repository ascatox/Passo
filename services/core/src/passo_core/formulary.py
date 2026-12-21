"""Formulario generato in bozza con approvazione (B20, RF14, T06).

Stesso schema dell'indizio con fonte (B16):
1. In una transazione: estratti pertinenti all'esercizio, solo tra i materiali scelti per la sessione. Se non ce ne
   sono, si salva un formulario NO_SOURCE con il motivo: nessuna chiamata al modello.
2. Fuori da ogni transazione: passo-ai propone le voci.
3. In una nuova transazione: le fonti citate esistono ancora? Ogni voce si controlla da sola (citazione e formula
   nell'estratto, simboli nella formula, unità nel testo, nessun risultato del problema); quelle che non reggono
   si scartano e si contano. Le voci restano «proposte» finché lo studente non le approva, corregge o scarta.

Lo stesso requestId restituisce lo stesso formulario senza nuove chiamate.
"""

from __future__ import annotations

import logging
import time
from uuid import UUID

import httpx
import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from passo_contracts.api import (
    Citation,
    FormularyAsk,
    FormularyEntry,
    FormularyEntryPatch,
    FormularyEntryStatus,
    FormularyStatus,
    FormularyView,
    MissingItem,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.formulary import (
    FormularyEnvelope,
    FormularyExcerpt,
    FormularyRequest,
    validate_formulary,
)

from . import book, content, sources
from .db import Database, Principal
from .errors import ApiError
from .hints import _diagnose, _missing_pages, _page_ref
from .settings import Settings

log = logging.getLogger("passo.core.formulary")

MAX_EXCERPTS = 6

ENTRY_COLUMNS = ("e.id, e.name, e.formula, e.symbols, e.source_id, e.page_index, e.printed_number, e.quote, e.status, "
                 "e.edited, e.version, coalesce(s.label, cat.label) AS label")
ENTRY_JOIN = ("FROM app.formulary_entry e JOIN ingest.source s ON s.id = e.source_id "
              "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id")


def _entry(r: dict) -> FormularyEntry:
    return FormularyEntry(
        id=r["id"], name=r["name"], formula=r["formula"], symbols=r["symbols"],
        citation=Citation(source_id=r["source_id"], source_label=r["label"] or "", page_number=r["page_index"] + 1,
                          printed_number=r["printed_number"], quote=r["quote"]),
        status=r["status"], edited=r["edited"], version=r["version"])


def _view(cur: psycopg.Cursor, row: dict) -> FormularyView:
    cur.execute(f"SELECT {ENTRY_COLUMNS} {ENTRY_JOIN} WHERE e.formulary_id = %s AND s.status = 'READY' "  # noqa: S608
                "ORDER BY e.seq", (row["id"],))
    entries = [_entry(r) for r in cur.fetchall()]
    return FormularyView(id=row["id"], session_id=row["session_id"], request_id=row["request_id"],
                         status=row["status"], entries=entries,
                         missing=[MissingItem.model_validate(m) for m in row["missing"]], dropped=row["dropped"],
                         created_at=row["created_at"])


def _by_request(cur: psycopg.Cursor, session_id: UUID, request_id: UUID) -> FormularyView | None:
    cur.execute("SELECT * FROM app.formulary WHERE request_id = %s", (request_id,))
    row = cur.fetchone()
    if row is None:
        return None
    if row["session_id"] != session_id:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return _view(cur, row)


def latest(cur: psycopg.Cursor, session_id: UUID) -> FormularyView:
    cur.execute("SELECT id FROM app.study_session WHERE id = %s", (session_id,))
    if cur.fetchone() is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    cur.execute("SELECT * FROM app.formulary WHERE session_id = %s ORDER BY created_at DESC, id LIMIT 1",
                (session_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, "Nessun formulario per questa sessione")
    return _view(cur, row)


def _save(cur: psycopg.Cursor, household_id: UUID, session_id: UUID, request_id: UUID, status: FormularyStatus,
          *, missing: list[MissingItem] | None = None, dropped: int = 0) -> tuple[dict | None, FormularyView | None]:
    cur.execute("INSERT INTO app.formulary (household_id, session_id, request_id, status, missing, dropped) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (request_id) DO NOTHING RETURNING *",
                (household_id, session_id, request_id, status.value,
                 Jsonb([m.model_dump(mode="json", by_alias=True) for m in missing or []]), dropped))
    row = cur.fetchone()
    if row is None:  # stessa richiesta arrivata due volte in parallelo: vale la prima
        first = _by_request(cur, session_id, request_id)
        if first is None:
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "requestId già usato")
        return None, first
    return row, None


def _usage(cur: psycopg.Cursor, household_id: UUID, outcome: str, meta: dict | None, latency_ms: int) -> None:
    usage = (meta or {}).get("usage") or {}
    cur.execute("INSERT INTO lab.ai_usage (household_id, operation, mode, outcome, cost_known, cost_eur, latency_ms) "
                "VALUES (%s, 'FORMULARY', %s, %s, %s, %s, %s)",
                (household_id, (meta or {}).get("mode", "REPLAY"), outcome, bool(usage.get("cost_known")),
                 usage.get("cost_eur"), latency_ms))


def _terms(exercise_id: str) -> list[str]:
    ex = content.exercise(exercise_id)
    seen: list[str] = []
    for step in ex.steps:
        for t in content.hint_step(exercise_id, step.id).search:
            if t not in seen:
                seen.append(t)
    return seen


def request(db: Database, settings: Settings, ai: httpx.Client, principal: Principal, session_id: UUID,
            ask: FormularyAsk) -> FormularyView:
    # 1 · estratti pertinenti all'esercizio, nei soli materiali scelti per la sessione
    with db.household_tx(principal) as (cur, ctx):
        cur.execute("SELECT id, exercise_id, plan_id, block_seq FROM app.study_session WHERE id = %s", (session_id,))
        session = cur.fetchone()
        if session is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        stored = _by_request(cur, session_id, ask.request_id)
        if stored is not None:
            return stored
        if book.is_book(session["exercise_id"]):  # Piano UX I4: il percorso sul libro non ha contenuti curati
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Non disponibile per il percorso sul libro")
        exercise = content.exercise(session["exercise_id"])
        forbidden = list(content.hint_step(session["exercise_id"], exercise.steps[0].id).forbidden)
        source_ids = sources.session_sources(cur, session_id)
        excerpts = sources.retrieve(cur, source_ids, _terms(session["exercise_id"]), limit=MAX_EXCERPTS)
        missing = _missing_pages(cur, session, source_ids)
        if not excerpts:
            log.info("formulario senza estratti pertinenti: nessuna chiamata al modello")
            row, first = _save(cur, ctx.household_id, session_id, ask.request_id, FormularyStatus.NO_SOURCE,
                               missing=[MissingItem(reason=_diagnose(cur, source_ids)), *missing])
            return first or _view(cur, row)
        household_id = ctx.household_id

    # 2 · chiamata al modello, senza transazioni aperte
    by_id = {f"e{i + 1}": x for i, x in enumerate(excerpts)}
    req = FormularyRequest(
        request_id=ask.request_id, subject=exercise.subject,
        excerpts=[FormularyExcerpt(excerpt_id=k, page_ref=_page_ref(x), text=x.text[:2000]) for k, x in by_id.items()],
        forbidden=forbidden)
    t0 = time.monotonic()
    envelope, outcome = None, "UNAVAILABLE"
    try:
        r = ai.post("/internal/v1/formulary", json=req.model_dump(mode="json"), timeout=settings.formulary_timeout_s,
                    headers={"X-Passo-Service-Token": settings.service_token})
        if r.status_code == 200:
            envelope = FormularyEnvelope.model_validate(r.json())
            outcome = "OK"
        elif r.status_code == 502:
            outcome = "INVALID"
    except (httpx.TimeoutException, httpx.TransportError):
        outcome = "UNAVAILABLE"
    except (ValueError, ValidationError):
        outcome = "INVALID"
    latency = int((time.monotonic() - t0) * 1000)

    # 3 · fonti ancora presenti, controllo voce per voce, salvataggio
    with db.household_tx(principal) as (cur, ctx):
        if ctx.household_id != household_id:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        stored = _by_request(cur, session_id, ask.request_id)
        if stored is not None:
            return stored
        _usage(cur, household_id, outcome, envelope.meta.model_dump(mode="json") if envelope else None, latency)
        if envelope is None:
            status = FormularyStatus.INVALID if outcome == "INVALID" else FormularyStatus.UNAVAILABLE
            row, first = _save(cur, household_id, session_id, ask.request_id, status, missing=missing)
            return first or _view(cur, row)
        kept, dropped = validate_formulary(envelope.output, req)
        if dropped:
            log.info("formulario: %d voci scartate (%s)", len(dropped), ",".join(sorted(set(dropped))))
        cited = sorted({by_id[i.excerpt_id].source_id for i in kept})
        cur.execute("SELECT id FROM ingest.source WHERE id = ANY(%s) AND status = 'READY' FOR SHARE", (cited,))
        alive = {r["id"] for r in cur.fetchall()}
        if kept and not set(cited) <= alive:
            log.info("formulario scartato: fonte eliminata durante la richiesta")
            row, first = _save(cur, household_id, session_id, ask.request_id, FormularyStatus.SOURCE_DELETED)
            return first or _view(cur, row)
        row, first = _save(cur, household_id, session_id, ask.request_id, FormularyStatus.READY, missing=missing,
                           dropped=len(dropped))
        if first is not None:
            return first
        for seq, item in enumerate(kept):
            x = by_id[item.excerpt_id]
            cur.execute(
                "INSERT INTO app.formulary_entry (household_id, formulary_id, seq, name, formula, symbols, source_id, "
                "page_index, printed_number, quote) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (household_id, row["id"], seq, item.name, item.formula,
                 Jsonb([s.model_dump(mode="json") for s in item.symbols]), x.source_id, x.page_index,
                 x.printed_number, item.quote))
        log.info("formulario in bozza: %d voci", len(kept))
        return _view(cur, row)


def patch(cur: psycopg.Cursor, entry_id: UUID, body: FormularyEntryPatch, if_match: int) -> FormularyEntry:
    cur.execute(f"SELECT {ENTRY_COLUMNS} {ENTRY_JOIN} WHERE e.id = %s AND s.status = 'READY' "  # noqa: S608
                "FOR UPDATE OF e", (entry_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["version"] != if_match:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "La voce è stata modificata altrove",
                       current_version=row["version"])
    new = {
        "name": body.name if body.name is not None else row["name"],
        "formula": body.formula if body.formula is not None else row["formula"],
        "symbols": [s.model_dump(mode="json") for s in body.symbols] if body.symbols is not None else row["symbols"],
        "status": body.status.value if body.status is not None else row["status"],
    }
    text_changed = any(new[k] != row[k] for k in ("name", "formula", "symbols"))
    if not text_changed and new["status"] == row["status"]:
        return _entry(row)
    if text_changed and body.status is None and row["status"] == FormularyEntryStatus.APPROVED.value:
        new["status"] = FormularyEntryStatus.PROPOSED.value  # una voce corretta va riapprovata
    cur.execute("UPDATE app.formulary_entry SET name = %s, formula = %s, symbols = %s, status = %s, "
                "edited = edited OR %s, version = version + 1, updated_at = now() WHERE id = %s",
                (new["name"], new["formula"], Jsonb(new["symbols"]), new["status"], text_changed, entry_id))
    cur.execute(f"SELECT {ENTRY_COLUMNS} {ENTRY_JOIN} WHERE e.id = %s", (entry_id,))  # noqa: S608
    return _entry(cur.fetchone())
