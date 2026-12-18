"""C5 ripiego manuale, C8 cadute del worker, annullamento concorrente, S1-03, S1-04, S1-05, S1-10."""

from __future__ import annotations

import json
import time

import pytest

from passo_worker.worker import SimulatedCrash

from .conftest import CANARY, CASE_A, Stack, new_key, owner_query


def attempts(stack: Stack, job_id: str) -> list[tuple]:
    return owner_query(stack.owner_dsn, "SELECT attempt_no, outcome, cost_known FROM ingest.job_attempt "
                                        "WHERE job_id = %s ORDER BY attempt_no", (job_id,))


@pytest.mark.parametrize("error", ["TIMEOUT", "INVALID_RESPONSE", "BUDGET_EXCEEDED"])
def test_c5_manual_fallback(stack: Stack, error: str) -> None:
    stack.scenario(f"* * {error}\n")
    h = stack.login()
    key = new_key()
    imp = stack.start_import(h, key=key).json()
    view = stack.drain(h, imp["id"])
    assert view["status"] == "FAILED" and view["errorCode"] == error and view["drafts"] == []
    expected = {"TIMEOUT": 3, "INVALID_RESPONSE": 2, "BUDGET_EXCEEDED": 1}[error]  # politica S1-05
    assert view["attempts"] == expected

    # ripetere con la stessa chiave non duplica il job
    again = stack.start_import(h, key=key)
    assert again.json()["id"] == imp["id"]
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.import_job")[0][0] == 1

    # modulo manuale: bozza incompleta salvata e ripresa senza perdere i campi
    d = stack.api.post("/v1/drafts", json={"fields": {"kind": "EXAM", "subject": "Fisica"}},
                       headers={**h, "Idempotency-Key": new_key()})
    assert d.status_code == 201 and d.json()["missingFields"] == ["title", "due"]
    p = stack.api.patch(f"/v1/drafts/{d.json()['id']}", json={"title": "Principi della dinamica"},
                        headers={**h, "If-Match": d.headers["ETag"]})
    assert p.status_code == 200
    reloaded = stack.api.get(f"/v1/drafts/{d.json()['id']}", headers=h).json()
    assert reloaded["fields"]["kind"] == "EXAM" and reloaded["fields"]["title"] == "Principi della dinamica"
    assert stack.api.get("/v1/commitments", headers=h).json() == []  # nessun impegno implicito


def test_timeout_then_ok_retries(stack: Stack) -> None:
    stack.scenario(f"{CASE_A} 1 TIMEOUT\n")
    h = stack.login()
    imp = stack.start_import(h).json()
    view = stack.drain(h, imp["id"])
    assert view["status"] == "READY" and view["attempts"] == 2 and len(view["drafts"]) == 2
    assert [a[1] for a in attempts(stack, imp["id"])] == ["TIMEOUT", "OK"]


def test_s1_03_switch_to_manual_cancels_late_result(stack: Stack) -> None:
    """Replay TIMEOUT poi OK; l'utente passa al manuale durante l'attesa: nessuna bozza AI, un solo impegno."""
    stack.scenario(f"{CASE_A} 1 TIMEOUT\n")
    h = stack.login()
    trial = stack.api.post("/v1/trials", json={"caseId": CASE_A, "method": "ASSISTED", "orderIndex": 1},
                           headers={**h, "Idempotency-Key": new_key()}).json()
    imp = stack.start_import(h, trial_id=trial["id"]).json()
    stack.worker.run_once()  # tentativo 1: TIMEOUT, nuovo tentativo programmato
    # «Passa al manuale»
    assert stack.api.delete(f"/v1/imports/{imp['id']}", headers=h).json()["status"] == "CANCELLED"
    stack.api.patch(f"/v1/trials/{trial['id']}", json={"action": "switch_to_manual"}, headers=h)
    d = stack.api.post("/v1/drafts", headers={**h, "Idempotency-Key": new_key()}, json={
        "trialId": trial["id"],
        "fields": {"kind": "EXAM", "subject": "Fisica", "title": "Tre principi",
                   "due": {"kind": "KNOWN", "date": "2026-12-15"}, "pages": {"from": 125, "to": 148}}}).json()
    c = stack.api.post(f"/v1/drafts/{d['id']}/confirm",
                       headers={**h, "Idempotency-Key": new_key(), "If-Match": str(d["version"])})
    assert c.status_code == 200
    time.sleep(1.2)
    for _ in range(5):
        stack.worker.run_once()
        time.sleep(0.3)
    view = stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()
    assert view["status"] == "CANCELLED" and view["drafts"] == []
    assert len(stack.api.get("/v1/commitments", headers=h).json()) == 1
    assert stack.queue_counts()[0] == 0
    assert stack.api.get(f"/v1/trials/{trial['id']}", headers=h).json()["methodSwitched"] is True


