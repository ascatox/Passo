"""Configurazione del core da variabili d'ambiente (nessun segreto nel codice di produzione)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

LOCAL_ENVS = {"local", "test"}


def _default_synthetic() -> str:
    return str(Path(__file__).resolve().parents[4] / "synthetic")


def _default_blobs() -> str:
    return str(Path(__file__).resolve().parents[4] / "var" / "blobs")


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: os.environ.get("PASSO_ENV", "local"))
    database_url: str = field(
        default_factory=lambda: os.environ.get(
            "PASSO_CORE_DATABASE_URL", "postgresql://passo_core:passo_core_local_only@localhost:54322/postgres"
        )
    )
    synthetic_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("PASSO_SYNTHETIC_DIR", _default_synthetic()))
    )
    # B08: token di Supabase Auth. In locale (GoTrue in compose) HS256 con segreto condiviso; con un
    # progetto ospitato si passerà alle chiavi asimmetriche (JWKS) [V], senza cambiare il resto del percorso.
    auth_jwt_secret: str = field(default_factory=lambda: os.environ.get("PASSO_AUTH_JWT_SECRET", ""))
    auth_issuer: str = field(default_factory=lambda: os.environ.get("PASSO_AUTH_ISSUER", "passo-local-auth"))
    auth_audience: str = field(default_factory=lambda: os.environ.get("PASSO_AUTH_AUDIENCE", "authenticated"))
    service_token: str = field(default_factory=lambda: os.environ.get("PASSO_SERVICE_TOKEN", ""))
    job_deadline_s: int = field(default_factory=lambda: int(os.environ.get("PASSO_JOB_DEADLINE_S", "80")))
    retry_base_s: int = field(default_factory=lambda: int(os.environ.get("PASSO_RETRY_BASE_S", "2")))
    max_attempts: int = field(default_factory=lambda: int(os.environ.get("PASSO_MAX_ATTEMPTS", "3")))
    ai_mode: str = field(default_factory=lambda: os.environ.get("PASSO_AI_MODE", "REPLAY"))
    public_port: int = field(default_factory=lambda: int(os.environ.get("PASSO_CORE_PORT", "8000")))
    internal_port: int = field(default_factory=lambda: int(os.environ.get("PASSO_CORE_INTERNAL_PORT", "8001")))
    host: str = field(default_factory=lambda: os.environ.get("PASSO_CORE_HOST", "127.0.0.1"))
    # Fase 5 · fonti. BlobStore locale al posto del bucket privato di Supabase Storage (§3.5, §3.15): stessi
    # percorsi {famiglia}/{fonte}/original, URL firmati dal core con un segreto che non lascia il server.
    blob_dir: Path = field(default_factory=lambda: Path(os.environ.get("PASSO_BLOB_DIR", _default_blobs())))
    url_signing_secret: str = field(default_factory=lambda: os.environ.get("PASSO_URL_SIGNING_SECRET", ""))
    upload_url_ttl_s: int = field(default_factory=lambda: int(os.environ.get("PASSO_UPLOAD_URL_TTL_S", "600")))
    page_url_ttl_s: int = field(default_factory=lambda: int(os.environ.get("PASSO_PAGE_URL_TTL_S", "60")))
    max_upload_bytes: int = 10 * 1024 * 1024
    max_pages: int = 20
    pending_upload_age_s: int = field(default_factory=lambda: int(os.environ.get("PASSO_PENDING_UPLOAD_AGE_S",
                                                                                 "7200")))
    # Indizio con fonte (B16): chiamata sincrona a passo-ai, mai senza estratti.
    ai_url: str = field(default_factory=lambda: os.environ.get("PASSO_AI_URL", "http://127.0.0.1:8100"))
    hint_timeout_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_HINT_TIMEOUT_S", "8")))

    @property
    def is_local(self) -> bool:
        return self.env in LOCAL_ENVS

    def validate(self) -> None:
        if len(self.auth_jwt_secret) < 32:
            raise RuntimeError("PASSO_AUTH_JWT_SECRET mancante o più corto di 32 caratteri")
        if len(self.url_signing_secret) < 32:
            raise RuntimeError("PASSO_URL_SIGNING_SECRET mancante o più corto di 32 caratteri")
        if not self.service_token:
            raise RuntimeError("PASSO_SERVICE_TOKEN mancante")
        if self.ai_mode != "REPLAY":
            raise RuntimeError("Fase 2: è ammessa solo PASSO_AI_MODE=REPLAY")
