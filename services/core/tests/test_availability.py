"""Regole pure della disponibilità (B09)."""

from datetime import date, time

from passo_contracts.api import AvailabilityKind, AvailabilitySlot
from passo_core.availability import effective, problems

A, U = AvailabilityKind.AVAILABLE, AvailabilityKind.UNAVAILABLE
MON = date(2026, 12, 14)


def slot(start: str, end: str, kind=A, weekday: int | None = 1, on: date | None = None) -> AvailabilitySlot:
    return AvailabilitySlot(weekday=None if on else weekday, on_date=on, start=time.fromisoformat(start),
                            end=time.fromisoformat(end), kind=kind)


def spans(slots, day=MON) -> list[tuple[int, int]]:
    return [(i.start, i.end) for i in effective(slots, day)]


def test_no_slots_no_time() -> None:
    assert spans([]) == []


def test_weekly_minus_unavailable_and_date_exceptions() -> None:
    slots = [slot("15:00", "18:00"), slot("16:20", "16:35", U), slot("17:30", "19:00", U, on=MON),
             slot("09:00", "10:00", on=MON), slot("15:00", "16:00", weekday=2)]
    assert spans(slots) == [(540, 600), (900, 980), (995, 1050)]


def test_adjacent_available_merge_and_unavailable_covering_all() -> None:
    assert spans([slot("15:00", "16:00"), slot("16:00", "17:00", on=MON)]) == [(900, 1020)]
    assert spans([slot("15:00", "16:00"), slot("14:00", "18:00", U)]) == []


def test_other_days_ignored() -> None:
    assert spans([slot("15:00", "16:00", weekday=2), slot("10:00", "11:00", on=date(2026, 12, 15))]) == []


def test_problems() -> None:
    assert problems([slot("15:00", "16:00"), slot("16:00", "17:00")]) == (None, [])
    assert problems([slot("15:00", "16:00"), slot("15:55", "17:00")]) == ("OVERLAP", ["slots.1.start"])
    assert problems([slot("15:00", "16:00"), slot("15:30", "15:45", U)]) == (None, [])  # tipi diversi: ammesso
    assert problems([slot("16:00", "15:00")]) == ("INVALID", ["slots.0.end"])
    assert problems([slot("15:01", "16:00")]) == ("INVALID", ["slots.0.start"])
