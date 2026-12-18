"""Contratto privato core -> ai per l'indizio con fonte (B16, RF15, RN05).

Il core invia il passaggio, i soli estratti pertinenti (da 1 a 3) e le stringhe vietate (risultato del
problema). Senza estratti la richiesta non parte: il contratto stesso lo vieta. La risposta del modello si
valida qui, con le stesse regole in ai e in core: una citazione che non sta nell'estratto, o un testo che
contiene il risultato, rendono la risposta inutilizzabile.
"""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field

from .errors import StrictModel
from .extraction import ExtractMode, Usage

HINT_SCHEMA_VERSION = "hint-1"
MAX_HINT_CHARS = 400


class HintStep(StrictModel):
    exercise_id: Annotated[str, Field(max_length=40)]
    id: Annotated[str, Field(max_length=40)]
    prompt: Annotated[str, Field(max_length=500)]


class HintExcerpt(StrictModel):
    excerpt_id: Annotated[str, Field(pattern=r"^e[1-3]$")]
    page_ref: Annotated[str, Field(max_length=80)]
    text: Annotated[str, Field(min_length=1, max_length=2000)]


class HintRequest(StrictModel):
    request_id: UUID
    step: HintStep
    excerpts: list[HintExcerpt] = Field(min_length=1, max_length=3, description="Mai vuoto: niente estratti, "
                                                                                 "niente chiamata")
    forbidden: list[Annotated[str, Field(max_length=40)]] = Field(min_length=1, max_length=20)


class HintStatus(StrEnum):
    OK = "OK"
    REFUSED_SOLUTION = "REFUSED_SOLUTION"  # il modello rifiuta di dare la soluzione


class HintCitation(StrictModel):
    excerpt_id: str
    quote: Annotated[str, Field(min_length=3, max_length=300)]


class HintOutput(StrictModel):
    status: HintStatus
    text: Annotated[str, Field(max_length=MAX_HINT_CHARS)]
    citations: list[HintCitation] = Field(max_length=3)


class HintMeta(StrictModel):
    schema_version: str
    mode: ExtractMode
    latency_ms: int | None = Field(default=None, ge=0)
    usage: Usage
    model: str | None = Field(default=None, max_length=80)
    prompt_version: str | None = Field(default=None, max_length=40)


class HintEnvelope(StrictModel):
    output: HintOutput
    meta: HintMeta


class HintRejected(ValueError):
    """Risposta inutilizzabile. Il motivo è un codice, mai il testo (S1-10)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def normalize(text: str) -> str:
    """Confronto robusto: minuscole, senza spazi, ² come 2, virgola decimale come punto."""
    t = unicodedata.normalize("NFKC", text).lower().replace("^", "").replace(",", ".")
    return re.sub(r"\s+", "", t)


def squash(text: str) -> str:
    """Spazi e a capo ridotti a uno spazio: una citazione può attraversare un a capo del PDF."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def validate_hint(output: HintOutput, request: HintRequest) -> HintOutput:
    """RN05: OK con almeno una citazione; ogni citazione esiste ed è contenuta nel suo estratto; nessuna
    stringa vietata (con varianti di formato) nel testo né nelle citazioni."""
    if output.status is HintStatus.REFUSED_SOLUTION:
        return output
    if not output.citations:
        raise HintRejected("NO_CITATION")
    if not output.text.strip():
        raise HintRejected("EMPTY_TEXT")
    excerpts = {e.excerpt_id: squash(e.text) for e in request.excerpts}
    for c in output.citations:
        if c.excerpt_id not in excerpts:
            raise HintRejected("UNKNOWN_EXCERPT")
        if squash(c.quote) not in excerpts[c.excerpt_id]:
            raise HintRejected("QUOTE_NOT_IN_EXCERPT")
    for f in request.forbidden:
        nf = normalize(f)
        if nf and (nf in normalize(output.text) or any(nf in normalize(c.quote) for c in output.citations)):
            raise HintRejected("CONTAINS_RESULT")
    return output
