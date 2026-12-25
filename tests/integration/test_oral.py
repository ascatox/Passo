"""CR-004 O1 · «Ripeti con Passo»: trascrizione, revisione, conferma, pulizia e riservatezza (OR01-OR03 lato server).

passo-stt è finto e in-process (httpx.MockTransport), oppure l'app vera di passo_stt in REPLAY. Nessun audio vero.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import replace
from datetime import datetime

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from passo_core.app import create_public_app
from passo_stt.app import create_app as create_stt_app
from passo_stt.transcribers import ReplayTranscriber

from .conftest import ACTOR_IDS, PROFILE_A, PROFILE_B, SERVICE_TOKEN, Stack, owner_query
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_training import plan

AUDIO = b"\x1aE\xdf\xa3 AUDIO-CANARINO-4T8 primo"
AUDIO2 = b"\x1aE\xdf\xa3 AUDIO-CANARINO-4T8 secondo"
WORDS = "PAROLACANARINO7X"


class FakeStt:
    """Motore finto. `gate` trattiene la risposta finché il test non la lascia passare."""

    def __init__(self) -> None:
        self.calls: list[bytes] = []
        self.text = f"Augusto nel 27 {WORDS}"
        self.status = 200
        self.ready = True
        self.gate: threading.Event | None = None
        self.gates: dict[bytes, threading.Event] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"status": "ok", "mode": "REPLAY", "model": "finto", "ready": self.ready})
        assert request.headers["X-Passo-Service-Token"] == SERVICE_TOKEN
        body = request.content
        self.calls.append(body)
        gate = self.gates.get(body, self.gate)
        status, text = self.status, self.text
        if gate:
            assert gate.wait(10)
        if status == 0:
            raise httpx.ReadTimeout("scaduto", request=request)
        if status != 200:
            return httpx.Response(status, json={})
        pieces = [{"start_ms": 0, "end_ms": 900, "text": text, "uncertain": [{"from": 0, "to": min(7, len(text))}]}] if text else []
        return httpx.Response(200, json={"pieces": pieces, "language": "it", "model": "finto", "mode": "REPLAY",
                                         "elapsed_ms": 1, "duration_ms": 900})


class Oral:
    def __init__(self, stack: Stack, db, client: httpx.Client | None = None, **settings) -> None:
        self.stack = stack
        self.stt = FakeStt()
        s = replace(stack.settings, stt_url="http://stt", **settings)
        client = client or httpx.Client(transport=httpx.MockTransport(self.stt), base_url="http://stt")
        self.api = TestClient(create_public_app(s, db, ai=stack.ai, stt=client))
        self.h = stack.login()

    @property
    def jobs(self):
        return self.api.app.state.oral_jobs

    def get(self, sid: str, h: dict | None = None):
        return self.api.get(f"/v1/oral/sessions/{sid}", headers=h or self.h)

    def session(self, **extra) -> str:
        sid = str(uuid.uuid4())
        r = self.api.post("/v1/oral/sessions", headers=self.h, json={
            "id": sid, "profileId": PROFILE_A, "subject": "Storia", "topic": "Augusto", "mode": "LISTEN", **extra})
        assert r.status_code == 201, r.text
        return sid

    def turn(self, sid: str, corrects: str | None = None) -> str:
        tid = str(uuid.uuid4())
        r = self.api.post(f"/v1/oral/sessions/{sid}/turns", headers=self.h,
                          json={"id": tid, "correctsTurnId": corrects})
        assert r.status_code == 201, r.text
        return tid

    def put(self, tid: str, seg: str, data: bytes = AUDIO, ord_: int = 0, h: dict | None = None,
            mime: str = "audio/webm;codecs=opus"):
        return self.api.put(f"/v1/oral/turns/{tid}/segments/{seg}?ord={ord_}&startedMs={ord_ * 30000}&durationMs=900",
                            content=data, headers={**(h or self.h), "Content-Type": mime})

    def segment(self, tid: str, data: bytes = AUDIO, ord_: int = 0) -> str:
        seg = str(uuid.uuid4())
        r = self.put(tid, seg, data, ord_)
        assert r.status_code == 202, r.text
        self.jobs.wait()
        return seg

    def close(self, tid: str, n: int):
        r = self.api.post(f"/v1/oral/turns/{tid}/close", headers=self.h, json={"segments": n})
        assert r.status_code == 200, r.text
        return r.json()

    def text(self, tid: str, revision: int, segments: list | None = None, manual: str | None = None):
        return self.api.put(f"/v1/oral/turns/{tid}/text", headers=self.h,
                            json={"revision": revision, "segments": segments or [], "manual": manual})

    def confirm(self, tid: str, revision: int):
        return self.api.post(f"/v1/oral/turns/{tid}/confirm", headers=self.h, json={"revision": revision})

    def turns(self, sid: str) -> list[dict]:
        return self.get(sid).json()["turns"]


@pytest.fixture
def oral(stack: Stack, db) -> Oral:
    return Oral(stack, db)


def one(view: dict) -> dict:
    return view["turns"][-1]


def database_text(dsn: str) -> str:
    """Tutto il contenuto di tutte le tabelle dell'applicazione e delle code."""
    with psycopg.connect(dsn) as conn:
        tables = [t for (t,) in conn.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname IN "
            "('app', 'ingest', 'search', 'lab', 'pgmq')")]
        return "".join(str(r[0]) for t in tables for r in conn.execute(f"SELECT to_jsonb(t)::text FROM {t} t"))  # noqa: S608


