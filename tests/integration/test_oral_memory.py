"""CR-004 O8 · memoria tra le prove, «Ripasso veloce», ripasso in agenda e condivisione (OR22-OR24), e la migrazione
di tutta la CR-004 in un colpo solo su un database con dati."""

# ruff: noqa: F811  (le fixture importate hanno il nome del parametro)
from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import date, timedelta

import httpx
import psycopg
from fastapi.testclient import TestClient

from passo_core import oral_memory, oral_share
from passo_core.app import create_public_app

from .conftest import PROFILE_A, Stack, new_key, owner_query
from .test_book_session import accepted_plan, confirmed
from .test_learning import alembic, old_stack  # noqa: F401  (old_stack è una fixture)
from .test_oral_compare import AZIO, C1, Compare, cmp  # noqa: F401  (cmp è una fixture)
from .test_oral_materials import Ai
from .test_oral_questions import FILIPPI, answer, compare_turn, declare, hint, nxt, ok, post, question

PHRASE = "Ieri ti è servito un indizio. Oggi hai ricostruito la battaglia di Filippi da solo."
FILIPPO, TITOLO = "aug-filippi", "aug-titolo"


def day1(cmp: Compare, *, contest_title: bool = False) -> str:
    """Il giorno 1 della CR: due punti spiegati, Filippi con un indizio, il titolo a metà. Poi si chiude."""
    sid = cmp.prepared(f"{C1} {AZIO}")
    cmp.results(sid)
    q = question(ok(nxt(cmp, sid, concept=FILIPPO)))
    v = ok(hint(cmp, q["turnId"], FILIPPO))
    ok(declare(cmp, q["turnId"], v["hints"][0]["id"], used="YES"))
    v = compare_turn(cmp, sid, answer(cmp, sid, q["turnId"], FILIPPI))
    if contest_title:
        eid = next(r["id"] for r in v["comparison"]["results"] if r["conceptId"] == TITOLO)
        ok(cmp.api.put(f"/v1/oral/sessions/{sid}/evidence/{eid}/contest", headers=cmp.h,
                       json={"contested": True, "note": "NOTA-PRIVATA l'ho detto"}))
    concepts = ["aug-triumvirato", FILIPPO, "aug-azio", TITOLO]
    ok(post(cmp, f"sessions/{sid}/finish", {"keepText": False, "keepResults": concepts}))
    return sid


def back(cmp: Compare, days: int = 1) -> None:
    """Sposta indietro le date dei dati sintetici."""
    with psycopg.connect(cmp.stack.owner_dsn) as conn:
        conn.execute("UPDATE app.oral_result SET day = day - %s, created_at = created_at - make_interval(days => %s)",
                     (days, days))


def memory(cmp: Compare) -> dict:
    return ok(cmp.api.get(f"/v1/profiles/{PROFILE_A}/oral-memory", headers=cmp.h))


def quick(cmp: Compare, sid: str | None = None):
    return cmp.api.post("/v1/oral/quick", headers=cmp.h, json={"id": sid or str(uuid.uuid4()), "profileId": PROFILE_A})


def count(cmp: Compare, table: str) -> int:
    return owner_query(cmp.stack.owner_dsn, f"SELECT count(*) FROM {table}")[0][0]  # noqa: S608


