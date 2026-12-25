"""CR-004 O3: il confronto tra il testo confermato e i punti confermati (OR07-OR09).

La chiamata a passo-ai avviene fuori dalla transazione. Al ritorno si scrive solo se la griglia, le revisioni dei
turni e le fonti sono ancora quelle mandate: altrimenti il risultato si butta. La risposta si ricontrolla qui con lo
stesso validatore del motore: una citazione che non sta dove dice non entra. Nei log mai il testo.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import httpx
import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from passo_contracts.api import OralCompareRequest, OralSessionView
from passo_contracts.errors import ErrorCode
from passo_contracts.oral import (
    CompareEnvelope,
    CompareRequest,
    ObservationStatus,
    OralRejected,
    Reason,
    validate_compare,
)

from . import documents, oral, oral_evidence, oral_grid, oral_material, oral_review
from .db import HouseholdContext
from .errors import ApiError
from .settings import Settings

log = logging.getLogger("passo.core.oral")


@dataclass
class OralHooks:
    """Punti di iniezione per i test: tra la risposta del motore e il salvataggio (correzione concorrente)."""

    after_compare: Callable[[UUID], None] = field(default=lambda request_id: None)


def require(cur: psycopg.Cursor) -> None:
    if not oral_evidence.ready(cur):
        raise ApiError(404, ErrorCode.NOT_FOUND)


@dataclass(frozen=True)
class Pending:
    request_id: UUID
    allow_provider: bool
    concepts: list[dict]  # i punti attivi, nel formato del motore
    turn_inputs: list[dict]
    only: str | None  # turno su un solo punto
    grid_revision: int
    turns: list[dict]  # [{turnId, revision}]
    source_ids: list[UUID]
    choices: list[str]


@dataclass(frozen=True)
class Answer:
    request: CompareRequest
    envelope: CompareEnvelope
    conflicts: list[dict]  # [{kind, concepts: [a, b]}]
    forced: set[str]  # punti in conflitto ancora da scegliere
    dropped: set[str]  # punti della fonte messa da parte
    choices: list[str]


def _blocked(message: str) -> ApiError:
    return ApiError(409, ErrorCode.ORAL_COMPARE, message)


def _moved() -> ApiError:
    return _blocked("Nel frattempo il testo o il materiale sono cambiati: confronta di nuovo")


def _perimeter(cur: psycopg.Cursor, settings: Settings, session_id: UUID) -> OralSessionView:
    view = oral.view(cur, settings, session_id)
    if view.compare_blocked is not None:
        raise _blocked("Conferma i punti e il materiale prima del confronto")
    return view


def _concept(row: dict, sources: list[dict], pasted: str | None) -> dict:
    body = {k: v for k, v in row["body"].items() if k != "idea_edited"}
    if row["body"].get("idea_edited"):
        # L'idea riscritta non è più quella degli elementi: si ricavano di nuovo dal passo della fonte.
        body |= {"elements": [], "relations": [], "questions": [], "hints": []}
    refs = [{k: r.get(k) for k in ("source_id", "source_sha", "page_index", "printed_number", "paragraph", "quote")}
            for r in row["refs"] if oral_material.ref_available(r, sources, pasted)]
    return {"concept_id": row["concept_id"], **body, "refs": refs, "links": []}


def _turn_input(cur: psycopg.Cursor, settings: Settings, turn: dict) -> dict:
    segments = [{"segment_id": str(g["id"]), "text": (g["text"] or "")[:20000], "unresolved": g["unresolved"]}
                for g in oral._segments(cur, settings, turn["id"])]
    return {"turn_id": str(turn["id"]), "revision": turn["revision"], "question": turn["question"],
            "concept_id": turn["concept_id"],
            "corrects_turn_id": str(turn["corrects_turn_id"]) if turn["corrects_turn_id"] else None,
            "segments": segments}


def prepare(cur: psycopg.Cursor, settings: Settings, ctx: HouseholdContext, session_id: UUID,
            body: OralCompareRequest) -> Pending | None:
    """None: questa richiesta ha già scritto le sue prove (doppio invio)."""
    oral._open(cur, session_id)
    cur.execute("SELECT compare_request_id, source_choices FROM app.oral_session WHERE id = %s", (session_id,))
    s = cur.fetchone()
    if s["compare_request_id"] == body.request_id:
        return None
    meta = oral_material.meta(cur, session_id)
    if body.grid_revision != meta["grid_revision"]:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "I punti sono cambiati: rileggili prima del confronto",
                       current_revision=meta["grid_revision"])
    _perimeter(cur, settings, session_id)
    wanted = {t.turn_id: t.revision for t in body.turns}
    cur.execute("SELECT id, ord, role, state, revision, corrects_turn_id, concept_id, question FROM app.oral_turn "
                "WHERE session_id = %s ORDER BY ord", (session_id,))
    turns = [t for t in cur.fetchall() if t["id"] in wanted]
    if len(turns) != len(wanted) or len(wanted) != len(body.turns) or any(t["role"] != "STUDENT" for t in turns):
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if any(t["state"] != "CONFIRMED" or t["revision"] != wanted[t["id"]] for t in turns):
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "Il testo è cambiato: confermalo prima del confronto")
    points = {t["concept_id"] for t in turns}
    if len(points) > 1:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Un confronto riguarda la risposta intera o un solo punto")
    only = points.pop()

    sources, pasted = oral_material.chosen(cur, session_id), meta["pasted_text"]
    active = [c for c in oral_material.concepts(cur, session_id) if not c["excluded"]]
    if only is not None and all(c["concept_id"] != only for c in active):
        raise _blocked("Questo punto non è tra quelli da confrontare")
    allow = ctx.synthetic or documents.active(cur)  # famiglie vere: nulla a terzi senza il consenso ai documenti
    return Pending(body.request_id, allow, [_concept(c, sources, pasted) for c in active],
                   [_turn_input(cur, settings, t) for t in turns], only, meta["grid_revision"],
                   [{"turnId": str(t["id"]), "revision": t["revision"]} for t in turns],
                   oral_grid._session_sources(cur, session_id), body.choices or s["source_choices"])


def _call(settings: Settings, ai: httpx.Client, request: CompareRequest) -> CompareEnvelope:
    try:
        r = ai.post("/internal/v1/oral/compare", json=request.model_dump(mode="json"),
                    timeout=settings.oral_ai_timeout_s, headers={"X-Passo-Service-Token": settings.service_token})
        r.raise_for_status()
        envelope = CompareEnvelope.model_validate(r.json())
        return envelope.model_copy(update={"output": validate_compare(envelope.output, request)})
    except (httpx.HTTPError, ValueError, ValidationError, OralRejected) as exc:
        log.warning("confronto non riuscito: %s", type(exc).__name__)
        raise ApiError(503, ErrorCode.ORAL_COMPARE_UNAVAILABLE,
                       "Il confronto adesso non riesce: il tuo testo resta qui, riprova tra poco") from None


def _conflicts(settings: Settings, ai: httpx.Client, pending: Pending) -> list[dict]:
    """Le fonti dicono la stessa cosa? Il passo di una fonte si confronta, con lo stesso motore a regole, con i punti
    presi dalle altre: se risulta un contrasto, le due fonti non coincidono. Il testo della fonte non va a terzi."""
    sources = {r["source_id"] for c in pending.concepts for r in c["refs"]}
    found: dict[frozenset[str], dict] = {}
    for n, source in enumerate(sorted(sources) if len(sources) > 1 else []):
        theirs = [c for c in pending.concepts if any(r["source_id"] == source for r in c["refs"])]
        others = [c for c in pending.concepts if c not in theirs]
        if not others:
            continue
        segments = [{"segment_id": c["concept_id"], "text": " ".join(r["quote"] for r in c["refs"]
                                                                    if r["source_id"] == source)} for c in theirs]
        out = _call(settings, ai, CompareRequest.model_validate({
            "request_id": pending.request_id, "allow_provider": False, "concepts": others,
            "turns": [{"turn_id": f"fonte-{n}", "revision": 1, "segments": segments}]})).output
        for o in out.observations:
            if o.status is ObservationStatus.CONTRAST:
                kind = "DATE" if o.reason is Reason.DIFFERENT_DATE else "REVERSED"
                for q in o.student_quotes:
                    pair = [o.concept_id, q.segment_id]
                    found.setdefault(frozenset(pair), {"kind": kind, "concepts": pair})
    return list(found.values())


def ask(settings: Settings, ai: httpx.Client, pending: Pending) -> Answer:
    found = _conflicts(settings, ai, pending)
    in_conflict = {c for f in found for c in f["concepts"]}
    choices = [c for c in pending.choices if c in in_conflict]
    forced, dropped = set(), set()
    for f in found:
        picked = [c for c in f["concepts"] if c in choices]
        if len(picked) == 1:
            dropped |= set(f["concepts"]) - set(picked)
        else:
            forced |= set(f["concepts"])
    concepts = [c for c in pending.concepts if c["concept_id"] not in dropped
                and (pending.only is None or c["concept_id"] == pending.only)]
    if not concepts:
        raise _blocked("Questo punto viene da una fonte che hai messo da parte")
    request = CompareRequest.model_validate({
        "request_id": pending.request_id, "allow_provider": pending.allow_provider, "concepts": concepts,
        "turns": pending.turn_inputs})
    return Answer(request, _call(settings, ai, request), found, forced, dropped, choices)


def store(cur: psycopg.Cursor, settings: Settings, household_id: UUID, session_id: UUID, pending: Pending,
          answer: Answer) -> OralSessionView:
    oral_grid._lock_sources(cur, pending.source_ids)
    oral._open(cur, session_id)  # scartata nel frattempo: 410
    cur.execute("SELECT compare_request_id FROM app.oral_session WHERE id = %s", (session_id,))
    if cur.fetchone()["compare_request_id"] == pending.request_id:
        return oral.view(cur, settings, session_id)
    if oral_material.meta(cur, session_id)["grid_revision"] != pending.grid_revision:
        raise _moved()
    if oral.view(cur, settings, session_id).compare_blocked is not None:  # fonte eliminata o cambiata
        raise _moved()
    now = oral_evidence.turn_states(cur, session_id)
    if any(t["turnId"] not in now or now[t["turnId"]]["state"] != "CONFIRMED"
           or now[t["turnId"]]["revision"] != t["revision"] for t in pending.turns):
        raise _moved()

    envelope = answer.envelope
    cur.execute("SELECT mode FROM app.oral_session WHERE id = %s", (session_id,))
    # Nel «Ripasso veloce» la risposta a un punto è la sola su quel punto: non è un «Dopo».
    follow_up = pending.only is not None and cur.fetchone()["mode"] != "QUICK"
    observed = {o.concept_id: o for o in envelope.output.observations}
    asked = [c.concept_id for c in answer.request.concepts]
    contested = []
    if oral_review.ready(cur):  # una contestazione resta se il confronto ridà lo stesso esito sulle stesse frasi
        cur.execute("SELECT concept_id, status, student_quotes, contest_note FROM app.oral_evidence "
                    "WHERE session_id = %s AND follow_up = %s AND contested", (session_id, follow_up))
        contested = cur.fetchall()
    cur.execute("DELETE FROM app.oral_evidence WHERE session_id = %s AND follow_up = %s AND concept_id = ANY(%s)",
                (session_id, follow_up, [*asked, *answer.dropped]))
    meta = envelope.meta
    for cid in asked:
        o = observed.get(cid)
        status, reason = (o.status.value, o.reason.value) if o else ("TO_VERIFY", "NO_VALID_QUOTE")
        if cid in answer.forced:
            status, reason = "TO_VERIFY", "SOURCE_CONFLICT"
        cur.execute(
            "INSERT INTO app.oral_evidence (id, household_id, session_id, concept_id, follow_up, turn_id, turns, "
            "grid_revision, status, reason, student_quotes, source_quotes, missing, self_corrected, engine_mode, "
            "engine_version, rule_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (uuid4(), household_id, session_id, cid, follow_up, o.turn_id if o else None,
             Jsonb(pending.turns), pending.grid_revision, status, reason,
             Jsonb([q.model_dump(mode="json") for q in o.student_quotes] if o else []),
             Jsonb([q.model_dump(mode="json") for q in o.source_quotes] if o else []),
             Jsonb(o.missing if o else []), bool(o and o.self_corrected), meta.mode.value, meta.engine_version,
             oral_evidence.RULE_VERSION))
    for old in contested:
        cur.execute("UPDATE app.oral_evidence SET contested = true, contest_note = %s WHERE session_id = %s "
                    "AND follow_up = %s AND concept_id = %s AND status = %s AND student_quotes = %s",
                    (old["contest_note"], session_id, follow_up, old["concept_id"], old["status"],
                     Jsonb(old["student_quotes"])))
    cur.execute("UPDATE app.oral_session SET compare_request_id = %s, source_choices = %s, source_conflicts = %s "
                "WHERE id = %s", (pending.request_id, Jsonb(answer.choices), Jsonb(answer.conflicts), session_id))
    oral._touch(cur, session_id)
    log.info("confronto salvato: %d punti (%s)", len(asked), meta.mode.value)
    return oral.view(cur, settings, session_id)
