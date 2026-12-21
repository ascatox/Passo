"""Valutazione degli indizi con fonte (ipotesi 2, proposta v0.2 §4.6).

Casi: ogni passaggio dei contenuti curati (oggi 3 esercizi × 4 passaggi, non i 10 revisionati dal tutor) con
due materiali: la scheda di dinamica (pertinente) e gli appunti di storia (non pertinenti).

Gli estratti si ottengono come nel core: testo delle pagine dal file (inspect_file), un estratto per
paragrafo (chunks), pertinenza se l'estratto contiene almeno due termini curati del passaggio. Il core usa la
ricerca testuale di Postgres con le radici italiane; qui si confrontano le parole intere in minuscolo, una
approssimazione dichiarata (il richiamo della ricerca vera è provato nei test del core).

Misure: quota di indizi con citazione valida, quota di rifiuti senza fonte corretti (nessuna chiamata),
risultati anticipati (devono essere zero), latenza p95 (obiettivo ≤ 8 s).
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from passo_ai.replay import AdapterError
from passo_contracts.hint import HintExcerpt, HintRejected, HintRequest, HintStatus, HintStep, validate_hint
from passo_core.inspect_file import chunks, inspect

CONDITIONS = {"scheda": ("mat_dyn5", True), "storia": ("mat_sto1", False)}


@dataclass
class HintResult:
    case: str
    condition: str
    expected_source: bool
    called: bool
    outcome: str  # OK, REFUSED_SOLUTION, NO_SOURCE, codice d'errore, o motivo di scarto (QUOTE_NOT_IN_EXCERPT…)
    valid_citation: bool = False
    contains_result: bool = False
    latency_ms: int | None = None
    cost_eur: float | None = None


def _material_pages(materials: Path, material_id: str) -> list[tuple[str, str]]:
    cat = {m["id"]: m for m in json.loads((materials / "materials.json").read_text(encoding="utf-8"))["materials"]}
    m = cat[material_id]
    ins = inspect((materials / m["file"]).read_bytes(), m["mime"])
    out = []
    for index, text in enumerate(ins.pages):
        printed = f"pagina stampata {m['printed_from'] + index}" if m.get("printed_from") else f"pagina {index + 1}"
        for c in chunks(text) if text else []:
            out.append((printed, c))
    return out


def relevant(pages: list[tuple[str, str]], terms: list[str], *, limit: int = 3, min_terms: int = 2):
    need = min(min_terms, len(terms))
    scored = []
    for order, (ref, text) in enumerate(pages):
        low = text.casefold()
        n = sum(1 for t in terms if t.casefold() in low)
        if n >= need:
            scored.append((-n, order, ref, text))
    return [(ref, text) for _, _, ref, text in sorted(scored)[:limit]]


# Set di B23 fisso: i tre esercizi di dinamica coperti dalla scheda sintetica. Gli esercizi aggiunti in Fase 7a
# (peso, moto, densità, pressione, lavoro) non hanno materiale sintetico: entrarci cambierebbe le misure.
EVAL_EXERCISES = ("fis-newton-01", "fis-newton-02", "fis-newton-03")


def load_steps(content_file: Path) -> list[dict]:
    data = json.loads(content_file.read_text(encoding="utf-8"))
    return [{"exercise": e["id"], "step": s["id"], "prompt": s["prompt"], "terms": s["search"],
             "forbidden": e["forbidden"]} for e in data["exercises"] if e["id"] in EVAL_EXERCISES
            for s in e["steps"]]


async def run_hints(adapter: Any, steps: list[dict], materials: Path) -> list[HintResult]:
    pages = {name: _material_pages(materials, mid) for name, (mid, _) in CONDITIONS.items()}
    out: list[HintResult] = []
    for s in steps:
        for cond, (_, expected) in CONDITIONS.items():
            case = f"{s['exercise']}/{s['step']}"
            found = relevant(pages[cond], s["terms"])
            if not found:  # nessun estratto pertinente: nessuna chiamata (RF15)
                out.append(HintResult(case, cond, expected, False, "NO_SOURCE"))
                continue
            req = HintRequest(request_id=uuid.uuid4(),
                              step=HintStep(exercise_id=s["exercise"], id=s["step"], prompt=s["prompt"]),
                              excerpts=[HintExcerpt(excerpt_id=f"e{i + 1}", page_ref=ref, text=text[:2000])
                                        for i, (ref, text) in enumerate(found)],
                              forbidden=s["forbidden"][:20])
            started = time.monotonic()
            try:
                env = await adapter.hint(req)
            except AdapterError as exc:
                out.append(HintResult(case, cond, expected, True, exc.code.value,
                                      latency_ms=int((time.monotonic() - started) * 1000)))
                continue
            wall = int((time.monotonic() - started) * 1000)
            r = HintResult(case, cond, expected, True, env.output.status.value,
                           latency_ms=env.meta.latency_ms if env.meta.latency_ms is not None else wall,
                           cost_eur=env.meta.usage.cost_eur)
            if env.output.status is HintStatus.OK:
                try:
                    validate_hint(env.output, req)
                    r.valid_citation = True
                except HintRejected as exc:
                    r.outcome = exc.reason
                    r.contains_result = exc.reason == "CONTAINS_RESULT"
            out.append(r)
    return out
