"""Planner di un giorno (B11, RF04, RF05): funzioni pure e deterministiche, senza database, orologio né AI.

- `plan_day` costruisce una proposta dagli intervalli disponibili, dalle scadenze, dalle pause e dai fissati.
- `replan` ricolloca il lavoro non eseguito selezionandolo per **stato effettivo**, non per orario
  (architettura v0.2 §3.13): completati, in corso e fissati restano; la fine della giornata resta.

Regola delle pause: tra due attività (lavoro o fissato) serve una pausa se lo spazio tra loro è inferiore alla
pausa preferita. Un intervallo indisponibile abbastanza lungo vale come pausa. Una pausa già in piano non sparisce
in silenzio: è ricollocata, assorbita da un'indisponibilità (e detto nel «cosa cambia») o segnalata come conflitto.
Il lavoro che non sta nel giorno è lavoro residuo (carry), con una proposta di giorno solo se entro la scadenza.
Tutti i minuti sono minuti dalla mezzanotte, ora locale.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date

from passo_contracts.api import BlockState, BlockType, OrderReason, PlanChangeType, PlanIssueCode

from ..availability import Interval, _merge, _subtract

MIN_PIECE = 5  # un pezzo di lavoro divisibile non è più corto di 5 minuti (griglia del piano)
_TYPE_ORDER = {BlockType.WORK: 0, BlockType.BREAK: 0, BlockType.UNAVAILABLE: 1, BlockType.PINNED: 1,
               BlockType.MARGIN: 2}


def hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


@dataclass(frozen=True)
class Prefs:
    block: int  # durata preferita di un blocco di lavoro divisibile
    brk: int  # durata della pausa
    margin: int = 10  # margine visibile a fine giornata


@dataclass(frozen=True)
class Item:
    id: str
    label: str
    minutes: int
    deadline: date | None  # entro quando va fatto (incluso)
    splittable: bool = True


@dataclass(frozen=True)
class Pinned:
    label: str
    start: int
    end: int


@dataclass(frozen=True)
class Block:
    start: int
    end: int
    type: BlockType
    item_id: str | None = None
    label: str | None = None
    reason: OrderReason | None = None
    state: BlockState = BlockState.PENDING
    actual_start: int | None = None
    actual_end: int | None = None

    @property
    def minutes(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class Issue:
    code: PlanIssueCode
    item_id: str | None = None
    label: str | None = None
    minutes: int | None = None
    start: int | None = None
    end: int | None = None


@dataclass(frozen=True)
class Carry:
    item_id: str
    label: str
    minutes: int
    deadline: date | None
    suggested_day: date | None


@dataclass(frozen=True)
class Change:
    type: PlanChangeType
    item_id: str | None = None
    label: str | None = None
    before: tuple[Interval, ...] = ()
    after: tuple[Interval, ...] = ()
    minutes: int | None = None


@dataclass(frozen=True)
class DayInput:
    day: date
    windows: tuple[Interval, ...]  # disponibilità effettiva, già senza indisponibilità
    unavailable: tuple[Interval, ...]  # indisponibilità del giorno, mostrate e usate per i conflitti dei fissati
    pinned: tuple[Pinned, ...]
    items: tuple[Item, ...]
    prefs: Prefs
    order_as_given: bool = False
    future: tuple[tuple[date, int], ...] = ()  # minuti liberi dei giorni successivi, per proporre il residuo


@dataclass(frozen=True)
class ReplanInput:
    day: date
    windows: tuple[Interval, ...]
    blocks: tuple[Block, ...]  # piano attivo con gli stati effettivi
    items: tuple[Item, ...]
    now: int
    prefs: Prefs
    future: tuple[tuple[date, int], ...] = ()
    recover_skipped: bool = False  # Piano UX I5: il lavoro saltato torna da collocare dopo «now»


@dataclass(frozen=True)
class Result:
    blocks: tuple[Block, ...]
    issues: tuple[Issue, ...]
    carry: tuple[Carry, ...]
    margin_minutes: int
    inputs_hash: str
    margin_consumed: int = 0
    changes: tuple[Change, ...] = ()


def inputs_hash(inp: DayInput | ReplanInput) -> str:
    data = json.dumps(asdict(inp), sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(f"{type(inp).__name__}:{data}".encode()).hexdigest()


# --- motore di collocazione ------------------------------------------------------------


@dataclass
class _Timeline:
    free: list[Interval]
    activities: list[Interval]  # lavoro, fissati, completati e in corso: base della regola delle pause
    brk: int
    out: list[Block] = field(default_factory=list)

    def rest_needed(self, at: int) -> bool:
        return any(a.end <= at and at - a.end < self.brk for a in self.activities)

    def next_activity(self, t: int) -> int | None:
        return min((a.start for a in self.activities if a.start >= t), default=None)

    def _consume(self, idx: int, upto: int) -> None:
        iv = self.free[idx]
        if upto >= iv.end:
            del self.free[idx]
        else:
            self.free[idx] = Interval(upto, iv.end)

    def place_work(self, item: Item, want: int, splittable: bool, reason: OrderReason | None) -> int:
        """Colloca un pezzo di lavoro nel primo spazio adatto. Restituisce i minuti collocati (0 se nessuno)."""
        for idx, iv in enumerate(self.free):
            s, e = iv.start, iv.end
            need_break = self.rest_needed(s)
            ws = s + self.brk if need_break else s
            nxt = self.next_activity(e)
            lim = nxt - self.brk if nxt is not None and nxt - e < self.brk else e
            room = lim - ws
            if splittable:
                if room < min(want, MIN_PIECE):
                    continue
                length = min(want, room)
            else:
                if room < want:
                    continue
                length = want
            if need_break:
                self.out.append(Block(s, ws, BlockType.BREAK))
            end = ws + length
            self.out.append(Block(ws, end, BlockType.WORK, item.id, item.label, reason))
            self.activities.append(Interval(ws, end))
            if nxt is not None and end == lim < e:  # attaccato a un fissato: pausa prima di esso
                self.out.append(Block(end, min(e, nxt), BlockType.BREAK))
                end = min(e, nxt)
            self._consume(idx, end)
            return length
        return 0

    def place_pending_break(self, minutes: int) -> str:
        """Pausa già in piano: «placed», «absorbed» (non serve più) oppure «impossible»."""
        for idx, iv in enumerate(self.free):
            if iv.end - iv.start < minutes:
                continue
            if not self.rest_needed(iv.start):
                return "absorbed"
            self.out.append(Block(iv.start, iv.start + minutes, BlockType.BREAK))
            self._consume(idx, iv.start + minutes)
            return "placed"
        return "impossible"


def _check_pinned(pinned: Sequence[Pinned]) -> None:
    ordered = sorted(pinned, key=lambda p: (p.start, p.end))
    for p in ordered:
        if p.start >= p.end:
            raise ValueError("pinned: inizio dopo la fine")
    for a, b in zip(ordered, ordered[1:], strict=False):
        if b.start < a.end:
            raise ValueError("pinned: fissati sovrapposti")


def _overlaps(a: Interval, b: Interval) -> bool:
    return a.start < b.end and b.start < a.end


def _carry_out(pending: Iterable[tuple[Item, int]], day: date, future: Sequence[tuple[date, int]],
               issues: list[Issue]) -> tuple[Carry, ...]:
    capacity = {d: m for d, m in future if d > day}
    out: list[Carry] = []
    for item, minutes in pending:
        suggested = next((d for d in sorted(capacity) if capacity[d] >= minutes
                          and (item.deadline is None or d <= item.deadline)), None)
        if suggested is not None:
            capacity[suggested] -= minutes
        elif item.deadline is not None:
            issues.append(Issue(PlanIssueCode.DEADLINE_CONFLICT, item.id, item.label, minutes))
        out.append(Carry(item.id, item.label, minutes, item.deadline, suggested))
    return tuple(out)


def _sorted(blocks: Iterable[Block]) -> tuple[Block, ...]:
    return tuple(sorted(blocks, key=lambda b: (b.start, _TYPE_ORDER[b.type], b.end)))


def _display_unavailable(unavailable: Sequence[Interval], windows: Sequence[Interval]) -> list[Block]:
    if not windows:
        return []
    lo, hi = windows[0].start, windows[-1].end
    return [Block(max(u.start, lo), min(u.end, hi), BlockType.UNAVAILABLE) for u in _merge(unavailable)
            if u.start < hi and u.end > lo]


# --- plan_day --------------------------------------------------------------------------


def plan_day(inp: DayInput) -> Result:
    _check_pinned(inp.pinned)
    windows = _merge(inp.windows)
    pinned_iv = [Interval(p.start, p.end) for p in inp.pinned]
    issues: list[Issue] = [Issue(PlanIssueCode.PINNED_CONFLICT, None, p.label, p.end - p.start, p.start, p.end)
                           for p in inp.pinned if any(_overlaps(Interval(p.start, p.end), u) for u in inp.unavailable)]
    free = list(_subtract(windows, pinned_iv))  # copia: il motore consuma la lista
    margin_iv: Interval | None = None
    if free and inp.prefs.margin > 0:
        last = free.pop()
        margin_iv = Interval(max(last.start, last.end - inp.prefs.margin), last.end)
        if margin_iv.start > last.start:
            free.append(Interval(last.start, margin_iv.start))
    tl = _Timeline(free=free, activities=list(pinned_iv), brk=inp.prefs.brk)

    if inp.order_as_given:
        ordered = [(it, OrderReason.USER_ORDER) for it in inp.items]
    else:
        keyed = sorted(enumerate(inp.items), key=lambda p: (p[1].deadline is None, p[1].deadline or date.max, p[0]))
        ordered = [(it, OrderReason.NO_DEADLINE if it.deadline is None else OrderReason.EARLIEST_DEADLINE)
                   for _, it in keyed]

    leftover: list[tuple[Item, int]] = []
    for item, reason in ordered:
        if item.deadline is not None and item.deadline < inp.day:
            issues.append(Issue(PlanIssueCode.DEADLINE_CONFLICT, item.id, item.label, item.minutes))
        remaining = item.minutes
        while remaining > 0:
            want = min(remaining, inp.prefs.block) if item.splittable else remaining
            got = tl.place_work(item, want, item.splittable, reason)
            if got == 0:
                break
            remaining -= got
        if remaining > 0:
            leftover.append((item, remaining))

    blocks = [*tl.out, *(Block(p.start, p.end, BlockType.PINNED, None, p.label) for p in inp.pinned),
              *_display_unavailable(inp.unavailable, windows)]
    margin = 0
    if margin_iv is not None:
        margin = margin_iv.end - margin_iv.start
        blocks.append(Block(margin_iv.start, margin_iv.end, BlockType.MARGIN))
    # Il residuo del giorno: le scadenze già passate sono segnalate sopra, una sola volta per attività.
    expired = {i.item_id for i in issues if i.code is PlanIssueCode.DEADLINE_CONFLICT}
    carry_issues: list[Issue] = []
    carry = _carry_out(leftover, inp.day, inp.future, carry_issues)
    issues += [i for i in carry_issues if i.item_id not in expired]
    return Result(_sorted(blocks), tuple(issues), carry, margin, inputs_hash(inp))


# --- replan ----------------------------------------------------------------------------


def _effective_states(blocks: Sequence[Block]) -> list[Block]:
    """Una pausa ancora pendente prima di un blocco già completato o in corso conta come fatta."""
    last_started = max((i for i, b in enumerate(blocks)
                        if b.state in (BlockState.DONE, BlockState.IN_PROGRESS)), default=-1)
    return [replace(b, state=BlockState.DONE) if b.type is BlockType.BREAK and b.state is BlockState.PENDING
            and i < last_started else b for i, b in enumerate(blocks)]


def replan(inp: ReplanInput) -> Result:
    items = {it.id: it for it in inp.items}
    brk = inp.prefs.brk
    blocks = _effective_states(inp.blocks)
    windows = _merge(inp.windows)
    day_end = windows[-1].end if windows else inp.now

    kept: list[Block] = []
    activities: list[Interval] = []
    cursor = inp.now
    for b in blocks:
        if b.state is BlockState.DONE:
            s = b.actual_start if b.actual_start is not None else b.start
            e = b.actual_end if b.actual_end is not None else b.end
            kept.append(replace(b, start=s, end=e))
            if b.type is BlockType.WORK:
                activities.append(Interval(s, e))
            cursor = max(cursor, e)
        elif b.state is BlockState.IN_PROGRESS:
            s = b.actual_start if b.actual_start is not None else b.start
            e = max(inp.now, s + b.minutes)  # resta com'è: durata prevista, oppure finisce ora se già oltre
            kept.append(replace(b, start=s, end=e, actual_end=None))
            activities.append(Interval(s, e))
            cursor = max(cursor, e)
    pinned = [b for b in blocks if b.type is BlockType.PINNED]
    unavailable = [b for b in blocks if b.type is BlockType.UNAVAILABLE]
    pinned_iv = [Interval(b.start, b.end) for b in pinned]

    issues: list[Issue] = []
    for b in kept:
        if b.type is BlockType.WORK and any(_overlaps(Interval(b.start, b.end), p) for p in pinned_iv):
            issues.append(Issue(PlanIssueCode.ACTUAL_OVERLAPS_PINNED, b.item_id, b.label, None, b.start, b.end))

    free = _subtract([Interval(max(w.start, cursor), w.end) for w in windows if w.end > cursor], pinned_iv)
    tl = _Timeline(free=free, activities=activities + pinned_iv, brk=brk)

    changes: list[Change] = []
    leftover: dict[str, int] = {}
    def to_place(b: Block) -> bool:
        if b.type is BlockType.WORK and b.state is BlockState.SKIPPED:
            return inp.recover_skipped
        return b.state is BlockState.PENDING and b.type in (BlockType.WORK, BlockType.BREAK)

    pending = [b for b in blocks if to_place(b)]
    for b in pending:
        if b.type is BlockType.BREAK:
            outcome = tl.place_pending_break(b.minutes)
            if outcome == "absorbed":
                changes.append(Change(PlanChangeType.BREAK_ABSORBED, before=(Interval(b.start, b.end),),
                                      minutes=b.minutes))
            elif outcome == "impossible":
                issues.append(Issue(PlanIssueCode.BREAK_NOT_PLACED, None, None, b.minutes, b.start, b.end))
            continue
        item = items.get(b.item_id or "") or Item(b.item_id or "", b.label or "", b.minutes, None, False)
        remaining = b.minutes
        while remaining > 0:
            got = tl.place_work(item, remaining, item.splittable, b.reason)
            if got == 0:
                break
            remaining -= got
            if not item.splittable:
                break
        if remaining > 0:
            leftover[item.id] = leftover.get(item.id, 0) + remaining

    margin_before = sum(b.minutes for b in blocks if b.type is BlockType.MARGIN)
    margin_left = 0
    out = list(tl.out)
    if tl.free and tl.free[-1].end == day_end and margin_before:
        margin_left = min(margin_before, tl.free[-1].end - tl.free[-1].start)
        out.append(Block(day_end - margin_left, day_end, BlockType.MARGIN))
    consumed = max(0, margin_before - margin_left)

    carry = _carry_out([(items.get(i) or Item(i, i, m, None), m) for i, m in leftover.items()], inp.day,
                       inp.future, issues)
    after = _sorted([*kept, *out, *pinned, *unavailable])
    changes = _diff(blocks, after) + changes
    if consumed:
        changes.append(Change(PlanChangeType.MARGIN_CONSUMED, minutes=consumed))
    return Result(after, tuple(issues), carry, margin_left, inputs_hash(inp), consumed, tuple(changes))


def _diff(before: Sequence[Block], after: Sequence[Block]) -> list[Change]:
    """Cosa cambia per il lavoro non ancora fatto e per le pause pendenti."""
    def pending_work(blocks: Sequence[Block]) -> dict[str, list[Block]]:
        out: dict[str, list[Block]] = {}
        for b in blocks:
            if b.type is BlockType.WORK and b.state is BlockState.PENDING and b.item_id is not None:
                out.setdefault(b.item_id, []).append(b)
        return out

    old, new = pending_work(before), pending_work(after)
    changes: list[Change] = []
    for item_id in [*old, *(k for k in new if k not in old)]:
        a, b = old.get(item_id, []), new.get(item_id, [])
        label = (a or b)[0].label
        ivs_a = tuple(Interval(x.start, x.end) for x in a)
        ivs_b = tuple(Interval(x.start, x.end) for x in b)
        if ivs_a == ivs_b:
            continue
        mins_a, mins_b = sum(x.minutes for x in a), sum(x.minutes for x in b)
        if not a:
            kind, minutes = PlanChangeType.ADDED, mins_b
        elif not b:
            kind, minutes = PlanChangeType.REMOVED, mins_a
        elif mins_b < mins_a:
            kind, minutes = PlanChangeType.SHORTENED, mins_a - mins_b
        else:
            kind, minutes = PlanChangeType.MOVED, mins_b
        changes.append(Change(kind, item_id, label, ivs_a, ivs_b, minutes))
    def pending_breaks(blocks: Sequence[Block]) -> tuple[Interval, ...]:
        return tuple(Interval(x.start, x.end) for x in blocks
                     if x.type is BlockType.BREAK and x.state is BlockState.PENDING)

    br_a, br_b = pending_breaks(before), pending_breaks(after)
    if br_a != br_b:
        changes.append(Change(PlanChangeType.BREAKS, before=br_a, after=br_b))
    return changes


def compare(before: Sequence[Block], after: Sequence[Block]) -> tuple[Change, ...]:
    """Cosa cambia tra il piano attivo e una nuova proposta del giorno (stessa logica del replan)."""
    changes = _diff(before, after)
    m_a = sum(b.minutes for b in before if b.type is BlockType.MARGIN)
    m_b = sum(b.minutes for b in after if b.type is BlockType.MARGIN)
    if m_b < m_a:
        changes.append(Change(PlanChangeType.MARGIN_CONSUMED, minutes=m_a - m_b))
    return tuple(changes)
