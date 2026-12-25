"""B08 · test di isolamento tra due famiglie (architettura 0.2, §8, TI01–TI08).

«Rossi» = Profilo A (Famiglia di prova 1), «Bianchi» = Profilo B (Famiglia di prova 2).
TI07 (stessa connessione fisica) è in test_isolation.py, TI06 (revoca) in test_auth.py.
TI03 (riepiloghi) copre sessioni, note e riepiloghi della Fase 4. TI04 (ricerca) copre ricerca, materiali della
sessione e indizi della Fase 5. TI05 (file): i byte escono solo dal core, dopo il controllo di appartenenza o da un
URL firmato che ricontrolla la fonte (test_sources.py).
"""

from __future__ import annotations

import json
import re
import uuid

import psycopg
from fastapi.routing import APIRoute

from .conftest import CANARY, CASE_A, CASE_A2, PROFILE_A, Stack, new_key, owner_query

PNG = b"\x89PNG"


def build_household(stack: Stack, actor: str) -> dict[str, str]:
    """Crea in una famiglia una risorsa per tipo: fonte, import, bozza, impegno, conflitto, prova, profilo, piano."""
    h = stack.login(actor)
    trial = stack.api.post("/v1/trials", json={"caseId": CASE_A, "method": "ASSISTED", "orderIndex": 1},
                           headers={**h, "Idempotency-Key": new_key()}).json()
    view = stack.drain(h, stack.start_import(h, CASE_A, trial_id=trial["id"]).json()["id"])
    exam, hw = view["drafts"]
    first = stack.api.post(f"/v1/drafts/{exam['id']}/confirm",
                           headers={**h, "Idempotency-Key": new_key(), "If-Match": str(exam["version"])}).json()
    view2 = stack.drain(h, stack.start_import(h, CASE_A2).json()["id"])
    d2 = view2["drafts"][0]
    second = stack.api.post(f"/v1/drafts/{d2['id']}/confirm",
                            headers={**h, "Idempotency-Key": new_key(), "If-Match": str(d2["version"])}).json()
    conflict = stack.api.post(f"/v1/commitments/{first['commitment']['id']}/same-as",
                              json={"otherId": second["commitment"]["id"]},
                              headers={**h, "Idempotency-Key": new_key()}).json()["conflict"]
    me = stack.api.get("/v1/me", headers=h).json()
    pid = me["profiles"][0]["id"]
    stack.api.put(f"/v1/profiles/{pid}/availability", headers={**h, "If-Match": "1"},
                  json={"slots": [{"weekday": 1, "start": "15:00", "end": "17:00", "kind": "AVAILABLE"}]})
    plan = stack.api.post(f"/v1/profiles/{pid}/plans/2026-12-14/proposals", headers={**h, "Idempotency-Key": new_key()},
                          json={"items": [{"commitmentId": first["commitment"]["id"], "minutes": 25}]}).json()
    session = stack.api.post("/v1/sessions", headers={**h, "Idempotency-Key": new_key()},
                             json={"profileId": pid, "exerciseId": "fis-newton-01"}).json()
    stack.api.post(f"/v1/sessions/{session['id']}/events", headers=h, json={"events": [
        {"eventId": str(uuid.uuid4()), "seq": 0, "type": "NOTE_SAVED", "at": session["startedAt"],
         "noteId": str(uuid.uuid4()), "noteKind": "PRIVATE", "body": f"nota {CANARY}"},
        # CR-003 I8: un tentativo con il canarino nella risposta (TI08: mai nei log).
        {"eventId": str(uuid.uuid4()), "seq": 1, "type": "ATTEMPT_SAVED", "at": session["startedAt"],
         "attempt": {"attemptId": str(uuid.uuid4()), "answer": f"4 {CANARY}"}}]})
    summary = stack.api.post(f"/v1/sessions/{session['id']}/summaries", headers={**h, "Idempotency-Key": new_key()},
                             json={"audience": "FAMILY", "include": ["done"]}).json()
    # Fase 5: una fonte caricata, scelta per la sessione, e un indizio con fonte (TI04: ricerca).
    upload = stack.upload(h)
    stack.api.put(f"/v1/sessions/{session['id']}/sources", headers=h, json={"sourceIds": [upload["id"]]})
    help_ = stack.hint(h, session["id"]).json()
    assert help_["ai"]["status"] == "OK", help_
    # Fase 7a: formulario in bozza (B20).
    formula = stack.api.post(f"/v1/sessions/{session['id']}/formulary", headers=h,
                             json={"requestId": str(uuid.uuid4())}).json()
    assert formula["entries"], formula
    # CR-003 I7: obiettivo scelto.
    goal = stack.api.put(f"/v1/profiles/{pid}/learning/goal", headers=h, json={"skillId": "fis-ricavare-accelerazione"})
    assert goal.status_code == 200, goal.text
    # CR-001: una proposta aperta (replay) e un messaggio con il canarino, non interpretato (TI08).
    cap = stack.api.post("/v1/captures", headers=h, json={
        "text": "Domani ho matematica esercizi 315, 321 e 326 pagina 801, mercoledì verifica di fisica sulla "
                "dinamica e venerdì interrogazione di storia su Augusto.",
        "referenceAt": "2026-12-14T14:30:00+01:00"}).json()
    assert len(cap["items"]) == 3, cap
    stack.api.post("/v1/captures", headers=h, json={"text": f"compiti {CANARY}"})
    # CR-004 O1: una prova orale con un turno e il suo testo (scritto a mano, con il canarino).
    oral_id, turn_id = str(uuid.uuid4()), str(uuid.uuid4())
    made = stack.api.post("/v1/oral/sessions", headers=h,
                          json={"id": oral_id, "profileId": pid, "subject": "Storia", "mode": "LISTEN"})
    assert made.status_code == 201, made.text
    stack.api.post(f"/v1/oral/sessions/{oral_id}/turns", headers=h, json={"id": turn_id})
    written = stack.api.put(f"/v1/oral/turns/{turn_id}/text", headers=h,
                            json={"revision": 1, "manual": f"Augusto {CANARY}"}).json()
    # CR-004 O2: materiale scelto e griglia dei punti della stessa prova.
    story = stack.upload(h, "repubblica-augusto.pdf")
    revision = stack.api.get(f"/v1/oral/sessions/{oral_id}", headers=h).json()["revision"]
    chosen = stack.api.put(f"/v1/oral/sessions/{oral_id}/materials", headers=h,
                           json={"revision": revision, "sources": [{"sourceId": story["id"], "pages": [1]}]})
    assert chosen.status_code == 200, chosen.text
    proposed = stack.api.post(f"/v1/oral/sessions/{oral_id}/concepts", headers=h,
                              json={"requestId": str(uuid.uuid4())})
    assert proposed.status_code == 200, proposed.text
    # CR-004 O3: un confronto con le sue prove.
    grid_revision = proposed.json()["grid"]["revision"]
    stack.api.post(f"/v1/oral/sessions/{oral_id}/grid/confirm", headers=h, json={"gridRevision": grid_revision})
    stack.api.post(f"/v1/oral/turns/{turn_id}/close", headers=h, json={"segments": 0})
    turn = stack.api.get(f"/v1/oral/sessions/{oral_id}", headers=h).json()["turns"][0]
    stack.api.post(f"/v1/oral/turns/{turn_id}/confirm", headers=h, json={"revision": turn["revision"]})
    compared = stack.api.post(f"/v1/oral/sessions/{oral_id}/compare", headers=h, json={
        "requestId": str(uuid.uuid4()), "gridRevision": grid_revision,
        "turns": [{"turnId": turn_id, "revision": turn["revision"]}]})
    assert compared.status_code == 200, compared.text
    assert owner_query(stack.owner_dsn, "SELECT count(*) FROM app.oral_evidence")[0][0] > 0
    evidence_id = compared.json()["comparison"]["results"][0]["id"]
    # CR-004 O5: una domanda del tutor e un indizio.
    concept = proposed.json()["grid"]["concepts"][0]["id"]
    asked = stack.api.post(f"/v1/oral/sessions/{oral_id}/next", headers=h,
                           json={"requestId": str(uuid.uuid4()), "conceptId": concept})
    assert asked.status_code == 200, asked.text
    question_turn = asked.json()["quiz"]["question"]["turnId"]
    hinted = stack.api.post(f"/v1/oral/turns/{question_turn}/hints", headers=h,
                            json={"requestId": str(uuid.uuid4()), "conceptId": concept})
    assert hinted.status_code == 200, hinted.text
    hint_id = hinted.json()["hints"][0]["id"]
    # CR-004 O7: la preferenza sulla mappa.
    assert stack.api.put(f"/v1/profiles/{pid}/oral-settings", headers=h, json={"mapAllowed": True}).status_code == 200
    # CR-004 O8: una prova chiusa con memoria, e una condivisione.
    done = stack.api.post(f"/v1/oral/sessions/{oral_id}/finish", headers=h,
                          json={"keepText": True, "keepResults": [concept]})
    assert done.status_code == 200 and done.json()["outcomes"], done.text
    share_id = str(uuid.uuid4())
    shared = stack.api.post("/v1/oral/shares", headers=h, json={
        "id": share_id, "sessionId": oral_id, "audience": "FAMILY", "conceptIds": [concept]})
    assert shared.status_code == 201, shared.text
    # CR-004 O9: la scelta della trascrizione (riga diretta: qui non si chiama nessun fornitore). Non ha ID nei
    # percorsi; l'isolamento delle rotte /v1/household/oral-stt è in test_oral_stt.py.
    with psycopg.connect(stack.owner_dsn) as conn:
        conn.execute("INSERT INTO app.oral_stt (household_id, provider, model, key_cipher, key_last4, consent_at, "
                     "consent_user) SELECT household_id, 'GROQ', 'm', 'x'::bytea, '0000', now(), gen_random_uuid() "
                     "FROM app.student_profile WHERE id = %s", (pid,))
    return {"share_id": share_id, "story_id": story["id"], "concept_id": proposed.json()["grid"]["concepts"][0]["id"],
            "oral_id": oral_id, "turn_id": turn_id, "evidence_id": evidence_id, "question_turn": question_turn,
            "hint_id": hint_id, "segment_id": written["turns"][0]["segments"][0]["id"],
            "capture_id": cap["id"], "item_id": "p1", "question_id": "q1",
            "skill_id": "fis-ricavare-accelerazione", "day": "2026-12-17",
            "session_id": session["id"], "summary_id": summary["id"], "upload_id": upload["id"],
            "request_id": help_["requestId"], "entry_id": formula["entries"][0]["id"],
            "plan_id": plan["id"], "seq": "1", "source_id": exam["sourceId"], "import_id": view["id"], "draft_id": hw["id"],
            "commitment_id": first["commitment"]["id"], "other_id": second["commitment"]["id"],
            "conflict_id": conflict["id"], "trial_id": trial["id"], "profile_id": pid}