def test_or22_quick_review_uses_another_variant_and_says_only_what_is_documented(cmp: Compare) -> None:
    day1(cmp)
    m = memory(cmp)
    assert {p["conceptId"] for p in m["points"]} == {FILIPPO, TITOLO}  # ciò che è detto da soli non si ripassa
    today = oral_memory.today()
    assert all(p["due"] == (today + timedelta(days=1)).isoformat() and not p["dueNow"] for p in m["points"])
    assert m["quick"] == [] and quick(cmp).status_code == 409  # dal giorno dopo
    back(cmp)
    assert len(memory(cmp)["quick"]) == 2 and memory(cmp)["quickSubject"] == "Storia"

    sid = str(uuid.uuid4())
    v = ok(quick(cmp, sid))
    assert v["mode"] == "QUICK" and v["grid"]["state"] == "CONFIRMED" and v["memoryNotes"] == []
    assert {c["id"] for c in v["grid"]["concepts"]} == {FILIPPO, TITOLO}
    assert ok(quick(cmp, sid))["revision"] == v["revision"]  # invio ripetuto: la stessa prova
    seen = {}
    for _ in range(3):
        v = ok(nxt(cmp, sid))
        q = question(v)
        if q is None:
            break
        seen[q["conceptId"]] = q["text"]
        if q["conceptId"] == FILIPPO:
            v = compare_turn(cmp, sid, answer(cmp, sid, q["turnId"], FILIPPI))
            got = next(r for r in v["comparison"]["results"] if r["conceptId"] == FILIPPO)
            assert (got["status"], got["autonomy"], got["followUp"]) == ("EXPOSED", "ALONE", False)
            assert v["memoryNotes"] == [{"conceptId": FILIPPO, "text": PHRASE}]
        else:
            ok(post(cmp, f"turns/{q['turnId']}/skip"))  # ci si può fermare: il punto resta aperto
    assert seen[FILIPPO] == "Chi si affrontò a Filippi e con quale esito?"  # non quella di ieri
    assert set(seen) == {FILIPPO, TITOLO} and question(ok(nxt(cmp, sid))) is None
    ok(post(cmp, f"sessions/{sid}/finish", {"keepText": False, "keepResults": [FILIPPO]}))
    points = {p["conceptId"]: p for p in memory(cmp)["points"]}
    assert points[TITOLO]["why"] == "Mancava una parte."
    assert points[FILIPPO]["due"] == (today + timedelta(days=3)).isoformat()


def test_or22_deleting_recomputes_and_contested_never_promotes(cmp: Compare) -> None:
    sid = day1(cmp, contest_title=True)
    assert {p["conceptId"] for p in memory(cmp)["points"]} == {FILIPPO}
    assert cmp.api.delete(f"/v1/oral/sessions/{sid}", headers=cmp.h).status_code == 204
    assert memory(cmp)["points"] == [] and count(cmp, "app.oral_result") == 0


def test_review_never_past_the_exam_and_no_skill_changes(cmp: Compare) -> None:
    before = count(cmp, "app.skill_check")
    learning = cmp.api.get(f"/v1/profiles/{PROFILE_A}/learning", headers=cmp.h).json()
    day1(cmp)
    back(cmp, 5)
    exam = oral_memory.today() + timedelta(days=1)
    r = cmp.api.post("/v1/commitments", headers=cmp.h | {"Idempotency-Key": new_key()}, json={
        "kind": "EXAM", "variant": "ORAL", "subject": "storia", "title": "Interrogazione",
        "due": {"kind": "KNOWN", "date": exam.isoformat()}})
    assert r.status_code == 201, r.text
    assert all(date.fromisoformat(p["due"]) <= exam - timedelta(days=1) for p in memory(cmp)["points"])
    assert count(cmp, "app.skill_check") == before
    assert cmp.api.get(f"/v1/profiles/{PROFILE_A}/learning", headers=cmp.h).json() == learning


def preview(cmp: Compare, sid: str):
    return cmp.api.get(f"/v1/oral/sessions/{sid}/review-preview", headers=cmp.h)


def confirm_review(cmp: Compare, sid: str, day: str, rid: str | None = None, minutes: int = 10):
    return cmp.api.post("/v1/oral/reviews", headers=cmp.h,
                        json={"id": rid or str(uuid.uuid4()), "sessionId": sid, "day": day, "minutes": minutes})


def plans(cmp: Compare) -> list:
    return owner_query(cmp.stack.owner_dsn, "SELECT p.id, p.status, p.version, b.seq, b.label, b.start_time "
                       "FROM app.plan p JOIN app.plan_block b ON b.plan_id = p.id ORDER BY p.id, b.seq")


