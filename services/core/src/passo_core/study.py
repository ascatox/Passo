"""Sessioni di studio (B13, B14), eventi anche dalla coda offline e riepilogo selettivo (B17).

La fonte di verità sono gli eventi: a ogni lotto si rifà la macchina a stati (`domain.study`) e si
riscrivono le colonne di ripresa e le note. Un evento già ricevuto (stesso eventId) è un duplicato.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import (
    AiHelpRef,
    BlockProgress,
    BlockState,
    Exercise,
    HelpKind,
    NoteKind,
    OpenedHelp,
    PauseReason,
    SessionEventIn,
    SessionEventsResult,
    SessionEventType,
    SessionNote,
    SessionStart,
    SessionState,
    SessionView,
    SummaryAudience,
    SummaryItem,
    SummaryItemKind,
    SummaryRequest,
    SummaryView,
)
from passo_contracts.errors import ErrorCode

from . import book, content, planning, profiles
from .domain import study
from .errors import ApiError

MAX_EVENTS = 5000  # per sessione: circa 40 ore di segnali ogni 30 s
FUTURE_SKEW = timedelta(minutes=5)  # orologio del dispositivo avanti: si riporta all'ora del server

HELP_LABEL = {
    HelpKind.REPHRASE: "Riformula", HelpKind.HINT: "Indizio", HelpKind.FORMULA: "Formula",
    HelpKind.EXAMPLE: "Esempio diverso", HelpKind.HUMAN: "Chiedi a una persona",
    HelpKind.AI_HINT: "Indizio dal tuo materiale",
}
BOTH = [SummaryAudience.FAMILY, SummaryAudience.TUTOR]

COLUMNS = ("id, profile_id, exercise_id, plan_id, block_seq, block_label, state, current_step, steps_done, "
           "opened_helps, visible_help, active_seconds, started_at, last_event_at, completed_at, event_count, "
           "revision, commitment_id, book")


def _now() -> datetime:
    return datetime.now(UTC)


# --- letture --------------------------------------------------------------------------


def _row(cur: psycopg.Cursor, session_id: UUID, *, lock: bool = False) -> dict:
    cur.execute(f"SELECT {COLUMNS} FROM app.study_session WHERE id = %s{' FOR UPDATE' if lock else ''}",  # noqa: S608
                (session_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per sessioni di un'altra famiglia (RLS)
    return row


def _exercise(exercise_id: str, book_json: dict | None) -> Exercise:
    """L'esercizio della sessione: dal catalogo, oppure il percorso sul libro salvato all'avvio (I4)."""
    return Exercise.model_validate(book_json) if book_json else content.exercise(exercise_id)


def _steps(row: dict) -> tuple[str, ...]:
    return tuple(s.id for s in _exercise(row["exercise_id"], row["book"]).steps)


def _help(h: list | None) -> OpenedHelp | None:
    return OpenedHelp(step_id=h[0], kind=h[1]) if h else None


def _view(cur: psycopg.Cursor, row: dict) -> SessionView:
    cur.execute("SELECT id, kind, body, updated_at, source_ids FROM app.note WHERE session_id = %s "
                "ORDER BY updated_at, id", (row["id"],))
    notes = [SessionNote.model_validate(n) for n in cur.fetchall()]
    cur.execute("SELECT ss.source_id FROM app.session_source ss JOIN ingest.source s ON s.id = ss.source_id "
                "WHERE ss.session_id = %s AND s.status = 'READY' ORDER BY ss.added_at, ss.source_id", (row["id"],))
    source_ids = [r["source_id"] for r in cur.fetchall()]
    cur.execute("SELECT request_id, step_id, outcome FROM app.help_event WHERE session_id = %s "
                "ORDER BY created_at, request_id", (row["id"],))
    ai_helps = [AiHelpRef(request_id=r["request_id"], step_id=r["step_id"], status=r["outcome"])
                for r in cur.fetchall()]
    return SessionView(
        id=row["id"], profile_id=row["profile_id"], exercise_id=row["exercise_id"], plan_id=row["plan_id"],
        block_seq=row["block_seq"], block_label=row["block_label"], state=row["state"],
        current_step_id=row["current_step"], steps_done=list(row["steps_done"]),
        opened_helps=[_help(h) for h in row["opened_helps"]], visible_help=_help(row["visible_help"]),
        notes=notes, active_minutes=round(row["active_seconds"] / 60), started_at=row["started_at"],
        last_event_at=row["last_event_at"], completed_at=row["completed_at"], events=row["event_count"],
        source_ids=source_ids, ai_helps=ai_helps, revision=row["revision"],
        book=Exercise.model_validate(row["book"]) if row["book"] else None)


def view(cur: psycopg.Cursor, session_id: UUID) -> SessionView:
    return _view(cur, _row(cur, session_id))


def list_for_profile(cur: psycopg.Cursor, profile_id: UUID, open_only: bool) -> list[SessionView]:
    profiles.get(cur, profile_id)
    only_open = " AND state <> 'COMPLETED'" if open_only else ""
    cur.execute(f"SELECT {COLUMNS} FROM app.study_session WHERE profile_id = %s{only_open} "  # noqa: S608
                "ORDER BY started_at DESC LIMIT 20", (profile_id,))
    return [_view(cur, r) for r in cur.fetchall()]


# --- avvio ----------------------------------------------------------------------------


def start(cur: psycopg.Cursor, household_id: UUID, body: SessionStart) -> SessionView:
    profiles.get(cur, body.profile_id, lock=True)  # serializza gli avvii dello stesso profilo
    if body.exercise_id is None and body.plan_id is None:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Il percorso sul libro parte da un blocco del piano",
                       fields=["exerciseId"])
    steps = content.steps_of(body.exercise_id) if body.exercise_id else ()
    cur.execute("SELECT id, book, plan_id, block_seq, event_count FROM app.study_session "
                "WHERE profile_id = %s AND state <> 'COMPLETED'", (body.profile_id,))
    open_ = cur.fetchone()
    if open_ is not None:
        # Unica eccezione: il percorso sul libro appena aperto e mai usato lascia il posto a un esercizio guidato
        # scelto esplicitamente per lo stesso blocco (I4: «lascia facoltativa la scelta di un altro materiale»).
        switch = (body.exercise_id is not None and open_["book"] is not None and open_["event_count"] == 0
                  and (open_["plan_id"], open_["block_seq"]) == (body.plan_id, body.block_seq))
        if not switch:
            raise ApiError(409, ErrorCode.SESSION_OPEN, "C'è già una sessione aperta: riprendila o concludila")
        cur.execute("DELETE FROM app.study_session WHERE id = %s", (open_["id"],))
    label = None
    commitment_id = book_json = None
    if body.plan_id is not None:
        if body.block_seq is None:
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Manca il blocco del piano", fields=["blockSeq"])
        plan = planning.view(cur, body.plan_id)
        block = next((b for b in plan.blocks if b.seq == body.block_seq), None)
        if plan.profile_id != body.profile_id or block is None or block.type.value != "WORK":
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Blocco del piano non valido", fields=["blockSeq"])
        if plan.status.value != "ACTIVE":
            raise ApiError(409, ErrorCode.PLAN_NOT_ACTIVE, "Si studia solo dal piano accettato")
        label = block.label
        if body.exercise_id is None:
            if block.commitment_id is None:
                raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Blocco senza attività", fields=["blockSeq"])
            cur.execute("SELECT * FROM app.commitment WHERE id = %s", (block.commitment_id,))
            c = cur.fetchone()
            if c is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Attività non trovata")
            ex = book.build(c)
            commitment_id, book_json = c["id"], ex.model_dump(mode="json", by_alias=True)
            steps = tuple(s.id for s in ex.steps)
        if block.state is BlockState.PENDING:  # Inizia: il blocco passa a «in corso» (stato effettivo, B11)
            planning.progress(cur, plan.id, block.seq,
                              BlockProgress(state=BlockState.IN_PROGRESS, actual_start=body.local_time),
                              plan.version)
    elif body.block_seq is not None:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Blocco senza piano", fields=["planId"])
    cur.execute(
        "INSERT INTO app.study_session (household_id, profile_id, exercise_id, plan_id, block_seq, block_label, "
        "current_step, commitment_id, book) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (household_id, body.profile_id, body.exercise_id or book.exercise_id(commitment_id), body.plan_id,
         body.block_seq, label, steps[0], commitment_id, Jsonb(book_json) if book_json else None))
    return view(cur, cur.fetchone()["id"])


# --- eventi ---------------------------------------------------------------------------


def _payload(e: SessionEventIn) -> dict:
    return {k: v for k, v in {"stepId": e.step_id, "kind": e.kind, "reason": e.reason,
                              "noteId": str(e.note_id) if e.note_id else None, "noteKind": e.note_kind,
                              "body": e.body,
                              "sourceIds": [str(x) for x in e.source_ids] if e.source_ids else None}.items()
            if v is not None}


def _domain_event(r: dict) -> study.Event:
    p = r["payload"]
    return study.Event(
        event_id=str(r["event_id"]), seq=r["seq"], type=SessionEventType(r["type"]), at=r["at"],
        step_id=p.get("stepId"), kind=HelpKind(p["kind"]) if p.get("kind") else None,
        reason=PauseReason(p["reason"]) if p.get("reason") else None, note_id=p.get("noteId"),
        note_kind=NoteKind(p["noteKind"]) if p.get("noteKind") else None, body=p.get("body"),
        source_ids=tuple(p.get("sourceIds") or ()))


def _validate(events: list[SessionEventIn]) -> None:
    fields: list[str] = []
    T = SessionEventType
    for i, e in enumerate(events):
        if e.type in (T.STEP_DONE, T.HELP_OPENED, T.HELP_CLOSED) and not e.step_id:
            fields.append(f"events.{i}.stepId")
        if e.type in (T.HELP_OPENED, T.HELP_CLOSED) and e.kind is None:
            fields.append(f"events.{i}.kind")
        if e.type is T.PAUSE and e.reason is None:
            fields.append(f"events.{i}.reason")
        if e.type in (T.NOTE_SAVED, T.NOTE_DELETED) and e.note_id is None:
            fields.append(f"events.{i}.noteId")
        if e.type is T.NOTE_SAVED and e.note_kind is None:
            fields.append(f"events.{i}.noteKind")
    if fields:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Eventi non validi", fields=fields)


def _dead_sources(cur: psycopg.Cursor, events: list[SessionEventIn]) -> set[UUID]:
    """Fonti citate da note derivate che non sono (più) disponibili: eliminate, rifiutate o di altre famiglie."""
    cited = sorted({x for e in events for x in (e.source_ids or ())})
    if not cited:
        return set()
    cur.execute("SELECT id FROM ingest.source WHERE id = ANY(%s) AND status = 'READY' FOR SHARE", (cited,))
    return set(cited) - {r["id"] for r in cur.fetchall()}


def add_events(cur: psycopg.Cursor, household_id: UUID, session_id: UUID,
               events: list[SessionEventIn]) -> SessionEventsResult:
    _validate(events)
    row = _row(cur, session_id, lock=True)
    if row["event_count"] + len(events) > MAX_EVENTS:
        raise ApiError(422, ErrorCode.SESSION_EVENTS_LIMIT, "Troppi eventi per una sessione")
    limit = _now() + FUTURE_SKEW
    dead = _dead_sources(cur, events)
    accepted = rejected = 0
    for e in events:
        if dead.intersection(e.source_ids or ()):
            # B19: una nota derivata da una fonte eliminata, rimasta nella coda offline, non la fa rinascere.
            rejected += 1
            continue
        cur.execute(
            "INSERT INTO app.session_event (event_id, household_id, session_id, seq, type, at, payload) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (event_id) DO NOTHING RETURNING 1",
            (e.event_id, household_id, session_id, e.seq, e.type.value, min(e.at, limit),
             Jsonb(_payload(e))))
        accepted += cur.fetchone() is not None
    ignored = recompute(cur, household_id, session_id)
    return SessionEventsResult(accepted=accepted, duplicates=len(events) - accepted - rejected, ignored=ignored,
                               rejected=rejected, session=view(cur, session_id))


def recompute(cur: psycopg.Cursor, household_id: UUID, session_id: UUID, *, bump: bool = False) -> int:
    """Rifà lo stato dagli eventi e riscrive colonne di ripresa e note. bump: il server ha tolto dati derivati
    (fonte eliminata), quindi la revisione cresce e il client scarta la copia in cache."""
    row = _row(cur, session_id, lock=True)
    cur.execute("SELECT event_id, seq, type, at, payload FROM app.session_event WHERE session_id = %s",
                (session_id,))
    stored = cur.fetchall()
    s = study.replay(_steps(row), row["started_at"], [_domain_event(r) for r in stored])
    cur.execute(
        "UPDATE app.study_session SET state = %s, current_step = %s, steps_done = %s, opened_helps = %s, "
        "visible_help = %s, active_seconds = %s, last_event_at = %s, completed_at = %s, event_count = %s, "
        "revision = revision + %s WHERE id = %s",
        (s.state.value, s.current_step, list(s.steps_done), Jsonb([[a, b.value] for a, b in s.opened_helps]),
         Jsonb([s.visible_help[0], s.visible_help[1].value]) if s.visible_help else None, s.active_seconds,
         s.last_event_at, s.completed_at, len(stored), int(bump), session_id))
    cur.execute("DELETE FROM app.note WHERE session_id = %s", (session_id,))
    for n in s.notes:
        cur.execute("INSERT INTO app.note (id, household_id, session_id, kind, body, updated_at, source_ids) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (n.id, household_id, session_id, n.kind.value, n.body[:1000], n.updated_at,
                     [UUID(x) for x in n.source_ids]))
    return s.ignored


# --- riepilogo selettivo (B17) --------------------------------------------------------


def _title(ex: Exercise, step_id: str) -> str:
    return next((s.title for s in ex.steps if s.id == step_id), step_id)


def _titles(ex: Exercise, ids: list[str]) -> str:
    return ", ".join(f"«{_title(ex, i)}»" for i in ids)


def _count(n: int) -> str:
    return "1 passaggio" if n == 1 else f"{n} passaggi"


def _plan_left(cur: psycopg.Cursor, s: SessionView) -> list[str]:
    if s.plan_id is None:
        return []
    cur.execute("SELECT p.status, b.label FROM app.plan_block b JOIN app.plan p ON p.id = b.plan_id "
                "WHERE b.plan_id = %s AND b.type = 'WORK' AND b.state IN ('PENDING', 'IN_PROGRESS') "
                "AND b.seq <> %s ORDER BY b.seq", (s.plan_id, s.block_seq))
    return [r["label"] for r in cur.fetchall() if r["status"] == "ACTIVE"]


def summary_items(cur: psycopg.Cursor, session_id: UUID) -> list[SummaryItem]:
    """Voci tra cui lo studente sceglie. Le note private non sono mai selezionate all'inizio (T08 a);
    le domande per il tutor lo sono solo per il tutor."""
    s = view(cur, session_id)
    ex = s.book or content.exercise(s.exercise_id)
    all_steps = [st.id for st in ex.steps]
    left = [i for i in all_steps if i not in s.steps_done]
    items = [
        SummaryItem(id="done", kind=SummaryItemKind.DONE, label="Fatto",
                    text=(f"{_count(len(s.steps_done))} su {len(all_steps)}: {_titles(ex, s.steps_done)}."
                          if s.steps_done else "Nessun passaggio segnato come fatto."), default_for=BOTH),
    ]
    rest = f"Passaggi da fare: {_titles(ex, left)}." if left else "Nessun passaggio da fare."
    plan_left = _plan_left(cur, s)
    if plan_left:
        rest += f" Nel piano di oggi restano: {', '.join(plan_left)}."
    items.append(SummaryItem(id="remaining", kind=SummaryItemKind.REMAINING, label="Da fare", text=rest,
                             default_for=BOTH))
    if s.opened_helps:
        used = "; ".join(f"{HELP_LABEL[h.kind]} su «{_title(ex, h.step_id)}»"
                         for h in s.opened_helps)
        items.append(SummaryItem(id="helps", kind=SummaryItemKind.HELPS, label="Aiuti usati", text=used + ".",
                                 default_for=[SummaryAudience.TUTOR]))
    items.append(SummaryItem(id="time", kind=SummaryItemKind.TIME, label="Tempo di studio",
                             text=f"Circa {s.active_minutes} minuti, senza il tempo in pausa o a schermo chiuso.",
                             default_for=[]))
    for n in s.notes:
        if n.kind is NoteKind.QUESTION:
            items.append(SummaryItem(id=f"note:{n.id}", kind=SummaryItemKind.QUESTION, label="Domanda",
                                     text=n.body, default_for=[SummaryAudience.TUTOR]))
        else:
            items.append(SummaryItem(id=f"note:{n.id}", kind=SummaryItemKind.PRIVATE_NOTE, label="Nota privata",
                                     text=n.body, default_for=[]))
    return items


def _summary_view(row: dict) -> SummaryView:
    snap = row["snapshot_json"]
    return SummaryView(id=row["id"], session_id=row["session_id"], audience=row["audience"], title=snap["title"],
                       items=[SummaryItem.model_validate(i) for i in snap["items"]], created_at=row["created_at"])


def create_summary(cur: psycopg.Cursor, household_id: UUID, session_id: UUID, req: SummaryRequest) -> SummaryView:
    """Istantanea delle sole voci scelte dallo studente. Nessun invio: si mostra sul dispositivo."""
    s = view(cur, session_id)
    items = {i.id: i for i in summary_items(cur, session_id)}
    unknown = [k for k in req.include if k not in items]
    if unknown:
        raise ApiError(422, ErrorCode.SUMMARY_UNKNOWN_ITEM, "Voce del riepilogo sconosciuta", fields=["include"])
    chosen = [items[k] for k in items if k in set(req.include)]
    ex = s.book or content.exercise(s.exercise_id)
    state = {SessionState.COMPLETED: "concluso"}.get(s.state, "da finire")
    snapshot = {"title": f"{ex.subject} · {ex.title} ({state})",
                "items": [i.model_dump(mode="json", by_alias=True) for i in chosen]}
    cur.execute("INSERT INTO app.summary (household_id, session_id, audience, selected_ids, snapshot_json) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id, session_id, audience, snapshot_json, created_at",
                (household_id, session_id, req.audience.value, [i.id for i in chosen], Jsonb(snapshot)))
    return _summary_view(cur.fetchone())


def get_summary(cur: psycopg.Cursor, summary_id: UUID) -> SummaryView:
    cur.execute("SELECT id, session_id, audience, snapshot_json, created_at FROM app.summary WHERE id = %s",
                (summary_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return _summary_view(row)
