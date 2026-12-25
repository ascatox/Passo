"""La scelta della trascrizione di una famiglia e la sua chiave (CR-004 O9).

La chiave arriva una volta, si cifra con AES-GCM e da lì esce solo per chiamare il fornitore: mai in risposte, log,
errori o rappresentazioni. La chiave di cifratura deriva da un segreto del server; l'AAD lega il testo cifrato alla
famiglia e al fornitore. Se il segreto cambia, la chiave non si legge più e va reinserita.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from uuid import UUID

import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from passo_contracts.api import OralSttPut, OralSttView, SttProviderId, SttProviderInfo
from passo_contracts.errors import ErrorCode

from .db import Principal
from .errors import ApiError
from .oral_stt_remote import PROVIDERS
from .settings import Settings

log = logging.getLogger("passo.core.oral")

NONCE_BYTES = 12
INFO = b"passo-oral-stt-key-v1"


@dataclass(frozen=True)
class Family:
    """Ciò che serve a sapere dove va la voce. La chiave non c'è."""

    provider: SttProviderId
    usable: bool  # falso: la chiave salvata non si decifra più


@dataclass(frozen=True)
class Choice:
    """La richiesta di salvataggio, pronta per la verifica presso il fornitore."""

    provider: SttProviderId
    model: str
    key: str
    previous: bytes | None  # il cifrato riusato, se la chiave non è stata riscritta

    def __repr__(self) -> str:
        return f"Choice({self.provider.value})"


def ready(cur: psycopg.Cursor) -> bool:
    """Senza la 0026 tutto resta come prima."""
    cur.execute("SELECT to_regclass('app.oral_stt') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def _cipher(settings: Settings) -> AESGCM:
    secret = (settings.secrets_key or settings.url_signing_secret).encode()
    return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=INFO).derive(secret))


def _aad(household_id: UUID, provider: str) -> bytes:
    return f"{household_id}|{provider}".encode()


def encrypt(settings: Settings, household_id: UUID, provider: str, key: str) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return nonce + _cipher(settings).encrypt(nonce, key.encode(), _aad(household_id, provider))


def decrypt(settings: Settings, household_id: UUID, provider: str, data: bytes) -> str | None:
    try:
        return _cipher(settings).decrypt(data[:NONCE_BYTES], data[NONCE_BYTES:],
                                         _aad(household_id, provider)).decode()
    except (InvalidTag, ValueError):
        return None


def _row(cur: psycopg.Cursor, household_id: UUID, *, lock: bool = False) -> dict | None:
    cur.execute("SELECT provider, model, key_cipher, key_last4, updated_at FROM app.oral_stt WHERE household_id = %s"  # noqa: S608
                + (" FOR UPDATE" if lock else ""), (household_id,))  # noqa: S608 (testi fissi)
    return cur.fetchone()


def family(cur: psycopg.Cursor, settings: Settings, household_id: UUID) -> Family | None:
    """La scelta della famiglia; None se non ce n'è una (o manca la 0026)."""
    row = _row(cur, household_id) if ready(cur) else None
    if row is None:
        return None
    usable = decrypt(settings, household_id, row["provider"], bytes(row["key_cipher"])) is not None
    return Family(SttProviderId(row["provider"]), usable)


def secret(cur: psycopg.Cursor, settings: Settings, household_id: UUID, provider: str) -> tuple[str, str] | None:
    """Modello e chiave, al momento della chiamata. None se nel frattempo la scelta è cambiata o è stata tolta."""
    row = _row(cur, household_id) if ready(cur) else None
    if row is None or row["provider"] != provider:
        return None  # la voce non parte mai verso un fornitore diverso da quello mostrato
    key = decrypt(settings, household_id, provider, bytes(row["key_cipher"]))
    return None if key is None else (row["model"], key)


def view(cur: psycopg.Cursor, settings: Settings, household_id: UUID, synthetic: bool) -> OralSttView:
    row = _row(cur, household_id)
    out = OralSttView(
        configured=row is not None, real_voice_blocked=not synthetic and not settings.oral_real_voice,
        test_provider=bool(settings.stt_fake_url),
        providers=[SttProviderInfo(id=p, label=info.label, default_model=info.models[0], models=list(info.models))
                   for p, info in PROVIDERS.items()])
    if row is None:
        return out
    return out.model_copy(update={
        "provider": SttProviderId(row["provider"]), "model": row["model"], "key_last4": row["key_last4"],
        "updated_at": row["updated_at"],
        "needs_key": decrypt(settings, household_id, row["provider"], bytes(row["key_cipher"])) is None})


def choose(cur: psycopg.Cursor, settings: Settings, household_id: UUID, body: OralSttPut) -> Choice:
    """La scelta da verificare: con la chiave scritta adesso, o con quella già salvata per lo stesso fornitore."""
    if body.key is not None:
        return Choice(body.provider, body.model, body.key.get_secret_value(), None)
    row = _row(cur, household_id)
    if row is None or row["provider"] != body.provider.value:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Scrivi la chiave di questo fornitore", fields=["key"])
    key = decrypt(settings, household_id, row["provider"], bytes(row["key_cipher"]))
    if key is None:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "La chiave salvata non si legge più: scrivila di nuovo",
                       fields=["key"])
    return Choice(body.provider, body.model, key, bytes(row["key_cipher"]))


def save(cur: psycopg.Cursor, settings: Settings, household_id: UUID, principal: Principal, choice: Choice) -> None:
    """Dopo la verifica. La chiave riusata vale solo se nel frattempo nessuno l'ha cambiata o tolta."""
    if choice.previous is not None:
        row = _row(cur, household_id, lock=True)
        if row is None or bytes(row["key_cipher"]) != choice.previous:
            raise ApiError(409, ErrorCode.VERSION_MISMATCH, "La scelta è cambiata altrove: ricarica la pagina")
    cur.execute(
        "INSERT INTO app.oral_stt (household_id, provider, model, key_cipher, key_last4, consent_at, consent_user) "
        "VALUES (%s, %s, %s, %s, %s, now(), %s) ON CONFLICT (household_id) DO UPDATE SET provider = "
        "excluded.provider, model = excluded.model, key_cipher = excluded.key_cipher, key_last4 = excluded.key_last4, "
        "consent_at = now(), consent_user = excluded.consent_user, updated_at = now()",
        (household_id, choice.provider.value, choice.model,
         encrypt(settings, household_id, choice.provider.value, choice.key), choice.key[-4:], principal.user_id))
    log.info("trascrizione: chiave salvata (%s)", choice.provider.value)


def remove(cur: psycopg.Cursor, household_id: UUID) -> None:
    cur.execute("DELETE FROM app.oral_stt WHERE household_id = %s", (household_id,))
    if cur.rowcount:
        log.info("trascrizione: chiave tolta")
