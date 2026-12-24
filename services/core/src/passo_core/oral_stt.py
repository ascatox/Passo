"""Trascrizione dei segmenti (CR-004 O1): chiamata a passo-stt, o al fornitore scelto dalla famiglia (O9), fuori dalla
richiesta.

L'audio resta in memoria, in un solo posto, finché il servizio risponde. Non passa da database, disco, code o log;
nei log solo il tipo di errore. Il pool e la coda sono piccoli di proposito.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from uuid import UUID

import httpx

from passo_contracts.api import SttProviderId
from passo_contracts.errors import ErrorCode
from passo_contracts.speech import (
    SEGMENT_ORD_HEADER,
    SERVICE_TOKEN_HEADER,
    TRANSCRIBE_PATH,
    SpeechHealth,
    SpeechMode,
    SpeechResult,
)

from . import oral_stt_remote
from .settings import Settings

log = logging.getLogger("passo.core.oral")

HEALTH_TTL_S = 10.0
HEALTH_RETRY_S = 1.0  # un «non pronto» si ricontrolla presto: «Riprova» deve funzionare appena il motore torna


@dataclass
class Job:
    user_id: UUID
    household_id: UUID
    segment_id: UUID
    token: UUID
    ord: int
    content_type: str
    audio: bytes
    remote: SttProviderId | None = None  # fornitore esterno mostrato allo studente; None: passo-stt
    duration_ms: int = 0


Store = Callable[[Job, SpeechResult | None, ErrorCode | None], None]
# Modello e chiave della famiglia, letti e decifrati al momento della chiamata.
Credentials = Callable[[Job], tuple[str, str] | None]


class Transcriber:
    def __init__(self, settings: Settings, client: httpx.Client, store: Store, *, remote: httpx.Client,
                 credentials: Credentials, workers: int = 2) -> None:
        self.remote = remote
        self.credentials = credentials
        self.settings = settings
        self.client = client
        self.store = store
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="passo-stt")
        self._lock = threading.Lock()
        self._busy = 0
        self._running: set[Future] = set()
        self._health: tuple[float, SpeechMode | None] | None = None

    def engine(self) -> SpeechMode | None:
        """Modo del motore se è pronto, altrimenti None. Risposta tenuta per pochi secondi."""
        if not self.settings.stt_url:
            return None
        now = time.monotonic()
        if self._health and now - self._health[0] < (HEALTH_TTL_S if self._health[1] else HEALTH_RETRY_S):
            return self._health[1]
        mode: SpeechMode | None = None
        try:
            r = self.client.get("/healthz", timeout=2.0)
            r.raise_for_status()
            h = SpeechHealth.model_validate(r.json())
            if h.ready and (h.mode is SpeechMode.LOCAL or (h.mode is SpeechMode.REPLAY and self.settings.is_local)):
                mode = h.mode
        except Exception as exc:  # noqa: BLE001 (motore spento, risposta strana: la funzione resta senza trascrizione)
            log.info("trascrizione non disponibile: %s", type(exc).__name__)
        self._health = (now, mode)
        return mode

    def reserve(self) -> bool:
        with self._lock:
            if self._busy >= self.settings.oral_max_jobs:
                return False
            self._busy += 1
            return True

    def release(self) -> None:
        with self._lock:
            self._busy -= 1

    def submit(self, job: Job) -> None:
        """Da chiamare dopo il commit, con un posto già preso con reserve()."""
        try:
            future = self._pool.submit(self._run, job)
        except RuntimeError:  # il core si sta spegnendo: il segmento si leggerà come non riuscito
            self.release()
            return
        with self._lock:
            self._running.add(future)
        future.add_done_callback(self._done)

    def _done(self, future: Future) -> None:
        with self._lock:
            self._running.discard(future)

    def _call_remote(self, job: Job) -> tuple[SpeechResult | None, ErrorCode | None]:
        try:
            found = self.credentials(job)
            if found is None:
                return None, ErrorCode.STT_UNAVAILABLE
            model, key = found
            return oral_stt_remote.transcribe(self.remote, self.settings, job.remote, model, key, job.audio,
                                              job.content_type, job.duration_ms)
        except Exception as exc:  # noqa: BLE001 (mai il messaggio)
            log.warning("trascrizione non riuscita: %s", type(exc).__name__)
            return None, ErrorCode.STT_UNAVAILABLE

    def _call(self, job: Job) -> tuple[SpeechResult | None, ErrorCode | None]:
        if job.remote is not None:
            return self._call_remote(job)
        try:
            r = self.client.post(TRANSCRIBE_PATH, content=job.audio, timeout=self.settings.stt_timeout_s, headers={
                SERVICE_TOKEN_HEADER: self.settings.service_token, "Content-Type": job.content_type,
                SEGMENT_ORD_HEADER: str(job.ord)})
            if r.status_code == 422:
                return None, ErrorCode.AUDIO_UNREADABLE
            r.raise_for_status()
            return SpeechResult.model_validate(r.json()), None
        except httpx.TimeoutException:
            return None, ErrorCode.STT_TIMEOUT
        except Exception as exc:  # noqa: BLE001 (mai il messaggio: può ripetere il contenuto)
            log.warning("trascrizione non riuscita: %s", type(exc).__name__)
            self._health = None
            return None, ErrorCode.STT_UNAVAILABLE

    def _run(self, job: Job) -> None:
        try:
            result, error = self._call(job)
            job.audio = b""  # l'audio non serve più
            self.store(job, result, error)
        except Exception as exc:  # noqa: BLE001
            log.warning("trascrizione non salvata: %s", type(exc).__name__)
        finally:
            job.audio = b""
            self.release()

    def wait(self, timeout: float = 10.0) -> None:
        """Per i test: aspetta i lavori avviati."""
        with self._lock:
            running = list(self._running)
        wait(running, timeout=timeout)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
