"""Contratti privati core <-> ai per «Ripeti con Passo» (CR-004 O2-O5).

Il core invia le sole pagine scelte (concetti) oppure la griglia e il testo confermato (confronto). Le risposte si
validano qui, con le stesse regole in ai e in core: ogni citazione deve stare davvero dove dice di stare.
Gli indici di pagina (page_index) partono da 0, come in ingest.source_page. Nei log non finisce mai il testo.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field, model_validator

from .errors import StrictModel
from .extraction import Usage
from .hint import squash

ORAL_SCHEMA_VERSION = "oral-1"
MAX_CONCEPTS = 7

SourceId = Annotated[str, Field(min_length=1, max_length=64)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
ConceptId = Annotated[str, Field(pattern=r"^[a-z0-9-]{2,60}$")]
ItemId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,60}$")]
TurnId = Annotated[str, Field(min_length=1, max_length=64)]
Form = Annotated[str, Field(min_length=1, max_length=80)]


class ElementKind(StrEnum):
    NAME = "NAME"
    DATE = "DATE"
    PLACE = "PLACE"
    TERM = "TERM"


class RelationKind(StrEnum):
    DEFEATS = "DEFEATS"  # subjects sconfiggono objects
    ALLIES = "ALLIES"  # subjects si accordano (objects: il nome dell'accordo, anche vuoto)
    GIVES = "GIVES"  # subjects conferiscono objects
    CAUSES = "CAUSES"  # subjects producono objects
    IS = "IS"  # subjects sono (o diventano) objects


class Reveals(StrEnum):
    CUE = "CUE"
    PARTIAL = "PARTIAL"
    SOLUTION = "SOLUTION"


class ConceptOrigin(StrEnum):
    CURATED = "CURATED"
    RULES = "RULES"
    STUDENT = "STUDENT"
    MODEL = "MODEL"


class ObservationStatus(StrEnum):
    EXPOSED = "EXPOSED"
    PARTIAL = "PARTIAL"
    CONTRAST = "CONTRAST"
    NOT_MENTIONED = "NOT_MENTIONED"
    TO_VERIFY = "TO_VERIFY"


class Reason(StrEnum):
    """Perché di un esito: solo codici, mai testo libero del modello. La frase per lo studente la scrive il web."""

    ALL_PRESENT = "ALL_PRESENT"
    MISSING_PARTS = "MISSING_PARTS"
    NAMES_ONLY = "NAMES_ONLY"  # nomi senza il legame tra loro
    REVERSED_RELATION = "REVERSED_RELATION"
    NEGATED_RELATION = "NEGATED_RELATION"
    DIFFERENT_DATE = "DIFFERENT_DATE"
    NOT_MENTIONED = "NOT_MENTIONED"
    UNCLEAR_NAME = "UNCLEAR_NAME"  # una parola somiglia a un nome atteso, ma non è quello
    HEDGED = "HEDGED"  # dubbio, ipotesi o domanda
    AMBIGUOUS = "AMBIGUOUS"
    UNRESOLVED_TEXT = "UNRESOLVED_TEXT"
    NO_VALID_QUOTE = "NO_VALID_QUOTE"
    NOT_COMPARABLE = "NOT_COMPARABLE"  # del punto non si ricavano elementi da confrontare
    SOURCE_CONFLICT = "SOURCE_CONFLICT"  # due fonti dicono cose diverse: sceglie lo studente (core)


class OralMode(StrEnum):
    RULES = "RULES"
    LIVE = "LIVE"
    REPLAY = "REPLAY"


class SourceRef(StrictModel):
    source_id: SourceId
    source_sha: Sha256
    page_index: int = Field(ge=0, le=999)
    printed_number: int | None = None
    paragraph: int | None = Field(default=None, ge=1)
    quote: Annotated[str, Field(min_length=3, max_length=400)]


class Element(StrictModel):
    id: ItemId
    kind: ElementKind
    label: Annotated[str, Field(min_length=1, max_length=120)]
    any_of: list[Form] = Field(default_factory=list, max_length=30)
    essential: bool


class Relation(StrictModel):
    id: ItemId
    kind: RelationKind
    subjects: list[ItemId] = Field(min_length=1, max_length=8)
    objects: list[ItemId] = Field(default_factory=list, max_length=8)
    label: Annotated[str, Field(min_length=1, max_length=200)]
    any_of: list[Form] = Field(default_factory=list, max_length=30)


class Hint(StrictModel):
    level: int = Field(ge=1, le=3)
    text: Annotated[str, Field(min_length=1, max_length=500)]
    reveals: Reveals


class Question(StrictModel):
    id: ItemId
    text: Annotated[str, Field(min_length=1, max_length=300)]
    given: list[ItemId] = Field(default_factory=list, max_length=20)
    variant: int = Field(ge=0, le=99)
    asks: list[ItemId] = Field(default_factory=list, max_length=20)


class Concept(StrictModel):
    concept_id: ConceptId
    title: Annotated[str, Field(min_length=1, max_length=120)]
    idea: Annotated[str, Field(min_length=1, max_length=500)]
    elements: list[Element] = Field(default_factory=list, max_length=20)
    relations: list[Relation] = Field(default_factory=list, max_length=8)
    relevance: int = Field(ge=1, le=3)
    refs: list[SourceRef] = Field(min_length=1, max_length=8)
    questions: list[Question] = Field(default_factory=list, max_length=8)
    hints: list[Hint] = Field(default_factory=list, max_length=3)
    links: list[ConceptId] = Field(default_factory=list, max_length=8)
    origin: ConceptOrigin

    @model_validator(mode="after")
    def _ids(self) -> Self:
        elements = {e.id for e in self.elements}
        relations = {r.id for r in self.relations}
        if len(elements) != len(self.elements) or len(relations) != len(self.relations) or elements & relations:
            raise ValueError("id ripetuti")
        if any(set(r.subjects) - elements or set(r.objects) - elements for r in self.relations):
            raise ValueError("relazione con elementi inesistenti")
        if any(set(q.given) - elements or set(q.asks) - elements - relations for q in self.questions):
            raise ValueError("domanda con id inesistenti")
        if len({h.level for h in self.hints}) != len(self.hints):
            raise ValueError("livelli di indizio ripetuti")
        return self


class OralMeta(StrictModel):
    schema_version: str = ORAL_SCHEMA_VERSION
    mode: OralMode
    engine_version: Annotated[str, Field(max_length=40)]
    latency_ms: int | None = Field(default=None, ge=0)
    usage: Usage
    model: str | None = Field(default=None, max_length=80)
    prompt_version: str | None = Field(default=None, max_length=40)


# --- concetti -------------------------------------------------------------------------------------------


class PageInput(StrictModel):
    source_id: SourceId
    source_sha: Sha256
    page_index: int = Field(ge=0, le=999)
    printed_number: int | None = None
    text: Annotated[str, Field(max_length=20000)]


class ConceptsRequest(StrictModel):
    request_id: UUID
    subject: Annotated[str, Field(min_length=1, max_length=80)]
    topic: Annotated[str, Field(max_length=200)] | None = None
    pages: list[PageInput] = Field(min_length=1, max_length=20)
    allow_provider: bool = False  # il core lo consente; senza, il motore è a regole


class ConceptsOutput(StrictModel):
    concepts: list[Concept] = Field(max_length=MAX_CONCEPTS)


class ConceptsEnvelope(StrictModel):
    output: ConceptsOutput
    meta: OralMeta


# --- confronto ------------------------------------------------------------------------------------------


class SegmentInput(StrictModel):
    segment_id: TurnId
    text: Annotated[str, Field(max_length=20000)]
    unresolved: bool = False


class TurnInput(StrictModel):
    """Un turno dello studente, con il testo confermato. Il testo del tutor non entra mai."""

    turn_id: TurnId
    revision: int = Field(ge=0)
    question: Question | None = None
    concept_id: ConceptId | None = None  # turno su un solo punto
    corrects_turn_id: TurnId | None = None  # questo turno corregge quello indicato: vale questo
    segments: list[SegmentInput] = Field(max_length=200)


class CompareRequest(StrictModel):
    request_id: UUID
    concepts: list[Concept] = Field(min_length=1, max_length=MAX_CONCEPTS)
    turns: list[TurnInput] = Field(min_length=1, max_length=40, description="In ordine di tempo")
    allow_provider: bool = False  # il core lo consente; senza, il motore è a regole

    @model_validator(mode="after")
    def _unique(self) -> Self:
        if len({c.concept_id for c in self.concepts}) != len(self.concepts):
            raise ValueError("concetti ripetuti")
        if len({t.turn_id for t in self.turns}) != len(self.turns):
            raise ValueError("turni ripetuti")
        segments = [s.segment_id for t in self.turns for s in t.segments]
        if len(set(segments)) != len(segments):
            raise ValueError("segmenti ripetuti")
        return self


class StudentQuote(StrictModel):
    segment_id: TurnId
    quote: Annotated[str, Field(min_length=1, max_length=600)]


class SourceQuote(StrictModel):
    source_id: SourceId
    page_index: int = Field(ge=0, le=999)
    quote: Annotated[str, Field(min_length=3, max_length=400)]


class Observation(StrictModel):
    concept_id: ConceptId
    turn_id: TurnId | None = None
    status: ObservationStatus
    student_quotes: list[StudentQuote] = Field(default_factory=list, max_length=8)
    source_quotes: list[SourceQuote] = Field(default_factory=list, max_length=8)
    missing: list[ItemId] = Field(default_factory=list, max_length=28)
    reason: Reason
    self_corrected: bool = False


class CompareOutput(StrictModel):
    observations: list[Observation] = Field(max_length=MAX_CONCEPTS)


class CompareEnvelope(StrictModel):
    output: CompareOutput
    meta: OralMeta


# --- validatori puri (ai e core) ------------------------------------------------------------------------


class OralRejected(ValueError):
    """Risposta inutilizzabile. Il motivo è un codice, mai il testo."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def validate_concepts(output: ConceptsOutput, request: ConceptsRequest) -> ConceptsOutput:
    """Ogni concetto rimanda solo a pagine ricevute, con una frase copiata da quella pagina."""
    pages = {(p.source_id, p.page_index): p for p in request.pages}
    texts = {key: squash(p.text) for key, p in pages.items()}
    ids = [c.concept_id for c in output.concepts]
    if len(set(ids)) != len(ids):
        raise OralRejected("DUPLICATE_CONCEPT")
    for concept in output.concepts:
        for ref in concept.refs:
            key = (ref.source_id, ref.page_index)
            if key not in pages or pages[key].source_sha != ref.source_sha:
                raise OralRejected("UNKNOWN_PAGE")
            if squash(ref.quote) not in texts[key]:
                raise OralRejected("QUOTE_NOT_IN_PAGE")
    return output


