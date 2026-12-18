"""B11 · planner deterministico: T03, T03b (valori attesi da docs/Roadmap.md e architettura v0.2 §3.13).

Scritti prima dell'implementazione. Ogni blocco è (inizio, fine, tipo, etichetta, stato) in ore locali.
"""

from __future__ import annotations

from datetime import date

import pytest

from passo_contracts.api import BlockState, BlockType, OrderReason, PlanChangeType, PlanIssueCode
from passo_core.availability import Interval
from passo_core.domain.planner import (
    Block,
    DayInput,
    Item,
    Pinned,
    Prefs,
    ReplanInput,
    hm,
    plan_day,
    replan,
)

W, B, M, P, U = BlockType.WORK, BlockType.BREAK, BlockType.MARGIN, BlockType.PINNED, BlockType.UNAVAILABLE
PEND, DONE, RUN, SKIP = BlockState.PENDING, BlockState.DONE, BlockState.IN_PROGRESS, BlockState.SKIPPED
DAY = date(2026, 12, 17)  # giovedì
PREFS = Prefs(block=25, brk=5, margin=10)

MAT = Item("mat", "Matematica", 25, None, splittable=False)
FIS = Item("fis", "Fisica", 25, None, splittable=False)
STO = Item("sto", "Storia", 20, None, splittable=True)


def iv(a: str, b: str) -> Interval:
    return Interval(hm(a), hm(b))


