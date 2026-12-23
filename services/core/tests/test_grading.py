"""CR-003 I8 · AL06: numeri all'italiana, unità equivalenti, grandezze incompatibili. Funzione pura."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from passo_contracts.api import AnswerIssue as I
from passo_contracts.api import Outcome as O
from passo_core import content
from passo_core.domain.grading import Solution, grade

ACC, MASS, FORCE = Solution(4, "m/s²"), Solution(4, "kg"), Solution(58.8, "N")
KM, DENS, PA = Solution(1000, "m"), Solution(2.7, "g/cm³"), Solution(2000, "Pa")


@pytest.mark.parametrize(("text", "sol"), [
    ("4 m/s²", ACC), ("4,0 m/s^2", ACC), ("4.0 m/s2", ACC), ("4m/s²", ACC), ("a = 4 m/s²", ACC), ("4 N/kg", ACC),
    ("4 m s⁻²", ACC), ("4 m·s^-2", ACC), ("4 metri al secondo quadrato", ACC), ("400 cm/s²", ACC), ("  4  M/S² ", ACC),
    ("4000 g", MASS), ("4 KG", MASS), ("4 chili", MASS), ("4,00 kg.", MASS),
    ("58,8 N", FORCE), ("58.8 n", FORCE), ("59 N", FORCE), ("58,8 kg·m/s²", FORCE), ("0,0588 kN", FORCE),
    ("1.000 m", KM), ("1 000 m", KM), ("1 km", KM), ("1×10³ m", KM),
    ("1,0 x 10^3 m", KM), ("1e3 m", KM), ("2,7 g/cm³", DENS), ("2700 kg/m³", DENS), ("2 kPa", PA), ("2.000 Pa", PA),
    ("2000 N/m²", PA),
])
def test_al06_equivalent_notations_are_correct(text: str, sol: Solution) -> None:
    g = grade(text, sol)
    assert (g.outcome, g.issue) == (O.CORRECT, None)


@pytest.mark.parametrize(("text", "issue"), [
    ("4 kg", I.UNIT_INCOMPATIBLE), ("4 m/s", I.UNIT_INCOMPATIBLE), ("4 s", I.UNIT_INCOMPATIBLE),
    ("4", I.UNIT_MISSING), ("a = 4", I.UNIT_MISSING), ("4 pippo", I.UNIT_UNKNOWN), ("4 m//s", I.UNIT_UNKNOWN),
    ("quattro m/s²", I.NUMBER_UNREADABLE), ("m/s²", I.NUMBER_UNREADABLE), ("1,2,3 m/s²", I.NUMBER_UNREADABLE),
    ("20/5 m/s²", I.UNIT_UNKNOWN), ("4 e 5 m/s²", I.UNIT_UNKNOWN), ("4e99 m/s²", I.NUMBER_UNREADABLE),
])
def test_al06_what_cannot_be_compared_asks_a_correction_and_is_not_wrong(text: str, issue: I) -> None:
    g = grade(text, ACC)
    assert (g.outcome, g.issue, g.normalized) == (O.NOT_ASSESSED, issue, None)


def test_wrong_number_partial_unit_and_empty() -> None:
    assert grade("100 m/s²", ACC).outcome is O.WRONG
    assert grade("0.004 m/s²", ACC).outcome is O.WRONG  # non è «0004»
    assert grade("-4 m/s²", ACC).outcome is O.WRONG
    assert grade("4 km/s²", ACC).outcome is O.PARTIAL
    assert grade("5 g", Solution(5, "kg")).outcome is O.PARTIAL
    assert grade("   ", ACC) == grade("", ACC)
    assert grade("", ACC).outcome is O.NOT_ASSESSED
    assert grade("4000 g", MASS).normalized == "4 kg"


@given(st.text(max_size=60))
def test_any_text_gets_a_grade(text: str) -> None:
    g = grade(text, ACC)
    assert (g.outcome is O.NOT_ASSESSED) == (g.normalized is None)


def test_every_exercise_has_a_curated_solution() -> None:
    for e in content.pack().exercises:
        assert content.grade(e.id, f"{e.solution.value} {e.solution.unit}").outcome is O.CORRECT
