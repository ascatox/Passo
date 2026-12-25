"""CR-004 O9 · adattatori dei fornitori di trascrizione: forma esatta delle richieste, errori, nessuna perdita della
chiave. Nessuna chiamata vera: tutto passa da httpx.MockTransport."""

from __future__ import annotations

import base64
import json
import logging
from uuid import uuid4

import httpx
import pytest

from passo_contracts.api import OralSttPut, SttProviderId
from passo_contracts.errors import ErrorCode
from passo_core import oral_key, oral_stt_remote
from passo_core.errors import ApiError
from passo_core.settings import Settings

KEY = "sk-prova-CANARINO-CHIAVE-0123456789"
AUDIO = b"\x1aE\xdf\xa3 AUDIO-CANARINO"
SETTINGS = Settings(env="test", url_signing_secret="s" * 40, secrets_key="", stt_remote_base_url="")


class Provider:
    def __init__(self, status: int = 200, body: object = None, raises: type[Exception] | None = None) -> None:
        self.status, self.body, self.raises = status, {"text": "  Augusto   nel 27 \n"} if body is None else body, raises
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        if self.raises:
            raise self.raises(f"non si deve vedere {request.headers.get('authorization')}", request=request)
        if isinstance(self.body, bytes):
            return httpx.Response(self.status, content=self.body)
        return httpx.Response(self.status, json=self.body)


def call(provider: SttProviderId, fake: Provider, model: str, mime: str = "audio/webm;codecs=opus",
         settings: Settings = SETTINGS):
    client = httpx.Client(transport=httpx.MockTransport(fake), follow_redirects=False)
    return oral_stt_remote.transcribe(client, settings, provider, model, KEY, AUDIO, mime, 4200)


@pytest.mark.parametrize(("mime", "fmt"), [("audio/webm;codecs=opus", "webm"), ("audio/mp4", "m4a"),
                                           ("audio/ogg", "ogg"), ("audio/wav", "wav")])
def test_openrouter_request_shape(mime: str, fmt: str) -> None:
    fake = Provider()
    result, error = call(SttProviderId.OPENROUTER, fake, "mistralai/voxtral-small-transcribe-3-1", mime)
    assert error is None
    (r,) = fake.requests
    assert (r.method, str(r.url)) == ("POST", "https://openrouter.ai/api/v1/audio/transcriptions")
    assert r.headers["authorization"] == f"Bearer {KEY}"
    assert json.loads(r.content) == {
        "model": "mistralai/voxtral-small-transcribe-3-1",
        "input_audio": {"data": base64.b64encode(AUDIO).decode(), "format": fmt},
        "language": "it", "temperature": 0, "provider": {"data_collection": "deny", "zdr": True}}
    assert [(p.start_ms, p.end_ms, p.text, p.uncertain) for p in result.pieces] == [(0, 4200, "Augusto nel 27", [])]
    assert result.mode.value == "REMOTE"


def parts(r: httpx.Request) -> dict[str, tuple[str, bytes]]:
    """Le parti di un multipart: nome del campo -> (intestazioni, contenuto)."""
    boundary = r.headers["content-type"].split("boundary=")[1].encode()
    out = {}
    for chunk in r.content.split(b"--" + boundary)[1:-1]:
        head, _, body = chunk.strip(b"\r\n").partition(b"\r\n\r\n")
        out[head.split(b'name="')[1].split(b'"')[0].decode()] = (head.decode(), body)
    return out


def test_openai_and_groq_request_shape() -> None:
    fake = Provider()
    assert call(SttProviderId.OPENAI, fake, "gpt-transcribe", "audio/mp4")[1] is None
    r = fake.requests[-1]
    assert str(r.url) == "https://api.openai.com/v1/audio/transcriptions" and r.headers["authorization"].endswith(KEY)
    p = parts(r)
    assert set(p) == {"file", "model", "languages[]"} and p["languages[]"][1] == b"it"
    assert p["model"][1] == b"gpt-transcribe" and p["file"][1] == AUDIO
    assert 'filename="audio.m4a"' in p["file"][0] and "audio/mp4" in p["file"][0]

    assert call(SttProviderId.OPENAI, fake, "whisper-1")[1] is None
    assert set(parts(fake.requests[-1])) == {"file", "model", "language"}

    assert call(SttProviderId.GROQ, fake, "whisper-large-v3-turbo")[1] is None
    r = fake.requests[-1]
    assert str(r.url) == "https://api.groq.com/openai/v1/audio/transcriptions"
    p = parts(r)
    assert {k: v[1] for k, v in p.items() if k != "file"} == {
        "model": b"whisper-large-v3-turbo", "language": b"it", "temperature": b"0", "response_format": b"json"}


def test_silence_is_an_empty_list() -> None:
    result, error = call(SttProviderId.GROQ, Provider(body={"text": " \n "}), "whisper-large-v3-turbo")
    assert error is None and result.pieces == []


