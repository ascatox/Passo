"""passo-stt (CR-004 O1): contratto, token, limiti, replay, motore assente, niente contenuti su disco o nei log."""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import logging
import os
import struct
import sys
import threading
import time
import wave
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from passo_contracts.speech import MAX_AUDIO_BYTES, TRANSCRIBE_PATH, SpeechResult
from passo_stt import transcribers
from passo_stt.app import create_app, default_transcriber
from passo_stt.transcribers import ReplayTranscriber, WhisperTranscriber, pieces_from_segment

TOKEN = "test-service-token-0123456789"
SECRET = "Ottaviano vinse ad Azio"
AUDIO = b"RIFF-audio-finto-SEGRETO-DELLO-STUDENTE"


def scenario(tmp_path, **doc):
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def post(client, body=AUDIO, content_type="audio/webm;codecs=opus", token=TOKEN, ord_=None):
    headers = {"Content-Type": content_type}
    if token is not None:
        headers["X-Passo-Service-Token"] = token
    if ord_ is not None:
        headers["X-Passo-Segment-Ord"] = str(ord_)
    return client.post(TRANSCRIBE_PATH, content=body, headers=headers)


def client_for(transcriber, **kwargs):
    return TestClient(create_app(transcriber, TOKEN, **kwargs))


def assert_problem(res, status, code):
    assert res.status_code == status
    assert res.headers["content-type"].startswith("application/problem+json")
    assert res.json()["code"] == code


def test_contratto_e_scelta_della_voce(tmp_path):
    path = scenario(tmp_path, segments=[{"text": "primo"}, {"text": SECRET, "uncertain": ["Azio"]}],
                    bySha={hashlib.sha256(b"noto").hexdigest(): {"text": "per impronta"}},
                    default={"text": "predefinito"})
    with client_for(ReplayTranscriber(path)) as client:
        assert client.get("/healthz").json() == {"status": "ok", "mode": "REPLAY", "model": "replay", "ready": True}
        res = post(client, ord_=1)
        assert res.status_code == 200
        out = SpeechResult.model_validate(res.json())
        assert (out.mode, out.language, out.model) == ("REPLAY", "it", "replay")
        assert out.pieces[0].text == SECRET
        assert res.json()["pieces"][0]["uncertain"] == [{"from": 19, "to": 23}]
        assert post(client, b"noto", ord_=1).json()["pieces"][0]["text"] == "per impronta"
        assert post(client, ord_=9).json()["pieces"][0]["text"] == "predefinito"
        assert post(client).json()["pieces"][0]["text"] == "predefinito"
        # Riletto a ogni chiamata.
        scenario(tmp_path, default={"text": ""})
        assert post(client).json()["pieces"] == []


@pytest.mark.parametrize(("doc", "status", "code"), [
    ({}, 503, "STT_UNAVAILABLE"),
    ({"segments": [{"text": "solo il primo"}]}, 503, "STT_UNAVAILABLE"),
    ({"default": {"outcome": "UNAVAILABLE", "text": "x"}}, 503, "STT_UNAVAILABLE"),
    ({"default": {"uncertain": []}}, 503, "STT_UNAVAILABLE"),
    ({"default": {"outcome": "UNREADABLE"}}, 422, "AUDIO_UNREADABLE"),
])
def test_replay_non_inventa_testo(tmp_path, doc, status, code):
    with client_for(ReplayTranscriber(scenario(tmp_path, **doc))) as client:
        assert_problem(post(client, ord_=3), status, code)


def test_replay_senza_file_non_e_pronto(tmp_path):
    with client_for(ReplayTranscriber(tmp_path / "manca.json")) as client:
        assert client.get("/healthz").json()["ready"] is False
        assert_problem(post(client), 503, "STT_UNAVAILABLE")


