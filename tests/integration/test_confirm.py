"""S1-06 conferma, rinvio e ordine dei controlli; S1-07 lato server (If-Match)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from .conftest import Stack, new_key, owner_query


def ready_drafts(stack: Stack, h: dict) -> tuple[dict, dict]:
    imp = stack.start_import(h).json()
    view = stack.drain(h, imp["id"])
    return view["drafts"][0], view["drafts"][1]


def post(stack: Stack, h: dict, draft: dict, op: str, key: str | None = None, version: int | None = None):
    headers = {**h, "Idempotency-Key": key or new_key()}
    if version is not None or op == "confirm":
        headers["If-Match"] = f'"{draft["version"] if version is None else version}"'
    return stack.api.post(f"/v1/drafts/{draft['id']}/{op}", headers=headers)


def test_unknown_due_cannot_be_confirmed(stack: Stack) -> None:
    h = stack.login()
    _, hw = ready_drafts(stack, h)
    r = post(stack, h, hw, "confirm")
    assert r.status_code == 422 and r.json()["code"] == "DUE_TO_CLARIFY"
    assert stack.api.get("/v1/commitments", headers=h).json() == []
    d = post(stack, h, hw, "defer")
    assert d.status_code == 200 and d.json()["deferred"] is True and d.json()["toClarify"] is True


def test_none_due_can_be_confirmed(stack: Stack) -> None:
    h = stack.login()
    _, hw = ready_drafts(stack, h)
    p = stack.api.patch(f"/v1/drafts/{hw['id']}", json={"due": {"kind": "NONE"}},
                        headers={**h, "If-Match": str(hw["version"])})
    c = post(stack, h, p.json(), "confirm")
    assert c.status_code == 200 and c.json()["commitment"]["due"] == {"kind": "NONE"}


def test_double_tap_50ms_same_key_one_commitment(stack: Stack) -> None:
    h = stack.login()
    exam, _ = ready_drafts(stack, h)
    key = new_key()

    def tap(_: int):
        with TestClient(stack.api.app) as c:
            return c.post(f"/v1/drafts/{exam['id']}/confirm",
                          headers={**h, "Idempotency-Key": key, "If-Match": str(exam["version"])})

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = pool.map(tap, range(2))
    assert r1.status_code == r2.status_code == 200
    assert r1.json() == r2.json()
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.commitment")[0][0] == 1


def test_stale_tab_with_new_key(stack: Stack) -> None:
    h = stack.login()
    exam, _ = ready_drafts(stack, h)
    stale = dict(exam)
    p = stack.api.patch(f"/v1/drafts/{exam['id']}", json={"title": "Dinamica da ripassare"},
                        headers={**h, "If-Match": str(exam["version"])})
    # Scheda vecchia: versione superata -> 412
    r = post(stack, h, stale, "confirm")
    assert r.status_code == 412 and r.json()["code"] == "VERSION_MISMATCH" and r.json()["currentVersion"] == 2
    ok = post(stack, h, p.json(), "confirm")
    assert ok.status_code == 200
    # Bozza già confermata, chiave nuova -> 409 con l'id dell'impegno (lo stato prima della versione)
    again = post(stack, h, stale, "confirm")
    assert again.status_code == 409 and again.json()["code"] == "DRAFT_ALREADY_DECIDED"
    assert again.json()["commitmentId"] == ok.json()["commitment"]["id"]


def test_missing_fields_and_if_match_rules(stack: Stack) -> None:
    h = stack.login()
    d = stack.api.post("/v1/drafts", json={"fields": {"kind": "HOMEWORK"}},
                       headers={**h, "Idempotency-Key": new_key()}).json()
    r = post(stack, h, d, "confirm")
    assert r.status_code == 422 and r.json()["code"] == "MISSING_FIELDS"
    assert r.json()["fields"] == ["subject", "title", "due"]
    r = stack.api.patch(f"/v1/drafts/{d['id']}", json={"title": "x"}, headers=h)
    assert r.status_code == 428
    r = stack.api.patch(f"/v1/drafts/{d['id']}", json={"title": "x"}, headers={**h, "If-Match": "99"})
    assert r.status_code == 412
    r = stack.api.post(f"/v1/drafts/{d['id']}/confirm", headers={**h, "Idempotency-Key": new_key()})
    assert r.status_code == 428


def test_discard_creates_no_commitment(stack: Stack) -> None:
    h = stack.login()
    exam, hw = ready_drafts(stack, h)
    assert post(stack, h, hw, "discard").json()["status"] == "DISCARDED"
    assert post(stack, h, hw, "defer").status_code == 409
    assert stack.api.get("/v1/commitments", headers=h).json() == []


def test_noop_patch_keeps_version(stack: Stack) -> None:
    h = stack.login()
    exam, _ = ready_drafts(stack, h)
    r = stack.api.patch(f"/v1/drafts/{exam['id']}", json={"title": exam["fields"]["title"]},
                        headers={**h, "If-Match": str(exam["version"])})
    assert r.json()["version"] == exam["version"]
