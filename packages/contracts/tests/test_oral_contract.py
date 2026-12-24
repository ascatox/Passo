"""Contratti di «Ripeti con Passo»: i validatori usati da ai e core (CR-004 O2/O3)."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from passo_contracts.oral import (
    CompareOutput,
    CompareRequest,
    Concept,
    ConceptsOutput,
    ConceptsRequest,
    Observation,
    ObservationStatus,
    OralRejected,
    Reason,
    validate_compare,
    validate_concepts,
)

SHA = "a" * 64
PAGE = "Nel 31 a.C. ad Azio Ottaviano sconfisse\nAntonio."
QUOTE = "Nel 31 a.C. ad Azio Ottaviano sconfisse Antonio."


def concept(**over) -> dict:
    return {"concept_id": "azio", "title": "Azio", "idea": QUOTE, "relevance": 3, "origin": "CURATED",
            "elements": [{"id": "azio-el", "kind": "PLACE", "label": "Azio", "any_of": [], "essential": True}],
            "relations": [],
            "refs": [{"source_id": "s1", "source_sha": SHA, "page_index": 0, "quote": QUOTE}]} | over


def concepts_request() -> ConceptsRequest:
    return ConceptsRequest(request_id=uuid4(), subject="Storia",
                           pages=[{"source_id": "s1", "source_sha": SHA, "page_index": 0, "text": PAGE}])


def request(**turn) -> CompareRequest:
    return CompareRequest(
        request_id=uuid4(), concepts=[concept()],
        turns=[{"turn_id": "t1", "revision": 1, "segments": [
            {"segment_id": "g1", "text": "Ad Azio vinse Ottaviano."},
            {"segment_id": "g2", "text": "Antonio perse.", "unresolved": True}]} | turn])


def observation(**over) -> Observation:
    return Observation.model_validate({
        "concept_id": "azio", "turn_id": "t1", "status": "EXPOSED", "reason": "ALL_PRESENT",
        "student_quotes": [{"segment_id": "g1", "quote": "Ad Azio vinse Ottaviano."}],
        "source_quotes": [{"source_id": "s1", "page_index": 0, "quote": "ad Azio Ottaviano sconfisse Antonio"}],
    } | over)


def check(obs: Observation, req: CompareRequest | None = None) -> Observation:
    return validate_compare(CompareOutput(observations=[obs]), req or request()).observations[0]


def test_valid_observation_is_kept() -> None:
    assert check(observation()).status is ObservationStatus.EXPOSED


@pytest.mark.parametrize("quotes", [
    [],
    [{"segment_id": "g1", "quote": "Ad Azio vinse Antonio."}],  # parole mai dette
    [{"segment_id": "zz", "quote": "Ad Azio"}],  # segmento inesistente
    [{"segment_id": "g2", "quote": "Antonio perse."}],  # parte irrisolta
    [{"segment_id": "g1", "quote": "   "}],
])
def test_without_a_real_passage_the_status_drops_to_verify(quotes) -> None:
    for status in ("EXPOSED", "PARTIAL", "CONTRAST"):
        out = check(observation(status=status, student_quotes=quotes))
        assert out.status is ObservationStatus.TO_VERIFY and out.reason is Reason.NO_VALID_QUOTE
        assert out.student_quotes == []


def test_contrast_needs_the_source_sentence_too() -> None:
    out = check(observation(status="CONTRAST", reason="REVERSED_RELATION", source_quotes=[
        {"source_id": "s1", "page_index": 0, "quote": "Antonio sconfisse Ottaviano"}]))
    assert out.status is ObservationStatus.TO_VERIFY and out.source_quotes == []


def test_quotes_from_a_turn_about_another_point_do_not_count() -> None:
    req = request(concept_id="altro")
    assert check(observation(), req).status is ObservationStatus.TO_VERIFY


def test_unknown_missing_ids_are_removed() -> None:
    assert check(observation(status="PARTIAL", missing=["azio-el", "boh"])).missing == ["azio-el"]


@pytest.mark.parametrize(("observations", "reason"), [
    ([observation(concept_id="filippi")], "UNKNOWN_CONCEPT"),
    ([observation(), observation()], "DUPLICATE_CONCEPT"),
    ([observation(turn_id="t9")], "UNKNOWN_TURN"),
])
def test_structural_errors_reject_the_answer(observations, reason) -> None:
    with pytest.raises(OralRejected) as exc:
        validate_compare(CompareOutput(observations=observations), request())
    assert exc.value.reason == reason


def test_concept_quotes_must_be_on_the_received_page() -> None:
    req = concepts_request()
    validate_concepts(ConceptsOutput(concepts=[concept()]), req)  # la frase attraversa un a capo
    for ref, reason in (({"page_index": 1}, "UNKNOWN_PAGE"), ({"source_sha": "b" * 64}, "UNKNOWN_PAGE"),
                        ({"quote": "Ottaviano sconfisse Cesare"}, "QUOTE_NOT_IN_PAGE")):
        bad = concept(refs=[concept()["refs"][0] | ref])
        with pytest.raises(OralRejected, match=reason):
            validate_concepts(ConceptsOutput(concepts=[bad]), req)


def test_references_inside_a_concept_must_exist() -> None:
    relation = {"id": "r1", "kind": "DEFEATS", "subjects": ["nessuno"], "label": "x"}
    with pytest.raises(ValidationError):
        Concept.model_validate(concept(relations=[relation]))
    question = {"id": "q1", "text": "Che cosa?", "variant": 1, "asks": ["nessuno"]}
    with pytest.raises(ValidationError):
        Concept.model_validate(concept(questions=[question]))
