"""CR-004 O4: regole del riscontro (senza database)."""

from __future__ import annotations

import re

from passo_core.domain.oral_review import Point, build


def point(cid: str, first: str, *, relevance: int = 3, ord: int = 0, **extra) -> Point:
    return Point(concept_id=cid, title=f"Punto {cid}", relevance=relevance, ord=ord, first=first, **extra)


def ids(items) -> list[str]:
    return [p.concept_id for p in items]


def test_priorities_contrast_then_relevant_partial_then_relevant_omission() -> None:
    out = build([point("omesso", "NOT_MENTIONED", ord=0), point("minore", "PARTIAL", relevance=1, ord=1),
                 point("dubbio", "TO_VERIFY", ord=2), point("parziale", "PARTIAL", ord=3),
                 point("contrario", "CONTRAST", relevance=1, ord=4)])
    assert ids(out["priorities"]) == ["contrario", "parziale"]
    assert ids(out["others"]) == ["omesso", "minore", "dubbio"] and out["good"] == []


def test_at_most_two_priorities_and_three_good_and_nothing_is_lost() -> None:
    points = [point(f"o{i}", "NOT_MENTIONED", ord=i) for i in range(5)] + [
        point(f"g{i}", "EXPOSED", ord=5 + i) for i in range(4)]
    out = build(points)
    assert len(out["priorities"]) == 2 and len(out["good"]) == 3
    assert sorted(ids([*out["good"], *out["priorities"], *out["others"]])) == sorted(p.concept_id for p in points)


def test_without_anything_good_it_only_describes_what_was_touched() -> None:
    out = build([point("a", "PARTIAL", mentioned=True), point("b", "NOT_MENTIONED", ord=1)])
    assert out["headline"] == "Hai parlato di: Punto a."
    empty = build([point("a", "NOT_MENTIONED")])["headline"]
    assert "non ho riconosciuto" in empty
    for text in (out["headline"], empty):
        assert not re.search(r"\d|%|bravo|ottimo", text, re.IGNORECASE)


def test_the_question_first_hears_about_what_was_not_said() -> None:
    out = build([point("parziale", "PARTIAL", ord=0), point("omesso", "NOT_MENTIONED", ord=1, question="Che cosa?")])
    assert out["next"] == {"conceptId": "omesso", "questionText": "Che cosa?", "reason": "NOT_MENTIONED"}
    out = build([point("omesso", "NOT_MENTIONED"), point("contrario", "CONTRAST", ord=1)])
    assert out["next"]["conceptId"] == "contrario"
    assert out["next"]["questionText"] == "Racconta con parole tue: Punto contrario."


def test_follow_up_keeps_the_first_answer_and_is_not_asked_again() -> None:
    out = build([point("a", "NOT_MENTIONED", after="EXPOSED"), point("b", "PARTIAL", ord=1, after="PARTIAL")])
    assert ids(out["good"]) == ["a"] and out["good"][0].first == "NOT_MENTIONED"
    assert ids(out["priorities"]) == ["b"] and out["next"] is None


def test_contested_and_conflicting_sources_have_no_effects() -> None:
    out = build([point("a", "CONTRAST", contested=True),
                 point("b", "TO_VERIFY", ord=1, reason="SOURCE_CONFLICT")])
    assert ids(out["contested"]) == ["a"] and ids(out["priorities"]) == ["b"] and out["next"] is None