def test_s1_03_deadline_below_polling_window(stack: Stack, make_stack) -> None:
    """Con scadenza complessiva breve e AI sempre in timeout, il job fallisce entro la scadenza."""
    s = make_stack(job_deadline_s=3, retry_base_s=2)
    stack.scenario("* * TIMEOUT\n")
    s.worker.core = s.internal
    h = s.login()
    imp = s.start_import(h).json()
    t0 = time.monotonic()
    view = s.drain(h, imp["id"], timeout=15)
    assert view["status"] == "FAILED" and view["errorCode"] in ("DEADLINE_EXCEEDED", "TIMEOUT")
    assert time.monotonic() - t0 < 10


@pytest.mark.parametrize(("point", "expected_calls"), [("before_commit", 2), ("before_archive", 1)])
def test_c8_worker_crash(stack: Stack, point: str, expected_calls: int) -> None:
    h = stack.login()
    imp = stack.start_import(h).json()
    crashed = {"done": False}

    def crash(_job: str) -> None:
        if not crashed["done"]:
            crashed["done"] = True
            raise SimulatedCrash(point)

    if point == "before_commit":
        stack.worker.hooks.after_ai_response = crash
    else:
        stack.worker.hooks.after_complete = crash
    t0 = time.monotonic()
    with pytest.raises(SimulatedCrash):
        stack.worker.run_once()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        stack.worker.run_once()
        if stack.queue_counts()[0] == 0:
            break
        time.sleep(0.3)
    view = stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()
    assert view["status"] == "READY" and len(view["drafts"]) == 2
    assert stack.api.get("/v1/commitments", headers=h).json() == []
    assert stack.adapter.calls == expected_calls
    assert stack.queue_counts() == (0, 1)
    assert time.monotonic() - t0 < 15  # S1-04: vt di 2 s in test
    if point == "before_commit":
        assert [(a[0], a[1], a[2]) for a in attempts(stack, imp["id"])] == [(1, "ABANDONED", False), (2, "OK", True)]


def test_s1_04_late_complete_after_abandon_is_409(stack: Stack) -> None:
    h = stack.login()
    imp = stack.start_import(h).json()
    w = stack.worker
    (msg_id, _, job_id), = w.read()
    outcome, attempt, token = w.claim(job_id)
    assert outcome == "CLAIMED" and attempt == 1
    assert w.claim(job_id)[0] == "BUSY"  # nessuna esecuzione parallela finché il tentativo è valido
    time.sleep(2.2)
    stack.worker.run_once()  # riconsegna: tentativo 1 ABANDONED, tentativo 2 completa
    replay = next(iter(stack.adapter.by_hash.values())).replay_file
    late = stack.internal.post(f"/internal/v1/jobs/{job_id}/complete", headers=w.headers, json={
        "attempt": attempt, "token": token, "outcome": "OK", "envelope": json.loads(replay.read_text())})
    assert late.status_code == 409 and late.json()["code"] == "ATTEMPT_SUPERSEDED"
    view = stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()
    assert view["status"] == "READY" and len(view["drafts"]) == 2


