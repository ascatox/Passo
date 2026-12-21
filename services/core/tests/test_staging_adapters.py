"""B22 · adattatori per lo staging, senza rete: JWKS di Supabase Auth e bucket di Supabase Storage simulati."""

from __future__ import annotations

import json
import time
import uuid

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from passo_core import auth
from passo_core.blobs import BlobStoreError, SupabaseBlobStore
from passo_core.errors import ApiError
from passo_core.settings import Settings

ISS = "https://abcdefgh.supabase.co/auth/v1"
JWKS_URL = f"{ISS}/.well-known/jwks.json"


def _keypair(kid: str):
    priv = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(priv.public_key()))
    jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
    return priv, jwk


def _token(priv, kid: str, **over) -> str:
    claims = {"sub": str(uuid.uuid4()), "aud": "authenticated", "iss": ISS, "role": "authenticated",
              "exp": int(time.time()) + 600, **over}
    return jwt.encode(claims, priv, algorithm="ES256", headers={"kid": kid})


@pytest.fixture
def jwks(monkeypatch):
    """JWKS servito da una funzione: chiavi modificabili dal test, conteggio dei download."""
    state = {"keys": [], "fetches": 0, "now": 1000.0}

    def fetch():
        state["fetches"] += 1
        return {"keys": list(state["keys"])}

    cache = auth.JwksCache(JWKS_URL, fetch=fetch, clock=lambda: state["now"])
    monkeypatch.setitem(auth._jwks, JWKS_URL, cache)
    return state


def settings(**over) -> Settings:
    base = dict(env="staging", database_url="postgresql://unused@127.0.0.1:1/x", auth_jwks_url=JWKS_URL,
                auth_issuer=ISS, url_signing_secret="s" * 32, service_token="t")
    return Settings(**{**base, **over})


def test_jwks_accepts_es256_user_token(jwks):
    priv, jwk = _keypair("k1")
    jwks["keys"] = [jwk]
    tok = _token(priv, "k1")
    assert auth.verify_token(settings(), tok).user_id == uuid.UUID(jwt.decode(tok, options={"verify_signature": False})["sub"])


@pytest.mark.parametrize("over", [{"role": "service_role"}, {"aud": "altro"}, {"iss": "https://x.supabase.co/auth/v1"},
                                  {"exp": int(time.time()) - 60}])
def test_jwks_rejects_bad_claims(jwks, over):
    priv, jwk = _keypair("k1")
    jwks["keys"] = [jwk]
    with pytest.raises(ApiError) as e:
        auth.verify_token(settings(), _token(priv, "k1", **over))
    assert e.value.status == 401


def test_jwks_rejects_hs256_and_foreign_keys(jwks):
    priv, jwk = _keypair("k1")
    jwks["keys"] = [jwk]
    hs = jwt.encode({"sub": str(uuid.uuid4()), "aud": "authenticated", "iss": ISS, "role": "authenticated",
                     "exp": int(time.time()) + 600}, "x" * 32, algorithm="HS256", headers={"kid": "k1"})
    other, _ = _keypair("k1")  # stesso kid, chiave diversa
    for tok in (hs, _token(other, "k1")):
        with pytest.raises(ApiError) as e:
            auth.verify_token(settings(), tok)
        assert e.value.status == 401


def test_jwks_rotation_refetches_once_for_unknown_kid(jwks):
    p1, j1 = _keypair("k1")
    p2, j2 = _keypair("k2")
    jwks["keys"] = [j1]
    auth.verify_token(settings(), _token(p1, "k1"))
    assert jwks["fetches"] == 1
    jwks["keys"] = [j1, j2]  # nuova chiave pubblicata
    with pytest.raises(ApiError):  # entro min_refetch_s non si riscarica a ogni kid sconosciuto
        auth.verify_token(settings(), _token(p2, "k2"))
    jwks["now"] += 31
    auth.verify_token(settings(), _token(p2, "k2"))
    assert jwks["fetches"] == 2
    auth.verify_token(settings(), _token(p1, "k1"))  # in cache
    assert jwks["fetches"] == 2


def test_jwks_unreachable_without_cache_is_503(monkeypatch):
    def down():
        raise OSError("rete")

    monkeypatch.setitem(auth._jwks, JWKS_URL, auth.JwksCache(JWKS_URL, fetch=down))
    priv, _ = _keypair("k1")
    with pytest.raises(ApiError) as e:
        auth.verify_token(settings(), _token(priv, "k1"))
    assert e.value.status == 503


def test_settings_require_jwks_outside_local():
    with pytest.raises(RuntimeError, match="JWKS"):
        settings(auth_jwks_url="", auth_jwt_secret="x" * 32).validate()
    with pytest.raises(RuntimeError, match="https"):
        settings(auth_jwks_url="http://abcdefgh.supabase.co/auth/v1/.well-known/jwks.json").validate()
    with pytest.raises(RuntimeError, match="PASSO_SUPABASE"):
        settings(blob_backend="supabase").validate()
    settings(blob_backend="supabase", supabase_url="https://abcdefgh.supabase.co", supabase_secret_key="sb_secret_x").validate()
    Settings(env="local", auth_jwt_secret="x" * 32, url_signing_secret="s" * 32, service_token="t").validate()


