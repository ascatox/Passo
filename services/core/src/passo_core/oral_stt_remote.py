"""Fornitori esterni di trascrizione (CR-004 O9): verifica della chiave e invio di un segmento.

Gli indirizzi sono fissi qui: il server non chiama indirizzi scelti dall'utente. Nessun testo dello studente parte
insieme all'audio. Le risposte dei fornitori possono ripetere ciò che hanno ricevuto: non si registrano mai, nei log va
solo il codice HTTP. L'audio resta in memoria.
"""

from __future__ import annotations

import base64
import logging
import time
from dataclasses import dataclass

import httpx

from passo_contracts.api import SttProviderId
from passo_contracts.errors import ErrorCode
from passo_contracts.speech import SpeechMode, SpeechPiece, SpeechResult, base_media_type

from .errors import ApiError
from .settings import Settings

log = logging.getLogger("passo.core.oral")

CHECK_TIMEOUT_S = 15.0


@dataclass(frozen=True)
class Provider:
    label: str
    origin: str
    transcribe: str
    models: tuple[str, ...]  # il primo è quello proposto


PROVIDERS: dict[SttProviderId, Provider] = {
    SttProviderId.OPENROUTER: Provider(
        "OpenRouter", "https://openrouter.ai", "/api/v1/audio/transcriptions",
        ("mistralai/voxtral-small-transcribe-3-1", "mistralai/voxtral-mini-transcribe-3-1", "elevenlabs/scribe-v3",
         "openai/whisper-large-v3-turbo")),
    SttProviderId.OPENAI: Provider("OpenAI", "https://api.openai.com", "/v1/audio/transcriptions",
                                   ("gpt-transcribe",)),
    SttProviderId.GROQ: Provider("Groq", "https://api.groq.com", "/openai/v1/audio/transcriptions",
                                 ("whisper-large-v3-turbo",)),
}
# Estensione (e «format» di OpenRouter) per ogni formato di registrazione ammesso.
EXTENSIONS = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg", "audio/wav": "wav"}
NOT_PRIVATE = ("zdr", "data policy", "data_collection", "no endpoints")


def _url(settings: Settings, provider: SttProviderId, path: str) -> str:
    return (settings.stt_fake_url or PROVIDERS[provider].origin) + path


def client_for(settings: Settings) -> httpx.Client:
    """Nessun redirect seguito. Con il fornitore finto (solo in locale) niente proxy."""
    return httpx.Client(follow_redirects=False, trust_env=not settings.stt_fake_url)


# --- verifica al salvataggio (chiamate gratuite) -------------------------------------------------------------------


def _unreachable(label: str) -> ApiError:
    return ApiError(503, ErrorCode.STT_UNAVAILABLE,
                    f"Non riesco a sentire {label} adesso: non ho salvato niente. Riprova tra poco")


def _get(client: httpx.Client, settings: Settings, provider: SttProviderId, path: str,
         key: str | None) -> httpx.Response:
    label = PROVIDERS[provider].label
    try:
        r = client.get(_url(settings, provider, path), timeout=CHECK_TIMEOUT_S,
                       headers={"Authorization": f"Bearer {key}"} if key else {})
    except Exception as exc:  # noqa: BLE001 (mai il messaggio: può ripetere l'intestazione)
        log.warning("verifica trascrizione non riuscita: %s", type(exc).__name__)
        raise _unreachable(label) from None
    if r.status_code != 200:
        log.info("verifica trascrizione: HTTP %d", r.status_code)
        if key and r.status_code in (401, 403):
            raise ApiError(422, ErrorCode.STT_KEY_REJECTED, f"{label} non accetta questa chiave", fields=["key"])
        raise _unreachable(label)
    return r


def _ids(response: httpx.Response, field: str, label: str) -> set[str]:
    try:
        return {str(item[field]) for item in response.json()["data"] if field in item}
    except Exception:  # noqa: BLE001 (risposta di un'altra forma)
        raise _unreachable(label) from None


