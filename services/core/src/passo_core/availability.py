"""Disponibilità (B09): regole pure, senza database, usate dal core e dal planner (B11).

Per una data: fasce settimanali AVAILABLE del giorno + eccezioni AVAILABLE sulla data, meno ogni
fascia UNAVAILABLE (settimanale o sulla data). Nessuna disponibilità presunta: senza fasce, zero minuti.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, time

from passo_contracts.api import AvailabilityKind, AvailabilitySlot

GRID_MIN = 5  # fasce su multipli di 5 minuti, come i blocchi del piano


@dataclass(frozen=True)
class Interval:
    start: int  # minuti dalla mezzanotte
    end: int


def to_min(t: time) -> int:
    return t.hour * 60 + t.minute


def to_time(m: int) -> time:
    return time(m // 60, m % 60)


def _merge(intervals: Iterable[Interval]) -> list[Interval]:
    out: list[Interval] = []
    for iv in sorted(intervals, key=lambda i: (i.start, i.end)):
        if out and iv.start <= out[-1].end:
            out[-1] = Interval(out[-1].start, max(out[-1].end, iv.end))
        else:
            out.append(iv)
    return out


def _subtract(base: list[Interval], cuts: list[Interval]) -> list[Interval]:
    result = base
    for c in cuts:
        nxt: list[Interval] = []
        for b in result:
            if c.end <= b.start or c.start >= b.end:
                nxt.append(b)
                continue
            if c.start > b.start:
                nxt.append(Interval(b.start, c.start))
            if c.end < b.end:
                nxt.append(Interval(c.end, b.end))
        result = nxt
    return result


def applies(slot: AvailabilitySlot, day: date) -> bool:
    return slot.on_date == day if slot.on_date is not None else slot.weekday == day.isoweekday()


def effective(slots: Sequence[AvailabilitySlot], day: date) -> list[Interval]:
    todays = [s for s in slots if applies(s, day)]
    available = _merge(Interval(to_min(s.start), to_min(s.end)) for s in todays
                       if s.kind is AvailabilityKind.AVAILABLE)
    unavailable = _merge(Interval(to_min(s.start), to_min(s.end)) for s in todays
                         if s.kind is AvailabilityKind.UNAVAILABLE)
    return _subtract(available, unavailable)


def unavailable(slots: Sequence[AvailabilitySlot], day: date) -> list[Interval]:
    """Indisponibilità del giorno (settimanali e sulla data), unite: il planner le mostra e le usa per i fissati."""
    return _merge(Interval(to_min(s.start), to_min(s.end)) for s in slots
                  if applies(s, day) and s.kind is AvailabilityKind.UNAVAILABLE)


def problems(slots: Sequence[AvailabilitySlot]) -> tuple[str | None, list[str]]:
    """Esito della validazione: (None, []) se valido, altrimenti ("INVALID" | "OVERLAP", ['slots.2.end', ...])."""
    errors: list[str] = []
    for i, s in enumerate(slots):
        if (s.weekday is None) == (s.on_date is None):
            errors.append(f"slots.{i}.weekday")
        if s.start >= s.end:
            errors.append(f"slots.{i}.end")
        for name in ("start", "end"):
            t: time = getattr(s, name)
            if t.second or t.microsecond or t.minute % GRID_MIN:
                errors.append(f"slots.{i}.{name}")
    if errors:
        return "INVALID", errors
    # Sovrapposizioni tra fasce dello stesso tipo nello stesso giorno o data: ambigue, rifiutate.
    for i, a in enumerate(slots):
        for j in range(i + 1, len(slots)):
            b = slots[j]
            same_day = (a.weekday is not None and a.weekday == b.weekday) or (
                a.on_date is not None and a.on_date == b.on_date)
            if same_day and a.kind == b.kind and to_min(a.start) < to_min(b.end) and to_min(b.start) < to_min(a.end):
                errors.append(f"slots.{j}.start")
    return ("OVERLAP", errors) if errors else (None, [])
