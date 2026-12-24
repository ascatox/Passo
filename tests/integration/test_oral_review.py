"""CR-004 O4 · riscontro e nuova prova (OR10-OR12): priorità, un punto ripetuto, contestazione, esiti conservati."""

# ruff: noqa: F811  (le fixture importate hanno il nome del parametro)
from __future__ import annotations

import json
import re
import uuid
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from passo_core.app import create_public_app

from .conftest import PROFILE_A, ROOT, Stack, owner_query
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_oral_compare import AZIO, C1, Compare, cmp  # noqa: F401  (cmp è una fixture)
from .test_oral_materials import Ai

TITLE = "Nel 27 a.C. il Senato diede a Ottaviano il titolo di Augusto."


def compared(cmp: Compare, text: str) -> str:
    """Prova con le pagine 1 e 2, la risposta confermata e già confrontata."""
    sid = cmp.prepared(text)
    cmp.results(sid)
    return sid


def four_pages(cmp: Compare, text: str) -> str:
    source, sid = cmp.upload(), cmp.session()
    assert cmp.materials(sid, [(source, [1, 2, 3, 4])]).status_code == 200
    v = cmp.propose(sid).json()
    assert len(v["grid"]["concepts"]) == 7
    assert cmp.confirm(sid, v["grid"]["revision"]).status_code == 200
    cmp.results(sid, text)
    return sid


def ask_point(cmp: Compare, sid: str, concept: str, text: str) -> dict:
    """«Ripeti solo questo punto»: nuovo turno sul punto, confermato e confrontato da solo."""
    tid = str(uuid.uuid4())
    r = cmp.api.post(f"/v1/oral/sessions/{sid}/turns", headers=cmp.h, json={"id": tid, "conceptId": concept})
    assert r.status_code == 201, r.text
    cmp.write(tid, text)
    turn = next(t for t in cmp.get(sid)["turns"] if t["id"] == tid)
    r = cmp.api.post(f"/v1/oral/sessions/{sid}/compare", headers=cmp.h, json={
        "requestId": str(uuid.uuid4()), "gridRevision": cmp.get(sid)["grid"]["revision"],
        "turns": [{"turnId": tid, "revision": turn["revision"]}]})
    assert r.status_code == 200, r.text
    return r.json()


def results(view: dict) -> dict[tuple[str, bool], dict]:
    return {(r["conceptId"], r["followUp"]): r for r in view["comparison"]["results"]}


def contest(cmp: Compare, sid: str, evidence_id: str, contested: bool = True, note: str | None = None):
    return cmp.api.put(f"/v1/oral/sessions/{sid}/evidence/{evidence_id}/contest", headers=cmp.h,
                       json={"contested": contested, "note": note})


def finish(cmp: Compare, sid: str, keep_text: bool = False, keep: list[str] | None = None) -> dict:
    r = cmp.api.post(f"/v1/oral/sessions/{sid}/finish", headers=cmp.h,
                     json={"keepText": keep_text, "keepResults": keep or []})
    assert r.status_code == 200, r.text
    return r.json()


def test_or10_five_omissions_two_priorities_the_rest_still_there_no_numbers(cmp: Compare) -> None:
    sid = four_pages(cmp, C1 + " Augusto morì nel 14 d.C. e gli succedette Tiberio.")
    review = cmp.get(sid)["review"]
    assert len(review["priorities"]) == 2 and len(review["good"]) == 2
    assert len(review["others"]) == 3  # le altre tre omissioni restano consultabili
    assert {p["first"] for p in [*review["priorities"], *review["others"]]} == {"NOT_MENTIONED"}
    assert "score" not in json.dumps(review) and not re.search(r"%|\bvoto\b", review["headline"])


