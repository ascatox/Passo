"""Allenamento 3-8-4 (CR-003 I10): dove farlo stare nella giornata e quali esercizi usare. Funzioni pure.

L'allenamento usa una parte di un blocco già accettato oppure tempo libero dentro la disponibilità: non allunga la
giornata e non scrive nel piano. Un compito che va finito oggi non cede minuti.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from passo_contracts.api import BlockState, BlockType

from ..availability import Interval, _subtract

PHASES = (3, 8, 4)  # Ti mostro, Facciamolo insieme, Adesso prova tu
MINUTES = sum(PHASES)
MIN_LEFT = 5  # il blocco resta un blocco di compiti: un pezzo del piano non è più corto di così


@dataclass(frozen=True)
class Slot:
    seq: int
    start: int
    end: int
    type: BlockType
    state: BlockState
    subject: str | None = None
    label: str | None = None
    deadline: date | None = None


@dataclass(frozen=True)
class Place:
    start: int
    end: int
    seq: int | None = None
    label: str | None = None
    left: int = 0


def place(day: date, subject: str, blocks: Sequence[Slot], free: Sequence[Interval], *, brk: int,
          now: int = 0) -> Place | None:
    """Prima un blocco della stessa materia, non iniziato e non in scadenza; poi il primo tempo libero dopo `now`,
    con una pausa dal lavoro vicino."""
    for b in blocks:
        if (b.type is BlockType.WORK and b.state is BlockState.PENDING
                and (b.subject or "").strip().casefold() == subject.casefold()
                and (b.deadline is None or b.deadline > day) and b.end - b.start >= MINUTES + MIN_LEFT):
            return Place(b.start, b.start + MINUTES, b.seq, b.label, b.end - b.start - MINUTES)
    # Un blocco saltato non occupa tempo; il margine sì, perché è lì per gli imprevisti.
    busy = [Interval(max(0, b.start - (brk if b.type is BlockType.WORK else 0)),
                     b.end + (brk if b.type is BlockType.WORK else 0))
            for b in blocks if b.state is not BlockState.SKIPPED]
    for i in _subtract(list(free), busy + ([Interval(0, now)] if now else [])):
        if i.end - i.start >= MINUTES:
            return Place(i.start, i.start + MINUTES)
    return None


def pick(pool: Sequence[str], used: Mapping[str, datetime], exclude: str | None = None) -> str:
    """Prima un esercizio mai visto, poi quello visto da più tempo."""
    options = [e for e in pool if e != exclude]
    never = [e for e in options if e not in used]
    return never[0] if never else min(options, key=lambda e: (used[e], options.index(e)))
