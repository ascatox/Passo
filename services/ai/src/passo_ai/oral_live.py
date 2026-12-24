"""Forma dei dati di «Ripeti con Passo» per il fornitore a pagamento (CR-004), spento di default.

Qui non ci sono chiamate: si prepara ciò che si invia, con riferimenti opachi, e si riporta la risposta del
modello ai contratti. Il modello propone; id, sha, pagine e citazioni si controllano qui e poi nel core.
"""

from __future__ import annotations

import hashlib
import json

from pydantic import Field

from passo_contracts.errors import StrictModel
from passo_contracts.oral import (
    MAX_CONCEPTS,
    CompareOutput,
    CompareRequest,
    Concept,
    ConceptOrigin,
    ConceptsOutput,
    ConceptsRequest,
    Element,
    Hint,
    Observation,
    ObservationStatus,
    OralRejected,
    Question,
    Reason,
    Relation,
    SourceQuote,
    SourceRef,
    StudentQuote,
    validate_compare,
    validate_concepts,
)

ENGINE_VERSION = "live-1"


# --- forma chiesta al modello ---------------------------------------------------------------------------


class ModelRef(StrictModel):
    page: str
    quote: str


class ModelConcept(StrictModel):
    title: str
    idea: str
    relevance: int
    elements: list[Element]
    relations: list[Relation]
    refs: list[ModelRef]
    question: str
    question_given: list[str]
    hints: list[Hint]


class ModelConcepts(StrictModel):
    concepts: list[ModelConcept] = Field(max_length=MAX_CONCEPTS)


class ModelStudentQuote(StrictModel):
    segment: str
    quote: str


class ModelSourceQuote(StrictModel):
    page: str
    quote: str


class ModelObservation(StrictModel):
    concept_id: str
    turn: str | None
    status: ObservationStatus
    student_quotes: list[ModelStudentQuote]
    source_quotes: list[ModelSourceQuote]
    missing: list[str]
    reason: Reason
    self_corrected: bool


class ModelCompare(StrictModel):
    observations: list[ModelObservation]


# --- concetti -------------------------------------------------------------------------------------------


def concepts_body(req: ConceptsRequest) -> str:
    return json.dumps({"materia": req.subject, "argomento": req.topic,
                       "pagine": [{"id": f"p{i + 1}", "testo": p.text} for i, p in enumerate(req.pages)]},
                      ensure_ascii=False)


def concepts_from_model(payload: object, req: ConceptsRequest) -> ConceptsOutput:
    """Solleva ValueError se la risposta non si può usare per intero."""
    answer = ModelConcepts.model_validate(payload)
    pages = {f"p{i + 1}": p for i, p in enumerate(req.pages)}
    out = []
    for c in answer.concepts:
        refs = []
        for r in c.refs:
            if r.page not in pages:
                raise OralRejected("UNKNOWN_PAGE")
            p = pages[r.page]
            refs.append(SourceRef(source_id=p.source_id, source_sha=p.source_sha, page_index=p.page_index,
                                  printed_number=p.printed_number, quote=r.quote))
        if not refs:
            raise OralRejected("NO_REFERENCE")
        digest = hashlib.sha256(f"{refs[0].source_sha}|{refs[0].page_index}|{refs[0].quote}".encode()).hexdigest()[:12]
        question = Question(id=f"q-{digest}", text=c.question, given=c.question_given, variant=1,
                            asks=[e.id for e in c.elements if e.id not in c.question_given]
                            + [x.id for x in c.relations])
        out.append(Concept(concept_id=f"m-{digest}", title=c.title, idea=c.idea, elements=c.elements,
                           relations=c.relations, relevance=c.relevance, refs=refs, questions=[question],
                           hints=c.hints, origin=ConceptOrigin.MODEL))
    return validate_concepts(ConceptsOutput(concepts=out), req)


# --- confronto ------------------------------------------------------------------------------------------


def _aliases(req: CompareRequest) -> tuple[dict, dict, dict]:
    """Riferimenti opachi: turni, segmenti e pagine. Al fornitore non vanno id di sessione o di fonte."""
    turns = {f"t{i + 1}": t for i, t in enumerate(req.turns)}
    segments = {f"s{i + 1}": s for i, s in enumerate(s for t in req.turns for s in t.segments)}
    pages: dict[str, tuple[str, int]] = {}
    for c in req.concepts:
        for r in c.refs:
            if (r.source_id, r.page_index) not in pages.values():
                pages[f"p{len(pages) + 1}"] = (r.source_id, r.page_index)
    return turns, segments, pages


def compare_body(req: CompareRequest) -> str:
    turns, segments, pages = _aliases(req)
    seg_alias = {s.segment_id: a for a, s in segments.items()}
    turn_alias = {t.turn_id: a for a, t in turns.items()}
    page_alias = {key: a for a, key in pages.items()}
    concepts = [{
        "concept_id": c.concept_id, "idea": c.idea,
        "elements": [e.model_dump(mode="json") for e in c.elements],
        "relations": [r.model_dump(mode="json") for r in c.relations],
        "fonte": [{"page": page_alias[(r.source_id, r.page_index)], "frase": r.quote} for r in c.refs],
    } for c in req.concepts]
    spoken = [{
        "turn": a, "corregge": turn_alias.get(t.corrects_turn_id or ""), "solo_concetto": t.concept_id,
        "domanda": None if t.question is None else {"testo": t.question.text, "dati": t.question.given,
                                                    "chiede": t.question.asks},
        # le parti irrisolte non si inviano: non si possono giudicare
        "segmenti": [{"segment": seg_alias[s.segment_id], "testo": s.text} for s in t.segments if not s.unresolved],
    } for a, t in turns.items()]
    return json.dumps({"concetti": concepts, "turni": spoken}, ensure_ascii=False)


def compare_from_model(payload: object, req: CompareRequest) -> CompareOutput:
    """Solleva ValueError se la risposta non si può usare. Le citazioni non verificabili degradano l'esito."""
    answer = ModelCompare.model_validate(payload)
    if {o.concept_id for o in answer.observations} != {c.concept_id for c in req.concepts}:
        raise OralRejected("CONCEPTS_MISMATCH")  # un concetto saltato sarebbe un silenzio non dichiarato
    turns, segments, pages = _aliases(req)
    out = []
    for o in answer.observations:
        if o.turn is not None and o.turn not in turns:
            raise OralRejected("UNKNOWN_TURN")
        out.append(Observation(
            concept_id=o.concept_id, turn_id=turns[o.turn].turn_id if o.turn else None, status=o.status,
            student_quotes=[StudentQuote(segment_id=segments[q.segment].segment_id, quote=q.quote)
                            for q in o.student_quotes if q.segment in segments and q.quote],
            source_quotes=[SourceQuote(source_id=pages[q.page][0], page_index=pages[q.page][1], quote=q.quote)
                           for q in o.source_quotes if q.page in pages and len(q.quote) >= 3],
            missing=o.missing, reason=o.reason, self_corrected=o.self_corrected))
    return validate_compare(CompareOutput(observations=out), req)
