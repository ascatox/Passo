"""CR-004 O4: il riscontro, dalle prove. Regole pure: nessun voto, nessun numero, nessun apprezzamento inventato.

Ogni punto ha il primo esito (detto spontaneamente) e, se è stato ripetuto, quello di dopo: l'integrazione non cambia
ciò che era stato detto all'inizio. Ciò che lo studente contesta sparisce dalle priorità e dalla prossima domanda.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

EXPOSED, PARTIAL, CONTRAST = "EXPOSED", "PARTIAL", "CONTRAST"
NOT_MENTIONED, TO_VERIFY = "NOT_MENTIONED", "TO_VERIFY"
MAX_GOOD, MAX_PRIORITIES = 3, 2
RELEVANT = 2


@dataclass(frozen=True)
class Point:
    concept_id: str
    title: str
    relevance: int
    ord: int
    first: str
    after: str | None = None
    reason: str = ""  # motivo dell'esito più recente
    contested: bool = False  # è contestata la prova più recente
    mentioned: bool = False  # c'è una frase dello studente
    question: str | None = None
    help: str | None = None  # CR-004 O5: aiuto avuto nella risposta più recente

    @property
    def latest(self) -> str:
        return self.after or self.first


def _priority(p: Point) -> tuple[int, int, int]:
    """Contrasto, parziale rilevante, non menzionato rilevante, da verificare; poi il resto."""
    relevant = p.relevance >= RELEVANT
    rank = {CONTRAST: 0, PARTIAL: 1 if relevant else 4, NOT_MENTIONED: 2 if relevant else 5, TO_VERIFY: 3}[p.latest]
    return rank, -p.relevance, p.ord


def ask_order(p: Point) -> tuple[int, int, int]:
    """La prossima domanda: un contrasto, poi un punto di cui non si è ancora parlato (lì c'è da ascoltare, il
    parziale si vede già), poi il resto."""
    relevant = p.relevance >= RELEVANT
    rank = {CONTRAST: 0, NOT_MENTIONED: 1 if relevant else 4, PARTIAL: 2, TO_VERIFY: 3}[p.latest]
    return rank, -p.relevance, p.ord


def _join(titles: Sequence[str]) -> str:
    return titles[0] if len(titles) == 1 else f"{', '.join(titles[:-1])} e {titles[-1]}"


def build(points: Sequence[Point]) -> dict:
    """{headline, good, covered, priorities, others, contested, next} con i Point al loro posto."""
    contested = [p for p in points if p.contested]
    open_ = [p for p in points if not p.contested]
    good = sorted((p for p in open_ if p.latest == EXPOSED), key=lambda p: (-p.relevance, p.ord))[:MAX_GOOD]
    priorities = sorted((p for p in open_ if p.latest != EXPOSED), key=_priority)[:MAX_PRIORITIES]
    shown = {p.concept_id for p in (*good, *priorities, *contested)}
    others = sorted((p for p in points if p.concept_id not in shown), key=lambda p: p.ord)
    covered = [] if good else [p.title for p in sorted(open_, key=lambda p: p.ord) if p.mentioned]
    if good:
        headline = "Ecco com'è andata."
    elif covered:
        headline = f"Hai parlato di: {_join(covered)}."
    else:
        headline = "In quello che hai detto non ho riconosciuto i punti scelti."
    # Dopo un secondo tentativo lo stesso punto non si richiede subito; tra fonti in conflitto si sceglie prima.
    askable = sorted((p for p in open_ if p.latest != EXPOSED and p.after is None and p.reason != "SOURCE_CONFLICT"),
                     key=ask_order)
    following = None
    if askable:
        p = askable[0]
        following = {"conceptId": p.concept_id, "questionText": p.question or f"Racconta con parole tue: {p.title}.",
                     "reason": p.latest}
    return {"headline": headline, "good": good, "priorities": priorities, "others": others, "contested": contested,
            "next": following}
