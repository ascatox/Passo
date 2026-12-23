"""CR-003 I10 · allenamento dentro Oggi: AL10, AL11, AL12, riservatezza, idempotenza e migrazione 0018."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest

from passo_core import content, learning

from .conftest import PROFILE_A, PROFILE_B, Stack, owner_query
from .test_adaptation import SKILL, VIEW, decision, shift, solve
from .test_attempts import attempt, url
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_study_flow import Clock, send


def today() -> date:
    return learning.today().date()


def path(day: date | None = None, profile: object = PROFILE_A) -> str:
    return f"/v1/profiles/{profile}/training/{day or today()}"


def key(h: dict) -> dict:
    return {**h, "Idempotency-Key": f"it-{uuid.uuid4()}"}


def goal(stack: Stack, h: dict) -> None:
    assert stack.api.put(f"{VIEW}/goal", headers=h, json={"skillId": SKILL}).status_code == 200


def free(stack: Stack, h: dict, *slots: tuple[date, str, str]) -> None:
    v = stack.api.get(f"/v1/profiles/{PROFILE_A}/availability", headers=h).json()["version"]
    r = stack.api.put(f"/v1/profiles/{PROFILE_A}/availability", headers={**h, "If-Match": str(v)}, json={"slots": [
        {"weekday": None, "onDate": str(d), "start": a, "end": b, "kind": "AVAILABLE"} for d, a, b in slots]})
    assert r.status_code == 200, r.text


def plan(stack: Stack, h: dict, *tasks: tuple[str, int], minutes: int = 25, end: str = "15:35") -> dict:
    """Piano di oggi accettato: (materia, fra quanti giorni si consegna)."""
    free(stack, h, (today(), "15:00", end))
    ids = []
    for subject, days in tasks:
        d = stack.api.post("/v1/drafts", headers=key(h), json={"fields": {
            "kind": "HOMEWORK", "subject": subject, "title": f"Compiti di {subject}",
            "due": {"kind": "KNOWN", "date": str(today() + timedelta(days=days))}}}).json()
        c = stack.api.post(f"/v1/drafts/{d['id']}/confirm", headers={**key(h), "If-Match": str(d["version"])}).json()
        ids.append(c["commitment"]["id"])
    base = f"/v1/profiles/{PROFILE_A}/plans/{today()}"
    p = stack.api.post(f"{base}/proposals", headers=key(h), json={
        "items": [{"commitmentId": i, "minutes": minutes, "splittable": False} for i in ids], "order": "AS_GIVEN"})
    assert p.status_code == 201, p.text
    assert stack.api.post(f"/v1/plans/{p.json()['id']}/accept", headers=key(h)).status_code == 200
    return stack.api.get(base, headers=h).json()["active"]


def start(stack: Stack, h: dict) -> dict:
    o = stack.api.get(path(), headers=h).json()
    r = stack.api.post(f"{path()}/start", headers=key(h), json={"exerciseId": o["exerciseId"]})
    assert r.status_code == 201, r.text
    return r.json()


def test_al10_the_accepted_plan_never_changes(stack: Stack) -> None:
    h = stack.login()
    assert stack.api.get(path(), headers=h).json()["status"] == "NONE"  # senza obiettivo nessun pannello
    goal(stack, h)
    before = plan(stack, h, ("Fisica", 5))
    work = next(b for b in before["blocks"] if b["type"] == "WORK")

    o = stack.api.get(path(), headers=h).json()
    assert (o["status"], o["minutes"], o["subject"], o["skill"]["title"]) == (
        "PROPOSED", 15, "Fisica", "Ricavare l'accelerazione")
    assert (o["place"]["blockSeq"], o["place"]["start"], o["place"]["end"], o["place"]["leftMinutes"]) == (
        work["seq"], "15:00:00", "15:15:00", 10)
    assert "%" not in o["reason"] and o["policyVersion"]

    # Rifiuto: si può ripetere, il piano è identico, e la proposta non torna da sola.
    for _ in range(2):
        r = stack.api.put(path(), headers=h, json={"status": "POSTPONED"})
        assert (r.status_code, r.json()["status"]) == (200, "POSTPONED")
    assert stack.api.get(path(), headers=h).json()["status"] == "POSTPONED"
    now = lambda: stack.api.get(f"/v1/profiles/{PROFILE_A}/plans/{today()}", headers=h).json()["active"]  # noqa: E731
    assert now() == before

    # Ripensarci è possibile. Il compito non risulta iniziato né concluso, nemmeno a fine allenamento.
    s = start(stack, h)
    assert (s["planId"], s["blockSeq"], s["training"]["minutes"]) == (None, None, 15)
    assert [p["minutes"] for p in s["training"]["phases"]] == [3, 8, 4]
    assert now() == before
    assert stack.api.get(path(), headers=h).json()["status"] == "STARTED"
    c = Clock(s)
    send(stack, h, s["id"], [c.ev("STEP_DONE", 0.1, stepId="mostro"), c.ev("STEP_DONE", 0.1, stepId="insieme"),
                             c.ev("STEP_DONE", 0.1, stepId="provo")])
    assert now() == before and next(b for b in now()["blocks"] if b["seq"] == work["seq"])["state"] == "PENDING"
    done = stack.api.get(path(), headers=h).json()
    assert (done["status"], done["sessionId"]) == ("DONE", s["id"])
    assert stack.api.put(path(), headers=h, json={"status": "POSTPONED"}).json()["code"] == "TRAINING_STALE"


def test_homework_due_tomorrow_keeps_its_time_and_a_full_day_suggests_another(stack: Stack) -> None:
    h = stack.login()
    goal(stack, h)
    plan(stack, h, ("Fisica", 1))
    o = stack.api.get(path(), headers=h).json()
    assert (o["status"], o["place"], o["suggestedDay"]) == ("NO_TIME", None, None)
    free(stack, h, (today(), "15:00", "15:35"), (today() + timedelta(days=2), "15:00", "16:00"))
    assert stack.api.get(path(), headers=h).json()["suggestedDay"] == str(today() + timedelta(days=2))
    # Altro tempo libero, con la pausa dal compito: lì ci sta, senza toccare il blocco.
    free(stack, h, (today(), "15:00", "16:00"))
    o = stack.api.get(path(), headers=h).json()
    assert (o["status"], o["place"]["blockSeq"]) == ("PROPOSED", None) and o["place"]["start"] >= "15:30:00"
    assert stack.api.get(f"{path()}?now=15:50", headers=h).json()["status"] == "NO_TIME"


def test_confirmed_homework_comes_before_a_plan_exists(stack: Stack) -> None:
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "15:00", "17:00"))
    assert stack.api.get(path(), headers=h).json()["status"] == "PROPOSED"
    assert stack.api.get(path(today() + timedelta(days=1)), headers=h).json()["status"] == "NONE"
    d = stack.api.post("/v1/drafts", headers=key(h), json={"fields": {
        "kind": "HOMEWORK", "subject": "Storia", "title": "x", "due": {
            "kind": "KNOWN", "date": str(today() + timedelta(days=3))}}}).json()
    stack.api.post(f"/v1/drafts/{d['id']}/confirm", headers={**key(h), "If-Match": str(d["version"])})
    assert stack.api.get(path(), headers=h).json()["status"] == "NONE"


def test_al11_pause_at_minute_six_and_resume_on_the_same_exercise(stack: Stack) -> None:
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "00:00", "23:55"))
    s = start(stack, h)
    # Le prove spostano indietro la sessione: il server non accetta orologi nel futuro.
    owner_query(stack.owner_dsn, "UPDATE app.study_session SET started_at = started_at - interval '2 hours', "
                "last_event_at = last_event_at - interval '2 hours' WHERE id = %s RETURNING 1", (s["id"],))
    s = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    c = Clock(s)
    beats = lambda n: [c.ev("HEARTBEAT", 30) for _ in range(n)]  # noqa: E731
    send(stack, h, s["id"], [*beats(5), c.ev("STEP_DONE", 30, stepId="mostro"), *beats(4),
                             c.ev("HELP_OPENED", 30, stepId="insieme", kind="HINT"), c.ev("PAUSE", 30, reason="USER")])
    p = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    assert (p["state"], p["currentStepId"], p["activeSeconds"]) == ("PAUSED", "insieme", 360)
    assert p["visibleHelp"] == {"stepId": "insieme", "kind": "HINT"} and p["training"] == s["training"]
    r = send(stack, h, s["id"], [c.ev("RESUME", 3600), c.ev("HEARTBEAT", 30)])["session"]
    assert (r["state"], r["currentStepId"], r["activeSeconds"]) == ("ACTIVE", "insieme", 390)
    assert r["openedHelps"] == [{"stepId": "insieme", "kind": "HINT"}] and r["visibleHelp"] == p["visibleHelp"]
    # Gli aiuti ci sono in ogni fase, anche in quella finale.
    assert all(x["helps"] for x in r["training"]["exercise"]["steps"])
    assert stack.api.get(path(), headers=h).json()["usedMinutes"] == 6


def test_al12_a_cycle_from_the_offline_queue_and_the_reason_the_day_after(stack: Stack) -> None:
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "00:00", "23:55"))
    s = start(stack, h)
    guide = owner_query(stack.owner_dsn, "SELECT guide_exercise_id FROM app.study_session")[0][0]
    assert guide != s["exerciseId"] and content.level(guide) == content.level(s["exerciseId"])
    value = {e.id: e.answer for e in content.pack().exercises}
    c = Clock(s)
    queue = [c.ev("STEP_DONE", 0.01, stepId="mostro"),
             c.ev("ATTEMPT_SAVED", 0.01, **attempt("1 m/s²", stepId="insieme", autonomy="GUIDED")),
             c.ev("STEP_DONE", 0.01, stepId="insieme"),
             c.ev("ATTEMPT_SAVED", 0.01, **attempt(value[s["exerciseId"]], stepId="provo", autonomy="ALONE")),
             c.ev("STEP_DONE", 0.01, stepId="provo")]
    out = send(stack, h, s["id"], queue)["session"]
    assert send(stack, h, s["id"], queue)["duplicates"] == 5
    assert [(a["stepId"], a["outcome"]) for a in out["attempts"]] == [("insieme", "WRONG"), ("provo", "CORRECT")]
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM lab.ai_usage") == [(0,)]  # nessun fornitore

    # Fatto insieme: nello storico, mai nei conteggi né nelle regole.
    hist = stack.api.get(url(), headers=h).json()
    assert (hist["counts"]["assessed"], hist["counts"]["correctAlone"], hist["counts"]["notAssessed"]) == (1, 1, 0)
    assert sorted((a["guided"], a["counted"]) for a in hist["attempts"]) == [(False, True), (True, False)]
    d = decision(stack, h)
    assert (d["action"], d["proposedOn"]) == ("ANOTHER_DAY", str(today() + timedelta(days=1)))
    assert guide != d["exercise"]["id"] != s["exerciseId"]

    # Il giorno dopo: la scelta di ieri si spiega, e quella nuova nasce dalla prova di ieri.
    shift(stack, s["id"], 1)
    owner_query(stack.owner_dsn, "UPDATE app.training_decision SET day = day - 1 RETURNING 1")
    y = stack.api.get(url(), headers=h).json()["trainings"]
    assert [(t["day"], t["status"], t["rule"]) for t in y] == [(str(today() - timedelta(days=1)), "DONE", 2)]
    assert y[0]["reason"].startswith("Hai scelto questo obiettivo") and y[0]["policyVersion"]
    o = stack.api.get(path(), headers=h).json()
    assert (o["status"], o["action"], o["basedOn"]) == ("PROPOSED", "ANOTHER_DAY", [out["attempts"][1]["id"]])
    assert o["reason"].startswith("L'ultima volta ci sei riuscito")


def test_close_without_an_answer_leaves_nothing_assessed(stack: Stack) -> None:
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "00:00", "23:55"))
    s = start(stack, h)
    send(stack, h, s["id"], [Clock(s).ev("FINISH", 0.01)])
    assert stack.api.get(url(), headers=h).json()["attempts"] == []
    assert decision(stack, h)["action"] == "INITIAL_CHECK"


@pytest.mark.parametrize("step", ["mostro", None, "risolvi"])
def test_an_answer_must_name_its_phase(stack: Stack, step: str | None) -> None:
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "00:00", "23:55"))
    s = start(stack, h)
    e = Clock(s).ev("ATTEMPT_SAVED", 0.01, **attempt("6 m/s²", **({"stepId": step} if step else {})))
    r = stack.api.post(f"/v1/sessions/{s['id']}/events", headers=h, json={"events": [e]})
    assert (r.status_code, r.json()["fields"]) == (422, ["events.0.attempt.stepId"])


def test_start_is_idempotent_refuses_a_stale_offer_and_an_open_session(stack: Stack) -> None:
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "00:00", "23:55"))
    o = stack.api.get(path(), headers=h).json()
    k = key(h)
    stale = stack.api.post(f"{path()}/start", headers=key(h), json={"exerciseId": "fis-acc-05"})
    assert (stale.status_code, stale.json()["code"]) == (409, "TRAINING_STALE")
    a, b = (stack.api.post(f"{path()}/start", headers=k, json={"exerciseId": o["exerciseId"]}) for _ in range(2))
    assert a.status_code == b.status_code == 201 and a.json() == b.json()
    r = stack.api.post(f"{path()}/start", headers=key(h), json={"exerciseId": o["exerciseId"]})
    assert (r.status_code, r.json()["code"]) == (409, "SESSION_OPEN")
    # Nessun risultato esce dal server insieme agli esercizi.
    guide = owner_query(stack.owner_dsn, "SELECT guide_exercise_id FROM app.study_session")[0][0]
    for e in content.pack().exercises:
        assert e.id not in (guide, a.json()["exerciseId"]) or content.leaks(a.text, e.forbidden) == []


def test_other_families_see_and_change_nothing(stack: Stack) -> None:
    a, b = stack.login("profilo-a"), stack.login("profilo-b")
    goal(stack, a)
    free(stack, a, (today(), "00:00", "23:55"))
    start(stack, a)
    assert stack.api.get(path(), headers=b).status_code == 404
    assert stack.api.put(path(), headers=b, json={"status": "POSTPONED"}).status_code == 404
    assert stack.api.post(f"{path()}/start", headers=key(b), json={"exerciseId": "fis-acc-02"}).status_code == 404
    assert stack.api.get(path(profile=PROFILE_B), headers=b).json()["status"] == "NONE"


def test_repeated_error_shows_another_explanation(stack: Stack) -> None:
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "00:00", "23:55"))
    solve(stack, h, "fis-acc-02", "54 m/s²", 2, autonomy="ALONE", errorConfirmed=True)
    solve(stack, h, "fis-acc-03", "175 m/s²", 1, autonomy="ALONE", errorConfirmed=True)
    assert stack.api.get(path(), headers=h).json()["action"] == "CHANGE_EXPLANATION"
    assert "massa accelera meno" in start(stack, h)["training"]["explanation"]


def test_migration_0018_and_rollback(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0017_adaptation")
    h = stack.login()
    goal(stack, h)
    free(stack, h, (today(), "00:00", "23:55"))
    # Codice nuovo, database alla 0017: nessun allenamento, tutto il resto funziona.
    assert stack.api.get(path(), headers=h).json()["status"] == "NONE"
    assert stack.api.put(path(), headers=h, json={"status": "POSTPONED"}).status_code == 503
    solve(stack, h, "fis-acc-02", "6 m/s²", 1, autonomy="ALONE")
    assert decision(stack, h)["action"] == "ANOTHER_DAY"
    assert stack.api.get(url(), headers=h).json()["trainings"] == []
    before = rows(dsn)
    alembic(dsn, "upgrade", "head")
    assert rows(dsn) == before
    start(stack, h)
    alembic(dsn, "downgrade", "0017_adaptation")
    assert owner_query(dsn, "SELECT count(*) FROM app.study_session") == [(1,)]
    assert decision(stack, h)["action"] == "ANOTHER_DAY"
    alembic(dsn, "upgrade", "head")
    assert stack.api.get(path(), headers=h).json()["status"] == "PROPOSED"
