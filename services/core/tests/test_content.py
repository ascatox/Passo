"""B13 · contenuti curati: il risultato non compare negli aiuti né in ciò che riceve il client."""

from __future__ import annotations

import json

from passo_contracts.api import HelpKind
from passo_core import content


def test_pack_is_valid_and_complete() -> None:
    p = content.pack()
    assert len(p.exercises) >= 3
    assert all(set(s.helps) == set(content.CURATED_KINDS) for e in p.exercises for s in e.steps)


def test_reference_case_20n_5kg() -> None:
    ex = content.exercise("fis-newton-01")
    assert "20 N" in ex.statement and "5 kg" in ex.statement
    first = ex.steps[0]
    assert first.title == "Trova i dati"
    assert first.helps[HelpKind.HINT] == "Quale grandezza si misura in newton?"  # Baseline, caso didattico
    assert ex.steps[1].helps[HelpKind.FORMULA].startswith("F = m × a")


def test_no_result_reaches_the_client() -> None:
    for e in content.pack().exercises:
        public = json.dumps(content.exercise(e.id).model_dump(mode="json", by_alias=True), ensure_ascii=False)
        assert content.leaks(public, e.forbidden) == [], e.id
        assert "answer" not in public and "forbidden" not in public


def test_first_hint_never_shows_4_ms2() -> None:
    ex = content.exercise("fis-newton-01")
    for step in ex.steps:
        for text in step.helps.values():
            assert not content.leaks(text, ["4 m/s²"]), text


def test_leak_detection_handles_formats() -> None:
    assert content.leaks("Il risultato è 4 m/s^2", ["4 m/s²"]) == ["4 m/s²"]
    assert content.leaks("a = 4,0 m/s²", ["4.0 m/s"]) == ["4.0 m/s"]
    assert content.leaks("Con 12 N e 4 kg trovi 3 m/s²", ["4 m/s²"]) == []