def test_or11_repeating_one_point_keeps_the_first_answer_and_the_others(cmp: Compare) -> None:
    sid = compared(cmp, C1 + " " + AZIO)
    before = results(cmp.get(sid))
    assert before[("aug-titolo", False)]["status"] == "PARTIAL"
    assert before[("aug-azio", False)]["status"] == "EXPOSED"
    assert cmp.get(sid)["review"]["next"]["conceptId"] == "aug-filippi"

    view = ask_point(cmp, sid, "aug-titolo", TITLE)
    after = results(view)
    assert after[("aug-titolo", True)]["status"] == "EXPOSED"
    for key, row in before.items():
        assert after[key] == row, key  # ciò che era stato detto all'inizio non cambia
    item = next(p for p in view["review"]["good"] if p["conceptId"] == "aug-titolo")
    assert (item["first"], item["after"]) == ("PARTIAL", "EXPOSED")
    assert [p["conceptId"] for p in view["review"]["priorities"]] == ["aug-filippi"]
    assert view["comparison"]["outdated"] is False
    # La domanda del materiale è salvata con il turno e va al motore.
    turn = view["turns"][-1]
    assert turn["conceptId"] == "aug-titolo" and turn["question"].startswith("Quale titolo")
    sent = cmp.ai.calls[-1]
    assert [c["concept_id"] for c in sent["concepts"]] == ["aug-titolo"]
    assert sent["turns"][0]["question"]["text"] == turn["question"]
    # Lo stesso invio non duplica; con un altro punto l'ID è già usato.
    again = cmp.api.post(f"/v1/oral/sessions/{sid}/turns", headers=cmp.h,
                         json={"id": turn["id"], "conceptId": "aug-titolo"})
    assert again.status_code == 201
    other = cmp.api.post(f"/v1/oral/sessions/{sid}/turns", headers=cmp.h,
                         json={"id": turn["id"], "conceptId": "aug-azio"})
    assert other.status_code == 409
    assert cmp.api.post(f"/v1/oral/sessions/{sid}/turns", headers=cmp.h,
                        json={"id": str(uuid.uuid4()), "conceptId": "inventato"}).status_code == 409


def test_discarding_a_point_answer_removes_only_that_turn(cmp: Compare) -> None:
    sid = compared(cmp, C1)
    tid = str(uuid.uuid4())
    cmp.api.post(f"/v1/oral/sessions/{sid}/turns", headers=cmp.h, json={"id": tid, "conceptId": "aug-azio"})
    main = cmp.get(sid)["turns"][0]["id"]
    assert cmp.api.delete(f"/v1/oral/turns/{main}", headers=cmp.h).status_code == 409
    v = cmp.api.delete(f"/v1/oral/turns/{tid}", headers=cmp.h).json()
    assert [t["id"] for t in v["turns"]] == [main] and v["comparison"]["results"]


def test_editing_the_first_answer_asks_for_a_new_comparison(cmp: Compare) -> None:
    sid = compared(cmp, C1)
    ask_point(cmp, sid, "aug-filippi", "A Filippi Antonio e Ottaviano sconfissero Bruto e Cassio.")
    first = cmp.get(sid)["turns"][0]["id"]
    cmp.write(first, AZIO)
    v = cmp.get(sid)
    assert v["comparison"] is None and v["review"] is None
    assert results({"comparison": cmp.compare(sid).json()["comparison"]})[("aug-filippi", True)]["status"] == "EXPOSED"


def test_or12_contest_rectify_recompute_and_close_without_activities(cmp: Compare) -> None:
    sid = compared(cmp, "Nel 31 a.C. ad Azio Antonio sconfisse Ottaviano.")
    v = cmp.get(sid)
    azio = results(v)[("aug-azio", False)]
    assert azio["status"] == "CONTRAST" and v["review"]["priorities"][0]["conceptId"] == "aug-azio"
    plans = owner_query(cmp.stack.owner_dsn, "SELECT count(*) FROM app.plan_block")[0][0]

    v = contest(cmp, sid, azio["id"], note="Volevo dire il contrario").json()
    assert results(v)[("aug-azio", False)]["contested"] is True
    assert results(v)[("aug-azio", False)]["contestNote"] == "Volevo dire il contrario"
    review = v["review"]
    assert "aug-azio" not in [p["conceptId"] for p in review["priorities"]]
    assert [p["conceptId"] for p in review["contested"]] == ["aug-azio"]
    assert review["next"]["conceptId"] != "aug-azio"

    # Lo stesso testo confrontato di nuovo: la contestazione resta. Si può anche togliere.
    again = cmp.compare(sid).json()
    assert results(again)[("aug-azio", False)]["contested"] is True
    again = contest(cmp, sid, results(again)[("aug-azio", False)]["id"], False).json()
    assert results(again)[("aug-azio", False)]["contested"] is False

    # Rettifica del testo e ricalcolo: la contestazione vecchia non segue il testo nuovo.
    contest(cmp, sid, results(again)[("aug-azio", False)]["id"])
    cmp.write(cmp.get(sid)["turns"][0]["id"], AZIO)
    fresh = results(cmp.compare(sid).json())[("aug-azio", False)]
    assert fresh["status"] == "EXPOSED" and fresh["contested"] is False
    assert contest(cmp, sid, str(uuid.uuid4())).status_code == 404

    finish(cmp, sid)
    assert owner_query(cmp.stack.owner_dsn, "SELECT count(*) FROM app.plan_block")[0][0] == plans
    assert contest(cmp, sid, fresh["id"]).status_code == 409


