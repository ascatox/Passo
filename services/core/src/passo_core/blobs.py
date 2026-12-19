"""BlobStore (B15, B19, B22): LocalBlobStore in locale, SupabaseBlobStore in staging.

Percorsi come nell'architettura: {famiglia}/{fonte}/original. Solo il core legge e scrive; il browser riceve
i byte unicamente attraverso URL firmati e brevi del core, dopo il controllo di appartenenza (§3.15). Il bucket
di Supabase è privato e senza policy per anon e authenticated: solo la chiave segreta del core lo raggiunge.
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol
from urllib.parse import quote
from uuid import UUID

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


def blob_store(settings) -> BlobStore:
    if settings.blob_backend == "supabase":
        return SupabaseBlobStore(settings.supabase_url, settings.supabase_secret_key, settings.storage_bucket)
    return LocalBlobStore(settings.blob_dir)
