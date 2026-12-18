"""Identità (B08): token di Supabase Auth -> sub -> membership nel database -> contesto.

Il core accetta solo access token di utenti (`role = authenticated`) con firma, `aud`, `iss` ed `exp`
validi. I permessi non vengono mai dai claim: a ogni richiesta la famiglia si ricava da app.member,
così una revoca vale alla richiesta successiva anche con un token non ancora scaduto (TI06).
Il browser non sceglie mai la famiglia.
"""

from __future__ import annotations

import hmac
from uuid import UUID

import jwt
from fastapi import Header, Request

from passo_contracts.errors import ErrorCode

from .db import Principal
from .errors import ApiError
from .settings import Settings

ALGORITHMS = ["HS256"]


def verify_token(settings: Settings, token: str) -> Principal:
    try:
        claims = jwt.decode(token, settings.auth_jwt_secret, algorithms=ALGORITHMS,
                            audience=settings.auth_audience, issuer=settings.auth_issuer,
                            options={"require": ["sub", "exp", "iss", "aud"]}, leeway=5)
    except jwt.PyJWTError as exc:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED) from exc
    # anon e service_role sono firmati con lo stesso segreto: non sono identità di utenti.
    if claims.get("role") != "authenticated":
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
    try:
        user = UUID(str(claims["sub"]))
    except ValueError as exc:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED) from exc
    return Principal(user_id=user)


def principal(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
    return verify_token(request.app.state.settings, authorization.removeprefix("Bearer ").strip())


def service(request: Request, x_passo_service_token: str | None = Header(default=None)) -> None:
    """Autenticazione dell'API interna (S1-01): header X-Passo-Service-Token."""
    expected = request.app.state.settings.service_token
    if not x_passo_service_token or not hmac.compare_digest(x_passo_service_token, expected):
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