def test_core_accepts_live_ai_mode():
    """Fase 6b: con PASSO_AI_MODE=LIVE (condivisa con passo-ai nello staging gratuito) il core deve partire."""
    settings(ai_mode="LIVE").validate()
    with pytest.raises(RuntimeError, match="PASSO_AI_MODE"):
        settings(ai_mode="ALTRO").validate()


# --- Supabase Storage simulato -------------------------------------------------------------------------------


class FakeStorage:
    """Il minimo dell'API /storage/v1 che usa il core, con le stesse risposte d'errore di Storage."""

    def __init__(self, key: str):
        self.key = key
        self.objects: dict[str, bytes] = {}
        self.seen_headers: list[httpx.Headers] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.seen_headers.append(req.headers)
        if req.headers.get("apikey") != self.key:
            return httpx.Response(401, json={"statusCode": "401", "error": "Unauthorized"})
        path = req.url.path.removeprefix("/storage/v1/object/")
        if req.method == "POST" and path.startswith("list/sources"):
            body = json.loads(req.content)
            prefix = body["prefix"]
            names = sorted({k[len(prefix):].split("/")[0] for k in self.objects if k.startswith(prefix)})
            page = names[body["offset"]: body["offset"] + body["limit"]]
            return httpx.Response(200, json=[{"name": n, "id": None} for n in page])
        if req.method == "POST" and path.startswith("sources/"):
            if req.headers.get("x-upsert") != "true" and path in self.objects:
                return httpx.Response(400, json={"statusCode": "409", "error": "Duplicate"})
            self.objects[path.removeprefix("sources/")] = req.content
            return httpx.Response(200, json={"Key": path})
        if req.method in ("GET", "HEAD") and path.startswith("authenticated/sources/"):
            key = path.removeprefix("authenticated/sources/")
            if key not in self.objects:
                return httpx.Response(400, json={"statusCode": "404", "error": "not_found", "message": "Object not found"})
            return httpx.Response(200, content=self.objects[key] if req.method == "GET" else b"")
        if req.method == "DELETE" and path == "sources":
            for p in json.loads(req.content)["prefixes"]:
                self.objects.pop(p, None)
            return httpx.Response(200, json=[])
        return httpx.Response(500)


def store(fake: FakeStorage, key: str) -> SupabaseBlobStore:
    s = SupabaseBlobStore("https://abcdefgh.supabase.co/", key, "sources",
                          client=httpx.Client(transport=httpx.MockTransport(fake), base_url="https://abcdefgh.supabase.co"))
    s.PAGE = 2  # forza la paginazione
    return s


def test_supabase_store_roundtrip_and_sweep_listing():
    fake = FakeStorage("sb_secret_abc")
    s = store(fake, "sb_secret_abc")
    hh, a, b, c = (uuid.uuid4() for _ in range(4))
    assert s.get(hh, a) is None and not s.exists(hh, a)
    s.put(hh, a, b"uno")
    s.put(hh, a, b"due")  # sostituzione (upsert)
    s.put(hh, b, b"x")
    s.put(hh, c, b"y")
    assert s.get(hh, a) == b"due" and s.exists(hh, a)
    assert set(fake.objects) == {f"{hh}/{x}/original" for x in (a, b, c)}
    assert sorted(s.objects()) == sorted((hh, x) for x in (a, b, c))
    s.delete(hh, a)
    s.delete(hh, a)  # idempotente
    assert not s.exists(hh, a) and len(fake.objects) == 2
    # chiave nuova (sb_secret_…): solo apikey, mai in Authorization
    assert all("authorization" not in h for h in fake.seen_headers)


def test_supabase_store_legacy_service_role_goes_in_authorization_too():
    legacy = "eyJhbGciOiJIUzI1NiJ9.e30.x"
    fake = FakeStorage(legacy)
    store(fake, legacy).put(uuid.uuid4(), uuid.uuid4(), b"z")
    assert fake.seen_headers[-1]["authorization"] == f"Bearer {legacy}"


def test_supabase_store_errors_are_never_absent_objects():
    s = store(FakeStorage("giusta"), "sbagliata")
    with pytest.raises(BlobStoreError, match="401"):
        s.get(uuid.uuid4(), uuid.uuid4())
    with pytest.raises(BlobStoreError):
        list(s.objects())


def test_supabase_store_network_error_is_oserror():
    def boom(req):
        raise httpx.ConnectError("giù")

    s = SupabaseBlobStore("https://abcdefgh.supabase.co", "k", "sources", client=httpx.Client(transport=httpx.MockTransport(boom)))
    with pytest.raises(OSError):
        s.delete(uuid.uuid4(), uuid.uuid4())
