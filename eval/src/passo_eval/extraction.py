"""Valutazione dell'estrazione (B23, proposta v0.2 §4.6) sui 20 casi di synthetic/extraction.

Per adattatore e modello: esattezza per campo, omissioni, dati inventati, quota di campi da verificare
(base INFERENCE o MISSING), latenza p50/p95, costo per caso e per consegna corretta.

Abbinamento e confronto dei campi seguono le stesse regole dello scorer delle prove (passo_core.scoring),
così una misura dell'harness e una prova nell'app contano allo stesso modo.

Blocco della prova (§4.6): se un campo con base EVIDENCE cita una frase che non c'è nel documento, il sistema
presenta come verificato un riferimento inventato. La conferma automatica non è possibile per costruzione:
il contratto non ha campi di conferma e ogni bozza la conferma una persona nel core.
"""

from __future__ import annotations

import base64
import json
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from passo_ai.replay import AdapterError
from passo_contracts.extraction import ExtractRequest, ExtractResponse
from passo_core.scoring import SCORED_FIELDS, _norm, _overlap

ALL_FIELDS = ("kind", "subject", "title", "due", "pages", "exercises")


@dataclass(frozen=True)
class EvalCase:
    id: str
    label: str
    file: Path
    mime: str
    pages: int
    received_on: date
    transcript: str
    expected: list[dict]
    tags: list[str]
    replay_imperfect: bool


def load_cases(root: Path) -> list[EvalCase]:
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    out = []
    for c in catalog["cases"]:
        out.append(EvalCase(
            id=c["id"], label=c["label"], file=(root / c["file"]).resolve(), mime=c["mime"], pages=c["pages"],
            received_on=date.fromisoformat(c["received_on"]),
            transcript=(root / c["transcript"]).read_text(encoding="utf-8"),
            expected=json.loads((root / c["expected"]).read_text(encoding="utf-8"))["items"],
            tags=c.get("tags", []), replay_imperfect=bool(c.get("replay_imperfect"))))
    return out


# Varianti tipografiche che il modello riscrive in forma semplice (60–72 → 60-72, l’ → l'): stessa citazione.
_TYPO = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-",
                       "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00ab": '"', "\u00bb": '"'})


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).translate(_TYPO)).strip().casefold()


@dataclass
class CaseResult:
    case: str
    label: str
    tags: list[str]
    outcome: str  # OK o codice d'errore
    latency_ms: int | None = None
    cost_eur: float | None = None
    cost_known: bool = True
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str | None = None
    expected_items: int = 0
    drafts: int = 0
    fields: dict[str, dict[str, int]] = field(default_factory=dict)  # campo -> esatti/omessi/inventati
    omissions: int = 0
    invented: int = 0
    correct_items: int = 0
    to_check: int = 0  # campi dedotti, o mancanti perché illeggibili o ambigui
    total_fields: int = 0
    invented_references: list[str] = field(default_factory=list)  # citazioni EVIDENCE assenti dal documento


def score_case(case: EvalCase, res: ExtractResponse) -> CaseResult:
    out = CaseResult(case.id, case.label, case.tags, "OK", expected_items=len(case.expected),
                     drafts=len(res.result.drafts))
    out.fields = {f: {"exact": 0, "omitted": 0, "invented": 0} for f in SCORED_FIELDS}
    text = _squash(case.transcript)
    drafts = []
    for d in res.result.drafts:
        values = {}
        unreadable = any(i.value in ("UNREADABLE", "AMBIGUOUS_REFERENCE") for i in d.issues)
        for name in ALL_FIELDS:
            f = getattr(d, name)
            out.total_fields += 1
            # Da verificare: valori dedotti, e campi mancanti perché illeggibili o ambigui (non quelli assenti).
            if f.basis.value == "INFERENCE" or (f.basis.value == "MISSING" and unreadable):
                out.to_check += 1
            for ev in f.evidence:
                if _squash(ev.quote) not in text:
                    out.invented_references.append(f"{name}: {ev.quote[:60]}")
            v = f.value
            if hasattr(v, "model_dump"):
                v = v.model_dump(mode="json", by_alias=True)
            elif isinstance(v, list):
                v = list(v)
            elif v is not None and hasattr(v, "value"):
                v = v.value
            values[name] = v
        drafts.append(values)
    free = list(range(len(drafts)))
    for item in case.expected:
        cands = [i for i in free if drafts[i].get("kind") == item["kind"]]
        if not cands:
            for f in SCORED_FIELDS:
                if _norm(f, item.get(f)) is not None:
                    out.fields[f]["omitted"] += 1
                    out.omissions += 1
            continue
        best = max(cands, key=lambda i: (_overlap(drafts[i], item), -i))
        free.remove(best)
        ok = True
        for f in SCORED_FIELDS:
            exp, got = _norm(f, item.get(f)), _norm(f, drafts[best].get(f))
            if exp == got:
                out.fields[f]["exact"] += 1
            elif exp is not None and got is None:
                out.fields[f]["omitted"] += 1
                out.omissions += 1
                ok = False
            else:
                out.fields[f]["invented"] += 1
                out.invented += 1
                ok = False
        out.correct_items += int(ok)
    for i in free:  # bozze senza consegna attesa: ogni campo pieno è inventato
        for f in SCORED_FIELDS:
            if _norm(f, drafts[i].get(f)) is not None:
                out.fields[f]["invented"] += 1
                out.invented += 1
    return out


async def run_case(adapter: Any, case: EvalCase) -> CaseResult:
    data = case.file.read_bytes()
    req = ExtractRequest(job_id=f"eval-{case.id}", attempt=1, received_on=case.received_on, mime=case.mime,
                         page_count=case.pages, content_b64=base64.b64encode(data).decode())
    started = time.monotonic()
    try:
        res = await adapter.extract(req)
    except AdapterError as exc:
        return CaseResult(case.id, case.label, case.tags, exc.code.value, expected_items=len(case.expected),
                          latency_ms=int((time.monotonic() - started) * 1000),
                          omissions=sum(1 for it in case.expected for f in SCORED_FIELDS
                                        if _norm(f, it.get(f)) is not None))
    wall = int((time.monotonic() - started) * 1000)
    out = score_case(case, res)
    u = res.meta.usage
    out.latency_ms = res.meta.latency_ms if res.meta.latency_ms is not None else wall
    out.cost_eur, out.cost_known = u.cost_eur, u.cost_known
    out.input_tokens, out.output_tokens, out.model = u.input_tokens, u.output_tokens, res.meta.model
    return out
