"""C7 · prove con modalità diverse, misure etichettate e senza testi personali (S1-06d, S1-14, S1-15)."""

from __future__ import annotations

from .conftest import CASE_A, CASE_B, Stack, new_key, owner_query


def start_trial(stack: Stack, h: dict, case: str, method: str, order: int) -> dict:
    r = stack.api.post("/v1/trials", json={"caseId": case, "method": method, "orderIndex": order},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 201, r.text
    return r.json()


def close(stack: Stack, h: dict, trial: dict, active: int = 40_000, wall: int = 100_000):
    return stack.api.patch(f"/v1/trials/{trial['id']}", headers=h, json={
        "action": "close", "durationActiveMs": active, "durationWallMs": wall})


def test_c7_assisted_replay_trial(stack: Stack) -> None:
    h = stack.login()
    trial = start_trial(stack, h, CASE_A, "ASSISTED", 1)
    imp = stack.start_import(h, trial_id=trial["id"]).json()
    exam, hw = stack.drain(h, imp["id"])["drafts"]
    assert exam["trialId"] == trial["id"]
    r = close(stack, h, trial)
    assert r.status_code == 409 and r.json()["code"] == "TRIAL_OPEN_ITEMS"
    exam = stack.api.patch(f"/v1/drafts/{exam['id']}", json={"title": "Dinamica da ripassare"},
                           headers={**h, "If-Match": str(exam["version"])}).json()
    # salvataggi successivi dello stesso campo contano una sola correzione
    exam = stack.api.patch(f"/v1/drafts/{exam['id']}", json={"title": "Dinamica da ripassare!"},
                           headers={**h, "If-Match": str(exam["version"])}).json()
    stack.api.post(f"/v1/drafts/{exam['id']}/confirm",
                   headers={**h, "Idempotency-Key": new_key(), "If-Match": str(exam["version"])})
    stack.api.post(f"/v1/drafts/{hw['id']}/defer", headers={**h, "Idempotency-Key": new_key()})
    t = close(stack, h, trial, active=40_000, wall=100_000).json()
    assert t["method"] == "ASSISTED" and t["mode"] == "REPLAY"
    assert (t["correctConfirmations"], t["omissions"], t["invented"], t["corrections"]) == (1, 0, 0, 1)
    assert t["attempts"] == 1 and t["costEur"] == 0 and t["costKnown"] is True and t["unitCostEur"] == 0
    assert t["durationActiveMs"] == 40_000 and t["durationWallMs"] == 100_000
    assert t["summary"] == {"confirmed": 1, "deferred": 1, "discarded": 0}
    assert t["preexistingResult"] is False
    # replay: nessuna latenza di modello attribuita
    lat = owner_query(stack.owner_dsn, "SELECT latency_ms, mode FROM ingest.job_attempt")
    assert lat == [(None, "REPLAY")]
    # chiusura idempotente
    assert close(stack, h, trial).json()["endedAt"] == t["endedAt"]


def test_c7_manual_trial_and_preexisting_exclusion(stack: Stack) -> None:
    h = stack.login()
    trial = start_trial(stack, h, CASE_B, "MANUAL", 2)
    base = {"trialId": trial["id"]}
    exam = stack.api.post("/v1/drafts", headers={**h, "Idempotency-Key": new_key()}, json={**base, "fields": {
        "kind": "EXAM", "subject": "Fisica", "title": "Moto rettilineo uniforme",
        "due": {"kind": "KNOWN", "date": "2026-12-17"}, "pages": {"from": 81, "to": 104}}}).json()
    hw = stack.api.post("/v1/drafts", headers={**h, "Idempotency-Key": new_key()}, json={**base, "fields": {
        "kind": "HOMEWORK", "subject": "Fisica", "title": "Esercizi 17 e 18", "due": {"kind": "UNKNOWN"},
        "exercises": ["17", "18"]}}).json()
    stack.api.post(f"/v1/drafts/{exam['id']}/confirm",
                   headers={**h, "Idempotency-Key": new_key(), "If-Match": str(exam["version"])})
    stack.api.post(f"/v1/drafts/{hw['id']}/defer", headers={**h, "Idempotency-Key": new_key()})
    t = close(stack, h, trial).json()
    assert t["mode"] == "MANUAL" and t["attempts"] == 0
    assert (t["correctConfirmations"], t["omissions"], t["invented"], t["corrections"]) == (1, 0, 0, 0)

    # Prova assistita su un esempio già importato nella stessa famiglia: esclusa come risultato preesistente
    t1 = start_trial(stack, h, CASE_A, "ASSISTED", 3)
    stack.drain(h, stack.start_import(h, trial_id=t1["id"]).json()["id"])
    t2 = start_trial(stack, h, CASE_A, "ASSISTED", 4)
    r = stack.start_import(h, trial_id=t2["id"])
    assert r.status_code == 200 and r.json()["preexisting"] is True
    t2v = stack.api.get(f"/v1/trials/{t2['id']}", headers=h).json()
    assert t2v["preexistingResult"] is True and t2v["exclusionReason"] == "RISULTATO_PREESISTENTE"


def test_trial_rows_contain_no_personal_text(stack: Stack) -> None:
    h = stack.login()
    trial = start_trial(stack, h, CASE_B, "MANUAL", 1)
    stack.api.post("/v1/drafts", headers={**h, "Idempotency-Key": new_key()},
                   json={"trialId": trial["id"], "fields": {"title": "Testo personale 123", "kind": "OTHER",
                                                            "subject": "Storia", "due": {"kind": "NONE"}}})
    rows = owner_query(stack.owner_dsn, "SELECT row_to_json(t)::text FROM lab.import_trial t")
    assert rows and all("Testo personale" not in r[0] and "Storia" not in r[0] for r in rows)


def test_s1_15_reset_trials_allows_next_trial(stack: Stack) -> None:
    from passo_db.reset import reset

    h = stack.login()
    stack.drain(h, stack.start_import(h).json()["id"])
    reset("fam-1", stack.owner_dsn)
    r = stack.start_import(h)
    assert r.status_code == 202 and r.json()["preexisting"] is False
    # Il seed resta: 3 casi di import e i materiali di studio sintetici (Fase 5, più la scheda di Storia CR-004).
    assert owner_query(stack.owner_dsn, "SELECT purpose, count(*) FROM lab.synthetic_catalog GROUP BY purpose "
                                        "ORDER BY purpose") == [("EXTRACTION", 3), ("MATERIAL", 4)]