def snapshot(stack: Stack) -> list:
    """Stato della famiglia 1 da confrontare prima e dopo i tentativi della famiglia 2."""
    q = """SELECT (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, status, version, due_date FROM app.commitment) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, status, version, fields FROM ingest.draft) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, status, resolution FROM ingest.conflict) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, status FROM ingest.import_job) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, version, availability_version, block_minutes
                                                           FROM app.student_profile) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, ended_at FROM lab.import_trial) t),
                  (SELECT json_agg(t ORDER BY t.commitment_id) FROM (SELECT commitment_id, deadline, version
                                                                     FROM app.work_item) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, status, version FROM app.plan) t),
                  (SELECT json_agg(t ORDER BY t.plan_id, t.seq) FROM (SELECT plan_id, seq, state FROM app.plan_block) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, state, event_count FROM app.study_session) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, body FROM app.note) t),
                  (SELECT count(*) FROM app.summary),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, status, blob_state FROM ingest.source) t),
                  (SELECT count(*) FROM ingest.source_page), (SELECT count(*) FROM search.chunk),
                  (SELECT count(*) FROM app.session_source), (SELECT count(*) FROM app.help_event),
                  (SELECT count(*) FROM lab.ai_usage),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, pin_hash, pin_failures FROM app.student_profile) t),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, status, version FROM app.formulary_entry) t),
                  (SELECT count(*) FROM app.formulary),
                  (SELECT json_agg(t ORDER BY t.id) FROM (SELECT id, state, revision, items FROM ingest.capture) t),
                  (SELECT count(*) FROM ingest.capture_message),
                  (SELECT json_agg(t ORDER BY t.profile_id) FROM app.learning_goal t),
                  (SELECT json_agg(t ORDER BY t.profile_id) FROM app.skill_check t),
                  (SELECT json_agg(t ORDER BY t.day) FROM app.training_decision t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.attempt t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.oral_session t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.oral_turn t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.oral_segment t),
                  (SELECT json_agg(t ORDER BY t.session_id, t.ord) FROM app.oral_source t),
                  (SELECT json_agg(t ORDER BY t.session_id, t.ord) FROM app.oral_concept t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.oral_evidence t),
                  (SELECT json_agg(t ORDER BY t.concept_id) FROM app.oral_outcome t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.oral_hint t),
                  (SELECT json_agg(t ORDER BY t.profile_id) FROM app.oral_pref t),
                  (SELECT json_agg(t ORDER BY t.concept_id) FROM app.oral_result t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.oral_agenda t),
                  (SELECT json_agg(t ORDER BY t.id) FROM app.oral_share t),
                  (SELECT json_agg(t ORDER BY t.household_id) FROM app.oral_stt t)"""
    return list(owner_query(stack.owner_dsn, q)[0])


