"""Bootstrap dello staging gratuito: password dei ruoli ricavate dalle stringhe di connessione."""

from passo_db.staging_bootstrap import main, password_from_url, role_passwords


def test_password_from_url_decodes() -> None:
    assert password_from_url("postgresql://passo_core.ref:a%40b@h:5432/postgres") == "a@b"
    assert password_from_url("postgresql://u@h/db") is None
    assert password_from_url(None) is None


def test_role_passwords_prefers_explicit() -> None:
    env = {
        "PASSO_CORE_DATABASE_URL": "postgresql://passo_core.ref:dallurl@h:5432/postgres",
        "PASSO_WORKER_DB_PASSWORD": "esplicita",
        "PASSO_WORKER_DATABASE_URL": "postgresql://passo_worker.ref:altra@h:5432/postgres",
    }
    assert role_passwords(env) == {"passo_core": "dallurl", "passo_worker": "esplicita"}


def test_without_migration_url_does_nothing(monkeypatch) -> None:
    monkeypatch.delenv("PASSO_MIGRATION_DATABASE_URL", raising=False)
    assert main() == 0
