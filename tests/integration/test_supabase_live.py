"""B08 · login reale con Supabase Auth locale (GoTrue in compose), dal servizio al contesto di famiglia.

Parte se Supabase Auth risponde su PASSO_TEST_AUTH_URL (predefinito http://127.0.0.1:9999, `make up` o
`docker compose up -d auth`); altrimenti viene saltato e lo dice. Il segreto deve essere quello di compose.
Gli account vengono creati (o ritrovati) con gli stessi id fissi del seed, come fa `make seed`.
"""

from __future__ import annotations

import os
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from passo_core.app import create_public_app
from passo_db import seed as seed_mod
from passo_db import seed_auth

from .conftest import ACTOR_IDS, Stack, owner_query, supabase_token

AUTH_URL = os.environ.get("PASSO_TEST_AUTH_URL", "http://127.0.0.1:9999").rstrip("/")
SECRET = os.environ.get("PASSO_TEST_AUTH_JWT_SECRET", "dev-only-supabase-jwt-secret-0123456789abcdef")
PASSWORD = os.environ.get("PASSO_DEMO_PASSWORD", seed_auth.DEFAULT_PASSWORD)  # stessa di make seed


@pytest.fixture(scope="module")
def gotrue() -> str:
    try:
        httpx.get(f"{AUTH_URL}/health", timeout=2).raise_for_status()
    except httpx.HTTPError:
        if os.environ.get("PASSO_TEST_AUTH_REQUIRED") == "1":  # in CI: il servizio deve esserci
            pytest.fail(f"Supabase Auth locale non raggiungibile su {AUTH_URL}")
        pytest.skip(f"Supabase Auth locale non raggiungibile su {AUTH_URL} (make up)")
    seed_auth.seed_users(seed_mod.ACTORS, base=AUTH_URL, secret=SECRET, password=PASSWORD)
    return AUTH_URL


@pytest.fixture
def live_api(stack: Stack) -> TestClient:
    return TestClient(create_public_app(replace(stack.settings, auth_jwt_secret=SECRET), stack.api.app.state.db))


def password_login(email: str, password: str = PASSWORD) -> httpx.Response:
    return httpx.post(f"{AUTH_URL}/token?grant_type=password", json={"email": email, "password": password}, timeout=10)


def test_live_login_reaches_household(gotrue: str, live_api: TestClient) -> None:
    for handle, label in (("profilo-a", "Famiglia di prova 1"), ("profilo-b", "Famiglia di prova 2")):
        r = password_login(seed_auth.email_for(handle))
        assert r.status_code == 200, r.text
        session = r.json()
        assert session["user"]["id"] == ACTOR_IDS[handle]
        me = live_api.get("/v1/me", headers={"Authorization": f"Bearer {session['access_token']}"})
        assert me.status_code == 200 and me.json()["householdLabel"] == label


def test_live_wrong_password_and_signup_disabled(gotrue: str) -> None:
    assert password_login(seed_auth.email_for("profilo-a"), "sbagliata-0000").status_code == 400
    r = httpx.post(f"{AUTH_URL}/signup", json={"email": "nuovo@passo.test", "password": "qualcosa-1234"}, timeout=10)
    assert r.status_code in (400, 403, 422)  # registrazioni disattivate


def test_live_refresh_and_logout(gotrue: str, live_api: TestClient) -> None:
    session = password_login(seed_auth.email_for("profilo-a")).json()
    r = httpx.post(f"{AUTH_URL}/token?grant_type=refresh_token", json={"refresh_token": session["refresh_token"]},
                   timeout=10)
    assert r.status_code == 200
    fresh = r.json()
    headers = {"Authorization": f"Bearer {fresh['access_token']}"}
    assert live_api.get("/v1/me", headers=headers).status_code == 200
    out = httpx.post(f"{AUTH_URL}/logout", headers=headers, timeout=10)
    assert out.status_code == 204
    again = httpx.post(f"{AUTH_URL}/token?grant_type=refresh_token", json={"refresh_token": fresh["refresh_token"]},
                       timeout=10)
    assert again.status_code == 400  # sessione chiusa: niente nuovi token


def test_live_ti06_revocation_with_real_token(gotrue: str, live_api: TestClient, stack: Stack) -> None:
    token = password_login(seed_auth.email_for("profilo-b")).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert live_api.get("/v1/me", headers=headers).status_code == 200
    owner_query(stack.owner_dsn, "UPDATE app.member SET revoked_at = now() WHERE actor_id = %s RETURNING 1",
                (ACTOR_IDS["profilo-b"],))
    assert live_api.get("/v1/me", headers=headers).status_code == 403


def test_live_service_and_anon_keys_are_not_users(gotrue: str, live_api: TestClient) -> None:
    """Chiavi anon e service_role: firma e issuer validi, ma non sono utenti."""
    for role in ("anon", "service_role"):
        key = supabase_token(ACTOR_IDS["profilo-a"], secret=SECRET, role=role)
        assert live_api.get("/v1/me", headers={"Authorization": f"Bearer {key}"}).status_code == 401
