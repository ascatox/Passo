"""Fase 7b (decisione D6) · documenti veri con consenso, conservazione limitata, «Elimina tutti i miei dati».

DOC01 interruttore spento di default: documento vero rifiutato prima di creare qualsiasi cosa.
DOC02 consenso solo con password inserita da poco e con la nota informativa in vigore; registrato una volta.
DOC03 foto vera: si conserva senza EXIF, posizione e commenti; scade dopo 30 giorni.
DOC04 PDF vero: pagine e testo cercabili come i materiali; il testo non finisce nei log.
DOC05 scadenza: lo sweeper cancella il documento con tutto ciò che ne deriva.
DOC06 consenso ritirato: documenti veri cancellati subito, il catalogo sintetico resta, nuovi caricamenti rifiutati.
DOC07 «Elimina tutti i miei dati»: solo con password recente, solo la propria famiglia.
DOC08 «Aggiungi» con il fornitore reale: foto e PDF solo con il consenso, e senza metadati.
DOC09 isolamento: il consenso di una famiglia non vale per l'altra.
"""

from __future__ import annotations

import base64
import hashlib
import struct
import time
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from passo_contracts.api import DOCUMENTS_NOTICE_VERSION

from .conftest import ACTOR_IDS, MAT, PROFILE_A, PROFILE_B, Stack, new_key, owner_query, supabase_token

CANARY = b"CANARIO-DOC-7B"
GRANT = {"noticeVersion": DOCUMENTS_NOTICE_VERSION, "acceptSend": True, "acceptStore": True}


def fresh(actor: str = "profilo-a", minutes_ago: float = 0) -> dict[str, str]:
    """Token subito dopo un accesso con password (claim amr di Supabase Auth)."""
    at = int(time.time() - minutes_ago * 60)
    token = supabase_token(ACTOR_IDS[actor], amr=[{"method": "password", "timestamp": at}])
    return {"Authorization": f"Bearer {token}"}


