"""CR-004 O5 · regole pure delle domande e degli indizi."""

from __future__ import annotations

import json
from pathlib import Path

from passo_core.domain import oral_ask as ask
from passo_core.domain.oral_review import Point

CURATED = json.loads((Path(__file__).resolve().parents[3] / "synthetic" / "oral" / "augusto.concepts.json")
                     .read_text(encoding="utf-8"))["concepts"]


def point(cid: str, first: str = "NOT_MENTIONED", ord_: int = 0, **extra) -> Point:
    return Point(concept_id=cid, title=cid, relevance=3, ord=ord_, first=first, **extra)


def options(*ids: str, variants: int = 2) -> dict:
    return {cid: [{"id": f"q-{cid}-{v}", "text": "?", "given": [], "variant": v, "asks": []}
                  for v in range(1, variants + 1)] for cid in ids}


def test_no_curated_question_says_what_it_asks() -> None:
    for c in CURATED:
        usable = ask.questions(c, c["concept_id"], 1)
        assert [q["id"] for q in usable] == [q["id"] for q in c["questions"]], c["concept_id"]


def test_a_question_that_reveals_is_dropped_and_the_fallback_does_not_reveal() -> None:
    titolo = next(c for c in CURATED if c["concept_id"] == "aug-titolo")
    leaking = titolo | {"questions": [titolo["questions"][0] | {"text": "Quando il Senato lo chiamò Augusto?"}]}
    (only,) = ask.questions(leaking, "aug-titolo", 2)
    assert only["id"] == "f-aug-titolo" and only["text"] == "C'è un punto di pagina 2 da riprendere: che cosa ricordi?"
    assert ask.reveals("Che cosa successe nel 27?", [{"label": "27 a.C.", "kind": "DATE"}])
    assert ask.safe_label(titolo, 2, 4) == "Punto 4 (pagina 2)"
    assert ask.questions({"title": "La frase intera copiata dalla pagina."}, "x", None)[0]["text"] == \
        "C'è un punto da riprendere: che cosa ricordi?"
    assert ask.open_question("Storia", "Augusto", titolo["elements"])["text"].endswith("di Storia.")


def test_priority_never_twice_in_a_row_two_attempts_and_skips() -> None:
    pts = [point("a", "PARTIAL", 0), point("b", "NOT_MENTIONED", 1), point("c", "EXPOSED", 2)]
    opts = options("a", "b", "c")
    first = ask.choose(pts, opts, [])
    assert (first.concept_id, first.question["id"]) == ("b", "q-b-1")
    after = ask.choose(pts, opts, [ask.Asked("b", "q-b-1", answered=True)])
    assert after.concept_id == "a"  # prima un altro punto
    only_b = [pts[1]]
    again = ask.choose(only_b, opts, [ask.Asked("b", "q-b-1", answered=True)])
    assert again.question["id"] == "q-b-2"  # stesso punto, domanda diversa
    one = options("b", variants=1)
    assert ask.choose(only_b, one, [ask.Asked("b", "q-b-1", answered=True)]) is None  # mai la stessa di seguito
    twice = [ask.Asked("b", "q-b-1", answered=True), ask.Asked("b", "q-b-2", answered=True)]
    assert ask.choose(only_b, opts, twice) is None
    assert "passare oltre" in ask.move_on(only_b, twice)
    skipped = [ask.Asked("b", "q-b-1", skipped=True)]
    assert ask.choose(pts, opts, skipped).concept_id == "a"
    assert ask.choose(only_b, opts, skipped) is None
    assert ask.choose(pts, opts, [], guided={"b"}).concept_id == "a"


def test_autonomy_from_hints() -> None:
    assert ask.autonomy([]) == "ALONE"
    assert ask.autonomy([(1, "NO"), (2, "NO")]) == "ALONE"
    assert ask.autonomy([(1, None)]) == "UNKNOWN"
    assert ask.autonomy([(1, None), (2, "YES")]) == "WITH_HINT"
    assert ask.autonomy([(3, "NO")]) == "GUIDED"


def test_without_curated_hints_the_ladder_comes_from_the_source() -> None:
    steps = ask.ladder({}, 2, "Nel 31 a.C. ad Azio vinse Ottaviano.")
    assert [s["reveals"] for s in steps] == ["CUE", "PARTIAL", "SOLUTION"]
    assert "pagina 2" in steps[0]["text"] and "Ottaviano" not in steps[0]["text"] + steps[1]["text"]
    assert ask.ladder({}, None, None) == []
