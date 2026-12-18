"""Import da catalogo: C2, C3, C4/T02 a livello API, C6, S1-02, GET senza effetti, L03, L04."""

from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from .conftest import CASE_A, CASE_A2, CASE_B, SYN, Stack, new_key, owner_query


def confirm(stack: Stack, headers: dict, draft: dict, key: str | None = None):
    return stack.api.post(f"/v1/drafts/{draft['id']}/confirm",
                          headers={**headers, "Idempotency-Key": key or new_key(), "If-Match": f'"{draft["version"]}"'})


def counts(stack: Stack) -> dict:
    q = lambda sql: owner_query(stack.owner_dsn, sql)[0][0]  # noqa: E731
    return {
        "sources": q("SELECT count(*) FROM ingest.source"),
        "drafts": q("SELECT count(*) FROM ingest.draft"),
        "commitments": q("SELECT count(*) FROM app.commitment"),
        "jobs": q("SELECT count(*) FROM ingest.import_job"),
    }


def test_catalog_lists_opaque_ids(stack: Stack) -> None:
    items = stack.api.get("/v1/catalog").json()
    assert [i["caseId"] for i in items] == [CASE_A, CASE_A2, CASE_B]
    assert [i["label"] for i in items] == ["Esempio A", "Esempio A bis", "Esempio B"]
    img = stack.api.get(items[0]["imageUrl"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert "verifica" in stack.api.get(items[0]["transcriptUrl"]).text
    assert stack.api.get("/v1/catalog/case_zzzz/image").status_code == 404


def test_c2_c3_c4_t02_single_exam_after_reimport(stack: Stack) -> None:
    h = stack.login()
    r = stack.start_import(h)
    assert r.status_code == 202 and r.json()["status"] == "QUEUED"
    view = stack.drain(h, r.json()["id"])
    # C2: due bozze, zero impegni
    assert view["status"] == "READY"
    exam, hw = view["drafts"]
    assert exam["fields"]["kind"] == "EXAM" and exam["fields"]["due"]["date"] == "2026-12-15"
    assert exam["fields"]["pages"] == {"from": 125, "to": 148}
    assert hw["fields"]["due"] == {"kind": "UNKNOWN"} and hw["issues"] == ["MISSING_DUE_DATE"]
    assert hw["fields"]["exercises"] == ["31", "32"] and hw["toClarify"] is True
    assert exam["sources"]["due"]["evidence"][0]["quote"] == "Martedì 15 dicembre 2026"
    assert stack.api.get("/v1/commitments", headers=h).json() == []

    # C3: correzione del titolo e conferma della sola verifica
    p = stack.api.patch(f"/v1/drafts/{exam['id']}", json={"title": "Dinamica da ripassare"},
                        headers={**h, "If-Match": f'"{exam["version"]}"'})
    assert p.status_code == 200 and p.json()["provenance"]["title"] == "USER"
    exam = p.json()
    key = new_key()
    first, second = confirm(stack, h, exam, key), confirm(stack, h, exam, key)  # doppio tocco, stessa chiave
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["commitment"]["title"] == "Dinamica da ripassare"

    # C4: reimport dello stesso esempio e ricaricamento
    again = stack.start_import(h)
    assert again.status_code == 200 and again.json()["preexisting"] is True
    assert again.json()["id"] == view["id"]
    reloaded = stack.api.get(f"/v1/imports/{view['id']}", headers=h).json()
    statuses = sorted(d["status"] for d in reloaded["drafts"])
    assert statuses == ["CONFIRMED", "TO_CONFIRM"]
    assert reloaded["drafts"][0]["fields"]["title"] == "Dinamica da ripassare"
    assert reloaded["drafts"][1]["fields"]["due"] == {"kind": "UNKNOWN"}  # gli esercizi non ereditano il 15/12
    assert counts(stack) == {"sources": 1, "drafts": 2, "commitments": 1, "jobs": 1}
    commitments = stack.api.get("/v1/commitments", headers=h).json()
    assert len(commitments) == 1 and commitments[0]["title"] == "Dinamica da ripassare"
    to_clarify = stack.api.get("/v1/drafts?view=to_clarify", headers=h).json()
    assert [d["fields"]["exercises"] for d in to_clarify] == [["31", "32"]]


def test_get_status_has_no_side_effects(stack: Stack) -> None:
    h = stack.login()
    imp = stack.start_import(h).json()
    for _ in range(5):
        v = stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()
        assert v["status"] == "QUEUED" and v["attempts"] == 0
    assert stack.adapter.calls == 0
    view = stack.drain(h, imp["id"])
    calls = stack.adapter.calls
    for _ in range(5):
        assert stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()["drafts"] == view["drafts"]
    assert stack.adapter.calls == calls == 1


def test_c6_unknown_and_altered_samples_rejected_before_ai(stack: Stack, make_stack, tmp_path: Path) -> None:
    altered = tmp_path / "synthetic"
    shutil.copytree(SYN, altered)
    data = bytearray((altered / "B.png").read_bytes())
    data[len(data) // 2] ^= 0x01
    (altered / "B.png").write_bytes(bytes(data))
    s2 = make_stack(synthetic_dir=altered)
    h = s2.login()
    for client, case in ((stack.api, "case_ffff"), (s2.api, CASE_B), (stack.api, "../A.png")):
        r = client.post("/v1/imports", json={"caseId": case}, headers={**h, "Idempotency-Key": new_key()})
        assert r.status_code == 422, r.text
        assert r.json()["code"] in ("UNKNOWN_CASE", "CASE_INTEGRITY_FAILED")
    assert stack.queue_counts() == (0, 0)
    assert counts(stack)["jobs"] == 0 and counts(stack)["sources"] == 0
    assert stack.adapter.calls == 0
    assert stack.ai.get("/internal/v1/stats", headers=stack.worker.headers).json()["extract_calls"] == 0
    # L04: anche l'immagine alterata viene rifiutata
    assert s2.api.get(f"/v1/catalog/{CASE_B}/image").status_code == 410


def test_s1_02_concurrent_imports_create_one_job(stack: Stack) -> None:
    h = stack.login()

    def go(_: int):
        with TestClient(stack.api.app) as c:
            return c.post("/v1/imports", json={"caseId": CASE_A}, headers={**h, "Idempotency-Key": new_key()})

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(go, range(10)))
    assert all(r.status_code == 202 for r in results), [r.text for r in results if r.status_code != 202]
    assert len({r.json()["id"] for r in results}) == 1
    assert counts(stack)["jobs"] == 1
    assert stack.queue_counts() == (1, 0)


def test_s1_02_new_job_after_cancel_is_linked(stack: Stack) -> None:
    h = stack.login()
    first = stack.start_import(h).json()
    assert stack.api.delete(f"/v1/imports/{first['id']}", headers=h).json()["status"] == "CANCELLED"
    assert stack.api.delete(f"/v1/imports/{first['id']}", headers=h).status_code == 200  # idempotente
    second = stack.start_import(h)
    assert second.status_code == 202
    assert second.json()["id"] != first["id"] and second.json()["previousJobId"] == first["id"]
    view = stack.drain(h, second.json()["id"])
    assert view["status"] == "READY"
    assert stack.api.delete(f"/v1/imports/{view['id']}", headers=h).json()["code"] == "JOB_ALREADY_READY"


def test_idempotency_key_rules(stack: Stack) -> None:
    h = stack.login()
    key = new_key()
    a = stack.start_import(h, CASE_A, key=key)
    b = stack.start_import(h, CASE_A, key=key)
    assert a.status_code == b.status_code == 202 and a.json()["id"] == b.json()["id"]
    c = stack.start_import(h, CASE_B, key=key)
    assert c.status_code == 409 and c.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    r = stack.api.post("/v1/imports", json={"caseId": CASE_A}, headers=h)
    assert r.status_code == 400 and r.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
