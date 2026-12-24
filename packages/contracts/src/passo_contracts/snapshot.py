"""Genera e confronta lo snapshot degli schemi dei contratti.

    python -m passo_contracts.snapshot          # confronta (exit 1 se diverso)
    python -m passo_contracts.snapshot --write  # aggiorna lo snapshot
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import api, capture, errors, extraction, hint, oral

SNAPSHOT = Path(__file__).resolve().parents[2] / "snapshots" / "contracts.schema.json"

MODELS = {
    "ExtractionResult": extraction.ExtractionResult,
    "ExtractRequest": extraction.ExtractRequest,
    "ExtractResponse": extraction.ExtractResponse,
    "CompleteRequest": api.CompleteRequest,
    "CompleteResponse": api.CompleteResponse,
    "SourcePayload": api.SourcePayload,
    "HintRequest": hint.HintRequest,
    "HintEnvelope": hint.HintEnvelope,
    "CaptureRequest": capture.CaptureRequest,
    "CaptureEnvelope": capture.CaptureEnvelope,
    "ConceptsRequest": oral.ConceptsRequest,
    "ConceptsEnvelope": oral.ConceptsEnvelope,
    "CompareRequest": oral.CompareRequest,
    "CompareEnvelope": oral.CompareEnvelope,
    "Problem": errors.Problem,
}


def build() -> dict:
    return {
        "schema_version": extraction.SCHEMA_VERSION,
        "error_codes": [c.value for c in errors.ErrorCode],
        "retry_policy": {k.value: v for k, v in errors.RETRY_POLICY.items()},
        "models": {name: m.model_json_schema(by_alias=True) for name, m in MODELS.items()},
    }


def render() -> str:
    return json.dumps(build(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main() -> int:
    current = render()
    if "--write" in sys.argv:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(current, encoding="utf-8")
        print(f"snapshot scritto: {SNAPSHOT}")
        return 0
    if not SNAPSHOT.exists() or SNAPSHOT.read_text(encoding="utf-8") != current:
        print("Lo snapshot dei contratti è cambiato. Rivedi la modifica e poi: make contracts", file=sys.stderr)
        return 1
    print("snapshot dei contratti invariato")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
