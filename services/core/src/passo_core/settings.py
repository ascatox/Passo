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
    # B22 · Auth ospitata: con questo URL (https://<progetto>.supabase.co/auth/v1/.well-known/jwks.json) il
    # core verifica ES256/RS256 con le chiavi pubbliche e ignora il segreto condiviso. Obbligatorio fuori dal locale.
    auth_jwks_url: str = field(default_factory=lambda: os.environ.get("PASSO_AUTH_JWKS_URL", ""))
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
    # B22 · staging: "supabase" usa il bucket privato di Supabase Storage con la chiave segreta del progetto,
    # che resta nel core (mai nel browser). "local" (predefinito) è il LocalBlobStore.
    blob_backend: str = field(default_factory=lambda: os.environ.get("PASSO_BLOB_BACKEND", "local"))
    supabase_url: str = field(default_factory=lambda: os.environ.get("PASSO_SUPABASE_URL", ""))
    supabase_secret_key: str = field(default_factory=lambda: os.environ.get("PASSO_SUPABASE_SECRET_KEY", ""))
    # "s3": archivio compatibile con S3 (Neon Object Storage), con credenziali che restano nel core.
    s3_endpoint: str = field(default_factory=lambda: os.environ.get("PASSO_S3_ENDPOINT", ""))
    s3_region: str = field(default_factory=lambda: os.environ.get("PASSO_S3_REGION", ""))
    s3_access_key_id: str = field(default_factory=lambda: os.environ.get("PASSO_S3_ACCESS_KEY_ID", ""))
    s3_secret_access_key: str = field(default_factory=lambda: os.environ.get("PASSO_S3_SECRET_ACCESS_KEY", ""))
    storage_bucket: str = field(default_factory=lambda: os.environ.get("PASSO_STORAGE_BUCKET", "sources"))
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
    formulary_timeout_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_FORMULARY_TIMEOUT_S",
                                                                                     "30")))
    # CR-004 O3 · confronto orale: le regole rispondono subito; il limite serve al fornitore, se acceso.
    oral_ai_timeout_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_ORAL_AI_TIMEOUT_S", "30")))
    # CR-001 · acquisizione in linguaggio naturale: chiamata sincrona a passo-ai con il solo testo del messaggio.
    capture_timeout_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_CAPTURE_TIMEOUT_S", "25")))

    # CR-002 · ambiente demo: esempi sintetici e allegati di prova visibili nel pannello «Aggiungi». Fuori dalla demo
    # il percorso ordinario non mostra esempi, replay né cataloghi. Predefinito: solo in locale e nei test.
    demo_flag: str = field(default_factory=lambda: os.environ.get("PASSO_DEMO", ""))

    # Uscita dalla simulazione: email degli adulti che possono creare la prima famiglia vera (separate da virgole).
    # Vuota: nessuno può creare famiglie (restano solo quelle di prova del seed).
    household_invites_raw: str = field(default_factory=lambda: os.environ.get("PASSO_HOUSEHOLD_INVITES", ""))

    # CR-004 · «Ripeti con Passo». Funzione: «1» accesa, «0» spenta, vuota = solo in locale e nei test. Senza
    # PASSO_STT_URL restano riascolto e testo a mano. La voce delle famiglie vere si trascrive solo con
    # PASSO_ORAL_REAL_VOICE=1.
    oral_flag: str = field(default_factory=lambda: os.environ.get("PASSO_ORAL", ""))
    stt_url: str = field(default_factory=lambda: os.environ.get("PASSO_STT_URL", ""))
    stt_label: str = field(default_factory=lambda: os.environ.get("PASSO_STT_LABEL") or "questo computer")
    oral_real_voice: bool = field(default_factory=lambda: os.environ.get("PASSO_ORAL_REAL_VOICE", "") == "1")
    stt_timeout_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_STT_TIMEOUT_S", "600")))
    oral_stt_limit_s: float = field(default_factory=lambda: float(os.environ.get("PASSO_ORAL_STT_LIMIT_S", "900")))
    oral_max_jobs: int = field(default_factory=lambda: int(os.environ.get("PASSO_ORAL_MAX_JOBS", "8")))
    # CR-004 O9 · trascrizione con un modello esterno, scelto dalla famiglia in Profilo. Le chiavi sono cifrate con un
    # segreto del server: PASSO_SECRETS_KEY se c'è, altrimenti quello degli URL firmati. L'indirizzo alternativo serve
    # solo alle prove con un fornitore finto e fuori dal locale si ignora.
    secrets_key: str = field(default_factory=lambda: os.environ.get("PASSO_SECRETS_KEY", ""), repr=False)
    stt_remote_timeout_s: float = field(
        default_factory=lambda: float(os.environ.get("PASSO_STT_REMOTE_TIMEOUT_S", "120")))
    stt_remote_base_url: str = field(default_factory=lambda: os.environ.get("PASSO_STT_REMOTE_BASE_URL", ""))

    @property
    def oral(self) -> bool:
        return self.oral_flag == "1" if self.oral_flag else self.is_local

    @property
    def stt_fake_url(self) -> str:
        """Fornitore finto per le prove: vale solo in locale e nei test."""
        return self.stt_remote_base_url.rstrip("/") if self.is_local else ""

    @property
    def household_invites(self) -> frozenset[str]:
        return frozenset(e.strip().lower() for e in self.household_invites_raw.split(",") if e.strip())

    @property
    def demo(self) -> bool:
        return self.demo_flag == "1" if self.demo_flag else self.is_local

    @property
    def is_local(self) -> bool:
        return self.env in LOCAL_ENVS

    def validate(self) -> None:
        if self.auth_jwks_url:
            # http solo verso lo stesso container (Supabase Auth integrato nello staging): non esce dalla macchina.
            if not self.auth_jwks_url.startswith(("https://", "http://127.0.0.1:")) and not self.is_local:
                raise RuntimeError("PASSO_AUTH_JWKS_URL deve essere https fuori dal locale")
        elif not self.is_local:
            raise RuntimeError("Fuori dal locale serve PASSO_AUTH_JWKS_URL: HS256 con segreto condiviso solo in locale")
        elif len(self.auth_jwt_secret) < 32:
            raise RuntimeError("PASSO_AUTH_JWT_SECRET mancante o più corto di 32 caratteri")
        if self.blob_backend not in {"local", "supabase", "s3"}:
            raise RuntimeError("PASSO_BLOB_BACKEND ammessi: local, supabase, s3")
        s3_scheme_ok = self.s3_endpoint.startswith("https://") or (self.is_local and bool(self.s3_endpoint))
        if self.blob_backend == "s3" and not (s3_scheme_ok and self.s3_region and self.s3_access_key_id
                                              and self.s3_secret_access_key):
            raise RuntimeError("PASSO_BLOB_BACKEND=s3 richiede PASSO_S3_ENDPOINT (https), PASSO_S3_REGION, "
                               "PASSO_S3_ACCESS_KEY_ID e PASSO_S3_SECRET_ACCESS_KEY")
        supabase_ok = self.supabase_url.startswith("https://") and bool(self.supabase_secret_key)
        if self.blob_backend == "supabase" and not supabase_ok:
            raise RuntimeError("PASSO_BLOB_BACKEND=supabase richiede PASSO_SUPABASE_URL (https) "
                               "e PASSO_SUPABASE_SECRET_KEY")
        if len(self.url_signing_secret) < 32:
            raise RuntimeError("PASSO_URL_SIGNING_SECRET mancante o più corto di 32 caratteri")
        if self.secrets_key and len(self.secrets_key) < 32:
            raise RuntimeError("PASSO_SECRETS_KEY più corto di 32 caratteri")
        if not self.service_token:
            raise RuntimeError("PASSO_SERVICE_TOKEN mancante")
        # Il core non chiama il modello: LIVE (Fase 6b, D2) è controllato da passo-ai, con chiave e tetto di spesa.
        if self.ai_mode not in {"REPLAY", "LIVE"}:
            raise RuntimeError("PASSO_AI_MODE ammessi: REPLAY o LIVE")
