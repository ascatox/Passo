"""B03 · Contratti: replay A e B validi, casi negativi obbligatori (docs/Contratti.md), errori senza input (S1-10)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from passo_contracts.extraction import ExtractionResult, validate_extraction

ROOT = Path(__file__).resolve().parents[3]
SYN = ROOT / "synthetic"
CANARY = "CANARY-PASSO-7Q2"


def load(case: str) -> dict:
    return json.loads((SYN / f"{case}.replay.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", ["A", "B"])
def test_replay_samples_are_valid(case: str) -> None:
    result = validate_extraction(load(case), page_count=1)
    assert len(result.drafts) == 2
    exam, homework = result.drafts
    assert exam.kind.value == "EXAM"
    assert exam.due.value.kind == "KNOWN"
    assert homework.due.value.kind == "UNKNOWN"
    assert [i.value for i in homework.issues] == ["MISSING_DUE_DATE"]


def test_replay_quotes_appear_in_transcripts() -> None:
    for case in ("A", "B"):
        text = (SYN / f"{case}.txt").read_text(encoding="utf-8")
        for d in load(case)["drafts"]:
            for name in ("kind", "subject", "title", "due", "pages", "exercises"):
                for ev in d[name]["evidence"]:
                    assert ev["quote"] in text, (case, name, ev["quote"])


def mutate(path: list, value, *, delete: bool = False) -> dict:
    data = copy.deepcopy(load("A"))
    node = data
    for key in path[:-1]:
        node = node[key]
    if delete:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return data


def _twenty_one() -> dict:
    data = load("A")
    base = data["drafts"][0]
    data["drafts"] = []
    for i in range(21):
        d = copy.deepcopy(base)
        d["slot"] = i
        data["drafts"].append(d)
    return data


NEGATIVE_CASES = {
    "orario 29:59": mutate(["drafts", 0, "due", "value", "time"], "29:59"),
    "orario 24:00": mutate(["drafts", 0, "due", "value", "time"], "24:00"),
    "data 2026-02-30": mutate(["drafts", 0, "due", "value", "date"], "2026-02-30"),
    "UNKNOWN con data": mutate(["drafts", 1, "due", "value"], {"kind": "UNKNOWN", "date": "2026-12-20"}),
    "NONE con orario": mutate(["drafts", 1, "due", "value"], {"kind": "NONE", "time": "10:00"}),
    "KNOWN senza data": mutate(["drafts", 0, "due", "value"], {"kind": "KNOWN"}),
    "EVIDENCE senza citazione": mutate(["drafts", 0, "title", "evidence"], []),
    "EVIDENCE con citazione vuota": mutate(["drafts", 0, "title", "evidence", 0, "quote"], "   "),
    "INFERENCE senza nota": mutate(["drafts", 1, "kind", "inference_note"], None, delete=True),
    "MISSING con valore": mutate(["drafts", 0, "exercises", "value"], ["1"]),
    "pagina fuori intervallo": mutate(["drafts", 0, "title", "evidence", 0, "page_index"], 1),
    "intervallo invertito": mutate(["drafts", 0, "pages", "value"], {"from": 148, "to": 125}),
    "pagina zero": mutate(["drafts", 0, "pages", "value"], {"from": 0, "to": 3}),
    "oltre 200 pagine": mutate(["drafts", 0, "pages", "value"], {"from": 1, "to": 201}),
    "status estraneo": mutate(["drafts", 0, "status"], "CONFIRMED"),
    "campo di conferma nel campo": mutate(["drafts", 0, "title", "confirmed"], True),
    "slot duplicato": mutate(["drafts", 1, "slot"], 0),
    "slot 20": mutate(["drafts", 1, "slot"], 20),
    "tipo sconosciuto": mutate(["drafts", 0, "kind", "value"], "LESSON"),
    "issue sconosciuta": mutate(["drafts", 1, "issues"], ["PLEASE_CONFIRM"]),
    "extra alla radice": mutate(["auto_confirm"], True),
    "21 bozze": _twenty_one(),
}


@pytest.mark.parametrize("name", list(NEGATIVE_CASES))
def test_negative_cases_are_rejected(name: str) -> None:
    with pytest.raises(ValidationError):
        validate_extraction(NEGATIVE_CASES[name], page_count=1)


@pytest.mark.parametrize("name", list(NEGATIVE_CASES))
def test_errors_never_echo_input(name: str) -> None:
    """S1-10: con il canarino in un campo testo, né str(errore) né errors() lo contengono."""
    data = copy.deepcopy(NEGATIVE_CASES[name])
    if isinstance(data.get("drafts"), list) and data["drafts"]:
        data["drafts"][-1]["subject"]["value"] = CANARY
    with pytest.raises(ValidationError) as exc:
        ExtractionResult.model_validate(data, context={"page_count": 1})
    assert CANARY not in str(exc.value)
    assert CANARY not in json.dumps(exc.value.errors(include_input=False, include_url=False), default=str)
    assert CANARY not in exc.value.json(include_input=False)


def test_invalid_never_yields_partial_result() -> None:
    data = mutate(["drafts", 1, "slot"], 0)
    result = None
    with pytest.raises(ValidationError):
        result = validate_extraction(data, page_count=1)
    assert result is None
