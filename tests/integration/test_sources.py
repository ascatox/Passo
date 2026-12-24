"""B15 · caricamento verificato, pagine, ricerca testuale e URL firmati (architettura 0.2 §3.5, RF09, RF14).

TC1–TC4 dell'architettura e i controlli reali del contenuto con file fittizi generati qui: mai documenti
reali. Il catalogo chiuso contiene solo i materiali sintetici di synthetic/materials.
"""

from __future__ import annotations

import hashlib
import io
import struct
import zlib

import pytest

from passo_core import signing

from .conftest import MAT, SOURCE_CANARY, URL_SECRET, Stack, new_key, owner_query

PDF = MAT / "scheda-dinamica.pdf"


def reserve(stack: Stack, h: dict, *, mime: str, size: int, sha256: str):
    return stack.api.post("/v1/sources/uploads", headers={**h, "Idempotency-Key": new_key()},
                          json={"mime": mime, "size": size, "sha256": sha256})


def fake_png(w: int = 4, h: int = 4, *, break_crc: bool = False, truncate: bool = False) -> bytes:
    """PNG fittizio generato al volo: una foto qualsiasi, fuori dal catalogo."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) ^ (1 if break_crc and kind == b"IDAT" else 0)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + b"\x7f" * w for _ in range(h))
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return data[:-20] if truncate else data


def test_tc1_photo_outside_catalog_rejected_before_any_object(stack: Stack) -> None:
    """TC1 e TC4: una foto qualsiasi è rifiutata già alla prenotazione; nessuna fonte, nessun file, nessuna AI.
    Fase 7b: senza il consenso dell'adulto il rifiuto è CONSENT_REQUIRED (con il consenso: test_documents.py)."""
    h = stack.login()
    photo = fake_png()
    r = reserve(stack, h, mime="image/png", size=len(photo), sha256=hashlib.sha256(photo).hexdigest())
    assert r.status_code == 403 and r.json()["code"] == "CONSENT_REQUIRED"
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.source")[0][0] == 0
    assert not any(stack.settings.blob_dir.rglob("original"))
    stats = stack.ai.get("/internal/v1/stats", headers={"X-Passo-Service-Token": stack.worker.s.service_token}).json()
    assert stats["extract_calls"] == 0 and stats["hint_calls"] == 0


@pytest.mark.parametrize(("mime", "size", "code", "status"), [
    ("image/gif", 100, "UNSUPPORTED_TYPE", 415),
    ("application/pdf", 10 * 1024 * 1024 + 1, "TOO_LARGE", 413),
    ("image/png", None, "UNSUPPORTED_TYPE", 415),  # sha256 della scheda PDF dichiarato come PNG
    ("application/pdf", 123, "SIZE_MISMATCH", 422),
])
def test_reservation_checks(stack: Stack, mime: str, size: int | None, code: str, status: int) -> None:
    data = PDF.read_bytes()
    r = reserve(stack, stack.login(), mime=mime, size=size or len(data), sha256=hashlib.sha256(data).hexdigest())
    assert (r.status_code, r.json()["code"]) == (status, code)
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.source")[0][0] == 0


def test_tc2_declared_hash_of_catalog_but_other_bytes_rejected_and_deleted(stack: Stack) -> None:
    """TC2: sha256 dichiarato di un materiale del catalogo, byte diversi della stessa lunghezza: rifiuto e
    oggetto cancellato. Il valore dichiarato non è fidato."""
    h = stack.login()
    real = PDF.read_bytes()
    forged = real[:-40] + b"%" * 40  # stesso inizio e stessa dimensione, contenuto diverso
    src = stack.upload(h, data=forged)
    assert src["_status"] == 422 and src["code"] == "HASH_MISMATCH"
    rows = owner_query(stack.owner_dsn, "SELECT status, reject_code, blob_state FROM ingest.source")
    assert rows == [("REJECTED", "HASH_MISMATCH", "GONE")]
    assert not any(stack.settings.blob_dir.rglob("original"))
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.source_page")[0][0] == 0
    # Lo stesso materiale, caricato bene, si può ricaricare: una fonte rifiutata non lo blocca.
    ok = stack.upload(h)
    assert ok["_status"] == 200 and ok["status"] == "READY"


