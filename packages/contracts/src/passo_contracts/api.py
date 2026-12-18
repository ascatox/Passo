"""Modelli dell'API pubblica /v1 (camelCase) e dell'API interna core<->worker (snake_case)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from .errors import ApiModel, ErrorCode, StrictModel
from .extraction import Basis, DraftKind, Due, Evidence, ExtractMeta, IssueCode, PageRange

Text80 = Annotated[str, Field(max_length=80)]
Text200 = Annotated[str, Field(max_length=200)]
ExerciseList = Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]], Field(max_length=50)]


class ImportStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class DraftStatus(StrEnum):
    TO_CONFIRM = "TO_CONFIRM"
    CONFIRMED = "CONFIRMED"
    DISCARDED = "DISCARDED"


class DraftOrigin(StrEnum):
    AI = "AI"
    MANUAL = "MANUAL"


class Provenance(StrEnum):
    AI = "AI"
    USER = "USER"


class TrialMethod(StrEnum):
    MANUAL = "MANUAL"
    ASSISTED = "ASSISTED"


EDITABLE_FIELDS = ("kind", "subject", "title", "due", "pages", "exercises")
REQUIRED_TO_CONFIRM = ("kind", "subject", "title", "due")


# --- Catalogo -----------------------------------------------------------------


class CatalogItem(ApiModel):
    case_id: str
    label: str
    image_url: str
    transcript_url: str
    pages: int


# --- Bozze --------------------------------------------------------------------


class DraftFields(ApiModel):
    """Campi modificabili. null = non ancora compilato (per due: scelta non fatta)."""

    kind: DraftKind | None = None
    subject: Text80 | None = None
    title: Text200 | None = None
    due: Due | None = None
    pages: PageRange | None = None
    exercises: ExerciseList | None = None


class FieldSource(ApiModel):
    basis: Basis
    evidence: list[Evidence] = Field(default_factory=list)
    inference_note: str | None = None


class DraftView(ApiModel):
    id: UUID
    origin: DraftOrigin
    status: DraftStatus
    deferred: bool
    to_clarify: bool = Field(description="Bozza aperta con data da chiarire, campi mancanti o rinviata")
    missing_fields: list[str]
    version: int
    slot: int | None
    import_id: UUID | None
    trial_id: UUID | None
    fields: DraftFields
    provenance: dict[str, Provenance]
    sources: dict[str, FieldSource] = Field(description="Base ed evidenze dell'estrazione, solo per bozze AI")
    issues: list[IssueCode]
    commitment_id: UUID | None = None
    updated_at: datetime


class DraftCreate(ApiModel):
    trial_id: UUID | None = None
    fields: DraftFields = Field(default_factory=DraftFields)


class DraftPatch(DraftFields):
    """Solo i campi presenti nel corpo vengono modificati."""


class Commitment(ApiModel):
    id: UUID
    draft_id: UUID
    kind: DraftKind
    subject: str
    title: str
    due: Due
    pages: PageRange | None
    exercises: list[str] | None
    created_at: datetime


class ConfirmResult(ApiModel):
    draft: DraftView
    commitment: Commitment


# --- Import -------------------------------------------------------------------


class ImportCreate(ApiModel):
    case_id: Annotated[str, Field(min_length=1, max_length=40)]
    trial_id: UUID | None = None


class ImportView(ApiModel):
    id: UUID
    case_id: str
    status: ImportStatus
    error_code: ErrorCode | None = None
    attempts: int
    previous_job_id: UUID | None = None
    preexisting: bool = Field(description="Risultato già esistente restituito a un nuovo import")
    overdue: bool = Field(description="Scadenza complessiva superata senza esito: passare al manuale")
    deadline_at: datetime
    created_at: datetime
    drafts: list[DraftView]


# --- Prove (lab) --------------------------------------------------------------


class TrialCreate(ApiModel):
    case_id: Annotated[str, Field(min_length=1, max_length=40)]
    method: TrialMethod
    order_index: int = Field(ge=1, le=100)


class TrialClose(ApiModel):
    action: Literal["close"]
    duration_active_ms: int = Field(ge=0, le=24 * 3600 * 1000)
    duration_wall_ms: int = Field(ge=0, le=24 * 3600 * 1000)
    transcript_opened: bool = False
    method_switched: bool = False


class TrialSwitch(ApiModel):
    action: Literal["switch_to_manual"]


class TrialSummary(ApiModel):
    confirmed: int
    deferred: int
    discarded: int


class TrialView(ApiModel):
    id: UUID
    case_id: str
    method: TrialMethod
    mode: Literal["REPLAY", "MANUAL", "LIVE"]
    order_index: int
    started_at: datetime
    ended_at: datetime | None
    duration_active_ms: int | None
    duration_wall_ms: int | None
    corrections: int | None
    omissions: int | None
    invented: int | None
    correct_confirmations: int | None
    attempts: int
    cost_eur: float | None
    cost_known: bool
    unit_cost_eur: float | None = Field(description="null = non calcolabile (nessuna conferma corretta o costo ignoto)")
    outcome: str | None
    method_switched: bool
    transcript_opened: bool
    preexisting_result: bool
    exclusion_reason: str | None
    summary: TrialSummary


# --- Identità demo (S1-08) ----------------------------------------------------


class DevLogin(ApiModel):
    actor: Annotated[str, Field(min_length=1, max_length=40)]


class DevToken(ApiModel):
    token: str
    actor: str
    household_label: str
    expires_at: datetime


# --- API interna core <-> worker (S1-01) --------------------------------------


class SourcePayload(StrictModel):
    mime: Literal["image/png"]
    received_on: str
    page_count: int
    content_b64: str


class CompleteRequest(StrictModel):
    attempt: int = Field(ge=1)
    token: UUID
    outcome: Literal["OK", "TIMEOUT", "INVALID_RESPONSE", "BUDGET_EXCEEDED", "AI_UNAVAILABLE"]
    envelope: dict | None = Field(default=None, description="Risultato grezzo dell'AI, rivalidato dal core")
    meta: ExtractMeta | None = None


class CompleteResponse(StrictModel):
    status: ImportStatus
    retry: bool
    retry_in_s: int | None = None