def test_replay_solo_in_locale_o_nei_test():
    with pytest.raises(RuntimeError):
        default_transcriber({"PASSO_ENV": "staging", "PASSO_STT_MODE": "REPLAY"})
    with pytest.raises(RuntimeError):
        default_transcriber({"PASSO_STT_MODE": "CLOUD"})
    assert isinstance(default_transcriber({"PASSO_ENV": "test", "PASSO_STT_MODE": "REPLAY"}), ReplayTranscriber)
    assert isinstance(default_transcriber({"PASSO_ENV": "staging"}), WhisperTranscriber)


def test_token(tmp_path):
    with client_for(ReplayTranscriber(scenario(tmp_path, default={"text": "a"}))) as client:
        for token in (None, "", "sbagliato"):
            assert_problem(post(client, token=token), 401, "UNAUTHENTICATED")
    with pytest.raises(RuntimeError):
        create_app(ReplayTranscriber(None), "")


def test_limiti_e_formati(tmp_path):
    with client_for(ReplayTranscriber(scenario(tmp_path, default={"text": "a"}))) as client:
        assert_problem(post(client, b"x" * (MAX_AUDIO_BYTES + 1)), 413, "TOO_LARGE")
        # Senza Content-Length il limite vale lo stesso, mentre i byte arrivano.
        chunks = (b"x" * 1_000_000 for _ in range(13))
        assert_problem(post(client, chunks), 413, "TOO_LARGE")
        assert_problem(post(client, content_type="audio/mpeg"), 422, "AUDIO_UNREADABLE")
        assert_problem(post(client, b""), 422, "AUDIO_UNREADABLE")
        assert_problem(post(client, ord_="due"), 422, "VALIDATION_FAILED")
        for ok in ("audio/webm", "audio/mp4;codecs=mp4a.40.2", "audio/ogg;codecs=opus", "audio/wav"):
            assert post(client, content_type=ok).status_code == 200


def test_un_lavoro_alla_volta_coda_e_tempo_limite(tmp_path):
    path = scenario(tmp_path, default={"text": "a", "delayMs": 400})
    with client_for(ReplayTranscriber(path), queue_size=0) as client:
        codes: list[int] = []
        first = threading.Thread(target=lambda: codes.append(post(client).status_code))
        first.start()
        time.sleep(0.1)
        assert_problem(post(client), 503, "STT_UNAVAILABLE")
        first.join()
        assert codes == [200]
        assert post(client).status_code == 200  # la coda si libera
    with client_for(ReplayTranscriber(path), timeout_s=0.05) as client:
        assert_problem(post(client), 503, "STT_UNAVAILABLE")


def test_motore_non_installato(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)  # l'import fallisce
    engine = WhisperTranscriber("/modelli/small")
    with client_for(engine) as client:
        engine._loader.join(5)
        assert client.get("/healthz").json() == {"status": "ok", "mode": "LOCAL", "model": "small", "ready": False}
        assert_problem(post(client), 503, "STT_UNAVAILABLE")
    assert "extra" in caplog.text


def test_modello_mancante(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("manca")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=boom))
    engine = WhisperTranscriber("small")
    engine.load()
    assert engine.ready is False


def word(text, probability, start=0.0, end=0.0):
    return SimpleNamespace(word=text, probability=probability, start=start, end=end)


def test_intervalli_incerti_sulle_parole():
    segment = SimpleNamespace(start=1.2, end=3.4, text="ignorato", words=[
        word(" Vinse", 0.9), word(" ad", 0.2), word(" Azio,", 0.3), word(" poi", 0.99), word(" tornò.", 0.1)])
    [piece] = pieces_from_segment(segment)
    assert piece.text == "Vinse ad Azio, poi tornò."
    assert [piece.text[r.from_:r.to] for r in piece.uncertain] == ["ad Azio", "tornò"]
    assert (piece.start_ms, piece.end_ms) == (1200, 3400)
    assert pieces_from_segment(SimpleNamespace(start=0, end=1, text="  ", words=[])) == []


