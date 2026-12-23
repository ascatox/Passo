"""B23a · AnthropicAdapter spento di default, con tetto di spesa. Nessuna chiamata reale: il client è finto.

E4: senza chiave, tetto o registro il servizio LIVE non parte; un file fuori catalogo è rifiutato prima di
qualsiasi chiamata. E5: il tetto ferma la chiamata che lo supererebbe, con costi simulati.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import anthropic
import httpx
import pytest

from passo_ai.anthropic_adapter import AnthropicAdapter, ModelConfig
from passo_ai.app import catalog_sha256, create_app, live_adapter
from passo_ai.budget import BudgetExceeded, LedgerUnavailable, PgSpendCap, Reservation, SpendCap, estimate_input_tokens
from passo_ai.replay import AdapterError
from passo_contracts.capture import CaptureRequest
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import ExtractMode, ExtractRequest
from passo_contracts.formulary import FormularyExcerpt, FormularyRequest
from passo_contracts.hint import HintExcerpt, HintRequest, HintStep

SYN = Path(__file__).resolve().parents[3] / "synthetic"
A_PNG = (SYN / "A.png").read_bytes()
A_REPLAY = json.loads((SYN / "A.replay.json").read_text(encoding="utf-8"))


class FakeMessages:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls: list[dict] = []

    async def create(self, **params):
        self.calls.append(params)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class FakeClient:
    def __init__(self, outcome):
        self.messages = FakeMessages(outcome)
        self.beta = SimpleNamespace(messages=FakeMessages(outcome))
        self.options: dict = {}

    def with_options(self, **kw):
        self.options = kw
        return self


def message(payload, *, stop="end_turn", model="claude-sonnet-5-5", tin=3000, tout=900):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(stop_reason=stop, model=model, content=[
        SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=tin, output_tokens=tout, cache_creation_input_tokens=0,
                              cache_read_input_tokens=0))


def config(fallbacks=None) -> ModelConfig:
    cfg = ModelConfig.load()
    ops = {k: type(v)(v.model, v.max_tokens, v.timeout_s, v.effort, fallbacks) for k, v in cfg.operations.items()}
    return ModelConfig(ops, cfg.prices, cfg.usd_to_eur)


def adapter(tmp_path, outcome, *, limit=5.0, fallbacks=None, now=None):
    cap = SpendCap(limit, tmp_path / "spesa.json", **({"now": now} if now else {}))
    client = FakeClient(outcome)
    return AnthropicAdapter(client, config(fallbacks), cap, {hashlib.sha256(A_PNG).hexdigest()}), client, cap


def req(data: bytes = A_PNG) -> ExtractRequest:
    return ExtractRequest(job_id="job-1", attempt=1, received_on=date(2026, 12, 10), mime="image/png", page_count=1,
                          content_b64=base64.b64encode(data).decode())


def run(coro):
    return asyncio.run(coro)


def test_extract_live_validates_and_records_cost_model_and_prompt(tmp_path):
    a, client, cap = adapter(tmp_path, message(A_REPLAY))
    res = run(a.extract(req()))
    assert res.meta.mode is ExtractMode.LIVE
    assert res.meta.model == "claude-sonnet-5-5" and res.meta.prompt_version == "extract@1"
    assert len(res.result.drafts) == 2
    # 3000 × 2 $ + 900 × 10 $ per milione = 0,015 $ → 0,01425 €
    assert res.meta.usage.cost_known and res.meta.usage.cost_eur == pytest.approx(0.01425)
    assert cap.spent_eur() == pytest.approx(0.01425)  # la prenotazione è sostituita dal costo vero
    sent = client.messages.calls[0]
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["messages"][0]["content"][0]["type"] == "image"
    assert "job-1" not in json.dumps(sent)  # nessun identificativo interno al fornitore (§4.3)
    assert client.options == {"timeout": 60.0, "max_retries": 0}


def test_pdf_goes_as_document_block(tmp_path):
    pdf = b"%PDF-1.4 finto"
    cap = SpendCap(5.0, tmp_path / "s.json")
    client = FakeClient(message(A_REPLAY))
    a = AnthropicAdapter(client, config(), cap, {hashlib.sha256(pdf).hexdigest()})
    r = req(pdf).model_copy(update={"mime": "application/pdf"})
    run(a.extract(r))
    assert client.messages.calls[0]["messages"][0]["content"][0]["type"] == "document"


def test_file_outside_catalog_refused_before_any_call(tmp_path):
    a, client, cap = adapter(tmp_path, message(A_REPLAY))
    with pytest.raises(AdapterError) as e:
        run(a.extract(req(b"\x89PNG foto vera")))
    assert e.value.code is ErrorCode.CASE_INTEGRITY_FAILED
    assert client.messages.calls == [] and cap.spent_eur() == 0


def test_cap_stops_the_call_that_would_exceed_it(tmp_path):
    # Prenotazione per eccesso dell'estrazione: (stima d'ingresso × 2 $ + 8000 × 10 $) / 10^6 × 0,95 ≈ 0,08 €
    a, client, cap = adapter(tmp_path, message(A_REPLAY), limit=0.05)
    with pytest.raises(AdapterError) as e:
        run(a.extract(req()))
    assert e.value.code is ErrorCode.BUDGET_EXCEEDED
    assert client.messages.calls == [] and cap.spent_eur() == 0


def test_cap_counts_real_spend_across_calls(tmp_path):
    a, client, cap = adapter(tmp_path, message(A_REPLAY, tin=4000, tout=4000), limit=0.2)
    done = 0
    with pytest.raises(AdapterError) as e:
        for _ in range(10):
            run(a.extract(req()))
            done += 1
    assert e.value.code is ErrorCode.BUDGET_EXCEEDED
    assert done == len(client.messages.calls) >= 1
    assert cap.spent_eur() <= 0.2


def test_cap_survives_restart_and_resets_by_month(tmp_path):
    ledger = tmp_path / "spesa.json"
    dec = SpendCap(1.0, ledger, now=lambda: datetime(2026, 12, 20))
    r = dec.reserve(0.9)
    dec.settle(r, 0.9)
    with pytest.raises(BudgetExceeded):
        SpendCap(1.0, ledger, now=lambda: datetime(2026, 12, 21)).reserve(0.2)
    SpendCap(1.0, ledger, now=lambda: datetime(2027, 1, 2)).reserve(0.2)


@pytest.mark.parametrize("outcome,code", [
    (message("non è json"), ErrorCode.INVALID_RESPONSE),
    (message(A_REPLAY, stop="max_tokens"), ErrorCode.INVALID_RESPONSE),
    (message(A_REPLAY, stop="refusal"), ErrorCode.INVALID_RESPONSE),
    (message({"drafts": [{"slot": 0, "confermata": True}]}), ErrorCode.INVALID_RESPONSE),
    (anthropic.APITimeoutError(httpx.Request("POST", "https://api.anthropic.com/v1/messages")), ErrorCode.TIMEOUT),
])
def test_unusable_answers_never_become_drafts(tmp_path, outcome, code):
    a, _, cap = adapter(tmp_path, outcome)
    with pytest.raises(AdapterError) as e:
        run(a.extract(req()))
    assert e.value.code is code
    if isinstance(outcome, Exception):
        assert cap.spent_eur() > 0  # timeout: il fornitore potrebbe aver addebitato, resta la prenotazione


def test_unknown_model_price_keeps_reserved_cost(tmp_path):
    a, _, cap = adapter(tmp_path, message(A_REPLAY, model="claude-sonnet-5"))
    res = run(a.extract(req()))
    assert res.meta.usage.cost_known is False and res.meta.usage.cost_eur is None
    assert cap.spent_eur() > 0.05  # mai zero quando il costo non è noto


def test_fallbacks_use_the_beta_endpoint(tmp_path):
    a, client, _ = adapter(tmp_path, message(A_REPLAY), fallbacks="default")
    run(a.extract(req()))
    sent = client.beta.messages.calls[0]
    assert sent["betas"] == ["server-side-fallback-2026-07-01"] and sent["fallbacks"] == "default"
    assert client.messages.calls == []


def test_hint_live_envelope(tmp_path):
    out = {"status": "OK", "text": "Cerca l'unità della forza nella tua scheda.",
           "citations": [{"excerpt_id": "e1", "quote": "La forza si misura in newton (N)."}]}
    a, client, _ = adapter(tmp_path, message(out, tin=800, tout=200))
    hreq = HintRequest(request_id=uuid4(), step=HintStep(exercise_id="fis-newton-01", id="dati", prompt="Scrivi i dati"),
                       excerpts=[HintExcerpt(excerpt_id="e1", page_ref="p. 125",
                                             text="La forza si misura in newton (N). Un newton è…")],
                       forbidden=["4 m/s²"])
    env = run(a.hint(hreq))
    assert env.output.citations[0].quote.startswith("La forza")
    assert env.meta.prompt_version == "hint@1" and env.meta.usage.cost_known
    assert client.options["timeout"] == 8.0


def test_formulary_live_envelope_and_schema(tmp_path):
    """B20: stesso percorso di prenotazione e costo; lo schema chiesto al modello ha tutti i campi obbligatori."""
    out = {"items": [{"name": "Seconda legge", "formula": "F = m × a", "excerpt_id": "e1", "quote": "F = m × a",
                      "symbols": [{"symbol": "F", "meaning": "forza", "unit": "N"}]}]}
    a, client, cap = adapter(tmp_path, message(out, tin=900, tout=300))
    freq = FormularyRequest(request_id=uuid4(), subject="Fisica", excerpts=[FormularyExcerpt(
        excerpt_id="e1", page_ref="p. 126", text="La forza in newton (N): F = m × a.")])
    env = run(a.formulary(freq))
    assert env.output.items[0].formula == "F = m × a"
    assert env.meta.prompt_version == "formulary@1" and env.meta.usage.cost_known and env.meta.usage.cost_eur > 0
    params = client.messages.calls[0]
    schema = params["output_config"]["format"]["schema"]
    item = schema["properties"]["items"]["items"]
    item = schema["$defs"][item["$ref"].split("/")[-1]] if "$ref" in item else item
    assert set(item["required"]) == {"name", "formula", "symbols", "excerpt_id", "quote"}
    assert client.options["timeout"] == 25.0


# --- E4: avvio LIVE ------------------------------------------------------------------------------------

BASE = {"ANTHROPIC_API_KEY": "sk-ant-finta", "PASSO_AI_BUDGET_EUR": "20", "PASSO_AI_SPEND_LEDGER": "/tmp/x.json"}


@pytest.mark.parametrize("missing", ["ANTHROPIC_API_KEY", "PASSO_AI_BUDGET_EUR", "PASSO_AI_SPEND_LEDGER"])
def test_live_does_not_start_without_key_cap_or_ledger(missing):
    env = {k: v for k, v in BASE.items() if k != missing}
    with pytest.raises(RuntimeError):
        live_adapter(env)


@pytest.mark.parametrize("cap", ["0", "-1", "abc"])
def test_live_rejects_non_positive_cap(cap):
    with pytest.raises(RuntimeError):
        live_adapter({**BASE, "PASSO_AI_BUDGET_EUR": cap})


def test_live_adapter_built_with_catalog_allowlist():
    a = live_adapter(BASE)
    assert hashlib.sha256(A_PNG).hexdigest() in a.allowed
    assert a.allowed == catalog_sha256(SYN)
    assert a.cap.limit_eur == 20


def test_create_app_live_without_key_fails(monkeypatch):
    monkeypatch.setenv("PASSO_AI_MODE", "LIVE")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_app(service_token="t")


def test_unknown_mode_fails(monkeypatch):
    monkeypatch.setenv("PASSO_AI_MODE", "ALTRO")
    with pytest.raises(RuntimeError):
        create_app(service_token="t")


def test_estimate_is_conservative():
    assert estimate_input_tokens(images=1) >= 1600
    assert estimate_input_tokens(pdf_pages=2) >= 6000


def test_fallbacks_only_for_models_that_accept_them():
    # Haiku 5.5 non ha la riserva lato server: con --model il parametro si toglie, con Sonnet resta.
    assert all(op.fallbacks is None for op in ModelConfig.load(override_model="claude-haiku-5-5").operations.values())
    assert all(op.fallbacks == "default" for op in ModelConfig.load().operations.values())


def test_live_adapter_refuses_unwritable_ledger(tmp_path):
    blocker = tmp_path / "file"  # la "cartella" del registro è un file: non si può scrivere (vale anche da root)
    blocker.write_text("x")
    with pytest.raises(RuntimeError, match="non scrivibile"):
        live_adapter({**BASE, "PASSO_AI_SPEND_LEDGER": str(blocker / "spend.json")})


# --- CR-001 · acquisizione in linguaggio naturale -------------------------------------------------------------


def capture_req() -> CaptureRequest:
    return CaptureRequest(request_id=uuid4(), text="domani interrogazione di inglese",
                          sent_at=datetime.fromisoformat("2026-12-14T14:30:00+01:00"))


def test_capture_live_off_without_authorization(tmp_path):
    """Testo libero di una persona: senza PASSO_AI_CAPTURE_LIVE=1 nessuna chiamata, nessuna prenotazione di spesa."""
    a, client, cap = adapter(tmp_path, message({"ops": []}))
    with pytest.raises(AdapterError) as err:
        run(a.capture(capture_req()))
    assert err.value.code is ErrorCode.CAPTURE_UNHANDLED
    assert client.messages.calls == [] and client.beta.messages.calls == [] and cap.spent_eur() == 0


def test_capture_live_validates_typed_ops(tmp_path):
    ops = {"ops": [{"op": "CREATE", "row": None, "target": None, "match": None, "kind": "EXAM", "oral": True,
                    "subject": "Inglese", "title": "Interrogazione di inglese",
                    "when": {"type": "IN_DAYS", "date": None, "days": 1, "weekday": None, "quote": "domani"},
                    "pages_from": None, "pages_to": None, "exercises": [], "quote": "domani interrogazione"}]}
    a, client, _ = adapter(tmp_path, message(ops))
    a.capture_enabled = True
    res = run(a.capture(capture_req()))
    assert res.output.ops[0].when.days == 1 and res.meta.prompt_version == "capture@4"
    sent = (client.beta.messages.calls or client.messages.calls)[0]
    assert "domani interrogazione di inglese" in sent["messages"][0]["content"][-1]["text"]
    bad = {"ops": [{**ops["ops"][0], "op": "DELETE"}]}  # le cancellazioni non esistono nel contratto
    (tmp_path / "b").mkdir()
    b, _, _ = adapter(tmp_path / "b", message(bad))
    b.capture_enabled = True
    with pytest.raises(AdapterError) as err:
        run(b.capture(capture_req()))
    assert err.value.code is ErrorCode.INVALID_RESPONSE


def test_capture_same_request_called_once(tmp_path):
    """CR-002: doppio invio o nuovo tentativo con la stessa richiesta: una sola chiamata al fornitore, costo una volta."""
    ops = {"ops": []}
    a, client, cap = adapter(tmp_path, message(ops))
    assert a.capture_mode == "OFF"
    a.capture_enabled = True
    assert a.capture_mode == "LIVE"
    first = run(a.capture(capture_req()))
    spent = cap.spent_eur()
    again = run(a.capture(capture_req()))
    assert len(client.beta.messages.calls or client.messages.calls) == 1
    assert cap.spent_eur() == spent and again.meta.usage.cost_eur == 0.0
    assert again.output == first.output


# --- CR-002 I3.4 · foto, screenshot e PDF (fornitore simulato) ------------------------------------------------


def attach_req() -> CaptureRequest:
    from passo_contracts.capture import CaptureAttachment
    return CaptureRequest(
        request_id=uuid4(), text="", sent_at=datetime.fromisoformat("2026-12-14T14:30:00+01:00"),
        attachments=[CaptureAttachment(id="a1", mime="image/png", pages=1, content_b64="iVBORw0KGgo="),
                     CaptureAttachment(id="a2", mime="application/pdf", pages=2, content_b64="JVBERi0="),
                     CaptureAttachment(id="a3", mime="application/pdf", pages=1, text="[pagina 1]\nver. fisica")])


def test_capture_attachments_sent_as_blocks_with_names(tmp_path):
    out = {"ops": [], "readings": [{"attachment": "a1", "readable": True, "text": "mate es 4"},
                                   {"attachment": "a2", "readable": False, "text": ""}]}
    a, client, _ = adapter(tmp_path, message(out))
    a.capture_enabled = True
    res = run(a.capture(attach_req()))
    assert [r.attachment for r in res.output.readings] == ["a1", "a2"]
    sent = (client.beta.messages.calls or client.messages.calls)[0]
    content = sent["messages"][0]["content"]
    kinds = [b["type"] for b in content]
    assert kinds == ["text", "image", "text", "document", "text", "text", "text"]
    assert content[0]["text"] == "Allegato a1:" and content[5]["text"] == "[pagina 1]\nver. fisica"
    assert sent["max_tokens"] >= 6000


def test_capture_reading_of_unknown_attachment_is_invalid(tmp_path):
    out = {"ops": [], "readings": [{"attachment": "a9", "readable": True, "text": "x"}]}
    a, _, _ = adapter(tmp_path, message(out))
    a.capture_enabled = True
    with pytest.raises(AdapterError) as err:
        run(a.capture(attach_req()))
    assert err.value.code is ErrorCode.INVALID_RESPONSE


def test_replay_never_reads_attachments():
    """Il replay conosce solo frasi sintetiche: una frase nota con una foto allegata non diventa una lettura finta."""
    from passo_ai.replay import ReplayAdapter, Scenario
    synthetic = Path(__file__).resolve().parents[3] / "synthetic"
    replay = ReplayAdapter(synthetic, Scenario(None, False))
    known = json.loads((synthetic / "capture" / "capture.replay.json").read_text(encoding="utf-8"))["cases"][0]["text"]
    req = attach_req().model_copy(update={"text": known})
    with pytest.raises(AdapterError) as err:
        run(replay.capture(req))
    assert err.value.code is ErrorCode.CAPTURE_UNHANDLED


# --- staging: database giù all'avvio ---------------------------------------------------------------------------

DOWN_DSN = "postgresql://passo_ai:x@127.0.0.1:1/postgres"  # porta chiusa: connessione rifiutata subito


def test_live_adapter_starts_when_spend_database_is_down():
    """Il servizio parte (niente ciclo di riavvii del container) ma non fa chiamate a pagamento senza registro."""
    env = {**BASE, "PASSO_AI_SPEND_LEDGER": "", "PASSO_AI_SPEND_DATABASE_URL": DOWN_DSN}
    a = live_adapter(env)
    with pytest.raises(LedgerUnavailable):
        a.cap.reserve(0.01)
    a.cap.settle(Reservation(0.01, "2026-12"), 0.005)  # registro giù: non solleva, resta la prenotazione


def test_ledger_down_means_ai_unavailable_and_no_call(tmp_path):
    a, client, _ = adapter(tmp_path, message(A_REPLAY))
    a.cap = PgSpendCap(5.0, DOWN_DSN, verify=False)
    with pytest.raises(AdapterError) as err:
        run(a.extract(req()))
    assert err.value.code is ErrorCode.AI_UNAVAILABLE
    assert client.messages.calls == [] and client.beta.messages.calls == []
