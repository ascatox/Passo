"""CR-002 I3.3: l'harness delle frasi nuove funziona senza spesa (replay e un modello finto)."""

from __future__ import annotations

import asyncio

from passo_ai.replay import ReplayAdapter, Scenario
from passo_contracts.capture import CaptureEnvelope, CaptureMeta, CaptureOutput
from passo_contracts.extraction import ExtractMode, Usage
from passo_eval import capture as ev


def test_phrasings_are_new_and_unknown_to_replay() -> None:
    """Almeno dieci frasi, nessuna nel replay: il replay non deve riconoscerle (nessuna risposta scritta a mano)."""
    data = ev.load()
    assert len(data["cases"]) >= 10
    results = asyncio.run(ev.evaluate(ReplayAdapter(ev.ROOT / "synthetic", Scenario(None, enabled=False)), data))
    assert {r.status for r in results} == {"UNHANDLED"}


class _Fake:
    """Modello finto che risponde bene alla frase WhatsApp (con anchor) e aggiunge una riga in più all'altra."""

    async def capture(self, req):
        if "Giulia" in req.text:
            ops = [{"op": "CREATE", "kind": "EXAM", "subject": "Latino", "title": "Verifica sulla terza declinazione",
                    "when": {"type": "WEEKDAY", "weekday": 0, "quote": "lunedì", "anchor": "2026-12-12"},
                    "quote": "lunedì verifica di latino"}]
        else:
            ops = [{"op": "CREATE", "kind": "OTHER", "subject": "Arte", "title": "Album e matite",
                    "when": {"type": "IN_DAYS", "days": 2, "quote": "dopodomani"}, "quote": "dopodomani arte"},
                   {"op": "CREATE", "kind": "OTHER", "subject": "Arte", "title": "Altro",
                    "when": {"type": "MISSING"}, "quote": "arte"}]
        return CaptureEnvelope(output=CaptureOutput.model_validate({"ops": ops}),
                               meta=CaptureMeta(schema_version="capture-1", mode=ExtractMode.REPLAY,
                                                usage=Usage(cost_known=True, cost_eur=0.0)))


def test_scoring_uses_core_date_rules() -> None:
    data = ev.load()
    data["cases"] = [c for c in data["cases"] if c["id"] in ("whatsapp", "materiale")]
    res = {r.id: r for r in asyncio.run(ev.evaluate(_Fake(), data))}
    assert res["whatsapp"].status == "OK"  # «lunedì» dal 12/12 (sabato) = 14/12, non il 21
    assert res["materiale"].status == "PARTIAL" and res["materiale"].extra == [
        {"subject": "Arte", "kind": "OTHER", "due": "MISSING"}]
