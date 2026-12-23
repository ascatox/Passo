"""Identità (B08): token di Supabase Auth -> sub -> membership nel database -> contesto.

Il core accetta solo access token di utenti (`role = authenticated`) con firma, `aud`, `iss` ed `exp`
validi. I permessi non vengono mai dai claim: a ogni richiesta la famiglia si ricava da app.member,
così una revoca vale alla richiesta successiva anche con un token non ancora scaduto (TI06).
Il browser non sceglie mai la famiglia.
"""

from __future__ import annotations

import hmac
import json
import threading
import time
import urllib.request
from datetime import UTC, datetime
from uuid import UUID

import jwt
from fastapi import Header, Request

from passo_contracts.errors import ErrorCode

from .db import Principal
from .errors import ApiError
from .settings import Settings

ALGORITHMS = ["HS256"]
# Auth ospitata (B22): chiavi asimmetriche pubblicate su /auth/v1/.well-known/jwks.json. Mai HS256 con JWKS:
# un token firmato col segreto condiviso (anon, service_role legacy) non è accettato.
JWKS_ALGORITHMS = ["ES256", "RS256"]


class JwksCache:
    """Chiavi pubbliche di Supabase Auth, ricaricate ogni `ttl_s` o subito se arriva un `kid` sconosciuto
    (rotazione), al massimo una volta ogni `min_refetch_s` per non farsi usare come amplificatore."""

    def __init__(self, url: str, *, ttl_s: float = 600, min_refetch_s: float = 30, fetch=None, clock=time.monotonic):
        self.url = url
        self.ttl_s = ttl_s
        self.min_refetch_s = min_refetch_s
        self._fetch = fetch or self._http_get
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._loaded_at: float | None = None
        self._lock = threading.Lock()

    def _http_get(self) -> dict:
        with urllib.request.urlopen(self.url, timeout=5) as res:  # noqa: S310 (URL da configurazione, https)
            return json.loads(res.read())

    def _refresh(self) -> None:
        data = self._fetch()
        keys = {}
        for jwk in data.get("keys", []):
            if jwk.get("kid") and jwk.get("alg") in JWKS_ALGORITHMS:
                keys[jwk["kid"]] = jwt.PyJWK(jwk)
        self._keys = keys
        self._loaded_at = self._clock()

    def key(self, kid: str | None) -> jwt.PyJWK:
        with self._lock:
            now = self._clock()
            stale = self._loaded_at is None or now - self._loaded_at > self.ttl_s
            unknown = kid not in self._keys and (self._loaded_at is None or now - self._loaded_at > self.min_refetch_s)
            if stale or unknown:
                try:
                    self._refresh()
                except (OSError, ValueError) as exc:
                    if not self._keys:
                        raise ApiError(503, ErrorCode.UNAUTHENTICATED) from exc  # Auth irraggiungibile
            found = self._keys.get(kid or "")
        if found is None:
            raise ApiError(401, ErrorCode.UNAUTHENTICATED)
        return found


_jwks: dict[str, JwksCache] = {}


def jwks_for(url: str) -> JwksCache:
    if url not in _jwks:
        _jwks[url] = JwksCache(url)
    return _jwks[url]


def _decode(settings: Settings, token: str) -> dict:
    common = {"audience": settings.auth_audience, "issuer": settings.auth_issuer,
              "options": {"require": ["sub", "exp", "iss", "aud"]}, "leeway": 5}
    if settings.auth_jwks_url:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError as exc:
            raise ApiError(401, ErrorCode.UNAUTHENTICATED) from exc
        key = jwks_for(settings.auth_jwks_url).key(kid)
        return jwt.decode(token, key.key, algorithms=[key.algorithm_name], **common)
    return jwt.decode(token, settings.auth_jwt_secret, algorithms=ALGORITHMS, **common)


def verify_token(settings: Settings, token: str) -> Principal:
    try:
        claims = _decode(settings, token)
    except jwt.PyJWTError as exc:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED) from exc
    # anon e service_role non sono identità di utenti (in locale sono firmati con lo stesso segreto).
    if claims.get("role") != "authenticated":
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
    try:
        user = UUID(str(claims["sub"]))
    except ValueError as exc:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED) from exc
    email = claims.get("email")
    return Principal(user_id=user, password_at=_password_at(claims),
                     email=email.strip().lower() if isinstance(email, str) and email.strip() else None)


def _password_at(claims: dict) -> datetime | None:
    """Quando l'utente ha inserito la password l'ultima volta (amr di Supabase Auth). Il refresh del token non
    la rinnova: serve un nuovo accesso con password."""
    times = [m.get("timestamp") for m in claims.get("amr") or []
             if isinstance(m, dict) and m.get("method") == "password"]
    times = [t for t in times if isinstance(t, int | float) and not isinstance(t, bool)]
    return datetime.fromtimestamp(max(times), UTC) if times else None


def principal(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
    return verify_token(request.app.state.settings, authorization.removeprefix("Bearer ").strip())


def service(request: Request, x_passo_service_token: str | None = Header(default=None)) -> None:
    """Autenticazione dell'API interna (S1-01): header X-Passo-Service-Token."""
    expected = request.app.state.settings.service_token
    if not x_passo_service_token or not hmac.compare_digest(x_passo_service_token, expected):
        raise ApiError(401, ErrorCode.UNAUTHENTICATED)
