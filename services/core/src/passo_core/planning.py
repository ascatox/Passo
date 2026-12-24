"""Piani del giorno (B11, B12, RF04, RF05): proposta, ripianificazione, conferma esplicita, stato effettivo.

Il planner (`domain.planner`) è puro; qui si leggono disponibilità, preferenze e impegni della famiglia, si salvano
le proposte e si applica una proposta solo con «Accetta». Nulla cambia nel piano attivo senza conferma.
"""

from __future__ import annotations

import math
from datetime import date, time, timedelta
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import (
    BlockProgress,
    BlockState,
    BlockType,
    OrderReason,
    PinnedInput,
    PlanBlock,
    PlanCandidate,
    PlanCarry,
    PlanChange,
    PlanDay,
    PlanIssue,
    PlanItemInput,
    PlanOrder,
    PlanPreview,
    PlanRequest,
    PlanView,
    TimeInterval,
)
from passo_contracts.errors import ErrorCode

from . import agenda, availability, profiles
from .availability import Interval, to_min, to_time
from .domain import planner
from .errors import ApiError

MARGIN_MIN = 10  # margine visibile a fine giornata (Baseline T03) [P]
FUTURE_DAYS = 14  # giorni in cui cercare spazio per il lavoro residuo
GRID = availability.GRID_MIN

PLAN_COLUMNS = ("id, profile_id, day, kind, status, version, based_on_id, based_on_version, order_mode, inputs_json, "
                "inputs_hash, result_json, created_at, decided_at")


# --- conversioni ----------------------------------------------------------------------


def _t(m: int | None) -> time | None:
    return None if m is None else to_time(m)


def _ivs(ivs: Any) -> list[TimeInterval]:
    return [TimeInterval(start=to_time(i[0]), end=to_time(i[1])) for i in ivs]


def _block_view(row: dict) -> PlanBlock:
    return PlanBlock(seq=row["seq"], start=row["start_time"], end=row["end_time"],
                     minutes=to_min(row["end_time"]) - to_min(row["start_time"]), type=row["type"],
                     commitment_id=row["commitment_id"], label=row["label"], reason=row["reason"],
                     deadline=row["deadline"], state=row["state"], actual_start=row["actual_start"],
                     actual_end=row["actual_end"])


def _domain_block(row: dict) -> planner.Block:
    return planner.Block(to_min(row["start_time"]), to_min(row["end_time"]), BlockType(row["type"]),
                         str(row["commitment_id"]) if row["commitment_id"] else None, row["label"],
                         OrderReason(row["reason"]) if row["reason"] else None, BlockState(row["state"]),
                         to_min(row["actual_start"]) if row["actual_start"] else None,
                         to_min(row["actual_end"]) if row["actual_end"] else None)


def _result_json(r: planner.Result) -> dict:
    def ivs(x: tuple[Interval, ...]) -> list[list[int]]:
        return [[i.start, i.end] for i in x]

    return {
        "issues": [{"code": i.code.value, "commitmentId": i.item_id, "label": i.label, "minutes": i.minutes,
                    "start": i.start, "end": i.end} for i in r.issues],
        "carry": [{"commitmentId": c.item_id, "label": c.label, "minutes": c.minutes,
                   "deadline": c.deadline.isoformat() if c.deadline else None,
                   "suggestedDay": c.suggested_day.isoformat() if c.suggested_day else None} for c in r.carry],
        "changes": [{"type": c.type.value, "commitmentId": c.item_id, "label": c.label, "before": ivs(c.before),
                     "after": ivs(c.after), "minutes": c.minutes} for c in r.changes],
        "marginMinutes": r.margin_minutes,
        "marginConsumed": r.margin_consumed,
    }


