"""B13, B14 · macchina a stati della sessione di studio (scritti prima del codice).

T04: alla fase 2 aprire un indizio, mettere in pausa e chiudere; «Riprendi» riapre la fase 2 con lo stesso aiuto.
RN02: il tempo a schermo chiuso non conta, anche se l'app viene uccisa senza pausa.
I casi in packages/contracts/fixtures/study_replay.json valgono anche per il client (apps/web/src/lib/study.ts).
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from passo_contracts.api import AttemptIn, Autonomy, HelpKind, NoteKind, PauseReason, SessionEventType, SessionState
from passo_core.domain.study import Event, replay

ROOT = Path(__file__).resolve().parents[3]
VECTORS = json.loads((ROOT / "packages" / "contracts" / "fixtures" / "study_replay.json").read_text("utf-8"))
STEPS = tuple(VECTORS["steps"])
START = datetime.fromisoformat(VECTORS["startedAt"])
T = SessionEventType


def at(hms: str) -> datetime:
    h, m, s = (int(x) for x in hms.split(":"))
    return START.replace(hour=h, minute=m, second=s)


def ev(k: int, type_: str, when: str, **kw) -> Event:
    return Event(event_id=f"e{k}", seq=k, type=SessionEventType(type_), at=at(when),
                 step_id=kw.get("stepId"), kind=HelpKind(kw["kind"]) if kw.get("kind") else None,
                 reason=PauseReason(kw["reason"]) if kw.get("reason") else None,
                 note_id=kw.get("noteId"), note_kind=NoteKind(kw["noteKind"]) if kw.get("noteKind") else None,
                 body=kw.get("body"))


def from_vector(case: dict) -> list[Event]:
    return [ev(k, e["type"], e["at"], **e) for k, e in enumerate(case["events"])]


def test_shared_vectors() -> None:
    for case in VECTORS["cases"]:
        s = replay(STEPS, START, from_vector(case), gap_s=VECTORS["gapS"])
        exp = case["expect"]
        got = {"state": s.state.value, "currentStepId": s.current_step, "stepsDone": list(s.steps_done),
               "openedHelps": [[a, b.value] for a, b in s.opened_helps],
               "visibleHelp": [s.visible_help[0], s.visible_help[1].value] if s.visible_help else None,
               "activeSeconds": s.active_seconds}
        assert got == exp, case["name"]


def test_t04_resume_reopens_step_two_with_same_help_and_no_solution() -> None:
    events = [ev(0, "STEP_DONE", "15:04:00", stepId="dati"),
              ev(1, "HELP_OPENED", "15:05:00", stepId="formula", kind="HINT"),
              ev(2, "PAUSE", "15:06:00", reason="USER")]
    paused = replay(STEPS, START, events)
    assert paused.state is SessionState.PAUSED
    resumed = replay(STEPS, START, [*events, ev(3, "RESUME", "18:00:00")])
    assert resumed.current_step == "formula" and resumed.visible_help == ("formula", HelpKind.HINT)
    # Nessuna transizione segna passaggi come fatti o mostra altro: solo ciò che lo studente ha chiesto.
    assert resumed.steps_done == ("dati",) and resumed.opened_helps == (("formula", HelpKind.HINT),)


def test_resume_next_day_does_not_count_the_night() -> None:
    events = [ev(0, "PAUSE", "15:01:00", reason="USER"),
              Event("e1", 1, T.RESUME, START + timedelta(days=1, hours=1)),
              Event("e2", 2, T.HEARTBEAT, START + timedelta(days=1, hours=1, seconds=30))]
    s = replay(STEPS, START, events)
    assert s.state is SessionState.ACTIVE and s.active_seconds == 60 + 30


def test_duplicates_and_arrival_order_do_not_matter() -> None:
    case = VECTORS["cases"][1]
    events = from_vector(case)
    shuffled = events[::-1] + events[:2]  # ordine d'arrivo diverso e duplicati (stesso event_id)
    assert replay(STEPS, START, shuffled) == replay(STEPS, START, events)


def test_same_time_ordered_by_client_seq() -> None:
    events = [ev(0, "HELP_OPENED", "15:01:00", stepId="dati", kind="HINT"),
              ev(1, "STEP_DONE", "15:01:00", stepId="dati")]
    s = replay(STEPS, START, list(reversed(events)))
    assert s.steps_done == ("dati",) and s.opened_helps == (("dati", HelpKind.HINT),) and s.visible_help is None


def test_events_before_start_are_clamped() -> None:
    s = replay(STEPS, START, [Event("e0", 0, T.PAUSE, START - timedelta(hours=2), reason=PauseReason.USER)])
    assert s.state is SessionState.PAUSED and s.active_seconds == 0


def test_notes_last_write_wins_and_survive_completion() -> None:
    events = [ev(0, "NOTE_SAVED", "15:01:00", noteId="n1", noteKind="PRIVATE", body="Non ho capito le unità"),
              ev(1, "NOTE_SAVED", "15:02:00", noteId="n2", noteKind="QUESTION", body="Perché N/kg è m/s²?"),
              ev(2, "FINISH", "15:03:00"),
              ev(3, "NOTE_SAVED", "15:04:00", noteId="n1", noteKind="PRIVATE", body="Ora è chiaro"),
              ev(4, "NOTE_SAVED", "15:05:00", noteId="n3", noteKind="QUESTION", body="   "),
              ev(5, "NOTE_DELETED", "15:06:00", noteId="n2")]
    s = replay(STEPS, START, events)
    assert s.state is SessionState.COMPLETED
    assert [(n.id, n.kind, n.body) for n in s.notes] == [("n1", NoteKind.PRIVATE, "Ora è chiaro")]


def test_help_only_on_current_step_and_human_always() -> None:
    s = replay(STEPS, START, [ev(0, "HELP_OPENED", "15:01:00", stepId="calcolo", kind="HINT"),
                              ev(1, "HELP_OPENED", "15:01:10", stepId="dati", kind="HUMAN")])
    assert s.opened_helps == (("dati", HelpKind.HUMAN),) and s.ignored == 1


def test_unknown_step_is_ignored() -> None:
    s = replay(STEPS, START, [ev(0, "STEP_DONE", "15:01:00", stepId="nessuno")])
    assert s.ignored == 1 and s.current_step == "dati"


# --- proprietà ---------------------------------------------------------------------

KINDS = list(HelpKind)


@st.composite
def histories(draw) -> list[Event]:
    n = draw(st.integers(0, 30))
    t = START
    out = []
    for k in range(n):
        t += timedelta(seconds=draw(st.integers(0, 400)))
        typ = draw(st.sampled_from([T.PAUSE, T.RESUME, T.HEARTBEAT, T.STEP_DONE, T.HELP_OPENED, T.HELP_CLOSED,
                                    T.FINISH]))
        step = draw(st.sampled_from(STEPS))
        out.append(Event(f"e{k}", k, typ, t, step_id=step, kind=draw(st.sampled_from(KINDS)),
                         reason=draw(st.sampled_from(list(PauseReason)))))
    return out


@settings(max_examples=300, deadline=None)
@given(histories(), st.randoms(use_true_random=False))
def test_replay_properties(events: list[Event], rnd: random.Random) -> None:
    s = replay(STEPS, START, events)
    # Deterministico e indipendente dall'ordine di arrivo e dai duplicati.
    mixed = events[:] + events[: len(events) // 2]
    rnd.shuffle(mixed)
    assert replay(STEPS, START, mixed) == s
    # Il tempo attivo non supera mai il tempo trascorso fino all'ultimo evento.
    wall = (max([e.at for e in events], default=START) - START).total_seconds()
    assert 0 <= s.active_seconds <= wall
    # I passaggi fatti sono un prefisso dei passaggi, nell'ordine.
    assert s.steps_done == STEPS[: len(s.steps_done)]
    if s.state is SessionState.COMPLETED:
        assert s.current_step is None and s.visible_help is None
    else:
        assert s.current_step == STEPS[len(s.steps_done)]
    # Un aiuto visibile è sempre tra quelli aperti e sul passaggio corrente.
    if s.visible_help:
        assert s.visible_help in s.opened_helps and s.visible_help[0] == s.current_step


# --- tentativi (CR-003 I8) -------------------------------------------------------------------------------------------

A1, A2 = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000a2"
HINT = {"stepId": "dati", "kind": "HINT"}


def tried(k: int, when: str, attempt_id: str = A1, **kw) -> Event:
    return Event(event_id=f"t{k}", seq=k, type=T.ATTEMPT_SAVED, at=at(when), content_version="v1",
                 attempt=AttemptIn.model_validate({"attemptId": attempt_id, "answer": "4 m/s²", **kw}))


def test_al05_attempt_is_counted_once_whatever_the_order_and_the_repeats() -> None:
    events = [ev(0, "FINISH", "15:10:00"), tried(1, "15:11:00"), tried(2, "15:12:00", answer="5 m/s²"),
              tried(3, "15:13:00", A2)]
    s = replay(STEPS, START, events)
    assert [(str(a.data.attempt_id), a.data.answer, a.revisions) for a in s.attempts] == [
        (A1, "5 m/s²", 1), (A2, "4 m/s²", 0)]
    assert s.attempts[0].at == at("15:11:00")  # la rettifica non sposta la prova
    assert replay(STEPS, START, [*reversed(events), *events]) == s
    assert s.state is SessionState.COMPLETED and s.ignored == 0


def test_al04_only_what_the_student_declares_counts() -> None:
    opened = [ev(0, "HELP_OPENED", "15:01:00", **HINT), ev(1, "HELP_CLOSED", "15:02:00")]

    def last(**kw):
        a = replay(STEPS, START, [*opened, tried(2, "15:05:00", **kw)]).attempts[0]
        return a.autonomy, a.to_clarify, len(a.used_helps)

    assert last() == (Autonomy.UNKNOWN, False, 0)  # aprire e chiudere un indizio non assegna una categoria
    assert last(autonomy="ALONE") == (Autonomy.ALONE, False, 0)
    assert last(autonomy="WITH_HINT", usedHelps=[HINT]) == (Autonomy.WITH_HINT, False, 1)
    assert last(autonomy="ALONE", usedHelps=[HINT]) == (Autonomy.UNKNOWN, True, 1)  # contraddizione: da chiarire
    assert last(autonomy="ALLOWED_TOOLS", helpedByPerson=True) == (Autonomy.UNKNOWN, True, 0)
    assert last(autonomy="WITH_HINT", usedHelps=[{"stepId": "formula", "kind": "EXAMPLE"}])[2] == 0  # mai aperto
