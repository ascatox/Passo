"""Uscita dalla simulazione · famiglia vera accanto a quelle di prova.

HH01 le famiglie del seed sono di prova (synthetic): l'app mostra la scritta «Simulazione» solo lì.
HH02 senza invito un account nuovo resta fuori: 403 FORBIDDEN, e non può creare una famiglia.
HH03 l'adulto invitato crea la sua famiglia: un profilo, nessun dato di esempio, non di prova; una sola volta.
HH04 la famiglia vera è isolata da quelle di prova, in entrambe le direzioni.
HH05 nome e pseudonimo obbligatori; l'email dell'invito non dipende da maiuscole e spazi.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from .conftest import ACTOR_IDS, Stack, owner_query, supabase_token

INVITED = "genitore@esempio.test"
BODY = {"householdLabel": "Famiglia Rossi", "studentAlias": "Leo"}


def headers(sub: str, email: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {supabase_token(sub, email=email)}"}


@pytest.fixture
def invited_stack(make_stack) -> Stack:
    return make_stack(household_invites_raw=f" Altro@esempio.test , {INVITED.upper()} ")


@pytest.fixture
def new_user(owner_dsn: str) -> Iterator[str]:
    """Utente di Supabase Auth senza famiglia; alla fine si cancella tutto ciò che ha creato."""
    sub = str(uuid.uuid4())
    yield sub
    with psycopg.connect(owner_dsn, autocommit=True) as conn:
        hids = [r[0] for r in conn.execute("SELECT household_id FROM app.member WHERE actor_id = %s", (sub,))]
        for hid in hids:
            conn.execute("SELECT set_config('passo.household_id', %s, false)", (str(hid),))
            conn.execute("DELETE FROM app.commitment WHERE household_id = %s", (hid,))
            conn.execute("DELETE FROM ingest.idempotency WHERE household_id = %s", (hid,))
            conn.execute("DELETE FROM app.student_profile WHERE household_id = %s", (hid,))
            conn.execute("DELETE FROM app.member WHERE household_id = %s", (hid,))
            conn.execute("DELETE FROM app.household WHERE id = %s", (hid,))
        conn.execute("DELETE FROM app.actor WHERE id = %s", (sub,))


def test_hh01_seed_households_are_synthetic(stack: Stack):
    for actor in ("profilo-a", "profilo-b"):
        r = stack.api.get("/v1/me", headers=headers(ACTOR_IDS[actor], None))
        assert r.status_code == 200 and r.json()["synthetic"] is True


def test_hh02_without_invite_no_household(invited_stack: Stack, new_user: str):
    h = headers(new_user, "sconosciuto@esempio.test")
    r = invited_stack.api.get("/v1/me", headers=h)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"
    r = invited_stack.api.post("/v1/household", headers=h, json=BODY)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"
    # Senza email nel token, e senza inviti configurati, nemmeno.
    assert invited_stack.api.post("/v1/household", headers=headers(new_user, None), json=BODY).status_code == 403
    assert owner_query(invited_stack.owner_dsn, "SELECT count(*) FROM app.member WHERE actor_id = %s",
                       (new_user,))[0][0] == 0


def test_hh02_no_invites_configured_nobody_creates(make_stack, new_user: str):
    closed = make_stack(household_invites_raw="")
    r = closed.api.post("/v1/household", headers=headers(new_user, INVITED), json=BODY)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"
    assert closed.api.get("/v1/me", headers=headers(new_user, INVITED)).json()["code"] == "FORBIDDEN"


def test_hh03_invited_adult_creates_household_once(invited_stack: Stack, new_user: str):
    h = headers(new_user, INVITED)
    r = invited_stack.api.get("/v1/me", headers=h)
    assert r.status_code == 403 and r.json()["code"] == "HOUSEHOLD_MISSING"

    r = invited_stack.api.post("/v1/household", headers=h, json=BODY)
    assert r.status_code == 201, r.text
    me = r.json()
    assert me["householdLabel"] == "Famiglia Rossi" and me["synthetic"] is False
    assert [p["alias"] for p in me["profiles"]] == ["Leo"]

    r = invited_stack.api.get("/v1/me", headers=h)
    assert r.status_code == 200 and r.json()["synthetic"] is False
    # Nessun dato di esempio: agenda, fonti e attività vuote.
    assert invited_stack.api.get("/v1/commitments", headers=h).json() == []
    assert invited_stack.api.get("/v1/sources", headers=h).json() == []

    r = invited_stack.api.post("/v1/household", headers=h, json={**BODY, "householdLabel": "Seconda"})
    assert r.status_code == 409 and r.json()["code"] == "HOUSEHOLD_EXISTS"
    assert owner_query(invited_stack.owner_dsn, "SELECT count(*) FROM app.member WHERE actor_id = %s",
                       (new_user,))[0][0] == 1


def test_hh04_real_household_is_isolated(invited_stack: Stack, new_user: str):
    h = headers(new_user, INVITED)
    leo = invited_stack.api.post("/v1/household", headers=h, json=BODY).json()["profiles"][0]["id"]
    a = headers(ACTOR_IDS["profilo-a"], None)
    a_profile = invited_stack.api.get("/v1/me", headers=a).json()["profiles"][0]["id"]
    assert invited_stack.api.get(f"/v1/profiles/{leo}", headers=a).status_code == 404
    assert invited_stack.api.get(f"/v1/profiles/{a_profile}", headers=h).status_code == 404
    assert [p["alias"] for p in invited_stack.api.get("/v1/profiles", headers=a).json()] == ["Profilo A"]


@pytest.mark.parametrize("body", [{**BODY, "householdLabel": "  "}, {**BODY, "studentAlias": ""},
                                  {"householdLabel": "Famiglia"}])
def test_hh05_label_and_alias_required(invited_stack: Stack, new_user: str, body: dict):
    r = invited_stack.api.post("/v1/household", headers=headers(new_user, INVITED), json=body)
    assert r.status_code == 422


def test_hh05_invite_ignores_case_and_spaces(invited_stack: Stack, new_user: str):
    r = invited_stack.api.post("/v1/household", headers=headers(new_user, "  Genitore@Esempio.TEST "), json=BODY)
    assert r.status_code == 201