def _view(cur: psycopg.Cursor, row: dict) -> PlanView:
    cur.execute("SELECT * FROM app.plan_block WHERE plan_id = %s ORDER BY seq", (row["id"],))
    blocks = [_block_view(b) for b in cur.fetchall()]
    inputs, result = row["inputs_json"], row["result_json"]
    return PlanView(
        id=row["id"], profile_id=row["profile_id"], day=row["day"], kind=row["kind"], status=row["status"],
        version=row["version"], based_on_id=row["based_on_id"], order=row["order_mode"],
        items=[PlanItemInput.model_validate(i) for i in inputs["items"]],
        pinned=[PinnedInput(label=p["label"], start=to_time(p["start"]), end=to_time(p["end"]))
                for p in inputs["pinned"]],
        blocks=blocks,
        issues=[PlanIssue(code=i["code"], commitment_id=i["commitmentId"], label=i["label"], minutes=i["minutes"],
                          start=_t(i["start"]), end=_t(i["end"])) for i in result["issues"]],
        carry=[PlanCarry.model_validate(c) for c in result["carry"]],
        changes=[PlanChange(type=c["type"], commitment_id=c["commitmentId"], label=c["label"],
                            before=_ivs(c["before"]), after=_ivs(c["after"]), minutes=c["minutes"])
                 for c in result["changes"]],
        margin_minutes=result["marginMinutes"], margin_consumed=result["marginConsumed"],
        inputs_hash=row["inputs_hash"], created_at=row["created_at"], decided_at=row["decided_at"],
    )


# --- letture --------------------------------------------------------------------------


