"""CR-004 O5 · domande e indizi (OR13-OR15): una domanda per turno, mai parole del tutor nel confronto, richieste
ripetibili, indizi con richiesta, apertura e uso separati, salto senza errore, migrazione."""

# ruff: noqa: F811  (le fixture importate hanno il nome del parametro)
from __future__ import annotations

import json
import uuid
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from passo_core.app import create_public_app

from .conftest import PROFILE_A, ROOT, Stack, owner_query
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_oral_compare import AZIO, C1, Compare, cmp  # noqa: F401  (cmp è una fixture)
from .test_oral_materials import Ai

FILIPPI = "Nel 42 a.C. Antonio e Ottaviano sconfissero Bruto e Cassio."
TITLE = "Nel 27 a.C. il Senato diede a Ottaviano il titolo di Augusto."


def post(cmp: Compare, path: str, body: dict | None = None):
    return cmp.api.post(f"/v1/oral/{path}", headers=cmp.h, json=body)


def nxt(cmp: Compare, sid: str, request_id: str | None = None, concept: str | None = None):
    return post(cmp, f"sessions/{sid}/next", {"requestId": request_id or str(uuid.uuid4()), "conceptId": concept})


def ok(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def question(view: dict) -> dict:
    return view["quiz"]["question"]


def answer(cmp: Compare, sid: str, question_turn: str, text: str) -> str:
    tid = str(uuid.uuid4())
    r = post(cmp, f"sessions/{sid}/turns", {"id": tid, "questionTurnId": question_turn})
    assert r.status_code == 201, r.text
    cmp.write(tid, text)
    return tid


def compare_turn(cmp: Compare, sid: str, tid: str) -> dict:
    v = cmp.get(sid)
    turn = next(t for t in v["turns"] if t["id"] == tid)
    return ok(post(cmp, f"sessions/{sid}/compare", {
        "requestId": str(uuid.uuid4()), "gridRevision": v["grid"]["revision"],
        "turns": [{"turnId": tid, "revision": turn["revision"]}]}))


def hint(cmp: Compare, turn: str, concept: str, request_id: str | None = None):
    return post(cmp, f"turns/{turn}/hints", {"requestId": request_id or str(uuid.uuid4()), "conceptId": concept})


def declare(cmp: Compare, turn: str, hint_id: str, **body):
    return cmp.api.put(f"/v1/oral/turns/{turn}/hints/{hint_id}", headers=cmp.h, json=body)


def results(view: dict) -> dict[tuple[str, bool], dict]:
    return {(r["conceptId"], r["followUp"]): r for r in view["comparison"]["results"]}


def started(cmp: Compare, text: str) -> str:
    """Giorno 1: pagine 1 e 2, risposta libera confermata e confrontata."""
    sid = cmp.prepared(text)
    cmp.results(sid)
    return sid


def asking(cmp: Compare) -> str:
    """Una prova «Interrogami» con il materiale confermato e nessuna risposta."""
    sid = str(uuid.uuid4())
    r = post(cmp, "sessions", {"id": sid, "profileId": PROFILE_A, "subject": "Storia", "mode": "ASK"})
    assert r.status_code == 201, r.text
    assert cmp.materials(sid, [(cmp.upload(), [1, 2])]).status_code == 200
    v = cmp.propose(sid).json()
    assert cmp.confirm(sid, v["grid"]["revision"]).status_code == 200
    return sid


def test_or13_after_filippi_is_missing_it_is_asked_and_the_next_waits_for_a_confirmed_answer(cmp: Compare) -> None:
    sid = started(cmp, C1 + " " + AZIO)
    rid = str(uuid.uuid4())
    v = ok(nxt(cmp, sid, rid))
    q = question(v)
    assert q["text"] == "Che cosa avvenne a Filippi?" and q["conceptId"] == "aug-filippi" and q["canSkip"]
    assert q["why"] == "Te lo chiedo perché non ne hai ancora parlato."
    tutor = [t for t in v["turns"] if t["role"] == "TUTOR"]
    assert len(tutor) == 1 and tutor[0]["segments"] == [] and tutor[0]["question"] == q["text"]
    # La stessa richiesta, o un'altra mentre la domanda aspetta: nessuna domanda in più.
    assert len(ok(nxt(cmp, sid, rid))["turns"]) == len(v["turns"])
    assert len(ok(nxt(cmp, sid))["turns"]) == len(v["turns"])
    assert nxt(cmp, sid, rid, "aug-azio").status_code == 409
    # Una domanda non si scrive né si conferma.
    r = cmp.api.put(f"/v1/oral/turns/{q['turnId']}/text", headers=cmp.h, json={"revision": 1, "manual": "x"})
    assert r.status_code == 409 and r.json()["code"] == "ORAL_QUESTION"
    assert post(cmp, f"turns/{q['turnId']}/confirm", {"revision": 1}).status_code == 409

    tid = str(uuid.uuid4())
    assert post(cmp, f"sessions/{sid}/turns", {"id": tid, "questionTurnId": q["turnId"]}).status_code == 201
    r = nxt(cmp, sid)
    assert r.status_code == 409 and r.json()["code"] == "ORAL_TURN_OPEN"  # prima si conferma
    assert post(cmp, f"sessions/{sid}/turns", {"id": tid, "questionTurnId": q["turnId"]}).status_code == 201
    cmp.write(tid, FILIPPI)
    compare_turn(cmp, sid, tid)
    q2 = question(ok(nxt(cmp, sid)))
    assert q2["conceptId"] == "aug-titolo" and q2["text"].startswith("Quale titolo")
    assert "Augusto" not in q2["text"]


def test_the_words_of_the_tutor_never_count_as_the_students(cmp: Compare) -> None:
    sid = started(cmp, C1)
    q = question(ok(nxt(cmp, sid, concept="aug-azio")))
    before = len(cmp.ai.calls)
    tid = answer(cmp, sid, q["turnId"], "Non lo so.")
    v = compare_turn(cmp, sid, tid)
    sent = cmp.ai.calls[before]
    assert [t["turn_id"] for t in sent["turns"]] == [tid]
    assert [s["text"] for t in sent["turns"] for s in t["segments"]] == ["Non lo so."]
    assert results(v)[("aug-azio", True)]["status"] != "EXPOSED"
    assert results(v)[("aug-azio", True)]["studentQuotes"] == []
    # Un turno del tutor non si può confrontare.
    r = post(cmp, f"sessions/{sid}/compare", {"requestId": str(uuid.uuid4()), "gridRevision": v["grid"]["revision"],
                                               "turns": [{"turnId": q["turnId"], "revision": 1}]})
    assert r.status_code == 404
    # Se lo studente ripete per intero la domanda, la si cita solo dal suo segmento.
    sid = started(cmp, C1)
    q = question(ok(nxt(cmp, sid)))
    before = len(cmp.ai.calls)
    tid = answer(cmp, sid, q["turnId"], q["text"])
    v = compare_turn(cmp, sid, tid)
    segment = next(t for t in v["turns"] if t["id"] == tid)["segments"][0]
    assert [s["segment_id"] for t in cmp.ai.calls[before]["turns"] for s in t["segments"]] == [segment["id"]]
    for row in v["comparison"]["results"]:
        if row["followUp"]:
            assert row["status"] != "EXPOSED" and all(quote in q["text"] for quote in row["studentQuotes"])
            assert row["turnId"] in (None, tid)


def test_or14_demo_day_one_hint_used_answer_completed_with_help(cmp: Compare) -> None:
    sid = started(cmp, C1 + " " + AZIO)
    first = results(cmp.get(sid))
    q = question(ok(nxt(cmp, sid)))
    rid = str(uuid.uuid4())
    v = ok(hint(cmp, q["turnId"], "aug-filippi", rid))
    (h,) = v["hints"]
    assert (h["level"], h["text"], h["reveals"]) == (1, "Pensa a Bruto e Cassio.", "CUE")
    assert h["opened"] is False and h["used"] is None and h["turnId"] == q["turnId"]
    assert len(ok(hint(cmp, q["turnId"], "aug-filippi", rid))["hints"]) == 1  # ripetuta: non sale di livello
    assert hint(cmp, q["turnId"], "aug-azio").status_code == 409  # l'indizio di X non tocca Y
    stored = owner_query(cmp.stack.owner_dsn, "SELECT opened_at IS NULL, used FROM app.oral_hint")[0]
    assert stored == (True, None)
    assert ok(declare(cmp, q["turnId"], h["id"], opened=True))["hints"][0]["opened"] is True
    assert ok(declare(cmp, q["turnId"], h["id"], used="YES"))["hints"][0]["used"] == "YES"
    assert ok(declare(cmp, q["turnId"], h["id"], used="YES"))["hints"][0]["used"] == "YES"
    assert declare(cmp, q["turnId"], str(uuid.uuid4()), used="YES").status_code == 404

    tid = answer(cmp, sid, q["turnId"], FILIPPI)
    v = compare_turn(cmp, sid, tid)
    got = results(v)
    assert got[("aug-filippi", True)]["status"] == "EXPOSED"
    assert got[("aug-filippi", True)]["autonomy"] == "WITH_HINT"
    assert got[("aug-filippi", False)] == first[("aug-filippi", False)]  # l'omissione iniziale resta
    assert got[("aug-titolo", False)]["status"] == "PARTIAL"
    item = next(p for p in v["review"]["good"] if p["conceptId"] == "aug-filippi")
    assert (item["first"], item["after"], item["help"]) == ("NOT_MENTIONED", "EXPOSED", "WITH_HINT")
    assert hint(cmp, q["turnId"], "aug-filippi").status_code == 409  # ormai ha risposto
    assert "Bruto e Cassio" not in json.dumps([c for c in cmp.ai.calls[-1]["turns"] if c["turn_id"] != tid])

    v = ok(post(cmp, f"sessions/{sid}/finish", {"keepText": False, "keepResults": ["aug-filippi", "aug-titolo"]}))
    assert {o["conceptId"]: o["autonomy"] for o in v["outcomes"]} == {"aug-filippi": "WITH_HINT", "aug-titolo": "ALONE"}
    assert v["hints"] == []
    assert owner_query(cmp.stack.owner_dsn, "SELECT count(*) FROM app.oral_hint")[0][0] == 0


def test_hint_levels_in_order_unknown_and_guided(cmp: Compare) -> None:
    sid = started(cmp, C1)
    q = question(ok(nxt(cmp, sid, concept="aug-azio")))
    v = ok(hint(cmp, q["turnId"], "aug-azio"))
    ok(declare(cmp, q["turnId"], v["hints"][0]["id"], opened=True))  # aperto, senza dire se è servito
    tid = answer(cmp, sid, q["turnId"], AZIO)
    v = compare_turn(cmp, sid, tid)
    assert results(v)[("aug-azio", True)]["autonomy"] == "UNKNOWN"
    ok(declare(cmp, q["turnId"], v["hints"][0]["id"], used="NO"))  # si può dire anche dopo
    assert results(cmp.get(sid))[("aug-azio", True)]["autonomy"] == "ALONE"

    q = question(ok(nxt(cmp, sid, concept="aug-azio")))
    levels = [ok(hint(cmp, q["turnId"], "aug-azio"))["hints"][-1] for _ in range(2)]
    assert [(h["level"], h["reveals"]) for h in levels] == [(2, "PARTIAL"), (3, "SOLUTION")]
    r = hint(cmp, q["turnId"], "aug-azio")
    assert r.status_code == 409 and r.json()["code"] == "ORAL_LIMIT"
    tid = answer(cmp, sid, q["turnId"], AZIO)
    v = compare_turn(cmp, sid, tid)
    assert results(v)[("aug-azio", True)]["autonomy"] == "GUIDED"
    assert results(v)[("aug-azio", False)]["autonomy"] is None  # la prima volta non se ne sa niente: non ne ha parlato
    # Due tentativi: si propone di passare oltre, e il punto non torna da solo.
    assert v["quiz"]["moveOn"] is None  # è andato bene
    assert ok(nxt(cmp, sid))["quiz"]["question"]["conceptId"] != "aug-azio"


def test_or15_skipping_is_not_an_error_and_does_not_come_back_at_once(cmp: Compare) -> None:
    sid = started(cmp, C1)
    first = results(cmp.get(sid))
    q = question(ok(nxt(cmp, sid)))
    assert q["conceptId"] == "aug-filippi"
    tid = str(uuid.uuid4())
    assert post(cmp, f"sessions/{sid}/turns", {"id": tid, "questionTurnId": q["turnId"]}).status_code == 201
    v = ok(post(cmp, f"turns/{q['turnId']}/skip"))
    assert question(v) is None and [t["id"] for t in v["turns"] if t["id"] == tid] == []
    assert next(t for t in v["turns"] if t["id"] == q["turnId"])["skipped"] is True
    assert ok(post(cmp, f"turns/{q['turnId']}/skip"))["revision"] == v["revision"]  # ripetuto: niente
    assert results(v) == first  # nessun errore aggiunto
    assert v["review"]["next"]["conceptId"] != "aug-filippi"
    r = post(cmp, f"sessions/{sid}/turns", {"id": str(uuid.uuid4()), "questionTurnId": q["turnId"]})
    assert r.status_code == 409
    assert question(ok(nxt(cmp, sid)))["conceptId"] != "aug-filippi"
    ok(post(cmp, f"sessions/{sid}/finish", {"keepText": False}))


def test_ask_mode_starts_open_and_the_first_answer_is_the_spontaneous_one(cmp: Compare) -> None:
    sid = asking(cmp)
    v = ok(nxt(cmp, sid))
    q = question(v)
    assert q["conceptId"] is None and q["canSkip"] is False and q["text"] == "Raccontami quello che ricordi di Storia."
    assert post(cmp, f"turns/{q['turnId']}/skip").status_code == 409
    assert hint(cmp, q["turnId"], "aug-azio").status_code == 409
    tid = answer(cmp, sid, q["turnId"], C1 + " " + AZIO)
    turn = next(t for t in cmp.get(sid)["turns"] if t["id"] == tid)
    assert turn["conceptId"] is None and turn["questionTurnId"] == q["turnId"]
    r = nxt(cmp, sid)
    assert r.status_code == 409 and r.json()["code"] == "ORAL_COMPARE"  # prima il confronto
    v = ok(cmp.compare(sid))
    assert cmp.ai.calls[-1]["turns"][0]["question"] is None
    assert results(v)[("aug-azio", False)]["status"] == "EXPOSED"
    assert question(ok(nxt(cmp, sid)))["conceptId"] == "aug-filippi"


def test_listen_has_no_hints_and_coach_only_on_request(cmp: Compare) -> None:
    sid = cmp.prepared()
    tid = str(uuid.uuid4())
    post(cmp, f"sessions/{sid}/turns", {"id": tid})
    r = hint(cmp, tid, "aug-azio")
    assert r.status_code == 409 and r.json()["code"] == "ORAL_HINT"
    assert nxt(cmp, sid).status_code == 409  # in «Ascoltami» non comincia Passo
    assert cmp.get(sid)["hints"] == []

    sid = str(uuid.uuid4())
    assert post(cmp, "sessions", {"id": sid, "profileId": PROFILE_A, "subject": "Storia",
                                  "mode": "COACH"}).status_code == 201
    assert cmp.materials(sid, [(cmp.upload(), [1, 2])]).status_code == 200
    v = cmp.propose(sid).json()
    v = cmp.confirm(sid, v["grid"]["revision"]).json()
    labels = {p["conceptId"]: p["label"] for p in v["hintPoints"]}
    assert labels["aug-azio"] == "La battaglia di Azio" and "Augusto" not in labels["aug-titolo"]
    assert v["quiz"]["question"] is None and v["hints"] == []  # in silenzio finché non si chiede
    tid = str(uuid.uuid4())
    post(cmp, f"sessions/{sid}/turns", {"id": tid})
    v = ok(hint(cmp, tid, "aug-azio"))
    assert v["hints"][0]["text"] == "Pensa allo scontro tra Ottaviano e Antonio."
    ok(declare(cmp, tid, v["hints"][0]["id"], used="YES"))
    cmp.write(tid, AZIO)
    assert hint(cmp, tid, "aug-azio").status_code == 409
    v = ok(cmp.compare(sid))
    assert results(v)[("aug-azio", False)]["autonomy"] == "WITH_HINT"
    assert results(v)[("aug-triumvirato", False)]["autonomy"] != "WITH_HINT"  # l'indizio di Azio non tocca altro


def test_migration_0023_and_rollback(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0022_oral_review")
    h, db = stack.login(), stack.api.app.state.db
    api = TestClient(create_public_app(replace(stack.settings, stt_url=""), db,
                                       ai=httpx.Client(transport=httpx.MockTransport(Ai(stack)), base_url="http://ai")))
    sid, tid = str(uuid.uuid4()), str(uuid.uuid4())

    def modes() -> list[str]:
        return api.get("/v1/oral/config", headers=h).json()["modes"]

    # Codice nuovo, database alla 0022: solo «Ascoltami», e il resto va come prima.
    assert modes() == ["LISTEN"]
    body = {"id": sid, "profileId": PROFILE_A, "subject": "Storia"}
    assert api.post("/v1/oral/sessions", headers=h, json=body | {"mode": "ASK"}).status_code == 422
    assert api.post("/v1/oral/sessions", headers=h, json=body).status_code == 201
    assert api.post(f"/v1/oral/sessions/{sid}/turns", headers=h, json={"id": tid}).status_code == 201
    for method, path, payload in (
            ("POST", f"sessions/{sid}/next", {"requestId": str(uuid.uuid4())}),
            ("POST", f"turns/{tid}/skip", None),
            ("POST", f"turns/{tid}/hints", {"requestId": str(uuid.uuid4()), "conceptId": "aug-azio"}),
            ("PUT", f"turns/{tid}/hints/{uuid.uuid4()}", {"used": "YES"})):
        assert api.request(method, f"/v1/oral/{path}", headers=h, json=payload).status_code == 404, path
    assert api.post(f"/v1/oral/sessions/{sid}/turns", headers=h,
                    json={"id": str(uuid.uuid4()), "questionTurnId": str(uuid.uuid4())}).status_code == 404
    v = api.get(f"/v1/oral/sessions/{sid}", headers=h).json()
    assert v["quiz"] is None and v["hints"] == [] and v["turns"][0]["skipped"] is False
    before = rows(dsn)

    def unchanged() -> bool:
        now = rows(dsn)
        return {k: now[k] for k in before} == before

    alembic(dsn, "upgrade", "head")
    assert unchanged() and modes() == ["LISTEN", "COACH", "ASK"]
    assert api.post("/v1/oral/sessions", headers=h,
                    json=body | {"id": str(uuid.uuid4()), "mode": "ASK"}).status_code == 201
    alembic(dsn, "downgrade", "0022_oral_review")
    assert modes() == ["LISTEN"]
    assert api.get(f"/v1/oral/sessions/{sid}", headers=h).status_code == 200
    erase = owner_query(dsn, "SELECT pg_get_functiondef('app.erase_household_data'::regproc)")[0][0]
    assert "oral_outcome" in erase and "oral_hint" not in erase
    alembic(dsn, "upgrade", "head")
    assert (ROOT / "db" / "migrations" / "sql" / "0023_oral_questions.down.sql").exists()
