"""CR-004 O7 · mappa di ripasso (OR19-OR21): collegamenti sostenuti dalle fonti, mappa come strumento consentito,
niente aiuto, isolamento, pulizia e migrazione."""

# ruff: noqa: F811  (le fixture importate hanno il nome del parametro)
from __future__ import annotations

import uuid
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from passo_core.app import create_public_app

from .conftest import PROFILE_A, Stack, owner_query
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_oral_compare import AZIO, C1, Compare, cmp  # noqa: F401  (cmp è una fixture)
from .test_oral_materials import Ai


def settings(cmp: Compare, allowed: bool) -> None:
    r = cmp.api.put(f"/v1/profiles/{PROFILE_A}/oral-settings", headers=cmp.h, json={"mapAllowed": allowed})
    assert r.status_code == 200, r.text


def use(cmp: Compare, sid: str):
    return cmp.api.post(f"/v1/oral/sessions/{sid}/tools", headers=cmp.h, json={"tool": "MAPPA"})


def coaching(cmp: Compare) -> str:
    """«Aiutami a ripetere» con le pagine 1 e 2 e i punti confermati, senza risposte."""
    sid = str(uuid.uuid4())
    r = cmp.api.post("/v1/oral/sessions", headers=cmp.h,
                     json={"id": sid, "profileId": PROFILE_A, "subject": "Storia", "mode": "COACH"})
    assert r.status_code == 201, r.text
    source = cmp.upload()
    assert cmp.materials(sid, [(source, [1, 2])]).status_code == 200
    v = cmp.propose(sid).json()
    assert cmp.confirm(sid, v["grid"]["revision"]).status_code == 200
    return sid


def pairs(view: dict) -> set[tuple[str, str]]:
    return {(x["fromId"], x["toId"]) for x in view["mapLinks"]}


def test_or19_links_only_with_support_and_only_while_the_sentences_exist(cmp: Compare) -> None:
    sid = cmp.prepared(C1)
    v = cmp.get(sid)
    assert pairs(v) == {("aug-triumvirato", "aug-filippi"), ("aug-azio", "aug-titolo")}
    by = {(x["fromId"], x["toId"]): x["names"] for x in v["mapLinks"]}
    assert by[("aug-triumvirato", "aug-filippi")] == ["Ottaviano", "Antonio"]
    assert by[("aug-azio", "aug-titolo")] == ["Ottaviano"]
    # Un punto escluso non ha collegamenti; con i punti da riconfermare non si disegna niente.
    r = cmp.patch(sid, "aug-filippi", v["grid"]["revision"], excluded=True)
    assert r.status_code == 200 and r.json()["mapLinks"] == []
    done = cmp.confirm(sid, r.json()["grid"]["revision"]).json()
    assert pairs(done) == {("aug-azio", "aug-titolo")}
    # Chiusa senza conservare il testo: le frasi non ci sono più, quindi nessun collegamento verificabile.
    r = cmp.api.post(f"/v1/oral/sessions/{sid}/finish", headers=cmp.h, json={"keepText": False})
    assert r.status_code == 200 and r.json()["mapLinks"] == []


def test_or21_the_map_is_a_tool_not_a_help(cmp: Compare) -> None:
    sid = coaching(cmp)
    assert use(cmp, sid).status_code == 409  # non è tra i suoi strumenti
    settings(cmp, True)
    assert cmp.api.get(f"/v1/profiles/{PROFILE_A}/oral-settings", headers=cmp.h).json() == {"mapAllowed": True}
    first = use(cmp, sid)
    assert first.status_code == 200 and first.json()["tools"] == ["MAPPA"]
    again = use(cmp, sid)
    assert again.status_code == 200 and again.json()["revision"] == first.json()["revision"]
    assert owner_query(cmp.stack.owner_dsn, "SELECT tools FROM app.oral_session WHERE id = %s", (sid,))[0][0] == ["MAPPA"]
    results = cmp.results(sid, f"{C1} {AZIO}")
    assert results["aug-azio"]["autonomy"] == "ALLOWED_TOOLS"
    assert results["aug-filippi"]["autonomy"] is None  # non ne ha parlato
    assert cmp.api.get(f"/v1/oral/sessions/{sid}", headers=cmp.h).json()["hints"] == []
    # Dopo aver iniziato non si usa più come strumento, e la chiusura conserva «con lo strumento».
    kept = cmp.api.post(f"/v1/oral/sessions/{sid}/finish", headers=cmp.h,
                        json={"keepText": False, "keepResults": ["aug-azio"]}).json()
    assert kept["outcomes"][0]["autonomy"] == "ALLOWED_TOOLS" and kept["tools"] == ["MAPPA"]


def test_tool_only_before_starting_in_coach(cmp: Compare) -> None:
    settings(cmp, True)
    listening = cmp.prepared()
    assert use(cmp, listening).status_code == 409
    sid = coaching(cmp)
    cmp.say(sid, C1)
    assert use(cmp, sid).status_code == 409
    assert cmp.results(sid)["aug-triumvirato"]["autonomy"] == "ALONE"


def test_erase_removes_the_preference(cmp: Compare) -> None:
    from .test_documents import fresh

    settings(cmp, True)
    assert cmp.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "ELIMINA"}).status_code == 200
    assert owner_query(cmp.stack.owner_dsn, "SELECT count(*) FROM app.oral_pref")[0][0] == 0


def test_migration_0024_and_rollback(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0023_oral_questions")
    h, db = stack.login(), stack.api.app.state.db
    api = TestClient(create_public_app(replace(stack.settings, stt_url=""), db,
                                       ai=httpx.Client(transport=httpx.MockTransport(Ai(stack)), base_url="http://ai")))
    sid = str(uuid.uuid4())

    def config() -> dict:
        return api.get("/v1/oral/config", headers=h).json()

    def off() -> None:
        assert config()["mapTool"] is False and config()["modes"] == ["LISTEN", "COACH", "ASK"]
        path = f"/v1/profiles/{PROFILE_A}/oral-settings"
        assert api.get(path, headers=h).status_code == 404
        assert api.put(path, headers=h, json={"mapAllowed": True}).status_code == 404
        assert api.post(f"/v1/oral/sessions/{sid}/tools", headers=h, json={"tool": "MAPPA"}).status_code == 404
        v = api.get(f"/v1/oral/sessions/{sid}", headers=h)
        assert v.status_code == 200 and v.json()["tools"] == [] and v.json()["mapLinks"] == []

    assert api.post("/v1/oral/sessions", headers=h,
                    json={"id": sid, "profileId": PROFILE_A, "subject": "Storia", "mode": "COACH"}).status_code == 201
    off()
    before = rows(dsn)
    alembic(dsn, "upgrade", "head")
    now = rows(dsn)
    assert {k: now[k] for k in before} == before and config()["mapTool"] is True
    assert api.put(f"/v1/profiles/{PROFILE_A}/oral-settings", headers=h, json={"mapAllowed": True}).status_code == 200
    alembic(dsn, "downgrade", "0023_oral_questions")
    off()
    erase = owner_query(dsn, "SELECT pg_get_functiondef('app.erase_household_data'::regproc)")[0][0]
    assert "oral_hint" in erase and "oral_pref" not in erase
    alembic(dsn, "upgrade", "head")
    assert config()["mapTool"] is True