def test_or01_two_segments_review_and_confirm(oral: Oral) -> None:
    config = oral.api.get("/v1/oral/config", headers=oral.h).json()
    assert config == {"stt": "REPLAY", "destination": "questo computer", "realVoiceBlocked": False,
                      "modes": ["LISTEN", "COACH", "ASK"], "maxSegmentSeconds": 600, "maxSegmentBytes": 12582912,
                      "retentionHours": 24, "keepDays": 30, "materials": True, "compare": True, "review": True,
                      "mapTool": True, "memory": True, "remoteSettings": True}
    assert oral.api.get("/v1/features").json()["oral"] is True
    sid = oral.session()
    tid = oral.turn(sid)
    a = oral.segment(tid)
    oral.stt.text = ""  # venti secondi di silenzio: esito valido, il turno resta aperto
    oral.segment(tid, b"silenzio", 1)
    oral.stt.text = "Morì nel 14"
    b = oral.segment(tid, AUDIO2, 2)
    t = one(oral.get(sid).json())
    assert t["state"] == "OPEN" and [s["state"] for s in t["segments"]] == ["DONE", "DONE", "DONE"]
    first = t["segments"][0]
    assert first["uncertain"] == [{"from": 0, "to": 7}]
    assert first["pieces"] == [{"startMs": 0, "endMs": 900, "from": 0, "to": len(first["text"])}]
    assert oral.confirm(tid, t["revision"]).json()["code"] == "ORAL_NOT_CONFIRMABLE"  # manca «Ho finito»

    t = one(oral.close(tid, 3))
    assert t["state"] == "CLOSED"
    r = oral.confirm(tid, t["revision"])
    assert r.status_code == 200 and one(r.json())["confirmedRevision"] == t["revision"]
    assert oral.confirm(tid, t["revision"]).status_code == 200  # ripetuta: nessun effetto

    # Modifica dopo la conferma: revisione nuova, turno da riconfermare, niente più allineamento su quella parte.
    r = oral.text(tid, t["revision"], [{"id": a, "text": "Augusto nel 27 avanti Cristo", "unresolved": False}])
    n = one(r.json())
    assert (n["state"], n["revision"], n["confirmedRevision"]) == ("CLOSED", t["revision"] + 1, None)
    assert n["segments"][0]["edited"] and not n["segments"][0]["pieces"] and not n["segments"][0]["uncertain"]
    assert n["segments"][2]["id"] == b and n["segments"][2]["pieces"]

    # Revisione superata: 412, nulla cambia. Lo stesso invio ripetuto invece non dà errore.
    old = oral.text(tid, t["revision"], [{"id": a, "text": "altro", "unresolved": False}])
    assert old.status_code == 412 and old.json()["code"] == "VERSION_MISMATCH"
    assert old.json()["currentRevision"] == n["revision"]
    again = oral.text(tid, t["revision"], [{"id": a, "text": "Augusto nel 27 avanti Cristo", "unresolved": False}])
    assert again.status_code == 200 and one(again.json())["revision"] == n["revision"]
    assert oral.confirm(tid, t["revision"]).status_code == 412

    # Un turno che corregge il precedente: uno solo aperto alla volta.
    second = oral.turn(sid, corrects=tid)
    r = oral.api.post(f"/v1/oral/sessions/{sid}/turns", headers=oral.h, json={"id": str(uuid.uuid4())})
    assert r.status_code == 409 and r.json()["code"] == "ORAL_TURN_OPEN"
    assert oral.turns(sid)[1]["correctsTurnId"] == tid and oral.turns(sid)[1]["id"] == second

    assert oral.api.post(f"/v1/oral/sessions/{sid}/active", headers=oral.h, json={"seconds": 80}).status_code == 200
    r = oral.api.post(f"/v1/oral/sessions/{sid}/active", headers=oral.h, json={"seconds": 20})
    assert r.json()["activeSeconds"] == 80


