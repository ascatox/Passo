"""Tetto di spesa per le chiamate reali (decisione D2, B23).

Prima di ogni chiamata si prenota il costo massimo possibile: token d'ingresso stimati per eccesso più
`max_tokens` in uscita, al prezzo del modello. Se la prenotazione supera il tetto, la chiamata non parte
(BUDGET_EXCEEDED) e l'app passa al manuale (RF16). Dopo la risposta si registra il costo vero; se il costo
non è noto (modello senza prezzo in configurazione) resta il costo prenotato, mai zero.

Il registro è un file JSON per mese (Europe/Rome), così un riavvio non azzera la spesa.
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROME = ZoneInfo("Europe/Rome")

# Stime per eccesso dei token d'ingresso (documentazione Anthropic: immagine ≈ larghezza × altezza / 750,
# ridimensionata oltre 1568 px sul lato lungo; una pagina PDF costa testo + immagine della pagina).
IMAGE_TOKENS_MAX = 1600
PDF_PAGE_TOKENS = 3000
CHARS_PER_TOKEN = 3


def estimate_input_tokens(*, text_chars: int = 0, images: int = 0, pdf_pages: int = 0) -> int:
    return math.ceil(text_chars / CHARS_PER_TOKEN) + images * IMAGE_TOKENS_MAX + pdf_pages * PDF_PAGE_TOKENS + 500


@dataclass(frozen=True)
class Price:
    input_usd_per_mtok: float
    output_usd_per_mtok: float

    def eur(self, input_tokens: int, output_tokens: int, usd_to_eur: float) -> float:
        usd = (input_tokens * self.input_usd_per_mtok + output_tokens * self.output_usd_per_mtok) / 1_000_000
        return usd * usd_to_eur


class BudgetExceeded(Exception):
    pass


@dataclass
class Reservation:
    amount_eur: float
    month: str
    settled: bool = False


class SpendCap:
    def __init__(self, limit_eur: float, ledger: Path, *, now=lambda: datetime.now(ROME)) -> None:
        if not limit_eur > 0:
            raise ValueError("tetto di spesa mancante o non positivo")
        self.limit_eur = limit_eur
        self.ledger = ledger
        self._now = now
        self._lock = threading.Lock()

    def _month(self) -> str:
        return self._now().strftime("%Y-%m")

    def _read(self) -> dict[str, float]:
        if not self.ledger.exists():
            return {}
        return {k: float(v) for k, v in json.loads(self.ledger.read_text(encoding="utf-8")).items()}

    def _write(self, data: dict[str, float]) -> None:
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ledger.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        tmp.replace(self.ledger)

    def spent_eur(self) -> float:
        with self._lock:
            return self._read().get(self._month(), 0.0)

    def reserve(self, amount_eur: float) -> Reservation:
        """Prenota il costo massimo. Solleva BudgetExceeded senza registrare nulla se si supera il tetto."""
        with self._lock:
            data = self._read()
            month = self._month()
            spent = data.get(month, 0.0)
            if spent + amount_eur > self.limit_eur:
                raise BudgetExceeded()
            data[month] = spent + amount_eur
            self._write(data)
            return Reservation(amount_eur, month)

    def settle(self, r: Reservation, actual_eur: float | None) -> None:
        """Sostituisce la prenotazione con il costo vero. Senza costo noto resta la prenotazione."""
        if r.settled:
            return
        r.settled = True
        if actual_eur is None:
            return
        with self._lock:
            data = self._read()
            data[r.month] = max(0.0, data.get(r.month, 0.0) - r.amount_eur + actual_eur)
            self._write(data)
