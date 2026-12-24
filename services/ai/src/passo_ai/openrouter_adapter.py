"""Adattatore OpenRouter (fornitore alternativo, 19/12/2026). Spento di default come l'AnthropicAdapter.

Stesse regole: solo con PASSO_AI_MODE=LIVE, una chiave, un tetto di spesa e file del catalogo sintetico; il
costo massimo si prenota prima di ogni chiamata e una chiamata che potrebbe superare il tetto non parte.
Stessi prompt, stesso schema dei contratti, stessa validazione: cambia solo il trasporto.

Differenze rispetto all'API Anthropic diretta:
- I prezzi non sono in models.json: si leggono all'avvio da GET /api/v1/models (USD per token). Un modello senza
  prezzo, o con prezzo dinamico, non si usa: senza prezzo il tetto non è garantito.
- Il costo vero è `usage.cost` della risposta (crediti OpenRouter, in dollari), che include il ricarico.
- Instradamento: solo fornitori che supportano tutti i parametri (output strutturato compreso) e che non
  conservano i dati per addestramento (`data_collection: deny`), con `max_price` pari ai prezzi letti all'avvio.
  Fase 7b: solo endpoint Zero Data Retention (`zdr: true`), perché possono passare foto e PDF veri di uno
  studente. Per Sonnet 5.5 sono Claude su Google Vertex e su Amazon Bedrock (22/12/2026); l'endpoint diretto di
  Anthropic su OpenRouter non è ZDR e resta escluso. Il modello resta un modello Anthropic.
- PDF: elaborazione nativa del modello se c'è, altrimenti OCR di OpenRouter (2 $ ogni 1000 pagine), compreso
  nella prenotazione.

Dati inviati: gli stessi dell'AnthropicAdapter (§4.3). Nei log solo codici, mai testo.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import httpx

from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import Usage

from .anthropic_adapter import AnthropicAdapter, ModelConfig, Operation
from .budget import PDF_PAGE_TOKENS, BudgetExceeded, LedgerUnavailable, Price, SpendCap
from .replay import AdapterError

log = logging.getLogger("passo.ai.openrouter")

BASE_URL = "https://openrouter.ai/api/v1"
OCR_USD_PER_PAGE = 0.002  # file-parser mistral-ocr, quando il modello non legge i PDF da solo


def fetch_prices(client: httpx.Client, models: set[str]) -> dict[str, Price]:
    """Prezzi correnti dei modelli richiesti, in USD per milione di token. Un modello assente, gratuito a
    tempo o con prezzo dinamico ("-1") resta fuori: l'adattatore poi rifiuta di chiamarlo."""
    res = client.get(f"{BASE_URL}/models")
    res.raise_for_status()
    out: dict[str, Price] = {}
    for m in res.json().get("data", []):
        if m.get("id") not in models:
            continue
        p = m.get("pricing") or {}
        try:
            prompt, completion = float(p["prompt"]), float(p["completion"])
        except (KeyError, TypeError, ValueError):
            continue
        if prompt < 0 or completion < 0:
            continue
        out[m["id"]] = Price(prompt * 1_000_000, completion * 1_000_000)
    return out


def _to_openai(block: dict) -> dict:
    """Blocchi nel formato dell'API Anthropic -> parti di messaggio nel formato chat di OpenRouter."""
    if block["type"] == "text":
        return {"type": "text", "text": block["text"]}
    src = block["source"]
    url = f"data:{src['media_type']};base64,{src['data']}"
    if block["type"] == "image":
        return {"type": "image_url", "image_url": {"url": url}}
    if block["type"] == "document":
        return {"type": "file", "file": {"filename": "documento.pdf", "file_data": url}}
    raise ValueError(block["type"])


def load_config(http: httpx.Client, *, override_model: str | None = None) -> ModelConfig:
    """Operazioni dalla sezione "openrouter" di models.json, prezzi da OpenRouter al momento dell'avvio."""
    base = ModelConfig.load(section="openrouter", override_model=override_model)
    prices = fetch_prices(http, {op.model for op in base.operations.values()})
    missing = sorted({op.model for op in base.operations.values()} - set(prices))
    if missing:
        raise RuntimeError(f"OpenRouter: modello sconosciuto o senza prezzo fisso: {', '.join(missing)}")
    return ModelConfig(base.operations, prices, base.usd_to_eur)