def test_ids_are_idempotent_and_start_one_job(oral: Oral) -> None:
    sid = oral.session()
    body = {"id": sid, "profileId": PROFILE_A, "subject": "Storia", "topic": "Augusto", "mode": "LISTEN"}
    assert oral.api.post("/v1/oral/sessions", headers=oral.h, json=body).status_code == 200
    assert oral.api.post("/v1/oral/sessions", headers=oral.h, json={**body, "subject": "Arte"}).status_code == 409
    tid = oral.turn(sid)
    r = oral.api.post(f"/v1/oral/sessions/{sid}/turns", headers=oral.h, json={"id": tid, "correctsTurnId": None})
    assert r.status_code == 201 and len(r.json()["turns"]) == 1

    oral.stt.gate = gate = threading.Event()
    seg = str(uuid.uuid4())
    assert one(oral.put(tid, seg).json())["segments"][0]["state"] == "RUNNING"
    assert oral.put(tid, seg).status_code == 202  # in lavorazione
    r = oral.put(tid, seg, AUDIO2)
    assert r.status_code == 409 and r.json()["code"] == "ORAL_SEGMENT_CONFLICT"
    assert oral.put(tid, str(uuid.uuid4())).status_code == 409  # stesso posto, altro segmento
    gate.set()
    oral.jobs.wait()
    assert oral.put(tid, seg).status_code == 202  # già scritto
    oral.jobs.wait()
    assert len(oral.stt.calls) == 1
    assert owner_query(oral.stack.owner_dsn, "SELECT count(*) FROM ingest.idempotency") == [(0,)]


def test_or02_engine_errors_retry_and_manual_text(oral: Oral) -> None:
    sid = oral.session()
    tid = oral.turn(sid)
    ok = oral.segment(tid)
    oral.stt.status = 503
    seg = oral.segment(tid, AUDIO2, 1)
    oral.stt.status = 422
    bad = oral.segment(tid, b"rumore", 2)
    oral.stt.status = 0
    oral.segment(tid, b"lento", 3)
    t = one(oral.close(tid, 4))
    assert [(s["state"], s["errorCode"]) for s in t["segments"]] == [
        ("DONE", None), ("FAILED", "STT_UNAVAILABLE"), ("FAILED", "AUDIO_UNREADABLE"), ("FAILED", "STT_TIMEOUT")]
    assert oral.confirm(tid, t["revision"]).status_code == 409

    # Nuovo tentativo mirato: parte solo quello non riuscito.
    oral.stt.status, oral.stt.text = 200, "Ottaviano"
    calls = len(oral.stt.calls)
    assert oral.put(tid, seg, AUDIO2, 1).status_code == 202
    assert oral.put(tid, ok).status_code == 202
    oral.jobs.wait()
    assert oral.stt.calls[calls:] == [AUDIO2]
    t = one(oral.get(sid).json())
    assert t["segments"][1]["state"] == "DONE" and t["segments"][1]["text"] == "Ottaviano"

    # Le parti rimaste: una scritta a mano, una lasciata in sospeso.
    lost = t["segments"][3]["id"]
    r = oral.text(tid, t["revision"], [{"id": bad, "text": "scritto a mano", "unresolved": False},
                                        {"id": lost, "text": "", "unresolved": True}])
    t = one(r.json())
    assert (t["segments"][2]["state"], t["segments"][2]["errorCode"]) == ("MANUAL", None)
    assert t["segments"][3]["unresolved"] and t["segments"][3]["state"] == "FAILED"
    assert oral.confirm(tid, t["revision"]).status_code == 200


