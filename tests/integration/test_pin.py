"""Fase 7a · PIN del dispositivo condiviso (architettura v0.2 §3.12)."""

from __future__ import annotations

import uuid

from .conftest import PROFILE_A, PROFILE_B, Stack, owner_query
from .test_study_flow import Clock, send, start

URL = f"/v1/profiles/{PROFILE_A}/pin"


def test_pin_set_unlock_change_remove(stack: Stack) -> None:
    h = stack.login()
    assert stack.api.get(f"/v1/profiles/{PROFILE_A}", headers=h).json()["hasPin"] is False
    for bad in ("123", "1234567", "12a4", ""):
        assert stack.api.put(URL, json={"pin": bad}, headers=h).status_code == 422, bad
    assert stack.api.put(URL, json={"pin": "2468"}, headers=h).status_code == 204
    assert stack.api.get("/v1/me", headers=h).json()["profiles"][0]["hasPin"] is True
    stored = owner_query(stack.owner_dsn, "SELECT pin_hash FROM app.student_profile WHERE id = %s", (PROFILE_A,))
    assert stored[0][0].startswith("scrypt$") and "2468" not in stored[0][0]

    ok = stack.api.post(f"{URL}/unlock", json={"pin": "2468"}, headers=h)
    assert ok.status_code == 200 and "unlockedUntil" in ok.json()
    wrong = stack.api.post(f"{URL}/unlock", json={"pin": "1111"}, headers=h)
    assert wrong.status_code == 403 and wrong.json()["code"] == "PIN_WRONG" and wrong.json()["attemptsLeft"] == 4

    # Cambiare o togliere il PIN richiede quello attuale.
    assert stack.api.put(URL, json={"pin": "1357"}, headers=h).status_code == 403
    assert stack.api.put(URL, json={"pin": "1357", "currentPin": "2468"}, headers=h).status_code == 204
    assert stack.api.post(f"{URL}/unlock", json={"pin": "2468"}, headers=h).status_code == 403
    assert stack.api.put(URL, json={"pin": None, "currentPin": "1357"}, headers=h).status_code == 204
    assert stack.api.get(f"/v1/profiles/{PROFILE_A}", headers=h).json()["hasPin"] is False


def test_five_wrong_pins_lock_for_15_minutes(stack: Stack) -> None:
    h = stack.login()
    stack.api.put(URL, json={"pin": "2468"}, headers=h)
    codes = [stack.api.post(f"{URL}/unlock", json={"pin": "0000"}, headers=h).status_code for _ in range(5)]
    assert codes == [403, 403, 403, 403, 429]
    locked = stack.api.post(f"{URL}/unlock", json={"pin": "2468"}, headers=h)  # anche quello giusto
    assert locked.status_code == 429 and locked.json()["code"] == "PIN_LOCKED"
    assert locked.json()["retryAfterMinutes"] >= 14
    owner_query(stack.owner_dsn, "UPDATE app.student_profile SET pin_locked_until = now() - interval '1 second' "
                "WHERE id = %s RETURNING id", (PROFILE_A,))
    assert stack.api.post(f"{URL}/unlock", json={"pin": "2468"}, headers=h).status_code == 200


def test_forgotten_pin_deletes_private_notes_and_questions(stack: Stack) -> None:
    h = stack.login()
    stack.api.put(URL, json={"pin": "2468"}, headers=h)
    s = start(stack, h)
    c = Clock(s)
    send(stack, h, s["id"], [
        c.ev("NOTE_SAVED", noteId=str(uuid.uuid4()), noteKind="PRIVATE", body="Solo per me"),
        c.ev("NOTE_SAVED", noteId=str(uuid.uuid4()), noteKind="QUESTION", body="Domanda per il tutor")])
    before = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    assert len(before["notes"]) == 2

    assert stack.api.post(f"{URL}/reset", json={}, headers=h).status_code == 422  # serve il consenso esplicito
    r = stack.api.post(f"{URL}/reset", json={"deletePrivateNotes": True}, headers=h)
    assert r.status_code == 200 and r.json() == {"deletedNotes": 2}
    after = stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()
    assert after["notes"] == [] and after["revision"] > before["revision"]  # la cache del dispositivo si scarta
    assert stack.api.get(f"/v1/profiles/{PROFILE_A}", headers=h).json()["hasPin"] is False
    items = stack.api.get(f"/v1/sessions/{s['id']}/summary-items", headers=h).json()
    assert not [i for i in items if i["kind"] in ("PRIVATE_NOTE", "QUESTION")]

    # Un evento successivo della stessa sessione non fa rinascere le note cancellate.
    send(stack, h, s["id"], [c.ev("HEARTBEAT")])
    assert stack.api.get(f"/v1/sessions/{s['id']}", headers=h).json()["notes"] == []


def test_pin_of_other_household_is_404(stack: Stack) -> None:
    h = stack.login("profilo-a")
    other = f"/v1/profiles/{PROFILE_B}/pin"
    assert stack.api.put(other, json={"pin": "2468"}, headers=h).status_code == 404
    assert stack.api.post(f"{other}/unlock", json={"pin": "2468"}, headers=h).status_code == 404
    assert stack.api.post(f"{other}/reset", json={"deletePrivateNotes": True}, headers=h).status_code == 404
