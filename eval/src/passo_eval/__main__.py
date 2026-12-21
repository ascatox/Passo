"""make eval · harness di valutazione (B23).

    uv run python -m passo_eval                       # replay: verifica l'harness, nessuna spesa
    uv run python -m passo_eval --adapter live --model claude-haiku-5-5   # solo dopo D2, con tetto di spesa
    uv run python -m passo_eval --adapter live --provider openrouter --model anthropic/claude-haiku-5.5

LIVE usa la stessa configurazione di passo-ai (ANTHROPIC_API_KEY o, con OpenRouter, OPENROUTER_API_KEY;
PASSO_AI_BUDGET_EUR, PASSO_AI_SPEND_LEDGER):
senza uno di questi si ferma prima di qualsiasi chiamata. Il report va in var/eval/<data>-<adattatore>.{md,json}.
Esce con codice 2 se la prova è bloccata (riferimento inventato presentato come verificato).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from passo_ai import prompts
from passo_ai.app import live_adapter
from passo_ai.replay import ReplayAdapter, Scenario

from .extraction import load_cases, run_case
from .hints import load_steps, run_hints
from .report import as_json, markdown, summarize

ROOT = Path(__file__).resolve().parents[3]
SYN = ROOT / "synthetic"
CONTENT = ROOT / "services" / "core" / "src" / "passo_core" / "content" / "fisica.json"


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,  # noqa: S607
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "sconosciuto"


async def evaluate(adapter, cases_dir: Path, *, only: list[str] | None = None, hints: bool = True):
    cases = [c for c in load_cases(cases_dir) if not only or c.id in only]
    results = [await run_case(adapter, c) for c in cases]
    hint_results = await run_hints(adapter, load_steps(CONTENT), SYN / "materials") if hints else []
    return results, hint_results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="passo_eval", description=__doc__.splitlines()[0])
    ap.add_argument("--adapter", choices=["replay", "live"], default="replay")
    ap.add_argument("--model", help="Solo LIVE: modello per estrazione e indizi (es. claude-haiku-5-5)")
    ap.add_argument("--provider", choices=["anthropic", "openrouter"],
                    help="Solo LIVE: fornitore (predefinito anthropic)")
    ap.add_argument("--cases", nargs="*", help="Solo questi casi (es. ev_04 ev_19)")
    ap.add_argument("--no-hints", action="store_true")
    ap.add_argument("--out", type=Path, default=ROOT / "var" / "eval")
    args = ap.parse_args(argv)

    cases_dir = SYN / "extraction"
    if args.adapter == "live":
        env = dict(os.environ)
        if args.model:
            env["PASSO_AI_MODEL"] = args.model
        if args.provider:
            env["PASSO_AI_PROVIDER"] = args.provider
        try:
            adapter = live_adapter(env)
        except RuntimeError as exc:
            print(f"LIVE non avviato: {exc}", file=sys.stderr)
            return 1
        model = adapter.config.operations["extract"].model
    else:
        if args.model or args.provider:
            print("--model e --provider valgono solo con --adapter live", file=sys.stderr)
            return 1
        adapter = ReplayAdapter(cases_dir, Scenario(None, enabled=False))
        hints_file = SYN / "hints.replay.json"
        adapter.hints = json.loads(hints_file.read_text(encoding="utf-8"))["hints"]
        model = None

    results, hint_results = asyncio.run(evaluate(adapter, cases_dir, only=args.cases, hints=not args.no_hints))
    when = datetime.now(ZoneInfo("Europe/Rome"))
    provider = None
    if args.adapter == "live":
        provider = args.provider or os.environ.get("PASSO_AI_PROVIDER", "anthropic")
    meta = {"adapter": args.adapter, "provider": provider, "model": model,
            "when": when.isoformat(timespec="seconds"), "commit": _commit(),
            "prompt": f"{prompts.EXTRACT_VERSION}, {prompts.HINT_VERSION}" if args.adapter == "live" else None}
    summary = summarize(results, hint_results)
    args.out.mkdir(parents=True, exist_ok=True)
    label = f"-{provider}-{model.replace('/', '_')}" if model else ""
    stem = f"{when:%Y%m%d-%H%M%S}-{args.adapter}{label}"
    md = markdown(meta, summary, results, hint_results)
    (args.out / f"{stem}.md").write_text(md, encoding="utf-8")
    (args.out / f"{stem}.json").write_text(json.dumps(as_json(meta, summary, results, hint_results), indent=2,
                                                      ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print(md)
    print(f"Report: {(args.out / stem).relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out / stem}.md")
    return 2 if summary["blocking"] else 0


if __name__ == "__main__":
    sys.exit(main())