def test_or23_one_commitment_one_block_and_the_plan_stays(cmp: Compare) -> None:
    stack = cmp.stack
    other = confirmed(stack, cmp.h, "Matematica", pages={"from": 142, "to": 142}, exercises=["31"])
    accepted_plan(stack, cmp.h, [other])
    sid = day1(cmp)
    before = plans(cmp), count(cmp, "app.commitment")
    p = ok(preview(cmp, sid))
    assert p["subject"] == "Storia" and p["title"].startswith("Ripasso a voce: ") and p["minutes"] == 10
    assert p["day"] == (oral_memory.today() + timedelta(days=1)).isoformat() and p["existing"] is None
    assert (plans(cmp), count(cmp, "app.commitment")) == before  # l'anteprima (e l'annulla) non scrivono
    assert confirm_review(cmp, sid, "2020-01-01").status_code == 422
    assert confirm_review(cmp, sid, p["day"], minutes=60).status_code == 422  # un solo blocco
    rid = str(uuid.uuid4())
    first = confirm_review(cmp, sid, p["day"], rid)
    assert first.status_code == 201 and first.json()["existing"] is False, first.text
    again = confirm_review(cmp, sid, p["day"], rid)
    assert again.status_code == 200 and again.json()["commitmentId"] == first.json()["commitmentId"]
    other_id = confirm_review(cmp, sid, p["day"])
    assert other_id.status_code == 200 and other_id.json()["existing"] is True
    assert count(cmp, "app.commitment") == before[1] + 1 and plans(cmp) == before[0]
    assert ok(preview(cmp, sid))["existing"]["commitmentId"] == first.json()["commitmentId"]

    cid, day = first.json()["commitmentId"], p["day"]
    base = f"/v1/profiles/{PROFILE_A}/plans"
    shown = ok(cmp.api.get(f"{base}/{day}", headers=cmp.h))
    candidate = next(c for c in shown["candidates"] if c["commitmentId"] == cid)
    assert candidate["suggestedMinutes"] == 10 and candidate["deadline"] == day
    today = ok(cmp.api.get(f"{base}/{oral_memory.today().isoformat()}", headers=cmp.h))
    assert all(c["commitmentId"] != cid for c in today["candidates"])  # prima del suo giorno non si propone
    made = cmp.api.post(f"{base}/{day}/preview", headers=cmp.h,
                        json={"items": [{"commitmentId": cid, "minutes": 10}]})
    if made.status_code != 200:  # nessuna disponibilità quel giorno: si aggiunge una fascia
        assert made.json()["code"] == "NO_AVAILABILITY", made.text
        availability = ok(cmp.api.get(f"/v1/profiles/{PROFILE_A}/availability", headers=cmp.h))
        slots = [*availability["slots"], {"onDate": day, "weekday": None, "start": "15:00", "end": "17:00",
                                          "kind": "AVAILABLE"}]
        ok(cmp.api.put(f"/v1/profiles/{PROFILE_A}/availability", json={"slots": slots},
                       headers=cmp.h | {"If-Match": str(availability["version"])}))
        made = cmp.api.post(f"{base}/{day}/preview", headers=cmp.h,
                            json={"items": [{"commitmentId": cid, "minutes": 10}]})
    assert made.status_code == 200, made.text
    assert [b["commitmentId"] for b in made.json()["blocks"] if b["type"] == "WORK"] == [cid]
    assert made.json()["issues"] == []


def draft(sid: str, *concepts: str, **extra) -> dict:
    return {"sessionId": sid, "audience": "FAMILY", "conceptIds": list(concepts) or [FILIPPO], **extra}


