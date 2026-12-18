"""B13, B14, B17 · sessione di studio attraverso l'API su PostgreSQL.

T04 (indizio alla fase 2, pausa, chiusura, Riprendi sullo stesso aiuto), RN02 (tempo a schermo chiuso),
coda offline idempotente, avvio dal piano accettato, riepilogo selettivo T08 (a).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from .conftest import PROFILE_A, Stack, new_key, owner_query
from .test_planning import BASE, post, t03

EX = "fis-newton-01"


def start(stack: Stack, h: dict, **extra) -> dict:
    """Avvia una sessione e la sposta a ieri, così gli eventi del test non finiscono «nel futuro»."""
    r = stack.api.post("/v1/sessions", json={"profileId": PROFILE_A, "exerciseId": EX, **extra},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 201, r.text
    owner_query(stack.owner_dsn, "UPDATE app.study_session SET started_at = started_at - interval '1 day', "
                "last_event_at = last_event_at - interval '1 day' WHERE id = %s RETURNING id", (r.json()["id"],))
    return stack.api.get(f"/v1/sessions/{r.json()['id']}", headers=h).json()


class Clock:
    """Eventi del client con ora del dispositivo e contatore, come nella coda IndexedDB."""

    def __init__(self, session: dict) -> None:
        self.t = datetime.fromisoformat(session["startedAt"])
        self.seq = 0

    def ev(self, type_: str, after_s: float = 10, **kw) -> dict:
        self.t += timedelta(seconds=after_s)
        self.seq += 1
        return {"eventId": str(uuid.uuid4()), "seq": self.seq, "type": type_, "at": self.t.isoformat(), **kw}


def send(stack: Stack, h: dict, sid: str, events: list[dict]) -> dict:
    r = stack.api.post(f"/v1/sessions/{sid}/events", json={"events": events}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_content_endpoints_never_return_the_result(stack: Stack) -> None:
    h = stack.login()
    listed = stack.api.get("/v1/study/exercises", headers=h).json()
    assert [e["id"] for e in listed][:1] == [EX]
    ex = stack.api.get(f"/v1/study/exercises/{EX}", headers=h)
    assert ex.status_code == 200 and "4 m/s²" not in ex.text and "4 m/s" not in ex.text
    assert ex.json()["steps"][0]["helps"]["HINT"] == "Quale grandezza si misura in newton?"
    r = stack.api.get("/v1/study/exercises/nessuno", headers=h)
    assert r.status_code == 404 and r.json()["code"] == "UNKNOWN_EXERCISE"


def test_t04_pause_close_reopen_resume_same_step_and_help(stack: Stack) -> None:
    h = stack.login()
    s = start(stack, h)
    assert s["state"] == "ACTIVE" and s["currentStepId"] == "dati" and s["stepsDone"] == []
    c = Clock(s)
    out = send(stack, h, s["id"], [c.ev("HEARTBEAT", 30), c.ev("STEP_DONE", 20, stepId="dati"),
                                   c.ev("HELP_OPENED", 20, stepId="formula", kind="HINT"),
                                   c.ev("PAUSE", 10, reason="USER")])
    assert out["accepted"] == 4 and out["duplicates"] == 0
    # «Chiusura» e riapertura: il client rilegge la sessione dal server.
    again = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    assert again["state"] == "PAUSED" and again["currentStepId"] == "formula"
    assert again["visibleHelp"] == {"stepId": "formula", "kind": "HINT"}
    resumed = send(stack, h, s["id"], [c.ev("RESUME", 3600)])["session"]
    assert resumed["state"] == "ACTIVE" and resumed["currentStepId"] == "formula"
    assert resumed["visibleHelp"] == {"stepId": "formula", "kind": "HINT"} and resumed["stepsDone"] == ["dati"]
    assert resumed["activeMinutes"] == 1  # 80 s di studio; l'ora in pausa non conta
    opened = stack.api.get(f"/v1/profiles/{PROFILE_A}/sessions?open=true", headers=h).json()
    assert [x["id"] for x in opened] == [s["id"]]


def test_offline_queue_is_idempotent_and_order_independent(stack: Stack) -> None:
    h = stack.login()
    s = start(stack, h)
    c = Clock(s)
    batch = [c.ev("STEP_DONE", 20, stepId="dati"), c.ev("HELP_OPENED", 20, stepId="formula", kind="FORMULA"),
             c.ev("STEP_DONE", 20, stepId="formula"), c.ev("HEARTBEAT", 20)]
    first = send(stack, h, s["id"], batch[2:])  # arrivano prima gli ultimi
    assert first["session"]["stepsDone"] == [] and first["ignored"] == 1
    second = send(stack, h, s["id"], batch)  # nuovo invio dell'intera coda dopo un errore di rete
    assert second["accepted"] == 2 and second["duplicates"] == 2
    assert second["session"]["stepsDone"] == ["dati", "formula"] and second["ignored"] == 0
    assert second["session"]["openedHelps"] == [{"stepId": "formula", "kind": "FORMULA"}]
    assert second["session"]["events"] == 4
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.session_event WHERE session_id = %s",
                       (s["id"],))[0][0] == 4


def test_rn02_closed_screen_time_is_not_counted(stack: Stack) -> None:
    h = stack.login()
    s = start(stack, h)
    c = Clock(s)
    send(stack, h, s["id"], [c.ev("HEARTBEAT", 30) for _ in range(4)])  # 2 minuti, poi l'app viene uccisa
    # Riapertura dopo tre ore: il client chiude con RECOVERED e riprende.
    out = send(stack, h, s["id"], [c.ev("PAUSE", 3 * 3600, reason="RECOVERED"), c.ev("RESUME", 5)])
    assert out["session"]["activeMinutes"] == 2 and out["session"]["state"] == "ACTIVE"
    # Schermo chiuso con visibilitychange: la pausa HIDDEN chiude subito il segmento.
    out = send(stack, h, s["id"], [c.ev("HEARTBEAT", 30), c.ev("PAUSE", 30, reason="HIDDEN")])
    assert out["session"]["activeMinutes"] == 3 and out["session"]["state"] == "PAUSED"


def test_device_clock_in_the_future_is_clamped(stack: Stack) -> None:
    h = stack.login()
    s = start(stack, h)
    future = (datetime.fromisoformat(s["startedAt"]) + timedelta(days=3)).isoformat()
    out = send(stack, h, s["id"], [{"eventId": str(uuid.uuid4()), "seq": 1, "type": "PAUSE", "at": future,
                                    "reason": "USER"}])
    last = datetime.fromisoformat(out["session"]["lastEventAt"])
    assert last < datetime.now(UTC) + timedelta(minutes=6)


def test_invalid_events_are_rejected_whole(stack: Stack) -> None:
    h = stack.login()
    s = start(stack, h)
    c = Clock(s)
    r = stack.api.post(f"/v1/sessions/{s['id']}/events", headers=h,
                       json={"events": [c.ev("STEP_DONE", stepId="dati"), c.ev("HELP_OPENED", stepId="dati")]})
    assert r.status_code == 422 and r.json()["fields"] == ["events.1.kind"]
    assert stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()["events"] == 0


def test_one_open_session_per_profile(stack: Stack) -> None:
    h = stack.login()
    s = start(stack, h)
    r = stack.api.post("/v1/sessions", json={"profileId": PROFILE_A, "exerciseId": "fis-newton-02"},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 409 and r.json()["code"] == "SESSION_OPEN"
    c = Clock(s)
    done = send(stack, h, s["id"], [c.ev("FINISH")])["session"]
    assert done["state"] == "COMPLETED" and done["currentStepId"] is None and done["completedAt"]
    assert start(stack, h, exerciseId="fis-newton-02")["exerciseId"] == "fis-newton-02"


def test_start_from_accepted_plan_marks_block_in_progress(stack: Stack) -> None:
    h = stack.login()
    proposal, _ = t03(stack, h)
    r = stack.api.post("/v1/sessions", json={"profileId": PROFILE_A, "exerciseId": EX, "planId": proposal["id"],
                                             "blockSeq": 3}, headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 409 and r.json()["code"] == "PLAN_NOT_ACTIVE"  # prima si accetta il piano
    active = post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()
    r = stack.api.post("/v1/sessions", json={"profileId": PROFILE_A, "exerciseId": EX, "planId": active["id"],
                                             "blockSeq": 2}, headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 422  # blocco 2 è una pausa
    s = start(stack, h, planId=active["id"], blockSeq=3, localTime="15:30")
    assert s["blockLabel"] == "Fisica" and s["blockSeq"] == 3
    plan = stack.api.get(BASE, headers=h).json()["active"]
    fisica = plan["blocks"][2]
    assert fisica["state"] == "IN_PROGRESS" and fisica["actualStart"] == "15:30:00"
    assert [b["state"] for b in plan["blocks"][:2]] == ["PENDING", "DONE"]  # la pausa prima conta come fatta
    items = {i["id"]: i for i in stack.api.get(f"/v1/sessions/{s['id']}/summary-items", headers=h).json()}
    assert "Matematica" in items["remaining"]["text"] and "Storia" in items["remaining"]["text"]


def test_t08a_selective_summary_excludes_private_note_and_question_for_family(stack: Stack) -> None:
    h = stack.login()
    s = start(stack, h)
    c = Clock(s)
    private, question = str(uuid.uuid4()), str(uuid.uuid4())
    send(stack, h, s["id"], [
        c.ev("STEP_DONE", stepId="dati"), c.ev("HELP_OPENED", stepId="formula", kind="HUMAN"),
        c.ev("NOTE_SAVED", noteId=private, noteKind="PRIVATE", body="Oggi ero stanco, nota solo per me"),
        c.ev("NOTE_SAVED", noteId=question, noteKind="QUESTION", body="Perché N diviso kg dà m/s²?"),
        c.ev("FINISH")])
    items = stack.api.get(f"/v1/sessions/{s['id']}/summary-items", headers=h).json()
    by_id = {i["id"]: i for i in items}
    assert by_id[f"note:{private}"]["defaultFor"] == []
    assert by_id[f"note:{question}"]["defaultFor"] == ["TUTOR"]
    assert by_id["time"]["defaultFor"] == []
    family = [i["id"] for i in items if "FAMILY" in i["defaultFor"]]
    assert family == ["done", "remaining"]

    r = stack.api.post(f"/v1/sessions/{s['id']}/summaries", json={"audience": "FAMILY", "include": family},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 201, r.text
    text = json.dumps(r.json(), ensure_ascii=False)
    assert "stanco" not in text and "Perché" not in text and "Chiedi a una persona" not in text
    assert [i["id"] for i in r.json()["items"]] == ["done", "remaining"]
    stored = owner_query(stack.owner_dsn, "SELECT snapshot_json::text, selected_ids FROM app.summary WHERE id = %s",
                         (r.json()["id"],))[0]
    assert "stanco" not in stored[0] and stored[1] == ["done", "remaining"]
    assert stack.api.get(f"/v1/summaries/{r.json()['id']}", headers=h).json() == r.json()

    tutor = [i["id"] for i in items if "TUTOR" in i["defaultFor"]]
    t = stack.api.post(f"/v1/sessions/{s['id']}/summaries", json={"audience": "TUTOR", "include": tutor},
                       headers={**h, "Idempotency-Key": new_key()}).json()
    assert "Perché" in json.dumps(t, ensure_ascii=False) and "stanco" not in json.dumps(t, ensure_ascii=False)

    # Lo studente può scegliere di includere la nota privata: solo con una scelta esplicita.
    explicit = stack.api.post(f"/v1/sessions/{s['id']}/summaries",
                              json={"audience": "FAMILY", "include": ["done", f"note:{private}"]},
                              headers={**h, "Idempotency-Key": new_key()}).json()
    assert "stanco" in json.dumps(explicit, ensure_ascii=False)

    bad = stack.api.post(f"/v1/sessions/{s['id']}/summaries", json={"audience": "FAMILY", "include": ["note:x"]},
                         headers={**h, "Idempotency-Key": new_key()})
    assert bad.status_code == 422 and bad.json()["code"] == "SUMMARY_UNKNOWN_ITEM"
