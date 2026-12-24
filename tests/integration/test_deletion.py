"""B19 · cancellazione completa di una fonte (RF11, T08 b e c, architettura §3.10).

Si cercano i residui ovunque: ogni riga di ogni tabella degli schemi applicativi è letta come testo e
confrontata con l'id della fonte e con la stringa canarino della pagina 2 della scheda sintetica. Restano solo
il tombstone (id, famiglia, sha256, date) e la contabilità dei job di import, senza contenuti.
"""

from __future__ import annotations

import uuid

from .conftest import CASE_A, SOURCE_CANARY, Stack, new_key, owner_query

SCHEMAS = ("app", "ingest", "search", "lab")


def residues(stack: Stack, needle: str) -> dict[str, int]:
    tables = owner_query(stack.owner_dsn, "SELECT table_schema || '.' || table_name FROM information_schema.tables "
                                          "WHERE table_schema = ANY(%s) AND table_type = 'BASE TABLE'", (list(SCHEMAS),))
    out = {}
    for (t,) in tables:
        n = owner_query(stack.owner_dsn, f"SELECT count(*) FROM {t} x WHERE x::text LIKE %s",  # noqa: S608
                        (f"%{needle}%",))[0][0]
        if n:
            out[t] = n
    return out


def derived_note_event(session: dict, source_id: str, body: str) -> dict:
    return {"eventId": str(uuid.uuid4()), "seq": 50, "type": "NOTE_SAVED", "at": session["startedAt"],
            "noteId": str(uuid.uuid4()), "noteKind": "PRIVATE", "body": body, "sourceIds": [source_id]}


def setup(stack: Stack, h: dict) -> tuple[dict, dict, dict]:
    """Fonte caricata, scelta per una sessione; indizio con fonte; nota salvata dall'indizio (con il canarino) e
    un riepilogo che la contiene; più una nota privata normale e un riepilogo che non c'entrano."""
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    hint = stack.hint(h, s["id"], "controllo").json()
    assert hint["ai"]["status"] == "OK"
    derived = derived_note_event(s, src["id"], f"Dall'indizio: {hint['ai']['citations'][0]['quote']} {SOURCE_CANARY}")
    plain = {"eventId": str(uuid.uuid4()), "seq": 51, "type": "NOTE_SAVED", "at": s["startedAt"],
             "noteId": str(uuid.uuid4()), "noteKind": "PRIVATE", "body": "Mia nota, senza fonte"}
    out = stack.api.post(f"/v1/sessions/{s['id']}/events", headers=h, json={"events": [derived, plain]}).json()
    assert out["accepted"] == 2 and len(out["session"]["notes"]) == 2
    note_item = f"note:{derived['noteId']}"
    with_note = stack.api.post(f"/v1/sessions/{s['id']}/summaries", headers={**h, "Idempotency-Key": new_key()},
                               json={"audience": "TUTOR", "include": ["done", note_item]}).json()
    without = stack.api.post(f"/v1/sessions/{s['id']}/summaries", headers={**h, "Idempotency-Key": new_key()},
                             json={"audience": "FAMILY", "include": ["done"]}).json()
    return src, s, {"hint": hint, "derived": derived, "plain": plain, "with_note": with_note, "without": without}


def test_dry_run_shows_impact_and_changes_nothing(stack: Stack) -> None:
    h = stack.login()
    src, s, _ = setup(stack, h)
    before = residues(stack, src["id"])
    r = stack.api.delete(f"/v1/sources/{src['id']}", params={"dryRun": "true"}, headers=h)
    assert r.status_code == 200
    impact = r.json()
    assert impact == {"sourceId": src["id"], "label": "Scheda sintetica · Dinamica (pp. 125–126)", "pages": 2,
                      "excerpts": impact["excerpts"], "draftsRemoved": 0, "commitmentsKept": 0,
                      "importsCancelled": 0, "hintsRemoved": 1, "notesRemoved": 1, "summariesRemoved": 1,
                      "sessionsUnlinked": 1, "formularyEntriesRemoved": 0, "oralQuotesRemoved": 0}
    assert impact["excerpts"] >= 6
    assert residues(stack, src["id"]) == before
    assert stack.api.get(f"/v1/sources/{src['id']}", headers=h).json()["status"] == "READY"


