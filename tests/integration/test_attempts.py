"""CR-003 I8 · tentativi, aiuti e strumenti: AL04 (autonomia), AL05 (una volta sola), AL06 (unità), libro, migrazione."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg

from .conftest import PROFILE_A, PROFILE_B, Stack, owner_query
from .test_book_session import accepted_plan, begin, block_of, confirmed
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_study_flow import Clock, send

EX = "fis-newton-01"
SKILL = "fis-ricavare-accelerazione"
HINT = {"stepId": "dati", "kind": "HINT"}


def url(skill: str = SKILL, profile: str = PROFILE_A) -> str:
    return f"/v1/profiles/{profile}/learning/skills/{skill}"


def finished(stack: Stack, h: dict, ex: str = EX) -> tuple[str, Clock]:
    s = stack.session(h, ex)
    c = Clock(s)
    send(stack, h, s["id"], [c.ev("HELP_OPENED", **HINT), c.ev("HELP_CLOSED", **HINT), c.ev("FINISH")])
    return s["id"], c


def attempt(answer: str | None = "4 m/s²", aid: str | None = None, **kw) -> dict:
    return {"attempt": {"attemptId": aid or str(uuid.uuid4()), **({"answer": answer} if answer else {}), **kw}}


def test_al04_same_result_three_different_observations(stack: Stack) -> None:
    h = stack.login()
    for kw in ({"autonomy": "ALLOWED_TOOLS", "tools": ["FORMULARY"]},
               {"autonomy": "WITH_HINT", "usedHelps": [HINT]}, {}):
        sid, c = finished(stack, h)
        send(stack, h, sid, [c.ev("ATTEMPT_SAVED", **attempt(**kw))])
    got = stack.api.get(url(), headers=h).json()
    seen = [(a["attempt"]["outcome"], a["attempt"]["autonomy"], a["attempt"]["tools"], a["attempt"]["usedHelps"])
            for a in reversed(got["attempts"])]
    assert seen == [("CORRECT", "ALLOWED_TOOLS", ["FORMULARY"], []), ("CORRECT", "WITH_HINT", [], [HINT]),
                    ("CORRECT", "UNKNOWN", [], [])]  # l'indizio aperto e chiuso non decide la categoria
    c = got["counts"]
    assert (c["assessed"], c["correct"], c["autonomyKnown"], c["autonomyUnknown"]) == (3, 3, 2, 1)
    assert (c["correctAlone"], c["correctWithTools"]) == (0, 1)
    status = {s["id"]: s["status"] for s in stack.api.get(f"/v1/profiles/{PROFILE_A}/learning", headers=h)
              .json()["skills"]}
    assert status[SKILL] == "ATTEMPTED"


def test_al05_double_submit_and_rectification_count_once(stack: Stack) -> None:
    h = stack.login()
    sid, c = finished(stack, h)
    aid = str(uuid.uuid4())
    e = c.ev("ATTEMPT_SAVED", **attempt("100 m/s²", aid))
    with ThreadPoolExecutor(2) as pool:  # doppio invio nello stesso momento
        both = list(pool.map(lambda _: send(stack, h, sid, [e]), range(2)))
    assert sorted(r["accepted"] for r in both) == [0, 1] and {r["diverged"] for r in both} == {0}
    again = send(stack, h, sid, [e])
    assert again["duplicates"] == 1 and again["session"]["attempts"] == both[0]["session"]["attempts"]
    assert stack.api.get(url(), headers=h).json()["counts"]["wrong"] == 1

    fixed = send(stack, h, sid, [c.ev("ATTEMPT_SAVED", **attempt("4 m/s²", aid, autonomy="ALONE"))])["session"]
    assert [(a["ordinal"], a["outcome"], a["revisions"]) for a in fixed["attempts"]] == [(1, "CORRECT", 1)]
    counts = stack.api.get(url(), headers=h).json()["counts"]
    assert (counts["assessed"], counts["correct"], counts["wrong"], counts["correctAlone"]) == (1, 1, 0, 1)
    # Ogni versione resta negli eventi.
    assert owner_query(stack.owner_dsn, "SELECT payload->'attempt'->>'answer' FROM app.session_event "
                       "WHERE type = 'ATTEMPT_SAVED' ORDER BY seq") == [("100 m/s²",), ("4 m/s²",)]


def test_al05_same_id_with_other_content_is_reported_and_changes_nothing(stack: Stack) -> None:
    h = stack.login()
    sid, c = finished(stack, h)
    e = c.ev("ATTEMPT_SAVED", **attempt("100 m/s²"))
    first = send(stack, h, sid, [e])
    other = {**e, "attempt": {**e["attempt"], "answer": "4 m/s²"}}
    r = send(stack, h, sid, [other])
    assert (r["accepted"], r["diverged"]) == (0, 1)
    assert r["session"]["attempts"] == first["session"]["attempts"]


def test_retry_is_kept_but_only_the_first_assessed_attempt_counts(stack: Stack) -> None:
    h = stack.login()
    sid, c = finished(stack, h)
    send(stack, h, sid, [c.ev("ATTEMPT_SAVED", **attempt(a)) for a in ("4", "100 m/s²", "4 m/s²")])
    got = stack.api.get(url(), headers=h).json()
    assert [(a["attempt"]["outcome"], a["counted"]) for a in reversed(got["attempts"])] == [
        ("NOT_ASSESSED", False), ("WRONG", True), ("CORRECT", False)]
    assert (got["counts"]["assessed"], got["counts"]["correct"], got["counts"]["notAssessed"]) == (1, 0, 0)


def test_al06_original_answer_is_kept_and_wrong_quantity_asks_a_correction(stack: Stack) -> None:
    h = stack.login()
    sid, c = finished(stack, h)
    aid = str(uuid.uuid4())
    a = send(stack, h, sid, [c.ev("ATTEMPT_SAVED", **attempt("4 kg", aid))])["session"]["attempts"][0]
    assert (a["outcome"], a["issue"], a["assessedBy"], a["answer"]) == (
        "NOT_ASSESSED", "UNIT_INCOMPATIBLE", None, "4 kg")
    assert stack.api.get(url(), headers=h).json()["counts"]["notAssessed"] == 1
    a = send(stack, h, sid, [c.ev("ATTEMPT_SAVED", **attempt(" 4,0 N/kg ", aid, timeZone="America/New_York"))])[
        "session"]["attempts"][0]
    assert (a["outcome"], a["issue"], a["answer"], a["timeZone"]) == ("CORRECT", None, "4,0 N/kg", "America/New_York")
    assert owner_query(stack.owner_dsn, "SELECT normalized FROM app.attempt") == [("4 m/s²",)]


def test_book_attempt_is_only_a_self_assessment(stack: Stack) -> None:
    h = stack.login()
    fis = confirmed(stack, h, "Fisica", pages={"from": 88, "to": 88}, exercises=["12"])
    plan = accepted_plan(stack, h, [fis])
    s = begin(stack, h, plan, block_of(plan, fis)).json()
    c = Clock(s)
    send(stack, h, s["id"], [c.ev("STEP_DONE", stepId="es-1")])
    r = stack.api.post(f"/v1/sessions/{s['id']}/events", headers=h,
                       json={"events": [c.ev("ATTEMPT_SAVED", **attempt("4 m/s²"))]})
    assert r.status_code == 422 and r.json()["fields"] == ["events.0.attempt.answer"]
    a = send(stack, h, s["id"], [c.ev("ATTEMPT_SAVED", **attempt(None, selfOutcome="CORRECT"))])["session"]["attempts"]
    assert [(x["outcome"], x["assessedBy"]) for x in a] == [("CORRECT", "SELF")]
    assert stack.api.get(url(), headers=h).json()["counts"]["assessed"] == 0  # mai tra i risultati verificati
    items = {i["id"]: i for i in stack.api.get(f"/v1/sessions/{s['id']}/summary-items", headers=h).json()}
    assert items["result"]["text"] == "Secondo me: mi è riuscito (non verificato da Passo)."
    assert items["result"]["defaultFor"] == []


def test_student_cannot_declare_the_outcome_of_a_curated_exercise(stack: Stack) -> None:
    h = stack.login()
    sid, c = finished(stack, h)
    r = stack.api.post(f"/v1/sessions/{sid}/events", headers=h,
                       json={"events": [c.ev("ATTEMPT_SAVED", **attempt(None, selfOutcome="CORRECT"))]})
    assert r.status_code == 422 and r.json()["fields"] == ["events.0.attempt.selfOutcome"]


def test_history_is_isolated_and_erased_with_the_household(stack: Stack) -> None:
    a, b = stack.login("profilo-a"), stack.login("profilo-b")
    sid, c = finished(stack, a)
    send(stack, a, sid, [c.ev("ATTEMPT_SAVED", **attempt())])
    r = stack.api.get(url(), headers=b)
    assert r.status_code == 404 and "m/s" not in r.text
    assert stack.api.get(url(profile=PROFILE_B), headers=b).json()["attempts"] == []
    assert stack.api.get(url("fis-ignota"), headers=a).status_code == 404
    with psycopg.connect(stack.settings.database_url) as conn:
        assert conn.execute("SELECT count(*) FROM app.attempt").fetchone() == (0,)  # senza contesto nessuna riga
    with psycopg.connect(stack.owner_dsn) as conn:
        conn.execute("SELECT set_config('passo.household_id', household_id::text, true) FROM app.student_profile "
                     "WHERE id = %s", (PROFILE_A,))
        conn.execute("SELECT app.erase_household_data()")
        assert conn.execute("SELECT count(*) FROM app.attempt").fetchone() == (0,)
        conn.rollback()


def test_migration_0016_and_rollback_keep_old_sessions_without_results(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0015_learning_goal")
    with psycopg.connect(dsn) as conn:  # una sessione conclusa prima di I8, scritta come la scriveva I7
        conn.execute("INSERT INTO app.study_session (id, household_id, profile_id, exercise_id, state, steps_done, "
                     "opened_helps, started_at, last_event_at, completed_at, event_count) "
                     "SELECT gen_random_uuid(), household_id, id, %s, 'COMPLETED', '{}', '[]', now(), now(), now(), 1 "
                     "FROM app.student_profile WHERE id = %s", (EX, PROFILE_A))
        conn.execute("INSERT INTO app.session_event (event_id, household_id, session_id, seq, type, at, payload) "
                     "SELECT gen_random_uuid(), household_id, id, 1, 'FINISH', now(), '{}' FROM app.study_session")
    before = rows(dsn)
    assert len(before["app.study_session"]) == 1

    # Codice nuovo, database ancora alla 0015: lo studio funziona come prima e il tentativo resta in coda.
    h = stack.login()
    sid = owner_query(dsn, "SELECT id::text FROM app.study_session")[0][0]
    old = stack.api.get(f"/v1/sessions/{sid}", headers=h).json()
    assert old["attempts"] is None  # l'interfaccia non mostra la domanda
    c = Clock(old)
    r = stack.api.post(f"/v1/sessions/{sid}/events", headers=h, json={"events": [c.ev("ATTEMPT_SAVED", **attempt())]})
    assert r.status_code == 503 and r.json()["code"] == "NOT_READY"
    assert {s["status"] for s in stack.api.get(f"/v1/profiles/{PROFILE_A}/learning", headers=h).json()["skills"]
            if s["id"] == SKILL} == {"OPENED"}
    assert rows(dsn) == before

    alembic(dsn, "upgrade", "0016_attempts")
    after = rows(dsn)
    assert after == before and owner_query(dsn, "SELECT count(*) FROM app.attempt") == [(0,)]  # nessuna risposta inventata
    got = stack.api.get(url(), headers=h).json()
    assert got["attempts"] == [] and got["counts"]["assessed"] == 0
    assert len(send(stack, h, sid, [c.ev("ATTEMPT_SAVED", **attempt())])["session"]["attempts"]) == 1

    alembic(dsn, "downgrade", "0015_learning_goal")
    assert owner_query(dsn, "SELECT to_regclass('app.attempt')") == [(None,)]
    assert owner_query(dsn, "SELECT state, event_count FROM app.study_session") == [("COMPLETED", 1)]
    alembic(dsn, "upgrade", "0016_attempts")
    assert stack.api.get(url(), headers=h).json()["attempts"] == []
