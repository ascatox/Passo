"""B03 · Lo schema dei contratti coincide con lo snapshot versionato (incluso l'enum ErrorCode, S1-05)."""

from passo_contracts import snapshot


def test_contract_snapshot_unchanged() -> None:
    assert snapshot.SNAPSHOT.exists(), "esegui: make contracts"
    assert snapshot.SNAPSHOT.read_text(encoding="utf-8") == snapshot.render()


def test_snapshot_contains_error_enum() -> None:
    data = snapshot.build()
    for code in ("TIMEOUT", "INVALID_RESPONSE", "BUDGET_EXCEEDED", "DEADLINE_EXCEEDED"):
        assert code in data["error_codes"]