def test_segment_that_never_arrived_and_manual_turn(oral: Oral) -> None:
    sid = oral.session()
    tid = oral.turn(sid)
    t = one(oral.close(tid, 1))  # registrato un segmento, mai arrivato
    assert oral.confirm(tid, t["revision"]).status_code == 409
    t = one(oral.text(tid, t["revision"], manual="Lo scrivo io").json())
    assert t["segments"][0]["state"] == "MANUAL" and not t["segments"][0]["edited"]
    assert oral.confirm(tid, t["revision"]).status_code == 200
    t = one(oral.text(tid, t["revision"], manual="Lo scrivo meglio").json())
    assert len(t["segments"]) == 1 and t["state"] == "CLOSED"
    t = one(oral.text(tid, t["revision"], manual="").json())
    assert t["segments"] == [] and oral.confirm(tid, t["revision"]).status_code == 409


def test_engine_off_and_bad_audio(stack: Stack, db) -> None:
    off = Oral(stack, db)
    off.stt.ready = False
    config = off.api.get("/v1/oral/config", headers=off.h).json()
    assert (config["stt"], config["destination"], config["realVoiceBlocked"]) == ("OFF", None, False)
    sid = off.session()
    tid = off.turn(sid)
    r = off.put(tid, str(uuid.uuid4()))
    assert r.status_code == 503 and r.json()["code"] == "STT_UNAVAILABLE"
    assert one(off.get(sid).json())["segments"] == [] and off.stt.calls == []
    off.close(tid, 0)
    t = one(off.text(tid, 1, manual="A mano funziona").json())
    assert off.confirm(tid, t["revision"]).status_code == 200

    on = Oral(stack, db)
    tid = on.turn(on.session())
    assert on.put(tid, str(uuid.uuid4()), mime="video/mp4").status_code == 415
    assert on.put(tid, str(uuid.uuid4()), b"").status_code == 422
    assert on.put(tid, str(uuid.uuid4()), b"0" * (12 * 1024 * 1024 + 1)).status_code == 413
    assert on.stt.calls == []


def test_queue_is_bounded(stack: Stack, db) -> None:
    o = Oral(stack, db, oral_max_jobs=1)
    o.stt.gate = gate = threading.Event()
    tid = o.turn(o.session())
    assert o.put(tid, str(uuid.uuid4())).status_code == 202
    r = o.put(tid, str(uuid.uuid4()), AUDIO2, 1)
    assert r.status_code == 503 and r.json()["code"] == "ORAL_BUSY"
    gate.set()
    o.jobs.wait()
    assert o.put(tid, str(uuid.uuid4()), AUDIO2, 1).status_code == 202
    o.jobs.wait()


def test_running_over_the_limit_reads_as_failed_and_late_result_is_ignored(oral: Oral) -> None:
    oral.stt.gate = gate = threading.Event()
    sid = oral.session()
    tid = oral.turn(sid)
    seg = str(uuid.uuid4())
    oral.put(tid, seg)
    owner_query(oral.stack.owner_dsn, "UPDATE app.oral_segment SET attempt_at = now() - interval '1 day' RETURNING 1")
    s = one(oral.get(sid).json())["segments"][0]
    assert (s["state"], s["errorCode"]) == ("FAILED", "STT_TIMEOUT")
    gate.set()
    oral.jobs.wait()
    assert one(oral.get(sid).json())["segments"][0]["text"] is None


def test_late_result_of_an_old_attempt_changes_nothing(oral: Oral) -> None:
    sid = oral.session()
    tid = oral.turn(sid)
    first = threading.Event()
    oral.stt.gates[AUDIO] = first
    oral.stt.text = "vecchio"
    seg = str(uuid.uuid4())
    oral.put(tid, seg)
    owner_query(oral.stack.owner_dsn, "UPDATE app.oral_segment SET attempt_at = now() - interval '1 day' RETURNING 1")
    while not oral.stt.calls:  # il primo tentativo ha già letto il suo testo
        threading.Event().wait(0.01)
    second = threading.Event()
    oral.stt.gates[AUDIO] = second
    oral.stt.text = "nuovo"
    assert oral.put(tid, seg).status_code == 202
    second.set()
    first.set()
    oral.jobs.wait()
    assert one(oral.get(sid).json())["segments"][0]["text"] == "nuovo"


