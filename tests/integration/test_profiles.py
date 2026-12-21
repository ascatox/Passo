"""B09 · profilo, preferenze (RF01) e disponibilità."""

from __future__ import annotations

from .conftest import PROFILE_A, PROFILE_B, Stack


def test_profile_defaults_and_patch_with_version(stack: Stack) -> None:
    h = stack.login()
    profiles = stack.api.get("/v1/profiles", headers=h).json()
    assert [p["id"] for p in profiles] == [PROFILE_A]
    p = profiles[0]
    assert (p["blockMinutes"], p["breakMinutes"], p["textSize"], p["showTimer"], p["showProgress"]) == (
        25, 5, "NORMAL", True, True)
    assert set(p) == {"id", "alias", "blockMinutes", "breakMinutes", "textSize", "showTimer", "showProgress",
                      "version", "hasPin"}  # nessun nome reale, nessuna diagnosi
    url = f"/v1/profiles/{PROFILE_A}"
    assert stack.api.patch(url, json={"blockMinutes": 20}, headers=h).status_code == 428
    r = stack.api.patch(url, json={"blockMinutes": 20, "textSize": "LARGE", "showTimer": False},
                        headers={**h, "If-Match": '"1"'})
    assert r.status_code == 200 and r.headers["etag"] == '"2"'
    assert (r.json()["blockMinutes"], r.json()["textSize"], r.json()["showTimer"]) == (20, "LARGE", False)
    stale = stack.api.patch(url, json={"breakMinutes": 10}, headers={**h, "If-Match": '"1"'})
    assert stale.status_code == 412 and stale.json()["currentVersion"] == 2
    same = stack.api.patch(url, json={"blockMinutes": 20}, headers={**h, "If-Match": '"2"'})
    assert same.json()["version"] == 2  # nessuna modifica, nessuna nuova versione


def test_profile_validation(stack: Stack) -> None:
    h = {**stack.login(), "If-Match": '"1"'}
    url = f"/v1/profiles/{PROFILE_A}"
    for body in ({"blockMinutes": 5}, {"blockMinutes": 90}, {"breakMinutes": 0}, {"textSize": "HUGE"},
                 {"alias": ""}, {"alias": "x" * 41}, {"diagnosis": "x"}, {"realName": "x"}):
        assert stack.api.patch(url, json=body, headers=h).status_code == 422, body
    r = stack.api.patch(url, json={"alias": "   "}, headers=h)
    assert r.status_code == 422


def test_other_household_profile_is_404(stack: Stack) -> None:
    h = stack.login("profilo-a")
    assert stack.api.get(f"/v1/profiles/{PROFILE_B}", headers=h).status_code == 404
    assert stack.api.patch(f"/v1/profiles/{PROFILE_B}", json={"blockMinutes": 30},
                           headers={**h, "If-Match": '"1"'}).status_code == 404
    assert stack.api.get(f"/v1/profiles/{PROFILE_B}/availability", headers=h).status_code == 404
    assert stack.api.put(f"/v1/profiles/{PROFILE_B}/availability", json={"slots": []},
                         headers={**h, "If-Match": '"1"'}).status_code == 404


def test_availability_starts_empty_and_is_replaced_as_a_whole(stack: Stack) -> None:
    h = stack.login()
    url = f"/v1/profiles/{PROFILE_A}/availability"
    first = stack.api.get(url, headers=h).json()
    assert first == {"profileId": PROFILE_A, "version": 1, "slots": []}  # nessuna disponibilità presunta
    assert stack.api.get(f"{url}/2026-12-14", headers=h).json()["minutes"] == 0
    slots = [
        {"weekday": 1, "start": "15:00", "end": "18:00", "kind": "AVAILABLE"},
        {"weekday": 1, "start": "16:20", "end": "16:35", "kind": "UNAVAILABLE"},
        {"weekday": 3, "start": "15:30", "end": "17:00", "kind": "AVAILABLE"},
        {"onDate": "2026-12-14", "start": "17:30", "end": "19:00", "kind": "UNAVAILABLE"},
        {"onDate": "2026-12-19", "start": "10:00", "end": "11:00", "kind": "AVAILABLE"},
    ]
    r = stack.api.put(url, json={"slots": slots}, headers={**h, "If-Match": '"1"'})
    assert r.status_code == 200 and r.json()["version"] == 2 and len(r.json()["slots"]) == 5
    eff = stack.api.get(f"{url}/2026-12-14", headers=h).json()  # lunedì con eccezione
    assert eff["intervals"] == [{"start": "15:00:00", "end": "16:20:00"}, {"start": "16:35:00", "end": "17:30:00"}]
    assert eff["minutes"] == 135
    assert stack.api.get(f"{url}/2026-12-21", headers=h).json()["minutes"] == 165  # lunedì senza eccezione
    assert stack.api.get(f"{url}/2026-12-19", headers=h).json()["minutes"] == 60  # sabato solo con eccezione
    assert stack.api.put(url, json={"slots": []}, headers={**h, "If-Match": '"1"'}).status_code == 412
    cleared = stack.api.put(url, json={"slots": []}, headers={**h, "If-Match": '"2"'})
    assert cleared.json() == {"profileId": PROFILE_A, "version": 3, "slots": []}


def test_availability_rejects_invalid_and_overlapping_slots(stack: Stack) -> None:
    h = {**stack.login(), "If-Match": '"1"'}
    url = f"/v1/profiles/{PROFILE_A}/availability"
    invalid = [
        [{"weekday": 1, "start": "16:00", "end": "15:00", "kind": "AVAILABLE"}],
        [{"weekday": 1, "start": "15:02", "end": "16:00", "kind": "AVAILABLE"}],
        [{"start": "15:00", "end": "16:00", "kind": "AVAILABLE"}],
        [{"weekday": 1, "onDate": "2026-12-14", "start": "15:00", "end": "16:00", "kind": "AVAILABLE"}],
        [{"weekday": 8, "start": "15:00", "end": "16:00", "kind": "AVAILABLE"}],
    ]
    for slots in invalid:
        r = stack.api.put(url, json={"slots": slots}, headers=h)
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED", slots
    overlap = [{"weekday": 2, "start": "15:00", "end": "16:00", "kind": "AVAILABLE"},
               {"weekday": 2, "start": "15:30", "end": "17:00", "kind": "AVAILABLE"}]
    r = stack.api.put(url, json={"slots": overlap}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "AVAILABILITY_OVERLAP" and r.json()["fields"] == [
        "slots.1.start"]
    assert stack.api.get(url, headers=h).json()["slots"] == []  # niente scritto
