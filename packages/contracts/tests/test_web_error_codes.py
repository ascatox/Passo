"""L'enum ErrorCode del web è generato dai contratti e non diverge (S1-05)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_web_error_codes_in_sync() -> None:
    spec = importlib.util.spec_from_file_location("gen", ROOT / "scripts" / "gen_web_types.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.OUT.read_text(encoding="utf-8") == mod.render(), "esegui: make contracts"
