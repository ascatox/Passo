"""Passaggio a Neon: archivio S3 simulato e Supabase Auth nel container, senza rete né database."""

from __future__ import annotations

import json
import re
import uuid
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

import httpx
import jwt
import pytest

from passo_core.blobs import BlobStoreError, S3BlobStore, blob_store
from passo_core.settings import Settings
from passo_db import integrated_auth

SECRET = "segreto-di-prova-0123456789-0123456789"


class FakeS3:
    def __init__(self, bucket: str = "sources", page: int = 2):
        self.bucket, self.page = bucket, page
        self.objects: dict[str, bytes] = {}
        self.requests: list[httpx.Request] = []

    @staticmethod
    def _error(status: int, code: str) -> httpx.Response:
        return httpx.Response(status, text=f"<Error><Code>{code}</Code></Error>")

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        _, bucket, *rest = req.url.path.split("/", 2)
        key = rest[0] if rest else ""
        if bucket != self.bucket:
            return self._error(404, "NoSuchBucket")
        if req.method == "PUT":
            self.objects[key] = req.content
            return httpx.Response(200)
        if req.method == "DELETE":
            self.objects.pop(key, None)
            return httpx.Response(204)
        if key:
            return httpx.Response(200, content=self.objects[key]) if key in self.objects else self._error(404, "NoSuchKey")
        q = {k: v[0] for k, v in parse_qs(req.url.query.decode()).items()}
        names = sorted(k for k in self.objects if k.startswith(q.get("prefix", "")))
        start = int(q.get("continuation-token", 0))
        more = start + self.page < len(names)
        body = "".join(f"<Contents><Key>{escape(n)}</Key></Contents>" for n in names[start:start + self.page])
        token = f"<NextContinuationToken>{start + self.page}</NextContinuationToken>" if more else ""
        return httpx.Response(200, text='<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                                        f"{body}{token}</ListBucketResult>")


def store(fake, bucket: str = "sources") -> S3BlobStore:
    return S3BlobStore("https://br-x.storage.eu-central-1.aws.neon.tech/", "eu-central-1", "id", "segretissima", bucket,
                       client=httpx.Client(transport=httpx.MockTransport(fake)))


def test_s3_roundtrip_and_paged_listing():
    fake = FakeS3()
    s = store(fake)
    hh = uuid.uuid4()
    ids = [uuid.uuid4() for _ in range(5)]
    assert s.get(hh, ids[0]) is None and not s.exists(hh, ids[0])
    for i in ids:
        s.put(hh, i, b"uno")
    s.put(hh, ids[0], b"due")
    fake.objects["altro/file.txt"] = b"x"  # nomi non nostri: ignorati
    assert s.get(hh, ids[0]) == b"due" and s.exists(hh, ids[0])
    assert sorted(s.objects()) == sorted((hh, i) for i in ids)
    s.delete(hh, ids[0])
    s.delete(hh, ids[0])
    assert not s.exists(hh, ids[0]) and s.get(hh, ids[0]) is None
    for r in fake.requests:
        assert re.fullmatch(r"AWS4-HMAC-SHA256 Credential=id/\d{8}/eu-central-1/s3/aws4_request, "
                            r"SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature=[0-9a-f]{64}",
                            r.headers["authorization"])
        assert "segretissima" not in str(r.headers)


def test_s3_wrong_bucket_is_never_an_absent_object():
    s = store(FakeS3(), bucket="sbagliato")
    for call in (s.get, s.exists, s.delete):
        with pytest.raises(BlobStoreError):
            call(uuid.uuid4(), uuid.uuid4())
    with pytest.raises(BlobStoreError):
        list(s.objects())


def test_s3_network_error_is_oserror():
    def boom(req):
        raise httpx.ConnectError("giù")

    with pytest.raises(OSError):
        store(boom).put(uuid.uuid4(), uuid.uuid4(), b"x")


def test_settings_for_neon():
    base = dict(env="staging", url_signing_secret="s" * 32, service_token="t", blob_backend="s3",
                auth_jwks_url="http://127.0.0.1:9999/.well-known/jwks.json")
    s3 = dict(s3_endpoint="https://x", s3_region="eu-central-1", s3_access_key_id="i", s3_secret_access_key="k")
    ok = Settings(**base, **s3)
    ok.validate()
    assert isinstance(blob_store(ok), S3BlobStore)
    with pytest.raises(RuntimeError, match="PASSO_S3"):
        Settings(**base, **{**s3, "s3_endpoint": "http://x"}).validate()
    with pytest.raises(RuntimeError, match="https"):  # http solo dentro il container, non su nomi che gli somigliano
        Settings(**{**base, "auth_jwks_url": "http://127.0.0.1.esempio.it/jwks"}, **s3).validate()


def test_auth_secret_gives_stable_separate_values():
    a, b, other = (integrated_auth.derive(x) for x in (SECRET, SECRET, SECRET + "x"))
    assert a == b and a.signing_jwk != other.signing_jwk
    assert len({a.admin_secret, a.db_password, a.signing_jwk["d"]}) == 3
    token = jwt.encode({"sub": "x"}, jwt.PyJWK(a.signing_jwk).key, algorithm="ES256")
    public = jwt.PyJWK({k: v for k, v in a.signing_jwk.items() if k != "d"})
    assert jwt.decode(token, public.key, algorithms=["ES256"]) == {"sub": "x"}
    with pytest.raises(SystemExit):
        integrated_auth.derive("corta")


def test_auth_server_env():
    env = integrated_auth.server_env({
        "PASSO_AUTH_SECRET": SECRET, "RENDER_EXTERNAL_URL": "https://passo.example",
        "PASSO_CORE_DATABASE_URL": "postgresql://passo_core:pw@ep-a-b-pooler.eu-central-1.aws.neon.tech/neondb"
                                   "?sslmode=require&channel_binding=require"})
    url = env["GOTRUE_DB_DATABASE_URL"]
    assert re.fullmatch(r"postgres://passo_auth:[0-9a-f]{64}@ep-a-b\.eu-central-1\.aws\.neon\.tech/neondb\?sslmode=require", url)
    assert env["GOTRUE_DISABLE_SIGNUP"] == "true"
    signing = [k for k in json.loads(env["GOTRUE_JWT_KEYS"]) if "sign" in k["key_ops"]]
    assert [k["alg"] for k in signing] == ["ES256"]
