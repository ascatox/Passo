"""OpenRouter come fornitore alternativo: stesse garanzie dell'AnthropicAdapter, senza rete (trasporto finto)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from passo_ai.app import live_adapter
from passo_ai.budget import Price, SpendCap
from passo_ai.openrouter_adapter import OpenRouterAdapter, fetch_prices, load_config
from passo_ai.replay import AdapterError
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import ExtractMode, ExtractRequest

SYN = Path(__file__).resolve().parents[3] / "synthetic"
A_PNG = (SYN / "A.png").read_bytes()
A_REPLAY = json.loads((SYN / "A.replay.json").read_text(encoding="utf-8"))
SONNET = "anthropic/claude-sonnet-5.5"
CATALOG = {"data": [
    {"id": SONNET, "pricing": {"prompt": "0.000002", "completion": "0.00001"}},
    {"id": "anthropic/claude-haiku-5.5", "pricing": {"prompt": "0.0000001", "completion": "0.0000005"}},
    {"id": "openrouter/auto", "pricing": {"prompt": "-1", "completion": "-1"}},
]}


def run(coro):
    return asyncio.run(coro)


def completion(payload, *, finish="stop", cost=0.0123, tin=3000, tout=900):
    return {"id": "gen-1", "model": SONNET, "choices": [{"finish_reason": finish, "message": {
        "role": "assistant", "content": payload if isinstance(payload, str) else json.dumps(payload)}}],
        "usage": {"prompt_tokens": tin, "completion_tokens": tout, **({"cost": cost} if cost is not None else {})}}


class Fake:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.sent: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=CATALOG)
        self.sent.append(json.loads(request.content))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, httpx.Response) else httpx.Response(200, json=r)


def make(tmp_path, *responses, limit=5.0, model=None, allowed=None):
    fake = Fake(*responses)
    with httpx.Client(transport=httpx.MockTransport(fake)) as http:
        cfg = load_config(http, override_model=model)
    cap = SpendCap(limit, tmp_path / "spesa.json")
    a = OpenRouterAdapter(httpx.AsyncClient(transport=httpx.MockTransport(fake)), cfg, cap,
                          allowed or {hashlib.sha256(A_PNG).hexdigest()})
    return a, fake, cap


def req(data: bytes = A_PNG, mime: str = "image/png") -> ExtractRequest:
    return ExtractRequest(job_id="job-1", attempt=1, received_on=date(2026, 12, 10), mime=mime, page_count=1,
                          content_b64=base64.b64encode(data).decode())


def test_prices_come_from_the_catalog_and_dynamic_ones_are_skipped():
    with httpx.Client(transport=httpx.MockTransport(Fake())) as http:
        prices = fetch_prices(http, {SONNET, "openrouter/auto", "inesistente/x"})
    assert prices == {SONNET: Price(2.0, 10.0)}


def test_unknown_model_stops_startup():
    with httpx.Client(transport=httpx.MockTransport(Fake())) as http, pytest.raises(RuntimeError, match="sconosciuto"):
        load_config(http, override_model="openrouter/auto")


def test_extract_uses_reported_cost_strict_schema_and_private_routing(tmp_path):
    a, fake, cap = make(tmp_path, completion(A_REPLAY))
    res = run(a.extract(req()))
    assert res.meta.mode is ExtractMode.LIVE and res.meta.model == SONNET and len(res.result.drafts) == 2
    # costo dichiarato da OpenRouter (0,0123 $) convertito, non ricalcolato
    assert res.meta.usage.cost_eur == pytest.approx(0.0123 * 0.95) and cap.spent_eur() == pytest.approx(0.0123 * 0.95)
    body = fake.sent[0]
    assert body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"]
    assert body["provider"]["require_parameters"] is True and body["provider"]["data_collection"] == "deny"
    assert body["provider"]["zdr"] is True  # Fase 7b: solo endpoint senza conservazione dei dati
    assert body["provider"]["max_price"] == {"prompt": 2.0, "completion": 10.0}
    assert body["messages"][0]["role"] == "system"
    part = body["messages"][1]["content"][0]
    assert part["type"] == "image_url" and part["image_url"]["url"].startswith("data:image/png;base64,")
    assert "plugins" not in body and "job-1" not in json.dumps(body)


def test_pdf_goes_as_file_part_and_ocr_is_in_the_reservation(tmp_path):
    pdf = b"%PDF-1.4 finto"
    a, fake, _ = make(tmp_path, completion(A_REPLAY), allowed={hashlib.sha256(pdf).hexdigest()})
    run(a.extract(req(pdf, "application/pdf")))
    part = fake.sent[0]["messages"][1]["content"][0]
    assert part["type"] == "file" and part["file"]["file_data"].startswith("data:application/pdf;base64,")
    assert fake.sent[0]["plugins"] == [{"id": "file-parser", "pdf": {"engine": "native"}}]
    op = a.config.operations["extract"]
    assert a._worst_case_eur(op, 4000, 1) > a._worst_case_eur(op, 4000, 0)


def test_without_reported_cost_uses_catalog_price(tmp_path):
    a, _, cap = make(tmp_path, completion(A_REPLAY, cost=None))
    res = run(a.extract(req()))
    assert res.meta.usage.cost_eur == pytest.approx(0.01425)  # 3000 × 2 $ + 900 × 10 $ per milione


def test_file_outside_catalog_refused_before_any_call(tmp_path):
    a, fake, _ = make(tmp_path, completion(A_REPLAY))
    with pytest.raises(AdapterError) as e:
        run(a.extract(req(b"\x89PNG altro")))
    assert e.value.code is ErrorCode.CASE_INTEGRITY_FAILED and fake.sent == []


def test_cap_stops_the_call_that_would_exceed_it(tmp_path):
    a, fake, _ = make(tmp_path, completion(A_REPLAY), limit=0.05)
    with pytest.raises(AdapterError) as e:
        run(a.extract(req()))
    assert e.value.code is ErrorCode.BUDGET_EXCEEDED and fake.sent == []


@pytest.mark.parametrize(("response", "code", "spent"), [
    (httpx.Response(402, json={"error": {"code": 402}}), ErrorCode.BUDGET_EXCEEDED, 0.0),
    (httpx.Response(429, json={}), ErrorCode.TIMEOUT, 0.0),
    (httpx.Response(400, json={}), ErrorCode.INVALID_RESPONSE, 0.0),  # richiesta rifiutata: non addebitata
    (httpx.Response(500, json={}), ErrorCode.INVALID_RESPONSE, None),
    (httpx.ReadTimeout("lento"), ErrorCode.TIMEOUT, None),
    (completion(A_REPLAY, finish="length"), ErrorCode.INVALID_RESPONSE, 0.0123 * 0.95),
    (completion("non è json"), ErrorCode.INVALID_RESPONSE, 0.0123 * 0.95),
])
def test_failures_never_become_drafts_and_spend_is_prudent(tmp_path, response, code, spent):
    a, _, cap = make(tmp_path, response)
    with pytest.raises(AdapterError) as e:
        run(a.extract(req()))
    assert e.value.code is code
    if spent is None:
        assert cap.spent_eur() > 0.05  # resta il costo prenotato: il fornitore potrebbe aver addebitato
    else:
        assert cap.spent_eur() == pytest.approx(spent)


def test_live_adapter_needs_openrouter_key():
    env = {"PASSO_AI_PROVIDER": "openrouter", "ANTHROPIC_API_KEY": "x", "PASSO_AI_BUDGET_EUR": "3",
           "PASSO_AI_SPEND_LEDGER": "/tmp/or.json"}
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        live_adapter(env)
    with pytest.raises(RuntimeError, match="PASSO_AI_PROVIDER"):
        live_adapter({**env, "PASSO_AI_PROVIDER": "altro"})


def test_extraction_schema_fits_the_grammar_limit():
    """21/12: con lo schema intero l'API rifiuta la grammatica. Niente bbox, nota come stringa semplice."""
    from passo_ai.anthropic_adapter import _extraction_schema, _from_model

    text = json.dumps(_extraction_schema())
    assert '"bbox"' not in text and "BBox" not in text
    assert '"inference_note": {"type": "string"' in text
    assert _from_model({"a": [{"inference_note": " "}, {"inference_note": "dedotto"}]}) == {
        "a": [{"inference_note": None}, {"inference_note": "dedotto"}]
    }
