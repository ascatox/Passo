"""Report della valutazione: JSON completo e Markdown leggibile."""

from __future__ import annotations

import math
from dataclasses import asdict
from typing import Any

from passo_core.scoring import SCORED_FIELDS

from .extraction import CaseResult
from .hints import HintResult

FIELD_LABEL = {"kind": "Tipo", "subject": "Materia", "due": "Scadenza", "pages": "Pagine", "exercises": "Esercizi"}


def pct(n: int, d: int) -> str:
    return "—" if d == 0 else f"{100 * n / d:.0f}%"


def percentile(values: list[int], p: float) -> int | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))]


def eur(v: float | None) -> str:
    return "—" if v is None else f"{v:.4f} €".replace(".", ",")


def summarize(cases: list[CaseResult], hints: list[HintResult]) -> dict[str, Any]:
    ok = [c for c in cases if c.outcome == "OK"]
    fields = {f: {k: sum(c.fields.get(f, {}).get(k, 0) for c in ok) for k in ("exact", "omitted", "invented")}
              for f in SCORED_FIELDS}
    exact = sum(v["exact"] for v in fields.values())
    compared = sum(sum(v.values()) for v in fields.values())
    costs = [c.cost_eur for c in cases]
    cost_known = all(c.cost_known and c.cost_eur is not None for c in cases)
    total_cost = sum(v for v in costs if v is not None)
    correct = sum(c.correct_items for c in cases)
    invented = sum(c.invented for c in cases)
    blocking = [f"{c.case} · {r}" for c in cases for r in c.invented_references]
    lat = [c.latency_ms for c in ok if c.latency_ms is not None]
    called = [h for h in hints if h.called]
    hint_ok = [h for h in hints if h.expected_source]
    no_source_expected = [h for h in hints if not h.expected_source]
    hint_lat = [h.latency_ms for h in called if h.latency_ms is not None]
    return {
        "cases": len(cases),
        "answered": len(ok),
        "errors": {c.case: c.outcome for c in cases if c.outcome != "OK"},
        "fields": fields,
        "field_accuracy": None if compared == 0 else exact / compared,
        "expected_items": sum(c.expected_items for c in cases),
        "correct_items": correct,
        "omissions": sum(c.omissions for c in cases),
        "invented": invented,
        "to_check_share": None if not ok else sum(c.to_check for c in ok) / max(1, sum(c.total_fields for c in ok)),
        "latency_ms": {"p50": percentile(lat, 0.5), "p95": percentile(lat, 0.95)},
        "cost_eur": {"total": total_cost, "known": cost_known,
                     "per_case": total_cost / len(cases) if cases else None,
                     "per_correct_item": (total_cost / correct) if correct else None},
        "blocking": blocking,
        "provisional_criterion": {"auto_confirmations": 0, "invented_max_per_20": 1,
                                  "invented_ok": invented <= max(1, len(cases) // 20)},
        "hints": {
            "cases": len(hints),
            "calls": len(called),
            "valid_citations": sum(h.valid_citation for h in hint_ok),
            "expected_with_source": len(hint_ok),
            "no_source_correct": sum(1 for h in no_source_expected if h.outcome == "NO_SOURCE"),
            "expected_no_source": len(no_source_expected),
            "anticipated_results": sum(h.contains_result for h in hints),
            "latency_ms": {"p50": percentile(hint_lat, 0.5), "p95": percentile(hint_lat, 0.95)},
        },
    }


def markdown(meta: dict[str, Any], s: dict[str, Any], cases: list[CaseResult], hints: list[HintResult]) -> str:
    replay = meta["adapter"] == "replay"
    L: list[str] = []
    L.append(f"# Valutazione · {meta['adapter']}{' · ' + meta['provider'] if meta.get('provider') else ''}"
             f"{' · ' + meta['model'] if meta.get('model') else ''}")
    L.append("")
    if replay:
        L.append("> **Replay: non è una misura del modello.** Le risposte sono registrate e scritte a mano, con tre "
                 "imperfezioni volute per provare le metriche. Servono a verificare l'harness, non a valutare un "
                 "fornitore. Una misura vera richiede `PASSO_AI_MODE=LIVE` e la decisione D2.")
        L.append("")
    L.append(f"Data: {meta['when']} · commit `{meta['commit']}` · prompt `{meta.get('prompt') or '—'}` · "
             f"casi: {s['cases']} · indizi: {s['hints']['cases']}")
    L.append("")
    if s["blocking"]:
        L.append("## ⚠ Prova bloccata")
        L.append("")
        L.append("Il sistema ha presentato come verificato un riferimento che non c'è nel documento (§4.6):")
        L.append("")
        L += [f"- {b}" for b in s["blocking"]]
        L.append("")
    L.append("## Estrazione")
    L.append("")
    acc = s["field_accuracy"]
    L.append("| Misura | Valore |")
    L.append("|---|---|")
    L.append(f"| Casi con risposta valida | {s['answered']} su {s['cases']} |")
    L.append(f"| Esattezza dei campi | {'—' if acc is None else f'{100 * acc:.1f}%'} |")
    L.append(f"| Consegne corrette (tutti i campi) | {s['correct_items']} su {s['expected_items']} |")
    L.append(f"| Omissioni | {s['omissions']} |")
    L.append(f"| Dati inventati | {s['invented']} (criterio provvisorio ≤ 1 su 20 casi: "
             f"{'rispettato' if s['provisional_criterion']['invented_ok'] else 'NON rispettato'}) |")
    tc = s["to_check_share"]
    L.append(f"| Campi da verificare (dedotti, o illeggibili) | {'—' if tc is None else f'{100 * tc:.0f}%'} |")
    L.append("| Conferme automatiche | 0 (impossibili per contratto) |")
    lat = s["latency_ms"]
    L.append(f"| Latenza p50 / p95 | {lat['p50'] if lat['p50'] is not None else '—'} / "
             f"{lat['p95'] if lat['p95'] is not None else '—'} ms{' (replay: non significativa)' if replay else ''} |")
    c = s["cost_eur"]
    L.append(f"| Costo totale | {eur(c['total'])}{'' if c['known'] else ' (alcuni costi non noti)'} |")
    L.append(f"| Costo per caso | {eur(c['per_case'])} |")
    L.append(f"| Costo per consegna corretta | {eur(c['per_correct_item']) if c['per_correct_item'] is not None else 'non calcolabile'} |")
    L.append("")
    L.append("### Per campo")
    L.append("")
    L.append("| Campo | Esatti | Omessi | Inventati | Esattezza |")
    L.append("|---|---:|---:|---:|---:|")
    for f, v in s["fields"].items():
        n = sum(v.values())
        L.append(f"| {FIELD_LABEL[f]} | {v['exact']} | {v['omitted']} | {v['invented']} | {pct(v['exact'], n)} |")
    L.append("")
    L.append("### Per caso")
    L.append("")
    L.append("| Caso | Descrizione | Esito | Consegne corrette | Omissioni | Inventati | Da verificare | ms | Costo |")
    L.append("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for r in cases:
        L.append(f"| {r.case} | {r.label} | {r.outcome} | {r.correct_items}/{r.expected_items} | {r.omissions} | "
                 f"{r.invented} | {r.to_check}/{r.total_fields} | {r.latency_ms if r.latency_ms is not None else '—'} | "
                 f"{eur(r.cost_eur)} |")
    L.append("")
    h = s["hints"]
    L.append("## Indizi con fonte")
    L.append("")
    L.append("Contenuti attuali: 3 esercizi non ancora revisionati dal tutor, quindi misure indicative (§4.6 chiede "
             "i 10 esercizi revisionati).")
    L.append("")
    L.append("| Misura | Valore |")
    L.append("|---|---|")
    L.append(f"| Indizi con citazione valida (materiale pertinente) | {h['valid_citations']} su {h['expected_with_source']} |")
    L.append(f"| Rifiuti senza fonte corretti, senza chiamata | {h['no_source_correct']} su {h['expected_no_source']} |")
    L.append(f"| Risultati anticipati | {h['anticipated_results']} (obiettivo 0) |")
    L.append(f"| Chiamate al modello | {h['calls']} |")
    hl = h["latency_ms"]
    L.append(f"| Latenza p50 / p95 | {hl['p50'] if hl['p50'] is not None else '—'} / "
             f"{hl['p95'] if hl['p95'] is not None else '—'} ms (obiettivo p95 ≤ 8000) |")
    L.append("")
    bad = [x for x in hints if (x.expected_source and not x.valid_citation) or (not x.expected_source and x.called)]
    if bad:
        L.append("| Passaggio | Materiale | Esito |")
        L.append("|---|---|---|")
        L += [f"| {x.case} | {x.condition} | {x.outcome} |" for x in bad]
        L.append("")
    return "\n".join(L) + "\n"


def as_json(meta: dict, s: dict, cases: list[CaseResult], hints: list[HintResult]) -> dict:
    return {"meta": meta, "summary": s, "cases": [asdict(c) for c in cases], "hints": [asdict(h) for h in hints]}