def _row(cur: psycopg.Cursor, plan_id: UUID, *, lock: bool = False) -> dict:
    cur.execute(f"SELECT {PLAN_COLUMNS} FROM app.plan WHERE id = %s{' FOR UPDATE' if lock else ''}",  # noqa: S608
                (plan_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per piani di un'altra famiglia (RLS)
    return row


def _current(cur: psycopg.Cursor, profile_id: UUID, day: date, status: str) -> dict | None:
    cur.execute(f"SELECT {PLAN_COLUMNS} FROM app.plan WHERE profile_id = %s AND day = %s AND status = %s",  # noqa: S608
                (profile_id, day, status))
    return cur.fetchone()


def view(cur: psycopg.Cursor, plan_id: UUID) -> PlanView:
    return _view(cur, _row(cur, plan_id))


def _slots(cur: psycopg.Cursor, profile_id: UUID):
    return profiles.get_availability(cur, profile_id).slots


def _future(slots, day: date) -> tuple[tuple[date, int], ...]:
    out = []
    for k in range(1, FUTURE_DAYS + 1):
        d = day + timedelta(days=k)
        out.append((d, sum(i.end - i.start for i in availability.effective(slots, d))))
    return tuple(out)


def first_free_day(cur: psycopg.Cursor, profile_id: UUID, day: date, minutes: int) -> date | None:
    """Primo giorno dopo `day` con almeno `minutes` di disponibilità: un suggerimento, i compiti vengono prima."""
    return next((d for d, free in _future(_slots(cur, profile_id), day) if free >= minutes), None)


def _commitments(cur: psycopg.Cursor, profile_id: UUID, day: date) -> list[dict]:
    """Impegni attivi del profilo ancora da fare: con data dal giorno in poi, oppure senza scadenza (NONE).
    Una data ancora da comunicare (UNKNOWN) resta in agenda ma non entra nel piano finché non si conosce."""
    cur.execute("""
        SELECT c.*, w.deadline AS prep FROM app.commitment c
          LEFT JOIN app.work_item w ON w.commitment_id = c.id
         WHERE c.status = 'ACTIVE' AND (c.profile_id = %s OR c.profile_id IS NULL)
           AND (c.due_kind = 'NONE' OR (c.due_kind = 'KNOWN' AND c.due_date >= %s))
         ORDER BY c.due_date NULLS LAST, c.created_at, c.id""", (profile_id, day))
    return _spaced(cur, cur.fetchall(), day)


def _spaced(cur: psycopg.Cursor, rows: list[dict], day: date) -> list[dict]:
    """CR-004 O8: un ripasso orale a distanza si pianifica solo nel suo giorno, e quel giorno non è in ritardo."""
    cur.execute("SELECT to_regclass('app.oral_agenda') IS NOT NULL AS ready")
    if not cur.fetchone()["ready"]:
        return rows
    cur.execute("SELECT commitment_id FROM app.oral_agenda")
    reviews = {r["commitment_id"] for r in cur.fetchall()}
    return [r | {"same_day": True} if r["id"] in reviews else r for r in rows
            if r["id"] not in reviews or r["due_date"] in (None, day)]


def _deadline(row: dict) -> date | None:
    """Preparazione della verifica, oppure il giorno prima della consegna; nessuna data, nessuna scadenza."""
    if row["kind"] == "EXAM":
        return row["prep"]
    if row.get("same_day"):
        return row["due_date"]
    return row["due_date"] - timedelta(days=1) if row["due_kind"] == "KNOWN" else None


def _grid(minutes: float) -> int:
    return max(GRID, math.ceil(minutes / GRID) * GRID)


def _minutes(row: dict, block: int, day: date | None = None, earlier: int = 0) -> int:
    """Minuti proposti per il giorno. Compiti: la stima dello studente, altrimenti un blocco.

    Verifiche (CR-002 I3.5, IMP17): la preparazione si distribuisce sui giorni che restano fino al giorno prima.
    Con una stima, quel che resta (tolti i minuti già pianificati nei giorni passati) diviso per i giorni rimasti;
    senza stima, un blocco al giorno e due l'ultimo giorno, il ripasso finale. Mai tutto il giorno della verifica."""
    if row["kind"] == "EXAM" and day is not None and row.get("prep") is not None:
        days_left = (row["prep"] - day).days + 1
        if row.get("estimate_min"):
            remaining = max(GRID, row["estimate_min"] - earlier)
            return _grid(remaining / max(1, days_left))
        return block * (2 if days_left == 1 else 1)
    if row.get("estimate_min"):
        return max(GRID, round(row["estimate_min"] / GRID) * GRID)
    return block * (2 if row["kind"] == "EXAM" else 1)


def _earlier_minutes(cur: psycopg.Cursor, profile_id: UUID, day: date) -> dict[UUID, int]:
    """Minuti di lavoro già messi nei piani accettati dei giorni precedenti, per impegno (blocchi saltati esclusi)."""
    cur.execute("""
        SELECT b.commitment_id, sum(extract(epoch FROM b.end_time - b.start_time) / 60)::int AS minutes
          FROM app.plan p JOIN app.plan_block b ON b.plan_id = p.id
         WHERE p.profile_id = %s AND p.status = 'ACTIVE' AND p.day < %s AND b.type = 'WORK' AND b.state <> 'SKIPPED'
         GROUP BY b.commitment_id""", (profile_id, day))
    return {r["commitment_id"]: r["minutes"] for r in cur.fetchall()}


def _prep_days_left(row: dict, day: date) -> int | None:
    if row["kind"] != "EXAM" or row.get("prep") is None:
        return None
    return max(0, (row["prep"] - day).days + 1)


def day_view(cur: psycopg.Cursor, profile_id: UUID, day: date) -> PlanDay:
    prof = profiles.get(cur, profile_id)
    slots = _slots(cur, profile_id)
    active = _current(cur, profile_id, day, "ACTIVE")
    proposal = _current(cur, profile_id, day, "PROPOSED")
    earlier = _earlier_minutes(cur, profile_id, day)
    candidates = [PlanCandidate(commitment_id=r["id"], kind=r["kind"], subject=r["subject"], title=r["title"],
                                due=agenda.commitment_of(r).due, deadline=_deadline(r),
                                suggested_minutes=_minutes(r, prof.block_minutes, day, earlier.get(r["id"], 0)),
                                preparation_days_left=_prep_days_left(r, day),
                                version=r["version"])
                  for r in _commitments(cur, profile_id, day)]
    eff = availability.effective(slots, day)
    return PlanDay(profile_id=profile_id, day=day,
                   availability=_ivs([(i.start, i.end) for i in eff]),
                   unavailable=_ivs([(i.start, i.end) for i in availability.unavailable(slots, day)]),
                   block_minutes=prof.block_minutes, break_minutes=prof.break_minutes,
                   active=_view(cur, active) if active else None, proposal=_view(cur, proposal) if proposal else None,
                   candidates=candidates)


# --- scritture ------------------------------------------------------------------------


def _lock_profile(cur: psycopg.Cursor, profile_id: UUID):
    """Serializza le operazioni sui piani di un profilo: una sola proposta e un solo piano attivo per giorno."""
    return profiles.get(cur, profile_id, lock=True)


def _on_grid(t: time) -> bool:
    return not (t.second or t.microsecond or t.minute % GRID)


def _validate_request(req: PlanRequest) -> None:
    fields: list[str] = []
    seen: set[UUID] = set()
    for i, it in enumerate(req.items):
        if it.commitment_id in seen:
            fields.append(f"items.{i}.commitmentId")
        seen.add(it.commitment_id)
    for i, p in enumerate(req.pinned):
        if not p.label.strip():
            fields.append(f"pinned.{i}.label")
        if not (_on_grid(p.start) and _on_grid(p.end)) or p.start >= p.end:
            fields.append(f"pinned.{i}.end")
    if fields:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Piano non valido", fields=fields)
    ordered = sorted(enumerate(req.pinned), key=lambda x: x[1].start)
    for (_, a), (j, b) in zip(ordered, ordered[1:], strict=False):
        if b.start < a.end:
            raise ApiError(422, ErrorCode.PINNED_OVERLAP, "Blocchi fissati sovrapposti", fields=[f"pinned.{j}.start"])


def _supersede_proposal(cur: psycopg.Cursor, profile_id: UUID, day: date) -> None:
    cur.execute("UPDATE app.plan SET status = 'SUPERSEDED', decided_at = now() "
                "WHERE profile_id = %s AND day = %s AND status = 'PROPOSED'", (profile_id, day))


def _insert(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, day: date, kind: str, order: str,
            inputs: dict, result: planner.Result, based_on: dict | None) -> PlanView:
    cur.execute(
        "INSERT INTO app.plan (household_id, profile_id, day, kind, order_mode, based_on_id, based_on_version, "
        "inputs_json, inputs_hash, result_json) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (household_id, profile_id, day, kind, order, based_on["id"] if based_on else None,
         based_on["version"] if based_on else None, Jsonb(inputs), result.inputs_hash, Jsonb(_result_json(result))))
    plan_id = cur.fetchone()["id"]
    deadlines = {it["id"]: it["deadline"] for it in inputs["meta"]}
    for seq, b in enumerate(result.blocks, start=1):
        cur.execute(
            "INSERT INTO app.plan_block (plan_id, household_id, seq, start_time, end_time, type, commitment_id, "
            "label, reason, deadline, state, actual_start, actual_end) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (plan_id, household_id, seq, to_time(b.start), to_time(b.end), b.type.value, b.item_id, b.label,
             b.reason.value if b.reason else None, deadlines.get(b.item_id) if b.item_id else None, b.state.value,
             _t(b.actual_start), _t(b.actual_end)))
    return view(cur, plan_id)


