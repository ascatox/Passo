"""CR-004: adattatore LIVE di «Ripeti con Passo». Solo client finto: nessuna chiamata vera, nessuna spesa."""

import json
from pathlib import Path
from uuid import uuid4

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient
from test_live_adapter import FakeClient, message

from passo_ai.anthropic_adapter import AnthropicAdapter, ModelConfig
from passo_ai.app import create_app, live_adapter, material_sha256
from passo_ai.budget import SpendCap
from passo_contracts.errors import ErrorCode
from passo_contracts.oral import CompareRequest, ConceptsRequest, ObservationStatus
from passo_eval.oral import concepts_for, request_for

SYN = Path(__file__).resolve().parents[3] / "synthetic"
AUTH = {"x-passo-service-token": "t"}


def client_for(tmp_path, outcome, *, oral=True, limit=5.0):
    fake = FakeClient(outcome)
    adapter = AnthropicAdapter(fake, ModelConfig.load(), SpendCap(limit, tmp_path / "spesa.json"), {"0" * 64},
                               oral_sha256=material_sha256(SYN) if oral else None)
    return TestClient(create_app(adapter, service_token="t")), fake, adapter


def calls(fake) -> list[dict]:
    return fake.messages.calls + fake.beta.messages.calls


def compare_request() -> CompareRequest:
    case = {"turns": [{"segments": ["Ad Azio Ottaviano sconfisse Antonio.",
                                    {"text": "parte dubbia", "unresolved": True}]}]}
    return request_for(case, concepts_for([1])).model_copy(update={"allow_provider": True})


def answer(**over) -> dict:
    azio = {"concept_id": "aug-azio", "turn": "t1", "status": "EXPOSED", "reason": "ALL_PRESENT",
            "student_quotes": [{"segment": "s1", "quote": "Ottaviano sconfisse Antonio"}],
            "source_quotes": [{"page": "p1", "quote": "ad Azio le forze di Ottaviano sconfissero"}],
            "missing": [], "self_corrected": False} | over
    title = {"concept_id": "aug-titolo", "turn": None, "status": "NOT_MENTIONED", "reason": "NOT_MENTIONED",
             "student_quotes": [], "source_quotes": [], "missing": [], "self_corrected": False}
    return {"observations": [azio, title]}


def post_compare(client, req):
    return client.post("/internal/v1/oral/compare", json=req.model_dump(mode="json"), headers=AUTH)


def test_live_compare_maps_aliases_and_sends_no_ids_or_unresolved_text(tmp_path) -> None:
    client, fake, adapter = client_for(tmp_path, message(answer()))
    req = compare_request()
    res = post_compare(client, req).json()
    assert res["meta"]["mode"] == "LIVE" and res["meta"]["prompt_version"] == "oral-compare@1"
    assert res["meta"]["usage"]["cost_eur"] > 0
    azio = res["output"]["observations"][0]
    assert azio["turn_id"] == "t0" and azio["student_quotes"][0]["segment_id"] == "t0s0"
    assert azio["source_quotes"][0] == {"source_id": "mat_aug4", "page_index": 1,
                                        "quote": "ad Azio le forze di Ottaviano sconfissero"}
    (params,) = calls(fake)
    sent = params["messages"][0]["content"][0]["text"]
    assert "parte dubbia" not in sent and "mat_aug4" not in sent and "t0s0" not in sent
    assert params["output_config"]["format"]["type"] == "json_schema" and adapter.oral_calls == 1


def test_invented_quote_drops_to_verify(tmp_path) -> None:
    client, _, _ = client_for(tmp_path, message(answer(student_quotes=[{"segment": "s1", "quote": "mai detto"}])))
    out = post_compare(client, compare_request()).json()["output"]["observations"][0]
    assert out["status"] == ObservationStatus.TO_VERIFY.value and out["reason"] == "NO_VALID_QUOTE"


@pytest.mark.parametrize("outcome", [
    message("non è json"),
    message({"observations": []}),  # concetti saltati
    message(answer(concept_id="inventato")),
    message(answer(turn="t9")),
    message(answer(), stop="max_tokens"),
    message(answer(), stop="refusal"),
])
def test_invalid_answers_are_errors_never_a_silent_fallback(tmp_path, outcome) -> None:
    client, fake, _ = client_for(tmp_path, outcome)
    res = post_compare(client, compare_request())
    assert res.status_code == 502 and res.json()["code"] == ErrorCode.INVALID_RESPONSE.value
    assert len(calls(fake)) == 1


