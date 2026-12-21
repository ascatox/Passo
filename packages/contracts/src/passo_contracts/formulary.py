"""Contratto privato core -> ai per il formulario generato in bozza (B20, RF14, T06).

Il core invia la materia e gli estratti dei soli materiali scelti per la sessione (da 1 a 6). Il modello propone
le formule che compaiono negli estratti, ciascuna con la frase da cui viene. Ogni voce si controlla da sola: una
voce che non regge (citazione o formula non presenti nell'estratto, simboli che non stanno nella formula, unità
assenti dal testo, risultato del problema) si scarta, le altre restano. Lo studente approva, corregge o scarta.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import Field

from .errors import StrictModel
from .extraction import ExtractMode, Usage
from .hint import normalize, squash

FORMULARY_SCHEMA_VERSION = "formulary-1"
MAX_ITEMS = 12


class FormularyExcerpt(StrictModel):
    excerpt_id: Annotated[str, Field(pattern=r"^e[1-6]$")]
    page_ref: Annotated[str, Field(max_length=80)]
    text: Annotated[str, Field(min_length=1, max_length=2000)]


class FormularyRequest(StrictModel):
    request_id: UUID
    subject: Annotated[str, Field(max_length=40)]
    excerpts: list[FormularyExcerpt] = Field(min_length=1, max_length=6, description="Mai vuoto: niente estratti, "
                                                                                     "niente chiamata")
    forbidden: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=20)


class FormularySymbol(StrictModel):
    symbol: Annotated[str, Field(min_length=1, max_length=12)]
    meaning: Annotated[str, Field(min_length=1, max_length=80)]
    unit: Annotated[str, Field(max_length=20)] = Field(description="Unità come scritta nel testo; vuota se manca")


class FormularyItem(StrictModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    formula: Annotated[str, Field(min_length=1, max_length=120)]
    symbols: list[FormularySymbol] = Field(max_length=8)
    excerpt_id: str
    quote: Annotated[str, Field(min_length=3, max_length=300)]


class FormularyOutput(StrictModel):
    items: list[FormularyItem] = Field(max_length=MAX_ITEMS)


class FormularyMeta(StrictModel):
    schema_version: str
    mode: ExtractMode
    latency_ms: int | None = Field(default=None, ge=0)
    usage: Usage
    model: str | None = Field(default=None, max_length=80)
    prompt_version: str | None = Field(default=None, max_length=40)


class FormularyEnvelope(StrictModel):
    output: FormularyOutput
    meta: FormularyMeta


def check_item(item: FormularyItem, request: FormularyRequest) -> str | None:
    """Motivo per cui la voce non regge (un codice, mai il testo), oppure None."""
    excerpts = {e.excerpt_id: e.text for e in request.excerpts}
    if item.excerpt_id not in excerpts:
        return "UNKNOWN_EXCERPT"
    text = excerpts[item.excerpt_id]
    if squash(item.quote) not in squash(text):
        return "QUOTE_NOT_IN_EXCERPT"
    if normalize(item.formula) not in normalize(text):
        return "FORMULA_NOT_IN_EXCERPT"  # simboli e operatori come nel testo dello studente
    formula = normalize(item.formula)
    material = normalize(" ".join(excerpts.values()))  # l'unità può stare in un altro paragrafo del materiale
    for s in item.symbols:
        if normalize(s.symbol) not in formula:
            return "SYMBOL_NOT_IN_FORMULA"
        if s.unit.strip() and normalize(s.unit) not in material:
            return "UNIT_NOT_IN_EXCERPT"
    for f in request.forbidden:
        nf = normalize(f)
        if nf and any(nf in normalize(x) for x in (item.formula, item.quote, item.name)):
            return "CONTAINS_RESULT"
    return None


def validate_formulary(output: FormularyOutput, request: FormularyRequest) -> tuple[list[FormularyItem], list[str]]:
    """Voci che reggono (senza doppioni della stessa formula) e motivi di quelle scartate."""
    kept: list[FormularyItem] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for item in output.items:
        reason = check_item(item, request)
        if reason is None and normalize(item.formula) in seen:
            reason = "DUPLICATE"
        if reason:
            dropped.append(reason)
            continue
        seen.add(normalize(item.formula))
        kept.append(item)
    return kept, dropped