class OpenRouterAdapter(AnthropicAdapter):
    """Eredita prenotazione, controllo del catalogo, prompt e validazione; sostituisce solo la chiamata."""

    def __init__(self, client: httpx.AsyncClient, config: ModelConfig, cap: SpendCap, allowed_sha256: set[str], *,
                 capture_enabled: bool = False, oral_sha256: set[str] | None = None) -> None:
        super().__init__(client, config, cap, allowed_sha256,  # type: ignore[arg-type]
                         capture_enabled=capture_enabled, oral_sha256=oral_sha256)

    def _worst_case_eur(self, op: Operation, input_tokens: int, pdf_pages: int = 0) -> float:
        base = super()._worst_case_eur(op, input_tokens)
        return base + pdf_pages * OCR_USD_PER_PAGE * self.config.usd_to_eur

    def _actual(self, model: str, usage: Any) -> tuple[Usage, float | None]:
        usage = usage or {}
        tin, tout = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        cost = usage.get("cost")
        if isinstance(cost, (int, float)) and cost >= 0:
            eur = round(float(cost) * self.config.usd_to_eur, 6)
            return Usage(cost_known=True, cost_eur=eur, input_tokens=tin, output_tokens=tout), eur
        price = self.config.prices.get(model)
        if price is None:
            return Usage(cost_known=False, input_tokens=tin, output_tokens=tout), None
        eur = round(price.eur(tin, tout, self.config.usd_to_eur), 6)
        return Usage(cost_known=True, cost_eur=eur, input_tokens=tin, output_tokens=tout), eur

    async def _call(self, op: Operation, system: str, content: list[dict], schema: dict, est_tokens: int):
        # Pagine stimate per eccesso dalla stessa stima dei token (ogni pagina PDF vale PDF_PAGE_TOKENS).
        has_pdf = any(b.get("type") == "document" for b in content)
        pdf_pages = max(1, est_tokens // PDF_PAGE_TOKENS) if has_pdf else 0
        try:
            reservation = self.cap.reserve(self._worst_case_eur(op, est_tokens, pdf_pages))
        except BudgetExceeded:
            log.warning("tetto di spesa raggiunto: chiamata non eseguita")
            raise AdapterError(ErrorCode.BUDGET_EXCEEDED) from None
        except LedgerUnavailable:
            log.warning("registro della spesa non raggiungibile: chiamata non eseguita")
            raise AdapterError(ErrorCode.AI_UNAVAILABLE) from None
        price = self.config.prices[op.model]  # presente: _worst_case_eur l'ha già verificato
        body: dict[str, Any] = {
            "model": op.model,
            "max_tokens": op.max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": [_to_openai(b) for b in content]}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "passo", "strict": True,
                                                                        "schema": schema}},
            "reasoning": {"effort": op.effort},
            "provider": {"require_parameters": True, "data_collection": "deny", "zdr": True,
                         "max_price": {"prompt": price.input_usd_per_mtok, "completion": price.output_usd_per_mtok}},
        }
        if pdf_pages:
            body["plugins"] = [{"id": "file-parser", "pdf": {"engine": "native"}}]
        started = time.monotonic()
        try:
            res = await self.client.post(f"{BASE_URL}/chat/completions", json=body, timeout=op.timeout_s)
        except httpx.TimeoutException:
            self.cap.settle(reservation, None)  # il fornitore potrebbe aver addebitato: resta la prenotazione
            raise AdapterError(ErrorCode.TIMEOUT) from None
        except httpx.HTTPError:
            self.cap.settle(reservation, None)
            raise AdapterError(ErrorCode.TIMEOUT) from None
        latency_ms = int((time.monotonic() - started) * 1000)
        if res.status_code != 200:
            # 400 richiesta rifiutata, 402 credito esaurito, 429 limite di frequenza: nessun addebito. Altri: prudenza.
            self.cap.settle(reservation, 0.0 if res.status_code in (400, 402, 429) else None)
            log.warning("errore del fornitore: HTTP %s", res.status_code)
            if res.status_code == 402:
                raise AdapterError(ErrorCode.BUDGET_EXCEEDED)
            raise AdapterError(ErrorCode.TIMEOUT if res.status_code in (408, 429, 502, 503, 504)
                               else ErrorCode.INVALID_RESPONSE)
        try:
            data = res.json()
        except ValueError:
            self.cap.settle(reservation, None)
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        model = data.get("model") or op.model
        usage, eur = self._actual(model, data.get("usage"))
        self.cap.settle(reservation, eur)
        choice = (data.get("choices") or [{}])[0]
        if choice.get("finish_reason") != "stop" or data.get("error"):
            log.warning("risposta non utilizzabile: finish_reason=%s", choice.get("finish_reason"))
            raise AdapterError(ErrorCode.INVALID_RESPONSE)
        text = (choice.get("message") or {}).get("content") or ""
        if isinstance(text, list):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        try:
            payload = json.loads(text)
        except ValueError:
            log.warning("risposta non JSON")
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        return payload, usage, latency_ms, model
