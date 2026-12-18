"""Contratto dell'estrazione (passo-ai -> worker -> core).

Regole da docs/Contratti.md, «Risposte AI e errori». L'output del modello è un
input non fidato (RN05): ogni livello vieta campi extra, e nessun campo di
conferma può arrivare dal modello.
"""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import Field, ValidationInfo, field_validator, model_validator

from .errors import StrictModel

# .2: bbox facoltativo (B18, L01); .3: PDF in ingresso, modello e prompt nei metadati (B23)
SCHEMA_VERSION = "2026-12-18.3"
MAX_DRAFTS = 20
MAX_PAGES_SPAN = 200
_TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


class Basis(StrEnum):
    EVIDENCE = "EVIDENCE"
    INFERENCE = "INFERENCE"
    MISSING = "MISSING"


class DraftKind(StrEnum):
    EXAM = "EXAM"
    HOMEWORK = "HOMEWORK"
    STUDY = "STUDY"
    OTHER = "OTHER"


class IssueCode(StrEnum):
    MISSING_DUE_DATE = "MISSING_DUE_DATE"
    RELATIVE_DATE = "RELATIVE_DATE"
    AMBIGUOUS_REFERENCE = "AMBIGUOUS_REFERENCE"
    UNREADABLE = "UNREADABLE"


class BBox(StrictModel):
    """Riquadro della citazione sulla pagina, in frazioni (0–1) di larghezza e altezza. Origine in alto a sinistra."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _inside(self) -> BBox:
        if self.x + self.w > 1.0001 or self.y + self.h > 1.0001:
            raise ValueError("riquadro fuori dalla pagina")
        return self


class Evidence(StrictModel):
    page_index: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=300)
    bbox: BBox | None = Field(
        default=None, description="Assente se il fornitore non dà coordinate: si mostra la pagina intera")

    @field_validator("quote")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("quote vuota")
        return v

    @field_validator("page_index")
    @classmethod
    def _page_in_document(cls, v: int, info: ValidationInfo) -> int:
        ctx = info.context or {}
        pages = ctx.get("page_count")
        if pages is not None and v >= pages:
            raise ValueError("page_index fuori dal documento")
        return v


class DueKnown(StrictModel):
    kind: Literal["KNOWN"]
    date: date
    time: str | None = None

    @field_validator("time")
    @classmethod
    def _time(cls, v: str | None) -> str | None:
        if v is not None and not _TIME_RE.match(v):
            raise ValueError("orario fuori da 00:00-23:59")
        return v


class DueUnknown(StrictModel):
    """La data esiste ma è ancora da comunicare: «Data da chiarire»."""

    kind: Literal["UNKNOWN"]


class DueNone(StrictModel):
    """Non è prevista una scadenza: «Nessuna scadenza»."""

    kind: Literal["NONE"]


Due = Annotated[DueKnown | DueUnknown | DueNone, Field(discriminator="kind")]


class PageRange(StrictModel):
    from_: int = Field(alias="from", ge=1)
    to: int = Field(ge=1)

    model_config = StrictModel.model_config | {"populate_by_name": True}

    @model_validator(mode="after")
    def _ordered(self) -> PageRange:
        if self.to < self.from_:
            raise ValueError("intervallo di pagine invertito")
        if self.to - self.from_ + 1 > MAX_PAGES_SPAN:
            raise ValueError("troppe pagine")
        return self


Exercises = Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]], Field(min_length=1, max_length=50)]

T = TypeVar("T")


class Extracted(StrictModel, Generic[T]):  # noqa: UP046 (schema JSON stabile con Pydantic)
    """Un campo estratto: valore più base (evidenza, inferenza, mancante)."""

    basis: Basis
    value: T | None
    evidence: list[Evidence] = Field(default_factory=list, max_length=10)
    inference_note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _basis_rules(self) -> Extracted[T]:
        if self.basis is Basis.EVIDENCE:
            if self.value is None:
                raise ValueError("EVIDENCE richiede un valore")
            if not self.evidence:
                raise ValueError("EVIDENCE richiede almeno una citazione")
        elif self.basis is Basis.INFERENCE:
            if self.value is None:
                raise ValueError("INFERENCE richiede un valore")
            if not (self.inference_note and self.inference_note.strip()):
                raise ValueError("INFERENCE richiede inference_note")
        else:  # MISSING
            if self.value is not None:
                raise ValueError("MISSING richiede value null")
            if self.evidence:
                raise ValueError("MISSING richiede evidence vuota")
            if self.inference_note is not None:
                raise ValueError("MISSING non ammette inference_note")
        return self


class ExtractedDraft(StrictModel):
    slot: int = Field(ge=0, le=MAX_DRAFTS - 1)
    kind: Extracted[DraftKind]
    subject: Extracted[Annotated[str, Field(min_length=1, max_length=80)]]
    title: Extracted[Annotated[str, Field(min_length=1, max_length=200)]]
    due: Extracted[Due]
    pages: Extracted[PageRange]
    exercises: Extracted[Exercises]
    issues: list[IssueCode] = Field(default_factory=list, max_length=10)


class ExtractionResult(StrictModel):
    drafts: list[ExtractedDraft] = Field(max_length=MAX_DRAFTS)

    @model_validator(mode="after")
    def _unique_slots(self) -> ExtractionResult:
        slots = [d.slot for d in self.drafts]
        if len(slots) != len(set(slots)):
            raise ValueError("slot duplicato")
        return self


class ExtractMode(StrEnum):
    REPLAY = "REPLAY"
    LIVE = "LIVE"


class Usage(StrictModel):
    """Consumi. Per il replay il costo è noto e pari a zero; mai presumere zero per LIVE incerto."""

    cost_known: bool
    cost_eur: float | None = Field(default=None, ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ExtractMeta(StrictModel):
    schema_version: str
    mode: ExtractMode
    attempt: int = Field(ge=1)
    latency_ms: int | None = Field(default=None, ge=0, description="Latenza del modello. null in REPLAY")
    usage: Usage
    model: str | None = Field(default=None, max_length=80, description="Modello che ha risposto. null in REPLAY")
    prompt_version: str | None = Field(default=None, max_length=40, description="Es. extract@1. null in REPLAY")


class ExtractRequest(StrictModel):
    job_id: str
    attempt: int = Field(ge=1)
    received_on: date
    mime: Literal["image/png", "application/pdf"]
    page_count: int = Field(ge=1, le=20)
    content_b64: str = Field(min_length=1, max_length=8_000_000)


class ExtractResponse(StrictModel):
    result: ExtractionResult
    meta: ExtractMeta


def validate_extraction(payload: object, page_count: int) -> ExtractionResult:
    """Valida un output del modello. Solleva ValidationError senza mai materializzare parziali."""
    return ExtractionResult.model_validate(payload, context={"page_count": page_count})