_NEEDS_STUDENT = {ObservationStatus.EXPOSED, ObservationStatus.PARTIAL, ObservationStatus.CONTRAST}


def validate_compare(output: CompareOutput, request: CompareRequest) -> CompareOutput:
    """Restituisce le osservazioni ripulite. Un concetto o un turno inesistente rende inutilizzabile la risposta.
    Le citazioni non verificabili si tolgono; senza un passaggio valido dello studente (e, per il contrasto, senza
    la frase della fonte) l'esito scende a TO_VERIFY: non è un errore."""
    concepts = {c.concept_id: c for c in request.concepts}
    turns = {t.turn_id: t for t in request.turns}
    segments = {s.segment_id: (t, s) for t in request.turns for s in t.segments}
    seen: set[str] = set()
    out: list[Observation] = []
    for obs in output.observations:
        concept = concepts.get(obs.concept_id)
        if concept is None:
            raise OralRejected("UNKNOWN_CONCEPT")
        if obs.concept_id in seen:
            raise OralRejected("DUPLICATE_CONCEPT")
        seen.add(obs.concept_id)
        if obs.turn_id is not None and obs.turn_id not in turns:
            raise OralRejected("UNKNOWN_TURN")
        student = []
        for q in obs.student_quotes:
            if q.segment_id not in segments:
                continue
            turn, segment = segments[q.segment_id]
            if segment.unresolved or (turn.concept_id is not None and turn.concept_id != obs.concept_id):
                continue
            if squash(q.quote) and squash(q.quote) in squash(segment.text):
                student.append(q)
        source = [q for q in obs.source_quotes
                  if any(r.source_id == q.source_id and r.page_index == q.page_index and squash(q.quote)
                         and squash(q.quote) in squash(r.quote) for r in concept.refs)]
        items = {e.id for e in concept.elements} | {r.id for r in concept.relations}
        update: dict = {"student_quotes": student, "source_quotes": source,
                        "missing": [m for m in obs.missing if m in items]}
        if obs.status in _NEEDS_STUDENT and (not student or (obs.status is ObservationStatus.CONTRAST and not source)):
            update |= {"status": ObservationStatus.TO_VERIFY, "reason": Reason.NO_VALID_QUOTE}
        out.append(obs.model_copy(update=update))
    return CompareOutput(observations=out)