def test_t08c_no_residue_after_deletion(stack: Stack) -> None:
    """T08 (c): nessuna riga con quell'id né con il canarino, tranne il tombstone; oggetto assente; ricerca vuota;
    URL firmato precedente 404; derivati (indizio, nota, riepilogo) eliminati, il resto intatto."""
    h = stack.login()
    src, s, d = setup(stack, h)
    link = stack.api.get(f"/v1/sources/{src['id']}/pages/2/url", headers=h).json()
    assert residues(stack, SOURCE_CANARY)  # prima: pagine, estratti, nota derivata, evento, riepilogo
    revision = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()["revision"]

    assert stack.api.delete(f"/v1/sources/{src['id']}", headers=h).status_code == 204

    assert residues(stack, src["id"]) == {"ingest.source": 1}  # solo il tombstone
    assert residues(stack, SOURCE_CANARY) == {}
    tomb = owner_query(stack.owner_dsn, "SELECT status, label, deleted_at IS NOT NULL, blob_state FROM ingest.source")
    assert tomb == [("DELETED", None, True, "GONE")]
    assert not any(stack.settings.blob_dir.rglob("original"))
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM search.chunk WHERE tsv @@ plainto_tsquery('italian', %s)",
                       (SOURCE_CANARY,))[0][0] == 0
    assert stack.api.get(link["url"].split("#")[0]).status_code == 404
    assert stack.api.get(f"/v1/sources/{src['id']}", headers=h).status_code == 404
    assert stack.api.get(f"/v1/sessions/{s['id']}/help/{d['hint']['requestId']}", headers=h).status_code == 404
    assert stack.api.get(f"/v1/summaries/{d['with_note']['id']}", headers=h).status_code == 404
    assert stack.api.get(f"/v1/summaries/{d['without']['id']}", headers=h).status_code == 200
    view = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    assert [n["body"] for n in view["notes"]] == ["Mia nota, senza fonte"]
    assert view["sourceIds"] == [] and view["aiHelps"] == [] and view["revision"] == revision + 1
    assert stack.api.get("/v1/sources", headers=h).json() == []
    # Lo stesso file si può caricare di nuovo: nuova fonte, nessun dato della vecchia.
    again = stack.upload(h)
    assert again["status"] == "READY" and again["id"] != src["id"]


def test_late_offline_note_from_deleted_source_does_not_come_back(stack: Stack) -> None:
    """Una nota derivata rimasta nella coda offline arriva dopo l'eliminazione: scartata, nessun residuo."""
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    queued = derived_note_event(s, src["id"], f"Appunto dall'indizio {SOURCE_CANARY}")
    stack.api.delete(f"/v1/sources/{src['id']}", headers=h)
    out = stack.api.post(f"/v1/sessions/{s['id']}/events", headers=h, json={"events": [queued]}).json()
    assert out["rejected"] == 1 and out["accepted"] == 0 and out["session"]["notes"] == []
    assert residues(stack, SOURCE_CANARY) == {} and residues(stack, src["id"]) == {"ingest.source": 1}


def test_hint_answer_arriving_after_deletion_is_not_saved(stack: Stack) -> None:
    """Cancellazione concorrente durante l'indizio: il modello ha risposto, la fonte viene eliminata prima del
    salvataggio. La risposta tardiva non ripristina nulla."""
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h, sources=[src["id"]])
    stack.hint_hooks.after_ai_response = lambda rid: stack.api.delete(f"/v1/sources/{src['id']}", headers=h)
    try:
        r = stack.hint(h, s["id"], "controllo").json()
    finally:
        stack.hint_hooks.after_ai_response = lambda rid: None
    assert r["ai"] == {"status": "SOURCE_DELETED", "text": None, "citations": [], "missing": []}
    assert residues(stack, src["id"]) == {"ingest.source": 1}
    assert residues(stack, "verifica che l'unità sia corretta") == {}


