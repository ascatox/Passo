"""CR-003 I7 · profilo e competenze: AL01 (scelta ritrovata), AL02 (isolamento), AL03 (libro di I4 e migrazione)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import replace

import psycopg
import pytest
from fastapi.testclient import TestClient

from passo_core import content
from passo_core.app import create_public_app
from passo_core.db import Database
from passo_db import seed as seed_mod

from .conftest import PROFILE_A, PROFILE_B, ROOT, TEST_DB, Stack, owner_query
from .test_book_session import accepted_plan, begin, block_of, confirmed
from .test_study_flow import Clock, send

URL = f"/v1/profiles/{PROFILE_A}/learning"
ACC, MASS = "fis-ricavare-accelerazione", "fis-ricavare-massa"


def choose(stack: Stack, h: dict, skill: str, url: str = URL):
    return stack.api.put(f"{url}/goal", headers=h, json={"skillId": skill})


def test_al01_new_profile_sees_catalog_without_results_or_estimates(stack: Stack) -> None:
    assert stack.api.get(URL).status_code == 401
    r = stack.api.get(URL, headers=stack.login())
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["goal"] is None and v["profileId"] == PROFILE_A
    assert {s["status"] for s in v["skills"]} == {"TO_TRY"}
    assert {s["reviewed"] for s in v["skills"]} == {False}  # contenuti sperimentali finché un tutor non li rivede
    assert len([s for s in v["skills"] if s["exercise"] and s["subject"] == "Fisica" and s["description"]]) >= 3
    for e in content.pack().exercises:
        assert content.leaks(r.text, e.forbidden) == []


def test_al01_goal_is_saved_and_its_exercise_starts(stack: Stack) -> None:
    h = stack.login()
    first = choose(stack, h, ACC)
    assert first.status_code == 200, first.text
    assert first.json()["goal"]["skillId"] == ACC
    assert stack.api.get(URL, headers=h).json() == first.json()  # ricarica
    assert choose(stack, h, ACC).json() == first.json()  # doppio invio: anche la data resta la stessa
    ex = next(s["exercise"]["id"] for s in first.json()["skills"] if s["id"] == ACC)
    s = stack.session(h, ex)
    assert s["exerciseId"] == "fis-newton-01" and s["planId"] is None
    after = {x["id"]: x["status"] for x in stack.api.get(URL, headers=h).json()["skills"]}
    assert after[ACC] == "OPENED" and after[MASS] == "TO_TRY"
    # Un'altra scelta sostituisce la prima; togliere l'obiettivo si può ripetere.
    assert choose(stack, h, MASS).json()["goal"]["skillId"] == MASS
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.learning_goal") == [(1,)]
    for _ in range(2):
        r = stack.api.delete(f"{URL}/goal", headers=h)
        assert r.status_code == 200 and r.json()["goal"] is None


def test_unknown_or_not_startable_skill_is_refused(stack: Stack) -> None:
    h = stack.login()
    choose(stack, h, ACC)
    r = choose(stack, h, "fis-ignota")
    assert r.status_code == 422 and r.json()["code"] == "UNKNOWN_SKILL"
    r = choose(stack, h, "fis-riconoscere-risultante")  # nessun esercizio collegato
    assert r.status_code == 422 and r.json()["fields"] == ["skillId"]
    assert stack.api.get(URL, headers=h).json()["goal"]["skillId"] == ACC


def test_goal_on_a_skill_removed_from_catalog_is_not_shown(stack: Stack) -> None:
    h = stack.login()
    choose(stack, h, ACC)
    owner_query(stack.owner_dsn, "UPDATE app.learning_goal SET skill_id = 'fis-tolta' RETURNING 1")
    assert stack.api.get(URL, headers=h).json()["goal"] is None
    assert choose(stack, h, MASS).json()["goal"]["skillId"] == MASS


def test_al02_other_household_cannot_read_or_change_the_goal(stack: Stack) -> None:
    a, b = stack.login("profilo-a"), stack.login("profilo-b")
    choose(stack, a, ACC)
    for r in (stack.api.get(URL, headers=b), choose(stack, b, MASS), stack.api.delete(f"{URL}/goal", headers=b)):
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND" and ACC not in r.text
    assert stack.api.get(URL, headers=a).json()["goal"]["skillId"] == ACC
    own = f"/v1/profiles/{PROFILE_B}/learning"
    assert stack.api.get(own, headers=b).json()["goal"] is None
    assert choose(stack, b, MASS, own).json()["goal"]["skillId"] == MASS
    assert stack.api.get(URL, headers=a).json()["goal"]["skillId"] == ACC


def test_al02_row_level_security_blocks_the_core_role_itself(stack: Stack) -> None:
    """Anche una query sbagliata del core non passa: senza contesto nessuna riga, con la famiglia 2 nessuna scrittura."""
    choose(stack, stack.login(), ACC)
    fam2 = owner_query(stack.owner_dsn, "SELECT household_id::text FROM app.student_profile WHERE id = %s",
                       (PROFILE_B,))[0][0]
    with psycopg.connect(stack.settings.database_url) as conn:
        assert conn.execute("SELECT count(*) FROM app.learning_goal").fetchone() == (0,)
        conn.execute("SELECT set_config('passo.household_id', %s, true)", (fam2,))
        assert conn.execute("UPDATE app.learning_goal SET skill_id = 'x-y'").rowcount == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("INSERT INTO app.learning_goal (profile_id, household_id, skill_id, skill_version) "
                         "SELECT %s, id, 'x-y', 1 FROM (SELECT '00000000-0000-4000-8000-0000000000f1'::uuid AS id) t",
                         (PROFILE_A,))


def test_al03_physics_homework_stays_on_the_book_even_with_a_physics_goal(stack: Stack) -> None:
    h = stack.login()
    choose(stack, h, ACC)
    fis = confirmed(stack, h, "Fisica", pages={"from": 88, "to": 88}, exercises=["12"])
    plan = accepted_plan(stack, h, [fis])
    s = begin(stack, h, plan, block_of(plan, fis)).json()
    assert s["exerciseId"] == f"libro-{fis}"
    assert [x["prompt"] for x in s["book"]["steps"]] == ["Apri il libro a pagina 88 e cerca l'esercizio 12."]
    done = send(stack, h, s["id"], [Clock(s).ev("STEP_DONE", stepId="es-1")])["session"]
    assert done["state"] == "COMPLETED"
    v = stack.api.get(URL, headers=h).json()
    assert {x["status"] for x in v["skills"]} == {"TO_TRY"} and v["goal"]["skillId"] == ACC


# --- AL03: migrazione e ripristino su dati sintetici preesistenti ------------------------------------------------

MIG_DB = f"{TEST_DB}_i7"


def alembic(dsn: str, *args: str) -> None:
    subprocess.run([sys.executable, "-m", "alembic", "-c", str(ROOT / "db" / "alembic.ini"), *args], check=True,
                   env={**os.environ, "PASSO_MIGRATION_DATABASE_URL": dsn}, cwd=ROOT)


def rows(dsn: str) -> dict[str, list]:
    """Tutte le righe delle tabelle dell'applicazione, tranne quelle nuove. Una colonna nuova e vuota non conta."""
    with psycopg.connect(dsn) as conn:
        tables = [t for (t,) in conn.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname IN "
            "('app', 'ingest', 'search', 'lab') AND tablename NOT IN ('learning_goal', 'attempt', 'skill_check', "
            "'training_decision', 'oral_session', 'oral_turn', 'oral_segment', 'oral_source', 'oral_concept', "
            "'oral_evidence', 'oral_outcome', 'oral_hint', 'oral_pref', "
            "'oral_result', 'oral_agenda', 'oral_share', 'oral_stt') ORDER BY 1")]
        return {t: sorted(str(r) for (r,) in conn.execute(f"SELECT jsonb_strip_nulls(to_jsonb(t)) FROM {t} t"))  # noqa: S608
                for t in tables}


