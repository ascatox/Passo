"""B20 · controlli sul formulario generato (contratto privato core -> ai)."""

from __future__ import annotations

import uuid

from passo_contracts.formulary import (
    FormularyExcerpt,
    FormularyItem,
    FormularyOutput,
    FormularyRequest,
    FormularySymbol,
    validate_formulary,
)

TEXT = ("Seconda legge della dinamica: la forza risultante che agisce su un corpo è uguale al prodotto della massa "
        "per l'accelerazione, F = m × a. Dalla stessa legge si ricavano le formule inverse: a = F / m per trovare "
        "l'accelerazione. La forza si misura in newton (N), la massa in chilogrammi (kg), l'accelerazione in m/s².")
REQ = FormularyRequest(request_id=uuid.uuid4(), subject="Fisica",
                       excerpts=[FormularyExcerpt(excerpt_id="e1", page_ref="pagina 2", text=TEXT)],
                       forbidden=["4 m/s²", "a = 4"])
SYMS = [FormularySymbol(symbol="F", meaning="forza", unit="N"), FormularySymbol(symbol="m", meaning="massa", unit="kg"),
        FormularySymbol(symbol="a", meaning="accelerazione", unit="m/s²")]


def item(**kw) -> FormularyItem:
    base = {"name": "Seconda legge della dinamica", "formula": "F = m × a", "symbols": SYMS, "excerpt_id": "e1",
            "quote": "F = m × a"}
    return FormularyItem(**{**base, **kw})


def test_good_items_pass_and_bad_ones_are_dropped_one_by_one() -> None:
    out = FormularyOutput(items=[
        item(),
        item(name="Accelerazione", formula="a = F / m", quote="a = F / m per trovare l'accelerazione"),
        item(formula="F = m · a"),  # simbolo diverso da quello del testo
        item(formula="p = m × v", symbols=[], quote="F = m × a"),  # formula inventata
        item(quote="la forza è massa per velocità"),  # citazione inventata
        item(symbols=[FormularySymbol(symbol="v", meaning="velocità", unit="m/s")]),
        item(symbols=[FormularySymbol(symbol="F", meaning="forza", unit="dyn")]),
        item(excerpt_id="e2"),
        item(),  # doppione
        item(name="Risultato a = 4", formula="a = F / m", quote="a = F / m"),
    ])
    kept, dropped = validate_formulary(out, REQ)
    assert [k.formula for k in kept] == ["F = m × a", "a = F / m"]
    assert dropped == ["FORMULA_NOT_IN_EXCERPT", "FORMULA_NOT_IN_EXCERPT", "QUOTE_NOT_IN_EXCERPT",
                       "SYMBOL_NOT_IN_FORMULA", "UNIT_NOT_IN_EXCERPT", "UNKNOWN_EXCERPT", "DUPLICATE",
                       "CONTAINS_RESULT"]


def test_spacing_and_line_breaks_do_not_matter() -> None:
    kept, _ = validate_formulary(FormularyOutput(items=[item(formula="F=m×a", quote="F = m ×\na")]), REQ)
    assert len(kept) == 1
