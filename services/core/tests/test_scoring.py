"""S1-14 · scorer deterministico (nessun database)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from passo_core.scoring import score

SYN = Path(__file__).resolve().parents[3] / "synthetic"


def expected(case: str) -> list[dict]:
    return json.loads((SYN / f"{case}.expected.json").read_text(encoding="utf-8"))["items"]


def replay_fields(case: str) -> list[dict]:
    out = []
    for d in json.loads((SYN / f"{case}.replay.json").read_text(encoding="utf-8"))["drafts"]:
        out.append({k: d[k]["value"] for k in ("kind", "subject", "title", "due", "pages", "exercises")})
    return out


def test_replay_a_with_corrected_title() -> None:
    exam, hw = replay_fields("A")
    exam["title"] = "Dinamica da ripassare"
    s = score([{"status": "CONFIRMED", "deferred": False, "fields": exam},
               {"status": "TO_CONFIRM", "deferred": True, "fields": hw}], expected("A"))
    assert (s.correct_confirmations, s.omissions, s.invented) == (1, 0, 0)


def test_manual_wrong_date_counts_as_invented() -> None:
    exam, hw = replay_fields("B")
    wrong = copy.deepcopy(exam)
    wrong["due"] = {"kind": "KNOWN", "date": "2026-12-18"}
    s = score([{"status": "CONFIRMED", "deferred": False, "fields": wrong},
               {"status": "TO_CONFIRM", "deferred": True, "fields": hw}], expected("B"))
    assert (s.correct_confirmations, s.omissions, s.invented) == (0, 0, 1)


def test_missing_item_and_extra_draft() -> None:
    exam, _ = replay_fields("A")
    extra = {"kind": "STUDY", "subject": "Storia", "title": "x", "due": {"kind": "NONE"}, "pages": None,
             "exercises": None}
    s = score([{"status": "CONFIRMED", "deferred": False, "fields": exam},
               {"status": "CONFIRMED", "deferred": False, "fields": extra}], expected("A"))
    assert s.correct_confirmations == 1
    assert s.omissions == 4  # kind, subject, due, exercises degli esercizi mancanti
    assert s.invented == 3   # kind, subject, due della bozza estranea


def test_discarded_drafts_are_ignored_and_missing_pages_is_omission() -> None:
    exam, hw = replay_fields("A")
    exam["pages"] = None
    s = score([{"status": "CONFIRMED", "deferred": False, "fields": exam},
               {"status": "DISCARDED", "deferred": False, "fields": hw}], expected("A"))
    assert s.correct_confirmations == 0
    assert s.omissions == 1 + 4
