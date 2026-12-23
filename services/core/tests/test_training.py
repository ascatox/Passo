"""CR-003 I10 · dove sta l'allenamento nella giornata e quali contenuti usa. Funzioni pure, senza database."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from passo_contracts.api import BlockState, BlockType
from passo_core import content, learning
from passo_core.availability import Interval
from passo_core.domain.training import MINUTES, PHASES, Place, Slot, pick, place

DAY = date(2026, 12, 23)
LATER = date(2026, 12, 30)
FREE = [Interval(900, 1020)]  # 15:00-17:00


def block(seq: int, start: int, end: int, **kw) -> Slot:
    base = {"type": BlockType.WORK, "state": BlockState.PENDING, "subject": "Fisica", "label": "Fisica",
            "deadline": LATER}
    return Slot(seq, start, end, **(base | kw))


def test_phases_are_3_8_4() -> None:
    assert PHASES == (3, 8, 4) and MINUTES == 15


def test_al10_uses_15_of_25_minutes_and_keeps_10() -> None:
    assert place(DAY, "Fisica", [block(1, 900, 925)], FREE, brk=5) == Place(900, 915, 1, "Fisica", 10)


@pytest.mark.parametrize("change", [
    {"subject": "Matematica"}, {"subject": None}, {"deadline": DAY}, {"state": BlockState.IN_PROGRESS},
    {"state": BlockState.DONE}, {"type": BlockType.PINNED}])
def test_other_blocks_are_never_touched(change: dict) -> None:
    b = [block(1, 900, 1020, **change)]
    assert place(DAY, "Fisica", b, FREE, brk=5) is None


def test_a_block_too_short_is_left_to_the_homework() -> None:
    assert place(DAY, "Fisica", [block(1, 900, 915)], [Interval(900, 915)], brk=5) is None
    assert place(DAY, "Fisica", [block(1, 900, 920)], [], brk=5).left == 5


def test_free_time_keeps_breaks_fixed_commitments_margin_and_the_end_of_the_day() -> None:
    b = [block(1, 900, 950, subject="Storia"), block(2, 990, 1005, type=BlockType.PINNED),
         block(3, 1010, 1020, type=BlockType.MARGIN)]
    assert place(DAY, "Fisica", b, FREE, brk=5) == Place(955, 970)
    assert place(DAY, "Fisica", b, FREE, brk=5, now=960) == Place(960, 975)
    assert place(DAY, "Fisica", b, FREE, brk=5, now=980) is None  # dopo, solo oltre la fine: niente
    assert place(DAY, "Fisica", b, FREE, brk=30) is None


def test_pick_prefers_the_exercise_never_seen_then_the_oldest() -> None:
    at = lambda n: datetime(2026, 12, n, tzinfo=UTC)  # noqa: E731
    assert pick(["a", "b", "c"], {"a": at(1)}, exclude="b") == "c"
    assert pick(["a", "b", "c"], {"a": at(3), "b": at(2), "c": at(1)}, exclude="c") == "b"


def test_every_goal_has_a_worked_example_without_results_and_the_catalog_refuses_a_leak() -> None:
    c = learning.catalog()
    goals = [s for s in c.skills if s.exerciseId]
    assert all(s.example for s in goals)
    bad = c.model_copy(deep=True)
    s = next(s for s in bad.skills if s.example)
    s.example.worked[-1] = "a = " + next(e.answer for e in content.pack().exercises if e.id == s.variants[0])
    with pytest.raises(ValueError, match="risultato"):
        learning.validate(bad)
