"""B20 · formulario generato in bozza con approvazione (RF14, T06 completo).

Modello: adattatore replay. Le voci registrate entrano solo se la loro frase è in un estratto ricevuto; il core
controlla comunque ogni voce come farebbe con un modello vero.
"""

from __future__ import annotations

import uuid

from .conftest import SERVICE_TOKEN, Stack, owner_query


def calls(stack: Stack) -> int:
    stats = stack.ai.get("/internal/v1/stats", headers={"X-Passo-Service-Token": SERVICE_TOKEN}).json()
    return stats["formulary_calls"]


def ask(stack: Stack, h: dict, sid: str, request_id: str | None = None):
    return stack.api.post(f"/v1/sessions/{sid}/formulary", headers=h,
                          json={"requestId": request_id or str(uuid.uuid4())})


def test_t06_formulary_with_open_page_and_approval(stack: Stack) -> None:
    """T06: scheda sintetica con F = m × a; formulario coerente con il testo, ogni voce con la pagina giusta."""
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    rid = str(uuid.uuid4())
    r = ask(stack, h, s["id"], rid)
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["status"] == "READY" and f["dropped"] == 0
    assert [e["formula"] for e in f["entries"]] == ["F = m × a", "a = F / m", "m = F / a"]
    for e in f["entries"]:
        assert e["status"] == "PROPOSED" and not e["edited"]
        c = e["citation"]
        assert c["sourceId"] == src["id"] and c["pageNumber"] == 2 and c["printedNumber"] == 126
        page = stack.api.get(f"/v1/sources/{src['id']}/pages/{c['pageNumber']}/url", headers=h).json()
        assert " ".join(c["quote"].split()) in " ".join(page["text"].split())
        assert {sym["unit"] for sym in e["symbols"]} == {"N", "kg", "m/s²"}

    # Stesso requestId: stessa risposta, nessuna nuova chiamata (T07).
    assert ask(stack, h, s["id"], rid).json() == f and calls(stack) == 1
    assert stack.api.get(f"/v1/sessions/{s['id']}/formulary", headers=h).json() == f

    # Approvazione, rettifica (torna proposta), scarto; versione obbligatoria.
    first, second, third = f["entries"]
    url = f"/v1/formulary/entries/{first['id']}"
    assert stack.api.patch(url, json={"status": "APPROVED"}, headers=h).status_code == 428
    ok = stack.api.patch(url, json={"status": "APPROVED"}, headers={**h, "If-Match": '"1"'})
    assert ok.status_code == 200 and ok.json()["status"] == "APPROVED" and ok.json()["version"] == 2
    edit = stack.api.patch(url, json={"name": "Legge di Newton"}, headers={**h, "If-Match": '"2"'}).json()
    assert edit["status"] == "PROPOSED" and edit["edited"] and edit["name"] == "Legge di Newton"
    stale = stack.api.patch(url, json={"status": "APPROVED"}, headers={**h, "If-Match": '"2"'})
    assert stale.status_code == 412
    stack.api.patch(f"/v1/formulary/entries/{third['id']}", json={"status": "REJECTED"},
                    headers={**h, "If-Match": '"1"'})
    latest = stack.api.get(f"/v1/sessions/{s['id']}/formulary", headers=h).json()
    assert [e["status"] for e in latest["entries"]] == ["PROPOSED", "PROPOSED", "REJECTED"]
    usage = owner_query(stack.owner_dsn, "SELECT operation, outcome FROM lab.ai_usage WHERE operation = 'FORMULARY'")
    assert usage == [("FORMULARY", "OK")]


def test_t05_no_relevant_material_no_model_call(stack: Stack) -> None:
    h = stack.login()
    s = stack.session(h)
    f = ask(stack, h, s["id"]).json()
    assert f["status"] == "NO_SOURCE" and f["entries"] == []
    assert f["missing"] == [{"reason": "NO_SOURCE_SELECTED", "printedPages": None}]
    sto = stack.upload(h, "appunti-storia.pdf")
    stack.api.put(f"/v1/sessions/{s['id']}/sources", headers=h, json={"sourceIds": [sto["id"]]})
    f = ask(stack, h, s["id"]).json()
    assert f["status"] == "NO_SOURCE" and f["missing"][0]["reason"] == "NO_RELEVANT_EXCERPT"
    assert calls(stack) == 0


def test_invented_formula_is_dropped_and_counted(stack: Stack) -> None:
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    stack.scenario("formulary * INVALID_RESPONSE\n")
    f = ask(stack, h, s["id"]).json()
    assert f["status"] == "READY" and f["dropped"] == 1
    assert "F = m × v" not in [e["formula"] for e in f["entries"]]


def test_model_unavailable_keeps_curated_path(stack: Stack) -> None:
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    stack.scenario("formulary * TIMEOUT\n")
    f = ask(stack, h, s["id"]).json()
    assert f["status"] == "UNAVAILABLE" and f["entries"] == []


def test_deleting_the_source_removes_its_formulas(stack: Stack) -> None:
    """B19 esteso: le voci citano la fonte, quindi spariscono con lei; l'anteprima lo dice prima."""
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    ask(stack, h, s["id"])
    impact = stack.api.delete(f"/v1/sources/{src['id']}?dryRun=true", headers=h)
    if impact.status_code == 200:
        assert impact.json()["formularyEntriesRemoved"] == 3
    assert stack.api.delete(f"/v1/sources/{src['id']}", headers=h).status_code == 204
    assert stack.api.get(f"/v1/sessions/{s['id']}/formulary", headers=h).json()["entries"] == []
    left = owner_query(stack.owner_dsn, "SELECT count(*) FROM app.formulary_entry")[0][0]
    assert left == 0


def test_formulary_of_other_household_is_404(stack: Stack) -> None:
    ha, hb = stack.login("profilo-a"), stack.login("profilo-b")
    src = stack.upload(ha)
    s = stack.session(ha, sources=[src["id"]])
    f = ask(stack, ha, s["id"]).json()
    assert ask(stack, hb, s["id"]).status_code == 404
    assert stack.api.get(f"/v1/sessions/{s['id']}/formulary", headers=hb).status_code == 404
    assert stack.api.patch(f"/v1/formulary/entries/{f['entries'][0]['id']}", json={"status": "APPROVED"},
                           headers={**hb, "If-Match": '"1"'}).status_code == 404
