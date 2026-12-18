"""B18 · ritagli di evidenza dal bbox (L01): contratto, misure sui replay, dati esposti al web."""

from __future__ import annotations

import importlib.util
import json
import sys

import pytest
from PIL import Image
from pydantic import ValidationError

from passo_contracts.extraction import BBox, Evidence, validate_extraction

from .conftest import CASE_A, ROOT, SYN, Stack


def _render_module():
    spec = importlib.util.spec_from_file_location("render_synthetic", ROOT / "scripts" / "render_synthetic.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # richiesto da dataclass
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("bad", [
    {"x": 0.1, "y": 0.1, "w": 0, "h": 0.1},
    {"x": 0.1, "y": 0.1, "w": 0.1, "h": -0.1},
    {"x": 0.95, "y": 0.1, "w": 0.1, "h": 0.1},
    {"x": 0.1, "y": 1.2, "w": 0.1, "h": 0.1},
    {"x": 0.1, "y": 0.1, "w": 0.1, "h": 0.1, "page": 1},
])
def test_bbox_negative_cases(bad: dict) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate({"page_index": 0, "quote": "verifica", "bbox": bad})


def test_bbox_optional() -> None:
    assert Evidence.model_validate({"page_index": 0, "quote": "verifica"}).bbox is None
    assert BBox(x=0, y=0, w=1, h=1).w == 1


def test_l01_replays_have_measured_bbox_for_every_evidence() -> None:
    """Ogni citazione dei replay ha un riquadro misurato con la stessa impaginazione delle PNG versionate."""
    mod = _render_module()
    catalog = json.loads((SYN / "catalog.json").read_text(encoding="utf-8"))
    for case in catalog["cases"]:
        replay = json.loads((SYN / case["replay"]).read_text(encoding="utf-8"))
        validate_extraction(replay, page_count=case["pages"])
        assert replay == mod.measured_replay(case), case["id"]
        image = Image.open(SYN / case["file"]).convert("L")
        w, h = image.size
        for draft in replay["drafts"]:
            for field in draft.values():
                if not isinstance(field, dict):
                    continue
                for ev in field["evidence"]:
                    b = ev["bbox"]
                    box = (int(b["x"] * w), int(b["y"] * h), int((b["x"] + b["w"]) * w), int((b["y"] + b["h"]) * h))
                    ink = sum(1 for p in image.crop(box).getdata() if p < 128)
                    assert ink > 20, (case["id"], ev["quote"])  # il riquadro contiene testo, non sfondo


def test_l01_pngs_match_current_layout(tmp_path) -> None:
    mod = _render_module()
    catalog = json.loads((SYN / "catalog.json").read_text(encoding="utf-8"))
    for case in catalog["cases"]:
        out = tmp_path / case["file"]
        mod.render(SYN / case["transcript"], out)
        assert out.read_bytes() == (SYN / case["file"]).read_bytes(), case["id"]


def test_drafts_expose_bbox_and_source(stack: Stack) -> None:
    h = stack.login()
    view = stack.drain(h, stack.start_import(h, CASE_A).json()["id"])
    exam = view["drafts"][0]
    ev = exam["sources"]["due"]["evidence"][0]
    assert ev["quote"] == "Martedì 15 dicembre 2026" and set(ev["bbox"]) == {"x", "y", "w", "h"}
    assert exam["sources"]["kind"]["evidence"][0]["bbox"]["w"] > 0
    assert exam["sourceId"] and view["drafts"][1]["sourceId"] == exam["sourceId"]
    page = stack.api.get(f"/v1/sources/{exam['sourceId']}/pages/1", headers=h)
    assert page.status_code == 200 and page.headers["cache-control"] == "private, no-store"
    assert page.content == (SYN / "A.png").read_bytes()
