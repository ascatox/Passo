"""B10 · agenda: DueDate tri-stato, preparazione della verifica, simili e conflitti tra fonti (T09)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .conftest import CASE_A, CASE_A2, CASE_B, Stack, new_key, owner_query


def import_ready(stack: Stack, h: dict, case: str) -> list[dict]:
    view = stack.drain(h, stack.start_import(h, case).json()["id"])
    assert view["status"] == "READY"
    return view["drafts"]


def confirm(stack: Stack, h: dict, draft: dict) -> dict:
    r = stack.api.post(f"/v1/drafts/{draft['id']}/confirm",
                       headers={**h, "Idempotency-Key": new_key(), "If-Match": str(draft["version"])})
    assert r.status_code == 200, r.text
    return r.json()["commitment"]


def agenda(stack: Stack, h: dict) -> dict:
    r = stack.api.get("/v1/agenda", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def two_exams(stack: Stack, h: dict) -> tuple[dict, dict]:
    """Esempio A (verifica 15/12) confermato prima, poi Esempio A bis (stessa verifica, 16/12)."""
    first = confirm(stack, h, import_ready(stack, h, CASE_A)[0])
    second = confirm(stack, h, import_ready(stack, h, CASE_A2)[0])
    return first, second


def test_agenda_separates_confirmed_and_to_clarify(stack: Stack) -> None:
    h = stack.login()
    exam, hw = import_ready(stack, h, CASE_A)
    a = agenda(stack, h)
    assert a["items"] == []  # solo gli impegni confermati entrano in agenda (RF03)
    assert [d["id"] for d in a["toClarify"]] == [hw["id"]]  # data da chiarire resta visibile
    assert [d["id"] for d in a["toConfirm"]] == [exam["id"]]
    c = confirm(stack, h, exam)
    a = agenda(stack, h)
    assert [i["commitment"]["id"] for i in a["items"]] == [c["id"]]
    item = a["items"][0]
    assert item["sourceLabel"] == "Esempio A"
    assert item["commitment"]["profileId"] == "00000000-0000-4000-8000-0000000000c1"
    assert item["commitment"]["due"] == {"kind": "KNOWN", "date": "2026-12-15", "time": None}
    assert a["toConfirm"] == [] and [d["id"] for d in a["toClarify"]] == [hw["id"]]


def test_exam_preparation_day_before_and_editable(stack: Stack) -> None:
    """RF03: giorno della verifica distinto dalla preparazione, proposta entro il giorno prima e modificabile."""
    h = stack.login()
    c = confirm(stack, h, import_ready(stack, h, CASE_A)[0])
    prep = agenda(stack, h)["items"][0]["preparation"]
    assert prep == {"deadline": "2026-12-14", "rule": "DAY_BEFORE", "version": 1}
    url = f"/v1/commitments/{c['id']}/preparation"
    r = stack.api.patch(url, json={"deadline": "2026-12-16"}, headers={**h, "If-Match": "1"})
    assert r.status_code == 422 and r.json()["code"] == "PREPARATION_AFTER_DUE"
    assert stack.api.patch(url, json={"deadline": "2026-12-12"}, headers=h).status_code == 428
    r = stack.api.patch(url, json={"deadline": "2026-12-12"}, headers={**h, "If-Match": "1"})
    assert r.status_code == 200 and r.json()["preparation"] == {"deadline": "2026-12-12", "rule": "CUSTOM",
                                                                "version": 2}
    r = stack.api.patch(url, json={"deadline": "2026-12-13"}, headers={**h, "If-Match": "1"})
    assert r.status_code == 412


def test_homework_with_no_due_has_no_preparation(stack: Stack) -> None:
    h = stack.login()
    _, hw = import_ready(stack, h, CASE_A)
    p = stack.api.patch(f"/v1/drafts/{hw['id']}", json={"due": {"kind": "NONE"}},
                        headers={**h, "If-Match": str(hw["version"])}).json()
    confirm(stack, h, p)
    item = agenda(stack, h)["items"][0]
    assert item["commitment"]["due"] == {"kind": "NONE"} and item["preparation"] is None


def test_t09_similar_exams_from_different_sources_are_never_merged_automatically(stack: Stack) -> None:
    h = stack.login()
    first, second = two_exams(stack, h)
    a = agenda(stack, h)
    assert [i["commitment"]["id"] for i in a["items"]] == [first["id"], second["id"]]
    by_id = {i["commitment"]["id"]: i for i in a["items"]}
    assert by_id[first["id"]]["similar"] == [second["id"]]
    assert by_id[second["id"]]["similar"] == [first["id"]]
    assert by_id[second["id"]]["sourceLabel"] == "Esempio A bis"
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.commitment WHERE status = 'ACTIVE'")[0][0] == 2


def test_t09_same_exam_keeps_confirmed_date_until_explicit_correction(stack: Stack) -> None:
    h = stack.login()
    first, second = two_exams(stack, h)
    # L'utente indica lo stesso impegno partendo dal secondo: resta comunque il primo confermato.
    r = stack.api.post(f"/v1/commitments/{second['id']}/same-as", json={"otherId": first["id"]},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kept"]["commitment"]["id"] == first["id"]
    conflict = body["conflict"]
    assert conflict["status"] == "OPEN" and conflict["field"] == "due"
    assert conflict["kept"] == {"kind": "KNOWN", "date": "2026-12-15", "time": None}
    assert conflict["other"] == {"kind": "KNOWN", "date": "2026-12-16", "time": None}
    assert conflict["otherSourceLabel"] == "Esempio A bis"

    # Una sola verifica in agenda, con la data già confermata e il conflitto aperto.
    a = agenda(stack, h)
    assert len(a["items"]) == 1
    only = a["items"][0]
    assert only["commitment"]["due"]["date"] == "2026-12-15" and only["similar"] == []
    assert only["openConflict"]["id"] == conflict["id"]
    merged = {c["id"]: c for c in stack.api.get("/v1/commitments", headers=h).json()}
    assert merged[second["id"]]["status"] == "MERGED"

    # Rettifica esplicita: si usa la data dell'altra fonte; la preparazione segue la regola.
    key = new_key()
    r = stack.api.post(f"/v1/conflicts/{conflict['id']}/resolve", json={"choice": "OTHER"},
                       headers={**h, "Idempotency-Key": key})
    assert r.status_code == 200 and r.json()["status"] == "RESOLVED" and r.json()["resolution"] == "OTHER"
    again = stack.api.post(f"/v1/conflicts/{conflict['id']}/resolve", json={"choice": "OTHER"},
                           headers={**h, "Idempotency-Key": key})
    assert again.status_code == 200 and again.json() == r.json()  # stessa chiave: stessa risposta
    other_key = stack.api.post(f"/v1/conflicts/{conflict['id']}/resolve", json={"choice": "KEEP"},
                               headers={**h, "Idempotency-Key": new_key()})
    assert other_key.status_code == 409 and other_key.json()["code"] == "CONFLICT_ALREADY_RESOLVED"
    only = agenda(stack, h)["items"][0]
    assert only["commitment"]["due"]["date"] == "2026-12-16" and only["openConflict"] is None
    assert only["preparation"]["deadline"] == "2026-12-15"
    assert only["commitment"]["version"] == 2


def test_t09_keep_choice_leaves_date_untouched(stack: Stack) -> None:
    h = stack.login()
    first, second = two_exams(stack, h)
    conflict = stack.api.post(f"/v1/commitments/{first['id']}/same-as", json={"otherId": second["id"]},
                              headers={**h, "Idempotency-Key": new_key()}).json()["conflict"]
    r = stack.api.post(f"/v1/conflicts/{conflict['id']}/resolve", json={"choice": "KEEP"},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 200
    only = agenda(stack, h)["items"][0]
    assert only["commitment"]["due"]["date"] == "2026-12-15" and only["commitment"]["version"] == 1


def test_same_date_merges_without_conflict(stack: Stack) -> None:
    h = stack.login()
    first = confirm(stack, h, import_ready(stack, h, CASE_A)[0])
    drafts = stack.api.post("/v1/drafts", json={"fields": {"kind": "EXAM", "subject": "fisica ", "title": "Dinamica",
                                                           "due": {"kind": "KNOWN", "date": "2026-12-15"}}},
                            headers={**h, "Idempotency-Key": new_key()}).json()
    manual = confirm(stack, h, drafts)
    assert agenda(stack, h)["items"][0]["similar"] == [manual["id"]]  # materia uguale a meno di maiuscole e spazi
    r = stack.api.post(f"/v1/commitments/{first['id']}/same-as", json={"otherId": manual["id"]},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 200 and r.json()["conflict"] is None
    assert len(agenda(stack, h)["items"]) == 1


def test_distinct_pairs_are_not_suggested_again(stack: Stack) -> None:
    h = stack.login()
    first, second = two_exams(stack, h)
    r = stack.api.post(f"/v1/commitments/{second['id']}/distinct", json={"otherId": first["id"]}, headers=h)
    assert r.status_code == 200 and r.json()["similar"] == []
    assert all(i["similar"] == [] for i in agenda(stack, h)["items"])
    assert len(agenda(stack, h)["items"]) == 2


def test_same_as_rejects_not_comparable(stack: Stack) -> None:
    h = stack.login()
    exam = confirm(stack, h, import_ready(stack, h, CASE_A)[0])
    other = confirm(stack, h, import_ready(stack, h, CASE_B)[0])  # verifica di un altro argomento: ammessa
    hw = stack.api.post("/v1/drafts", json={"fields": {"kind": "HOMEWORK", "subject": "Fisica", "title": "Es.",
                                                       "due": {"kind": "NONE"}}},
                        headers={**h, "Idempotency-Key": new_key()}).json()
    hw_c = confirm(stack, h, hw)
    for a, b in ((exam["id"], exam["id"]), (exam["id"], hw_c["id"])):
        r = stack.api.post(f"/v1/commitments/{a}/same-as", json={"otherId": b},
                           headers={**h, "Idempotency-Key": new_key()})
        assert r.status_code == 422 and r.json()["code"] == "COMMITMENTS_NOT_COMPARABLE"
    # Esempio B è simile (stessa materia e tipo) ma l'utente decide: nessuna fusione senza richiesta.
    assert {i["commitment"]["id"] for i in agenda(stack, h)["items"]} == {exam["id"], other["id"], hw_c["id"]}
    # Dopo una fusione, l'impegno fuso non è più confrontabile.
    stack.api.post(f"/v1/commitments/{exam['id']}/same-as", json={"otherId": other["id"]},
                   headers={**h, "Idempotency-Key": new_key()})
    r = stack.api.post(f"/v1/commitments/{other['id']}/same-as", json={"otherId": exam["id"]},
                       headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 422


def test_concurrent_same_as_creates_one_conflict(stack: Stack) -> None:
    h = stack.login()
    first, second = two_exams(stack, h)

    def go(pair: tuple[str, str]):
        return stack.api.post(f"/v1/commitments/{pair[0]}/same-as", json={"otherId": pair[1]},
                              headers={**h, "Idempotency-Key": new_key()}).status_code

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(go, [(first["id"], second["id"]), (second["id"], first["id"])] * 2))
    assert codes.count(200) == 1 and set(codes) <= {200, 409, 422}
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.conflict")[0][0] == 1
    assert len(agenda(stack, h)["items"]) == 1