@pytest.mark.parametrize("end", ["discard", "finish", "delete", "revoke"])
def test_late_result_after_the_end_writes_nothing(oral: Oral, end: str) -> None:
    oral.stt.gate = gate = threading.Event()
    sid = oral.session()
    tid = oral.turn(sid)
    oral.put(tid, str(uuid.uuid4()))
    base = f"/v1/oral/sessions/{sid}"
    if end == "discard":
        assert oral.api.post(f"{base}/discard", headers=oral.h).status_code == 204
        assert oral.api.post(f"{base}/discard", headers=oral.h).status_code == 204
    elif end == "delete":
        assert oral.api.delete(base, headers=oral.h).status_code == 204
    elif end == "finish":
        r = oral.api.post(f"{base}/finish", headers=oral.h, json={"keepText": False})
        assert r.status_code == 200 and r.json()["turns"] == []
    else:
        owner_query(oral.stack.owner_dsn, "UPDATE app.member SET revoked_at = now() WHERE actor_id = %s RETURNING 1",
                    (ACTOR_IDS["profilo-a"],))
    gate.set()
    oral.jobs.wait()
    everything = database_text(oral.stack.owner_dsn)
    assert WORDS not in everything and "AUDIO-CANARINO" not in everything
    if end == "revoke":
        assert owner_query(oral.stack.owner_dsn, "SELECT state, text FROM app.oral_segment") == [("RUNNING", None)]
        assert oral.get(sid).status_code == 403
    elif end != "finish":
        r = oral.get(sid)
        assert r.status_code == 410 and r.json()["code"] == "ORAL_DISCARDED"
        body = {"id": sid, "profileId": PROFILE_A, "subject": "Storia", "topic": "Augusto", "mode": "LISTEN"}
        assert oral.api.post("/v1/oral/sessions", headers=oral.h, json=body).status_code == 410
        assert oral.put(tid, str(uuid.uuid4())).status_code == 404  # il turno non c'è più


def test_finish_keep_text_then_forget(oral: Oral) -> None:
    sid = oral.session()
    tid = oral.turn(sid)
    oral.segment(tid)
    base = f"/v1/oral/sessions/{sid}"
    v = oral.api.post(f"{base}/finish", headers=oral.h, json={"keepText": True}).json()
    days = datetime.fromisoformat(v["keepUntil"]) - datetime.fromisoformat(v["createdAt"])
    assert v["state"] == "COMPLETED" and v["textKept"] and 29 <= days.days <= 30
    assert WORDS in one(v)["segments"][0]["text"] and one(v)["state"] == "CLOSED"
    assert oral.put(tid, str(uuid.uuid4())).status_code == 409
    assert oral.api.post(f"{base}/discard", headers=oral.h).status_code == 409
    listed = oral.api.get(f"/v1/profiles/{PROFILE_A}/oral", headers=oral.h).json()
    assert [s["id"] for s in listed] == [sid]
    assert oral.api.get(f"/v1/profiles/{PROFILE_A}/oral?open=true", headers=oral.h).json() == []

    # Passati i 30 giorni il testo se ne va, anche solo leggendo; resta la riga senza contenuti.
    owner_query(oral.stack.owner_dsn, "UPDATE app.oral_session SET keep_until = now() - interval '1 s' RETURNING 1")
    v = oral.get(sid).json()
    assert (v["textKept"], v["turns"], v["keepUntil"], v["subject"]) == (False, [], None, "Storia")
    assert WORDS not in database_text(oral.stack.owner_dsn)
    assert oral.api.delete(base, headers=oral.h).status_code == 204
    assert oral.get(sid).status_code == 410


@pytest.mark.parametrize("how", ["read", "sweep"])
def test_expired_after_24_hours(oral: Oral, how: str) -> None:
    sid = oral.session()
    oral.segment(oral.turn(sid))
    owner_query(oral.stack.owner_dsn, "UPDATE app.oral_session SET expires_at = now() - interval '1 s' RETURNING 1")
    assert oral.api.get(f"/v1/profiles/{PROFILE_A}/oral", headers=oral.h).json() == []
    if how == "read":
        r = oral.get(sid)
        assert r.status_code == 410 and r.json()["code"] == "ORAL_EXPIRED"
    else:
        headers = {"X-Passo-Service-Token": SERVICE_TOKEN}
        assert oral.stack.internal.post("/internal/v1/sweep", headers=headers).json()["oralExpired"] == 1
        assert oral.get(sid).status_code == 410
    assert owner_query(oral.stack.owner_dsn, "SELECT state, subject FROM app.oral_session") == [("EXPIRED", "")]
    assert WORDS not in database_text(oral.stack.owner_dsn)