def test_or24_share_preview_revoke_expiry_and_no_private_content(cmp: Compare, db) -> None:
    sid = day1(cmp, contest_title=True)
    assert cmp.api.post("/v1/oral/shares/preview", headers=cmp.h, json=draft(sid, TITOLO)).status_code == 422
    seen = ok(cmp.api.post("/v1/oral/shares/preview", headers=cmp.h, json=draft(sid, FILIPPO, "aug-azio")))
    assert [i["title"] for i in seen["items"]] == ["La battaglia di Filippi", "La battaglia di Azio"]
    assert count(cmp, "app.oral_share") == 0  # l'anteprima non scrive
    share_id = str(uuid.uuid4())
    body = draft(sid, FILIPPO, "aug-azio", id=share_id)
    made = cmp.api.post("/v1/oral/shares", headers=cmp.h, json=body)
    assert made.status_code == 201 and made.json()["snapshot"] == seen, made.text
    assert cmp.api.post("/v1/oral/shares", headers=cmp.h, json=body).status_code == 200
    got = cmp.api.get(f"/v1/oral/shares/{share_id}", headers=cmp.h)
    assert got.status_code == 200 and "no-store" in got.headers["cache-control"]
    stored = owner_query(cmp.stack.owner_dsn, "SELECT snapshot::text FROM app.oral_share")[0][0]
    for private in ("NOTA-PRIVATA", "sconfissero", "Bruto", "Il titolo di Augusto", "contest"):
        assert private not in got.text and private not in stored, private
    days = date.fromisoformat(made.json()["expiresAt"][:10]) - date.fromisoformat(made.json()["createdAt"][:10])
    assert days.days == 7
    assert ok(cmp.api.put(f"/v1/oral/shares/{share_id}/expiry", headers=cmp.h, json={"days": 2}))["expiresAt"] \
        < made.json()["expiresAt"]

    # Un'altra famiglia: 404, e niente cambia.
    other = cmp.stack.login("profilo-b")
    assert cmp.api.get(f"/v1/oral/shares/{share_id}", headers=other).status_code == 404
    assert cmp.api.put(f"/v1/oral/shares/{share_id}/revoke", headers=other).status_code == 404
    assert cmp.api.post("/v1/oral/shares", headers=other, json=body | {"id": str(uuid.uuid4())}).status_code == 404

    for path, payload in (("oral/reviews", {"id": str(uuid.uuid4()), "sessionId": sid, "day": "2030-01-01",
                                            "minutes": 10}),
                          ("oral/shares/preview", draft(sid)),
                          ("oral/quick", {"id": str(uuid.uuid4()), "profileId": PROFILE_A})):
        assert cmp.api.post(f"/v1/{path}", headers=other, json=payload).status_code == 404, path

    ok(cmp.api.put(f"/v1/oral/shares/{share_id}/revoke", headers=cmp.h))
    gone = cmp.api.get(f"/v1/oral/shares/{share_id}", headers=cmp.h)
    assert gone.status_code == 410 and "Filippi" not in gone.text
    assert owner_query(cmp.stack.owner_dsn, "SELECT snapshot FROM app.oral_share") == [(None,)]
    assert cmp.api.post("/v1/oral/shares", headers=cmp.h, json=body).status_code == 410

    # Scadenza: alla lettura il contenuto si cancella; lo sweeper fa lo stesso senza che nessuno legga.
    second, third = str(uuid.uuid4()), str(uuid.uuid4())
    for i in (second, third):
        assert cmp.api.post("/v1/oral/shares", headers=cmp.h, json=draft(sid, id=i)).status_code == 201
    with psycopg.connect(cmp.stack.owner_dsn) as conn:
        conn.execute("UPDATE app.oral_share SET expires_at = now() - interval '1 minute' WHERE snapshot IS NOT NULL")
    assert cmp.api.get(f"/v1/oral/shares/{second}", headers=cmp.h).status_code == 410
    assert owner_query(cmp.stack.owner_dsn, "SELECT snapshot FROM app.oral_share WHERE id = %s", (second,)) == [(None,)]
    assert oral_share.sweep(db) == 1
    assert owner_query(cmp.stack.owner_dsn, "SELECT count(*) FROM app.oral_share WHERE snapshot IS NOT NULL") == [(0,)]
    assert ok(cmp.api.get(f"/v1/profiles/{PROFILE_A}/oral-shares", headers=cmp.h)) == []

    # Eliminare la prova elimina le condivisioni.
    assert cmp.api.delete(f"/v1/oral/sessions/{sid}", headers=cmp.h).status_code == 204
    assert count(cmp, "app.oral_share") == 0


def test_erase_removes_memory_agenda_and_shares(cmp: Compare) -> None:
    from .test_documents import fresh

    sid = day1(cmp)
    assert confirm_review(cmp, sid, ok(preview(cmp, sid))["day"]).status_code == 201
    assert cmp.api.post("/v1/oral/shares", headers=cmp.h, json=draft(sid, id=str(uuid.uuid4()))).status_code == 201
    assert cmp.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "ELIMINA"}).status_code == 200
    for table in ("oral_result", "oral_agenda", "oral_share"):
        assert count(cmp, f"app.{table}") == 0, table


# --- migrazione -------------------------------------------------------------------------------------------------------


def everything(dsn: str) -> dict[str, list]:
    """Ogni riga che c'era alla 0018."""
    with psycopg.connect(dsn) as conn:
        tables = [t for (t,) in conn.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname IN "
            "('app', 'ingest', 'search', 'lab') AND tablename NOT LIKE 'oral\\_%' ORDER BY 1")]
        return {t: sorted(str(r) for (r,) in conn.execute(f"SELECT jsonb_strip_nulls(to_jsonb(t)) FROM {t} t"))  # noqa: S608
                for t in tables}