@pytest.mark.parametrize(("provider", "status", "body", "code"), [
    (SttProviderId.OPENROUTER, 401, {}, ErrorCode.STT_KEY_REJECTED),
    (SttProviderId.GROQ, 403, {}, ErrorCode.STT_KEY_REJECTED),
    (SttProviderId.OPENROUTER, 402, {}, ErrorCode.STT_CREDIT),
    (SttProviderId.OPENAI, 429, {"error": {"code": "insufficient_quota"}}, ErrorCode.STT_CREDIT),
    (SttProviderId.OPENAI, 429, {"error": {"code": "rate_limit_exceeded"}}, ErrorCode.STT_LIMIT),
    (SttProviderId.OPENROUTER, 404, {}, ErrorCode.STT_MODEL),
    (SttProviderId.OPENROUTER, 400, {"error": {"message": "No endpoints found matching your data policy"}},
     ErrorCode.STT_MODEL),
    (SttProviderId.OPENROUTER, 400, {"error": {"message": "invalid audio"}}, ErrorCode.AUDIO_UNREADABLE),
    (SttProviderId.GROQ, 415, {}, ErrorCode.AUDIO_UNREADABLE),
    (SttProviderId.OPENAI, 422, {}, ErrorCode.AUDIO_UNREADABLE),
    (SttProviderId.GROQ, 504, {}, ErrorCode.STT_TIMEOUT),
    (SttProviderId.GROQ, 500, {}, ErrorCode.STT_UNAVAILABLE),
    (SttProviderId.GROQ, 302, {}, ErrorCode.STT_UNAVAILABLE),
    (SttProviderId.GROQ, 200, {"altro": 1}, ErrorCode.STT_UNAVAILABLE),
    (SttProviderId.GROQ, 200, b"<html>", ErrorCode.STT_UNAVAILABLE),
])
def test_errors(provider: SttProviderId, status: int, body: object, code: ErrorCode, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    if isinstance(body, dict):
        body = body | {"eco": KEY}  # un fornitore che ripete ciò che ha ricevuto
    fake = Provider(status, body)
    assert call(provider, fake, "m") == (None, code)
    assert len(fake.requests) == 1  # un solo tentativo
    assert KEY not in caplog.text


@pytest.mark.parametrize(("raises", "code"), [(httpx.ReadTimeout, ErrorCode.STT_TIMEOUT),
                                              (httpx.ConnectError, ErrorCode.STT_UNAVAILABLE)])
def test_network_errors_do_not_leak(raises, code, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    assert call(SttProviderId.OPENAI, Provider(raises=raises), "gpt-transcribe") == (None, code)
    assert KEY not in caplog.text


def test_redirect_is_not_followed() -> None:
    def redirect(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.openai.com"
        return httpx.Response(307, headers={"Location": "https://altrove.example/rubata"})

    client = httpx.Client(transport=httpx.MockTransport(redirect), follow_redirects=False)
    with pytest.raises(ApiError) as e:
        oral_stt_remote.check(client, SETTINGS, SttProviderId.OPENAI, "gpt-transcribe", KEY)
    assert e.value.status == 503
    assert oral_stt_remote.client_for(SETTINGS).follow_redirects is False


def test_other_address_only_in_local() -> None:
    local = Settings(env="local", stt_remote_base_url="http://127.0.0.1:9/")
    assert local.stt_fake_url == "http://127.0.0.1:9"
    fake = Provider()
    call(SttProviderId.GROQ, fake, "m", settings=local)
    assert str(fake.requests[0].url) == "http://127.0.0.1:9/openai/v1/audio/transcriptions"
    for env in ("production", "staging"):
        outside = Settings(env=env, stt_remote_base_url="http://127.0.0.1:9")
        assert outside.stt_fake_url == ""
        call(SttProviderId.GROQ, fake, "m", settings=outside)
        assert fake.requests[-1].url.host == "api.groq.com"


def test_key_is_bound_to_household_and_provider_and_never_printed() -> None:
    hid = uuid4()
    data = oral_key.encrypt(SETTINGS, hid, "GROQ", KEY)
    assert KEY.encode() not in data and data != oral_key.encrypt(SETTINGS, hid, "GROQ", KEY)
    assert oral_key.decrypt(SETTINGS, hid, "GROQ", data) == KEY
    assert oral_key.decrypt(SETTINGS, uuid4(), "GROQ", data) is None
    assert oral_key.decrypt(SETTINGS, hid, "OPENAI", data) is None
    assert oral_key.decrypt(SETTINGS, hid, "GROQ", b"corto") is None
    assert oral_key.decrypt(Settings(env="test", url_signing_secret="t" * 40, secrets_key=""), hid, "GROQ", data) is None
    own = Settings(env="test", url_signing_secret="s" * 40, secrets_key="k" * 40)
    assert oral_key.decrypt(own, hid, "GROQ", data) is None  # PASSO_SECRETS_KEY prevale
    body = OralSttPut.model_validate({"provider": "GROQ", "model": "whisper", "key": KEY, "acceptSend": True})
    assert KEY not in repr(body) and KEY not in str(body.model_dump())
    assert KEY not in repr(oral_key.Choice(SttProviderId.GROQ, "whisper", KEY, None))