def fmt(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def table(blocks) -> list[tuple[str, str, str, str | None, str]]:
    return [(fmt(b.start), fmt(b.end), b.type.value, b.label, b.state.value) for b in blocks]


def block(a: str, b: str, kind: BlockType, item: Item | None = None, state: BlockState = PEND,
          actual: tuple[str, str] | None = None, label: str | None = None) -> Block:
    return Block(hm(a), hm(b), kind, item.id if item else None, item.label if item else label, state=state,
                 actual_start=hm(actual[0]) if actual else None, actual_end=hm(actual[1]) if actual else None)


# --- T03 -----------------------------------------------------------------------------

T03_INPUT = DayInput(day=DAY, windows=(iv("15:00", "16:30"),), unavailable=(), pinned=(), items=(MAT, FIS, STO),
                     prefs=PREFS)


def t03_active(storia_deadline: date | None = None) -> tuple[tuple[Block, ...], tuple[Item, ...]]:
    sto = Item("sto", "Storia", 20, storia_deadline, splittable=True)
    blocks = (
        block("15:00", "15:25", W, MAT, DONE, ("15:00", "15:25")),
        block("15:25", "15:30", B, state=DONE),
        block("15:30", "15:55", W, FIS, DONE, ("15:30", "16:15")),  # Fisica dura 20 minuti in più
        block("15:55", "16:00", B),
        block("16:00", "16:20", W, sto),
        block("16:20", "16:30", M),
    )
    return blocks, (MAT, FIS, sto)


def test_t03_plan_day_builds_the_initial_plan() -> None:
    plan = plan_day(T03_INPUT)
    assert table(plan.blocks) == [
        ("15:00", "15:25", "WORK", "Matematica", "PENDING"),
        ("15:25", "15:30", "BREAK", None, "PENDING"),
        ("15:30", "15:55", "WORK", "Fisica", "PENDING"),
        ("15:55", "16:00", "BREAK", None, "PENDING"),
        ("16:00", "16:20", "WORK", "Storia", "PENDING"),
        ("16:20", "16:30", "MARGIN", None, "PENDING"),
    ]
    assert plan.margin_minutes == 10 and plan.carry == () and plan.issues == ()
    assert [b.reason for b in plan.blocks if b.type is W] == [OrderReason.NO_DEADLINE] * 3


def test_t03_replan_after_physics_ends_at_1615() -> None:
    blocks, items = t03_active()
    r = replan(ReplanInput(day=DAY, windows=(iv("15:00", "16:30"),), blocks=blocks, items=items, now=hm("16:15"),
                           prefs=PREFS))
    assert table(r.blocks) == [
        ("15:00", "15:25", "WORK", "Matematica", "DONE"),
        ("15:25", "15:30", "BREAK", None, "DONE"),
        ("15:30", "16:15", "WORK", "Fisica", "DONE"),  # orari effettivi
        ("16:15", "16:20", "BREAK", None, "PENDING"),  # pausa pendente conservata, non eliminata
        ("16:20", "16:30", "WORK", "Storia", "PENDING"),  # 10 minuti di storia
    ]
    assert [(c.item_id, c.minutes) for c in r.carry] == [("sto", 10)]
    assert r.margin_consumed == 10 and r.margin_minutes == 0
    # Senza scadenza nota nessun conflitto; senza giorni futuri nessuna proposta di spostamento.
    assert r.carry[0].suggested_day is None and r.issues == ()
    changes = {c.type: c for c in r.changes}
    assert changes[PlanChangeType.SHORTENED].item_id == "sto" and changes[PlanChangeType.SHORTENED].minutes == 10
    assert changes[PlanChangeType.SHORTENED].before == (iv("16:00", "16:20"),)
    assert changes[PlanChangeType.SHORTENED].after == (iv("16:20", "16:30"),)
    assert changes[PlanChangeType.MARGIN_CONSUMED].minutes == 10
    assert changes[PlanChangeType.BREAKS].before == (iv("15:55", "16:00"),)
    assert changes[PlanChangeType.BREAKS].after == (iv("16:15", "16:20"),)


def test_t03_carry_is_suggested_only_within_deadline() -> None:
    """«Proporre di riprogrammare gli altri 10 solo se compatibile con la scadenza» (Baseline T03)."""
    future = ((date(2026, 12, 18), 60), (date(2026, 12, 19), 60))
    # Scadenza il giorno dopo con tempo libero: proposta di spostamento a venerdì 18.
    blocks, items = t03_active(date(2026, 12, 18))
    r = replan(ReplanInput(DAY, (iv("15:00", "16:30"),), blocks, items, hm("16:15"), PREFS, future=future))
    assert r.carry[0].suggested_day == date(2026, 12, 18) and r.issues == ()
    # Scadenza oggi: nessuna proposta, conflitto di scadenza esplicito con i minuti mancanti.
    blocks, items = t03_active(DAY)
    r = replan(ReplanInput(DAY, (iv("15:00", "16:30"),), blocks, items, hm("16:15"), PREFS, future=future))
    assert r.carry[0].suggested_day is None
    assert [(i.code, i.item_id, i.minutes) for i in r.issues] == [(PlanIssueCode.DEADLINE_CONFLICT, "sto", 10)]


def test_t03_pending_break_before_a_done_block_counts_as_taken() -> None:
    """Se lo studente segna solo i blocchi di lavoro, la pausa tra due blocchi completati non torna in piano."""
    blocks, items = t03_active()
    blocks = (blocks[0], block("15:25", "15:30", B), *blocks[2:])
    r = replan(ReplanInput(DAY, (iv("15:00", "16:30"),), blocks, items, hm("16:15"), PREFS))
    assert table(r.blocks)[1] == ("15:25", "15:30", "BREAK", None, "DONE")
    assert [b for b in r.blocks if b.type is B and b.state is PEND] == [r.blocks[3]]


# --- T03b ----------------------------------------------------------------------------

T03B_WINDOWS = (iv("15:00", "16:20"), iv("16:35", "17:00"))  # 15:00–17:00 meno indisponibile 16:20–16:35
T03B_UNAV = (iv("16:20", "16:35"),)
INGLESE = Pinned("Inglese", hm("16:35"), hm("16:50"))


def test_t03b_plan_day_keeps_pinned_and_unavailable() -> None:
    plan = plan_day(DayInput(DAY, T03B_WINDOWS, T03B_UNAV, (INGLESE,), (MAT, FIS, STO), PREFS))
    assert table(plan.blocks) == [
        ("15:00", "15:25", "WORK", "Matematica", "PENDING"),
        ("15:25", "15:30", "BREAK", None, "PENDING"),
        ("15:30", "15:55", "WORK", "Fisica", "PENDING"),
        ("15:55", "16:00", "BREAK", None, "PENDING"),
        ("16:00", "16:20", "WORK", "Storia", "PENDING"),
        ("16:20", "16:35", "UNAVAILABLE", None, "PENDING"),
        ("16:35", "16:50", "PINNED", "Inglese", "PENDING"),
        ("16:50", "17:00", "MARGIN", None, "PENDING"),
    ]
    assert plan.issues == () and plan.carry == ()


def t03b_active() -> tuple[Block, ...]:
    return (
        block("15:00", "15:25", W, MAT, DONE, ("15:00", "15:25")),
        block("15:25", "15:30", B, state=DONE),
        block("15:30", "15:55", W, FIS, DONE, ("15:30", "16:15")),
        block("15:55", "16:00", B),
        block("16:00", "16:20", W, STO),
        block("16:20", "16:35", U),
        block("16:35", "16:50", P, label="Inglese"),
        block("16:50", "17:00", M),
    )


def test_t03b_replan_with_unavailable_and_pinned_english() -> None:
    r = replan(ReplanInput(DAY, T03B_WINDOWS, t03b_active(), (MAT, FIS, STO), hm("16:15"), PREFS))
    assert table(r.blocks) == [
        ("15:00", "15:25", "WORK", "Matematica", "DONE"),
        ("15:25", "15:30", "BREAK", None, "DONE"),
        ("15:30", "16:15", "WORK", "Fisica", "DONE"),
        ("16:15", "16:20", "BREAK", None, "PENDING"),  # pausa pendente
        ("16:20", "16:35", "UNAVAILABLE", None, "PENDING"),
        ("16:35", "16:50", "PINNED", "Inglese", "PENDING"),  # fissato invariato
        ("16:50", "16:55", "BREAK", None, "PENDING"),  # pausa dopo il fissato (spazio 0 < 5')
        ("16:55", "17:00", "WORK", "Storia", "PENDING"),  # restano 5 minuti per storia
    ]
    assert [(c.item_id, c.minutes) for c in r.carry] == [("sto", 15)]  # 15 da recuperare
    assert r.margin_consumed == 10
    # Conti: lavoro 5 + carry 15 = 20 residui.
    assert sum(b.minutes for b in r.blocks if b.type is W and b.state is PEND) + 15 == 20


# --- blocchi in corso, pause impossibili, conflitti con i fissati ------------------------


def test_in_progress_block_is_kept_and_not_replanned() -> None:
    """Fisica iniziata alle 15:30 e ancora in corso alle 15:50: resta com'è, il resto parte dopo la sua fine."""
    blocks = (
        block("15:00", "15:25", W, MAT, DONE, ("15:00", "15:25")),
        block("15:25", "15:30", B, state=DONE),
        block("15:30", "15:55", W, FIS, RUN, ("15:30", "15:30")),
        block("15:55", "16:00", B),
        block("16:00", "16:20", W, STO),
        block("16:20", "16:30", M),
    )
    r = replan(ReplanInput(DAY, (iv("15:00", "16:30"),), blocks, (MAT, FIS, STO), hm("15:50"), PREFS))
    assert table(r.blocks)[2:] == [
        ("15:30", "15:55", "WORK", "Fisica", "IN_PROGRESS"),
        ("15:55", "16:00", "BREAK", None, "PENDING"),
        ("16:00", "16:20", "WORK", "Storia", "PENDING"),
        ("16:20", "16:30", "MARGIN", None, "PENDING"),
    ]
    assert r.carry == () and r.margin_consumed == 0
    assert all(c.type is not PlanChangeType.MOVED for c in r.changes)


def test_in_progress_block_overrunning_now_ends_now() -> None:
    blocks = (block("15:00", "15:25", W, MAT, RUN, ("15:00", "15:00")), block("15:25", "15:30", B),
              block("15:30", "15:50", W, STO))
    r = replan(ReplanInput(DAY, (iv("15:00", "16:00"),), blocks, (MAT, STO), hm("15:40"), PREFS))
    assert table(r.blocks) == [
        ("15:00", "15:40", "WORK", "Matematica", "IN_PROGRESS"),
        ("15:40", "15:45", "BREAK", None, "PENDING"),
        ("15:45", "16:00", "WORK", "Storia", "PENDING"),
    ]
    assert [(c.item_id, c.minutes) for c in r.carry] == [("sto", 5)]


def test_impossible_pending_break_is_reported_not_dropped() -> None:
    """Fisica finisce alle 16:30, quando la giornata finisce: la pausa non trova posto ed è un conflitto."""
    blocks = (block("15:30", "15:55", W, FIS, DONE, ("15:30", "16:30")), block("15:55", "16:00", B),
              block("16:00", "16:20", W, STO), block("16:20", "16:30", M))
    r = replan(ReplanInput(DAY, (iv("15:30", "16:30"),), blocks, (FIS, STO), hm("16:30"), PREFS))
    assert [(i.code, i.minutes) for i in r.issues] == [(PlanIssueCode.BREAK_NOT_PLACED, 5)]
    assert [(c.item_id, c.minutes) for c in r.carry] == [("sto", 20)]
    assert [c.type for c in r.changes if c.type is PlanChangeType.REMOVED] == [PlanChangeType.REMOVED]


def test_unavailable_interval_counts_as_break() -> None:
    """Un'indisponibilità di almeno una pausa vale come pausa: nessuna pausa in più dopo di essa."""
    plan = plan_day(DayInput(DAY, (iv("15:00", "15:25"), iv("15:40", "16:05")), (iv("15:25", "15:40"),), (),
                             (MAT, FIS), Prefs(25, 5, 0)))
    assert table(plan.blocks) == [
        ("15:00", "15:25", "WORK", "Matematica", "PENDING"),
        ("15:25", "15:40", "UNAVAILABLE", None, "PENDING"),
        ("15:40", "16:05", "WORK", "Fisica", "PENDING"),
    ]


def test_break_before_pinned_block() -> None:
    """Il lavoro non arriva attaccato a un fissato: serve una pausa anche prima."""
    plan = plan_day(DayInput(DAY, (iv("15:00", "16:00"),), (), (Pinned("Inglese", hm("15:30"), hm("16:00")),),
                             (STO,), Prefs(25, 5, 0)))
    assert table(plan.blocks) == [
        ("15:00", "15:20", "WORK", "Storia", "PENDING"),
        ("15:30", "16:00", "PINNED", "Inglese", "PENDING"),
    ]
    tight = plan_day(DayInput(DAY, (iv("15:00", "16:00"),), (), (Pinned("Inglese", hm("15:25"), hm("16:00")),),
                              (STO,), Prefs(25, 5, 0)))
    assert table(tight.blocks) == [
        ("15:00", "15:20", "WORK", "Storia", "PENDING"),
        ("15:20", "15:25", "BREAK", None, "PENDING"),
        ("15:25", "16:00", "PINNED", "Inglese", "PENDING"),
    ]


def test_actual_work_overlapping_pinned_is_a_conflict() -> None:
    """Fisica segnata finita alle 16:40 si sovrappone a Inglese fissato alle 16:35: conflitto, fissato intatto."""
    blocks = list(t03b_active())
    blocks[2] = block("15:30", "15:55", W, FIS, DONE, ("15:30", "16:40"))
    r = replan(ReplanInput(DAY, T03B_WINDOWS, tuple(blocks), (MAT, FIS, STO), hm("16:40"), PREFS))
    assert [(i.code, i.item_id) for i in r.issues] == [(PlanIssueCode.ACTUAL_OVERLAPS_PINNED, "fis")]
    assert ("16:35", "16:50", "PINNED", "Inglese", "PENDING") in table(r.blocks)
    assert ("16:50", "16:55", "BREAK", None, "PENDING") in table(r.blocks)


def test_pinned_on_unavailable_time_is_a_conflict() -> None:
    plan = plan_day(DayInput(DAY, T03B_WINDOWS, T03B_UNAV, (Pinned("Inglese", hm("16:15"), hm("16:30")),),
                             (MAT,), PREFS))
    assert [(i.code, i.label) for i in plan.issues] == [(PlanIssueCode.PINNED_CONFLICT, "Inglese")]


def test_overlapping_pinned_blocks_are_rejected() -> None:
    with pytest.raises(ValueError, match="pinned"):
        plan_day(DayInput(DAY, T03B_WINDOWS, (), (Pinned("A", hm("15:00"), hm("15:30")),
                                                   Pinned("B", hm("15:20"), hm("15:40"))), (MAT,), PREFS))


# --- ordine, scadenze, lavoro residuo ---------------------------------------------------


def test_order_by_deadline_then_given_order_and_user_order() -> None:
    a = Item("a", "Storia", 20, None, True)
    b = Item("b", "Fisica", 20, date(2026, 12, 18), True)
    c = Item("c", "Inglese", 20, date(2026, 12, 18), True)
    d = Item("d", "Latino", 20, date(2026, 12, 17), True)
    inp = DayInput(DAY, (iv("15:00", "18:00"),), (), (), (a, b, c, d), PREFS)
    plan = plan_day(inp)
    assert [(x.label, x.reason) for x in plan.blocks if x.type is W] == [
        ("Latino", OrderReason.EARLIEST_DEADLINE), ("Fisica", OrderReason.EARLIEST_DEADLINE),
        ("Inglese", OrderReason.EARLIEST_DEADLINE), ("Storia", OrderReason.NO_DEADLINE)]
    mine = plan_day(DayInput(DAY, inp.windows, (), (), (a, b, c, d), PREFS, order_as_given=True))
    assert [(x.label, x.reason) for x in mine.blocks if x.type is W] == [
        ("Storia", OrderReason.USER_ORDER), ("Fisica", OrderReason.USER_ORDER),
        ("Inglese", OrderReason.USER_ORDER), ("Latino", OrderReason.USER_ORDER)]


def test_splittable_work_uses_blocks_of_preferred_length() -> None:
    plan = plan_day(DayInput(DAY, (iv("15:00", "16:30"),), (), (), (Item("f", "Fisica", 60, None, True),),
                             Prefs(25, 5, 0)))
    assert table(plan.blocks) == [
        ("15:00", "15:25", "WORK", "Fisica", "PENDING"),
        ("15:25", "15:30", "BREAK", None, "PENDING"),
        ("15:30", "15:55", "WORK", "Fisica", "PENDING"),
        ("15:55", "16:00", "BREAK", None, "PENDING"),
        ("16:00", "16:10", "WORK", "Fisica", "PENDING"),
    ]


def test_shortfall_and_expired_deadline_are_explicit() -> None:
    late = Item("x", "Latino", 30, date(2026, 12, 16), splittable=False)
    big = Item("y", "Fisica", 90, date(2026, 12, 20), splittable=False)
    plan = plan_day(DayInput(DAY, (iv("15:00", "16:00"),), (), (), (late, big), PREFS,
                             future=((date(2026, 12, 18), 120),)))
    assert [(c.item_id, c.minutes, c.suggested_day) for c in plan.carry] == [("y", 90, date(2026, 12, 18))]
    assert [(i.code, i.item_id) for i in plan.issues] == [(PlanIssueCode.DEADLINE_CONFLICT, "x")]
    assert table(plan.blocks)[0] == ("15:00", "15:30", "WORK", "Latino", "PENDING")


def test_non_splittable_item_waits_for_a_long_enough_gap_and_others_fill_earlier_ones() -> None:
    long_ = Item("l", "Versione", 40, None, splittable=False)
    short = Item("s", "Inglese", 15, None, splittable=False)
    plan = plan_day(DayInput(DAY, (iv("15:00", "15:20"), iv("16:00", "17:00")), (), (), (long_, short),
                             Prefs(25, 5, 0)))
    assert table(plan.blocks) == [
        ("15:00", "15:15", "WORK", "Inglese", "PENDING"),
        ("16:00", "16:40", "WORK", "Versione", "PENDING"),
    ]


def test_inputs_hash_is_stable_and_sensitive() -> None:
    assert plan_day(T03_INPUT).inputs_hash == plan_day(T03_INPUT).inputs_hash
    other = DayInput(DAY, (iv("15:00", "16:35"),), (), (), (MAT, FIS, STO), PREFS)
    assert plan_day(other).inputs_hash != plan_day(T03_INPUT).inputs_hash