@pytest.fixture
def old_stack(stack: Stack, admin_url: str) -> Iterator[Stack]:
    """Core attuale su un database separato fermo alla 0014."""
    def on_mig(dsn: str) -> str:
        return dsn.replace(f"/{TEST_DB}", f"/{MIG_DB}")

    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {MIG_DB} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {MIG_DB}")
        owner = on_mig(stack.owner_dsn)
        alembic(owner, "upgrade", "0014_real_household")
        seed_mod.seed(owner)
        settings = replace(stack.settings, database_url=on_mig(stack.settings.database_url))
        db = Database(settings.database_url)
        db.pool.open(wait=True, timeout=10)
        try:
            yield replace(stack, settings=settings, owner_dsn=owner,
                          api=TestClient(create_public_app(settings, db, ai=stack.ai)))
        finally:
            db.close()
            conn.execute(f"DROP DATABASE IF EXISTS {MIG_DB} WITH (FORCE)")


def test_al03_migration_and_rollback_keep_existing_data(old_stack: Stack) -> None:
    stack, h = old_stack, old_stack.login()
    guided = stack.session(h, "fis-newton-03")
    c = Clock(guided)
    send(stack, h, guided["id"], [c.ev("STEP_DONE", stepId="dati"), c.ev("FINISH")])
    mat = confirmed(stack, h, "Matematica", pages={"from": 142, "to": 142}, exercises=["31", "32"])
    plan = accepted_plan(stack, h, [mat])
    book = begin(stack, h, plan, block_of(plan, mat)).json()
    before = rows(stack.owner_dsn)
    assert len(before["app.study_session"]) == 2 and before["app.commitment"]
    # Codice nuovo su database non ancora migrato: solo le competenze non rispondono.
    r = stack.api.get(URL, headers=h)
    assert r.status_code == 503 and r.json()["code"] == "NOT_READY"

    alembic(stack.owner_dsn, "upgrade", "head")
    assert rows(stack.owner_dsn) == before
    v = stack.api.get(URL, headers=h).json()
    assert v["goal"] is None  # una vecchia sessione non diventa un obiettivo né un risultato
    assert {s["id"]: s["status"] for s in v["skills"]}[MASS] == "OPENED"
    assert choose(stack, h, ACC).status_code == 200
    assert stack.api.get(f"/v1/sessions/{book['id']}", headers=h).json() == book | {"attempts": []}  # prima null: 0016 assente

    alembic(stack.owner_dsn, "downgrade", "0014_real_household")
    assert rows(stack.owner_dsn) == before
    assert owner_query(stack.owner_dsn, "SELECT to_regclass('app.learning_goal')") == [(None,)]
    # Dopo il ripristino lo studio sul libro continua e «Elimina tutti i miei dati» non cerca la tabella tolta.
    done = send(stack, h, book["id"], [Clock(book).ev("STEP_DONE", stepId="es-1")])["session"]
    assert done["currentStepId"] == "es-2"
    with psycopg.connect(stack.owner_dsn) as conn:
        conn.execute("SELECT set_config('passo.household_id', household_id::text, true) FROM app.student_profile "
                     "WHERE id = %s", (PROFILE_A,))
        assert conn.execute("SELECT app.erase_household_data()").fetchone()[0] > 0
        conn.rollback()

    alembic(stack.owner_dsn, "upgrade", "head")
    assert stack.api.get(URL, headers=h).json()["goal"] is None
