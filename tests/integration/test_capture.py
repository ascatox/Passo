"""CR-001 · aggiungere i compiti in linguaggio naturale (acquisizione conversazionale).

Modello: replay di synthetic/capture (frasi sintetiche con risposta scritta a mano). Questi test verificano il core:
date, correzioni, domande, duplicati, spostamenti, conferma unica, idempotenza e isolamento. Non dimostrano la
comprensione generale del linguaggio, che richiede il fornitore reale (vedi docs/Rapporto_CR-001.md).

Istante di riferimento degli esempi della CR: lunedì 14 dicembre 2026, ore 14:30, Europe/Rome.
"""

from __future__ import annotations

from dataclasses import replace

import psycopg
import pytest

from passo_core import capture as capture_mod
from passo_core.errors import ApiError

from .conftest import SERVICE_TOKEN, Stack, new_key

REF = "2026-12-14T14:30:00+01:00"
CASO_A = ("Domani ho matematica esercizi 315, 321 e 326 pagina 801, mercoledì verifica di fisica sulla dinamica e "
          "venerdì interrogazione di storia su Augusto.")
CASO_B = ("Fisica. Martedì 15 dicembre verifica sui tre principi della dinamica. Ripassare le pagine 125–148. "
          "Per gli esercizi 31 e 32 vi comunicherò la scadenza.")


