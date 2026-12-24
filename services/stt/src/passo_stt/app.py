"""passo-stt: servizio privato di trascrizione (CR-004 O1). Nessuna credenziale, nessun database, nessun disco.

LOCAL (predefinito): faster-whisper su questo computer. REPLAY: testi registrati, solo con PASSO_ENV local/test.
Un lavoro per volta, coda corta e tempo limite. Nei log solo conteggi e tempi, mai testo né audio."""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import threading
import time
from collections.abc import AsyncIterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from passo_contracts.errors import ErrorCode, Problem
from passo_contracts.speech import (
    MAX_AUDIO_BYTES,
    SEGMENT_ORD_HEADER,
    TRANSCRIBE_PATH,
    SpeechHealth,
    SpeechResult,
    base_media_type,
)

from .transcribers import (
    LANGUAGE,
    AudioTooLong,
    AudioUnreadable,
    EngineUnavailable,
    Outcome,
    ReplayTranscriber,
    WhisperTranscriber,
)

log = logging.getLogger("passo.stt")

Transcriber = WhisperTranscriber | ReplayTranscriber

# Lavori in attesa oltre a quello in corso, e tempo massimo di un lavoro, attesa compresa.
QUEUE_SIZE = 4
TIMEOUT_S = 600.0


class Refused(Exception):
    def __init__(self, status: int, code: ErrorCode) -> None:
        super().__init__(code.value)
        self.status = status
        self.code = code


def _problem(status: int, code: ErrorCode) -> JSONResponse:
    body = Problem(title=code.value, status=status, code=code)
    return JSONResponse(body.model_dump(mode="json", by_alias=True, exclude_none=True), status_code=status,
                        media_type="application/problem+json")


class Jobs:
    """Un solo lavoro alla volta. Oltre la coda si rifiuta subito, senza accumulare audio in memoria."""

    def __init__(self, queue_size: int, timeout_s: float) -> None:
        self.capacity = 1 + queue_size
        self.timeout_s = timeout_s
        self._pending = 0
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stt")

    def _release(self, _: Future) -> None:
        with self._lock:
            self._pending -= 1

    async def run(self, transcriber: Transcriber, data: bytes, segment_ord: int | None) -> Outcome:
        with self._lock:
            if self._pending >= self.capacity:
                log.info("coda piena")
                raise EngineUnavailable
            self._pending += 1
        cancelled = threading.Event()
        future = self._pool.submit(transcriber.transcribe, data, segment_ord, cancelled)
        future.add_done_callback(self._release)
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), self.timeout_s)
        except TimeoutError:
            log.warning("trascrizione oltre il tempo limite di %.0f s", self.timeout_s)
            raise EngineUnavailable from None
        finally:
            # Tempo scaduto o richiesta annullata: un lavoro in coda non parte, quello in corso si ferma al
            # pezzo successivo. Su un lavoro finito non cambia nulla.
            cancelled.set()

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


def default_transcriber(env: dict[str, str] | None = None) -> Transcriber:
    env = dict(os.environ if env is None else env)
    mode = env.get("PASSO_STT_MODE") or "LOCAL"
    if mode == "REPLAY":
        if env.get("PASSO_ENV", "local") not in {"local", "test"}:
            raise RuntimeError("PASSO_STT_MODE=REPLAY è ammesso solo con PASSO_ENV local o test")
        path = env.get("PASSO_STT_SCENARIO")
        return ReplayTranscriber(Path(path) if path else None)
    if mode != "LOCAL":
        raise RuntimeError("PASSO_STT_MODE ammessi: LOCAL (predefinito) o REPLAY (solo local/test)")
    return WhisperTranscriber(env.get("PASSO_STT_MODEL") or "small", int(env.get("PASSO_STT_THREADS") or 0))


async def _read_audio(request: Request) -> bytes:
    """Corpo della richiesta in memoria, fermandosi appena supera il limite."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_AUDIO_BYTES:
        raise Refused(413, ErrorCode.TOO_LARGE)
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_AUDIO_BYTES:
            raise Refused(413, ErrorCode.TOO_LARGE)
    return bytes(data)


def create_app(transcriber: Transcriber | None = None, service_token: str | None = None,
               queue_size: int = QUEUE_SIZE, timeout_s: float = TIMEOUT_S) -> FastAPI:
    token = service_token if service_token is not None else os.environ.get("PASSO_SERVICE_TOKEN", "")
    if not token:
        raise RuntimeError("PASSO_SERVICE_TOKEN mancante")
    engine = transcriber if transcriber is not None else default_transcriber()
    jobs = Jobs(queue_size, timeout_s)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        engine.start()
        yield
        jobs.shutdown()

    app = FastAPI(title="Passo stt (privato)", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.transcriber = engine

    def service(x_passo_service_token: Annotated[str | None, Header()] = None) -> None:
        if not x_passo_service_token or not hmac.compare_digest(x_passo_service_token.encode(), token.encode()):
            raise Refused(401, ErrorCode.UNAUTHENTICATED)

    @app.exception_handler(Refused)
    async def _refused(_: Request, exc: Refused) -> JSONResponse:
        log.info("trascrizione rifiutata: %s", exc.code.value)
        return _problem(exc.status, exc.code)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _problem(422, ErrorCode.VALIDATION_FAILED)

    @app.get("/healthz")
    def healthz() -> dict:
        return SpeechHealth(mode=engine.mode, model=engine.model, ready=engine.ready).model_dump(mode="json")

    @app.post(TRANSCRIBE_PATH, response_model=SpeechResult, dependencies=[Depends(service)])
    async def transcribe(request: Request,
                         segment_ord: Annotated[int | None, Header(alias=SEGMENT_ORD_HEADER, ge=0)] = None,
                         ) -> JSONResponse:
        if base_media_type(request.headers.get("content-type")) is None:
            raise Refused(422, ErrorCode.AUDIO_UNREADABLE)
        data = await _read_audio(request)
        if not data:
            raise Refused(422, ErrorCode.AUDIO_UNREADABLE)
        if not engine.ready:
            raise Refused(503, ErrorCode.STT_UNAVAILABLE)
        started = time.monotonic()
        try:
            out = await jobs.run(engine, data, segment_ord)
        except AudioUnreadable:
            raise Refused(422, ErrorCode.AUDIO_UNREADABLE) from None
        except AudioTooLong:
            raise Refused(413, ErrorCode.TOO_LARGE) from None
        except EngineUnavailable:
            raise Refused(503, ErrorCode.STT_UNAVAILABLE) from None
        except Exception as exc:  # qualunque guasto del motore: stesso esito, nel log solo il tipo
            log.warning("trascrizione non riuscita (%s)", type(exc).__name__)
            raise Refused(503, ErrorCode.STT_UNAVAILABLE) from None
        elapsed = round((time.monotonic() - started) * 1000)
        result = SpeechResult(pieces=out.pieces, language=LANGUAGE, model=engine.model, mode=engine.mode,
                              elapsed_ms=elapsed, duration_ms=out.duration_ms)
        log.info("trascritti %d byte: %d pezzi, %d ms di audio in %d ms", len(data), len(out.pieces),
                 out.duration_ms, elapsed)
        return JSONResponse(result.model_dump(mode="json"))

    return app
