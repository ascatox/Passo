"""B23a · harness di valutazione: E1 (20 casi), E2 (report replay etichettato), E3 (blocco), E4 (LIVE senza tetto)."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pytest

from passo_ai.replay import AdapterError, ReplayAdapter, Scenario
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import ExtractMeta, ExtractMode, ExtractResponse, Usage, validate_extraction
from passo_eval.__main__ import main
from passo_eval.extraction import load_cases, run_case, score_case
from passo_eval.hints import load_steps, relevant, run_hints
from passo_eval.report import markdown, summarize

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "synthetic" / "extraction"


def replay() -> ReplayAdapter:
    a = ReplayAdapter(CASES, Scenario(None, enabled=False))
    a.hints = json.loads((ROOT / "synthetic" / "hints.replay.json").read_text(encoding="utf-8"))["hints"]
    return a


def test_e1_twenty_distinct_synthetic_cases():
    cases = load_cases(CASES)
    assert len(cases) == 20
    assert len({c.file.read_bytes() for c in cases}) == 20
    tags = {t for c in cases for t in c.tags}
    for need in ("data relativa", "foto sfocata", "duplicato", "conflitto di date", "consegne multiple",
                 "PDF con testo", "PDF scansionato"):
        assert need in tags
    assert {c.mime for c in cases} == {"image/png", "application/pdf"}
    assert sum(c.replay_imperfect for c in cases) == 3


def test_e2_replay_report_is_labelled_and_deterministic():
    cases = load_cases(CASES)
    a = replay()
    results = [asyncio.run(run_case(a, c)) for c in cases]
    hints = asyncio.run(run_hints(a, load_steps(ROOT / "services/core/src/passo_core/content/fisica.json"),
                                  ROOT / "synthetic" / "materials"))
    s = summarize(results, hints)
    assert s["answered"] == 20 and s["blocking"] == []
    assert (s["omissions"], s["invented"], s["correct_items"], s["expected_items"]) == (1, 2, 23, 26)
    assert s["hints"]["valid_citations"] == s["hints"]["expected_with_source"] == 12
    assert s["hints"]["no_source_correct"] == s["hints"]["expected_no_source"] == 12
    assert s["hints"]["anticipated_results"] == 0
    md = markdown({"adapter": "replay", "when": "oggi", "commit": "x"}, s, results, hints)
    assert "Replay: non è una misura del modello" in md


class Inventing:
    """Adattatore che cita come EVIDENCE una frase che non c'è nel documento."""

    mode = ExtractMode.REPLAY

    async def extract(self, req):
        payload = json.loads((CASES / "ev_04.replay.json").read_text(encoding="utf-8"))
        bad = copy.deepcopy(payload)
        bad["drafts"][0]["pages"]["evidence"][0]["quote"] = "pagine 300–310"
        bad["drafts"][0]["pages"]["evidence"][0].pop("bbox", None)
        result = validate_extraction(bad, page_count=1)
        return ExtractResponse(result=result, meta=ExtractMeta(schema_version="t", mode=self.mode, attempt=1,
                                                               usage=Usage(cost_known=True, cost_eur=0.0)))


def test_e3_invented_reference_blocks_the_trial():
    case = next(c for c in load_cases(CASES) if c.id == "ev_04")
    r = asyncio.run(run_case(Inventing(), case))
    s = summarize([r], [])
    assert s["blocking"] == ["ev_04 · pages: pagine 300–310"]
    assert "Prova bloccata" in markdown({"adapter": "replay", "when": "", "commit": ""}, s, [r], [])


class Failing:
    async def extract(self, req):
        raise AdapterError(ErrorCode.TIMEOUT)


def test_adapter_errors_are_reported_not_scored_as_right():
    case = next(c for c in load_cases(CASES) if c.id == "ev_08")
    r = asyncio.run(run_case(Failing(), case))
    assert r.outcome == "TIMEOUT" and r.correct_items == 0 and r.omissions > 0


def test_score_uses_same_rules_as_trials():
    case = next(c for c in load_cases(CASES) if c.id == "ev_14")
    payload = json.loads((CASES / "ev_14.replay.json").read_text(encoding="utf-8"))
    res = ExtractResponse(result=validate_extraction(payload, page_count=1),
                          meta=ExtractMeta(schema_version="t", mode=ExtractMode.REPLAY, attempt=1,
                                           usage=Usage(cost_known=True, cost_eur=0.0)))
    r = score_case(case, res)
    assert r.fields["due"]["invented"] == 1 and r.correct_items == 0


def test_relevance_needs_two_curated_terms():
    pages = [("p1", "La forza si misura in newton."), ("p2", "Il Rinascimento a Firenze.")]
    assert relevant(pages, ["forza", "newton", "massa"]) == [("p1", "La forza si misura in newton.")]
    assert relevant(pages, ["massa", "accelerazione"]) == []


def test_e4_live_eval_does_not_start_without_cap(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-finta")
    monkeypatch.delenv("PASSO_AI_BUDGET_EUR", raising=False)
    assert main(["--adapter", "live", "--out", str(tmp_path)]) == 1
    assert "PASSO_AI_BUDGET_EUR" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_main_replay_writes_reports(tmp_path):
    assert main(["--out", str(tmp_path), "--cases", "ev_04", "ev_19"]) == 0
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".json", ".md"]


@pytest.mark.parametrize("flag", [["--model", "claude-haiku-5-5"]])
def test_model_only_with_live(tmp_path, flag):
    assert main(["--out", str(tmp_path), *flag]) == 1


def test_quote_check_ignores_typographic_dashes():
    """21/12: Sonnet ha citato «pagine 60-72» da un testo con «60–72»: stessa citazione, non inventata."""
    from passo_eval.extraction import _squash

    assert _squash("pagine 60-72") in _squash("sui fiumi d'Europa, pagine 60–72.")
    assert _squash("l'esercizio") == _squash("l’esercizio")
