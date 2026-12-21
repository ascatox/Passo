"""B11, B12 · API dei piani: T03 e T03b end-to-end, conferma esplicita, rifiuto, proposte superate, isolamento."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .conftest import PROFILE_A, PROFILE_B, Stack, new_key, owner_query

DAY = "2026-12-17"  # giovedì
BASE = f"/v1/profiles/{PROFILE_A}/plans/{DAY}"


def commitment(stack: Stack, h: dict, kind: str, subject: str, due: dict | None = None) -> str:
    fields = {"kind": kind, "subject": subject, "title": f"{subject} di prova", "due": due or {"kind": "NONE"}}
    d = stack.api.post("/v1/drafts", json={"fields": fields}, headers={**h, "Idempotency-Key": new_key()}).json()
    r = stack.api.post(f"/v1/drafts/{d['id']}/confirm",
                       headers={**h, "Idempotency-Key": new_key(), "If-Match": str(d["version"])})
    assert r.status_code == 200, r.text
    return r.json()["commitment"]["id"]


def availability(stack: Stack, h: dict, slots: list[dict]) -> None:
    url = f"/v1/profiles/{PROFILE_A}/availability"
    v = stack.api.get(url, headers=h).json()["version"]
    r = stack.api.put(url, json={"slots": slots}, headers={**h, "If-Match": str(v)})
    assert r.status_code == 200, r.text


def post(stack: Stack, h: dict, path: str, body: dict | None = None, key: str | None = None):
    return stack.api.post(path, json=body, headers={**h, "Idempotency-Key": key or new_key()})


def rows(plan: dict) -> list[tuple]:
    return [(b["start"][:5], b["end"][:5], b["type"], b["label"], b["state"]) for b in plan["blocks"]]


def t03(stack: Stack, h: dict, unavailable: bool = False) -> tuple[dict, dict[str, str]]:
    ids = {s: commitment(stack, h, "STUDY", s) for s in ("Matematica", "Fisica", "Storia")}
    end = "17:00" if unavailable else "16:30"
    slots = [{"weekday": 4, "start": "15:00", "end": end, "kind": "AVAILABLE"}]
    if unavailable:
        slots.append({"weekday": 4, "start": "16:20", "end": "16:35", "kind": "UNAVAILABLE"})
    availability(stack, h, slots)
    body = {"items": [{"commitmentId": ids["Matematica"], "minutes": 25, "splittable": False},
                      {"commitmentId": ids["Fisica"], "minutes": 25, "splittable": False},
                      {"commitmentId": ids["Storia"], "minutes": 20, "splittable": True}],
            "pinned": [{"label": "Inglese", "start": "16:35", "end": "16:50"}] if unavailable else []}
    r = post(stack, h, f"{BASE}/proposals", body)
    assert r.status_code == 201, r.text
    return r.json(), ids


def done(stack: Stack, h: dict, plan: dict, seq: int, start: str, end: str) -> dict:
    r = stack.api.patch(f"/v1/plans/{plan['id']}/blocks/{seq}", json={"state": "DONE", "actualStart": start,
                                                                       "actualEnd": end},
                        headers={**h, "If-Match": str(plan["version"])})
    assert r.status_code == 200, r.text
    return r.json()


def test_t03_proposal_accept_progress_replan_accept(stack: Stack) -> None:
    h = stack.login()
    proposal, ids = t03(stack, h)
    assert proposal["status"] == "PROPOSED" and proposal["kind"] == "DAY" and proposal["basedOnId"] is None
    assert rows(proposal) == [
        ("15:00", "15:25", "WORK", "Matematica", "PENDING"), ("15:25", "15:30", "BREAK", None, "PENDING"),
        ("15:30", "15:55", "WORK", "Fisica", "PENDING"), ("15:55", "16:00", "BREAK", None, "PENDING"),
        ("16:00", "16:20", "WORK", "Storia", "PENDING"), ("16:20", "16:30", "MARGIN", None, "PENDING")]
    day = stack.api.get(BASE, headers=h).json()
    assert day["active"] is None and day["proposal"]["id"] == proposal["id"]  # nessun piano senza conferma
    assert {c["subject"] for c in day["candidates"]} == {"Matematica", "Fisica", "Storia"}

    active = post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()
    assert active["status"] == "ACTIVE" and active["decidedAt"]
    plan = done(stack, h, active, 1, "15:00", "15:25")
    plan = done(stack, h, plan, 3, "15:30", "16:15")  # Fisica dura 20 minuti in più
    assert [b["state"] for b in plan["blocks"]][:4] == ["DONE", "DONE", "DONE", "PENDING"]  # pausa prima: fatta

    r = post(stack, h, f"{BASE}/replan", {"now": "16:15"})
    assert r.status_code == 201, r.text
    rp = r.json()
    assert rp["kind"] == "REPLAN" and rp["basedOnId"] == plan["id"]
    assert rows(rp) == [
        ("15:00", "15:25", "WORK", "Matematica", "DONE"), ("15:25", "15:30", "BREAK", None, "DONE"),
        ("15:30", "16:15", "WORK", "Fisica", "DONE"), ("16:15", "16:20", "BREAK", None, "PENDING"),
        ("16:20", "16:30", "WORK", "Storia", "PENDING")]
    # Storia senza scadenza: proposta per il primo giorno con tempo libero, il giovedì dopo (disponibilità settimanale).
    assert [(c["commitmentId"], c["minutes"], c["suggestedDay"]) for c in rp["carry"]] == [
        (ids["Storia"], 10, "2026-12-24")]
    assert rp["marginConsumed"] == 10
    assert {c["type"] for c in rp["changes"]} == {"SHORTENED", "BREAKS", "MARGIN_CONSUMED"}
    # Nessun cambio senza conferma: il piano attivo è ancora quello di prima.
    assert stack.api.get(BASE, headers=h).json()["active"]["blocks"][4]["start"] == "16:00:00"

    accepted = post(stack, h, f"/v1/plans/{rp['id']}/accept").json()
    assert accepted["status"] == "ACTIVE" and rows(accepted) == rows(rp)
    statuses = owner_query(stack.owner_dsn, "SELECT status FROM app.plan ORDER BY created_at")
    assert [s[0] for s in statuses] == ["SUPERSEDED", "ACTIVE"]


def test_t03b_replan_with_unavailable_and_pinned(stack: Stack) -> None:
    h = stack.login()
    proposal, ids = t03(stack, h, unavailable=True)
    assert rows(proposal)[4:] == [("16:00", "16:20", "WORK", "Storia", "PENDING"),
                                  ("16:20", "16:35", "UNAVAILABLE", None, "PENDING"),
                                  ("16:35", "16:50", "PINNED", "Inglese", "PENDING"),
                                  ("16:50", "17:00", "MARGIN", None, "PENDING")]
    plan = post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()
    plan = done(stack, h, plan, 1, "15:00", "15:25")
    plan = done(stack, h, plan, 3, "15:30", "16:15")
    rp = post(stack, h, f"{BASE}/replan", {"now": "16:15"}).json()
    assert rows(rp)[3:] == [("16:15", "16:20", "BREAK", None, "PENDING"),
                            ("16:20", "16:35", "UNAVAILABLE", None, "PENDING"),
                            ("16:35", "16:50", "PINNED", "Inglese", "PENDING"),
                            ("16:50", "16:55", "BREAK", None, "PENDING"),
                            ("16:55", "17:00", "WORK", "Storia", "PENDING")]
    assert [(c["commitmentId"], c["minutes"]) for c in rp["carry"]] == [(ids["Storia"], 15)]
    assert rp["pinned"] == [{"label": "Inglese", "start": "16:35:00", "end": "16:50:00"}]


def test_reject_keeps_active_plan_and_reorder_is_a_new_proposal(stack: Stack) -> None:
    h = stack.login()
    proposal, ids = t03(stack, h)
    active = post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()
    # Riordino: Storia prima di tutto, ordine scelto dallo studente.
    body = {"order": "AS_GIVEN", "items": [{"commitmentId": ids["Storia"], "minutes": 20},
                                           {"commitmentId": ids["Matematica"], "minutes": 25, "splittable": False},
                                           {"commitmentId": ids["Fisica"], "minutes": 25, "splittable": False}]}
    p2 = post(stack, h, f"{BASE}/proposals", body).json()
    assert [b["label"] for b in p2["blocks"] if b["type"] == "WORK"] == ["Storia", "Matematica", "Fisica"]
    assert {b["reason"] for b in p2["blocks"] if b["type"] == "WORK"} == {"USER_ORDER"}
    assert p2["basedOnId"] == active["id"] and {c["type"] for c in p2["changes"]} >= {"MOVED"}
    # Una nuova proposta sostituisce quella aperta.
    p3 = post(stack, h, f"{BASE}/proposals", {**body, "order": "AUTO"}).json()
    r = post(stack, h, f"/v1/plans/{p2['id']}/accept")
    assert r.status_code == 409 and r.json()["code"] == "PLAN_ALREADY_DECIDED"
    rejected = post(stack, h, f"/v1/plans/{p3['id']}/reject").json()
    assert rejected["status"] == "REJECTED"
    day = stack.api.get(BASE, headers=h).json()
    assert day["active"]["id"] == active["id"] and day["proposal"] is None
    assert post(stack, h, f"/v1/plans/{p3['id']}/accept").json()["code"] == "PLAN_ALREADY_DECIDED"


def test_replan_proposal_goes_stale_when_progress_changes(stack: Stack) -> None:
    h = stack.login()
    proposal, _ = t03(stack, h)
    plan = post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()
    plan = done(stack, h, plan, 1, "15:00", "15:30")
    rp = post(stack, h, f"{BASE}/replan", {"now": "15:30"}).json()
    done(stack, h, plan, 3, "15:35", "16:00")  # lo stato effettivo cambia dopo la proposta
    r = post(stack, h, f"/v1/plans/{rp['id']}/accept")
    assert r.status_code == 409 and r.json()["code"] == "PLAN_STALE"
    stale = stack.api.patch(f"/v1/plans/{plan['id']}/blocks/5", json={"state": "SKIPPED"},
                            headers={**h, "If-Match": str(plan["version"])})
    assert stale.status_code == 412


def test_plan_validation_and_errors(stack: Stack) -> None:
    h = stack.login()
    cid = commitment(stack, h, "STUDY", "Storia")
    item = {"commitmentId": cid, "minutes": 20}
    r = post(stack, h, f"{BASE}/proposals", {"items": [item]})
    assert r.status_code == 422 and r.json()["code"] == "NO_AVAILABILITY"  # nessuna disponibilità presunta
    availability(stack, h, [{"weekday": 4, "start": "15:00", "end": "17:00", "kind": "AVAILABLE"}])
    for body in ({"items": []}, {"items": [{**item, "minutes": 7}]}, {"items": [{**item, "minutes": 0}]},
                 {"items": [item, item]},
                 {"items": [item], "pinned": [{"label": "x", "start": "16:00", "end": "15:00"}]},
                 {"items": [item], "pinned": [{"label": "x", "start": "16:02", "end": "16:30"}]},
                 {"items": [item], "pinned": [{"label": " ", "start": "16:00", "end": "16:30"}]}):
        r = post(stack, h, f"{BASE}/proposals", body)
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED", (body, r.text)
    r = post(stack, h, f"{BASE}/proposals", {"items": [item], "pinned": [
        {"label": "a", "start": "15:00", "end": "15:30"}, {"label": "b", "start": "15:15", "end": "15:45"}]})
    assert r.status_code == 422 and r.json()["code"] == "PINNED_OVERLAP"
    r = post(stack, h, f"{BASE}/replan", {"now": "16:00"})
    assert r.status_code == 409 and r.json()["code"] == "NO_ACTIVE_PLAN"
    unknown = {"items": [{"commitmentId": "00000000-0000-4000-8000-00000000dead", "minutes": 20}]}
    assert post(stack, h, f"{BASE}/proposals", unknown).status_code == 404
    proposal = post(stack, h, f"{BASE}/proposals", {"items": [item]}).json()
    r = stack.api.patch(f"/v1/plans/{proposal['id']}/blocks/1", json={"state": "DONE", "actualEnd": "15:20"},
                        headers={**h, "If-Match": "1"})
    assert r.status_code == 409 and r.json()["code"] == "PLAN_NOT_ACTIVE"
    active = post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()
    r = stack.api.patch(f"/v1/plans/{active['id']}/blocks/1", json={"state": "DONE"},
                        headers={**h, "If-Match": "1"})
    assert r.status_code == 422 and r.json()["fields"] == ["actualEnd"]
    margin_seq = next(b["seq"] for b in active["blocks"] if b["type"] == "MARGIN")
    r = stack.api.patch(f"/v1/plans/{active['id']}/blocks/{margin_seq}", json={"state": "SKIPPED"},
                        headers={**h, "If-Match": "1"})
    assert r.status_code == 422


def test_idempotent_proposal_and_deadline_from_agenda(stack: Stack) -> None:
    """Stessa chiave: stessa proposta. La scadenza viene dall'agenda (preparazione, giorno prima della consegna)."""
    h = stack.login()
    availability(stack, h, [{"weekday": 4, "start": "15:00", "end": "16:00", "kind": "AVAILABLE"}])
    exam = commitment(stack, h, "EXAM", "Fisica", {"kind": "KNOWN", "date": "2026-12-18"})
    hw = commitment(stack, h, "HOMEWORK", "Latino", {"kind": "KNOWN", "date": "2026-12-21"})
    old = commitment(stack, h, "HOMEWORK", "Storia", {"kind": "KNOWN", "date": "2026-12-16"})
    day = stack.api.get(BASE, headers=h).json()
    cands = {c["commitmentId"]: c for c in day["candidates"]}
    assert old not in cands  # consegna già passata
    assert cands[exam]["deadline"] == "2026-12-17" and cands[exam]["suggestedMinutes"] == 50
    assert cands[hw]["deadline"] == "2026-12-20" and cands[hw]["suggestedMinutes"] == 25
    assert day["availability"] == [{"start": "15:00:00", "end": "16:00:00"}]
    body = {"items": [{"commitmentId": hw, "minutes": 25}, {"commitmentId": exam, "minutes": 50}]}
    key = new_key()
    a, b = post(stack, h, f"{BASE}/proposals", body, key), post(stack, h, f"{BASE}/proposals", body, key)
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    plan = a.json()
    work = [(b_["label"], b_["reason"], b_["deadline"]) for b_ in plan["blocks"] if b_["type"] == "WORK"]
    assert work[0] == ("Fisica", "EARLIEST_DEADLINE", "2026-12-17")  # verifica domani prima del latino
    # 60 minuti, 10 di margine: 50 di fisica non stanno con la pausa, lavoro residuo esplicito.
    assert sum(c["minutes"] for c in plan["carry"]) + sum(
        b_["minutes"] for b_ in plan["blocks"] if b_["type"] == "WORK") == 75
    assert post(stack, h, f"{BASE}/proposals", {**body, "order": "AS_GIVEN"}, key).status_code == 409


