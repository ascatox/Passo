"""CR-004 O9 · trascrizione con un modello esterno scelto in Profilo: password recente, chiave cifrata, precedenza,
blocco della voce vera, altra famiglia, cancellazione e migrazione 0026. Il fornitore è finto e in-process."""

# ruff: noqa: F811  (le fixture importate hanno il nome del parametro)
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import replace

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from passo_core.app import create_public_app

from .conftest import Stack, owner_query
from .test_documents import fresh
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_oral import AUDIO, Oral, database_text, one

KEY = "sk-or-CANARINO-CHIAVE-7b3f9a1c0d2e4f6a"
KEY2 = "gsk_CANARINO-SECONDA-99aa88bb77cc66dd"
URL = "/v1/household/oral-stt"
VOXTRAL = "mistralai/voxtral-small-transcribe-3-1"
NOT_ZDR = "openai/gpt-transcribe"
SAID = "Augusto nel 27 avanti Cristo"


class Fake:
    """I tre fornitori. `status` cambia la risposta di un percorso (le chiavi sono la fine del percorso)."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.status: dict[str, int] = {}
        self.text = SAID

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        path = request.url.path
        for end, status in self.status.items():
            if path.endswith(end):
                if status == 0:
                    raise httpx.ConnectError("giù", request=request)
                return httpx.Response(status, json={"eco": request.headers.get("authorization")},
                                      headers={"Location": "https://altrove.example/"})
        if path.endswith("/endpoints/zdr"):
            return httpx.Response(200, json={"data": [{"model_id": VOXTRAL}]})
        if path.endswith("/models"):
            ids = {"openrouter.ai": [VOXTRAL, NOT_ZDR], "api.openai.com": ["gpt-transcribe"],
                   "api.groq.com": ["whisper-large-v3-turbo"]}[request.url.host]
            return httpx.Response(200, json={"data": [{"id": i} for i in ids]})
        if path.endswith("/transcriptions"):
            return httpx.Response(200, json={"text": self.text})
        return httpx.Response(200, json={"data": {}})

    def paths(self) -> list[str]:
        return [f"{r.method} {r.url.host}{r.url.path}" for r in self.requests]


class Family(Oral):
    def __init__(self, stack: Stack, db, **settings) -> None:
        super().__init__(stack, db, **{k: v for k, v in settings.items() if k != "stt_url"})
        self.fake = Fake()
        remote = httpx.Client(transport=httpx.MockTransport(self.fake), follow_redirects=False)
        client = httpx.Client(transport=httpx.MockTransport(self.stt), base_url="http://stt")
        s = replace(stack.settings, **{"stt_url": "http://stt", **settings})
        self.api = TestClient(create_public_app(s, db, ai=stack.ai, stt=client, stt_remote=remote))
        self.seen: list[str] = []

    def view(self, h: dict | None = None):
        r = self.api.get(URL, headers=h or self.h)
        self.seen.append(r.text)
        return r

    def choose(self, provider: str = "OPENROUTER", model: str = VOXTRAL, key: str | None = KEY,
               h: dict | None = None, **extra):
        body = {"provider": provider, "model": model, "acceptSend": True, **extra}
        if key is not None:
            body["key"] = key
        r = self.api.put(URL, headers=h or fresh(), json=body)
        self.seen.append(r.text)
        return r

    def remove(self, h: dict | None = None):
        return self.api.delete(URL, headers=h or fresh())

    def config(self) -> dict:
        r = self.api.get("/v1/oral/config", headers=self.h)
        self.seen.append(r.text)
        return r.json()

    def stored(self) -> list[tuple]:
        return owner_query(self.stack.owner_dsn,
                           "SELECT provider, model, key_cipher, key_last4 FROM app.oral_stt ORDER BY household_id")


@pytest.fixture
def family(stack: Stack, db) -> Family:
    return Family(stack, db)


def clean(f: Family, caplog) -> None:
    """La chiave non è in nessuna risposta vista, nei log, né in chiaro nel database."""
    everything = "\n".join(f.seen) + caplog.text + database_text(f.stack.owner_dsn)
    for key in (KEY, KEY2):
        assert key not in everything
        assert all(key.encode() not in bytes(r[2]) for r in f.stored())


def test_save_needs_the_password_and_the_key_never_comes_back(family: Family, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    v = family.view()
    assert v.status_code == 200 and v.headers["cache-control"] == "private, no-store"
    body = v.json()
    assert body["configured"] is False and body["testProvider"] is False and body["realVoiceBlocked"] is False
    assert [p["id"] for p in body["providers"]] == ["OPENROUTER", "OPENAI", "GROQ"]
    assert body["providers"][0]["defaultModel"] == VOXTRAL
    assert family.config()["stt"] == "REPLAY" and family.config()["remoteSettings"] is True

    for h in (family.h, fresh(minutes_ago=11)):
        for r in (family.choose(h=h), family.remove(h)):
            assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
    assert family.fake.requests == [] and family.stored() == []

    r = family.choose()
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "private, no-store"
    saved = r.json()
    assert (saved["configured"], saved["provider"], saved["model"], saved["keyLast4"], saved["needsKey"]) == (
        True, "OPENROUTER", VOXTRAL, KEY[-4:], False)
    assert family.fake.paths() == ["GET openrouter.ai/api/v1/key", "GET openrouter.ai/api/v1/models",
                                   "GET openrouter.ai/api/v1/endpoints/zdr"]
    assert family.fake.requests[1].url.params["output_modalities"] == "transcription"
    assert [r.headers.get("authorization") for r in family.fake.requests] == [f"Bearer {KEY}", f"Bearer {KEY}", None]
    who = owner_query(family.stack.owner_dsn, "SELECT consent_user::text, consent_at IS NOT NULL FROM app.oral_stt")
    assert who == [("00000000-0000-4000-8000-0000000000a1", True)]
    assert family.view().json()["keyLast4"] == KEY[-4:]
    clean(family, caplog)


def test_bad_input_and_provider_refusals_save_nothing(family: Family, caplog) -> None:
    caplog.set_level(logging.DEBUG)

    def refused(r, status: int, code: str) -> str:
        assert (r.status_code, r.json()["code"]) == (status, code), r.text
        return r.json()["title"]

    for extra in ({"key": "corta"}, {"key": KEY + "\nX-Altro: 1"}, {"model": KEY}, {"model": "a b"},
                  {"acceptSend": False}, {"provider": "ALTRO"}, {"baseUrl": "http://altrove.example"}):
        body = {"provider": "OPENROUTER", "model": VOXTRAL, "key": KEY, "acceptSend": True} | extra
        r = family.api.put(URL, headers=fresh(), json=body)
        family.seen.append(r.text)
        refused(r, 422, "VALIDATION_FAILED")
    refused(family.choose(key=None), 422, "VALIDATION_FAILED")
    assert family.fake.requests == []

    family.fake.status = {"/key": 401}
    assert refused(family.choose(), 422, "STT_KEY_REJECTED") == "OpenRouter non accetta questa chiave"
    family.fake.status = {}
    assert "non c'è" in refused(family.choose(model="mistralai/altro"), 422, "STT_MODEL")
    assert refused(family.choose(model=NOT_ZDR), 422, "STT_MODEL").startswith(
        "Questo modello non garantisce che la voce non venga conservata")
    for status in (0, 500, 429, 302):
        family.fake.status = {"/models": status}
        assert "non ho salvato niente" in refused(family.choose("GROQ", "whisper-large-v3-turbo", KEY2), 503,
                                                  "STT_UNAVAILABLE")
    family.fake.status = {"/endpoints/zdr": 500}
    refused(family.choose(), 503, "STT_UNAVAILABLE")
    assert family.stored() == []
    clean(family, caplog)


def test_change_keeps_the_key_only_for_the_same_provider(family: Family, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    assert family.choose("OPENAI", "gpt-transcribe", KEY).status_code == 200
    first = family.stored()
    family.fake.requests.clear()
    r = family.choose("OPENAI", "gpt-transcribe", key=None)
    assert r.status_code == 200 and r.json()["keyLast4"] == KEY[-4:]
    assert family.fake.requests[0].headers["authorization"] == f"Bearer {KEY}"
    assert family.stored()[0][2] != first[0][2]  # cifrata di nuovo, con un altro nonce
    r = family.choose("GROQ", "whisper-large-v3-turbo", key=None)
    assert r.status_code == 422 and r.json()["fields"] == ["key"]
    assert family.choose("GROQ", "whisper-large-v3-turbo", KEY2).json()["keyLast4"] == KEY2[-4:]
    assert [(p, last) for p, _, _, last in family.stored()] == [("GROQ", KEY2[-4:])]
    assert family.remove().json()["configured"] is False and family.stored() == []
    assert family.config()["stt"] == "REPLAY"
    clean(family, caplog)


@pytest.mark.parametrize("stt_url", ["http://stt", ""])
def test_family_choice_wins_over_the_local_engine(stack: Stack, db, caplog, stt_url: str) -> None:
    caplog.set_level(logging.DEBUG)
    f = Family(stack, db, stt_url=stt_url)
    assert f.config()["stt"] == ("REPLAY" if stt_url else "OFF")
    assert f.choose().status_code == 200
    config = f.config()
    assert (config["stt"], config["destination"]) == ("REMOTE", "OpenRouter")
    f.fake.requests.clear()
    sid = f.session()
    tid = f.turn(sid)
    f.segment(tid)
    (s,) = one(f.get(sid).json())["segments"]
    assert (s["state"], s["text"], s["uncertain"]) == ("DONE", SAID, [])
    assert s["pieces"] == [{"startMs": 0, "endMs": 900, "from": 0, "to": len(SAID)}]
    assert f.stt.calls == []  # il motore locale non riceve niente
    sent = json.loads(f.fake.requests[0].content)
    assert sent["provider"] == {"data_collection": "deny", "zdr": True} and sent["input_audio"]["format"] == "webm"
    assert f.fake.requests[0].headers["authorization"] == f"Bearer {KEY}"
    stored = database_text(stack.owner_dsn)
    assert "AUDIO-CANARINO" not in stored and AUDIO.hex() not in stored and "AUDIO-CANARINO" not in caplog.text
    assert SAID not in caplog.text
    f.fake.text = "   "
    f.segment(tid, AUDIO + b"silenzio", 1)
    assert [g["text"] for g in one(f.get(sid).json())["segments"]] == [SAID, ""]
    clean(f, caplog)


@pytest.mark.parametrize(("status", "code"), [(401, "STT_KEY_REJECTED"), (402, "STT_CREDIT"), (429, "STT_LIMIT"),
                                              (404, "STT_MODEL"), (415, "AUDIO_UNREADABLE"),
                                              (500, "STT_UNAVAILABLE")])
def test_failed_segment_says_why_and_can_be_retried(family: Family, caplog, status: int, code: str) -> None:
    caplog.set_level(logging.DEBUG)
    assert family.choose().status_code == 200
    family.fake.status = {"/transcriptions": status}
    sid = family.session()
    tid = family.turn(sid)
    seg = family.segment(tid)
    (s,) = one(family.get(sid).json())["segments"]
    assert (s["state"], s["errorCode"], s["text"]) == ("FAILED", code, None)
    family.fake.status = {}
    assert family.put(tid, seg).status_code == 202
    family.jobs.wait()
    assert one(family.get(sid).json())["segments"][0]["state"] == "DONE"
    family.seen.append(family.get(sid).text)
    clean(family, caplog)


def test_changed_secret_asks_for_the_key_again(stack: Stack, db, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    assert Family(stack, db).choose().status_code == 200
    f = Family(stack, db, secrets_key="un-altro-segreto-del-server-0123456789")
    v = f.view().json()
    assert v["configured"] is True and v["needsKey"] is True
    config = f.config()
    assert (config["stt"], config["destination"]) == ("OFF", None)  # nemmeno il motore locale: si reinserisce
    sid = f.session()
    r = f.put(f.turn(sid), str(uuid.uuid4()))
    assert r.status_code == 503 and r.json()["code"] == "STT_UNAVAILABLE"
    assert f.choose(key=None).status_code == 422
    assert f.fake.requests == [] and f.stt.calls == []
    assert f.choose().status_code == 200 and f.config()["stt"] == "REMOTE"
    clean(f, caplog)


@pytest.fixture
def real_families(stack: Stack):
    """Le famiglie di prova diventano vere solo per questa prova."""
    def mark(synthetic: bool) -> None:
        with psycopg.connect(stack.owner_dsn) as conn:
            conn.execute("UPDATE app.household SET synthetic = %s", (synthetic,))

    mark(False)
    yield
    mark(True)


def test_real_voice_stays_blocked(stack: Stack, db, real_families) -> None:
    f = Family(stack, db)
    assert f.choose().status_code == 200 and f.view().json()["realVoiceBlocked"] is True
    config = f.config()
    assert (config["stt"], config["destination"], config["realVoiceBlocked"]) == ("OFF", None, True)
    f.fake.requests.clear()
    sid = f.session()
    r = f.put(f.turn(sid), str(uuid.uuid4()))
    assert r.status_code == 503 and f.fake.requests == [] and f.stt.calls == []
    on = Family(stack, db, oral_real_voice=True)
    assert on.config()["stt"] == "REMOTE"


def test_other_household_and_erase(family: Family) -> None:
    assert family.choose().status_code == 200
    other = fresh("profilo-b")
    assert family.view(other).json()["configured"] is False
    assert family.api.get("/v1/oral/config", headers=other).json()["stt"] == "REPLAY"
    assert family.choose(key=None, h=other).status_code == 422
    assert family.remove(other).status_code == 200 and len(family.stored()) == 1
    assert family.choose("GROQ", "whisper-large-v3-turbo", KEY2, h=other).status_code == 200
    assert family.view().json()["keyLast4"] == KEY[-4:]
    r = family.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "ELIMINA"})
    assert r.status_code == 200, r.text
    assert family.view().json()["configured"] is False
    assert [(p, last) for p, _, _, last in family.stored()] == [("GROQ", KEY2[-4:])]


def test_function_off(stack: Stack, db) -> None:
    f = Family(stack, db, oral_flag="0")
    assert [f.view().status_code, f.choose().status_code, f.remove().status_code] == [404, 404, 404]


def test_migration_0026_and_without_it_everything_as_before(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0025_oral_memory")
    db = stack.api.app.state.db
    f = Family(stack, db)

    def as_before() -> None:
        config = f.config()
        assert (config["stt"], config["destination"], config["remoteSettings"]) == ("REPLAY", "questo computer", False)
        assert [f.view().status_code, f.choose().status_code, f.remove().status_code] == [404, 404, 404]
        sid = f.session()
        f.segment(f.turn(sid))
        assert one(f.get(sid).json())["segments"][0]["state"] == "DONE"
        assert f.fake.requests == []

    as_before()
    before = rows(dsn)
    alembic(dsn, "upgrade", "head")
    assert f.view().status_code == 200 and rows(dsn) == before
    assert f.choose().status_code == 200
    alembic(dsn, "downgrade", "0025_oral_memory")
    assert rows(dsn) == before
    erase = owner_query(dsn, "SELECT pg_get_functiondef('app.erase_household_data'::regproc)")[0][0]
    assert "oral_stt" not in erase and "oral_share" in erase
    f.fake.requests.clear()
    f.stt.calls.clear()
    as_before()
    assert f.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "ELIMINA"}).status_code == 200
    alembic(dsn, "upgrade", "head")
    assert owner_query(dsn, "SELECT version_num FROM alembic_version") == [("0026_oral_stt",)]
