"""CR-002 I3.2 · inserimento manuale reale: attività create da zero, senza AI, catalogo o esempi.

IMP01–IMP05: compito, verifica scritta, interrogazione, modifica della data, eliminazione con versione.
IMP11: data ancora da comunicare distinta da «senza scadenza». IMP16: isolamento tra famiglie. IMP18: l'attività
resta dopo un nuovo accesso. IMP20: funziona senza cartella sintetica e senza servizio AI.
"""

from __future__ import annotations

from datetime import date, timedelta

from .conftest import Stack, new_key, owner_query

TOMORROW = (date.today() + timedelta(days=1)).isoformat()
IN_THREE = (date.today() + timedelta(days=3)).isoformat()


def create(stack: Stack, h: dict, key: str | None = None, **fields):
    body = {"kind": "HOMEWORK", "subject": "Matematica", "title": "Esercizi 31 e 32",
            "due": {"kind": "KNOWN", "date": TOMORROW}} | fields
    return stack.api.post("/v1/commitments", json=body, headers={**h, "Idempotency-Key": key or new_key()})


def agenda_items(stack: Stack, h: dict) -> list[dict]:
    return [i["commitment"] for i in stack.api.get("/v1/agenda", headers=h).json()["items"]]


def candidates(stack: Stack, h: dict) -> list[dict]:
    me = stack.api.get("/v1/me", headers=h).json()
    day = date.today().isoformat()
    return stack.api.get(f"/v1/profiles/{me['profiles'][0]['id']}/plans/{day}", headers=h).json()["candidates"]


def test_imp01_imp02_imp03_create_without_ai(stack: Stack) -> None:
    """Compito, verifica scritta e interrogazione inseriti a mano: subito in agenda, la verifica con preparazione."""
    h = stack.login()
    hw = create(stack, h, pages={"from": 142, "to": 142}, exercises=["31", "32"], estimateMinutes=40,
                notes="Usare la calcolatrice")
    assert hw.status_code == 201, hw.text
    assert hw.headers["ETag"] == '"1"'
    exam = create(stack, h, kind="EXAM", variant="WRITTEN", subject="Fisica", title="Principi della dinamica",
                  due={"kind": "KNOWN", "date": IN_THREE}, topic="Tre principi")
    oral = create(stack, h, kind="EXAM", variant="ORAL", subject="Storia", title="Interrogazione su Augusto",
                  due={"kind": "KNOWN", "date": IN_THREE})
    assert exam.status_code == oral.status_code == 201
    items = {c["subject"]: c for c in agenda_items(stack, h)}
    assert set(items) == {"Matematica", "Fisica", "Storia"}
    assert items["Matematica"]["exercises"] == ["31", "32"] and items["Matematica"]["estimateMinutes"] == 40
    assert items["Fisica"]["variant"] == "WRITTEN" and items["Fisica"]["topic"] == "Tre principi"
    assert items["Storia"]["variant"] == "ORAL"
    agenda = stack.api.get("/v1/agenda", headers=h).json()["items"]
    prep = {i["commitment"]["subject"]: i["preparation"] for i in agenda}
    assert prep["Fisica"] is not None and prep["Matematica"] is None
    # Il planner le vede: la stima scritta dallo studente diventa la durata proposta.
    cand = {c["subject"]: c for c in candidates(stack, h)}
    assert cand["Matematica"]["suggestedMinutes"] == 40
    assert set(cand) == {"Matematica", "Fisica", "Storia"}


def test_same_key_same_activity(stack: Stack) -> None:
    """Doppio tocco su «Salva»: stessa chiave, una sola attività."""
    h = stack.login()
    key = new_key()
    a, b = create(stack, h, key=key), create(stack, h, key=key)
    assert a.json()["id"] == b.json()["id"]
    assert len(agenda_items(stack, h)) == 1
    assert create(stack, h, key=key, title="Altro").status_code == 409


def test_imp04_change_date_and_kind(stack: Stack) -> None:
    """Modifica con la versione letta: la preparazione segue la nuova data; una scheda vecchia non sovrascrive."""
    h = stack.login()
    c = create(stack, h, kind="EXAM", variant="WRITTEN", subject="Fisica", title="Dinamica",
               due={"kind": "KNOWN", "date": IN_THREE}).json()
    later = (date.today() + timedelta(days=6)).isoformat()
    body = {"kind": "EXAM", "variant": "WRITTEN", "subject": "Fisica", "title": "Dinamica",
            "due": {"kind": "KNOWN", "date": later}}
    r = stack.api.put(f"/v1/commitments/{c['id']}", json=body, headers={**h, "If-Match": '"1"'})
    assert r.status_code == 200, r.text
    assert r.json()["due"]["date"] == later and r.headers["ETag"] == "\"2\""
    item = stack.api.get("/v1/agenda", headers=h).json()["items"][0]
    assert item["preparation"]["deadline"] == (date.today() + timedelta(days=5)).isoformat()
    stale = stack.api.put(f"/v1/commitments/{c['id']}", json=body | {"title": "Vecchia"},
                          headers={**h, "If-Match": '"1"'})
    assert stale.status_code == 412
    # Da verifica a compito: la preparazione sparisce.
    hw = body | {"kind": "HOMEWORK", "variant": None}
    assert stack.api.put(f"/v1/commitments/{c['id']}", json=hw, headers={**h, "If-Match": '"2"'}).status_code == 200
    assert stack.api.get("/v1/agenda", headers=h).json()["items"][0]["preparation"] is None
    assert stack.api.put(f"/v1/commitments/{c['id']}", headers={**h, "If-Match": '"3"'},
                         json=hw | {"variant": "ORAL"}).status_code == 422


