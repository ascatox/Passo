"""«Ripeti con Passo» (CR-004 O1): regole pure su stato del turno, testo, revisioni e conferma.

Nessun database e nessuna rete. Un turno si conclude solo con «Ho finito»; vale solo il testo confermato; ogni
modifica sale di revisione e riporta un turno confermato a «chiuso».
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

OPEN, CLOSED, CONFIRMED = "OPEN", "CLOSED", "CONFIRMED"
PENDING, RUNNING, DONE, FAILED, MANUAL = "PENDING", "RUNNING", "DONE", "FAILED", "MANUAL"


@dataclass(frozen=True)
class Segment:
    state: str  # stato effettivo: un lavoro fermo da troppo tempo è già FAILED
    text: str | None
    unresolved: bool
    audio: bool  # False: testo scritto a mano per il turno intero


def effective_state(state: str, age_s: float | None, limit_s: float) -> str:
    """Un segmento in lavorazione oltre il limite (per esempio dopo un riavvio) si legge come non riuscito."""
    if state in (PENDING, RUNNING) and age_s is not None and age_s >= limit_s:
        return FAILED
    return state


def turn_after_change(state: str) -> str:
    return CLOSED if state == CONFIRMED else state


def confirm_problem(turn_state: str, segments: Sequence[Segment], expected: int | None) -> str | None:
    """Perché il testo non si può ancora confermare; None se si può."""
    if turn_state == OPEN:
        return "Premi prima «Ho finito»"
    manual = any(not s.audio and (s.text or "").strip() for s in segments)
    if any(s.state in (PENDING, RUNNING) for s in segments):
        return "Sto ancora trascrivendo una parte"
    if not manual:
        if any(s.state == FAILED and not s.unresolved for s in segments):
            return "Una parte non è stata trascritta: riprova, scrivila a mano o segnala che resta in sospeso"
        if expected is not None and sum(1 for s in segments if s.audio) < expected:
            return "Manca una parte della registrazione: riprova o scrivi il testo a mano"
    if not any((s.text or "").strip() and not s.unresolved for s in segments):
        return "Non c'è ancora testo da confermare"
    return None


@dataclass(frozen=True)
class Joined:
    text: str
    uncertain: list[dict]  # {"from", "to"} sul testo unito
    pieces: list[dict]  # {"startMs", "endMs", "from", "to"}


def join(pieces: Iterable[tuple[int, int, str, Sequence[tuple[int, int]]]]) -> Joined:
    """Unisce i pezzi della trascrizione (inizio, fine, testo, punti incerti) e sposta gli intervalli."""
    text, uncertain, out = "", [], []
    for start_ms, end_ms, piece, spans in pieces:
        lead = len(piece) - len(piece.lstrip())
        clean = piece.strip()
        if not clean:
            continue
        base = len(text) + (1 if text else 0)
        text = f"{text} {clean}" if text else clean
        out.append({"startMs": start_ms, "endMs": end_ms, "from": base, "to": base + len(clean)})
        for a, b in spans:
            a, b = max(a - lead, 0), min(b - lead, len(clean))
            if a < b:
                uncertain.append({"from": base + a, "to": base + b})
    return Joined(text, uncertain, out)


@dataclass(frozen=True)
class Edit:
    text: str | None
    state: str
    unresolved: bool
    text_changed: bool


def edit(state: str, text: str | None, unresolved: bool, new_text: str, new_unresolved: bool) -> Edit | None:
    """Effetto di una correzione su un segmento; None se non cambia nulla. `state` è quello effettivo.

    Chi scrive il testo di una parte non trascritta (o ancora in lavorazione) la prende in mano: diventa MANUAL.
    Un testo vuoto su una parte senza testo non la tocca.
    """
    changed = new_text != (text or "")
    if not changed and new_unresolved == unresolved:
        return None
    if changed and new_text.strip() and state in (PENDING, RUNNING, FAILED):
        state = MANUAL
    return Edit(new_text if changed else text, state, new_unresolved, changed)