def _segment(marker: int, payload: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


def photo_with_metadata() -> bytes:
    """JPEG minimo ma ben formato, con EXIF (posizione GPS), XMP e un commento: tutto da togliere."""
    jfif = _segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    exif = _segment(0xE1, b"Exif\x00\x00GPSLatitude 45.07 " + CANARY)
    xmp = _segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta>" + CANARY + b"</x:xmpmeta>")
    com = _segment(0xFE, b"commento " + CANARY)
    dqt = _segment(0xDB, b"\x00" + bytes(range(1, 65)))
    sof = _segment(0xC0, b"\x08\x00\x10\x00\x10\x01\x01\x11\x00")
    sos = _segment(0xDA, b"\x01\x01\x00\x00\x3f\x00")
    return b"\xff\xd8" + jfif + exif + xmp + com + dqt + sof + sos + bytes(200) + b"\xff\xd9"


def real_pdf() -> bytes:
    """Un PDF che non è nel catalogo: il materiale sintetico con un commento in coda (sha256 diverso)."""
    return (MAT / "scheda-dinamica.pdf").read_bytes() + b"\n% copia vera\n"


def upload_real(stack: Stack, h: dict, data: bytes, mime: str, label: str = "Pagina del diario") -> tuple:
    ticket = stack.api.post("/v1/sources/uploads", headers={**h, "Idempotency-Key": new_key()},
                            json={"mime": mime, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                                  "label": label})
    if ticket.status_code not in (200, 201):
        return ticket, None
    t = ticket.json()
    if t["uploadUrl"] is None:  # lo stesso file è già una fonte
        return ticket, None
    assert stack.api.put(t["uploadUrl"], content=data).status_code == 204
    return ticket, stack.api.post(f"/v1/sources/{t['source']['id']}/complete", headers=h)


def run_sql(stack: Stack, sql: str, params: tuple = ()) -> None:
    with psycopg.connect(stack.owner_dsn, autocommit=True) as conn:
        conn.execute(sql, params)


def grant(stack: Stack, actor: str = "profilo-a") -> dict:
    r = stack.api.put("/v1/household/documents/consent", headers=fresh(actor), json=GRANT)
    assert r.status_code == 200, r.text
    return r.json()


def test_doc01_off_by_default_real_upload_refused_before_anything(stack: Stack) -> None:
    h = stack.login()
    view = stack.api.get("/v1/household/documents", headers=h).json()
    assert view["status"] == "OFF" and view["realSources"] == 0 and view["retentionDays"] == 30
    assert view["noticeVersion"] == DOCUMENTS_NOTICE_VERSION
    ticket, _ = upload_real(stack, h, photo_with_metadata(), "image/jpeg")
    assert ticket.status_code == 403 and ticket.json()["code"] == "CONSENT_REQUIRED"
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.source WHERE catalog_id IS NULL")[0][0] == 0
    # Il catalogo sintetico resta caricabile come prima (prove e CI).
    assert stack.upload(h)["_status"] == 200


def test_doc02_consent_needs_recent_password_and_current_notice(stack: Stack) -> None:
    url = "/v1/household/documents/consent"
    r = stack.api.put(url, headers=stack.login(), json=GRANT)  # token senza password recente (refresh)
    assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
    r = stack.api.put(url, headers=fresh(minutes_ago=15), json=GRANT)
    assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
    r = stack.api.put(url, headers=fresh(), json=GRANT | {"noticeVersion": "2026-01-01.1"})
    assert r.status_code == 409 and r.json()["code"] == "NOTICE_OUTDATED"
    r = stack.api.put(url, headers=fresh(), json=GRANT | {"acceptStore": False})
    assert r.status_code == 422
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.document_consent")[0][0] == 0
    view = grant(stack)
    assert view["status"] == "ON" and view["grantedAt"]
    grant(stack)  # ripetere non aggiunge righe
    rows = owner_query(stack.owner_dsn, "SELECT action, notice_version, retention_days, user_id::text "
                                        "FROM app.document_consent")
    assert rows == [("GRANTED", DOCUMENTS_NOTICE_VERSION, 30, ACTOR_IDS["profilo-a"])]


def test_doc03_real_photo_stored_without_metadata_and_expires(stack: Stack, all_logs) -> None:
    grant(stack)
    h = stack.login()
    data = photo_with_metadata()
    ticket, done = upload_real(stack, h, data, "image/jpeg")
    assert ticket.status_code == 201 and done.status_code == 200, done.text
    src = done.json()
    assert src["real"] is True and src["label"] == "Pagina del diario" and src["pageCount"] == 1
    expires = datetime.fromisoformat(src["expiresAt"])
    assert abs(expires - (datetime.now(UTC) + timedelta(days=30))) < timedelta(minutes=5)
    link = stack.api.get(f"/v1/sources/{src['id']}/pages/1/url", headers=h).json()
    stored = stack.api.get(link["url"]).content
    assert stored.startswith(b"\xff\xd8") and stored.endswith(b"\xff\xd9")
    assert CANARY not in stored and b"Exif" not in stored and b"JFIF" in stored and len(stored) < len(data)
    files = [f for f in stack.settings.blob_dir.rglob("*") if f.is_file() and src["id"] in str(f)]
    assert files and all(CANARY not in f.read_bytes() for f in files)
    # Lo stesso file di nuovo: stessa fonte, nessun doppione.
    again, _ = upload_real(stack, h, data, "image/jpeg")
    assert again.status_code == 200 and again.json()["source"]["id"] == src["id"]
    assert stack.api.get("/v1/household/documents", headers=h).json()["realSources"] == 1
    assert CANARY.decode() not in " ".join(r.getMessage() for r in all_logs.records)


def test_doc04_real_pdf_pages_searchable_text_not_logged(stack: Stack, all_logs) -> None:
    grant(stack)
    h = stack.login()
    _, done = upload_real(stack, h, real_pdf(), "application/pdf", label="Scheda della prof")
    src = done.json()
    assert done.status_code == 200 and src["real"] and src["pageCount"] >= 1 and src["subject"] is None
    session = stack.session(h, sources=[src["id"]])
    hits = stack.api.get(f"/v1/sessions/{session['id']}/search", headers=h, params={"q": "forza massa"}).json()
    assert hits["hits"] and hits["hits"][0]["sourceLabel"] == "Scheda della prof"
    logged = " ".join(r.getMessage() for r in all_logs.records)
    assert hits["hits"][0]["text"][:30] not in logged


def test_doc05_retention_sweeper_deletes_expired_document(stack: Stack) -> None:
    grant(stack)
    h = stack.login()
    _, done = upload_real(stack, h, real_pdf(), "application/pdf")
    sid = done.json()["id"]
    session = stack.session(h, sources=[sid])
    swept = stack.internal.post("/internal/v1/sweep", headers={"X-Passo-Service-Token": stack.settings.service_token})
    assert swept.json()["retentionExpired"] == 0  # non ancora scaduto
    run_sql(stack, "UPDATE ingest.source SET expires_at = now() - interval '1 minute' WHERE id = %s",
                (sid,))
    swept = stack.internal.post("/internal/v1/sweep", headers={"X-Passo-Service-Token": stack.settings.service_token})
    assert swept.json()["retentionExpired"] == 1
    assert stack.api.get(f"/v1/sources/{sid}", headers=h).status_code == 404
    assert owner_query(stack.owner_dsn, "SELECT status, label, blob_state FROM ingest.source WHERE id = %s",
                       (sid,)) == [("DELETED", None, "GONE")]
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM search.chunk WHERE source_id = %s", (sid,))[0][0] == 0
    assert stack.api.get(f"/v1/sessions/{session['id']}", headers=h).json()["sourceIds"] == []


def test_doc06_revoke_deletes_real_documents_keeps_catalog(stack: Stack) -> None:
    grant(stack)
    h = stack.login()
    catalog_src = stack.upload(h)
    _, done = upload_real(stack, h, photo_with_metadata(), "image/jpeg")
    real_id = done.json()["id"]
    r = stack.api.delete("/v1/household/documents/consent", headers=h)
    assert r.status_code == 200 and r.json() == {"sourcesDeleted": 1}
    view = stack.api.get("/v1/household/documents", headers=h).json()
    assert view["status"] == "OFF" and view["realSources"] == 0
    ids = [s["id"] for s in stack.api.get("/v1/sources", headers=h).json()]
    assert ids == [catalog_src["id"]] and real_id not in ids
    assert not [f for f in stack.settings.blob_dir.rglob("*") if f.is_file() and real_id in str(f)]
    ticket, _ = upload_real(stack, h, real_pdf(), "application/pdf")
    assert ticket.status_code == 403 and ticket.json()["code"] == "CONSENT_REQUIRED"
    actions = [r[0] for r in owner_query(stack.owner_dsn, "SELECT action FROM app.document_consent ORDER BY id")]
    assert actions == ["GRANTED", "REVOKED"]


def test_doc06b_consent_revoked_between_reserve_and_complete(stack: Stack) -> None:
    grant(stack)
    h = stack.login()
    data = real_pdf()
    t = stack.api.post("/v1/sources/uploads", headers={**h, "Idempotency-Key": new_key()},
                       json={"mime": "application/pdf", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    assert stack.api.put(t.json()["uploadUrl"], content=data).status_code == 204
    run_sql(stack, "INSERT INTO app.document_consent (household_id, action, notice_version, "
                "retention_days, user_id) SELECT household_id, 'REVOKED', notice_version, retention_days, user_id "
                "FROM app.document_consent")
    done = stack.api.post(f"/v1/sources/{t.json()['source']['id']}/complete", headers=h)
    assert done.status_code == 403 and done.json()["code"] == "CONSENT_REQUIRED"


def test_doc07_erase_all_household_data(stack: Stack) -> None:
    from .test_activities import create

    grant(stack)
    h, other = stack.login(), stack.login("profilo-b")
    stack.upload(h)
    upload_real(stack, h, real_pdf(), "application/pdf")
    assert create(stack, h).status_code == 201
    stack.session(h)
    goal = {"skillId": "fis-ricavare-massa"}  # CR-003 I7
    assert stack.api.put(f"/v1/profiles/{PROFILE_A}/learning/goal", headers=h, json=goal).status_code == 200
    assert stack.api.put(f"/v1/profiles/{PROFILE_B}/learning/goal", headers=other, json=goal).status_code == 200
    other_src = stack.upload(other)
    assert create(stack, other).status_code == 201
    r = stack.api.post("/v1/household/erase", headers=h, json={"confirm": "ELIMINA"})
    assert r.status_code == 403 and r.json()["code"] == "REAUTH_REQUIRED"
    assert stack.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "si"}).status_code == 422
    r = stack.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "ELIMINA"})
    assert r.status_code == 200, r.text
    assert r.json()["sourcesDeleted"] == 2 and r.json()["rowsDeleted"] > 5
    assert stack.api.get("/v1/sources", headers=h).json() == []
    assert stack.api.get("/v1/agenda", headers=h).json()["items"] == []
    assert stack.api.get("/v1/household/documents", headers=h).json()["status"] == "OFF"
    me = stack.api.get("/v1/me", headers=h).json()
    assert len(me["profiles"]) >= 1  # account e profili restano
    assert stack.api.get(f"/v1/profiles/{me['profiles'][0]['id']}/sessions", headers=h).json() == []
    assert stack.api.get(f"/v1/profiles/{PROFILE_A}/learning", headers=h).json()["goal"] is None
    # L'altra famiglia non perde nulla.
    assert stack.api.get(f"/v1/profiles/{PROFILE_B}/learning", headers=other).json()["goal"]["skillId"] == goal["skillId"]
    assert [s["id"] for s in stack.api.get("/v1/sources", headers=other).json()] == [other_src["id"]]
    assert len(stack.api.get("/v1/agenda", headers=other).json()["items"]) == 1
    hh = owner_query(stack.owner_dsn, "SELECT household_id::text FROM ingest.source WHERE id = %s",
                     (other_src["id"],))[0][0]
    left = {f.relative_to(stack.settings.blob_dir).parts[0] for f in stack.settings.blob_dir.rglob("*") if f.is_file()}
    assert left == {hh}