def test_real_family_needs_authorization(stack: Stack, db) -> None:
    owner_query(stack.owner_dsn, "UPDATE app.household SET synthetic = false WHERE slug = 'fam-1' RETURNING 1")
    try:
        o = Oral(stack, db)
        c = o.api.get("/v1/oral/config", headers=o.h).json()
        assert (c["stt"], c["realVoiceBlocked"], c["destination"]) == ("OFF", True, None)
        tid = o.turn(o.session())
        assert o.put(tid, str(uuid.uuid4())).status_code == 503 and o.stt.calls == []
        allowed = Oral(stack, db, oral_real_voice=True)
        assert allowed.api.get("/v1/oral/config", headers=allowed.h).json()["stt"] == "REPLAY"
        assert allowed.put(tid, str(uuid.uuid4())).status_code == 202
        allowed.jobs.wait()
        assert len(allowed.stt.calls) == 1
    finally:
        owner_query(stack.owner_dsn, "UPDATE app.household SET synthetic = true WHERE slug = 'fam-1' RETURNING 1")


def test_another_household_sees_nothing(oral: Oral) -> None:
    sid = oral.session()
    tid = oral.turn(sid)
    seg = oral.segment(tid)
    other = oral.stack.login("profilo-b")
    body = {"id": sid, "profileId": PROFILE_B, "subject": "Storia", "mode": "LISTEN"}
    profiles = oral.api.get("/v1/me", headers=other).json()["profiles"]
    r = oral.api.post("/v1/oral/sessions", headers=other, json={**body, "profileId": profiles[0]["id"]})
    assert r.status_code == 404
    assert oral.api.post("/v1/oral/sessions", headers=other, json={**body, "id": str(uuid.uuid4()),
                                                                   "profileId": PROFILE_A}).status_code == 404
    assert oral.get(sid, other).status_code == 404
    calls = len(oral.stt.calls)
    assert oral.put(tid, seg, h=other).status_code == 404 and len(oral.stt.calls) == calls
    # Un turno proprio con l'ID di un segmento altrui: 404, senza toccare l'altro.
    mine = str(uuid.uuid4())
    own = oral.api.post("/v1/oral/sessions", headers=other, json={**body, "id": mine, "profileId": profiles[0]["id"]})
    assert own.status_code == 201
    other_turn = str(uuid.uuid4())
    assert oral.api.post(f"/v1/oral/sessions/{mine}/turns", headers=other, json={"id": other_turn}).status_code == 201
    assert oral.put(other_turn, seg, h=other).status_code == 404
    assert one(oral.get(sid).json())["segments"][0]["state"] == "DONE"


def test_plan_block_is_checked_and_the_plan_never_changes(oral: Oral) -> None:
    stack, h = oral.stack, oral.h
    active = plan(stack, h, ("Storia", 5))
    work = next(b for b in active["blocks"] if b["type"] == "WORK")
    q = ("SELECT (SELECT json_agg(t ORDER BY t.id) FROM app.plan t)::text, "
         "(SELECT json_agg(t ORDER BY t.seq) FROM app.plan_block t)::text, "
         "(SELECT json_agg(t ORDER BY t.id) FROM app.commitment t)::text, "
         "(SELECT json_agg(t) FROM app.work_item t)::text")
    before = owner_query(stack.owner_dsn, q)
    body = {"profileId": PROFILE_A, "subject": "storia", "mode": "LISTEN", "planId": active["id"],
            "blockSeq": work["seq"]}

    def post(**extra):
        return oral.api.post("/v1/oral/sessions", headers=h, json={"id": str(uuid.uuid4()), **body, **extra})

    r = post()
    assert r.status_code == 201 and r.json()["blockSeq"] == work["seq"] and r.json()["blockLabel"]
    assert post(subject="Fisica").status_code == 422
    assert post(blockSeq=99).status_code == 404
    assert post(planId=str(uuid.uuid4())).status_code == 404
    assert post(blockSeq=None).status_code == 422
    assert owner_query(stack.owner_dsn, q) == before