@pytest.mark.parametrize("outcome", [
    anthropic.APITimeoutError(request=httpx.Request("POST", "http://x")),
    anthropic.APIConnectionError(request=httpx.Request("POST", "http://x")),
])
def test_provider_unreachable_is_ai_unavailable(tmp_path, outcome) -> None:
    client, _, _ = client_for(tmp_path, outcome)
    res = post_compare(client, compare_request())
    assert res.status_code == 503 and res.json()["code"] == ErrorCode.AI_UNAVAILABLE.value


def test_spend_cap_stops_before_the_call_and_unknown_sources_use_rules(tmp_path) -> None:
    client, fake, _ = client_for(tmp_path, message(answer()), limit=0.000001)
    assert post_compare(client, compare_request()).status_code == 429
    client, fake2, _ = client_for(tmp_path, message(answer()))
    req = compare_request()
    real = req.model_copy(update={"concepts": [c.model_copy(update={"refs": [
        r.model_copy(update={"source_sha": "9" * 64}) for r in c.refs]}) for c in req.concepts]})
    assert post_compare(client, real).json()["meta"]["mode"] == "RULES"  # materiale non ammesso: nulla a terzi
    assert calls(fake) == calls(fake2) == []


def test_without_the_core_permission_nothing_goes_to_the_provider(tmp_path) -> None:
    client, fake, adapter = client_for(tmp_path, message(answer()))
    res = post_compare(client, compare_request().model_copy(update={"allow_provider": False})).json()
    assert res["meta"]["mode"] == "RULES" and calls(fake) == [] and adapter.oral_calls == 0


def test_live_without_oral_authorisation_uses_rules(tmp_path) -> None:
    client, fake, adapter = client_for(tmp_path, message(answer()), oral=False)
    res = post_compare(client, compare_request()).json()
    assert res["meta"]["mode"] == "RULES" and calls(fake) == [] and adapter.oral_calls == 0


@pytest.mark.parametrize(("value", "enabled"), [(None, False), ("0", False), ("1", True)])
def test_the_switch(tmp_path, value, enabled) -> None:
    env = {"ANTHROPIC_API_KEY": "finta", "PASSO_AI_BUDGET_EUR": "1", "PASSO_SYNTHETIC_DIR": str(SYN),
           "PASSO_AI_SPEND_LEDGER": str(tmp_path / "s.json")}
    if value is not None:
        env["PASSO_AI_ORAL_LIVE"] = value
    assert live_adapter(env).oral_enabled is enabled


TEXT = "Cesare vinse a Farsalo nel 48 a.C. contro Pompeo."


def pages(sha: str) -> dict:
    return ConceptsRequest(request_id=uuid4(), subject="Storia", allow_provider=True, pages=[
        {"source_id": "s1", "source_sha": sha, "page_index": 0, "text": TEXT}]).model_dump(mode="json")


def proposal(quote: str) -> dict:
    return {"concepts": [{
        "title": "Farsalo", "idea": TEXT, "relevance": 2, "relations": [], "question_given": ["farsalo"],
        "elements": [{"id": "farsalo", "kind": "PLACE", "label": "Farsalo", "any_of": [], "essential": True}],
        "refs": [{"page": "p1", "quote": quote}], "question": "Che cosa avvenne a Farsalo?",
        "hints": [{"level": 1, "text": "Pensa a Pompeo.", "reveals": "CUE"}]}]}


@pytest.mark.parametrize(("quote", "status"), [(TEXT, 200), ("Pompeo vinse a Farsalo", 502)])
def test_live_concepts_are_checked_against_the_page(tmp_path, quote, status) -> None:
    client, _, _ = client_for(tmp_path, message(proposal(quote)))
    sha = json.loads((SYN / "materials" / "materials.json").read_text(encoding="utf-8"))["materials"][2]["sha256"]
    res = client.post("/internal/v1/oral/concepts", json=pages(sha), headers=AUTH)
    assert res.status_code == status
    if status == 200:
        concept = res.json()["output"]["concepts"][0]
        assert concept["origin"] == "MODEL" and concept["refs"][0]["source_id"] == "s1"


def test_curated_pages_never_call_the_provider(tmp_path) -> None:
    client, fake, _ = client_for(tmp_path, message(proposal(TEXT)))
    concept = concepts_for([1])[0]
    text = " ".join(r.quote for c in concepts_for([1]) for r in c.refs)
    body = ConceptsRequest(request_id=uuid4(), subject="Storia", pages=[
        {"source_id": "s1", "source_sha": concept.refs[0].source_sha, "page_index": 1, "text": text}])
    res = client.post("/internal/v1/oral/concepts", json=body.model_dump(mode="json"), headers=AUTH).json()
    assert res["meta"]["mode"] == "RULES" and len(res["output"]["concepts"]) == 2 and calls(fake) == []