@pytest.fixture
def live_capture(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> list:
    """«Aggiungi» con il fornitore reale (simulato qui): registra cosa gli arriva."""
    from passo_contracts.capture import CAPTURE_SCHEMA_VERSION, CaptureEnvelope, CaptureMeta, CaptureOutput
    from passo_contracts.extraction import ExtractMode, Usage
    from passo_core import capture as capture_mod

    seen: list = []

    async def capture(req):
        seen.append(req)
        return CaptureEnvelope(output=CaptureOutput.model_validate({"ops": [], "readings": [
            {"attachment": a.id, "readable": True, "text": ""} for a in req.attachments]}),
            meta=CaptureMeta(schema_version=CAPTURE_SCHEMA_VERSION, mode=ExtractMode.LIVE,
                             usage=Usage(cost_known=True, cost_eur=0.0)))

    monkeypatch.setattr(stack.adapter, "capture", capture)
    monkeypatch.setattr(capture_mod, "capture_mode", lambda settings, ai: "LIVE")
    return seen


def test_doc08_live_capture_attachments_need_consent_and_lose_metadata(stack: Stack, live_capture: list) -> None:
    h = stack.login()
    photo = {"mime": "image/jpeg", "dataB64": base64.b64encode(photo_with_metadata()).decode()}
    r = stack.api.post("/v1/captures", headers=h, json={"attachments": [photo]})
    assert r.status_code == 403 and r.json()["code"] == "CONSENT_REQUIRED" and live_capture == []
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.capture")[0][0] == 0
    # Il testo scritto non è un documento: resta com'era (autorizzato a parte con PASSO_AI_CAPTURE_LIVE).
    assert stack.api.post("/v1/captures", headers=h, json={"text": "mate per domani"}).status_code == 201
    assert stack.api.get("/v1/household/documents", headers=h).json()["aiLive"] is True
    grant(stack)
    r = stack.api.post("/v1/captures", headers=h, json={"attachments": [photo]})
    assert r.status_code == 201, r.text
    sent = base64.b64decode(live_capture[-1].attachments[0].content_b64)
    assert CANARY not in sent and b"Exif" not in sent and sent.startswith(b"\xff\xd8")


def test_doc09_consent_is_per_household(stack: Stack) -> None:
    grant(stack, "profilo-a")
    other = stack.login("profilo-b")
    assert stack.api.get("/v1/household/documents", headers=other).json()["status"] == "OFF"
    ticket, _ = upload_real(stack, other, real_pdf(), "application/pdf")
    assert ticket.status_code == 403 and ticket.json()["code"] == "CONSENT_REQUIRED"
    # Ritirare il consenso nell'altra famiglia non tocca la prima.
    assert stack.api.delete("/v1/household/documents/consent", headers=other).json() == {"sourcesDeleted": 0}
    assert stack.api.get("/v1/household/documents", headers=stack.login()).json()["status"] == "ON"