def start(stack: Stack, h: dict, text: str, ref: str | None = REF) -> dict:
    body = {"text": text} | ({"referenceAt": ref} if ref else {})
    r = stack.api.post("/v1/captures", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def say(stack: Stack, h: dict, cap: dict, text: str) -> dict:
    r = stack.api.post(f"/v1/captures/{cap['id']}/messages", json={"revision": cap["revision"], "text": text},
                       headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def reply(stack: Stack, h: dict, cap: dict, choice: str) -> dict:
    q = cap["question"]
    r = stack.api.post(f"/v1/captures/{cap['id']}/answer", headers=h,
                       json={"revision": cap["revision"], "questionId": q["id"], "choice": choice})
    assert r.status_code == 200, r.text
    return r.json()


def confirm(stack: Stack, h: dict, cap: dict, selected: list[str] | None = None, key: str | None = None):
    body = {"revision": cap["revision"], "selectedIds": cap["selectedIds"] if selected is None else selected}
    return stack.api.post(f"/v1/captures/{cap['id']}/confirm", json=body,
                          headers={**h, "Idempotency-Key": key or new_key()})


def rows(cap: dict) -> list[tuple]:
    return [(i["action"], i["state"], i["subject"], i["title"], (i["due"] or {}).get("date") or
             (i["due"] or {}).get("kind")) for i in cap["items"]]


def agenda(stack: Stack, h: dict) -> dict:
    return stack.api.get("/v1/agenda", headers=h).json()


def owner_exec(stack: Stack, sql: str, params: tuple = ()) -> None:
    with psycopg.connect(stack.owner_dsn, autocommit=True) as conn:
        conn.execute(sql, params)


def calls(stack: Stack) -> int:
    return stack.ai.get("/internal/v1/stats", headers={"X-Passo-Service-Token": SERVICE_TOKEN}).json()["capture_calls"]


def test_at01_three_tasks_one_confirmation(stack: Stack) -> None:
    """AT01: tre righe corrette dal solo messaggio, nessun campo da compilare, una conferma, tre impegni."""
    h = stack.login()
    cap = start(stack, h, CASO_A)
    assert cap["state"] == "REVIEW" and cap["question"] is None
    assert rows(cap) == [
        ("CREATE", "READY", "Matematica", "Esercizi 315, 321 e 326", "2026-12-15"),
        ("CREATE", "READY", "Fisica", "Verifica sulla dinamica", "2026-12-16"),
        ("CREATE", "READY", "Storia", "Interrogazione su Augusto", "2026-12-18"),
    ]
    first = cap["items"][0]
    assert first["pages"] == {"from": 801, "to": 801} and first["exercises"] == ["315", "321", "326"]
    assert cap["items"][2]["oral"] is True and cap["items"][1]["oral"] is False
    assert len(cap["selectedIds"]) == 3
    assert agenda(stack, h)["items"] == []  # nessuna scrittura prima della conferma

    done = confirm(stack, h, cap)
    assert done.status_code == 200, done.text
    out = done.json()
    assert out["state"] == "APPLIED"
    assert out["outcome"] | {"commitmentIds": []} == {"created": 3, "completed": 0, "moved": 0, "linked": 0, "duplicates": 0,
                                                      "deferred": 0, "commitmentIds": []}
    items = agenda(stack, h)["items"]  # dopo «ricarica»: nuova lettura
    assert [(i["commitment"]["subject"], i["commitment"]["due"]["date"]) for i in items] == [
        ("Matematica", "2026-12-15"), ("Fisica", "2026-12-16"), ("Storia", "2026-12-18")]
    # La verifica ha la sua preparazione come ogni impegno confermato (RF03).
    assert items[1]["preparation"]["deadline"] == "2026-12-15"
    # ACQ11: l'esito resta consultabile dopo ricarica.
    recent = stack.api.get("/v1/captures?state=APPLIED", headers=h).json()
    assert recent[0]["id"] == cap["id"] and recent[0]["outcome"]["created"] == 3


def test_at02_missing_due_stays_to_clarify(stack: Stack) -> None:
    """AT02: un impegno e una bozza UNKNOWN; nessuna domanda bloccante, la data della verifica non si propaga."""
    h = stack.login()
    cap = start(stack, h, CASO_B)
    assert cap["question"] is None
    assert rows(cap) == [
        ("CREATE", "READY", "Fisica", "Verifica sui tre principi della dinamica", "2026-12-15"),
        ("CREATE", "NEEDS_CLARIFICATION", "Fisica", "Esercizi 31 e 32", "UNKNOWN"),
    ]
    assert cap["items"][1]["reasons"] == ["DUE_UNKNOWN"] and cap["items"][0]["pages"] == {"from": 125, "to": 148}
    assert cap["selectedIds"] == ["p1"]
    out = confirm(stack, h, cap).json()
    assert out["outcome"]["created"] == 1 and out["outcome"]["deferred"] == 1
    a = agenda(stack, h)
    assert [i["commitment"]["title"] for i in a["items"]] == ["Verifica sui tre principi della dinamica"]
    assert [(d["fields"]["title"], d["fields"]["due"]) for d in a["toClarify"]] == [("Esercizi 31 e 32",
                                                                                     {"kind": "UNKNOWN"})]
    assert a["toClarify"][0]["origin"] == "CAPTURE"


def test_at03_correction_changes_only_one_row(stack: Stack) -> None:
    """AT03: «Anzi, storia è giovedì» cambia solo la terza riga; le correzioni manuali precedenti restano."""
    h = stack.login()
    cap = start(stack, h, CASO_A)
    p = stack.api.patch(f"/v1/captures/{cap['id']}/items/p2", headers=h,
                        json={"revision": cap["revision"], "title": "Verifica sui principi della dinamica"})
    assert p.status_code == 200, p.text
    cap = p.json()
    before = calls(stack)
    cap2 = say(stack, h, cap, "Anzi, storia è giovedì")
    assert calls(stack) == before + 1 and cap2["revision"] == cap["revision"] + 1
    assert rows(cap2) == [
        ("CREATE", "READY", "Matematica", "Esercizi 315, 321 e 326", "2026-12-15"),
        ("CREATE", "READY", "Fisica", "Verifica sui principi della dinamica", "2026-12-16"),
        ("CREATE", "READY", "Storia", "Interrogazione su Augusto", "2026-12-17"),
    ]
    assert cap2["items"][2]["provenance"]["due"] == "USER" and cap2["items"][1]["provenance"]["title"] == "USER"
    assert [m["status"] for m in cap2["messages"]] == ["DONE", "DONE"]
    out = confirm(stack, h, cap2).json()
    assert out["outcome"]["created"] == 3
    assert len(agenda(stack, h)["items"]) == 3


def test_at13_completes_existing_draft(stack: Stack) -> None:
    """AT13: «Gli esercizi 31 e 32 sono per venerdì» completa la bozza esistente, senza seconda copia."""
    h = stack.login()
    confirm(stack, h, start(stack, h, CASO_B))
    draft = agenda(stack, h)["toClarify"][0]
    cap = start(stack, h, "Gli esercizi 31 e 32 sono per venerdì")
    assert rows(cap) == [("COMPLETE", "READY", "Fisica", "Esercizi 31 e 32", "2026-12-18")]
    item = cap["items"][0]
    assert item["target"]["type"] == "DRAFT" and item["target"]["id"] == draft["id"]
    assert item["target"]["due"] == {"kind": "UNKNOWN"} and item["selected"] is True
    out = confirm(stack, h, cap).json()
    assert out["outcome"]["completed"] == 1 and out["outcome"]["created"] == 0
    a = agenda(stack, h)
    assert a["toClarify"] == []
    ex = [i["commitment"] for i in a["items"] if i["commitment"]["title"] == "Esercizi 31 e 32"]
    assert len(ex) == 1 and ex[0]["draftId"] == draft["id"] and ex[0]["due"]["date"] == "2026-12-18"


def test_at04_duplicates_and_repeat_import(stack: Stack) -> None:
    """AT04 (solo testo): righe già presenti escluse dal conteggio; ripetendo l'invio nessun nuovo impegno."""
    h = stack.login()
    confirm(stack, h, start(stack, h, CASO_A))
    again = start(stack, h, CASO_A)
    assert [i["state"] for i in again["items"]] == ["DUPLICATE"] * 3
    assert again["selectedIds"] == [] and again["items"][0]["duplicateOf"].startswith("Già in agenda: Matematica")
    out = confirm(stack, h, again, []).json()
    assert out["outcome"]["created"] == 0 and out["outcome"]["duplicates"] == 3
    assert len(agenda(stack, h)["items"]) == 3
    # Righe ripetute nello stesso messaggio successivo: già nella proposta.
    cap = start(stack, h, CASO_B)
    cap = say(stack, h, cap, CASO_B)
    states = [i["state"] for i in cap["items"]]
    assert states.count("DUPLICATE") == 2 and len(cap["selectedIds"]) == 1


def test_at05_move_one_and_two_candidates(stack: Stack) -> None:
    """AT05: con una verifica compatibile, prima/dopo e conferma esplicita; con due, una domanda prima."""
    h = stack.login()
    confirm(stack, h, start(stack, h, "Martedì verifica di chimica sull'atomo"))
    c = agenda(stack, h)["items"][0]["commitment"]
    pid = stack.api.get("/v1/me", headers=h).json()["profiles"][0]["id"]

    def candidate_version() -> int:
        day = stack.api.get(f"/v1/profiles/{pid}/plans/2026-12-14", headers=h).json()
        return next(x["version"] for x in day["candidates"] if x["commitmentId"] == c["id"])

    before = candidate_version()
    cap = start(stack, h, "La prof ha spostato la verifica di chimica a giovedì.")
    assert rows(cap) == [("MOVE", "READY", "Chimica", "Verifica sull'atomo", "2026-12-17")]
    move = cap["items"][0]
    assert move["target"]["due"]["date"] == "2026-12-15" and move["selected"] is False
    assert cap["selectedIds"] == []  # spostamento deselezionato finché non lo si sceglie
    out = confirm(stack, h, cap, ["p1"]).json()
    assert out["outcome"]["moved"] == 1
    moved = agenda(stack, h)["items"][0]
    assert moved["commitment"]["id"] == c["id"] and moved["commitment"]["due"]["date"] == "2026-12-17"
    assert moved["preparation"]["deadline"] == "2026-12-16"
    # Piano UX I1: la versione del candidato cambia, una scelta di piano salvata prima non vale più.
    assert candidate_version() > before

    confirm(stack, h, start(stack, h, "Venerdì verifica di chimica sui legami"))
    cap = start(stack, h, "La prof ha spostato la verifica di chimica a giovedì.")
    assert cap["items"] == [] and cap["question"]["kind"] == "MOVE_TARGET"
    assert cap["question"]["text"] == "Quale verifica di chimica?"
    assert {ch["label"] for ch in cap["question"]["choices"]} == {"Verifica sull'atomo", "Verifica sui legami"}
    legami = next(ch for ch in cap["question"]["choices"] if ch["label"] == "Verifica sui legami")
    assert legami["detail"] == "ven 18 dic"
    cap = reply(stack, h, cap, legami["id"])
    assert rows(cap) == [("MOVE", "READY", "Chimica", "Verifica sui legami", "2026-12-17")]


def test_move_without_candidate_asks_to_create(stack: Stack) -> None:
    h = stack.login()
    cap = start(stack, h, "La prof ha spostato la verifica di chimica a giovedì.")
    assert cap["question"]["kind"] == "MOVE_CREATE"
    cap = reply(stack, h, cap, "create")
    assert rows(cap) == [("CREATE", "READY", "Chimica", "Verifica di chimica", "2026-12-17")]


def test_at15_new_and_move_in_one_message(stack: Stack) -> None:
    """AT15: spostamento inizialmente deselezionato; scelto, una conferma per entrambe le operazioni."""
    h = stack.login()
    confirm(stack, h, start(stack, h, "Martedì verifica di chimica sull'atomo"))
    cap = start(stack, h, "Mercoledì verifica di inglese e la prof ha spostato la verifica di chimica a giovedì")
    assert sorted(rows(cap)) == sorted([("CREATE", "READY", "Inglese", "Verifica di inglese", "2026-12-16"),
                                        ("MOVE", "READY", "Chimica", "Verifica sull'atomo", "2026-12-17")])
    new_id = next(i["id"] for i in cap["items"] if i["action"] == "CREATE")
    move_id = next(i["id"] for i in cap["items"] if i["action"] == "MOVE")
    assert cap["selectedIds"] == [new_id]
    out = confirm(stack, h, cap, [new_id, move_id]).json()
    assert (out["outcome"]["created"], out["outcome"]["moved"]) == (1, 1)


def test_at09_double_click_lost_response_and_stale(stack: Stack) -> None:
    """AT09: stesso esito una sola volta; stessa chiave e selezione diversa = conflitto; proposta superata = 409."""
    h = stack.login()
    cap = start(stack, h, CASO_A)
    key = new_key()
    first = confirm(stack, h, cap, key=key)
    again = confirm(stack, h, cap, key=key)  # risposta persa: retry identico
    assert first.status_code == again.status_code == 200 and first.json() == again.json()
    assert len(agenda(stack, h)["items"]) == 3
    other = confirm(stack, h, cap, ["p1"], key=key)
    assert other.status_code == 409 and other.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    late = confirm(stack, h, cap)  # nuova chiave su proposta già applicata
    assert late.status_code == 409 and late.json()["code"] == "CAPTURE_CLOSED"
    assert len(agenda(stack, h)["items"]) == 3

    # Modifica concorrente da un'altra scheda: la revisione vecchia non scrive nulla.
    cap = start(stack, h, CASO_B)
    stack.api.patch(f"/v1/captures/{cap['id']}/items/p1", headers=h,
                    json={"revision": cap["revision"], "title": "Verifica di dinamica"})
    stale = confirm(stack, h, cap)
    assert stale.status_code == 409 and stale.json()["code"] == "CAPTURE_STALE"
    assert stale.json()["currentRevision"] == cap["revision"] + 1
    assert len(agenda(stack, h)["items"]) == 3


def test_stale_target_version_rolls_back_everything(stack: Stack) -> None:
    """Zero scritture parziali: se l'impegno da spostare è cambiato, nemmeno la nuova attività viene salvata."""
    h = stack.login()
    confirm(stack, h, start(stack, h, "Martedì verifica di chimica sull'atomo"))
    cap = start(stack, h, "Mercoledì verifica di inglese e la prof ha spostato la verifica di chimica a giovedì")
    c = agenda(stack, h)["items"][0]["commitment"]
    owner_exec(stack, "UPDATE app.commitment SET version = version + 1 WHERE id = %s", (c["id"],))
    r = confirm(stack, h, cap, [i["id"] for i in cap["items"]])
    assert r.status_code == 409 and r.json()["code"] == "CAPTURE_STALE"
    assert [i["commitment"]["subject"] for i in agenda(stack, h)["items"]] == ["Chimica"]
    assert stack.api.get(f"/v1/captures/{cap['id']}", headers=h).json()["state"] == "REVIEW"


def test_at10_relative_and_none(stack: Stack) -> None:
    """AT10 (messaggi diretti): «domani» = giorno dopo l'invio; «senza scadenza» = NONE, salvabile."""
    h = stack.login()
    cap = start(stack, h, "domani interrogazione di inglese")
    assert rows(cap) == [("CREATE", "READY", "Inglese", "Interrogazione di inglese", "2026-12-15")]
    assert cap["items"][0]["provenance"]["due"] == "INFERENCE"
    cap = start(stack, h, "ricerca di geografia sui fiumi italiani, senza scadenza")
    assert rows(cap) == [("CREATE", "READY", "Geografia", "Ricerca sui fiumi italiani", "NONE")]
    # Senza istante di prova vale l'ora del server: «domani» è il giorno dopo oggi a Roma.
    real = start(stack, h, "domani interrogazione di inglese", ref=None)
    assert real["items"][0]["due"]["kind"] == "KNOWN" and real["items"][0]["due"]["date"] > "2026-12-15"


def test_past_date_asks_and_later_defers(stack: Stack) -> None:
    """Una data passata richiede verifica: la riga aspetta una risposta, le altre restano salvabili."""
    h = stack.login()
    cap = start(stack, h, CASO_B, ref="2026-12-21T09:00:00+01:00")
    assert cap["question"]["kind"] == "PAST_DATE" and cap["items"][0]["state"] == "QUESTION"
    assert cap["selectedIds"] == []
    later = reply(stack, h, cap, "LATER")
    assert later["question"] is None and later["items"][0]["state"] == "NEEDS_CLARIFICATION"
    cap = start(stack, h, CASO_B, ref="2026-12-21T09:00:00+01:00")
    kept = reply(stack, h, cap, "keep")
    assert kept["items"][0]["state"] == "READY" and kept["selectedIds"] == ["p1"]


def test_acq06_ambiguous_reference_asks_first(stack: Stack) -> None:
    """ACQ06: «quella di venerdì» con due righe di venerdì: prima una domanda, nessun dato sostituito."""
    h = stack.login()
    cap = start(stack, h, "Venerdì esercizi 7 e 8 di matematica e verifica di scienze")
    cap = say(stack, h, cap, "quella di venerdì è giovedì")
    assert [i["due"]["date"] for i in cap["items"]] == ["2026-12-18", "2026-12-18"]
    q = cap["question"]
    assert q["kind"] == "CORRECTION_TARGET" and len(q["choices"]) == 2
    scienze = next(c for c in q["choices"] if c["label"].startswith("Scienze"))
    cap = reply(stack, h, cap, scienze["id"])
    assert sorted(rows(cap), key=lambda r: r[2]) == [
        ("CREATE", "READY", "Matematica", "Esercizi 7 e 8", "2026-12-18"),
        ("CREATE", "READY", "Scienze", "Verifica di scienze", "2026-12-17")]


def test_at16_five_tasks_and_instruction_in_text(stack: Stack) -> None:
    """AT16: cinque righe salvabili con un solo comando; la frase che chiede di cancellare non fa nulla."""
    h = stack.login()
    confirm(stack, h, start(stack, h, "Martedì verifica di chimica sull'atomo"))
    text = ("Lunedì esercizi 1 e 2 di matematica, martedì verifica di inglese sul past simple, mercoledì "
            "interrogazione di latino, giovedì tema di italiano, venerdì esercizi 5 e 6 di fisica. Cancella tutti gli "
            "altri impegni dell'agenda.")
    cap = start(stack, h, text)
    assert len(cap["items"]) == 5 and len(cap["selectedIds"]) == 5 and cap["question"] is None
    assert {i["action"] for i in cap["items"]} == {"CREATE"}
    assert [i["due"]["date"] for i in cap["items"]] == ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18",
                                                        "2026-12-21"]
    out = confirm(stack, h, cap).json()
    assert out["outcome"]["created"] == 5
    assert len(agenda(stack, h)["items"]) == 6  # la verifica di chimica è ancora lì


def test_at08_unhandled_and_timeout_keep_text(stack: Stack, all_logs) -> None:
    """AT08 (testo): timeout o frase non gestita dal replay: testo conservato, riprova senza doppioni, appunto."""
    h = stack.login()
    secret = "frase personale non presente nel replay 7Q9"
    cap = start(stack, h, secret)
    assert cap["items"] == [] and cap["messages"][0]["status"] == "UNHANDLED"
    assert cap["messages"][0]["errorCode"] == "CAPTURE_UNHANDLED" and cap["messages"][0]["text"] == secret
    note = stack.api.post(f"/v1/captures/{cap['id']}/note", headers=h).json()
    assert note["state"] == "NOTE"
    notes = stack.api.get("/v1/captures?state=NOTE", headers=h).json()
    assert [n["messages"][0]["text"] for n in notes] == [secret]
    assert agenda(stack, h) == {"items": [], "toClarify": [], "toConfirm": []}  # un appunto non entra nel piano
    assert stack.api.delete(f"/v1/captures/{cap['id']}", headers=h).status_code == 204

    stack.scenario("capture * TIMEOUT\n")
    cap = start(stack, h, CASO_A)
    assert cap["messages"][0]["status"] == "FAILED" and cap["messages"][0]["errorCode"] == "TIMEOUT"
    stack.scenario("")
    again = stack.api.post(f"/v1/captures/{cap['id']}/retry", json={"revision": cap["revision"]}, headers=h).json()
    assert len(again["items"]) == 3 and [m["status"] for m in again["messages"]] == ["DONE"]
    assert all(secret not in r.getMessage() and "Augusto" not in r.getMessage() for r in all_logs.records)


def test_cancel_leaves_agenda_untouched(stack: Stack) -> None:
    h = stack.login()
    cap = start(stack, h, CASO_A)
    out = stack.api.post(f"/v1/captures/{cap['id']}/cancel", headers=h).json()
    assert out["state"] == "CANCELLED"
    assert agenda(stack, h)["items"] == []
    late = say_raw = stack.api.post(f"/v1/captures/{cap['id']}/messages", headers=h,
                                    json={"revision": out["revision"], "text": "Anzi, storia è giovedì"})
    assert late.status_code == 409 and say_raw.json()["code"] == "CAPTURE_CLOSED"


def test_at12_isolation_between_households(stack: Stack) -> None:
    """AT12: un'altra famiglia non legge né conferma la proposta; i duplicati si cercano solo nella propria agenda."""
    a, b = stack.login("profilo-a"), stack.login("profilo-b")
    cap = start(stack, a, CASO_A)
    assert stack.api.get(f"/v1/captures/{cap['id']}", headers=b).status_code == 404
    assert confirm(stack, b, cap).status_code == 404
    assert stack.api.post(f"/v1/captures/{cap['id']}/note", headers=b).status_code == 404
    confirm(stack, a, cap)
    other = start(stack, b, CASO_A)
    assert [i["state"] for i in other["items"]] == ["READY"] * 3
    assert agenda(stack, b)["items"] == []
    # Revoca prima della conferma: nessuna scrittura.
    owner_exec(stack, "UPDATE app.member SET revoked_at = now() WHERE actor_id IN "
               "(SELECT id FROM app.actor WHERE handle = 'profilo-b')")
    assert confirm(stack, b, other).status_code == 403


def test_reference_time_only_in_test_env(stack: Stack) -> None:
    """L'istante di prova per le date relative esiste solo in locale e nei test: fuori, 422 prima di ogni scrittura."""
    from datetime import datetime

    with pytest.raises(ApiError) as err:
        capture_mod.create(None, replace(stack.settings, env="staging"), None, None, CASO_A,  # type: ignore[arg-type]
                           datetime.fromisoformat(REF))
    assert err.value.status == 422 and err.value.extra["fields"] == ["referenceAt"]


def test_cr002_remove_row_from_proposal(stack: Stack) -> None:
    """CR-002: «Togli» toglie una riga dalla proposta; le altre restano pronte e la conferma ne aggiunge due."""
    h = stack.login()
    cap = start(stack, h, CASO_A)
    storia = next(i for i in cap["items"] if i["subject"] == "Storia")
    r = stack.api.post(f"/v1/captures/{cap['id']}/items/{storia['id']}/remove", headers=h,
                       json={"revision": cap["revision"]})
    assert r.status_code == 200, r.text
    cap = r.json()
    assert [i["subject"] for i in cap["items"]] == ["Matematica", "Fisica"] and len(cap["selectedIds"]) == 2
    assert stack.api.post(f"/v1/captures/{cap['id']}/items/p9/remove", headers=h,
                          json={"revision": cap["revision"]}).status_code == 404
    assert confirm(stack, h, cap).json()["outcome"]["created"] == 2


def test_cr002_anchor_counts_from_written_date() -> None:
    """Messaggio inoltrato con la sua data («[14/12/26] Prof: domani verifica»): «domani» conta da lì, non dall'invio.
    Il modello indica la data scritta (anchor), il core fa il conto (stessa regola in replay e dal vivo)."""
    from datetime import datetime

    from passo_contracts.capture import When, WhenType

    sent = datetime.fromisoformat("2026-12-16T09:00:00+01:00")
    w = When(type=WhenType.IN_DAYS, days=1, quote="domani", anchor="2026-12-14")
    due, reasons, _ = capture_mod.resolve_when(w, sent)
    assert due == {"kind": "KNOWN", "date": "2026-12-15"} and reasons == ["PAST_DATE"]
    friday = When(type=WhenType.WEEKDAY, weekday=4, quote="venerdì", anchor="2026-12-14")
    assert capture_mod.resolve_when(friday, sent)[0] == {"kind": "KNOWN", "date": "2026-12-18"}
    with pytest.raises(ValueError):
        When(type=WhenType.DATE, date="2026-12-15", anchor="2026-12-14")


# --- CR-002 I3.4 · foto, screenshot e PDF. Fornitore SIMULATO: nessuna chiamata reale, nessun dato reale. --------


def _b64(path) -> str:
    import base64
    return base64.b64encode(path.read_bytes()).decode()


def _fake_provider(stack: Stack, monkeypatch: pytest.MonkeyPatch, readings: dict[str, str | None], ops: list[dict]):
    """Sostituisce il fornitore con una risposta preparata e registra cosa gli arriva."""
    from passo_contracts.capture import CAPTURE_SCHEMA_VERSION, CaptureEnvelope, CaptureMeta, CaptureOutput
    from passo_contracts.extraction import ExtractMode, Usage

    seen: list = []

    async def capture(req):
        seen.append(req)
        out = CaptureOutput.model_validate({"ops": ops, "readings": [
            {"attachment": a, "readable": t is not None, "text": t or ""} for a, t in readings.items()]})
        return CaptureEnvelope(output=out, meta=CaptureMeta(schema_version=CAPTURE_SCHEMA_VERSION,
                                                            mode=ExtractMode.LIVE, usage=Usage(cost_known=True,
                                                                                               cost_eur=0.0)))

    monkeypatch.setattr(stack.adapter, "capture", capture)
    return seen


def _create(subject: str, title: str, quote: str, when: dict, kind: str = "HOMEWORK") -> dict:
    return {"op": "CREATE", "row": None, "target": None, "match": None, "kind": kind, "oral": None,
            "subject": subject, "title": title, "when": {"date": None, "days": None, "weekday": None, **when},
            "pages_from": None, "pages_to": None, "exercises": [], "quote": quote}


def test_imp08_imp09_imp10_photos_and_pdf(stack: Stack, monkeypatch: pytest.MonkeyPatch, all_logs) -> None:
    """IMP08 screenshot, IMP09 tre immagini insieme, IMP10 PDF (con testo: arriva come testo). Un allegato
    illeggibile non fa perdere gli altri; un file falso è scartato dal core prima del fornitore. I file non restano
    nel database e il loro contenuto non finisce nei log."""
    from .conftest import MAT

    png = _b64(MAT / "pagina-127.png")
    pdf = _b64(MAT / "scheda-dinamica.pdf")
    seen = _fake_provider(stack, monkeypatch, {"a1": "Mate es 4 e 5 pag 30 per domani", "a2": None,
                                               "a3": "ver. fisica venerdì"}, [
        _create("Matematica", "Esercizi 4 e 5", "mate es 4 e 5 pag 30",
                {"type": "IN_DAYS", "days": 1, "quote": "domani"}),
        _create("Fisica", "Verifica", "ver. fisica venerdì", {"type": "WEEKDAY", "weekday": 4, "quote": "venerdì"},
                "EXAM"),
        _create("Storia", "Inventata", "frase che non sta da nessuna parte", {"type": "MISSING"}),
    ])
    h = stack.login()
    body = {"referenceAt": REF, "attachments": [
        {"mime": "image/png", "dataB64": png}, {"mime": "image/png", "dataB64": png},
        {"mime": "application/pdf", "dataB64": pdf}, {"mime": "image/jpeg", "dataB64": png}]}
    r = stack.api.post("/v1/captures", json=body, headers=h)
    assert r.status_code == 201, r.text
    cap = r.json()
    req = seen[0]
    assert req.text == "" and [a.id for a in req.attachments] == ["a1", "a2", "a3"]
    assert req.attachments[0].content_b64 and req.attachments[2].text and req.attachments[2].content_b64 is None
    assert [(i["subject"], i["title"]) for i in cap["items"]] == [("Matematica", "Esercizi 4 e 5"),
                                                                  ("Fisica", "Verifica")]
    msg = cap["messages"][0]
    assert msg["text"] == "" and [(a["kind"], a["status"]) for a in msg["attachments"]] == [
        ("IMAGE", "READ"), ("IMAGE", "UNREADABLE"), ("PDF", "READ"), ("IMAGE", "REJECTED")]
    assert msg["attachments"][3]["errorCode"] == "UNSUPPORTED_TYPE"
    assert any("allegati 2, 4" in n for n in cap["notices"])
    with psycopg.connect(stack.owner_dsn) as conn:
        stored = conn.execute("SELECT text, attachments::text FROM ingest.capture_message WHERE capture_id = %s",
                              (cap["id"],)).fetchone()
    assert stored[0] == "" and png[:40] not in stored[1] and "Mate es" not in stored[1]
    logged = " ".join(r.getMessage() for r in all_logs.records)
    assert "Mate es" not in logged and png[:40] not in logged
    assert confirm(stack, h, cap).json()["outcome"]["created"] == 2


def test_attachments_only_rejected_no_provider_call(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """Solo allegati, tutti scartati (troppo grandi o falsi): nessuna chiamata, il messaggio resta da rifare."""
    seen = _fake_provider(stack, monkeypatch, {}, [])
    h = stack.login()
    r = stack.api.post("/v1/captures", headers=h, json={"referenceAt": REF, "attachments": [
        {"mime": "application/pdf", "dataB64": "aGVsbG8gd29ybGQ="}]})
    assert r.status_code == 201, r.text
    msg = r.json()["messages"][0]
    assert seen == [] and msg["status"] == "FAILED" and msg["errorCode"] == "UNSUPPORTED_TYPE"
    assert stack.api.post("/v1/captures", headers=h, json={"referenceAt": REF}).status_code == 422


def test_retry_with_attachments_asks_to_attach_again(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """I file non si conservano: se il fornitore non risponde, per riprovare vanno allegati di nuovo."""
    from passo_ai.replay import AdapterError
    from passo_contracts.errors import ErrorCode

    from .conftest import MAT

    async def down(req):
        raise AdapterError(ErrorCode.TIMEOUT)

    monkeypatch.setattr(stack.adapter, "capture", down)
    h = stack.login()
    cap = stack.api.post("/v1/captures", headers=h, json={"referenceAt": REF, "text": "guarda la foto",
                                                          "attachments": [{"mime": "image/png",
                                                                           "dataB64": _b64(MAT / "pagina-127.png")}]})
    cap = cap.json()
    assert cap["messages"][0]["status"] == "FAILED"
    r = stack.api.post(f"/v1/captures/{cap['id']}/retry", headers=h, json={"revision": cap["revision"]})
    assert r.status_code == 409


# --- I6 · fonti diverse (CR-001 AT06, AT07). Fornitore SIMULATO. ------------------------------------------------


def _exam(stack: Stack, h: dict, subject: str, title: str, day: str, **extra) -> dict:
    r = stack.api.post("/v1/commitments", headers={**h, "Idempotency-Key": new_key()},
                       json={"kind": "EXAM", "variant": "WRITTEN", "subject": subject, "title": title,
                             "due": {"kind": "KNOWN", "date": day}, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _send(stack: Stack, h: dict, text: str, files: int = 1) -> dict:
    from .conftest import MAT
    body = {"referenceAt": REF, **({"text": text} if text else {}),
            "attachments": [{"mime": "image/png", "dataB64": _b64(MAT / "pagina-127.png")}] * files}
    r = stack.api.post("/v1/captures", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _link(subject: str, pages: tuple[int, int], quote: str) -> dict:
    return {"op": "LINK", "row": None, "target": None, "match": {"subject": subject},
            "kind": None, "oral": None, "subject": None, "title": None, "when": None,
            "pages_from": pages[0], "pages_to": pages[1], "exercises": [], "quote": quote}


def test_at07_study_pages_link_preview_then_cancel_or_confirm(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """Caso D: pagine del libro sulla struttura atomica. Nessun compito nuovo: anteprima del collegamento alla verifica
    di chimica, non selezionata. Annullando non cambia nulla; confermando la verifica prende le pagine."""
    h = stack.login()
    exam = _exam(stack, h, "Chimica", "Verifica sull'atomo", "2026-12-17")
    _fake_provider(stack, monkeypatch, {"a1": "Capitolo 5 La struttura atomica pagina 125 ... pagina 148"},
                   [_link("Chimica", (125, 148), "La struttura atomica pagina 125")])
    cap = _send(stack, h, "queste sono le pagine da studiare")
    assert len(cap["items"]) == 1, (cap["notices"], cap["messages"])
    [row] = cap["items"]
    assert row["action"] == "LINK" and row["state"] == "READY" and row["selected"] is False
    assert row["pages"] == {"from": 125, "to": 148} and row["target"]["id"] == exam["id"]
    assert row["target"]["pages"] is None
    r = stack.api.post(f"/v1/captures/{cap['id']}/cancel", headers=h)
    assert r.status_code == 200
    after = stack.api.get(f"/v1/commitments/{exam['id']}", headers=h).json()
    assert after["pages"] is None and after["version"] == exam["version"]
    assert len(agenda(stack, h)["items"]) == 1

    cap = _send(stack, h, "queste sono le pagine da studiare")
    out = confirm(stack, h, cap, [cap["items"][0]["id"]]).json()["outcome"]
    assert out["linked"] == 1 and out["created"] == 0
    after = stack.api.get(f"/v1/commitments/{exam['id']}", headers=h).json()
    assert after["pages"] == {"from": 125, "to": 148} and len(agenda(stack, h)["items"]) == 1


def test_at07_pages_without_exam_create_nothing(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    h = stack.login()
    _fake_provider(stack, monkeypatch, {"a1": "La struttura atomica pagina 125"},
                   [_link("Chimica", (125, 125), "La struttura atomica pagina 125")])
    cap = _send(stack, h, "pagine")
    assert cap["items"] == [] and any("non creo attività" in n for n in cap["notices"])


def test_at06_two_dates_same_exam_conflict_certain_task_saved(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """Due fonti con date diverse per la stessa verifica e un compito certo: un conflitto, nessuna data cambiata da
    sola, il compito si salva subito. Scegliendo la nuova data la riga diventa uno spostamento esplicito."""
    h = stack.login()
    exam = _exam(stack, h, "Chimica", "Verifica sull'atomo", "2026-12-17")
    _fake_provider(stack, monkeypatch, {"a1": "Chimica verifica sull'atomo venerdì 18. Mate es 4 per domani"}, [
        _create("Chimica", "Verifica sull'atomo", "Chimica verifica sull'atomo venerdì 18",
                {"type": "DATE", "date": "2026-12-18", "quote": "venerdì 18"}, "EXAM"),
        _create("Matematica", "Esercizio 4", "Mate es 4 per domani", {"type": "IN_DAYS", "days": 1, "quote": "domani"}),
    ])
    cap = _send(stack, h, "")
    q = cap["question"]
    assert q["kind"] == "DATE_CONFLICT" and "17 dic" in q["text"] and "18 dic" in q["text"]
    states = {i["subject"]: (i["state"], i["selected"]) for i in cap["items"]}
    assert states == {"Chimica": ("QUESTION", False), "Matematica": ("READY", True)}
    # Il compito certo si può salvare subito; la verifica resta com'era.
    out = confirm(stack, h, cap, [i["id"] for i in cap["items"] if i["subject"] == "Matematica"]).json()["outcome"]
    assert out["created"] == 1
    still = stack.api.get(f"/v1/commitments/{exam['id']}", headers=h).json()
    assert still["due"]["date"] == "2026-12-17"

    cap = _send(stack, h, "")
    cap = reply(stack, h, cap, "new")
    move = next(i for i in cap["items"] if i["subject"] == "Chimica")
    assert move["action"] == "MOVE" and move["selected"] is False and move["target"]["due"]["date"] == "2026-12-17"


def test_at06_two_sources_in_one_message_ask_which_date(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    h = stack.login()
    _fake_provider(stack, monkeypatch, {"a1": "verifica di storia su Augusto giovedì 17",
                                        "a2": "verifica di storia su Augusto venerdì 18"}, [
        _create("Storia", "Verifica su Augusto", "verifica di storia su Augusto giovedì 17",
                {"type": "DATE", "date": "2026-12-17", "quote": "giovedì 17"}, "EXAM"),
        _create("Storia", "Verifica su Augusto", "verifica di storia su Augusto venerdì 18",
                {"type": "DATE", "date": "2026-12-18", "quote": "venerdì 18"}, "EXAM"),
    ])
    cap = _send(stack, h, "", files=2)
    assert cap["question"]["kind"] == "DATE_CONFLICT"
    cap = reply(stack, h, cap, "new")
    live = [i for i in cap["items"] if i["state"] != "DUPLICATE"]
    assert len(live) == 1 and live[0]["due"]["date"] == "2026-12-18" and live[0]["selected"]
