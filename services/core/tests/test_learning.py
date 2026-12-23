"""CR-003 I7 · catalogo delle competenze: associazioni scritte a mano, prerequisiti senza cicli."""

from __future__ import annotations

import pytest

from passo_core import content, learning


def _changed(**by_id: dict) -> learning.SkillCatalog:
    c = learning.catalog().model_dump()
    for s in c["skills"]:
        s.update(by_id.get(s["id"].replace("-", "_"), {}))
    return learning.SkillCatalog.model_validate(c)


def test_catalog_is_valid_with_three_physics_skills_and_exercises() -> None:
    linked = {s.title: s.exerciseId for s in learning.catalog().skills if s.exerciseId}
    assert linked == {"Ricavare l'accelerazione": "fis-newton-01", "Ricavare la massa": "fis-newton-03",
                      "Calcolare la forza": "fis-newton-02"}
    assert all(s.subject == "Fisica" and s.description for s in learning.catalog().skills)


def test_linked_exercise_really_asks_for_that_quantity() -> None:
    asks = {"fis-ricavare-accelerazione": "Quanto vale l'accelerazione", "fis-ricavare-massa": "Quanto vale la massa",
            "fis-calcolare-forza": "Quanto vale la forza risultante"}
    for s in learning.catalog().skills:
        if s.exerciseId:
            assert asks[s.id] in content.exercise(s.exerciseId).statement


@pytest.mark.parametrize(("change", "why"), [
    ({"fis_riconoscere_risultante": {"prerequisites": ["fis-ricavare-massa"]}}, "cycle"),
    ({"fis_ricavare_massa": {"prerequisites": ["fis-ignota"]}}, "sconosciuti"),
    ({"fis_ricavare_massa": {"exerciseId": "fis-ignoto"}}, "assente"),
    ({"fis_ricavare_massa": {"subject": "Chimica"}}, "altra materia"),
    ({"fis_ricavare_massa": {"exerciseId": "fis-newton-01"}}, "una sola abilità"),
    ({"fis_ricavare_massa": {"id": "fis-calcolare-forza"}}, "duplicate"),
])
def test_broken_catalog_is_rejected(change: dict, why: str) -> None:
    with pytest.raises(ValueError, match=why):
        learning.validate(_changed(**change))
