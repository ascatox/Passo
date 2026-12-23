"""Macchina a stati della sessione di studio (B13, B14, RF07, RF08, RN02). Funzione pura, senza database.

Lo stato si ricava sempre rifacendo tutti gli eventi, ordinati per ora del dispositivo e contatore del client:
duplicati e ordine d'arrivo (coda offline) non cambiano il risultato.

Regole:
- La sessione nasce ACTIVE (Inizia). PAUSE porta a PAUSED, RESUME riporta ad ACTIVE.
- Un passaggio è fatto solo se è quello corrente e la sessione è attiva. L'ultimo conclude la sessione.
- FINISH conclude la sessione in qualunque momento (completamento autodichiarato).
- Gli aiuti si aprono in qualunque ordine, solo sul passaggio corrente. L'aiuto aperto resta visibile
  dopo pausa e ripresa (T04) finché non si chiude o non si passa al passaggio successivo.
- Tempo attivo (RN02): conta solo tra Inizia/Riprendi e Pausa. Se tra due segnali passano più di GAP_S
  secondi, il buco non conta. Una pausa RECOVERED (riapertura dopo una chiusura senza pausa) chiude il
  segmento all'ultimo segnale ricevuto, non all'ora di riapertura.
- Le note si possono scrivere anche a sessione conclusa: vale l'ultima scrittura. Una nota salvata da un indizio
  con fonte porta con sé le fonti citate, anche se poi viene riscritta.
- I tentativi (CR-003 I8) seguono la stessa regola: per attemptId vale l'ultima versione. Un aiuto aperto non dice come
  si è arrivati al risultato: conta solo ciò che lo studente dichiara, e una dichiarazione contraddittoria vale
  «sconosciuta».
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from passo_contracts.api import AttemptIn, Autonomy, HelpKind, NoteKind, PauseReason, SessionEventType, SessionState

GAP_S = 90  # il client manda un segnale ogni 30 s mentre la sessione è attiva e visibile

T = SessionEventType


@dataclass(frozen=True)
class Event:
    event_id: str
    seq: int
    type: SessionEventType
    at: datetime
    step_id: str | None = None
    kind: HelpKind | None = None
    reason: PauseReason | None = None
    note_id: str | None = None
    note_kind: NoteKind | None = None
    body: str | None = None
    source_ids: tuple[str, ...] = ()
    attempt: AttemptIn | None = None
    content_version: str = ""


@dataclass(frozen=True)
class Note:
    id: str
    kind: NoteKind
    body: str
    updated_at: datetime
    source_ids: tuple[str, ...] = ()  # nota salvata da un indizio con fonte: sparisce con la fonte (B19)


@dataclass(frozen=True)
class Attempt:
    data: AttemptIn  # ultima versione
    at: datetime  # del primo invio: una rettifica non sposta la prova a un altro giorno
    content_version: str
    revisions: int
    autonomy: Autonomy = Autonomy.UNKNOWN
    to_clarify: bool = False
    used_helps: tuple[tuple[str, HelpKind], ...] = ()


@dataclass(frozen=True)
class State:
    state: SessionState
    current_step: str | None
    steps_done: tuple[str, ...]
    opened_helps: tuple[tuple[str, HelpKind], ...]
    visible_help: tuple[str, HelpKind] | None
    notes: tuple[Note, ...]
    attempts: tuple[Attempt, ...]
    active_seconds: int
    last_event_at: datetime
    completed_at: datetime | None
    ignored: int


def _declared(a: Attempt, opened: Sequence[tuple[str, HelpKind]]) -> Attempt:
    used = tuple(h for h in opened if any((u.step_id, u.kind) == h for u in a.data.used_helps))
    autonomy = a.data.autonomy or Autonomy.UNKNOWN
    unclear = autonomy in (Autonomy.ALONE, Autonomy.ALLOWED_TOOLS) and bool(used or a.data.helped_by_person)
    return replace(a, used_helps=used, autonomy=Autonomy.UNKNOWN if unclear else autonomy, to_clarify=unclear)


def replay(steps: Sequence[str], started_at: datetime, events: Iterable[Event], gap_s: int = GAP_S) -> State:
    unique: dict[str, Event] = {}
    for e in events:
        unique.setdefault(e.event_id, e)
    ordered = sorted(unique.values(), key=lambda e: (max(e.at, started_at), e.seq, e.event_id))

    state = SessionState.ACTIVE
    done: list[str] = []
    opened: list[tuple[str, HelpKind]] = []
    visible: tuple[str, HelpKind] | None = None
    notes: dict[str, Note] = {}
    attempts: dict[UUID, Attempt] = {}
    seconds = 0.0
    segment: datetime | None = started_at  # inizio del segmento attivo aperto
    last = started_at  # ultimo segnale ricevuto
    completed: datetime | None = None
    ignored = 0

    def current() -> str | None:
        return steps[len(done)] if state is not SessionState.COMPLETED and len(done) < len(steps) else None

    def close(until: datetime) -> None:
        nonlocal seconds, segment
        if segment is not None:
            seconds += max(0.0, (until - segment).total_seconds())
        segment = None

    for e in ordered:
        t = max(e.at, started_at)
        if e.type in (T.NOTE_SAVED, T.NOTE_DELETED):
            if e.note_id is None:
                ignored += 1
            elif e.type is T.NOTE_DELETED or not (e.body or "").strip() or e.note_kind is None:
                notes.pop(e.note_id, None)
            else:
                # Una nota derivata resta derivata anche se riscritta: le fonti si sommano, non si perdono.
                prev = notes.get(e.note_id)
                sources = tuple(dict.fromkeys((prev.source_ids if prev else ()) + e.source_ids))
                notes[e.note_id] = Note(e.note_id, e.note_kind, e.body.strip(), t, sources)
            last = max(last, t)
            continue
        if e.type is T.ATTEMPT_SAVED:
            if e.attempt is None:
                ignored += 1
            elif (old := attempts.get(e.attempt.attempt_id)) is None:
                attempts[e.attempt.attempt_id] = Attempt(e.attempt, t, e.content_version, 0)
            else:
                rewritten = (e.attempt.answer or "").strip() != (old.data.answer or "").strip()
                attempts[e.attempt.attempt_id] = replace(old, data=e.attempt, revisions=old.revisions + rewritten,
                                                         content_version=e.content_version)
            last = max(last, t)
            continue
        if state is SessionState.COMPLETED:
            if e.type is not T.HEARTBEAT:
                ignored += 1
            continue

        recovered = e.type is T.PAUSE and e.reason is PauseReason.RECOVERED
        if state is SessionState.ACTIVE and not recovered and (t - last).total_seconds() > gap_s:
            close(last)  # buco senza segnali: non si conta
            segment = t

        if e.type is T.PAUSE:
            if state is SessionState.ACTIVE:
                close(last if recovered else t)
                state = SessionState.PAUSED
            else:
                ignored += 1
        elif e.type is T.RESUME:
            if state is SessionState.PAUSED:
                state = SessionState.ACTIVE
                segment = t
            else:
                ignored += 1
        elif e.type is T.HEARTBEAT:
            pass
        elif e.type is T.STEP_DONE:
            if state is SessionState.ACTIVE and e.step_id is not None and e.step_id == current():
                done.append(e.step_id)
                visible = None
                if len(done) == len(steps):
                    close(t)
                    state, completed = SessionState.COMPLETED, t
            else:
                ignored += 1
        elif e.type is T.HELP_OPENED:
            if state is SessionState.ACTIVE and e.kind is not None and e.step_id == current():
                h = (e.step_id, e.kind)
                if h not in opened:
                    opened.append(h)
                visible = h
            else:
                ignored += 1
        elif e.type is T.HELP_CLOSED:
            if visible is not None and visible == (e.step_id, e.kind):
                visible = None
            else:
                ignored += 1
        elif e.type is T.FINISH:
            close(t)
            state, completed, visible = SessionState.COMPLETED, t, None
        last = max(last, t)

    if state is SessionState.ACTIVE:
        close(last)  # il segmento aperto conta fino all'ultimo segnale, mai fino a «adesso»
    return State(state=state, current_step=current(), steps_done=tuple(done), opened_helps=tuple(opened),
                 visible_help=visible, notes=tuple(sorted(notes.values(), key=lambda n: (n.updated_at, n.id))),
                 attempts=tuple(_declared(a, opened) for a in attempts.values()),
                 active_seconds=int(seconds), last_event_at=last, completed_at=completed, ignored=ignored)