def test_size_mismatch_after_upload_rejected(stack: Stack) -> None:
    h = stack.login()
    src = stack.upload(h, data=PDF.read_bytes() + b"\n")
    assert src["_status"] == 422 and src["code"] == "SIZE_MISMATCH"


def test_tc3_catalog_material_accepted_with_pages_text_and_printed_numbers(stack: Stack) -> None:
    """TC3 e RF09: PDF del catalogo accettato; pagine con posizione nel file distinta dal numero stampato."""
    h = stack.login()
    src = stack.upload(h)
    assert src["_status"] == 200 and src["status"] == "READY" and src["origin"] == "UPLOAD"
    assert src["pages"] == [
        {"pageNumber": 1, "printedNumber": 125, "textOrigin": "DOCUMENT_TEXT"},
        {"pageNumber": 2, "printedNumber": 126, "textOrigin": "DOCUMENT_TEXT"},
    ]
    chunks = owner_query(stack.owner_dsn, "SELECT page_index, text FROM search.chunk ORDER BY page_index, ord")
    assert any("newton (N)" in t for p, t in chunks if p == 0)
    assert not any(t.strip().isdigit() for _, t in chunks)  # il numero di pagina stampato non è un estratto
    # Stesso file di nuovo: stessa fonte, nessun nuovo caricamento (§3.9).
    again = stack.upload(h)
    assert again["id"] == src["id"]
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.source")[0][0] == 1
    # Ripetere la verifica non rifà nulla.
    r = stack.api.post(f"/v1/sources/{src['id']}/complete", headers=h)
    assert r.status_code == 200 and owner_query(stack.owner_dsn, "SELECT count(*) FROM search.chunk")[0][0] == len(chunks)


def test_png_page_has_no_text(stack: Stack) -> None:
    src = stack.upload(stack.login(), "pagina-127.png")
    assert src["status"] == "READY" and src["pages"] == [{"pageNumber": 1, "printedNumber": 127, "textOrigin": "NONE"}]
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM search.chunk")[0][0] == 0


def test_upload_body_over_10mb_is_413_and_nothing_written(stack: Stack) -> None:
    h = stack.login()
    data = PDF.read_bytes()
    t = reserve(stack, h, mime="application/pdf", size=len(data), sha256=hashlib.sha256(data).hexdigest()).json()
    r = stack.api.put(t["uploadUrl"], content=b"0" * (10 * 1024 * 1024 + 1))
    assert r.status_code == 413 and r.json()["code"] == "TOO_LARGE"
    assert not any(stack.settings.blob_dir.rglob("original"))
    done = stack.api.post(f"/v1/sources/{t['source']['id']}/complete", headers=h)
    assert done.status_code == 409 and done.json()["code"] == "UPLOAD_MISSING"


def test_upload_token_is_signed_scoped_and_expiring(stack: Stack) -> None:
    """TI05: l'URL di caricamento vale per una sola fonte; firma alterata, tipo diverso o scaduto: 404."""
    h = stack.login()
    data = PDF.read_bytes()
    t = reserve(stack, h, mime="application/pdf", size=len(data), sha256=hashlib.sha256(data).hexdigest()).json()
    token = t["uploadUrl"].rsplit("/", 1)[1]
    body, mac = token.split(".")
    assert stack.api.put(f"/v1/uploads/{body}.{mac[:-2]}xx", content=data).status_code == 404
    claims = signing.verify(URL_SECRET, token, "up")
    page_token, _ = signing.sign(URL_SECRET, "pg", claims["h"], claims["s"], 60)
    assert stack.api.put(f"/v1/uploads/{page_token}", content=data).status_code == 404  # tipo sbagliato
    expired, _ = signing.sign(URL_SECRET, "up", claims["h"], claims["s"], -1)
    assert stack.api.put(f"/v1/uploads/{expired}", content=data).status_code == 404
    assert not any(stack.settings.blob_dir.rglob("original"))