def _meta(items: list[planner.Item]) -> list[dict]:
    return [{"id": i.id, "label": i.label, "minutes": i.minutes, "splittable": i.splittable,
             "deadline": i.deadline.isoformat() if i.deadline else None} for i in items]


def _items_from_meta(meta: list[dict]) -> tuple[planner.Item, ...]:
    return tuple(planner.Item(m["id"], m["label"], m["minutes"],
                              date.fromisoformat(m["deadline"]) if m["deadline"] else None, m["splittable"])
                 for m in meta)


def _compute(cur: psycopg.Cursor, prof, profile_id: UUID, day: date, req: PlanRequest):
    """Il planner deterministico sugli impegni e sulla disponibilità del giorno, senza scritture."""
    _validate_request(req)
    rows = {r["id"]: r for r in _commitments(cur, profile_id, day)}
    items: list[planner.Item] = []
    for it in req.items:
        row = rows.get(it.commitment_id)
        if row is None:  # impegno inesistente, di un'altra famiglia, non attivo o già passato
            raise ApiError(404, ErrorCode.NOT_FOUND, "Impegno non pianificabile")
        items.append(planner.Item(str(row["id"]), row["subject"], it.minutes, _deadline(row), it.splittable))
    slots = _slots(cur, profile_id)
    windows = tuple(availability.effective(slots, day))
    if not windows:
        raise ApiError(422, ErrorCode.NO_AVAILABILITY, "Nessuna disponibilità in questo giorno")
    pinned = tuple(planner.Pinned(p.label.strip(), to_min(p.start), to_min(p.end)) for p in req.pinned)
    inp = planner.DayInput(day, windows, tuple(availability.unavailable(slots, day)), pinned, tuple(items),
                           planner.Prefs(prof.block_minutes, prof.break_minutes, MARGIN_MIN),
                           req.order is PlanOrder.AS_GIVEN, _future(slots, day))
    inputs = {
        "items": [i.model_dump(mode="json", by_alias=True) for i in req.items],
        "pinned": [{"label": p.label, "start": p.start, "end": p.end} for p in pinned],
        "windows": [[w.start, w.end] for w in windows], "meta": _meta(items),
        "prefs": {"block": prof.block_minutes, "brk": prof.break_minutes, "margin": MARGIN_MIN},
    }
    return planner.plan_day(inp), inputs


