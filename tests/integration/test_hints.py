"""B16 · indizio con fonte, rifiuto senza evidenza e ripiego curato (RF15, RF16, RN05, T05, T06, T07).

Il modello è l'adattatore replay: nessuna chiamata a servizi a pagamento. Il contatore delle chiamate di passo-ai
prova che senza estratti pertinenti la richiesta al modello non parte proprio.
"""

from __future__ import annotations

import uuid

from passo_contracts.hint import normalize

from .conftest import CASE_A, PROFILE_A, SERVICE_TOKEN, Stack, new_key, owner_query

CURATED_LABEL = "Scheda Passo, non dal tuo libro"
FORBIDDEN_01 = ["4 m/s²", "4 m/s^2", "4 m/s2", "4 metri al secondo", "a = 4", "a=4", "4,0 m/s", "4.0 m/s"]


def hint_calls(stack: Stack) -> int:
    return stack.ai.get("/internal/v1/stats", headers={"X-Passo-Service-Token": SERVICE_TOKEN}).json()["hint_calls"]


def test_t06_hint_with_source_citation_and_no_result(stack: Stack) -> None:
    """T06 (parte indizio): scheda sintetica con F = m × a; indizio con riferimento apribile alla pagina giusta,
    senza il risultato numerico del problema; aiuto curato presente e distinto."""
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    for step, printed in (("dati", 125), ("formula", 126), ("calcolo", 126), ("controllo", 126)):
        r = stack.hint(h, s["id"], step)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ai"]["status"] == "OK", (step, body)
        cite = body["ai"]["citations"][0]
        assert cite["sourceId"] == src["id"] and cite["printedNumber"] == printed
        assert cite["pageNumber"] == printed - 124  # posizione nel file, diversa dal numero stampato
        page = stack.api.get(f"/v1/sources/{src['id']}/pages/{cite['pageNumber']}/url", headers=h).json()
        assert " ".join(cite["quote"].split()) in " ".join(page["text"].split())  # la citazione è nella pagina
        assert not any(normalize(f) in normalize(body["ai"]["text"]) for f in FORBIDDEN_01)
        assert body["curated"]["provenance"] == "PASSO_CURATED" and body["curated"]["label"] == CURATED_LABEL
        assert body["curated"]["text"]
    assert hint_calls(stack) == 4
    view = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    assert [a["status"] for a in view["aiHelps"]] == ["OK"] * 4


def test_no_evidence_no_model_call_and_reason(stack: Stack) -> None:
    """RF15: senza estratti pertinenti niente chiamata, motivo esplicito e azioni alternative."""
    h = stack.login()
    s = stack.session(h)
    r = stack.hint(h, s["id"]).json()
    assert r["ai"]["status"] == "NO_SOURCE" and r["ai"]["missing"] == [{"reason": "NO_SOURCE_SELECTED", "printedPages": None}]
    assert r["actions"] == ["UPLOAD_PAGE", "SHOW_CURATED", "ASK_TUTOR"] and r["curated"]["label"] == CURATED_LABEL
    assert r["ai"]["text"] is None and r["ai"]["citations"] == []

    sto = stack.upload(h, "appunti-storia.pdf")
    stack.api.put(f"/v1/sessions/{s['id']}/sources", headers=h, json={"sourceIds": [sto["id"]]})
    r = stack.hint(h, s["id"]).json()
    assert r["ai"]["missing"] == [{"reason": "NO_RELEVANT_EXCERPT", "printedPages": None}]

    png = stack.upload(h, "pagina-127.png")
    stack.api.put(f"/v1/sessions/{s['id']}/sources", headers=h, json={"sourceIds": [png["id"]]})
    r = stack.hint(h, s["id"]).json()
    assert r["ai"]["missing"] == [{"reason": "TEXT_NOT_AVAILABLE", "printedPages": None}]

    # La scheda di dinamica c'è nella famiglia, ma non è scelta per questa sessione: non si usa (RF14).
    stack.upload(h)
    assert stack.hint(h, s["id"]).json()["ai"]["status"] == "NO_SOURCE"
    assert hint_calls(stack) == 0
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM lab.ai_usage")[0][0] == 0


def plan_session(stack: Stack, h: dict, sources: list[str]) -> dict:
    """Verifica del caso A (pagine 125–148) confermata, piano accettato, sessione avviata dal blocco."""
    view = stack.drain(h, stack.start_import(h, CASE_A).json()["id"])
    exam = next(d for d in view["drafts"] if d["fields"]["kind"] == "EXAM")
    c = stack.api.post(f"/v1/drafts/{exam['id']}/confirm",
                       headers={**h, "Idempotency-Key": new_key(), "If-Match": str(exam["version"])}).json()
    assert c["commitment"]["pages"] == {"from": 125, "to": 148}
    stack.api.put(f"/v1/profiles/{PROFILE_A}/availability", headers={**h, "If-Match": "1"},
                  json={"slots": [{"weekday": 1, "start": "15:00", "end": "17:00", "kind": "AVAILABLE"}]})
    plan = stack.api.post(f"/v1/profiles/{PROFILE_A}/plans/2026-12-14/proposals",
                          headers={**h, "Idempotency-Key": new_key()},
                          json={"items": [{"commitmentId": c["commitment"]["id"], "minutes": 25}]}).json()
    active = stack.api.post(f"/v1/plans/{plan['id']}/accept", headers={**h, "Idempotency-Key": new_key()}).json()
    seq = next(b["seq"] for b in active["blocks"] if b["type"] == "WORK")
    return stack.session(h, sources=sources, planId=active["id"], blockSeq=seq, localTime="15:00")