def test_t08b_worker_result_after_deletion_creates_nothing(stack: Stack) -> None:
    """T08 (b): estrazione avviata, worker fermo dopo la risposta del modello, fonte eliminata, worker sbloccato:
    nessuna bozza, job CANCELLED, tentativo in contabilità senza contenuti, messaggio archiviato."""
    h = stack.login()
    imp = stack.start_import(h, CASE_A).json()
    source_id = owner_query(stack.owner_dsn, "SELECT source_id FROM ingest.import_job WHERE id = %s", (imp["id"],))[0][0]
    seen = []

    def delete_now(job_id: str) -> None:
        seen.append(job_id)
        assert stack.api.delete(f"/v1/sources/{source_id}", headers=h).status_code == 204

    stack.worker.hooks.after_ai_response = delete_now
    assert stack.worker.run_once() == 1 and seen == [imp["id"]]
    job = owner_query(stack.owner_dsn, "SELECT status, error_code FROM ingest.import_job WHERE id = %s", (imp["id"],))
    assert job == [("CANCELLED", "SOURCE_DELETED")]
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.draft")[0][0] == 0
    attempts = owner_query(stack.owner_dsn, "SELECT outcome FROM ingest.job_attempt WHERE job_id = %s", (imp["id"],))
    assert attempts == [("CANCELLED",)]
    assert stack.queue_counts() == (0, 1)
    assert stack.api.get(f"/v1/imports/{imp['id']}", headers=h).json()["drafts"] == []
    # Solo tombstone e contabilità del job: nessun contenuto (la trascrizione del caso A non è da nessuna parte).
    assert set(residues(stack, str(source_id))) == {"ingest.source", "ingest.import_job"}
    assert residues(stack, "principi della dinamica") == {}


def test_confirmed_commitment_survives_with_source_deleted_note(stack: Stack) -> None:
    h = stack.login()
    view = stack.drain(h, stack.start_import(h, CASE_A).json()["id"])
    exam, hw = view["drafts"]
    c = stack.api.post(f"/v1/drafts/{exam['id']}/confirm",
                       headers={**h, "Idempotency-Key": new_key(), "If-Match": str(exam["version"])}).json()
    impact = stack.api.delete(f"/v1/sources/{exam['sourceId']}", params={"dryRun": "true"}, headers=h).json()
    assert impact["commitmentsKept"] == 1 and impact["draftsRemoved"] == 1
    assert stack.api.delete(f"/v1/sources/{exam['sourceId']}", headers=h).status_code == 204
    kept = stack.api.get("/v1/commitments", headers=h).json()
    assert [(k["id"], k["sourceId"], k["sourceDeleted"]) for k in kept] == [(c["commitment"]["id"], None, True)]
    assert stack.api.get(f"/v1/drafts/{hw['id']}", headers=h).status_code == 404
    draft = stack.api.get(f"/v1/drafts/{exam['id']}", headers=h).json()
    assert draft["sources"] == {} and draft["sourceId"] is None and draft["status"] == "CONFIRMED"
    assert set(residues(stack, exam["sourceId"])) == {"ingest.source", "ingest.import_job"}
    # Le risposte memorizzate per l'idempotenza (conferma con evidenze) non restano.
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM ingest.idempotency WHERE response::text LIKE %s",
                       (f"%{exam['id']}%",))[0][0] == 0


def test_sweeper_removes_blob_left_behind(stack: Stack) -> None:
    """Se l'eliminazione dell'oggetto dopo il commit non riesce, lo sweeper la ripete."""
    h = stack.login()
    src = stack.upload(h)
    blob = next(stack.settings.blob_dir.rglob("original"))
    data = blob.read_bytes()
    assert stack.api.delete(f"/v1/sources/{src['id']}", headers=h).status_code == 204
    blob.parent.mkdir(parents=True, exist_ok=True)  # simula un'eliminazione non riuscita
    blob.write_bytes(data)
    owner_query(stack.owner_dsn, "UPDATE ingest.source SET blob_state = 'PRESENT' RETURNING 1")
    out = stack.worker.sweep()
    assert out["blobsRemoved"] == 1 and not blob.exists()
    assert owner_query(stack.owner_dsn, "SELECT blob_state FROM ingest.source") == [("GONE",)]


def test_deleted_source_cannot_be_linked_or_deleted_twice(stack: Stack) -> None:
    h = stack.login()
    src = stack.upload(h)
    s = stack.session(h)
    stack.api.delete(f"/v1/sources/{src['id']}", headers=h)
    r = stack.api.put(f"/v1/sessions/{s['id']}/sources", headers=h, json={"sourceIds": [src["id"]]})
    assert r.status_code == 422
    assert stack.api.delete(f"/v1/sources/{src['id']}", headers=h).status_code == 404