def test_complete_is_idempotent_per_attempt(stack: Stack) -> None:
    h = stack.login()
    imp = stack.start_import(h).json()
    w = stack.worker
    (msg_id, _, job_id), = w.read()
    _, attempt, token = w.claim(job_id)
    src = stack.internal.post(f"/internal/v1/jobs/{job_id}/source", json={"attempt": attempt, "token": token},
                              headers=w.headers).json()
    from passo_contracts.api import SourcePayload

    outcome, envelope, meta = w.call_ai(job_id, attempt, SourcePayload.model_validate(src))
    body = {"attempt": attempt, "token": token, "outcome": outcome, "envelope": envelope,
            "meta": meta.model_dump(mode="json")}
    r1 = stack.internal.post(f"/internal/v1/jobs/{job_id}/complete", json=body, headers=w.headers)
    r2 = stack.internal.post(f"/internal/v1/jobs/{job_id}/complete", json=body, headers=w.headers)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    assert len(stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()["drafts"]) == 2


def test_c8_concurrent_cancel_discards_late_result(stack: Stack) -> None:
    h = stack.login()
    imp = stack.start_import(h).json()

    def cancel_now(_job: str) -> None:
        assert stack.api.delete(f"/v1/imports/{imp['id']}", headers=h).json()["status"] == "CANCELLED"

    stack.worker.hooks.after_ai_response = cancel_now
    stack.worker.run_once()
    view = stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()
    assert view["status"] == "CANCELLED" and view["drafts"] == []
    assert stack.queue_counts() == (0, 1)
    assert attempts(stack, imp["id"])[0][1] == "CANCELLED"


def test_c8_canary_never_in_responses_or_logs(stack: Stack, all_logs) -> None:
    stack.scenario("* * INVALID_RESPONSE\n")  # la risposta invalida contiene il canarino
    h = stack.login()
    imp = stack.start_import(h).json()
    view = stack.drain(h, imp["id"])
    assert view["status"] == "FAILED" and view["drafts"] == []
    responses = [json.dumps(view)]
    # corpi invalidi con il canarino verso l'API pubblica
    for body in ({"fields": {"title": CANARY, "kind": "LESSON"}},
                 {"fields": {"title": CANARY, "due": {"kind": "UNKNOWN", "date": "2026-12-01"}}},
                 {"fields": {"title": CANARY}, "status": "CONFIRMED"},
                 {"fields": {"title": CANARY * 20}}):
        r = stack.api.post("/v1/drafts", json=body, headers={**h, "Idempotency-Key": new_key()})
        assert r.status_code == 422
        responses.append(r.text)
    r = stack.api.post("/v1/imports", json={"caseId": CANARY}, headers={**h, "Idempotency-Key": new_key()})
    responses.append(r.text)
    assert all(CANARY not in t for t in responses)
    assert CANARY not in all_logs.text
    assert stack.api.get("/v1/drafts", headers=h).json() == []


def test_core_revalidates_envelope_without_leaking(stack: Stack, all_logs) -> None:
    """Un envelope invalido consegnato direttamente al core non diventa bozza e non finisce nei log."""
    h = stack.login()
    imp = stack.start_import(h).json()
    w = stack.worker
    (_msg, _, job_id), = w.read()
    _, attempt, token = w.claim(job_id)
    bad = json.loads(next(iter(stack.adapter.by_hash.values())).replay_file.read_text())
    bad["drafts"][0]["title"]["value"] = CANARY
    bad["drafts"][0]["status"] = "CONFIRMED"
    r = stack.internal.post(f"/internal/v1/jobs/{job_id}/complete", headers=w.headers,
                            json={"attempt": attempt, "token": token, "outcome": "OK", "envelope": bad})
    assert r.status_code == 200 and r.json()["retry"] is True  # trattato come INVALID_RESPONSE
    assert CANARY not in r.text and CANARY not in all_logs.text
    assert stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()["drafts"] == []