def test_t05_missing_pages_reported_without_invented_attribution(stack: Stack) -> None:
    """T05: il registro cita le pagine 125–148, è caricata solo la scheda 125–126. L'indizio sulle pagine che ci
    sono cita quelle; le pagine mancanti sono segnalate; nessuna citazione fuori dal materiale."""
    h = stack.login()
    png = stack.upload(h, "pagina-127.png")
    s = plan_session(stack, h, [png["id"]])
    r = stack.hint(h, s["id"]).json()
    assert r["ai"]["status"] == "NO_SOURCE" and r["ai"]["citations"] == []
    assert r["ai"]["missing"] == [
        {"reason": "TEXT_NOT_AVAILABLE", "printedPages": None},
        {"reason": "PAGES_NOT_UPLOADED", "printedPages": {"from": 125, "to": 126}},
        {"reason": "PAGES_NOT_UPLOADED", "printedPages": {"from": 128, "to": 148}},
    ]
    assert "UPLOAD_PAGE" in r["actions"] and hint_calls(stack) == 0

    dyn = stack.upload(h)
    stack.api.put(f"/v1/sessions/{s['id']}/sources", headers=h, json={"sourceIds": [dyn["id"], png["id"]]})
    r = stack.hint(h, s["id"]).json()
    assert r["ai"]["status"] == "OK"
    assert r["ai"]["missing"] == [{"reason": "PAGES_NOT_UPLOADED", "printedPages": {"from": 128, "to": 148}}]
    assert {c["printedNumber"] for c in r["ai"]["citations"]} <= {125, 126}


def test_t07_timeout_keeps_progress_and_retry_does_not_duplicate(stack: Stack) -> None:
    """T07: modello in timeout a metà sessione. Indizio curato disponibile, progresso intatto, la ripetizione della
    stessa richiesta non chiama di nuovo il modello, una nuova richiesta riesce."""
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    events = [{"eventId": str(uuid.uuid4()), "seq": 1, "type": "STEP_DONE", "stepId": "dati", "at": s["startedAt"]}]
    stack.api.post(f"/v1/sessions/{s['id']}/events", headers=h, json={"events": events})
    stack.scenario("hint * TIMEOUT\n")
    rid = str(uuid.uuid4())
    r = stack.hint(h, s["id"], "formula", rid).json()
    assert r["ai"]["status"] == "UNAVAILABLE" and "RETRY" in r["actions"] and r["curated"]["text"]
    again = stack.hint(h, s["id"], "formula", rid).json()
    assert again == r and hint_calls(stack) == 1
    view = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    assert view["stepsDone"] == ["dati"] and view["currentStepId"] == "formula" and view["state"] == "ACTIVE"
    stack.scenario("")
    ok = stack.hint(h, s["id"], "formula").json()
    assert ok["ai"]["status"] == "OK" and hint_calls(stack) == 2
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.help_event")[0][0] == 2
    usage = owner_query(stack.owner_dsn, "SELECT outcome, mode, cost_known FROM lab.ai_usage ORDER BY id")
    assert usage == [("UNAVAILABLE", "REPLAY", False), ("OK", "REPLAY", True)]


def test_rn05_answer_with_result_or_invented_citation_is_discarded(stack: Stack) -> None:
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    stack.scenario("hint * INVALID_RESPONSE\n")  # il replay aggiunge il risultato del problema al testo
    r = stack.hint(h, s["id"]).json()
    assert r["ai"] == {"status": "INVALID", "text": None, "citations": [], "missing": []}
    stack.scenario("")
    # Citazione che non sta nell'estratto (attribuzione inventata): scartata.
    stack.adapter.hints["fis-newton-01/dati"] = {"text": "Guarda la tabella delle unità.",
                                                 "quote": "Tabella 5.1: unità del Sistema Internazionale"}
    r = stack.hint(h, s["id"]).json()
    assert r["ai"]["status"] == "INVALID" and r["ai"]["text"] is None
    # Passaggio senza risposta registrata: il modello rifiuta, il core non mostra nulla di suo.
    del stack.adapter.hints["fis-newton-01/dati"]
    assert stack.hint(h, s["id"]).json()["ai"]["status"] == "INVALID"
    assert r["curated"]["text"] == "Quale grandezza si misura in newton?"


def test_ai_hint_is_a_help_kind_in_session_and_summary(stack: Stack) -> None:
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    assert stack.hint(h, s["id"]).json()["ai"]["status"] == "OK"
    ev = {"eventId": str(uuid.uuid4()), "seq": 1, "type": "HELP_OPENED", "stepId": "dati", "kind": "AI_HINT",
          "at": s["startedAt"]}
    out = stack.api.post(f"/v1/sessions/{s['id']}/events", headers=h, json={"events": [ev]}).json()
    assert out["session"]["visibleHelp"] == {"stepId": "dati", "kind": "AI_HINT"}
    items = {i["id"]: i for i in stack.api.get(f"/v1/sessions/{s['id']}/summary-items", headers=h).json()}
    assert "Indizio dal tuo materiale" in items["helps"]["text"]


def test_hint_request_validation(stack: Stack) -> None:
    h = stack.login()
    s = stack.session(h)
    r = stack.hint(h, s["id"], "inesistente")
    assert r.status_code == 422
    other = stack.login("profilo-b")
    assert stack.hint(other, s["id"]).status_code == 404
    rid = str(uuid.uuid4())
    stack.hint(h, s["id"], "dati", rid)
    s2 = stack.session(stack.login("profilo-b"))
    # Stesso requestId su una sessione diversa (di un'altra famiglia): nessuna fuga della risposta.
    r = stack.hint(other, s2["id"], "dati", rid)
    assert r.status_code == 409 and "Quale grandezza" not in r.text