def check(client: httpx.Client, settings: Settings, provider: SttProviderId, model: str, key: str) -> None:
    """La chiave è accettata e il modello c'è. Con OpenRouter il modello deve anche garantire la non conservazione."""
    label = PROVIDERS[provider].label
    missing = ApiError(422, ErrorCode.STT_MODEL, f"Questo modello non c'è tra quelli di {label}", fields=["model"])
    if provider is SttProviderId.OPENROUTER:
        _get(client, settings, provider, "/api/v1/key", key)
        listed = _get(client, settings, provider, "/api/v1/models?output_modalities=transcription", key)
        if model not in _ids(listed, "id", label):
            raise missing
        private = _get(client, settings, provider, "/api/v1/endpoints/zdr", None)
        if model not in _ids(private, "model_id", label):
            raise ApiError(422, ErrorCode.STT_MODEL,
                           "Questo modello non garantisce che la voce non venga conservata: scegline un altro",
                           fields=["model"])
        return
    path = "/v1/models" if provider is SttProviderId.OPENAI else "/openai/v1/models"
    if model not in _ids(_get(client, settings, provider, path, key), "id", label):
        raise missing


# --- trascrizione ---------------------------------------------------------------------------------------------------


def _request(provider: SttProviderId, model: str, audio: bytes, content_type: str) -> dict:
    mime = base_media_type(content_type) or "audio/webm"
    ext = EXTENSIONS[mime]
    if provider is SttProviderId.OPENROUTER:
        return {"json": {"model": model, "input_audio": {"data": base64.b64encode(audio).decode(), "format": ext},
                         "language": "it", "temperature": 0,
                         "provider": {"data_collection": "deny", "zdr": True}}}
    files = {"file": (f"audio.{ext}", audio, mime)}
    if provider is SttProviderId.GROQ:
        return {"files": files,
                "data": {"model": model, "language": "it", "temperature": "0", "response_format": "json"}}
    # gpt-transcribe vuole l'elenco delle lingue, i modelli di prima il campo singolo.
    language = {"languages[]": "it"} if model.startswith("gpt-transcribe") else {"language": "it"}
    return {"files": files, "data": {"model": model, **language}}


def _error(provider: SttProviderId, r: httpx.Response) -> ErrorCode:
    status = r.status_code
    if status in (401, 403):
        return ErrorCode.STT_KEY_REJECTED
    if status == 402:
        return ErrorCode.STT_CREDIT
    if status == 429:  # OpenAI usa 429 anche per il credito finito
        return ErrorCode.STT_CREDIT if "insufficient_quota" in r.text else ErrorCode.STT_LIMIT
    if status == 404 or (status == 400 and provider is SttProviderId.OPENROUTER
                         and any(word in r.text.lower() for word in NOT_PRIVATE)):
        return ErrorCode.STT_MODEL
    if status in (400, 415, 422):
        return ErrorCode.AUDIO_UNREADABLE
    if status in (408, 504):
        return ErrorCode.STT_TIMEOUT
    return ErrorCode.STT_UNAVAILABLE


def transcribe(client: httpx.Client, settings: Settings, provider: SttProviderId, model: str, key: str, audio: bytes,
               content_type: str, duration_ms: int) -> tuple[SpeechResult | None, ErrorCode | None]:
    """Un solo tentativo: «Riprova» c'è già nella schermata."""
    started = time.monotonic()
    try:
        r = client.post(_url(settings, provider, PROVIDERS[provider].transcribe),
                        headers={"Authorization": f"Bearer {key}"}, timeout=settings.stt_remote_timeout_s,
                        **_request(provider, model, audio, content_type))
        if r.status_code != 200:
            log.warning("trascrizione non riuscita: HTTP %d", r.status_code)
            return None, _error(provider, r)
        text = r.json()["text"]
        if not isinstance(text, str):
            raise TypeError("testo mancante")
    except httpx.TimeoutException:
        return None, ErrorCode.STT_TIMEOUT
    except Exception as exc:  # noqa: BLE001 (mai il messaggio: può ripetere il contenuto)
        log.warning("trascrizione non riuscita: %s", type(exc).__name__)
        return None, ErrorCode.STT_UNAVAILABLE
    text = " ".join(text.split())[:20_000]
    # Il modello non dà tempi né punti incerti: un pezzo solo, lungo quanto il segmento. Vuoto: nessun parlato.
    pieces = [SpeechPiece(start_ms=0, end_ms=duration_ms, text=text)] if text else []
    return SpeechResult(pieces=pieces, language="it", model=model[:200], mode=SpeechMode.REMOTE,
                        elapsed_ms=int((time.monotonic() - started) * 1000), duration_ms=duration_ms), None
