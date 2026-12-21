"""Indizio con fonte (B16, RF15, RF16, RN05, T05, T06, T07).

1. In una transazione: cerca tra i soli materiali scelti per la sessione gli estratti pertinenti al passaggio.
   Se non ce ne sono, risponde subito NO_SOURCE con il motivo e le pagine mancanti: nessuna chiamata al modello.
2. Fuori da ogni transazione: chiede l'indizio a passo-ai con gli estratti (al massimo 3) e le stringhe vietate.
3. In una nuova transazione: ricontrolla che le fonti citate esistano ancora (una risposta tardiva dopo
   l'eliminazione non salva nulla), valida citazioni e testo, registra l'esito e il consumo.

L'aiuto curato del passaggio («Scheda Passo») è sempre nella risposta, con provenienza distinta. Lo stesso
requestId restituisce la stessa risposta senza nuove chiamate (T07).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

import httpx
import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from passo_contracts.api import (
    AiHelp,
    AiHelpStatus,
    Citation,
    CuratedHelp,
    HelpAction,
    HelpKind,
    HelpRequest,
    HelpResponse,
    MissingItem,
    MissingReason,
    PrintedRange,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.hint import HintEnvelope, HintExcerpt, HintRejected, HintRequest, HintStep, validate_hint

from . import book, content, sources
from .db import Database, Principal
from .errors import ApiError
from .settings import Settings

log = logging.getLogger("passo.core.hints")


@dataclass
class HintHooks:
    """Punti di iniezione per i test: tra la risposta del modello e il salvataggio (cancellazione concorrente)."""

    after_ai_response: Callable[[UUID], None] = field(default=lambda request_id: None)


def _stored(cur: psycopg.Cursor, session_id: UUID, request_id: UUID) -> HelpResponse | None:
    cur.execute("SELECT session_id, response FROM app.help_event WHERE request_id = %s", (request_id,))
    row = cur.fetchone()
    if row is None:
        return None
    if row["session_id"] != session_id:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return HelpResponse.model_validate(row["response"])


def get(cur: psycopg.Cursor, session_id: UUID, request_id: UUID) -> HelpResponse:
    cur.execute("SELECT id FROM app.study_session WHERE id = %s", (session_id,))
    if cur.fetchone() is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    found = _stored(cur, session_id, request_id)
    if found is None:  # mai chiesto, o eliminato con la sua fonte
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return found


def _ranges(numbers: list[int]) -> list[PrintedRange]:
    out: list[PrintedRange] = []
    for n in sorted(numbers):
        if out and n == out[-1].to + 1:
            out[-1] = PrintedRange.model_validate({"from": out[-1].from_, "to": n})
        else:
            out.append(PrintedRange.model_validate({"from": n, "to": n}))
    return out


def _missing_pages(cur: psycopg.Cursor, session: dict, source_ids: list[UUID]) -> list[MissingItem]:
    """T05: pagine citate dal compito (impegno del blocco del piano) che non sono tra i materiali scelti."""
    if session["plan_id"] is None:
        return []
    cur.execute("SELECT c.pages_from, c.pages_to FROM app.plan_block b JOIN app.commitment c ON c.id = b.commitment_id "
                "WHERE b.plan_id = %s AND b.seq = %s", (session["plan_id"], session["block_seq"]))
    row = cur.fetchone()
    if row is None or row["pages_from"] is None:
        return []
    cur.execute("SELECT printed_number FROM ingest.source_page WHERE source_id = ANY(%s) AND printed_number "
                "IS NOT NULL", (source_ids,))
    have = {r["printed_number"] for r in cur.fetchall()}
    want = range(row["pages_from"], (row["pages_to"] or row["pages_from"]) + 1)
    return [MissingItem(reason=MissingReason.PAGES_NOT_UPLOADED, printed_pages=r)
            for r in _ranges([n for n in want if n not in have])]


def _diagnose(cur: psycopg.Cursor, source_ids: list[UUID]) -> MissingReason:
    if not source_ids:
        return MissingReason.NO_SOURCE_SELECTED
    cur.execute("SELECT count(*) AS n FROM search.chunk WHERE source_id = ANY(%s)", (source_ids,))
    return MissingReason.NO_RELEVANT_EXCERPT if cur.fetchone()["n"] else MissingReason.TEXT_NOT_AVAILABLE


def _response(req: HelpRequest, step: content.HintStep, ai: AiHelp) -> HelpResponse:
    actions = [HelpAction.SHOW_CURATED, HelpAction.ASK_TUTOR]
    if ai.status is AiHelpStatus.NO_SOURCE:
        actions.insert(0, HelpAction.UPLOAD_PAGE)
    if ai.status is AiHelpStatus.UNAVAILABLE:
        actions.append(HelpAction.RETRY)
    return HelpResponse(request_id=req.request_id, step_id=req.step_id,
                        curated=CuratedHelp(kind=HelpKind.HINT, text=step.curated_hint), ai=ai, actions=actions,
                        created_at=datetime.now(UTC))


def _save(cur: psycopg.Cursor, household_id: UUID, session_id: UUID, resp: HelpResponse, origin: str,
          source_ids: list[UUID]) -> HelpResponse:
    cur.execute("INSERT INTO app.help_event (request_id, household_id, session_id, step_id, origin, outcome, "
                "source_ids, response) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (request_id) DO NOTHING "
                "RETURNING 1", (resp.request_id, household_id, session_id, resp.step_id, origin, resp.ai.status.value,
                                source_ids, Jsonb(resp.model_dump(mode="json", by_alias=True))))
    if cur.fetchone() is None:  # stessa richiesta arrivata due volte in parallelo: vale la prima
        first = _stored(cur, session_id, resp.request_id)
        if first is None:  # requestId già usato altrove (anche in un'altra famiglia, invisibile qui)
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "requestId già usato")
        return first
    return resp


def _usage(cur: psycopg.Cursor, household_id: UUID, outcome: str, meta: dict | None, latency_ms: int) -> None:
    usage = (meta or {}).get("usage") or {}
    cur.execute("INSERT INTO lab.ai_usage (household_id, operation, mode, outcome, cost_known, cost_eur, latency_ms) "
                "VALUES (%s, 'HINT', %s, %s, %s, %s, %s)",
                (household_id, (meta or {}).get("mode", "REPLAY"), outcome, bool(usage.get("cost_known")),
                 usage.get("cost_eur"), latency_ms))


def request(db: Database, settings: Settings, ai: httpx.Client, principal: Principal, session_id: UUID,
            req: HelpRequest, hooks: HintHooks) -> HelpResponse:
    # 1 · estratti pertinenti, nella transazione con il contesto della famiglia
    with db.household_tx(principal) as (cur, ctx):
        cur.execute("SELECT id, exercise_id, state, plan_id, block_seq FROM app.study_session WHERE id = %s",
                    (session_id,))
        session = cur.fetchone()
        if session is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        stored = _stored(cur, session_id, req.request_id)
        if stored is not None:
            return stored
        if book.is_book(session["exercise_id"]):  # Piano UX I4: il percorso sul libro non ha contenuti curati
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Non disponibile per il percorso sul libro")
        step = content.hint_step(session["exercise_id"], req.step_id)
        source_ids = sources.session_sources(cur, session_id)
        excerpts = sources.retrieve(cur, source_ids, list(step.search))
        missing = _missing_pages(cur, session, source_ids)
        if not excerpts:
            ai_help = AiHelp(status=AiHelpStatus.NO_SOURCE, missing=[MissingItem(reason=_diagnose(cur, source_ids)),
                                                                       *missing])
            log.info("indizio senza estratti pertinenti: nessuna chiamata al modello")
            return _save(cur, ctx.household_id, session_id, _response(req, step, ai_help), "CURATED", [])
        household_id = ctx.household_id

    # 2 · chiamata al modello, senza transazioni aperte
    by_id = {f"e{i + 1}": x for i, x in enumerate(excerpts)}
    hint_req = HintRequest(
        request_id=req.request_id, step=HintStep(exercise_id=step.exercise_id, id=step.step_id, prompt=step.prompt),
        excerpts=[HintExcerpt(excerpt_id=k, page_ref=_page_ref(x), text=x.text) for k, x in by_id.items()],
        forbidden=list(step.forbidden))
    t0 = time.monotonic()
    envelope, outcome = None, "UNAVAILABLE"
    try:
        r = ai.post("/internal/v1/hint", json=hint_req.model_dump(mode="json"), timeout=settings.hint_timeout_s,
                    headers={"X-Passo-Service-Token": settings.service_token})
        if r.status_code == 200:
            envelope = HintEnvelope.model_validate(r.json())
            outcome = "OK"
        elif r.status_code == 502:
            outcome = "INVALID"
    except (httpx.TimeoutException, httpx.TransportError):
        outcome = "UNAVAILABLE"
    except (ValueError, ValidationError):
        outcome = "INVALID"
    latency = int((time.monotonic() - t0) * 1000)
    hooks.after_ai_response(req.request_id)

    # 3 · le fonti citate esistono ancora? Solo allora si salva il testo.
    with db.household_tx(principal) as (cur, ctx):
        if ctx.household_id != household_id:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        stored = _stored(cur, session_id, req.request_id)
        if stored is not None:
            return stored
        cited = sorted({x.source_id for x in excerpts})
        cur.execute("SELECT id FROM ingest.source WHERE id = ANY(%s) AND status = 'READY' FOR SHARE", (cited,))
        alive = {r["id"] for r in cur.fetchall()}
        _usage(cur, household_id, outcome, envelope.meta.model_dump(mode="json") if envelope else None, latency)
        if envelope is not None:
            try:
                out = validate_hint(envelope.output, hint_req)
                if out.status.value == "REFUSED_SOLUTION":
                    raise HintRejected("REFUSED_SOLUTION")
            except HintRejected as exc:
                log.info("indizio scartato: %s", exc.reason)  # solo il codice, mai il testo
                outcome = "INVALID"
        used = sorted({by_id[c.excerpt_id].source_id for c in envelope.output.citations}) if outcome == "OK" else []
        if outcome == "OK" and not set(used) <= alive:
            log.info("indizio scartato: fonte eliminata durante la richiesta")
            ai_help = AiHelp(status=AiHelpStatus.SOURCE_DELETED)
            return _save(cur, household_id, session_id, _response(req, step, ai_help), "AI", [])
        if outcome != "OK":
            ai_help = AiHelp(status=AiHelpStatus(outcome), missing=missing)
            return _save(cur, household_id, session_id, _response(req, step, ai_help), "AI", [])
        citations = [_citation(by_id[c.excerpt_id], c.quote) for c in envelope.output.citations]
        ai_help = AiHelp(status=AiHelpStatus.OK, text=envelope.output.text, citations=citations, missing=missing)
        log.info("indizio con fonte: %d citazioni", len(citations))
        return _save(cur, household_id, session_id, _response(req, step, ai_help), "AI", used)


def _page_ref(x: sources.Excerpt) -> str:
    printed = f", pagina stampata {x.printed_number}" if x.printed_number else ""
    return f"pagina {x.page_index + 1} del file{printed}"


def _citation(x: sources.Excerpt, quote: str) -> Citation:
    return Citation(source_id=x.source_id, source_label=x.label, page_number=x.page_index + 1,
                    printed_number=x.printed_number, quote=quote)
