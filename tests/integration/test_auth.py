"""B08 · login Supabase: validazione del token, membership a ogni richiesta, revoca; S1-01 confini dell'API interna.

I token sono costruiti con la stessa forma e lo stesso segreto di Supabase Auth locale. La prova con il
servizio vero (GoTrue in compose) è in test_supabase_live.py e parte solo se PASSO_TEST_AUTH_URL è impostato.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import replace

from fastapi.testclient import TestClient

from passo_core.app import create_public_app

from .conftest import ACTOR_IDS, Stack, owner_query, supabase_token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_dev_login_removed(stack: Stack) -> None:
    """L'identità demo dello Sprint 1 non esiste più, in nessun ambiente."""
    assert stack.api.post("/dev/login", json={"actor": "profilo-a"}).status_code == 404
    local = TestClient(create_public_app(replace(stack.settings, env="local"), stack.api.app.state.db))
    assert local.post("/dev/login", json={"actor": "profilo-a"}).status_code == 404


def test_valid_token_resolves_household(stack: Stack) -> None:
    me = stack.api.get("/v1/me", headers=stack.login("profilo-a")).json()
    assert me["householdLabel"] == "Famiglia di prova 1"
    assert [p["alias"] for p in me["profiles"]] == ["Profilo A"]
    me_b = stack.api.get("/v1/me", headers=stack.login("profilo-b")).json()
    assert me_b["householdLabel"] == "Famiglia di prova 2"


def test_invalid_tokens_are_401(stack: Stack) -> None:
    sub = ACTOR_IDS["profilo-a"]
    good = supabase_token(sub)
    head, payload, sig = good.split(".")
    cases = {
        "firma alterata": f"{head}.{payload}.{sig[:-2]}xx",
        "altro segreto": supabase_token(sub, secret="another-secret-0123456789abcdef-xyz"),
        "scaduto": supabase_token(sub, ttl=-120),
        "audience sbagliata": supabase_token(sub, aud="other"),
        "issuer sbagliato": supabase_token(sub, iss="https://altro.supabase.co/auth/v1"),
        "ruolo anon": supabase_token(sub, role="anon"),
        "ruolo service_role": supabase_token(sub, role="service_role"),
        "senza sub": supabase_token(None),
        "sub non uuid": supabase_token("profilo-a"),
        "alg none": f"{head}.{payload}.",
    }
    for name, token in cases.items():
        r = stack.api.get("/v1/me", headers=bearer(token))
        assert r.status_code == 401, name
        assert r.headers["content-type"].startswith("application/problem+json")
    assert stack.api.get("/v1/me").status_code == 401
    assert stack.api.get("/v1/me", headers={"Authorization": good}).status_code == 401  # manca «Bearer»


def test_valid_user_without_membership_is_403(stack: Stack) -> None:
    r = stack.api.get("/v1/me", headers=bearer(supabase_token(str(uuid.uuid4()))))
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"


def test_permissions_never_come_from_claims(stack: Stack) -> None:
    """Claim o header inventati non cambiano la famiglia: conta solo app.member."""
    token = supabase_token(ACTOR_IDS["profilo-a"], app_metadata={"household_id": str(uuid.uuid4()), "role": "admin"},
                           household_id="00000000-0000-4000-8000-0000000000f2")
    headers = {**bearer(token), "X-Household-Id": "00000000-0000-4000-8000-0000000000f2"}
    assert stack.api.get("/v1/me", headers=headers).json()["householdLabel"] == "Famiglia di prova 1"


def test_ti06_revocation_applies_to_next_request(stack: Stack) -> None:
    """TI06: membership revocata, token ancora valido per un'ora: la richiesta successiva riceve 403."""
    headers = stack.login("profilo-b")
    assert stack.api.get("/v1/me", headers=headers).status_code == 200
    owner_query(stack.owner_dsn, "UPDATE app.member SET revoked_at = now() WHERE actor_id = %s RETURNING 1",
                (ACTOR_IDS["profilo-b"],))
    for path in ("/v1/me", "/v1/drafts", "/v1/agenda", "/v1/profiles", "/v1/commitments"):
        assert stack.api.get(path, headers=headers).status_code == 403, path
    # L'altra famiglia non è toccata dalla revoca.
    assert stack.api.get("/v1/me", headers=stack.login("profilo-a")).status_code == 200


def test_token_close_to_expiry_still_checked_per_request(stack: Stack) -> None:
    headers = bearer(supabase_token(ACTOR_IDS["profilo-a"], ttl=2))
    assert stack.api.get("/v1/me", headers=headers).status_code == 200
    time.sleep(8)  # oltre la tolleranza di 5 s sull'orologio
    assert stack.api.get("/v1/me", headers=headers).status_code == 401


def test_internal_routes_absent_from_public_app(stack: Stack) -> None:
    job = str(uuid.uuid4())
    body = {"attempt": 1, "token": str(uuid.uuid4()), "outcome": "OK", "envelope": {"drafts": []}}
    assert stack.api.post(f"/internal/v1/jobs/{job}/complete", json=body).status_code == 404
    assert stack.api.post(f"/internal/v1/jobs/{job}/source", json=body).status_code == 404


def test_internal_requires_service_token(stack: Stack) -> None:
    job = str(uuid.uuid4())
    body = {"attempt": 1, "token": str(uuid.uuid4()), "outcome": "OK", "envelope": {"drafts": []}}
    assert stack.internal.post(f"/internal/v1/jobs/{job}/complete", json=body).status_code == 401
    r = stack.internal.post(f"/internal/v1/jobs/{job}/complete", json=body,
                            headers={"X-Passo-Service-Token": "wrong"})
    assert r.status_code == 401
    r = stack.internal.post(f"/internal/v1/jobs/{job}/complete", json=body,
                            headers={"X-Passo-Service-Token": stack.worker.s.service_token})
    assert r.status_code == 404  # token di tentativo sconosciuto: nessuna famiglia risolta


def test_ai_requires_service_token(stack: Stack) -> None:
    assert stack.ai.post("/internal/v1/extract", json={}).status_code == 401
    assert stack.ai.get("/internal/v1/stats").status_code == 401