def test_signed_page_url_works_then_404_after_deletion_before_expiry(stack: Stack) -> None:
    """RF09 e T08 (c): l'URL firmato apre il file; dopo l'eliminazione risponde 404 anche se non è scaduto."""
    h = stack.login()
    src = stack.upload(h)
    link = stack.api.get(f"/v1/sources/{src['id']}/pages/2/url", headers=h).json()
    assert link["printedNumber"] == 126 and link["pageNumber"] == 2 and SOURCE_CANARY in link["text"]
    assert link["url"].endswith("#page=2")
    url = link["url"].split("#")[0]
    r = stack.api.get(url)
    assert r.status_code == 200 and r.content.startswith(b"%PDF-") and r.headers["cache-control"] == "private, no-store"
    assert stack.api.get(f"/v1/sources/{src['id']}/pages/3/url", headers=h).status_code == 404
    assert stack.api.delete(f"/v1/sources/{src['id']}", headers=h).status_code == 204
    assert stack.api.get(url).status_code == 404


def test_ti_uploaded_source_of_other_household_is_404(stack: Stack) -> None:
    rossi = stack.login("profilo-a")
    src = stack.upload(rossi)
    bianchi = stack.login("profilo-b")
    for method, path in (("GET", f"/v1/sources/{src['id']}"), ("GET", f"/v1/sources/{src['id']}/pages/1/url"),
                         ("POST", f"/v1/sources/{src['id']}/complete"), ("DELETE", f"/v1/sources/{src['id']}"),
                         ("DELETE", f"/v1/sources/{src['id']}?dryRun=true")):
        r = stack.api.request(method, path, headers=bianchi)
        assert r.status_code == 404, (method, path, r.status_code)
    assert stack.api.get("/v1/sources", headers=bianchi).json() == []
    # Bianchi non può collegare alla sua sessione la fonte di Rossi.
    s = stack.session(bianchi)
    r = stack.api.put(f"/v1/sessions/{s['id']}/sources", headers=bianchi, json={"sourceIds": [src["id"]]})
    assert r.status_code == 422 and r.json()["code"] == "SOURCE_NOT_READY"
    # Lo stesso file caricato da Bianchi è un'altra fonte, della sua famiglia.
    other = stack.upload(bianchi)
    assert other["id"] != src["id"]


def test_search_only_in_session_sources(stack: Stack) -> None:
    """RF14 e TI04: la ricerca guarda solo i materiali scelti per la sessione."""
    h = stack.login()
    dyn = stack.upload(h)
    sto = stack.upload(h, "appunti-storia.pdf")
    s = stack.session(h, sources=[sto["id"]])
    r = stack.api.get(f"/v1/sessions/{s['id']}/search", params={"q": "newton"}, headers=h).json()
    assert r["searchedSources"] == 1 and r["hits"] == []
    stack.api.put(f"/v1/sessions/{s['id']}/sources", headers=h, json={"sourceIds": [dyn["id"], sto["id"]]})
    r = stack.api.get(f"/v1/sessions/{s['id']}/search", params={"q": "newton"}, headers=h).json()
    assert r["hits"] and r["hits"][0]["printedNumber"] == 125 and r["hits"][0]["sourceId"] == dyn["id"]
    r = stack.api.get(f"/v1/sessions/{s['id']}/search", params={"q": "Bastiglia"}, headers=h).json()
    assert [x["sourceId"] for x in r["hits"]] == [sto["id"]]


