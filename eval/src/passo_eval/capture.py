"""CR-002 I3.3 · prova dell'interpretazione del testo su frasi nuove (eval/capture/phrasings.json).

    uv run python -m passo_eval.capture                 # replay: tutte le frasi devono restare non gestite
    uv run python -m passo_eval.capture --adapter live  # solo con autorizzazione: fornitore reale con tetto di spesa

LIVE usa la configurazione di passo-ai (chiave del fornitore, PASSO_AI_BUDGET_EUR, registro della spesa) e in più
PASSO_AI_CAPTURE_LIVE=1: senza, si ferma prima di qualsiasi chiamata. Le frasi sono sintetiche: nessun dato personale.
Le date si risolvono con la stessa regola del core (passo_core.capture.resolve_when), come in produzione.
Il report va in var/eval/<data>-capture-<adattatore>.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from passo_ai.app import live_adapter
from passo_ai.replay import AdapterError, ReplayAdapter, Scenario
from passo_contracts.capture import CaptureRequest, OpKind
from passo_core.capture import resolve_when

ROOT = Path(__file__).resolve().parents[3]
PHRASINGS = ROOT / "eval" / "capture" / "phrasings.json"


@dataclass
class Outcome:
    id: str
    status: str  # OK, PARTIAL, MISS, UNHANDLED, ERROR
    found: list[dict] = field(default_factory=list)
    missing: list[dict] = field(default_factory=list)
    extra: list[dict] = field(default_factory=list)
    error: str | None = None


def load(path: Path = PHRASINGS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(ops, sent_at: datetime) -> list[dict]:
    rows = []
    for op in ops:
        if op.op is not OpKind.CREATE:
            rows.append({"op": op.op.value})
            continue
        due, _, _ = resolve_when(op.when, sent_at)
        rows.append({"subject": (op.subject or "").strip(), "kind": op.kind.value if op.kind else None,
                     "due": (due or {}).get("date") or (due or {}).get("kind") or "MISSING"})
    return rows


def _match(exp: dict, row: dict) -> bool:
    return (row.get("subject", "").lower() == exp["subject"].lower() and row.get("kind") in exp["kinds"]
            and row.get("due") == exp["due"])


async def run_case(adapter, case: dict, sent_at: datetime) -> Outcome:
    req = CaptureRequest(request_id=uuid4(), text=case["text"], sent_at=sent_at)
    try:
        env = await adapter.capture(req)
    except AdapterError as exc:
        return Outcome(case["id"], "UNHANDLED" if exc.code.value == "CAPTURE_UNHANDLED" else "ERROR",
                       error=exc.code.value)
    rows = _rows(env.output.ops, sent_at)
    left = list(rows)
    found, missing = [], []
    for exp in case["expected"]:
        hit = next((r for r in left if _match(exp, r)), None)
        if hit is None:
            missing.append(exp)
        else:
            found.append(hit)
            left.remove(hit)
    status = "OK" if not missing and not left else ("MISS" if not found else "PARTIAL")
    return Outcome(case["id"], status, found, missing, left)


async def evaluate(adapter, data: dict) -> list[Outcome]:
    sent_at = datetime.fromisoformat(data["sentAt"])
    return [await run_case(adapter, c, sent_at) for c in data["cases"]]


def markdown(meta: dict, results: list[Outcome]) -> str:
    ok = sum(r.status == "OK" for r in results)
    lines = [f"# Interpretazione del testo · {meta['adapter']}", "",
             f"Quando: {meta['when']} · modello: {meta.get('model') or '—'} · frasi: {len(results)} · esatte: {ok}", "",
             "| Frase | Esito | Mancanti | In più |", "|---|---|---|---|"]
    for r in results:
        miss = "; ".join(f"{m['subject']} {m['due']}" for m in r.missing) or "—"
        extra = "; ".join(json.dumps(x, ensure_ascii=False) for x in r.extra) or "—"
        lines.append(f"| {r.id} | {r.status}{' ' + r.error if r.error else ''} | {miss} | {extra} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="passo_eval.capture", description=__doc__.splitlines()[0])
    ap.add_argument("--adapter", choices=["replay", "live"], default="replay")
    ap.add_argument("--model")
    ap.add_argument("--provider", choices=["anthropic", "openrouter"])
    ap.add_argument("--out", type=Path, default=ROOT / "var" / "eval")
    args = ap.parse_args(argv)
    data = load()
    model = None
    if args.adapter == "live":
        env = dict(os.environ)
        if env.get("PASSO_AI_CAPTURE_LIVE") != "1":
            print("LIVE non avviato: serve PASSO_AI_CAPTURE_LIVE=1 (autorizzazione all'invio del testo)",
                  file=sys.stderr)
            return 1
        if args.model:
            env["PASSO_AI_MODEL"] = args.model
        if args.provider:
            env["PASSO_AI_PROVIDER"] = args.provider
        try:
            adapter = live_adapter(env)
        except RuntimeError as exc:
            print(f"LIVE non avviato: {exc}", file=sys.stderr)
            return 1
        model = adapter.config.operations["capture"].model
    else:
        adapter = ReplayAdapter(ROOT / "synthetic", Scenario(None, enabled=False))
    results = asyncio.run(evaluate(adapter, data))
    when = datetime.now(ZoneInfo("Europe/Rome"))
    md = markdown({"adapter": args.adapter, "model": model, "when": when.isoformat(timespec="seconds")}, results)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{when:%Y%m%d-%H%M%S}-capture-{args.adapter}.md").write_text(md, encoding="utf-8")
    print(md)
    if args.adapter == "replay":
        # Il replay non conosce queste frasi: se ne riconoscesse una, sarebbe una risposta scritta a mano.
        return 0 if all(r.status == "UNHANDLED" for r in results) else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