def test_cr004_from_0018_to_head_in_one_step_and_back_with_data(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn, h = old_stack, old_stack.owner_dsn, old_stack.login()
    alembic(dsn, "upgrade", "0018_training")
    db = stack.api.app.state.db
    api = TestClient(create_public_app(replace(stack.settings, stt_url=""), db,
                                       ai=httpx.Client(transport=httpx.MockTransport(Ai(stack)), base_url="http://ai")))
    homework = confirmed(stack, h, "Matematica", pages={"from": 142, "to": 142}, exercises=["31"])
    accepted_plan(stack, h, [homework])
    before = everything(dsn)
    assert before["app.commitment"] and before["app.plan_block"]

    def state() -> tuple:
        config = api.get("/v1/oral/config", headers=h)
        return config.status_code, api.get("/v1/agenda", headers=h).status_code, \
            api.get(f"/v1/profiles/{PROFILE_A}/plans/2026-12-14", headers=h).status_code

    assert state() == (404, 200, 200)  # codice nuovo, database alla 0018: la funzione è spenta, il resto va
    alembic(dsn, "upgrade", "head")
    assert everything(dsn) == before and state() == (200, 200, 200)
    config = api.get("/v1/oral/config", headers=h).json()
    assert config["memory"] and config["mapTool"] and config["review"]
    sid = str(uuid.uuid4())
    assert api.post("/v1/oral/sessions", headers=h,
                    json={"id": sid, "profileId": PROFILE_A, "subject": "Storia", "mode": "ASK"}).status_code == 201
    assert api.put(f"/v1/profiles/{PROFILE_A}/oral-settings", headers=h, json={"mapAllowed": True}).status_code == 200
    with psycopg.connect(dsn) as conn:  # dati nelle tabelle nuove e un ripasso veloce aperto
        conn.execute("UPDATE app.oral_session SET mode = 'QUICK' WHERE id = %s", (sid,))

    alembic(dsn, "downgrade", "0018_training")
    assert everything(dsn) == before and state() == (404, 200, 200)
    assert owner_query(dsn, "SELECT count(*) FROM pg_tables WHERE tablename LIKE 'oral\\_%%'") == [(0,)]
    erase = owner_query(dsn, "SELECT pg_get_functiondef('app.erase_household_data'::regproc)")[0][0]
    assert "oral_" not in erase
    alembic(dsn, "upgrade", "head")
    assert everything(dsn) == before and state() == (200, 200, 200)
    assert owner_query(dsn, "SELECT version_num FROM alembic_version") == [("0025_oral_memory",)]


def test_without_0025_the_new_functions_are_off(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn, h = old_stack, old_stack.owner_dsn, old_stack.login()
    alembic(dsn, "upgrade", "0024_oral_map")
    db = stack.api.app.state.db
    api = TestClient(create_public_app(replace(stack.settings, stt_url=""), db,
                                       ai=httpx.Client(transport=httpx.MockTransport(Ai(stack)), base_url="http://ai")))
    assert api.get("/v1/oral/config", headers=h).json()["memory"] is False
    sid, any_id = str(uuid.uuid4()), str(uuid.uuid4())
    assert api.post("/v1/oral/sessions", headers=h,
                    json={"id": sid, "profileId": PROFILE_A, "subject": "Storia"}).status_code == 201
    share = {"sessionId": sid, "audience": "FAMILY", "conceptIds": ["aug-azio"]}
    for method, path, body in (
            ("GET", f"profiles/{PROFILE_A}/oral-memory", None), ("GET", f"profiles/{PROFILE_A}/oral-shares", None),
            ("POST", "oral/quick", {"id": any_id, "profileId": PROFILE_A}),
            ("GET", f"oral/sessions/{sid}/review-preview", None),
            ("POST", "oral/reviews", {"id": any_id, "sessionId": sid, "day": "2030-01-01", "minutes": 10}),
            ("POST", "oral/shares/preview", share), ("POST", "oral/shares", share | {"id": any_id}),
            ("GET", f"oral/shares/{any_id}", None), ("PUT", f"oral/shares/{any_id}/revoke", None),
            ("PUT", f"oral/shares/{any_id}/expiry", {"days": 1})):
        r = api.request(method, f"/v1/{path}", headers=h, json=body)
        assert r.status_code == 404, (path, r.status_code, r.text)
    assert api.get(f"/v1/oral/sessions/{sid}", headers=h).status_code == 200
    assert api.post(f"/v1/oral/sessions/{sid}/finish", headers=h,
                    json={"keepText": False, "keepResults": []}).status_code == 200
    assert api.get(f"/v1/profiles/{PROFILE_A}/plans/2026-12-14", headers=h).status_code == 200
    assert oral_share.sweep(db) == 0
    assert json.dumps(api.get("/v1/oral/config", headers=h).json()["modes"]) == '["LISTEN", "COACH", "ASK"]'
