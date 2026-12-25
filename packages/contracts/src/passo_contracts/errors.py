"""Codici d'errore condivisi da ai, core, worker e web (S1-05).

Un solo enum: la sua forma è congelata nello snapshot dei contratti, e il web
ne riceve una copia generata (apps/web/src/api/errorCodes.ts).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class ErrorCode(StrEnum):
    # Esiti dell'estrazione (worker -> core) e del job
    TIMEOUT = "TIMEOUT"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    MAX_ATTEMPTS = "MAX_ATTEMPTS"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    # Catalogo e import
    UNKNOWN_CASE = "UNKNOWN_CASE"
    CASE_INTEGRITY_FAILED = "CASE_INTEGRITY_FAILED"
    JOB_ALREADY_READY = "JOB_ALREADY_READY"
    JOB_ALREADY_FINISHED = "JOB_ALREADY_FINISHED"
    JOB_CANCELLED = "JOB_CANCELLED"
    ATTEMPT_SUPERSEDED = "ATTEMPT_SUPERSEDED"
    # Bozze
    DUE_TO_CLARIFY = "DUE_TO_CLARIFY"
    MISSING_FIELDS = "MISSING_FIELDS"
    DRAFT_ALREADY_DECIDED = "DRAFT_ALREADY_DECIDED"
    VERSION_MISMATCH = "VERSION_MISMATCH"
    IF_MATCH_REQUIRED = "IF_MATCH_REQUIRED"
    # Profilo e agenda (Fase 2)
    AVAILABILITY_OVERLAP = "AVAILABILITY_OVERLAP"
    PREPARATION_AFTER_DUE = "PREPARATION_AFTER_DUE"
    COMMITMENTS_NOT_COMPARABLE = "COMMITMENTS_NOT_COMPARABLE"
    CONFLICT_ALREADY_RESOLVED = "CONFLICT_ALREADY_RESOLVED"
    # Pianificazione (Fase 3)
    NO_AVAILABILITY = "NO_AVAILABILITY"
    PINNED_OVERLAP = "PINNED_OVERLAP"
    NO_ACTIVE_PLAN = "NO_ACTIVE_PLAN"
    PLAN_ALREADY_DECIDED = "PLAN_ALREADY_DECIDED"
    PLAN_STALE = "PLAN_STALE"
    PLAN_NOT_ACTIVE = "PLAN_NOT_ACTIVE"
    # PIN del dispositivo condiviso (Fase 7a)
    PIN_WRONG = "PIN_WRONG"
    PIN_LOCKED = "PIN_LOCKED"
    # Studio (Fase 4)
    UNKNOWN_EXERCISE = "UNKNOWN_EXERCISE"
    SESSION_OPEN = "SESSION_OPEN"
    SESSION_EVENTS_LIMIT = "SESSION_EVENTS_LIMIT"
    SUMMARY_UNKNOWN_ITEM = "SUMMARY_UNKNOWN_ITEM"
    # Fonti (Fase 5)
    TOO_LARGE = "TOO_LARGE"
    UNSUPPORTED_TYPE = "UNSUPPORTED_TYPE"
    NOT_IN_SYNTHETIC_CATALOG = "NOT_IN_SYNTHETIC_CATALOG"
    HASH_MISMATCH = "HASH_MISMATCH"
    SIZE_MISMATCH = "SIZE_MISMATCH"
    TOO_MANY_PAGES = "TOO_MANY_PAGES"
    UNREADABLE = "UNREADABLE"
    UPLOAD_MISSING = "UPLOAD_MISSING"
    UPLOAD_EXPIRED = "UPLOAD_EXPIRED"
    SOURCE_NOT_READY = "SOURCE_NOT_READY"
    SOURCE_DELETED = "SOURCE_DELETED"
    SESSION_COMPLETED = "SESSION_COMPLETED"
    # Acquisizione in linguaggio naturale (CR-001)
    CAPTURE_STALE = "CAPTURE_STALE"
    CAPTURE_CLOSED = "CAPTURE_CLOSED"
    CAPTURE_UNHANDLED = "CAPTURE_UNHANDLED"
    # Attività inserite a mano (CR-002)
    ACTIVITY_DUPLICATE = "ACTIVITY_DUPLICATE"
    # Documenti veri con consenso (Fase 7b, D6)
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    REAUTH_REQUIRED = "REAUTH_REQUIRED"
    NOTICE_OUTDATED = "NOTICE_OUTDATED"
    # Famiglia vera (uscita dalla simulazione)
    HOUSEHOLD_MISSING = "HOUSEHOLD_MISSING"
    HOUSEHOLD_EXISTS = "HOUSEHOLD_EXISTS"
    # Competenze e obiettivo (CR-003)
    UNKNOWN_SKILL = "UNKNOWN_SKILL"
    TRAINING_STALE = "TRAINING_STALE"  # CR-003 I10: la proposta di oggi è cambiata
    # Trascrizione (CR-004 O1)
    STT_UNAVAILABLE = "STT_UNAVAILABLE"
    AUDIO_UNREADABLE = "AUDIO_UNREADABLE"
    # «Ripeti con Passo» (CR-004 O1)
    ORAL_DISCARDED = "ORAL_DISCARDED"  # 410: prova scartata, il suo ID non si riusa
    ORAL_EXPIRED = "ORAL_EXPIRED"  # 410: prova scaduta
    ORAL_TURN_OPEN = "ORAL_TURN_OPEN"  # c'è già un turno aperto
    ORAL_SEGMENT_CONFLICT = "ORAL_SEGMENT_CONFLICT"  # stesso segmento, audio o posizione diversi
    ORAL_NOT_CONFIRMABLE = "ORAL_NOT_CONFIRMABLE"  # turno aperto, parti mancanti o in lavorazione, testo vuoto
    ORAL_LIMIT = "ORAL_LIMIT"  # troppi turni o segmenti
    ORAL_BUSY = "ORAL_BUSY"  # 503: troppe trascrizioni in attesa, riprova
    ORAL_MATERIAL_CHANGED = "ORAL_MATERIAL_CHANGED"  # 409: materiale o fonte cambiati mentre si proponevano i punti
    ORAL_GRID = "ORAL_GRID"  # 409: i punti non si possono proporre, aggiungere o confermare così
    ORAL_GRID_UNAVAILABLE = "ORAL_GRID_UNAVAILABLE"  # 503: non si riescono a proporre i punti adesso
    STT_TIMEOUT = "STT_TIMEOUT"
    STT_KEY_REJECTED = "STT_KEY_REJECTED"  # il fornitore rifiuta la chiave della famiglia (CR-004 O9)
    STT_CREDIT = "STT_CREDIT"  # credito finito sul fornitore
    STT_LIMIT = "STT_LIMIT"  # troppe richieste al fornitore
    STT_MODEL = "STT_MODEL"  # il modello non c'è o non garantisce che la voce non venga conservata
    ORAL_QUESTION = "ORAL_QUESTION"  # 409: la domanda non si può fare o saltare adesso (CR-004 O5)
    ORAL_HINT = "ORAL_HINT"  # 409: qui non ci sono indizi, o la risposta è già confermata
    ORAL_SHARE_GONE = "ORAL_SHARE_GONE"  # 410: condivisione revocata o scaduta (CR-004 O8)
    ORAL_COMPARE = "ORAL_COMPARE"  # 409: il confronto non si può fare così, o ciò che confrontava è cambiato
    ORAL_COMPARE_UNAVAILABLE = "ORAL_COMPARE_UNAVAILABLE"  # 503: il confronto non riesce adesso
    # Prove
    TRIAL_OPEN_ITEMS = "TRIAL_OPEN_ITEMS"
    TRIAL_CLOSED = "TRIAL_CLOSED"
    # Generici
    IDEMPOTENCY_KEY_REQUIRED = "IDEMPOTENCY_KEY_REQUIRED"
    IDEMPOTENCY_KEY_REUSED = "IDEMPOTENCY_KEY_REUSED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    NOT_FOUND = "NOT_FOUND"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    NOT_READY = "NOT_READY"
    INTERNAL = "INTERNAL"


# Politica di ripetizione per esito (S1-05). Valore = numero massimo di tentativi
# complessivi per quel tipo di errore.
RETRY_POLICY: dict[ErrorCode, int] = {
    ErrorCode.TIMEOUT: 3,
    ErrorCode.AI_UNAVAILABLE: 3,
    ErrorCode.INVALID_RESPONSE: 2,  # definitivo dopo 1 ripetizione
    ErrorCode.BUDGET_EXCEEDED: 1,  # subito definitivo
}


class StrictModel(BaseModel):
    """Base di tutti i contratti: campi extra vietati, input mai ripetuto negli errori (S1-10)."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class ApiModel(BaseModel):
    """Base dei modelli dell'API pubblica: JSON in camelCase."""

    model_config = ConfigDict(
        extra="forbid",
        hide_input_in_errors=True,
        alias_generator=to_camel,
        populate_by_name=True,
    )


class ProblemLocation(StrictModel):

    loc: list[str | int]
    type: str


class Problem(ApiModel):
    """application/problem+json. Mai dati originali: solo codice, posizione e tipo."""

    type: str = "about:blank"
    title: str
    status: int
    code: ErrorCode
    detail: str | None = None
    errors: list[ProblemLocation] | None = None
    fields: list[str] | None = Field(default=None, description="Nomi dei campi coinvolti, mai i valori")
    commitment_id: str | None = None
    current_version: int | None = None
    attempts_left: int | None = Field(default=None, description="PIN_WRONG: tentativi prima del blocco")
    retry_after_minutes: int | None = Field(default=None, description="PIN_LOCKED: minuti prima di riprovare")
    current_revision: int | None = Field(default=None, description="CAPTURE_STALE, turno orale: revisione attuale")
