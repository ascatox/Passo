"""Identità demo locali (S1-08).

POST /dev/login emette un JWT firmato HMAC dal core, solo con PASSO_ENV=local|test.
La verifica segue lo stesso percorso del futuro token Supabase: firma -> sub ->
membership (nel database) -> contesto. Il browser non sceglie mai la famiglia.
"""

from __future__ import annotations

import hmac
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Header, Request

from passo_contracts.errors import ErrorCode

from .db import Principal
from .errors import ApiError

ISSUER = "passo-core-dev"
AUDIENCE = "passo"
TTL = timedelta(hours=12)


def issue_token(secret: str, actor: str, now: datetime | None = None) -> tuple[str, datetime]:
    now = now or datetime.now(UTC)
    exp = now + TTL
    token = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": actor, "iat": now, "exp": exp}, secret,
                       algorithm="HS256")
    return token, exp


def verify_token(secret: str, token: str) -> Principal:
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
                            options={"require": ["sub", "exp", "iss", "aud"]})
    except jwt.PyJWTError as exc:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED) from exc
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
    return Principal(actor=sub)


def principal(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
    return verify_token(request.app.state.settings.dev_jwt_secret, authorization.removeprefix("Bearer ").strip())


def service(request: Request, x_passo_service_token: str | None = Header(default=None)) -> None:
    """Autenticazione dell'API interna (S1-01): header X-Passo-Service-Token."""
    expected = request.app.state.settings.service_token
    if not x_passo_service_token or not hmac.compare_digest(x_passo_service_token, expected):
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
