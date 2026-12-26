"""BlobStore (B15, B19, B22): LocalBlobStore in locale; in staging S3BlobStore (Neon) o SupabaseBlobStore.

Percorsi come nell'architettura: {famiglia}/{fonte}/original. Solo il core legge e scrive; il browser riceve
i byte unicamente attraverso URL firmati e brevi del core, dopo il controllo di appartenenza (§3.15). Il bucket
di Supabase è privato e senza policy per anon e authenticated: solo la chiave segreta del core lo raggiunge.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlsplit
from uuid import UUID
from xml.etree import ElementTree

import httpx


class BlobStore(Protocol):
    def put(self, household_id: UUID, source_id: UUID, data: bytes) -> None: ...
    def get(self, household_id: UUID, source_id: UUID) -> bytes | None: ...
    def exists(self, household_id: UUID, source_id: UUID) -> bool: ...
    def delete(self, household_id: UUID, source_id: UUID) -> None: ...
    def objects(self) -> Iterator[tuple[UUID, UUID]]: ...


def _key(household_id: UUID, source_id: UUID) -> str:
    # UUID validati: nessun percorso deciso dal client.
    return f"{UUID(str(household_id))}/{UUID(str(source_id))}/original"


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, household_id: UUID, source_id: UUID) -> Path:
        # UUID validati: nessun percorso deciso dal client.
        return self.root / str(UUID(str(household_id))) / str(UUID(str(source_id)))

    def put(self, household_id: UUID, source_id: UUID, data: bytes) -> None:
        d = self._dir(household_id, source_id)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f".upload-{uuid.uuid4().hex}"
        tmp.write_bytes(data)
        os.replace(tmp, d / "original")  # sostituzione atomica: mai un oggetto a metà

    def get(self, household_id: UUID, source_id: UUID) -> bytes | None:
        try:
            return (self._dir(household_id, source_id) / "original").read_bytes()
        except FileNotFoundError:
            return None

    def exists(self, household_id: UUID, source_id: UUID) -> bool:
        return (self._dir(household_id, source_id) / "original").exists()

    def delete(self, household_id: UUID, source_id: UUID) -> None:
        shutil.rmtree(self._dir(household_id, source_id), ignore_errors=True)
        try:
            self._dir(household_id, source_id).parent.rmdir()  # cartella di famiglia vuota
        except OSError:
            pass

    def objects(self) -> Iterator[tuple[UUID, UUID]]:
        """Tutti gli oggetti presenti, per lo sweeper. Cartelle con nomi non validi: ignorate."""
        if not self.root.exists():
            return
        for hh in self.root.iterdir():
            for src in hh.iterdir() if hh.is_dir() else ():
                try:
                    yield UUID(hh.name), UUID(src.name)
                except ValueError:
                    continue


class BlobStoreError(OSError):
    """Storage non raggiungibile o risposta inattesa: mai trattato come «oggetto assente». È un OSError come
    gli errori del LocalBlobStore, così eliminazione e sweeper si comportano allo stesso modo."""


class SupabaseBlobStore:
    """Bucket privato di Supabase Storage (API REST /storage/v1). Nei log solo codici HTTP, mai percorsi."""

    PAGE = 1000

    def __init__(self, base_url: str, secret_key: str, bucket: str, *, client: httpx.Client | None = None) -> None:
        self.base = base_url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        headers = {"apikey": secret_key}
        if secret_key.startswith("eyJ"):  # chiave service_role legacy (JWT): va anche in Authorization
            headers["Authorization"] = f"Bearer {secret_key}"
        self.client = client or httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0))
        self.client.headers.update(headers)

    def _url(self, *parts: str) -> str:
        return "/".join([self.base, *parts])

    def _object(self, household_id: UUID, source_id: UUID) -> str:
        return self._url("object", quote(self.bucket), _key(household_id, source_id))

    def _req(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            return self.client.request(method, url, **kw)
        except httpx.HTTPError as exc:
            raise BlobStoreError(f"Storage non raggiungibile: {type(exc).__name__}") from None

    @staticmethod
    def _check(res: httpx.Response, *ok: int) -> None:
        if res.status_code not in ok:
            raise BlobStoreError(f"Storage HTTP {res.status_code}")

    def put(self, household_id: UUID, source_id: UUID, data: bytes) -> None:
        res = self._req("POST", self._object(household_id, source_id), content=data,
                               headers={"Content-Type": "application/octet-stream", "x-upsert": "true",
                                        "Cache-Control": "no-store"})
        self._check(res, 200, 201)

    def get(self, household_id: UUID, source_id: UUID) -> bytes | None:
        res = self._req("GET", self._url("object", "authenticated", quote(self.bucket), _key(household_id, source_id)))
        if res.status_code in (400, 404) and _not_found(res):
            return None
        self._check(res, 200)
        return res.content

    def exists(self, household_id: UUID, source_id: UUID) -> bool:
        res = self._req("HEAD", self._url("object", "authenticated", quote(self.bucket), _key(household_id, source_id)))
        if res.status_code in (400, 404):
            return False
        self._check(res, 200)
        return True

    def delete(self, household_id: UUID, source_id: UUID) -> None:
        res = self._req("DELETE", self._url("object", quote(self.bucket)),
                                  json={"prefixes": [_key(household_id, source_id)]})
        self._check(res, 200, 404)

    def _list(self, prefix: str) -> Iterator[dict]:
        offset = 0
        while True:
            res = self._req("POST", self._url("object", "list", quote(self.bucket)),
                                   json={"prefix": prefix, "limit": self.PAGE, "offset": offset,
                                         "sortBy": {"column": "name", "order": "asc"}})
            self._check(res, 200)
            page = res.json()
            yield from page
            if len(page) < self.PAGE:
                return
            offset += self.PAGE

    def objects(self) -> Iterator[tuple[UUID, UUID]]:
        """Tutti gli oggetti presenti, per lo sweeper. Cartelle con nomi non validi: ignorate."""
        for hh in list(self._list("")):
            try:
                hh_id = UUID(hh["name"])
            except (KeyError, ValueError):
                continue
            for src in list(self._list(f"{hh_id}/")):
                try:
                    yield hh_id, UUID(src["name"])
                except (KeyError, ValueError):
                    continue


def _not_found(res: httpx.Response) -> bool:
    # Storage risponde 400 con {"statusCode": "404", "error": "not_found"} per un oggetto assente.
    if res.status_code == 404:
        return True
    try:
        body = res.json()
    except ValueError:
        return False
    return str(body.get("statusCode")) == "404" or body.get("error") in {"not_found", "Not Found"}


class S3BlobStore:
    """Bucket privato compatibile con S3 (Neon Object Storage), indirizzi path-style. Nei log solo codici, mai percorsi.

    La firma SigV4 è scritta qui: servono cinque operazioni con chiavi fatte solo di UUID, non un SDK intero nei
    512 MB del container gratuito."""

    PAGE = 1000

    def __init__(self, endpoint: str, region: str, access_key_id: str, secret_access_key: str, bucket: str, *,
                 client: httpx.Client | None = None) -> None:
        self.base = endpoint.rstrip("/")
        self.host = urlsplit(self.base).netloc
        self.region, self.access_key_id, self._secret = region, access_key_id, secret_access_key
        self.bucket = bucket
        self.client = client or httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0))

    def _signed_headers(self, method: str, path: str, query: str, body: bytes) -> dict[str, str]:
        now = datetime.now(UTC)
        stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        digest = hashlib.sha256(body).hexdigest()
        signed = "host;x-amz-content-sha256;x-amz-date"
        canonical = "\n".join([method, path, query, f"host:{self.host}", f"x-amz-content-sha256:{digest}",
                               f"x-amz-date:{stamp}", "", signed, digest])
        scope = f"{day}/{self.region}/s3/aws4_request"
        to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        key = f"AWS4{self._secret}".encode()
        for part in (day, self.region, "s3", "aws4_request"):
            key = hmac.new(key, part.encode(), hashlib.sha256).digest()
        signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
        return {"host": self.host, "x-amz-date": stamp, "x-amz-content-sha256": digest,
                "authorization": f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{scope}, "
                                 f"SignedHeaders={signed}, Signature={signature}"}

    def _req(self, method: str, key: str = "", *, params: dict[str, str] | None = None, body: bytes = b"",
             headers: dict[str, str] | None = None) -> httpx.Response:
        path = quote(f"{urlsplit(self.base).path}/{self.bucket}" + (f"/{key}" if key else ""))
        query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in sorted((params or {}).items()))
        url = f"{self.base.removesuffix(urlsplit(self.base).path)}{path}" + (f"?{query}" if query else "")
        try:
            return self.client.request(method, url, content=body, headers={
                **self._signed_headers(method, path, query, body), **(headers or {})})
        except httpx.HTTPError as exc:
            raise BlobStoreError(f"Storage non raggiungibile: {type(exc).__name__}") from None

    @staticmethod
    def _check(res: httpx.Response, *ok: int) -> None:
        if res.status_code not in ok:
            raise BlobStoreError(f"Storage HTTP {res.status_code}")

    def ensure_bucket(self) -> bool:
        """Crea il bucket se manca (S3 li crea privati). True se l'ha creato."""
        res = self._req("HEAD")
        if res.status_code == 404:
            # Come vuole S3: la regione si dichiara, tranne us-east-1 che è quella implicita.
            body = b"" if self.region == "us-east-1" else (
                f"<CreateBucketConfiguration><LocationConstraint>{self.region}</LocationConstraint>"
                "</CreateBucketConfiguration>").encode()
            self._check(self._req("PUT", body=body), 200)
            return True
        self._check(res, 200)
        return False

    def put(self, household_id: UUID, source_id: UUID, data: bytes) -> None:
        self._check(self._req("PUT", _key(household_id, source_id), body=data,
                              headers={"content-type": "application/octet-stream", "cache-control": "no-store"}), 200)

    def get(self, household_id: UUID, source_id: UUID) -> bytes | None:
        res = self._req("GET", _key(household_id, source_id))
        # 404 vale anche per un bucket sbagliato: è assente solo se lo dice il codice d'errore.
        if res.status_code == 404 and _xml_text(res, "Code") == ["NoSuchKey"]:
            return None
        self._check(res, 200)
        return res.content

    def exists(self, household_id: UUID, source_id: UUID) -> bool:
        # Con un elenco e non con HEAD: una risposta HEAD 404 non distingue l'oggetto dal bucket.
        key = _key(household_id, source_id)
        return key in self._keys(key)

    def delete(self, household_id: UUID, source_id: UUID) -> None:
        res = self._req("DELETE", _key(household_id, source_id))
        if res.status_code == 404 and _xml_text(res, "Code") == ["NoSuchKey"]:
            return
        self._check(res, 200, 204)

    def _keys(self, prefix: str = "") -> Iterator[str]:
        token = None
        while True:
            params = {"list-type": "2", "max-keys": str(self.PAGE), "prefix": prefix}
            if token:
                params["continuation-token"] = token
            res = self._req("GET", params=params)
            self._check(res, 200)
            yield from _xml_text(res, "Key")
            token = next(iter(_xml_text(res, "NextContinuationToken")), None)
            if not token:
                return

    def objects(self) -> Iterator[tuple[UUID, UUID]]:
        """Tutti gli oggetti presenti, per lo sweeper. Percorsi con nomi non validi: ignorati."""
        for key in list(self._keys()):
            try:
                household, source, name = key.split("/")
                if name == "original":
                    yield UUID(household), UUID(source)
            except ValueError:
                continue


def _xml_text(res: httpx.Response, tag: str) -> list[str]:
    try:
        root = ElementTree.fromstring(res.content)  # noqa: S314 (risposta del nostro archivio, via https)
    except ElementTree.ParseError as exc:
        raise BlobStoreError(f"Storage HTTP {res.status_code}: risposta non leggibile") from exc
    return [el.text or "" for el in root.iter() if el.tag.rsplit("}", 1)[-1] == tag]


def blob_store(settings) -> BlobStore:
    if settings.blob_backend == "supabase":
        return SupabaseBlobStore(settings.supabase_url, settings.supabase_secret_key, settings.storage_bucket)
    if settings.blob_backend == "s3":
        return S3BlobStore(settings.s3_endpoint, settings.s3_region, settings.s3_access_key_id,
                           settings.s3_secret_access_key, settings.storage_bucket)
    return LocalBlobStore(settings.blob_dir)
