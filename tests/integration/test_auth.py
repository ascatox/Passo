"""S1-08 identità demo e S1-01 confini dell'API interna."""

from __future__ import annotations

import uuid

import jwt
from fastapi.testclient import TestClient

from passo_core.app import create_public_app

from .conftest import JWT_SECRET, Stack, owner_query


def test_dev_login_disabled_outside_local(stack: Stack, db) -> None:
    from dataclasses import replace

    staging = TestClient(create_public_app(replace(stack.settings, env="staging"), db))
    assert staging.post("/dev/login", json={"actor": "profilo-a"}).status_code == 404


def test_unknown_actor_cannot_login(stack: Stack) -> None:
    r = stack.api.post("/dev/login", json={"actor": "famiglia-b"})
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")


def test_tampered_token_is_401(stack: Stack) -> None:
    token = stack.login()["Authorization"].removeprefix("Bearer ")
    head, payload, sig = token.split(".")
    forged = jwt.encode({"iss": "passo-core-dev", "aud": "passo", "sub": "profilo-b", "exp": 4102444800},
                        "another-secret-0123456789abcdef", algorithm="HS256")
    for bad in (f"{head}.{payload}.{sig[:-2]}xx", forged):
        r = stack.api.get("/v1/me", headers={"Authorization": f"Bearer {bad}"})
        assert r.status_code == 401
    assert stack.api.get("/v1/me").status_code == 401


def test_client_cannot_choose_household(stack: Stack) -> None:
    headers = {**stack.login("profilo-a"), "X-Demo-Actor": "profilo-b", "X-Household-Id": str(uuid.uuid4())}
    assert stack.api.get("/v1/me", headers=headers).json()["actor"] == "profilo-a"


def test_revoked_membership_is_403(stack: Stack) -> None:
    headers = stack.login("profilo-b")
    owner_query(stack.owner_dsn, "UPDATE app.member SET revoked_at = now() WHERE actor_id = "
                                 "(SELECT id FROM app.actor WHERE handle = 'profilo-b') RETURNING 1")
    assert stack.api.get("/v1/me", headers=headers).status_code == 403
    assert stack.api.get("/v1/drafts", headers=headers).status_code == 403


def test_token_without_sub_is_rejected(stack: Stack) -> None:
    t = jwt.encode({"iss": "passo-core-dev", "aud": "passo", "exp": 4102444800}, JWT_SECRET, algorithm="HS256")
    assert stack.api.get("/v1/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401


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
