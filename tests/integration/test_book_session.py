"""Piano UX I4 · «Inizia apre il lavoro giusto»: percorso sul libro dai dati confermati dell'impegno del blocco."""

from __future__ import annotations

from .conftest import PROFILE_A, Stack, new_key
from .test_planning import BASE, availability, post
from .test_study_flow import Clock, send


def confirmed(stack: Stack, h: dict, subject: str, **fields) -> str:
    data = {"kind": "HOMEWORK", "subject": subject, "title": f"Compiti di {subject.lower()}",
            "due": {"kind": "KNOWN", "date": "2026-12-18"}, **fields}
    d = stack.api.post("/v1/drafts", json={"fields": data}, headers={**h, "Idempotency-Key": new_key()}).json()
    r = stack.api.post(f"/v1/drafts/{d['id']}/confirm",
                       headers={**h, "Idempotency-Key": new_key(), "If-Match": str(d["version"])})
    assert r.status_code == 200, r.text
    return r.json()["commitment"]["id"]


def accepted_plan(stack: Stack, h: dict, ids: list[str]) -> dict:
    availability(stack, h, [{"weekday": 4, "start": "15:00", "end": "17:00", "kind": "AVAILABLE"}])
    body = {"items": [{"commitmentId": i, "minutes": 25, "splittable": False} for i in ids]}
    proposal = post(stack, h, f"{BASE}/proposals", body).json()
    return post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()


def block_of(plan: dict, commitment_id: str) -> int:
    return next(b["seq"] for b in plan["blocks"] if b["commitmentId"] == commitment_id)


def begin(stack: Stack, h: dict, plan: dict, seq: int, exercise: str | None = None):
    body = {"profileId": PROFILE_A, "planId": plan["id"], "blockSeq": seq, "localTime": "15:00",
            **({"exerciseId": exercise} if exercise else {})}
    return stack.api.post("/v1/sessions", json=body, headers={**h, "Idempotency-Key": new_key()})


def test_ux07_book_path_from_confirmed_data_never_a_catalog_guess(stack: Stack) -> None:
    h = stack.login()
    mat = confirmed(stack, h, "Matematica", pages={"from": 142, "to": 142}, exercises=["31", "32"])
    sto = confirmed(stack, h, "Storia")
    fis = confirmed(stack, h, "Fisica")  # nel catalogo ci sono esercizi di fisica: la materia non basta
    plan = accepted_plan(stack, h, [mat, sto, fis])

    r = begin(stack, h, plan, block_of(plan, mat))
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["exerciseId"] == f"libro-{mat}" and s["blockLabel"] == "Matematica"
    assert [(x["id"], x["title"], x["prompt"]) for x in s["book"]["steps"]] == [
        ("es-1", "Esercizio 31", "Apri il libro a pagina 142 e cerca l'esercizio 31."),
        ("es-2", "Esercizio 32", "Ora l'esercizio 32, sempre a pagina 142.")]
    assert s["book"]["steps"][0]["helps"] == {}
    # «Fatto» sul primo passaggio non completa il compito.
    c = Clock(s)
    s = send(stack, h, s["id"], [c.ev("STEP_DONE", stepId="es-1")])["session"]
    assert s["state"] == "ACTIVE" and s["currentStepId"] == "es-2"
    day = stack.api.get(BASE, headers=h).json()
    assert next(b for b in day["active"]["blocks"] if b["commitmentId"] == mat)["state"] == "IN_PROGRESS"
    # Nessun contenuto curato inventato per il libro.
    r = stack.api.post(f"/v1/sessions/{s['id']}/help", json={"requestId": new_key(), "stepId": "es-2"}, headers=h)
    assert r.status_code == 422
    s = send(stack, h, s["id"], [c.ev("STEP_DONE", stepId="es-2")])["session"]
    assert s["state"] == "COMPLETED"
    items = stack.api.get(f"/v1/sessions/{s['id']}/summary-items", headers=h)
    if items.status_code == 200:
        assert "«Esercizio 31», «Esercizio 32»" in items.text

    # Senza pagine né esercizi: rimanda al materiale della materia, senza riferimenti inventati.
    s = begin(stack, h, plan, block_of(plan, sto)).json()
    assert [x["prompt"] for x in s["book"]["steps"]] == ["Apri il materiale di Storia: «Compiti di storia»."]
    send(stack, h, s["id"], [Clock(s).ev("FINISH")])

    # Fisica: anche con esercizi di fisica nel catalogo, si parte dal libro; il catalogo resta una scelta esplicita.
    s = begin(stack, h, plan, block_of(plan, fis)).json()
    assert s["book"] is not None and s["exerciseId"] == f"libro-{fis}"
    r = begin(stack, h, plan, block_of(plan, fis), "fis-newton-01")
    assert r.status_code == 201, r.text  # percorso sul libro mai usato: lascia il posto all'esercizio scelto
    assert r.json()["book"] is None and r.json()["exerciseId"] == "fis-newton-01"
    assert stack.api.get(f"/v1/sessions/{s['id']}", headers=h).status_code == 404
    open_ = stack.api.get(f"/v1/profiles/{PROFILE_A}/sessions?open=true", headers=h).json()
    assert [x["id"] for x in open_] == [r.json()["id"]]  # una sola sessione aperta


def test_book_session_in_progress_is_not_replaced(stack: Stack) -> None:
    h = stack.login()
    fis = confirmed(stack, h, "Fisica", pages={"from": 30, "to": 31})
    plan = accepted_plan(stack, h, [fis])
    s = begin(stack, h, plan, block_of(plan, fis)).json()
    assert s["book"]["steps"][0]["prompt"] == "Apri il libro alle pagine 30–31: «Compiti di fisica»."
    send(stack, h, s["id"], [Clock(s).ev("PAUSE", reason="USER")])
    r = begin(stack, h, plan, block_of(plan, fis), "fis-newton-01")
    assert r.status_code == 409 and r.json()["code"] == "SESSION_OPEN"
    r = stack.api.post("/v1/sessions", json={"profileId": PROFILE_A}, headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code in (409, 422)  # il libro parte solo da un blocco del piano
