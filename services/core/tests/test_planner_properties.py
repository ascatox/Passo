"""B11 · proprietà del planner su giorni casuali (Hypothesis).

Invarianti: stessi input ⇒ stesso output e stesso hash; nessuna sovrapposizione; i fissati non si spostano;
nessun minuto di lavoro perso (collocato + residuo = richiesto); pause rispettate tra due attività;
nessuna pausa pendente sparita in silenzio.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from passo_contracts.api import BlockState, BlockType, PlanChangeType, PlanIssueCode
from passo_core.availability import Interval, _subtract
from passo_core.domain.planner import Block, DayInput, Item, Pinned, Prefs, ReplanInput, plan_day, replan

DAY = date(2026, 12, 17)
W, B, P, U, M = BlockType.WORK, BlockType.BREAK, BlockType.PINNED, BlockType.UNAVAILABLE, BlockType.MARGIN
grid = st.integers(min_value=0, max_value=72).map(lambda k: 14 * 60 + 5 * k)  # 14:00–20:00 a passi di 5


@st.composite
def day_inputs(draw) -> DayInput:
    a, b = sorted(draw(st.lists(grid, min_size=2, max_size=2, unique=True)))
    cuts = []
    for _ in range(draw(st.integers(0, 2))):
        x, y = sorted(draw(st.lists(grid, min_size=2, max_size=2, unique=True)))
        cuts.append(Interval(x, y))
    windows = _subtract([Interval(a, b)], sorted(cuts, key=lambda i: i.start))
    pinned: list[Pinned] = []
    for k in range(draw(st.integers(0, 2))):
        x, y = sorted(draw(st.lists(grid, min_size=2, max_size=2, unique=True)))
        if all(y <= p.start or x >= p.end for p in pinned):
            pinned.append(Pinned(f"Fissato {k}", x, y))
    items = tuple(
        Item(f"i{k}", f"Attività {k}", 5 * draw(st.integers(1, 18)),
             draw(st.one_of(st.none(), st.integers(-1, 3).map(lambda d: DAY + timedelta(days=d)))),
             draw(st.booleans()))
        for k in range(draw(st.integers(1, 5))))
    prefs = Prefs(5 * draw(st.integers(2, 12)), draw(st.integers(3, 20)), 5 * draw(st.integers(0, 4)))
    future = tuple((DAY + timedelta(days=d), 5 * draw(st.integers(0, 24))) for d in range(1, 4))
    return DayInput(DAY, tuple(windows), tuple(cuts), tuple(pinned), items, prefs, draw(st.booleans()), future)


def _overlap(a: Block, b: Block) -> bool:
    return a.start < b.end and b.start < a.end


def check_layout(blocks, windows, pinned_iv, brk: int, new_only=lambda b: True) -> None:
    planned = [b for b in blocks if b.type in (W, B, M) and new_only(b)]
    for b in planned:
        assert b.start < b.end
        assert any(w.start <= b.start and b.end <= w.end for w in windows), b
        assert not any(b.start < p.end and p.start < b.end for p in pinned_iv), b
    solid = [b for b in blocks if b.type is not U]
    for i, x in enumerate(solid):
        for y in solid[i + 1:]:
            if new_only(x) or new_only(y):
                assert not _overlap(x, y), (x, y)
    # Pausa: tra un lavoro nuovo e ogni altra attività resta almeno una pausa.
    acts = [b for b in blocks if b.type in (W, P)]
    for w in (b for b in blocks if b.type is W and new_only(b)):
        for a in acts:
            if a is w:
                continue
            if a.end <= w.start:
                assert w.start - a.end >= brk, (a, w)
            elif a.start >= w.end:
                assert a.start - w.end >= brk, (w, a)


@settings(max_examples=300, deadline=None)
@given(day_inputs())
def test_plan_day_invariants(inp: DayInput) -> None:
    r = plan_day(inp)
    assert r == plan_day(inp) and r.inputs_hash == plan_day(inp).inputs_hash
    pinned_iv = [Interval(p.start, p.end) for p in inp.pinned]
    check_layout(r.blocks, inp.windows, pinned_iv, inp.prefs.brk)
    assert [(b.start, b.end, b.label) for b in r.blocks if b.type is P] == sorted(
        (p.start, p.end, p.label) for p in inp.pinned)
    for it in inp.items:
        placed = sum(b.minutes for b in r.blocks if b.type is W and b.item_id == it.id)
        residual = sum(c.minutes for c in r.carry if c.item_id == it.id)
        assert placed + residual == it.minutes, it
        if not it.splittable:
            assert placed in (0, it.minutes)
    for c in r.carry:
        if c.suggested_day is not None:
            assert c.suggested_day > DAY and (c.deadline is None or c.suggested_day <= c.deadline)


@st.composite
def replan_inputs(draw):
    inp = draw(day_inputs())
    plan = plan_day(inp)
    blocks = list(plan.blocks)
    now = draw(grid)
    # Stati effettivi: un prefisso dei blocchi di lavoro completato (con ritardo), forse uno in corso.
    t = None
    work_idx = [i for i, b in enumerate(blocks) if b.type is W]
    n_done = draw(st.integers(0, len(work_idx)))
    for k, i in enumerate(work_idx[:n_done]):
        b = blocks[i]
        start = b.start if t is None else max(b.start, t)
        end = start + b.minutes + 5 * draw(st.integers(0, 6))
        blocks[i] = replace(b, state=BlockState.DONE, actual_start=start, actual_end=end)
        t = end
        del k
    if n_done < len(work_idx) and draw(st.booleans()):
        i = work_idx[n_done]
        start = blocks[i].start if t is None else max(blocks[i].start, t)
        blocks[i] = replace(blocks[i], state=BlockState.IN_PROGRESS, actual_start=start)
        now = max(now, start)
    if t is not None:
        now = max(now, t)
    return inp, ReplanInput(DAY, inp.windows, tuple(blocks), inp.items, now, inp.prefs, inp.future)


@settings(max_examples=300, deadline=None)
@given(replan_inputs())
def test_replan_invariants(pair) -> None:
    inp, rin = pair
    r = replan(rin)
    assert r == replan(rin)
    kept = {(b.start, b.end, b.type, b.item_id) for b in r.blocks if b.state is not BlockState.PENDING}
    is_new = lambda b: b.state is BlockState.PENDING and b.type in (W, B, M)  # noqa: E731
    pinned_iv = [Interval(b.start, b.end) for b in rin.blocks if b.type is P]
    check_layout(r.blocks, inp.windows, pinned_iv, inp.prefs.brk, new_only=is_new)
    assert all(b.start >= rin.now for b in r.blocks if is_new(b))
    # Fissati invariati.
    assert [b for b in r.blocks if b.type is P] == [b for b in rin.blocks if b.type is P]
    # Nessun minuto perso.
    pending_before = sum(b.minutes for b in rin.blocks if b.type is W and b.state is BlockState.PENDING)
    placed = sum(b.minutes for b in r.blocks if b.type is W and b.state is BlockState.PENDING)
    assert placed + sum(c.minutes for c in r.carry) == pending_before
    # Nessuna pausa pendente sparita in silenzio.
    started = [i for i, b in enumerate(rin.blocks) if b.state in (BlockState.DONE, BlockState.IN_PROGRESS)]
    last = max(started, default=-1)
    pending_breaks = sum(1 for i, b in enumerate(rin.blocks) if b.type is B and b.state is BlockState.PENDING
                         and i > last)
    absorbed = sum(1 for c in r.changes if c.type is PlanChangeType.BREAK_ABSORBED)
    impossible = sum(1 for i in r.issues if i.code is PlanIssueCode.BREAK_NOT_PLACED)
    new_breaks = sum(1 for b in r.blocks if b.type is B and b.state is BlockState.PENDING)
    assert new_breaks + absorbed + impossible >= pending_breaks
    del kept
