"""Adattatore replay: sceglie la risposta sintetica in base allo sha256 dei byte.

Non è la registrazione di un modello reale. Lo scenario di guasto si legge solo da
configurazione di processo (S1-05), mai da parametri della richiesta, ed è attivo
solo con PASSO_ENV=local|test.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from passo_contracts.capture import (
    CAPTURE_SCHEMA_VERSION,
    CaptureEnvelope,
    CaptureMeta,
    CaptureOutput,
    CaptureRequest,
    replay_key,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import (
    SCHEMA_VERSION,
    ExtractMeta,
    ExtractMode,
    ExtractRequest,
    ExtractResponse,
    Usage,
    validate_extraction,
)
from passo_contracts.formulary import (
    FORMULARY_SCHEMA_VERSION,
    FormularyEnvelope,
    FormularyItem,
    FormularyMeta,
    FormularyOutput,
    FormularyRequest,
)
from passo_contracts.hint import (
    HINT_SCHEMA_VERSION,
    HintCitation,
    HintEnvelope,
    HintMeta,
    HintOutput,
    HintRejected,
    HintRequest,
    HintStatus,
    squash,
    validate_hint,
)

log = logging.getLogger("passo.ai.replay")

OUTCOMES = {"OK", "TIMEOUT", "INVALID_RESPONSE", "BUDGET_EXCEEDED"}
CANARY = "CANARY-PASSO-7Q2"


class AdapterError(Exception):
    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code.value)
        self.code = code


@dataclass(frozen=True)
class ReplayCase:
    case_id: str
    replay_file: Path


class Scenario:
    """Righe «<caseId|*> <attempt|*> <ESITO>». Il file è riletto a ogni chiamata (make demo-fault)."""

    def __init__(self, path: Path | None, enabled: bool) -> None:
        self.path = path
        self.enabled = enabled and path is not None

    def outcome(self, case_id: str, attempt: int) -> str:
        if not self.enabled or not self.path.exists():
            return "OK"
        best = "OK"
        best_rank = -1
        for raw in self.path.read_text(encoding="utf-8").splitlines():
            line = raw.split("#", 1)[0].split()
            if len(line) != 3 or line[2] not in OUTCOMES:
                continue
            c, a, outcome = line
            if c not in ("*", case_id) or a not in ("*", str(attempt)):
                continue
            rank = (c != "*") * 2 + (a != "*")  # la regola più specifica vince
            if rank > best_rank:
                best, best_rank = outcome, rank
        return best


class ReplayAdapter:
    mode = ExtractMode.REPLAY

    def __init__(self, synthetic_dir: Path, scenario: Scenario, timeout_delay_ms: int = 0) -> None:
        catalog = json.loads((synthetic_dir / "catalog.json").read_text(encoding="utf-8"))
        self.by_hash = {c["sha256"]: ReplayCase(c["id"], synthetic_dir / c["replay"]) for c in catalog["cases"]}
        hints_file = synthetic_dir / "hints.replay.json"
        self.hints: dict[str, dict] = (json.loads(hints_file.read_text(encoding="utf-8"))["hints"]
                                       if hints_file.exists() else {})
        formulary_file = synthetic_dir / "formulary.replay.json"
        self.formulary_items: list[dict] = (json.loads(formulary_file.read_text(encoding="utf-8"))["items"]
                                            if formulary_file.exists() else [])
        capture_file = synthetic_dir / "capture" / "capture.replay.json"
        self.captures: dict[str, list[dict]] = (
            {replay_key(c["text"]): c["ops"] for c in json.loads(capture_file.read_text(encoding="utf-8"))["cases"]}
            if capture_file.exists() else {})
        self.scenario = scenario
        self.timeout_delay_ms = timeout_delay_ms
        self._lock = threading.Lock()
        self.calls = 0
        self.hint_calls = 0
        self.formulary_calls = 0
        self.capture_calls = 0
        self.capture_mode = "REPLAY"

    async def extract(self, req: ExtractRequest) -> ExtractResponse:
        with self._lock:
            self.calls += 1
        data = base64.b64decode(req.content_b64, validate=True)
        case = self.by_hash.get(hashlib.sha256(data).hexdigest())
        if case is None:
            raise AdapterError(ErrorCode.CASE_INTEGRITY_FAILED)
        outcome = self.scenario.outcome(case.case_id, req.attempt)
        if outcome == "TIMEOUT":
            # Nessuna attesa reale: errore immediato, con ritardo massimo configurabile.
            await asyncio.sleep(min(self.timeout_delay_ms, 5000) / 1000)
            raise AdapterError(ErrorCode.TIMEOUT)
        if outcome == "BUDGET_EXCEEDED":
            raise AdapterError(ErrorCode.BUDGET_EXCEEDED)
        payload = json.loads(case.replay_file.read_text(encoding="utf-8"))
        if outcome == "INVALID_RESPONSE":
            payload = self._corrupt(payload)
        try:
            result = validate_extraction(payload, page_count=req.page_count)
        except ValueError as exc:  # ValidationError: mai il messaggio nei log (S1-10)
            log.warning("output del modello non valido: %s", type(exc).__name__)
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        meta = ExtractMeta(schema_version=SCHEMA_VERSION, mode=self.mode, attempt=req.attempt, latency_ms=None,
                           usage=Usage(cost_known=True, cost_eur=0.0))
        return ExtractResponse(result=result, meta=meta)

    async def hint(self, req: HintRequest) -> HintEnvelope:
        """Indizio registrato per il passaggio. Cita la frase solo se sta in un estratto ricevuto; altrimenti la
        attribuisce al primo estratto, come farebbe un modello che inventa: il core la scarta (RN05).
        Scenario di guasto con caseId «hint» (make demo-fault CASE=hint FAULT=TIMEOUT)."""
        with self._lock:
            self.hint_calls += 1
        outcome = self.scenario.outcome("hint", 1)
        if outcome == "TIMEOUT":
            await asyncio.sleep(min(self.timeout_delay_ms, 5000) / 1000)
            raise AdapterError(ErrorCode.TIMEOUT)
        if outcome == "BUDGET_EXCEEDED":
            raise AdapterError(ErrorCode.BUDGET_EXCEEDED)
        fixture = self.hints.get(f"{req.step.exercise_id}/{req.step.id}")
        if fixture is None:
            output = HintOutput(status=HintStatus.REFUSED_SOLUTION, text="", citations=[])
        else:
            quote = fixture["quote"]
            excerpt = next((e for e in req.excerpts if squash(quote) in squash(e.text)), req.excerpts[0])
            text = fixture["text"] if outcome != "INVALID_RESPONSE" else f"{fixture['text']} {req.forbidden[0]}"
            output = HintOutput(status=HintStatus.OK, text=text[:400],
                                citations=[HintCitation(excerpt_id=excerpt.excerpt_id, quote=quote)])
        try:
            validate_hint(output, req)  # stessa verifica del core: qui solo per il registro dei motivi
        except HintRejected as exc:
            log.info("indizio registrato non valido: %s", exc.reason)
        meta = HintMeta(schema_version=HINT_SCHEMA_VERSION, mode=self.mode, latency_ms=None,
                        usage=Usage(cost_known=True, cost_eur=0.0))
        return HintEnvelope(output=output, meta=meta)

    async def formulary(self, req: FormularyRequest) -> FormularyEnvelope:
        """Formulario registrato (B20): le voci la cui frase sta in un estratto ricevuto, con quell'estratto.
        Scenario di guasto con caseId «formulary»."""
        with self._lock:
            self.formulary_calls += 1
        outcome = self.scenario.outcome("formulary", 1)
        if outcome == "TIMEOUT":
            await asyncio.sleep(min(self.timeout_delay_ms, 5000) / 1000)
            raise AdapterError(ErrorCode.TIMEOUT)
        if outcome == "BUDGET_EXCEEDED":
            raise AdapterError(ErrorCode.BUDGET_EXCEEDED)
        items: list[FormularyItem] = []
        for fixture in self.formulary_items:
            excerpt = next((e for e in req.excerpts if squash(fixture["quote"]) in squash(e.text)), None)
            if excerpt is not None:
                items.append(FormularyItem.model_validate({**fixture, "excerpt_id": excerpt.excerpt_id}))
        if outcome == "INVALID_RESPONSE" and items:  # una formula inventata: il core la scarta
            items.append(items[0].model_copy(update={"formula": "F = m × v", "name": "Inventata"}))
        meta = FormularyMeta(schema_version=FORMULARY_SCHEMA_VERSION, mode=self.mode, latency_ms=None,
                             usage=Usage(cost_known=True, cost_eur=0.0))
        return FormularyEnvelope(output=FormularyOutput(items=items[:12]), meta=meta)

    async def capture(self, req: CaptureRequest) -> CaptureEnvelope:
        """Interpretazione registrata (CR-001): solo le frasi sintetiche di synthetic/capture. Una frase che non c'è
        non produce risultati inventati: CAPTURE_UNHANDLED, e il core la conserva come appunto recuperabile.
        Scenario di guasto con caseId «capture»."""
        with self._lock:
            self.capture_calls += 1
        outcome = self.scenario.outcome("capture", 1)
        if outcome == "TIMEOUT":
            await asyncio.sleep(min(self.timeout_delay_ms, 5000) / 1000)
            raise AdapterError(ErrorCode.TIMEOUT)
        if outcome == "BUDGET_EXCEEDED":
            raise AdapterError(ErrorCode.BUDGET_EXCEEDED)
        ops = self.captures.get(replay_key(req.text))
        if ops is None or req.attachments:  # il replay non legge foto né PDF: nessuna risposta inventata
            raise AdapterError(ErrorCode.CAPTURE_UNHANDLED)
        if outcome == "INVALID_RESPONSE":
            raise AdapterError(ErrorCode.INVALID_RESPONSE)
        meta = CaptureMeta(schema_version=CAPTURE_SCHEMA_VERSION, mode=self.mode, latency_ms=None,
                           usage=Usage(cost_known=True, cost_eur=0.0))
        return CaptureEnvelope(output=CaptureOutput.model_validate({"ops": ops}), meta=meta)

    @staticmethod
    def _corrupt(payload: dict) -> dict:
        """Risposta invalida sintetica: canarino in un campo testo, slot duplicato, orario impossibile."""
        bad = copy.deepcopy(payload)
        bad["drafts"][0]["title"]["value"] = CANARY
        bad["drafts"][0]["due"]["value"]["time"] = "29:59"
        if len(bad["drafts"]) > 1:
            bad["drafts"][1]["slot"] = bad["drafts"][0]["slot"]
        return bad