def preview(cur: psycopg.Cursor, profile_id: UUID, day: date, req: PlanRequest) -> PlanPreview:
    """Piano UX I3: anteprima del piano del giorno, senza proposta salvata (nessuna scrittura)."""
    prof = profiles.get(cur, profile_id)
    result, inputs = _compute(cur, prof, profile_id, day, req)
    deadlines = {it["id"]: it["deadline"] for it in inputs["meta"]}
    blocks = [PlanBlock(seq=seq, start=to_time(b.start), end=to_time(b.end), minutes=b.end - b.start, type=b.type,
                        commitment_id=b.item_id, label=b.label, reason=b.reason,
                        deadline=date.fromisoformat(deadlines[b.item_id]) if b.item_id and deadlines.get(b.item_id)
                        else None, state=b.state, actual_start=None, actual_end=None)
              for seq, b in enumerate(result.blocks, start=1)]
    rj = _result_json(result)
    return PlanPreview(
        profile_id=profile_id, day=day, items=req.items, pinned=req.pinned, order=req.order, blocks=blocks,
        issues=[PlanIssue(code=i["code"], commitment_id=i["commitmentId"], label=i["label"], minutes=i["minutes"],
                          start=_t(i["start"]), end=_t(i["end"])) for i in rj["issues"]],
        carry=[PlanCarry.model_validate(c) for c in rj["carry"]],
        margin_minutes=result.margin_minutes, inputs_hash=result.inputs_hash)


def propose(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, day: date, req: PlanRequest) -> PlanView:
    prof = _lock_profile(cur, profile_id)
    result, inputs = _compute(cur, prof, profile_id, day, req)
    active = _current(cur, profile_id, day, "ACTIVE")
    if active is not None:
        cur.execute("SELECT * FROM app.plan_block WHERE plan_id = %s ORDER BY seq", (active["id"],))
        before = [_domain_block(b) for b in cur.fetchall()]
        result = planner.Result(result.blocks, result.issues, result.carry, result.margin_minutes,
                                result.inputs_hash, 0, planner.compare(before, result.blocks))
    _supersede_proposal(cur, profile_id, day)
    return _insert(cur, household_id, profile_id, day, "DAY", req.order.value, inputs, result, active)