def test_no_content_in_logs_or_in_the_database(oral: Oral, all_logs) -> None:
    sid = oral.session()
    tid = oral.turn(sid)
    oral.segment(tid)
    oral.stt.status = 503
    oral.segment(tid, AUDIO2, 1)
    t = one(oral.close(tid, 2))
    oral.text(tid, t["revision"], manual=f"a mano {WORDS}")
    oral.text(tid, 1, manual=f"revisione vecchia {WORDS}")
    r = oral.api.put(f"/v1/oral/turns/{tid}/text", headers=oral.h, json={"revision": 1, "manual": WORDS, "x": WORDS})
    assert r.status_code == 422 and WORDS not in r.text
    assert "AUDIO-CANARINO" not in database_text(oral.stack.owner_dsn)
    oral.api.post(f"/v1/oral/sessions/{sid}/finish", headers=oral.h, json={"keepText": False})
    assert WORDS not in database_text(oral.stack.owner_dsn)
    assert not [p for p in oral.stack.settings.blob_dir.rglob("*") if p.is_file()]
    assert all_logs.records and WORDS not in all_logs.text and "AUDIO-CANARINO" not in all_logs.text


def test_erase_household_removes_oral(oral: Oral) -> None:
    from .test_documents import fresh

    oral.segment(oral.turn(oral.session()))
    assert oral.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "ELIMINA"}).status_code == 200
    for table in ("oral_session", "oral_turn", "oral_segment"):
        assert owner_query(oral.stack.owner_dsn, f"SELECT count(*) FROM app.{table}") == [(0,)]  # noqa: S608


def test_with_the_real_replay_service(stack: Stack, db, tmp_path) -> None:
    scenario = tmp_path / "stt.json"
    scenario.write_text('{"segments": [{"text": "Il primo cittadino", "uncertain": ["primo"]}]}', encoding="utf-8")
    stt = TestClient(create_stt_app(ReplayTranscriber(scenario), SERVICE_TOKEN))
    o = Oral(stack, db, client=stt)
    sid = o.session()
    o.segment(o.turn(sid))
    s = one(o.get(sid).json())["segments"][0]
    assert s["state"] == "DONE" and s["text"] == "Il primo cittadino" and s["uncertain"] == [{"from": 3, "to": 8}]


def test_function_off(stack: Stack, db, caplog) -> None:
    caplog.set_level(logging.INFO)
    o = Oral(stack, db, oral_flag="0")
    assert o.api.get("/v1/features").json()["oral"] is False
    for method, path, body in (("GET", "/v1/oral/config", None), ("GET", f"/v1/profiles/{PROFILE_A}/oral", None),
                               ("GET", f"/v1/oral/sessions/{uuid.uuid4()}", None),
                               ("POST", "/v1/oral/sessions", {"id": str(uuid.uuid4()), "profileId": PROFILE_A,
                                                              "subject": "Storia", "mode": "LISTEN"})):
        assert o.api.request(method, path, json=body, headers=o.h).status_code == 404, path


def test_migration_0019_and_rollback(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0018_training")
    h = stack.login()
    db = stack.api.app.state.db
    api = TestClient(create_public_app(replace(stack.settings, stt_url="http://stt"), db, ai=stack.ai))
    body = {"id": str(uuid.uuid4()), "profileId": PROFILE_A, "subject": "Storia", "mode": "LISTEN"}
    # Codice nuovo, database alla 0018: funzione spenta, il resto lavora, lo sweeper non si rompe.
    assert api.get("/v1/features").json()["oral"] is False
    assert api.post("/v1/oral/sessions", headers=h, json=body).status_code == 404
    assert api.get("/v1/me", headers=h).status_code == 200
    before = rows(dsn)
    alembic(dsn, "upgrade", "head")
    after = rows(dsn)  # le tabelle delle migrazioni successive nascono vuote
    assert {k: after[k] for k in before} == before and not any(after[k] for k in after.keys() - before.keys())
    assert api.get("/v1/features").json()["oral"] is True
    assert api.post("/v1/oral/sessions", headers=h, json=body).status_code == 201
    alembic(dsn, "downgrade", "0018_training")
    assert api.get("/v1/features").json()["oral"] is False
    assert rows(dsn) == before
    erase = owner_query(dsn, "SELECT pg_get_functiondef('app.erase_household_data'::regproc)")[0][0]
    assert "oral_" not in erase and "training_decision" in erase
    alembic(dsn, "upgrade", "head")