def test_imp05_delete_after_confirmation(stack: Stack) -> None:
    """Eliminazione con versione: esce da agenda e planner; ripeterla dà 404."""
    h = stack.login()
    c = create(stack, h).json()
    assert stack.api.delete(f"/v1/commitments/{c['id']}", headers=h).status_code == 428
    assert stack.api.delete(f"/v1/commitments/{c['id']}", headers={**h, "If-Match": '"1"'}).status_code == 204
    assert agenda_items(stack, h) == [] and candidates(stack, h) == []
    assert stack.api.delete(f"/v1/commitments/{c['id']}", headers={**h, "If-Match": '"2"'}).status_code == 404


def test_imp11_unknown_date_is_not_planned(stack: Stack) -> None:
    """«Data da comunicare» resta in agenda ma non entra nel piano; «senza scadenza» sì."""
    h = stack.login()
    create(stack, h, title="Esercizi da comunicare", due={"kind": "UNKNOWN"})
    create(stack, h, kind="STUDY", subject="Inglese", title="Ripasso verbi", due={"kind": "NONE"})
    dues = {c["title"]: c["due"]["kind"] for c in agenda_items(stack, h)}
    assert dues == {"Esercizi da comunicare": "UNKNOWN", "Ripasso verbi": "NONE"}
    assert [c["title"] for c in candidates(stack, h)] == ["Ripasso verbi"]


def test_validation(stack: Stack) -> None:
    h = stack.login()
    assert create(stack, h, subject=" ").status_code == 422
    assert create(stack, h, variant="PROJECT", kind="EXAM").status_code == 422
    assert create(stack, h, pages={"from": 10, "to": 2}).status_code == 422
    assert create(stack, h, kind="HOMEWORK", variant="PROJECT", title="Ricerca sui fiumi").status_code == 201


def test_imp16_isolation(stack: Stack) -> None:
    """Un'altra famiglia non legge, non modifica e non elimina."""
    a, b = stack.login("profilo-a"), stack.login("profilo-b")
    c = create(stack, a).json()
    assert stack.api.get(f"/v1/commitments/{c['id']}", headers=b).status_code == 404
    body = {"kind": "HOMEWORK", "subject": "X", "title": "Y", "due": {"kind": "NONE"}}
    assert stack.api.put(f"/v1/commitments/{c['id']}", json=body, headers={**b, "If-Match": '"1"'}).status_code == 404
    assert stack.api.delete(f"/v1/commitments/{c['id']}", headers={**b, "If-Match": '"1"'}).status_code == 404
    assert agenda_items(stack, b) == [] and len(agenda_items(stack, a)) == 1


def test_imp18_imp20_persistent_without_ai_or_catalog(make_stack, tmp_path) -> None:
    """Senza cartella sintetica e con il servizio AI irraggiungibile l'inserimento manuale funziona; l'attività
    si ritrova con un nuovo token (nuovo accesso)."""
    empty = tmp_path / "vuota"
    empty.mkdir()
    s = make_stack(synthetic_dir=empty, ai_url="http://127.0.0.1:9", demo_flag="0")
    h = s.login()
    # Fuori dalla demo il replay non conta come interpretazione: il pannello offre solo l'inserimento manuale.
    assert s.api.get("/v1/features", headers=h).json() == {"demo": False, "capture": "OFF", "oral": True}
    assert create(s, h).status_code == 201
    again = s.login()
    assert [c["title"] for c in agenda_items(s, again)] == ["Esercizi 31 e 32"]
    rows = owner_query(s.owner_dsn, "SELECT d.origin, d.status FROM app.commitment c "
                       "JOIN ingest.draft d ON d.id = c.draft_id")
    assert rows == [("MANUAL", "CONFIRMED")]


def test_features_in_demo(stack: Stack) -> None:
    assert stack.api.get("/v1/features").json() == {"demo": True, "capture": "REPLAY", "oral": True}


def test_i35_manual_duplicate_asks_first(stack: Stack) -> None:
    """CR-002 I3.5: la stessa attività inserita due volte (stessa materia, tipo, data e titolo) non raddoppia in
    silenzio: il server la segnala e la aggiunge solo se lo studente conferma. Una data diversa non è un doppione."""
    h = stack.login()
    first = create(stack, h).json()
    again = create(stack, h, title="esercizi 31 e 32 ")
    assert again.status_code == 409 and again.json()["code"] == "ACTIVITY_DUPLICATE"
    assert again.json()["commitmentId"] == first["id"]
    assert create(stack, h, due={"kind": "KNOWN", "date": IN_THREE}).status_code == 201
    assert create(stack, h, title="Esercizi 31 e 32, recupero").status_code == 201
    assert create(stack, h, allowDuplicate=True).status_code == 201
    assert len(agenda_items(stack, h)) == 4
