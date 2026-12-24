"""CR-004 O2 · materiale e punti attesi (OR04-OR06): pagine scelte, citazioni, revisioni, pulizia, isolamento.

Il motore è quello vero di passo-ai in-process (griglia curata per il materiale sintetico, regole per il resto).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from passo_core.app import create_public_app

from .conftest import PROFILE_A, ROOT, Stack, owner_query
from .test_learning import alembic, old_stack, rows  # noqa: F401  (old_stack è una fixture)
from .test_oral import database_text
from .test_training import plan

AUG = "repubblica-augusto.pdf"
C1 = "formarono il secondo triumvirato"
PAGE3 = "coorti pretoriane"
ASK = "Aggiungi il materiale per confrontare la tua spiegazione"


class Ai:
    """passo-ai in-process, con un gancio per cambiare le cose mentre la richiesta è in corso."""

    def __init__(self, stack: Stack) -> None:
        self.stack, self.calls, self.before, self.alter = stack, [], None, None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(json.loads(request.content))
        if self.before:
            self.before()
        r = self.stack.ai.post(request.url.path, content=request.content,
                               headers={k: v for k, v in request.headers.items() if k != "host"})
        body = r.json()
        if self.alter:
            body = self.alter(body)
        return httpx.Response(r.status_code, json=body)


class Grid:
    def __init__(self, stack: Stack, db) -> None:
        self.stack, self.ai, self.h = stack, Ai(stack), stack.login()
        self.api = TestClient(create_public_app(replace(stack.settings, stt_url=""), db,
                                                ai=httpx.Client(transport=httpx.MockTransport(self.ai),
                                                                base_url="http://ai")))

    def upload(self, name: str = AUG) -> str:
        return self.stack.upload(self.h, name)["id"]

    def session(self, subject: str = "Storia", **extra) -> str:
        sid = str(uuid.uuid4())
        r = self.api.post("/v1/oral/sessions", headers=self.h, json={
            "id": sid, "profileId": PROFILE_A, "subject": subject, "mode": "LISTEN", **extra})
        assert r.status_code == 201, r.text
        return sid

    def get(self, sid: str) -> dict:
        return self.api.get(f"/v1/oral/sessions/{sid}", headers=self.h).json()

    def materials(self, sid: str, sources: list[tuple[str, list[int]]], pasted: str | None = None,
                  revision: int | None = None):
        revision = revision or self.get(sid)["revision"]
        return self.api.put(f"/v1/oral/sessions/{sid}/materials", headers=self.h, json={
            "revision": revision, "pastedText": pasted,
            "sources": [{"sourceId": s, "pages": p} for s, p in sources]})

    def propose(self, sid: str, request_id: str | None = None):
        return self.api.post(f"/v1/oral/sessions/{sid}/concepts", headers=self.h,
                             json={"requestId": request_id or str(uuid.uuid4())})

    def patch(self, sid: str, cid: str, revision: int, **body):
        return self.api.patch(f"/v1/oral/sessions/{sid}/concepts/{cid}", headers=self.h,
                              json={"revision": revision, **body})

    def add(self, sid: str, source: str, page: int, quote: str, revision: int, title: str | None = None):
        return self.api.post(f"/v1/oral/sessions/{sid}/grid/concepts", headers=self.h, json={
            "revision": revision, "sourceId": source, "pageNumber": page, "quote": quote, "title": title})

    def confirm(self, sid: str, revision: int):
        return self.api.post(f"/v1/oral/sessions/{sid}/grid/confirm", headers=self.h, json={"gridRevision": revision})

    def search(self, profile: str = PROFILE_A, subject: str = "Storia", **extra):
        return self.api.get("/v1/oral/materials", headers=self.h,
                            params={"profileId": profile, "subject": subject, **extra})

    def ready_grid(self, pages: list[int] | None = None) -> tuple[str, str, dict]:
        source, sid = self.upload(), self.session()
        assert self.materials(sid, [(source, pages or [1, 2])]).status_code == 200
        r = self.propose(sid)
        assert r.status_code == 200, r.text
        return sid, source, r.json()

    def stored(self) -> str:
        """Tutto ciò che sta nelle tabelle della prova."""
        return "".join(str(r[0]) for t in ("oral_session", "oral_source", "oral_concept") for r in owner_query(
            self.stack.owner_dsn, f"SELECT to_jsonb(t)::text FROM app.{t} t"))  # noqa: S608


@pytest.fixture
def grid(stack: Stack, db) -> Grid:
    return Grid(stack, db)


def pages_of(view: dict) -> set[int]:
    return {r["pageNumber"] for c in view["grid"]["concepts"] for r in c["refs"]}


def test_or04_two_pages_out_of_four(grid: Grid) -> None:
    sid, source, v = grid.ready_grid([1, 2])
    concepts = v["grid"]["concepts"]
    assert 3 <= len(concepts) <= 7 and v["grid"]["state"] == "DRAFT"
    assert pages_of(v) == {1, 2} and all(r["sourceId"] == source and r["available"] and r["quote"]
                                         for c in concepts for r in c["refs"])
    text = json.dumps(concepts, ensure_ascii=False)
    for absent in ("pretorian", "Ara Pacis", "Tiberio", "esercito permanente"):
        assert absent not in text, absent
    # Al motore vanno solo le due pagine scelte.
    assert [p["page_index"] for p in grid.ai.calls[0]["pages"]] == [0, 1]
    assert PAGE3 not in json.dumps(grid.ai.calls[0], ensure_ascii=False)
    assert [p["pageNumber"] for p in v["materials"][0]["pages"]] == [1, 2]
    assert (v["compareReady"], v["compareBlocked"]) == (False, "GRID_NOT_CONFIRMED")

    # Le altre due pagine: punti diversi, nessuno delle prime.
    other = grid.session()
    grid.materials(other, [(source, [3, 4])])
    v = grid.propose(other).json()
    assert pages_of(v) == {3, 4} and C1 not in json.dumps(v["grid"], ensure_ascii=False)


def test_or05_without_readable_source_only_listening(grid: Grid) -> None:
    sid = grid.session()
    v = grid.get(sid)
    assert (v["compareReady"], v["compareBlocked"]) == (False, "NO_SOURCE")
    assert v["grid"] == {"state": "NONE", "revision": 0, "reconfirm": False, "concepts": []}
    r = grid.propose(sid)
    assert r.status_code == 409 and r.json()["title"] == ASK and grid.ai.calls == []
    assert grid.confirm(sid, 1).status_code == 412

    photo, other = grid.upload("pagina-127.png"), grid.session("Fisica")
    v = grid.materials(other, [(photo, [1])]).json()
    assert v["compareBlocked"] == "NO_TEXT" and v["materials"][0]["pages"][0]["hasText"] is False
    assert grid.propose(other).status_code == 409 and grid.ai.calls == []
    # Gli appunti incollati rendono possibile il confronto.
    note = ("Nel 1643 Torricelli misurò la pressione dell'aria con il mercurio. "
            "Nel 1687 Newton pubblicò i Principia, che contengono le tre leggi del moto.")
    v = grid.materials(other, [(photo, [1])], note).json()
    assert v["compareBlocked"] == "GRID_NOT_CONFIRMED" and v["pastedText"] == note
    v = grid.propose(other).json()
    refs = [r for c in v["grid"]["concepts"] for r in c["refs"]]
    assert refs and all(r["sourceId"] == "pasted" and r["label"] == "Appunti incollati" and r["quote"] in note
                        for r in refs)


def test_or06_excluding_and_changing_the_version_need_a_new_confirmation(grid: Grid) -> None:
    sid, source, v = grid.ready_grid()
    g = v["grid"]
    v = grid.confirm(sid, g["revision"]).json()
    assert (v["grid"]["state"], v["compareReady"], v["compareBlocked"], v["grid"]["reconfirm"]) == (
        "CONFIRMED", True, None, False)
    assert grid.confirm(sid, g["revision"]).status_code == 200  # ripetuta

    first = g["concepts"][0]["id"]
    v = grid.patch(sid, first, g["revision"], excluded=True).json()
    assert (v["grid"]["state"], v["grid"]["reconfirm"], v["compareReady"], v["compareBlocked"]) == (
        "DRAFT", True, False, "GRID_NOT_CONFIRMED")
    assert grid.confirm(sid, g["revision"]).status_code == 412  # conferma di prima
    assert grid.confirm(sid, v["grid"]["revision"]).json()["compareReady"] is True

    owner_query(grid.stack.owner_dsn, "UPDATE ingest.source SET sha256 = %s WHERE id = %s RETURNING 1",
                ("b" * 64, source))
    v = grid.get(sid)
    assert (v["grid"]["state"], v["compareBlocked"], v["materials"][0]["available"]) == ("STALE", "GRID_STALE", False)
    assert not any(r["available"] for c in v["grid"]["concepts"] for r in c["refs"])
    r = grid.confirm(sid, v["grid"]["revision"])
    assert r.status_code == 409 and r.json()["code"] == "ORAL_GRID"
    # Si scelgono di nuovo le pagine della versione di oggi: griglia nuova, da confermare.
    v = grid.materials(sid, [(source, [1, 2])]).json()
    assert v["grid"]["state"] == "STALE" and v["grid"]["concepts"] == [] and v["materials"][0]["available"]
    v = grid.propose(sid).json()
    assert v["grid"]["state"] == "DRAFT" and v["grid"]["reconfirm"] and pages_of(v) <= {1, 2}
    assert grid.confirm(sid, v["grid"]["revision"]).json()["compareReady"] is True


def test_stale_revisions_and_repeats(grid: Grid) -> None:
    sid, source, v = grid.ready_grid()
    g, cid = v["grid"], v["grid"]["concepts"][0]["id"]
    v = grid.patch(sid, cid, g["revision"], title="Il mio titolo").json()
    c = v["grid"]["concepts"][0]
    assert c["title"] == "Il mio titolo" and c["edited"] and v["grid"]["revision"] == g["revision"] + 1
    assert grid.patch(sid, cid, g["revision"], title="Il mio titolo").status_code == 200  # ripetizione
    r = grid.patch(sid, cid, g["revision"], title="Altro")
    assert r.status_code == 412 and r.json()["currentRevision"] == g["revision"] + 1
    assert grid.patch(sid, "non-esiste", 1, excluded=True).status_code == 404

    session_revision = v["revision"]
    assert grid.materials(sid, [(source, [1, 2])], revision=1).status_code == 200  # stessa scelta: nulla
    assert grid.get(sid)["revision"] == session_revision
    assert grid.materials(sid, [(source, [1])], revision=1).status_code == 412
    assert grid.materials(sid, [(source, [9])]).status_code == 422
    assert grid.materials(sid, [(str(uuid.uuid4()), [1])]).status_code == 422
    v = grid.materials(sid, [(source, [1])]).json()
    assert v["grid"]["concepts"] == [] and v["grid"]["state"] == "STALE"


def test_double_send_makes_one_grid(grid: Grid) -> None:
    sid, _, v = grid.ready_grid()
    rid = str(uuid.uuid4())
    a = grid.propose(sid, rid).json()
    grid.patch(sid, a["grid"]["concepts"][0]["id"], a["grid"]["revision"], excluded=True)
    calls = len(grid.ai.calls)
    b = grid.propose(sid, rid).json()
    assert len(grid.ai.calls) == calls and b["grid"]["concepts"][0]["excluded"]
    assert owner_query(grid.stack.owner_dsn, "SELECT count(*) FROM app.oral_concept") == [(len(b["grid"]["concepts"]),)]


@pytest.mark.parametrize("event", ["source", "materials", "discard"])
def test_nothing_is_written_if_something_changes_during_the_proposal(grid: Grid, event: str) -> None:
    source, sid = grid.upload(), grid.session()
    grid.materials(sid, [(source, [1, 2])])

    def change() -> None:
        grid.ai.before = None
        if event == "source":
            assert grid.api.delete(f"/v1/sources/{source}", headers=grid.h).status_code == 204
        elif event == "materials":
            assert grid.materials(sid, [(source, [3])]).status_code == 200
        else:
            assert grid.api.post(f"/v1/oral/sessions/{sid}/discard", headers=grid.h).status_code == 204

    grid.ai.before = change
    r = grid.propose(sid)
    expected = (410, "ORAL_DISCARDED") if event == "discard" else (409, "ORAL_MATERIAL_CHANGED")
    assert (r.status_code, r.json()["code"]) == expected
    assert owner_query(grid.stack.owner_dsn, "SELECT count(*) FROM app.oral_concept") == [(0,)]
    assert C1 not in grid.stored()


@pytest.mark.parametrize("fault", ["quote", "down"])
def test_a_bad_answer_writes_nothing(grid: Grid, fault: str) -> None:
    source, sid = grid.upload(), grid.session()
    grid.materials(sid, [(source, [1])])

    def alter(body: dict) -> dict:
        if fault == "down":
            return {}
        body["output"]["concepts"][0]["refs"][0]["quote"] = "Augusto inventò il telefono."
        return body

    grid.ai.alter = alter
    r = grid.propose(sid)
    assert r.status_code == 503 and r.json()["code"] == "ORAL_GRID_UNAVAILABLE"
    assert grid.get(sid)["grid"]["concepts"] == []


def test_add_a_point_from_a_sentence_of_the_page(grid: Grid) -> None:
    source, sid = grid.upload(), grid.session()
    grid.materials(sid, [(source, [1])])
    quote = "Nel 42 a.C. a Filippi le forze di Antonio e Ottaviano sconfissero Bruto e Cassio."
    assert grid.add(sid, source, 1, "Una frase che non c'è.", 0).status_code == 422
    assert grid.add(sid, source, 3, "Augusto morì nel 14 d.C.", 0).status_code == 422  # pagina non scelta
    v = grid.add(sid, source, 1, quote, 0, "Filippi").json()
    [c] = v["grid"]["concepts"]
    assert (c["origin"], c["title"], c["idea"], c["refs"][0]["quote"]) == ("STUDENT", "Filippi", quote, quote)
    assert v["grid"]["state"] == "DRAFT"
    assert len(grid.add(sid, source, 1, quote, 0).json()["grid"]["concepts"]) == 1  # doppio invio
    v = grid.propose(sid).json()
    for i, q in enumerate(["Nel 43 a.C.", "Ottaviano, Antonio", "secondo triumvirato", "a Filippi", "Bruto e Cassio",
                           "le forze di", "Lepido formarono"]):
        r = grid.add(sid, source, 1, q, v["grid"]["revision"])
        if r.status_code != 201:
            break
        v = r.json()
    assert r.status_code == 409 and len(v["grid"]["concepts"]) == 7, i


def test_deleting_the_source_removes_its_quotes(grid: Grid) -> None:
    sid, source, v = grid.ready_grid()
    g = v["grid"]
    grid.confirm(sid, g["revision"])
    impact = grid.api.delete(f"/v1/sources/{source}?dryRun=true", headers=grid.h).json()
    assert impact["oralQuotesRemoved"] == len(g["concepts"]) and C1 in grid.stored()
    assert grid.api.delete(f"/v1/sources/{source}", headers=grid.h).status_code == 204
    assert C1 not in database_text(grid.stack.owner_dsn) and "Bruto e Cassio" not in grid.stored()
    v = grid.get(sid)
    assert (v["grid"]["state"], v["compareBlocked"]) == ("STALE", "GRID_STALE")
    assert [c["title"] for c in v["grid"]["concepts"]] == [c["title"] for c in g["concepts"]]
    assert all(c["idea"] == "" and not any(r["available"] or r["quote"] for r in c["refs"])
               for c in v["grid"]["concepts"])


@pytest.mark.parametrize("end", ["finish", "keep", "discard", "expire", "erase"])
def test_quotes_and_pasted_text_leave_with_the_texts(grid: Grid, end: str) -> None:
    source, sid = grid.upload(), grid.session()
    grid.materials(sid, [(source, [1, 2])], "APPUNTOCANARINO9 sulla pace di Augusto a Roma.")
    g = grid.propose(sid).json()["grid"]
    assert C1 in grid.stored()
    base = f"/v1/oral/sessions/{sid}"
    if end in ("finish", "keep"):
        v = grid.api.post(f"{base}/finish", headers=grid.h, json={"keepText": end == "keep"}).json()
    if end == "keep":
        assert C1 in grid.stored() and v["pastedText"]
        owner_query(grid.stack.owner_dsn, "UPDATE app.oral_session SET keep_until = now() - interval '1 s' RETURNING 1")
        v = grid.get(sid)
    if end == "discard":
        assert grid.api.post(f"{base}/discard", headers=grid.h).status_code == 204
    if end == "expire":
        owner_query(grid.stack.owner_dsn, "UPDATE app.oral_session SET expires_at = now() - interval '1 s' RETURNING 1")
        assert grid.api.get(base, headers=grid.h).status_code == 410
    if end == "erase":
        from .test_documents import fresh

        assert grid.api.post("/v1/household/erase", headers=fresh(), json={"confirm": "ELIMINA"}).status_code == 200
    stored = grid.stored()
    assert C1 not in stored and "APPUNTOCANARINO9" not in stored
    if end in ("finish", "keep"):  # restano i riferimenti minimi: titolo, pagina, versione
        first = v["grid"]["concepts"][0]
        assert first["title"] == g["concepts"][0]["title"] and first["idea"] == "" and v["pastedText"] is None
        assert first["refs"][0]["quote"] is None and first["refs"][0]["pageNumber"] in (1, 2)
    else:
        assert owner_query(grid.stack.owner_dsn,
                           "SELECT (SELECT count(*) FROM app.oral_concept), (SELECT count(*) FROM app.oral_source)"
                           ) == [(0, 0)]


def test_suggestions_only_with_a_reliable_link(grid: Grid) -> None:
    source, physics = grid.upload(), grid.upload("scheda-dinamica.pdf")
    found = grid.search().json()
    assert found["suggested"] == []  # nessun legame: sceglie lo studente
    assert {s["sourceId"]: s["sameSubject"] for s in found["sources"]} == {source: True, physics: False}
    assert found["sources"][0]["sourceId"] == source
    assert [p["hasText"] for p in found["sources"][0]["pages"]] == [True] * 4

    grid.materials(grid.session(), [(source, [2, 3])])
    assert grid.search().json()["suggested"] == [
        {"sourceId": source, "pages": [2, 3], "reason": "SAME_SUBJECT_LAST_USED"}]
    assert grid.search(subject="Fisica").json()["suggested"] == []
    assert grid.search(subject="Latino").json()["suggested"] == []

    active = plan(grid.stack, grid.h, ("Fisica", 5))
    work = next(b for b in active["blocks"] if b["type"] == "WORK")
    link = {"planId": active["id"], "blockSeq": work["seq"]}
    assert grid.search(subject="Fisica", **link).json()["suggested"] == []
    owner_query(grid.stack.owner_dsn, "UPDATE app.commitment SET pages_from = 126, pages_to = 126 RETURNING 1")
    assert grid.search(subject="Fisica", **link).json()["suggested"] == [
        {"sourceId": physics, "pages": [2], "reason": "COMMITMENT_PAGES"}]
    # Il blocco è di Fisica: per Storia non collega nulla.
    assert [s["sourceId"] for s in grid.search(**link).json()["suggested"]] == [source]
    sid = grid.session("Fisica", **link)
    grid.materials(sid, [(physics, [1])])
    assert grid.search(subject="Fisica", **link).json()["suggested"][0] == {
        "sourceId": physics, "pages": [1], "reason": "PLAN_SESSION"}
    assert grid.search(planId=str(uuid.uuid4()), blockSeq=1).status_code == 404


def test_another_household_sees_no_material(grid: Grid) -> None:
    sid, source, v = grid.ready_grid()
    other = grid.stack.login("profilo-b")
    me = grid.api.get("/v1/me", headers=other).json()["profiles"][0]["id"]
    found = grid.api.get("/v1/oral/materials", headers=other, params={"profileId": me, "subject": "Storia"}).json()
    assert found == {"suggested": [], "sources": []}
    assert grid.api.get("/v1/oral/materials", headers=other,
                        params={"profileId": PROFILE_A, "subject": "Storia"}).status_code == 404
    mine = str(uuid.uuid4())
    grid.api.post("/v1/oral/sessions", headers=other,
                  json={"id": mine, "profileId": me, "subject": "Storia", "mode": "LISTEN"})
    r = grid.api.put(f"/v1/oral/sessions/{mine}/materials", headers=other,
                     json={"revision": 1, "sources": [{"sourceId": source, "pages": [1]}]})
    assert r.status_code == 422
    r = grid.api.put(f"/v1/oral/sessions/{sid}/materials", headers=other, json={"revision": 1, "sources": []})
    assert r.status_code == 404
    assert grid.api.post(f"/v1/oral/sessions/{sid}/grid/confirm", headers=other,
                         json={"gridRevision": v["grid"]["revision"]}).status_code == 404


def test_no_source_text_in_logs(grid: Grid, all_logs) -> None:
    sid, source, v = grid.ready_grid()
    grid.materials(sid, [(source, [1])], "APPUNTOCANARINO9 sulla pace.")
    grid.propose(sid)
    grid.add(sid, source, 1, "frase CANARINOFALSO inesistente", 3)
    assert all_logs.records and "triumvirato" not in all_logs.text and "CANARINO" not in all_logs.text


def test_migration_0020_and_rollback(old_stack: Stack) -> None:  # noqa: F811
    stack, dsn = old_stack, old_stack.owner_dsn
    alembic(dsn, "upgrade", "0019_oral")
    h = stack.login()
    db = stack.api.app.state.db
    api = TestClient(create_public_app(replace(stack.settings, stt_url="http://stt"), db, ai=stack.ai))
    sid, tid = str(uuid.uuid4()), str(uuid.uuid4())

    def o1() -> None:
        body = {"id": sid, "profileId": PROFILE_A, "subject": "Storia", "mode": "LISTEN"}
        assert api.post("/v1/oral/sessions", headers=h, json=body).status_code in (200, 201)

    # Codice nuovo, database alla 0019: la O1 resta com'è, la griglia non c'è.
    o1()
    assert api.get("/v1/oral/config", headers=h).json()["materials"] is False
    v = api.post(f"/v1/oral/sessions/{sid}/turns", headers=h, json={"id": tid}).json()
    assert v["grid"] is None and v["materials"] == [] and v["compareBlocked"] is None
    assert api.put(f"/v1/oral/turns/{tid}/text", headers=h, json={"revision": 1, "manual": "x"}).status_code == 200
    assert api.get("/v1/oral/materials", headers=h,
                   params={"profileId": PROFILE_A, "subject": "Storia"}).status_code == 404
    assert api.post(f"/v1/oral/sessions/{sid}/concepts", headers=h,
                    json={"requestId": str(uuid.uuid4())}).status_code == 404
    up = stack.upload(h, "appunti-storia.pdf")
    assert api.delete(f"/v1/sources/{up['id']}", headers=h).status_code == 204
    before = rows(dsn)

    def unchanged() -> bool:
        now = rows(dsn)
        return {k: now[k] for k in before} == before

    alembic(dsn, "upgrade", "head")
    assert unchanged()
    assert api.get("/v1/oral/config", headers=h).json()["materials"] is True
    assert api.get(f"/v1/oral/sessions/{sid}", headers=h).json()["grid"]["state"] == "NONE"
    alembic(dsn, "downgrade", "0019_oral")
    assert unchanged()
    erase = owner_query(dsn, "SELECT pg_get_functiondef('app.erase_household_data'::regproc)")[0][0]
    assert "oral_session" in erase and "oral_concept" not in erase
    o1()
    assert api.post(f"/v1/oral/sessions/{sid}/discard", headers=h).status_code == 204
    alembic(dsn, "upgrade", "head")
    assert (ROOT / "db" / "migrations" / "sql" / "0020_oral_concepts.down.sql").exists()
