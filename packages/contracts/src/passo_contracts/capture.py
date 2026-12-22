"""Contratto privato core -> ai per l'acquisizione in linguaggio naturale (CR-001).

passo-ai interpreta il messaggio dello studente e restituisce operazioni tipizzate: proposte, mai scritture.
Il modello non vede id del database: l'agenda arriva come riferimenti opachi (e1, e2…) e le righe della proposta
come p1, p2…; il core li risolve, controlla permessi e versioni e decide cosa mostrare.

Le date non si calcolano nel modello: il modello dice come è espressa la data (giorno della settimana, «domani»,
data scritta, nessuna scadenza, da comunicare) e il core la risolve rispetto all'istante di invio, nel fuso
Europe/Rome. Così la stessa frase dà lo stesso risultato in replay e dal vivo, qualunque sia il giorno.

Operazioni ammesse: CREATE (nuova attività), CORRECT (correzione di una riga della proposta), COMPLETE (completare
una bozza in «Da chiarire»), MOVE (spostare un impegno già in agenda), LINK (pagine di studio da collegare a una
verifica già in agenda: nessuna attività nuova, il file non si conserva). Non esistono cancellazioni: una frase che
chiede di cancellare o una richiesta dentro un documento non diventano mai un'operazione.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from .errors import StrictModel
from .extraction import DraftKind, ExtractMode, Usage

CAPTURE_SCHEMA_VERSION = "capture-1"
MAX_TEXT = 4000
MAX_OPS = 20
MAX_CONTEXT = 60
MAX_ATTACHMENTS = 6
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # limite del fornitore per un'immagine; i PDF restano sotto la stessa soglia
MAX_ATTACHMENT_PAGES = 10
MAX_READING = 4000

Subject = Annotated[str, Field(min_length=1, max_length=80)]
Title = Annotated[str, Field(min_length=1, max_length=200)]
Exercise = Annotated[str, Field(min_length=1, max_length=40)]
_Date = date  # il campo «date» di When nasconde il tipo nel corpo della classe


class WhenType(StrEnum):
    DATE = "DATE"  # data scritta: «15 dicembre», «15/12»
    IN_DAYS = "IN_DAYS"  # «oggi» (0), «domani» (1), «dopodomani» (2), «tra una settimana» (7)
    WEEKDAY = "WEEKDAY"  # «mercoledì»: il primo mercoledì dopo il giorno di invio
    UNKNOWN = "UNKNOWN"  # la scadenza esiste ma va ancora comunicata, o è dubbia
    NONE = "NONE"  # detto esplicitamente che non c'è scadenza
    MISSING = "MISSING"  # il testo non dice nulla sulla scadenza


class When(StrictModel):
    type: WhenType
    date: _Date | None = Field(default=None, description="Solo DATE")
    days: int | None = Field(default=None, ge=0, le=60, description="Solo IN_DAYS")
    weekday: int | None = Field(default=None, ge=0, le=6,
                                description="WEEKDAY (0 = lunedì); con DATE, il giorno scritto accanto alla data")
    quote: Annotated[str, Field(max_length=80)] = Field(default="", description="Parole del testo che dicono quando")
    anchor: _Date | None = Field(
        default=None, description="Solo IN_DAYS e WEEKDAY: data scritta nel testo da cui contare (messaggio "
                                  "inoltrato con la sua data, pagina del registro datata). Assente: dall'invio")

    @model_validator(mode="after")
    def _consistent(self) -> When:
        if self.anchor is not None and self.type not in (WhenType.IN_DAYS, WhenType.WEEKDAY):
            raise ValueError("anchor solo con IN_DAYS o WEEKDAY")
        need = {WhenType.DATE: "date", WhenType.IN_DAYS: "days", WhenType.WEEKDAY: "weekday"}.get(self.type)
        if need and getattr(self, need) is None:
            raise ValueError(f"{self.type.value} richiede {need}")
        if self.type is not WhenType.DATE and self.date is not None:
            raise ValueError("date solo con DATE")
        if self.type is not WhenType.IN_DAYS and self.days is not None:
            raise ValueError("days solo con IN_DAYS")
        if self.type not in (WhenType.WEEKDAY, WhenType.DATE) and self.weekday is not None:
            raise ValueError("weekday solo con WEEKDAY o DATE")
        return self


class Selector(StrictModel):
    """Come lo studente indica una riga o un impegno già esistente: «storia», «quella di venerdì»."""

    subject: Subject | None = None
    kind: DraftKind | None = None
    when: When | None = None
    exercises: list[Exercise] = Field(default_factory=list, max_length=50)


class OpKind(StrEnum):
    CREATE = "CREATE"
    CORRECT = "CORRECT"
    COMPLETE = "COMPLETE"
    MOVE = "MOVE"
    LINK = "LINK"


class CaptureOp(StrictModel):
    op: OpKind
    row: Annotated[str, Field(pattern=r"^p\d{1,3}$")] | None = Field(
        default=None, description="CORRECT: riga della proposta, se il riferimento è certo")
    target: Annotated[str, Field(pattern=r"^e\d{1,3}$")] | None = Field(
        default=None, description="COMPLETE, MOVE e LINK: elemento dell'agenda, se il riferimento è certo")
    match: Selector | None = Field(default=None, description="CORRECT, COMPLETE, MOVE, LINK: come viene indicato")
    kind: DraftKind | None = None
    oral: bool | None = Field(default=None, description="Interrogazione orale (true) o prova scritta (false)")
    subject: Subject | None = None
    title: Title | None = None
    when: When | None = Field(default=None, description="Nuova scadenza; assente = non detta o invariata")
    pages_from: int | None = Field(default=None, ge=1, le=5000)
    pages_to: int | None = Field(default=None, ge=1, le=5000)
    exercises: list[Exercise] = Field(default_factory=list, max_length=50)
    quote: Annotated[str, Field(min_length=1, max_length=300)] = Field(
        description="Frammento del messaggio da cui viene l'operazione, copiato parola per parola")

    @model_validator(mode="after")
    def _pages(self) -> CaptureOp:
        if self.pages_to is not None and self.pages_from is None:
            raise ValueError("pages_to senza pages_from")
        if self.pages_from is not None and self.pages_to is not None and self.pages_to < self.pages_from:
            raise ValueError("intervallo di pagine invertito")
        return self


AttachmentId = Annotated[str, Field(pattern=r"^a\d$")]


class AttachmentReading(StrictModel):
    """Cosa il modello ha letto in un allegato (CR-002 I3.4). Il core accetta un'operazione solo se la sua citazione
    sta nel messaggio o in una di queste trascrizioni; le trascrizioni non vengono salvate."""

    attachment: AttachmentId
    readable: bool = Field(description="false se l'allegato è illeggibile o non riguarda la scuola")
    text: Annotated[str, Field(max_length=MAX_READING)] = Field(
        description="Trascrizione fedele delle sole parti che riguardano compiti, verifiche e interrogazioni")


class CaptureOutput(StrictModel):
    ops: list[CaptureOp] = Field(max_length=MAX_OPS)
    readings: list[AttachmentReading] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)


class ContextItem(StrictModel):
    """Impegno attivo o bozza aperta del profilo, senza id del database."""

    ref: Annotated[str, Field(pattern=r"^e\d{1,3}$")]
    status: Annotated[str, Field(pattern=r"^(COMMITMENT|DRAFT)$")]
    kind: DraftKind | None
    subject: str | None
    title: str | None
    due: Annotated[str, Field(max_length=20)] = Field(description="Data ISO, UNKNOWN, NONE o vuoto")
    exercises: list[str] = Field(default_factory=list)


class ProposalRow(StrictModel):
    id: Annotated[str, Field(pattern=r"^p\d{1,3}$")]
    kind: DraftKind | None
    subject: str | None
    title: str | None
    due: Annotated[str, Field(max_length=20)]


class CaptureAttachment(StrictModel):
    """Foto, screenshot o PDF già controllati dal core (tipo dai magic bytes, struttura, pagine). Un PDF con testo
    arriva come testo (meno dati al fornitore); una scansione arriva come documento."""

    id: AttachmentId
    mime: Literal["image/png", "image/jpeg", "application/pdf"]
    pages: int = Field(ge=1, le=MAX_ATTACHMENT_PAGES)
    content_b64: str | None = Field(default=None, max_length=(MAX_ATTACHMENT_BYTES * 4) // 3 + 4)
    text: Annotated[str, Field(max_length=MAX_TEXT * 5)] | None = Field(
        default=None, description="Testo del PDF, pagina per pagina, quando il file lo contiene")

    @model_validator(mode="after")
    def _one(self) -> CaptureAttachment:
        if (self.content_b64 is None) == (self.text is None):
            raise ValueError("un allegato ha contenuto o testo, non entrambi")
        return self


class CaptureRequest(StrictModel):
    request_id: UUID
    text: Annotated[str, Field(max_length=MAX_TEXT)]
    attachments: list[CaptureAttachment] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)
    origin: Literal["MESSAGE", "PHOTO", "DOCUMENT"] = Field(
        default="MESSAGE", description="Messaggio dello studente o testo letto da un allegato")
    sent_at: datetime = Field(description="Istante di invio, con fuso")
    timezone: Annotated[str, Field(max_length=40)] = "Europe/Rome"
    context: list[ContextItem] = Field(default_factory=list, max_length=MAX_CONTEXT)
    rows: list[ProposalRow] = Field(default_factory=list, max_length=MAX_OPS * 3)

    @model_validator(mode="after")
    def _something(self) -> CaptureRequest:
        if not self.text.strip() and not self.attachments:
            raise ValueError("messaggio vuoto senza allegati")
        return self


class CaptureMeta(StrictModel):
    schema_version: str
    mode: ExtractMode
    latency_ms: int | None = Field(default=None, ge=0)
    usage: Usage
    model: str | None = None
    prompt_version: str | None = None


class CaptureEnvelope(StrictModel):
    output: CaptureOutput
    meta: CaptureMeta


# --- testo -------------------------------------------------------------------------------------------------------


def replay_key(text: str) -> str:
    """Chiave del replay: minuscole, senza accenti né punteggiatura, spazi ridotti."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^\w]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def quote_in(quote: str, text: str) -> bool:
    """La citazione sta nel messaggio (stesso confronto della chiave del replay)."""
    q = replay_key(quote)
    return bool(q) and q in replay_key(text)