def test_concurrent_accepts_leave_one_active_plan(stack: Stack) -> None:
    h = stack.login()
    proposal, _ = t03(stack, h)
    with ThreadPoolExecutor(4) as ex:
        codes = sorted(ex.map(lambda _: post(stack, h, f"/v1/plans/{proposal['id']}/accept").status_code, range(4)))
    assert codes.count(200) >= 1 and set(codes) <= {200, 409}
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.plan WHERE status = 'ACTIVE'")[0][0] == 1


def test_other_household_cannot_see_or_touch_plans(stack: Stack) -> None:
    h = stack.login()
    proposal, ids = t03(stack, h)
    b = stack.login("profilo-b")
    assert stack.api.get(BASE, headers=b).status_code == 404
    assert stack.api.get(f"/v1/plans/{proposal['id']}", headers=b).status_code == 404
    assert post(stack, b, f"/v1/plans/{proposal['id']}/accept").status_code == 404
    # La famiglia 2 non può pianificare impegni della famiglia 1 nel proprio profilo.
    url = f"/v1/profiles/{PROFILE_B}/plans/{DAY}/proposals"
    r = post(stack, b, url, {"items": [{"commitmentId": ids["Storia"], "minutes": 20}]})
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert stack.api.get(f"/v1/profiles/{PROFILE_B}/plans/{DAY}", headers=b).json()["candidates"] == []