def replan(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, day: date, now: time, *,
           recover_skipped: bool = False) -> PlanView:
    _lock_profile(cur, profile_id)
    active = _current(cur, profile_id, day, "ACTIVE")
    if active is None:
        raise ApiError(409, ErrorCode.NO_ACTIVE_PLAN, "Nessun piano accettato per questo giorno")
    cur.execute("SELECT * FROM app.plan_block WHERE plan_id = %s ORDER BY seq", (active["id"],))
    blocks = tuple(_domain_block(b) for b in cur.fetchall())
    inputs = active["inputs_json"]
    prefs = planner.Prefs(**inputs["prefs"])
    windows = tuple(Interval(a, b) for a, b in inputs["windows"])
    rin = planner.ReplanInput(day, windows, blocks, _items_from_meta(inputs["meta"]), to_min(now), prefs,
                              _future(_slots(cur, profile_id), day), recover_skipped)
    result = planner.replan(rin)
    _supersede_proposal(cur, profile_id, day)
    new_inputs = {**inputs, "now": to_min(now), "basedOnVersion": active["version"]}
    return _insert(cur, household_id, profile_id, day, "REPLAN", active["order_mode"], new_inputs, result, active)


def accept(cur: psycopg.Cursor, plan_id: UUID) -> PlanView:
    row = _row(cur, plan_id)
    _lock_profile(cur, row["profile_id"])
    row = _row(cur, plan_id, lock=True)
    if row["status"] != "PROPOSED":
        raise ApiError(409, ErrorCode.PLAN_ALREADY_DECIDED, "Proposta già decisa o sostituita")
    active = _current(cur, row["profile_id"], row["day"], "ACTIVE")
    current = (active["id"], active["version"]) if active else (None, None)
    if current != (row["based_on_id"], row["based_on_version"]):
        raise ApiError(409, ErrorCode.PLAN_STALE, "Il piano è cambiato dopo la proposta: chiedine una nuova")
    if active is not None:
        cur.execute("UPDATE app.plan SET status = 'SUPERSEDED' WHERE id = %s", (active["id"],))
    cur.execute("UPDATE app.plan SET status = 'ACTIVE', decided_at = now() WHERE id = %s", (plan_id,))
    return view(cur, plan_id)


def reject(cur: psycopg.Cursor, plan_id: UUID) -> PlanView:
    row = _row(cur, plan_id, lock=True)
    if row["status"] != "PROPOSED":
        raise ApiError(409, ErrorCode.PLAN_ALREADY_DECIDED, "Proposta già decisa o sostituita")
    cur.execute("UPDATE app.plan SET status = 'REJECTED', decided_at = now() WHERE id = %s", (plan_id,))
    return view(cur, plan_id)


def progress(cur: psycopg.Cursor, plan_id: UUID, seq: int, body: BlockProgress, if_match: int) -> PlanView:
    """Stato effettivo di un blocco del piano attivo (Ho finito, In corso, Salta, Da fare)."""
    row = _row(cur, plan_id, lock=True)
    cur.execute("SELECT * FROM app.plan_block WHERE plan_id = %s AND seq = %s", (plan_id, seq))
    block = cur.fetchone()
    if block is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["status"] != "ACTIVE":
        raise ApiError(409, ErrorCode.PLAN_NOT_ACTIVE, "Si aggiorna solo il piano accettato")
    if row["version"] != if_match:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "Il piano è stato modificato altrove",
                       current_version=row["version"])
    if block["type"] not in ("WORK", "BREAK"):
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Blocco non aggiornabile", fields=["seq"])
    state = body.state
    start = end = None
    if state in (BlockState.DONE, BlockState.IN_PROGRESS):
        start = body.actual_start or block["actual_start"] or block["start_time"]
        if state is BlockState.DONE:
            end = body.actual_end
            if end is None or end <= start:
                raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Ora di fine mancante o prima dell'inizio",
                               fields=["actualEnd"])
    cur.execute("UPDATE app.plan_block SET state = %s, actual_start = %s, actual_end = %s "
                "WHERE plan_id = %s AND seq = %s", (state.value, start, end, plan_id, seq))
    if state in (BlockState.DONE, BlockState.IN_PROGRESS) and block["type"] == "WORK":
        # Le pause prima di un blocco iniziato contano come fatte.
        cur.execute("UPDATE app.plan_block SET state = 'DONE' WHERE plan_id = %s AND seq < %s AND type = 'BREAK' "
                    "AND state = 'PENDING'", (plan_id, seq))
    cur.execute("UPDATE app.plan SET version = version + 1 WHERE id = %s", (plan_id,))
    return view(cur, plan_id)
