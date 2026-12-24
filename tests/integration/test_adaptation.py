"""CR-003 I9 · dal tentativo salvato alla proposta: AL07, AL08, AL09 sul database, prova iniziale, migrazione 0017."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from passo_core import content

from .conftest import PROFILE_A, PROFILE_B, Stack, owner_query
from .test_attempts import attempt, url
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_study_flow import Clock, send

SKILL = "fis-ricavare-accelerazione"
HINT = {"stepId": "risolvi", "kind": "HINT"}
VIEW = f"/v1/profiles/{PROFILE_A}/learning"
CHECK = f"{VIEW}/skills/{SKILL}/check"


def shift(stack: Stack, sid: str, days: int) -> None:
    """Sposta una prova sintetica indietro di qualche giorno: il server non accetta orologi inventati."""
    for sql in ("UPDATE app.study_session SET started_at = started_at - %s::interval, "
                "last_event_at = last_event_at - %s::interval WHERE id = %s RETURNING 1",):
        owner_query(stack.owner_dsn, sql, (f"{days} days", f"{days} days", sid))
    owner_query(stack.owner_dsn, "UPDATE app.session_event SET at = at - %s::interval WHERE session_id = %s "
                "RETURNING 1", (f"{days} days", sid))
    owner_query(stack.owner_dsn, "UPDATE app.attempt SET at = at - %s::interval, local_date = local_date - %s "
                "WHERE session_id = %s RETURNING 1", (f"{days} days", days, sid))


def solve(stack: Stack, h: dict, ex: str, answer: str, days_ago: int = 0, **kw) -> tuple[str, str]:
    s = stack.session(h, ex)
    c = Clock(s)
    aid = str(uuid.uuid4())
    step = content.steps_of(ex)[0]
    send(stack, h, s["id"], [c.ev("HELP_OPENED", 0.01, stepId=step, kind="HINT"), c.ev("FINISH", 0.01),
                             c.ev("ATTEMPT_SAVED", 0.01, **attempt(answer, aid, **kw))])
    if days_ago:
        shift(stack, s["id"], days_ago)
    return s["id"], aid


def rectify(stack: Stack, h: dict, sid: str, aid: str, answer: str, **kw) -> None:
    s = stack.api.get(f"/v1/sessions/{sid}", headers=h).json()
    c = Clock({"startedAt": s["lastEventAt"]})
    send(stack, h, sid, [c.ev("ATTEMPT_SAVED", 0.01, **attempt(answer, aid, **kw))])


def decision(stack: Stack, h: dict, skill: str = SKILL) -> dict:
    v = stack.api.get(VIEW, headers=h).json()
    return next(s["decision"] for s in v["skills"] if s["id"] == skill)


def test_al07_section_6_from_saved_attempts(stack: Stack) -> None:
    h = stack.login()
    used = [{"stepId": "dati", "kind": "HINT"}]
    solve(stack, h, "fis-newton-01", "4 m/s²", 2, autonomy="WITH_HINT", usedHelps=used)
    assert decision(stack, h)["action"] == "HINTS_CLOSED"
    sid, aid = solve(stack, h, "fis-acc-02", "6 m/s²", 1, autonomy="ALLOWED_TOOLS", tools=["FORMULARY"])
    assert decision(stack, h)["action"] == "ANOTHER_DAY"
    solve(stack, h, "fis-acc-03", "7 m/s²", autonomy="ALONE")
    d = decision(stack, h)
    assert (d["action"], d["rule"], d["level"], d["exercise"]["id"]) == ("CHALLENGE", 7, 2, "fis-acc-s1")
    assert d["prerequisite"]["skill"]["id"] == "fis-riconoscere-risultante" and len(d["basedOn"]) == 2
    c = stack.api.get(url(), headers=h).json()["counts"]
    assert (c["assessed"], c["correct"], c["correctAlone"] + c["correctWithTools"], c["correctWithTools"]) == (3, 3, 2, 1)

    # Il giorno 2 perde l'informazione sugli aiuti: 1 su 2 note, un dato mancante, niente sfida.
    rectify(stack, h, sid, aid, "6 m/s²")
    c = stack.api.get(url(), headers=h).json()["counts"]
    assert (c["correctAlone"] + c["correctWithTools"], c["autonomyKnown"], c["autonomyUnknown"]) == (1, 2, 1)
    assert decision(stack, h)["action"] == "ANOTHER_DAY"
    rectify(stack, h, sid, aid, "6 m/s²", autonomy="ALONE")
    assert decision(stack, h)["action"] == "CHALLENGE"

    # Il prerequisito riuscito non si ripropone; la sfida fallita resta fuori dai conteggi e non toglie il livello.
    solve(stack, h, "fis-ris-01", "6 N", autonomy="ALONE")
    assert decision(stack, h)["prerequisite"] is None
    solve(stack, h, "fis-acc-s1", "8 m/s²", autonomy="ALONE")
    d = decision(stack, h)
    assert (d["action"], d["level"]) == ("BACK_TO_LEVEL", 1)
    got = stack.api.get(url(), headers=h).json()
    assert got["counts"]["assessed"] == 3 and [a["challenge"] for a in got["attempts"]] == [True, False, False, False]


def test_al08_same_confirmed_error_on_two_days_changes_the_explanation(stack: Stack) -> None:
    h = stack.login()
    s1, a1 = solve(stack, h, "fis-newton-01", "100 m/s²", 1, autonomy="ALONE", errorConfirmed=True)
    a = stack.api.get(f"/v1/sessions/{s1}", headers=h).json()["attempts"][0]
    assert (a["errorKind"], a["errorText"], a["errorConfirmed"]) == (
        "WRONG_OPERATION", "hai moltiplicato la forza per la massa", True)
    assert decision(stack, h)["action"] == "ANOTHER_EXAMPLE"  # un errore solo non è un'etichetta
    s2, a2 = solve(stack, h, "fis-acc-02", "54 m/s²", autonomy="ALONE")
    assert decision(stack, h)["action"] == "ANOTHER_EXAMPLE"  # ipotizzato ma non confermato
    rectify(stack, h, s2, a2, "54 m/s²", autonomy="ALONE", errorConfirmed=True)
    d = decision(stack, h)
    assert (d["action"], d["rule"], d["level"], d["basedOn"]) == ("CHANGE_EXPLANATION", 3, 1, [a1, a2])
    assert "massa accelera meno" in d["explanation"] and d["prerequisite"] is not None
    rectify(stack, h, s2, a2, "6 m/s²", autonomy="ALONE", errorConfirmed=True)
    d = decision(stack, h)
    assert (d["action"], d["explanation"]) == ("ANOTHER_DAY", None)


def test_al09_batches_in_another_order_give_the_same_decision_without_any_model(stack: Stack) -> None:
    h = stack.login()
    s = stack.session(h, "fis-acc-02")
    c = Clock(s)
    aid = str(uuid.uuid4())
    events = [c.ev("HELP_OPENED", 0.01, **HINT), c.ev("FINISH", 0.01),
              c.ev("ATTEMPT_SAVED", 0.01, **attempt("54 m/s²", aid)),
              c.ev("ATTEMPT_SAVED", 0.01, **attempt("6 m/s²", aid, autonomy="WITH_HINT", usedHelps=[HINT]))]
    send(stack, h, s["id"], events[2:])  # la seconda metà della coda arriva prima
    send(stack, h, s["id"], events[:2])
    late = decision(stack, h)
    assert late["action"] == "HINTS_CLOSED"
    send(stack, h, s["id"], events)
    assert decision(stack, h) == late
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM lab.ai_usage") == [(0,)]


def test_initial_check_two_questions_skip_and_repeat(stack: Stack) -> None:
    h = stack.login()
    d = decision(stack, h)
    assert (d["action"], d["check"]) == ("INITIAL_CHECK", {"question": 1, "total": 2, "started": False})
    assert d["exercise"]["id"] == "fis-acc-02" and d["exercise"]["steps"] == 1
    first = stack.api.put(CHECK, headers=h, json={"active": True})
    assert first.status_code == 200, first.text
    assert stack.api.put(CHECK, headers=h, json={"active": True}).json() == first.json()
    solve(stack, h, "fis-acc-02", "54 m/s²", autonomy="ALONE")
    d = decision(stack, h)
    assert (d["action"], d["check"]["question"], d["level"], d["exercise"]["id"]) == ("INITIAL_CHECK", 2, 1, "fis-acc-03")
    solve(stack, h, "fis-acc-03", "7 m/s²", autonomy="ALONE")
    d = decision(stack, h)
    assert (d["action"], d["check"]) == ("ANOTHER_DAY", None)
    assert d["proposedOn"] > str(date.today() - timedelta(days=1))

    other = f"{VIEW}/skills/fis-ricavare-massa/check"
    for _ in range(2):
        assert stack.api.put(other, headers=h, json={"active": False}).status_code == 200
    d = decision(stack, h, "fis-ricavare-massa")
    assert (d["action"], d["exercise"]["id"]) == ("FIRST_EXERCISE", "fis-newton-03")
    assert stack.api.put(f"{VIEW}/skills/fis-ignota/check", headers=h, json={"active": True}).status_code == 404
    r = stack.api.put(f"{VIEW}/skills/fis-controllare-unita/check", headers=h, json={"active": True})
    assert r.status_code == 422


def test_decisions_and_checks_are_isolated_and_never_show_a_solution(stack: Stack) -> None:
    a, b = stack.login("profilo-a"), stack.login("profilo-b")
    assert stack.api.put(CHECK, headers=b, json={"active": True}).status_code == 404
    solve(stack, a, "fis-acc-02", "1 m/s²", autonomy="ALONE")
    r = stack.api.get(VIEW, headers=a)
    ids = {s["decision"]["exercise"]["id"] for s in r.json()["skills"] if s["decision"]}
    for e in content.pack().exercises:
        assert e.id not in ids or content.leaks(r.text, e.forbidden) == []
    other = stack.api.get(f"/v1/profiles/{PROFILE_B}/learning", headers=b).json()
    assert {s["decision"]["action"] for s in other["skills"] if s["decision"]} == {"INITIAL_CHECK"}


def test_short_exercises_are_not_in_the_study_list(stack: Stack) -> None:
    h = stack.login()
    listed = {e["id"] for e in stack.api.get("/v1/study/exercises", headers=h).json()}
    assert len(listed) == 10 and "fis-acc-02" not in listed
    assert stack.api.get("/v1/study/exercises/fis-acc-02", headers=h).json()["skillId"] == SKILL


def test_migration_0017_and_rollback(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0016_attempts")
    h = stack.login()
    # Codice nuovo, database alla 0016: competenze e studio restano, senza proposte né domanda sul risultato.
    v = stack.api.get(VIEW, headers=h).json()
    assert {s["decision"] for s in v["skills"]} == {None}
    s = stack.session(h, "fis-newton-01")
    assert s["attempts"] is None
    assert stack.api.put(CHECK, headers=h, json={"active": True}).status_code == 503
    before = rows(dsn)
    alembic(dsn, "upgrade", "head")
    assert rows(dsn) == before
    c = Clock(s)
    send(stack, h, s["id"], [c.ev("FINISH"), c.ev("ATTEMPT_SAVED", **attempt("100 m/s²", errorConfirmed=True))])
    assert stack.api.put(CHECK, headers=h, json={"active": False}).status_code == 200
    alembic(dsn, "downgrade", "0016_attempts")
    assert owner_query(dsn, "SELECT to_regclass('app.skill_check')") == [(None,)]
    assert owner_query(dsn, "SELECT answer, outcome FROM app.attempt") == [("100 m/s²", "WRONG")]
    alembic(dsn, "upgrade", "head")
    assert decision(stack, h)["action"] == "ANOTHER_EXAMPLE"