# Ogni percorso /v1 con un identificativo di famiglia, con un corpo valido: la richiesta di un'altra famiglia
# deve dare 404 (non 403: non si conferma l'esistenza dell'ID) e non deve cambiare nulla.
CALLS: list[tuple[str, str, dict | None, dict[str, str]]] = [
    ("GET", "/v1/sources/{source_id}/pages/{page}", None, {}),
    ("GET", "/v1/imports/{import_id}", None, {}),
    ("DELETE", "/v1/imports/{import_id}", None, {}),
    ("GET", "/v1/drafts/{draft_id}", None, {}),
    ("PATCH", "/v1/drafts/{draft_id}", {"title": "x"}, {"If-Match": "1"}),
    ("POST", "/v1/drafts/{draft_id}/confirm", None, {"If-Match": "1"}),
    ("POST", "/v1/drafts/{draft_id}/discard", None, {}),
    ("POST", "/v1/drafts/{draft_id}/defer", None, {}),
    ("PATCH", "/v1/commitments/{commitment_id}/preparation", {"deadline": "2026-12-10"}, {"If-Match": "1"}),
    ("GET", "/v1/commitments/{commitment_id}", None, {}),
    ("PUT", "/v1/commitments/{commitment_id}",
     {"kind": "HOMEWORK", "subject": "X", "title": "Y", "due": {"kind": "NONE"}}, {"If-Match": "1"}),
    ("DELETE", "/v1/commitments/{commitment_id}", None, {"If-Match": "1"}),
    ("POST", "/v1/commitments/{commitment_id}/same-as", {"otherId": "{other_id}"}, {}),
    ("POST", "/v1/commitments/{commitment_id}/distinct", {"otherId": "{other_id}"}, {}),
    ("GET", "/v1/conflicts/{conflict_id}", None, {}),
    ("POST", "/v1/conflicts/{conflict_id}/resolve", {"choice": "OTHER"}, {}),
    ("GET", "/v1/trials/{trial_id}", None, {}),
    ("PATCH", "/v1/trials/{trial_id}", {"action": "switch_to_manual"}, {}),
    ("GET", "/v1/profiles/{profile_id}", None, {}),
    ("PATCH", "/v1/profiles/{profile_id}", {"blockMinutes": 30}, {"If-Match": "1"}),
    ("GET", "/v1/profiles/{profile_id}/availability", None, {}),
    ("PUT", "/v1/profiles/{profile_id}/availability", {"slots": []}, {"If-Match": "1"}),
    ("GET", "/v1/profiles/{profile_id}/availability/{day}", None, {}),
    ("GET", "/v1/profiles/{profile_id}/plans/{day}", None, {}),
    ("POST", "/v1/profiles/{profile_id}/plans/{day}/proposals",
     {"items": [{"commitmentId": "{commitment_id}", "minutes": 20}]}, {}),
    ("POST", "/v1/profiles/{profile_id}/plans/{day}/preview",
     {"items": [{"commitmentId": "{commitment_id}", "minutes": 20}]}, {}),
    ("POST", "/v1/profiles/{profile_id}/plans/{day}/replan", {"now": "16:00"}, {}),
    ("GET", "/v1/plans/{plan_id}", None, {}),
    ("POST", "/v1/plans/{plan_id}/accept", None, {}),
    ("POST", "/v1/plans/{plan_id}/reject", None, {}),
    ("PATCH", "/v1/plans/{plan_id}/blocks/{seq}", {"state": "SKIPPED"}, {"If-Match": "1"}),
    # CR-003 I7 (AL02): competenze e obiettivo del profilo.
    ("GET", "/v1/profiles/{profile_id}/learning", None, {}),
    ("GET", "/v1/profiles/{profile_id}/learning/skills/{skill_id}", None, {}),
    ("PUT", "/v1/profiles/{profile_id}/learning/skills/{skill_id}/check", {"active": True}, {}),
    ("GET", "/v1/profiles/{profile_id}/training/{day}", None, {}),
    ("PUT", "/v1/profiles/{profile_id}/training/{day}", {"status": "POSTPONED"}, {}),
    ("POST", "/v1/profiles/{profile_id}/training/{day}/start", {"exerciseId": "fis-acc-02"}, {}),
    ("PUT", "/v1/profiles/{profile_id}/learning/goal", {"skillId": "fis-ricavare-massa"}, {}),
    ("DELETE", "/v1/profiles/{profile_id}/learning/goal", None, {}),
    # CR-004 O1: «Ripeti con Passo».
    ("GET", "/v1/oral/sessions/{oral_id}", None, {}),
    ("GET", "/v1/profiles/{profile_id}/oral", None, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/turns", {"id": "{request_id}"}, {}),
    ("PUT", "/v1/oral/turns/{turn_id}/segments/{segment_id}", None, {}),
    ("POST", "/v1/oral/turns/{turn_id}/close", {"segments": 1}, {}),
    ("DELETE", "/v1/oral/turns/{turn_id}", None, {}),
    ("PUT", "/v1/oral/turns/{turn_id}/text", {"revision": 1, "manual": "x"}, {}),
    ("POST", "/v1/oral/turns/{turn_id}/confirm", {"revision": 1}, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/active", {"seconds": 1}, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/finish", {"keepText": False}, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/discard", None, {}),
    ("DELETE", "/v1/oral/sessions/{oral_id}", None, {}),
    # CR-004 O2: materiale e punti attesi.
    ("PUT", "/v1/oral/sessions/{oral_id}/materials",
     {"revision": 3, "sources": [{"sourceId": "{story_id}", "pages": [2]}]}, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/concepts", {"requestId": "{request_id}"}, {}),
    ("PATCH", "/v1/oral/sessions/{oral_id}/concepts/{concept_id}", {"revision": 1, "excluded": True}, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/grid/concepts",
     {"revision": 1, "sourceId": "{story_id}", "pageNumber": 1, "quote": "secondo triumvirato"}, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/grid/confirm", {"gridRevision": 1}, {}),
    # CR-004 O5: domande e indizi.
    ("POST", "/v1/oral/sessions/{oral_id}/next", {"requestId": "{request_id}"}, {}),
    ("POST", "/v1/oral/turns/{question_turn}/skip", None, {}),
    ("POST", "/v1/oral/turns/{question_turn}/hints", {"requestId": "{request_id}", "conceptId": "{concept_id}"}, {}),
    ("PUT", "/v1/oral/turns/{question_turn}/hints/{hint_id}", {"used": "YES"}, {}),
    # CR-004 O4: contestazione.
    ("PUT", "/v1/oral/sessions/{oral_id}/evidence/{evidence_id}/contest", {"contested": True}, {}),
    # CR-004 O3: confronto.
    ("POST", "/v1/oral/sessions/{oral_id}/compare",
     {"requestId": "{request_id}", "gridRevision": 1, "turns": [{"turnId": "{turn_id}", "revision": 1}]}, {}),
    ("GET", "/v1/profiles/{profile_id}/oral-settings", None, {}),
    ("PUT", "/v1/profiles/{profile_id}/oral-settings", {"mapAllowed": False}, {}),
    ("POST", "/v1/oral/sessions/{oral_id}/tools", {"tool": "MAPPA"}, {}),
    ("GET", "/v1/profiles/{profile_id}/oral-memory", None, {}),
    ("GET", "/v1/profiles/{profile_id}/oral-shares", None, {}),
    ("GET", "/v1/oral/sessions/{oral_id}/review-preview", None, {}),
    ("GET", "/v1/oral/shares/{share_id}", None, {}),
    ("PUT", "/v1/oral/shares/{share_id}/revoke", None, {}),
    ("PUT", "/v1/oral/shares/{share_id}/expiry", {"days": 3}, {}),
    ("GET", "/v1/profiles/{profile_id}/sessions", None, {}),
    ("GET", "/v1/sessions/{session_id}", None, {}),
    ("POST", "/v1/sessions/{session_id}/events",
     {"events": [{"eventId": "6f1c4b8e-0000-4000-8000-000000000001", "seq": 0, "type": "FINISH",
                  "at": "2026-12-17T15:00:00+01:00"}]}, {}),
    ("GET", "/v1/sessions/{session_id}/summary-items", None, {}),
    ("POST", "/v1/sessions/{session_id}/summaries", {"audience": "FAMILY", "include": []}, {}),
    ("GET", "/v1/summaries/{summary_id}", None, {}),
    ("GET", "/v1/sources/{upload_id}", None, {}),
    ("POST", "/v1/sources/{upload_id}/complete", None, {}),
    ("GET", "/v1/sources/{upload_id}/pages/{page}/url", None, {}),
    ("DELETE", "/v1/sources/{upload_id}", None, {}),
    ("PUT", "/v1/sessions/{session_id}/sources", {"sourceIds": ["{upload_id}"]}, {}),
    ("GET", "/v1/sessions/{session_id}/search", None, {}),
    ("POST", "/v1/sessions/{session_id}/help", {"requestId": "{request_id}", "stepId": "dati"}, {}),
    ("GET", "/v1/sessions/{session_id}/help/{request_id}", None, {}),
    # Fase 7a: PIN (le note restano della famiglia 1) e formulario in bozza.
    ("PUT", "/v1/profiles/{profile_id}/pin", {"pin": "2468"}, {}),
    ("POST", "/v1/profiles/{profile_id}/pin/unlock", {"pin": "2468"}, {}),
    ("POST", "/v1/profiles/{profile_id}/pin/reset", {"deletePrivateNotes": True}, {}),
    ("POST", "/v1/sessions/{session_id}/formulary", {"requestId": "{request_id}"}, {}),
    ("GET", "/v1/sessions/{session_id}/formulary", None, {}),
    ("PATCH", "/v1/formulary/entries/{entry_id}", {"status": "APPROVED"}, {"If-Match": "1"}),
    ("GET", "/v1/captures/{capture_id}", None, {}),
    ("POST", "/v1/captures/{capture_id}/messages", {"revision": 2, "text": "Anzi, storia è giovedì"}, {}),
    ("POST", "/v1/captures/{capture_id}/retry", {"revision": 2}, {}),
    ("PATCH", "/v1/captures/{capture_id}/items/{item_id}", {"revision": 2, "title": "x"}, {}),
    ("POST", "/v1/captures/{capture_id}/items/{item_id}/remove", {"revision": 2}, {}),
    ("POST", "/v1/captures/{capture_id}/answer", {"revision": 2, "questionId": "{question_id}", "choice": "LATER"},
     {}),
    ("POST", "/v1/captures/{capture_id}/confirm", {"revision": 2, "selectedIds": ["p1"]}, {}),
    ("POST", "/v1/captures/{capture_id}/cancel", None, {}),
    ("POST", "/v1/captures/{capture_id}/note", None, {}),
    ("DELETE", "/v1/captures/{capture_id}", None, {}),
]
# Percorsi con un token firmato dal core al posto della sessione (TI05): provati in test_sources.py.
TOKEN_SCOPED = {"/v1/files/{token}", "/v1/uploads/{token}"}
# Catalogo sintetico e contenuti curati: uguali per tutte le famiglie.
NOT_HOUSEHOLD_SCOPED = {"/v1/catalog/{case_id}/image", "/v1/catalog/{case_id}/transcript",
                        "/v1/study/exercises/{exercise_id}", "/v1/materials/{material_id}/file"} | TOKEN_SCOPED


def _fill(template: str, ids: dict[str, str]) -> str:
    if "/search" in template:
        template += "?q=newton"
    return re.sub(r"\{(\w+)\}", lambda m: ids[m.group(1)], template)


def test_every_scoped_route_is_covered(stack: Stack) -> None:
    """Un nuovo percorso con un ID (es. riepiloghi TI03, ricerca TI04) non passa finché non entra in CALLS."""
    scoped = {(m, r.path) for r in stack.api.app.routes if isinstance(r, APIRoute) and "{" in r.path
              for m in r.methods if r.path.startswith("/v1/") and r.path not in NOT_HOUSEHOLD_SCOPED}
    shape = lambda path: re.sub(r"\{\w+\}", "{}", path)  # noqa: E731 (stesso percorso, nomi diversi)
    assert {(m, shape(p)) for m, p in scoped} == {(m, shape(p)) for m, p, _, _ in CALLS}


def test_ti01_ti02_ti05_cross_household_access_is_404_and_changes_nothing(stack: Stack) -> None:
    """TI01 pagine della fonte, TI02 job, TI05 file, più bozze, impegni, conflitti, prove e profili."""
    rossi = build_household(stack, "profilo-a")
    rossi |= {"page": "1", "day": "2026-12-14"}
    h_rossi = stack.login("profilo-a")
    page = stack.api.get(_fill("/v1/sources/{source_id}/pages/{page}", rossi), headers=h_rossi)
    assert page.status_code == 200 and page.content.startswith(PNG)  # controllo positivo

    before = snapshot(stack)
    h_bianchi = stack.login("profilo-b")
    for method, path, body, extra in CALLS:
        payload = json.loads(_fill(json.dumps(body), rossi)) if body is not None else None
        headers = {**h_bianchi, "Idempotency-Key": new_key(), **extra}
        r = stack.api.request(method, _fill(path, rossi), json=payload, headers=headers)
        assert r.status_code == 404, (method, path, r.status_code, r.text)
        assert r.json()["code"] == "NOT_FOUND" and not r.content.startswith(PNG)
    assert snapshot(stack) == before

    # Liste: la famiglia 2 non vede nulla della famiglia 1.
    for path in ("/v1/drafts", "/v1/commitments", "/v1/conflicts", "/v1/trials", "/v1/sources",
                 "/v1/captures?state=NOTE", "/v1/captures?state=APPLIED"):
        assert stack.api.get(path, headers=h_bianchi).json() == [], path
    # TI03: una sessione non si avvia su un profilo di un'altra famiglia.
    r = stack.api.post("/v1/sessions", headers={**h_bianchi, "Idempotency-Key": new_key()},
                       json={"profileId": rossi["profile_id"], "exerciseId": "fis-newton-01"})
    assert r.status_code == 404 and snapshot(stack) == before
    agenda = stack.api.get("/v1/agenda", headers=h_bianchi).json()
    assert agenda == {"items": [], "toClarify": [], "toConfirm": []}
    assert [p["id"] for p in stack.api.get("/v1/profiles", headers=h_bianchi).json()] != [PROFILE_A]


def test_ti01_page_out_of_range_is_404(stack: Stack) -> None:
    ids = build_household(stack, "profilo-a")
    h = stack.login("profilo-a")
    for page in ("0", "2", "-1"):
        assert stack.api.get(f"/v1/sources/{ids['source_id']}/pages/{page}", headers=h).status_code in (404, 422)


def test_ti08_canary_absent_from_logs_on_full_path(stack: Stack, all_logs) -> None:
    """TI08: percorso completo con una fonte che contiene il canarino (Esempio A bis), due famiglie."""
    assert CANARY in (stack.settings.synthetic_dir / "A2.txt").read_text(encoding="utf-8")
    rossi = build_household(stack, "profilo-a")  # importa Esempio A bis: worker, ai, core, agenda, conflitto
    h = stack.login("profilo-a")
    transcript = stack.api.get(f"/v1/catalog/{CASE_A2}/transcript").text
    assert CANARY in transcript  # la risposta al proprietario contiene il testo, i log no
    stack.api.post(f"/v1/conflicts/{rossi['conflict_id']}/resolve", json={"choice": "OTHER"},
                   headers={**h, "Idempotency-Key": new_key()})
    stack.api.patch(f"/v1/profiles/{rossi['profile_id']}", json={"alias": CANARY[:40]},
                    headers={**h, "If-Match": "1"})
    stack.api.patch(f"/v1/profiles/{rossi['profile_id']}", json={"alias": CANARY, "diagnosis": CANARY},
                    headers={**h, "If-Match": "2"})  # 422: nessun valore nei log
    stack.api.get(f"/v1/sources/{rossi['source_id']}/pages/1", headers=stack.login("profilo-b"))
    assert CANARY not in all_logs.text
    assert all_logs.records, "nessun log catturato: il test non proverebbe nulla"