# Recall della ricerca testuale (architettura §4.4: FTS prima di pgvector). Domande annotate a mano sui materiali
# sintetici: pagina attesa tra i primi tre risultati. Soglia della Roadmap per valutare i vettori: 80%.
RECALL = [
    ("unità di misura della forza", 125), ("che cos'è un newton", 125), ("massa e inerzia", 125),
    ("come si misura l'accelerazione", 125), ("seconda legge della dinamica", 126),
    ("formula inversa per la massa", 126), ("come trovare l'accelerazione da forza e massa", 126),
    ("controllare l'unità del risultato", 126), ("prodotto della massa per l'accelerazione", 126),
    ("velocità cambia ogni secondo", 125),
]


def test_fts_recall_at_3_on_annotated_questions(stack: Stack) -> None:
    h = stack.login()
    dyn = stack.upload(h)
    sto = stack.upload(h, "appunti-storia.pdf")
    s = stack.session(h, sources=[dyn["id"], sto["id"]])
    found = 0
    for q, page in RECALL:
        hits = stack.api.get(f"/v1/sessions/{s['id']}/search", params={"q": q}, headers=h).json()["hits"][:3]
        found += any(x["printedNumber"] == page for x in hits)
    assert found / len(RECALL) >= 0.8, f"recall@3 = {found}/{len(RECALL)}"


def test_sweeper_expires_pending_and_removes_orphans(stack: Stack) -> None:
    h = stack.login()
    data = PDF.read_bytes()
    t = reserve(stack, h, mime="application/pdf", size=len(data), sha256=hashlib.sha256(data).hexdigest()).json()
    stack.api.put(t["uploadUrl"], content=data)
    # Oggetto orfano (nessuna fonte): lo sweeper lo elimina.
    orphan = stack.settings.blob_dir / "00000000-0000-4000-8000-00000000dead" / "00000000-0000-4000-8000-00000000beef"
    orphan.mkdir(parents=True)
    (orphan / "original").write_bytes(b"x")
    owner_query(stack.owner_dsn, "UPDATE ingest.source SET created_at = now() - interval '3 hours' RETURNING 1")
    out = stack.worker.sweep()
    assert out["pendingExpired"] == 1 and out["orphansRemoved"] == 1
    assert owner_query(stack.owner_dsn, "SELECT status, reject_code, blob_state FROM ingest.source") == [
        ("REJECTED", "UPLOAD_EXPIRED", "GONE")]
    assert not any(stack.settings.blob_dir.rglob("original"))
    assert stack.api.get("/v1/sources", headers=h).json() == []  # le prenotazioni scadute non si mostrano


def test_materials_listed_and_downloadable(stack: Stack) -> None:
    items = stack.api.get("/v1/materials").json()
    assert {i["materialId"] for i in items} == {"mat_dyn5", "mat_p127", "mat_sto1", "mat_aug4"}
    r = stack.api.get(next(i["fileUrl"] for i in items if i["materialId"] == "mat_dyn5"))
    assert r.status_code == 200 and r.content == PDF.read_bytes()
    assert stack.api.get("/v1/materials/case_7f3a/file").status_code == 404  # i casi di import non sono materiali
    # e i materiali non sono casi di import
    assert all(c["caseId"].startswith("case_") for c in stack.api.get("/v1/catalog").json())
    imp = stack.start_import(stack.login(), "mat_dyn5")
    assert imp.status_code == 422 and imp.json()["code"] == "UNKNOWN_CASE"


def test_import_source_still_works_and_catalog_page_route_is_catalog_only(stack: Stack) -> None:
    h = stack.login()
    src = stack.upload(h, "pagina-127.png")
    assert stack.api.get(f"/v1/sources/{src['id']}/pages/1", headers=h).status_code == 404
    link = stack.api.get(f"/v1/sources/{src['id']}/pages/1/url", headers=h).json()
    assert stack.api.get(link["url"]).content.startswith(b"\x89PNG")
    assert io.BytesIO(stack.api.get(link["url"]).content).getbuffer().nbytes == src_size("pagina-127.png")


def src_size(name: str) -> int:
    return (MAT / name).stat().st_size