def test_only_the_chosen_results_stay_without_sentences(cmp: Compare) -> None:
    sid = compared(cmp, C1)
    ask_point(cmp, sid, "aug-filippi", "A Filippi Antonio e Ottaviano sconfissero Bruto e Cassio.")
    v = finish(cmp, sid, keep=["aug-filippi", "aug-triumvirato", "inventato"])
    assert v["evidenceKept"] is False and v["comparison"] is None and v["turns"] == []
    assert [o["conceptId"] for o in v["outcomes"]] == ["aug-triumvirato", "aug-filippi"]
    filippi = v["outcomes"][1]
    assert (filippi["first"], filippi["after"]) == ("NOT_MENTIONED", "EXPOSED")
    assert filippi["pages"][0]["pageNumber"] == 1 and filippi["pages"][0]["available"] is True
    stored = owner_query(cmp.stack.owner_dsn, "SELECT string_agg(to_jsonb(t)::text, ' ') FROM app.oral_outcome t")[0][0]
    for text in ("Antonio e Ottaviano sconfissero", "si unirono", "le forze di", "Nel 43"):
        assert text not in stored, text
    listed = cmp.api.get(f"/v1/profiles/{PROFILE_A}/oral", headers=cmp.h).json()
    assert [s["id"] for s in listed if s["outcomes"]] == [sid]
    assert cmp.api.delete(f"/v1/oral/sessions/{sid}", headers=cmp.h).status_code == 204
    assert owner_query(cmp.stack.owner_dsn, "SELECT count(*) FROM app.oral_outcome")[0][0] == 0


def test_keeping_the_text_keeps_the_sentences_and_nothing_keeps_nothing(cmp: Compare) -> None:
    sid = compared(cmp, C1)
    v = finish(cmp, sid, keep_text=True, keep=["aug-triumvirato"])
    assert v["evidenceKept"] is True and v["comparison"]["results"] and v["turns"]
    owner_query(cmp.stack.owner_dsn, "UPDATE app.oral_session SET keep_until = now() - interval '1 day' RETURNING 1")
    v = cmp.get(sid)
    assert v["evidenceKept"] is False and v["outcomes"] and v["turns"] == []

    other = compared(cmp, C1)
    v = finish(cmp, other)
    assert v["outcomes"] == [] and cmp.evidence() == 0


def test_migration_0022_and_rollback(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0021_oral_evidence")
    h, db = stack.login(), stack.api.app.state.db
    ai = Ai(stack)
    api = TestClient(create_public_app(replace(stack.settings, stt_url=""), db,
                                       ai=httpx.Client(transport=httpx.MockTransport(ai), base_url="http://ai")))
    sid = str(uuid.uuid4())

    def flags() -> tuple[bool, bool]:
        c = api.get("/v1/oral/config", headers=h).json()
        return c["compare"], c["review"]

    # Codice nuovo, database alla 0021: il confronto c'è, riscontro e nuova prova no.
    assert flags() == (True, False)
    body = {"id": sid, "profileId": PROFILE_A, "subject": "Storia", "mode": "LISTEN"}
    assert api.post("/v1/oral/sessions", headers=h, json=body).status_code == 201
    assert api.post(f"/v1/oral/sessions/{sid}/turns", headers=h,
                    json={"id": str(uuid.uuid4()), "conceptId": "aug-azio"}).status_code == 404
    assert api.put(f"/v1/oral/sessions/{sid}/evidence/{uuid.uuid4()}/contest", headers=h,
                   json={"contested": True}).status_code == 404
    v = api.post(f"/v1/oral/sessions/{sid}/finish", headers=h, json={"keepText": False, "keepResults": ["x"]})
    assert v.status_code == 200 and v.json()["outcomes"] == [] and v.json()["review"] is None
    before = rows(dsn)

    def unchanged() -> bool:
        now = rows(dsn)
        return {k: now[k] for k in before} == before

    alembic(dsn, "upgrade", "head")
    assert unchanged() and flags() == (True, True)
    alembic(dsn, "downgrade", "0021_oral_evidence")
    assert unchanged() and flags() == (True, False)
    erase = owner_query(dsn, "SELECT pg_get_functiondef('app.erase_household_data'::regproc)")[0][0]
    assert "oral_evidence" in erase and "oral_outcome" not in erase
    alembic(dsn, "upgrade", "head")
    assert (ROOT / "db" / "migrations" / "sql" / "0022_oral_review.down.sql").exists()
