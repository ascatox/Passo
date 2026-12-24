"""Valutazione del confronto di «Ripeti con Passo» (CR-004 O3): casi scritti prima del motore, e tempi.

    make eval-oral                      # motore a regole, nessuna spesa; rapporto in var/eval
    make eval-oral ARGS="--strict"      # esce con 1 se un caso non marcato come limite fallisce

Gli esiti attesi stanno in synthetic/oral/confronto.casi.json. Un concetto non elencato deve risultare
NOT_MENTIONED. Un caso con «known_limit» è un errore noto del motore: resta nel conto e nel rapporto.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from passo_ai.oral_concepts import extract_concepts
from passo_ai.oral_rules import ENGINE_VERSION, compare
from passo_contracts.oral import CompareRequest, Concept, ConceptsRequest, validate_compare
from passo_core.inspect_file import inspect

ROOT = Path(__file__).resolve().parents[3]
SYN = ROOT / "synthetic"
CASES = SYN / "oral" / "confronto.casi.json"
MATERIAL = SYN / "materials" / "repubblica-augusto.pdf"
LONG_TEXT = SYN / "oral" / "ripetizione-lunga.txt"
WORDS_PER_MINUTE = 130  # parlato tranquillo in italiano
SEGMENT_WORDS = 60


@dataclass
class Result:
    case: str
    group: str
    passed: bool
    wrong: dict[str, tuple[str, str]]  # concetto -> (atteso, ottenuto)
    known_limit: str | None


def concepts_for(pages: list[int]) -> list[Concept]:
    data = MATERIAL.read_bytes()
    import hashlib

    sha = hashlib.sha256(data).hexdigest()
    texts = inspect(data, "application/pdf").pages
    req = ConceptsRequest(request_id=uuid.uuid4(), subject="Storia", pages=[
        {"source_id": "mat_aug4", "source_sha": sha, "page_index": i, "printed_number": i + 1, "text": texts[i]}
        for i in pages])
    return extract_concepts(req, curated=SYN / "oral" / "augusto.concepts.json").concepts


def request_for(case: dict, concepts: list[Concept]) -> CompareRequest:
    questions = {q.id: (c.concept_id, q) for c in concepts for q in c.questions}
    alias = {"C1": "aug-triumvirato", "C2": "aug-filippi", "C3": "aug-azio", "C4": "aug-titolo"}
    turns = []
    for n, turn in enumerate(case["turns"]):
        segments = [s if isinstance(s, dict) else {"text": s} for s in turn["segments"]]
        owner, question = questions.get(turn.get("question"), (None, None))
        turns.append({
            "turn_id": f"t{n}", "revision": 1, "question": question,
            "concept_id": alias.get(turn.get("concept_id"), turn.get("concept_id")),
            "corrects_turn_id": f"t{turn['corrects']}" if "corrects" in turn else None,
            "segments": [{"segment_id": f"t{n}s{k}", "text": s["text"], "unresolved": s.get("unresolved", False)}
                         for k, s in enumerate(segments)],
        })
    return CompareRequest(request_id=uuid.uuid4(), concepts=concepts, turns=turns)


def run_case(case: dict) -> Result:
    req = request_for(case, concepts_for(case["pages"]))
    out = validate_compare(compare(req), req)
    got = {o.concept_id: o for o in out.observations}
    wrong = {}
    for concept in req.concepts:
        cid = concept.concept_id
        expected = case["expected"].get(cid, "NOT_MENTIONED")
        obs = got[cid]
        corrected = cid in case.get("self_corrected", [])
        if obs.status.value != expected or obs.self_corrected != corrected:
            suffix = " (corretto da sé)" if corrected else ""
            wrong[cid] = (expected + suffix, obs.status.value + (" (corretto da sé)" if obs.self_corrected else ""))
    return Result(case["id"], case["group"], not wrong, wrong, case.get("known_limit"))


def run_cases(path: Path = CASES) -> list[Result]:
    return [run_case(c) for c in json.loads(path.read_text(encoding="utf-8"))["cases"]]


def speech(minutes: int) -> list[str]:
    """Segmenti che valgono `minutes` minuti di parlato, dal testo lungo sintetico."""
    words = LONG_TEXT.read_text(encoding="utf-8").split()
    need = minutes * WORDS_PER_MINUTE
    words = (words * (need // len(words) + 1))[:need]
    return [" ".join(words[i:i + SEGMENT_WORDS]) for i in range(0, len(words), SEGMENT_WORDS)]


def timings(repeats: int = 20) -> list[dict]:
    concepts = concepts_for([0, 1, 2, 3])
    out = []
    for minutes in (1, 3, 5):
        segments = speech(minutes)
        req = CompareRequest(request_id=uuid.uuid4(), concepts=concepts, turns=[{
            "turn_id": "t0", "revision": 1,
            "segments": [{"segment_id": f"s{i}", "text": t} for i, t in enumerate(segments)]}])
        times = []
        for _ in range(repeats):
            started = time.perf_counter()
            validate_compare(compare(req), req)
            times.append((time.perf_counter() - started) * 1000)
        out.append({"minutes": minutes, "words": sum(len(s.split()) for s in segments), "segments": len(segments),
                    "median_ms": round(statistics.median(times), 1), "max_ms": round(max(times), 1)})
    return out


def hardware() -> str:
    cpu = platform.processor() or platform.machine()
    info = Path("/proc/cpuinfo")
    cores = 0
    if info.exists():
        lines = info.read_text().splitlines()
        cores = sum(1 for x in lines if x.startswith("processor"))
        cpu = next((x.split(":", 1)[1].strip() for x in lines if x.startswith("model name")), cpu)
    return f"{cpu}, {cores or '?'} core, {platform.system()} {platform.machine()}, Python {platform.python_version()}"


def markdown(results: list[Result], times: list[dict], when: datetime) -> str:
    ok = sum(r.passed for r in results)
    lines = [f"# Confronto orale · {when:%d/%m/%Y %H:%M}", "",
             f"Motore `{ENGINE_VERSION}` (regole locali, nessuna spesa). Hardware: {hardware()}.", "",
             f"**Casi superati: {ok} su {len(results)}.**", "", "| Gruppo | Superati | Totale |", "|---|---:|---:|"]
    for group in dict.fromkeys(r.group for r in results):
        rows = [r for r in results if r.group == group]
        lines.append(f"| {group} | {sum(r.passed for r in rows)} | {len(rows)} |")
    lines += ["", "## Casi non superati", ""]
    for r in results:
        if not r.passed:
            detail = "; ".join(f"{c}: atteso {e}, ottenuto {g}" for c, (e, g) in r.wrong.items())
            lines.append(f"- `{r.case}`: {detail}" + (f" · limite noto: {r.known_limit}" if r.known_limit else ""))
    lines += ["", "## Tempi di analisi", "",
              f"Parlato simulato a {WORDS_PER_MINUTE} parole al minuto, 7 concetti, solo il confronto "
              "(senza rete né trascrizione).", "",
              "| Minuti | Parole | Segmenti | Mediana ms | Massimo ms |", "|---:|---:|---:|---:|---:|"]
    lines += [f"| {t['minutes']} | {t['words']} | {t['segments']} | {t['median_ms']} | {t['max_ms']} |" for t in times]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="passo_eval.oral", description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "var" / "eval")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    results, times = run_cases(), timings()
    when = datetime.now(ZoneInfo("Europe/Rome"))
    report = markdown(results, times, when)
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / f"{when:%Y%m%d-%H%M%S}-oral.md"
    target.write_text(report, encoding="utf-8")
    print(report)
    print(f"Report: {target}")
    return 1 if args.strict and any(not r.passed and not r.known_limit for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