def test_una_pausa_lunga_divide_il_pezzo():
    """Il silenzio non entra in un pezzo: ogni frase si può riascoltare al suo posto."""
    segment = SimpleNamespace(start=0.0, end=26.0, text="", words=[
        word(" Prima.", 0.9, 0.2, 2.5), word(" Dopo", 0.2, 22.9, 23.4), word(" ancora.", 0.9, 23.5, 25.9)])
    first, second = pieces_from_segment(segment)
    assert (first.text, first.start_ms, first.end_ms) == ("Prima.", 0, 2500)
    assert (second.text, second.start_ms, second.end_ms) == ("Dopo ancora.", 22900, 26000)
    assert [second.text[r.from_:r.to] for r in second.uncertain] == ["Dopo"]


def test_opzioni_fedeli_del_motore(monkeypatch):
    """Lingua italiana, nessun contesto precedente, filtro della voce e nessun suggerimento sui contenuti."""
    seen = {}

    class Engine:
        def transcribe(self, audio, **options):
            seen.update(options)
            return iter([SimpleNamespace(start=0.0, end=1.0, text=" ciao", words=[])]), None

    monkeypatch.setattr(transcribers, "decode", lambda data: [0.0] * 32_000)
    engine = WhisperTranscriber("small")
    engine._engine = Engine()
    out = engine.transcribe(b"x", 0, threading.Event())
    assert (out.duration_ms, out.pieces[0].text) == (2000, "ciao")
    assert seen == {"language": "it", "condition_on_previous_text": False, "vad_filter": True,
                    "word_timestamps": True, "initial_prompt": None}


def test_nei_log_solo_conteggi_e_nessun_file_scritto(tmp_path, caplog, monkeypatch):
    path = scenario(tmp_path, default={"text": SECRET})
    caplog.set_level(logging.DEBUG)
    written: list[str] = []
    real_open, real_os_open = builtins.open, os.open

    def spy_open(file, mode="r", *args, **kwargs):
        if set(mode) & set("wax+"):
            written.append(str(file))
        return real_open(file, mode, *args, **kwargs)

    def spy_os_open(file, flags, *args, **kwargs):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
            written.append(str(file))
        return real_os_open(file, flags, *args, **kwargs)

    with client_for(ReplayTranscriber(path)) as client:
        monkeypatch.setattr(builtins, "open", spy_open)
        monkeypatch.setattr(io, "open", spy_open)
        monkeypatch.setattr(os, "open", spy_os_open)
        assert post(client, AUDIO * 50_000).status_code == 200  # circa 2 MB: oltre le soglie di spool
        assert_problem(post(client, AUDIO, content_type="audio/mpeg"), 422, "AUDIO_UNREADABLE")
        monkeypatch.undo()
    assert written == []
    for forbidden in (SECRET, "Azio", "SEGRETO", "audio-finto"):
        assert forbidden not in caplog.text


def _wav(seconds: float) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16_000)
        w.writeframes(struct.pack("<h", 0) * int(16_000 * seconds))
    return out.getvalue()


def test_motore_vero_facoltativo():
    """Con faster-whisper e PASSO_STT_MODEL: silenzio senza testo, byte rotti 422, durata limitata."""
    pytest.importorskip("faster_whisper", reason="extra «whisper» non installato")
    model = os.environ.get("PASSO_STT_MODEL")
    if not model:
        pytest.skip("PASSO_STT_MODEL non impostata: nessun modello da caricare")
    engine = WhisperTranscriber(model)
    engine.load()
    assert engine.ready
    with client_for(engine) as client:
        engine._loader.join(60)
        res = post(client, _wav(5), content_type="audio/wav")
        assert res.status_code == 200
        assert (res.json()["pieces"], res.json()["duration_ms"], res.json()["mode"]) == ([], 5000, "LOCAL")
        assert_problem(post(client, b"non e audio" * 100), 422, "AUDIO_UNREADABLE")
    with pytest.raises(transcribers.AudioTooLong):
        transcribers.decode(_wav(3), max_seconds=1)