def test_ux_i3_preview_writes_nothing_and_matches_the_proposal(stack: Stack) -> None:
    """Piano UX I3: l'anteprima non salva nulla, si ripete identica e coincide con la proposta poi creata."""
    h = stack.login()
    ids = {s: commitment(stack, h, "STUDY", s) for s in ("Matematica", "Fisica", "Storia")}
    body = {"items": [{"commitmentId": ids[s], "minutes": 25, "splittable": True} for s in ids], "pinned": []}
    r = stack.api.post(f"{BASE}/preview", json=body, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "NO_AVAILABILITY"  # «Imposta il tempo di oggi»

    availability(stack, h, [{"weekday": 4, "start": "15:00", "end": "16:00", "kind": "AVAILABLE"}])
    plans = owner_query(stack.owner_dsn, "SELECT count(*) FROM app.plan")[0][0]
    first = stack.api.post(f"{BASE}/preview", json=body, headers=h).json()
    again = stack.api.post(f"{BASE}/preview", json=body, headers=h).json()
    assert first == again
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.plan")[0][0] == plans  # nessuna scrittura
    assert [b["label"] for b in first["blocks"] if b["type"] == "WORK"][0] == "Matematica"
    assert "Storia" in [c["label"] for c in first["carry"]]  # tempo insufficiente: si vede prima della conferma

    proposal = post(stack, h, f"{BASE}/proposals", body).json()
    assert proposal["inputsHash"] == first["inputsHash"]
    assert rows(proposal) == rows(first) and proposal["carry"] == first["carry"]

    b = stack.login("profilo-b")
    assert stack.api.post(f"{BASE}/preview", json=body, headers=b).status_code == 404  # altra famiglia


def test_imp17_exam_preparation_spread_over_previous_days(stack: Stack) -> None:
    """CR-002 IMP17: una verifica di venerdì genera ripasso nei giorni prima, non tutto in un giorno.
    Senza stima un blocco al giorno da lunedì a mercoledì e due giovedì (ripasso finale); con una stima il tempo
    che resta, tolto quello già messo nei piani accettati, si divide per i giorni rimasti."""
    h = stack.login()
    availability(stack, h, [{"weekday": d, "start": "15:00", "end": "17:00", "kind": "AVAILABLE"} for d in range(1, 6)])
    exam = commitment(stack, h, "EXAM", "Fisica", {"kind": "KNOWN", "date": "2026-12-18"})
    plans = f"/v1/profiles/{PROFILE_A}/plans"

    def cand(day: str, cid: str) -> dict:
        return next(c for c in stack.api.get(f"{plans}/{day}", headers=h).json()["candidates"]
                    if c["commitmentId"] == cid)

    block = stack.api.get("/v1/me", headers=h).json()["profiles"][0]["blockMinutes"]
    week = {d: cand(d, exam) for d in ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18")}
    assert [c["suggestedMinutes"] for c in week.values()] == [block, block, block, 2 * block, block]
    assert [c["preparationDaysLeft"] for c in week.values()] == [4, 3, 2, 1, 0]
    assert all(c["deadline"] == "2026-12-17" for c in week.values())

    # Con una stima di 120 minuti: 30 al giorno; dopo un piano accettato lunedì con 30 minuti, ancora 30 al giorno.
    r = stack.api.get(f"/v1/commitments/{exam}", headers=h)
    upd = stack.api.put(f"/v1/commitments/{exam}", headers={**h, "If-Match": r.headers["ETag"]},
                        json={"kind": "EXAM", "variant": "WRITTEN", "subject": "Fisica", "title": "Fisica di prova",
                              "due": {"kind": "KNOWN", "date": "2026-12-18"}, "estimateMinutes": 120})
    assert upd.status_code == 200, upd.text
    assert cand("2026-12-14", exam)["suggestedMinutes"] == 30
    proposal = post(stack, h, f"{plans}/2026-12-14/proposals", {"items": [{"commitmentId": exam, "minutes": 30}]})
    assert proposal.status_code == 201, proposal.text
    assert post(stack, h, f"/v1/plans/{proposal.json()['id']}/accept").status_code == 200
    assert cand("2026-12-15", exam)["suggestedMinutes"] == 30  # (120 − 30) / 3
    assert cand("2026-12-17", exam)["suggestedMinutes"] == 90  # ultimo giorno: tutto quel che resta


def test_ux_i5_skipped_block_recovered_only_on_request(stack: Stack) -> None:
    """Piano UX I5: un blocco saltato resta saltato; «Ripianifica» lo ricolloca dopo l'ora indicata, con cosa cambia."""
    h = stack.login()
    proposal, ids = t03(stack, h)
    plan = post(stack, h, f"/v1/plans/{proposal['id']}/accept").json()
    r = stack.api.patch(f"/v1/plans/{plan['id']}/blocks/1", json={"state": "SKIPPED"},
                        headers={**h, "If-Match": str(plan["version"])})
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["blocks"][0]["state"] == "SKIPPED" and plan["status"] == "ACTIVE"

    plain = post(stack, h, f"{BASE}/replan", {"now": "15:00"}).json()
    assert "Matematica" not in [b["label"] for b in plain["blocks"] if b["type"] == "WORK"]  # comportamento di prima
    rec = post(stack, h, f"{BASE}/replan", {"now": "15:00", "recoverSkipped": True}).json()
    assert [b["label"] for b in rec["blocks"] if b["type"] == "WORK"].count("Matematica") == 1
    assert any(c["type"] == "ADDED" and c["label"] == "Matematica" for c in rec["changes"])
    day = stack.api.get(BASE, headers=h).json()
    assert day["active"]["id"] == plan["id"] and day["active"]["blocks"][0]["state"] == "SKIPPED"  # nulla prima di accettare
