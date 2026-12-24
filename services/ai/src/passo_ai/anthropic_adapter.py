"""Adattatore Anthropic (proposta v0.2 §4.2, B23). Spento di default.

Si usa solo con PASSO_AI_MODE=LIVE, una chiave, un tetto di spesa e file del catalogo sintetico (decisione
D2): un file il cui sha256 non è nel catalogo è rifiutato prima di qualsiasi chiamata, e una chiamata che
potrebbe superare il tetto non parte. Output vincolato allo schema JSON dei contratti, poi validato con le
stesse regole del replay: una risposta che non passa diventa INVALID_RESPONSE, mai un dato parziale.

Dati inviati al fornitore (§4.3): i byte del file del catalogo, data di ricezione e numero di pagine per
l'estrazione; passaggio, estratti e stringhe vietate per l'indizio; per l'acquisizione (solo con
PASSO_AI_CAPTURE_LIVE=1) il messaggio, le foto e i PDF allegati e l'agenda con riferimenti opachi. Mai id di famiglia
o utente, note, riepiloghi. Nei log solo codici, mai testo del documento o della risposta (S1-10).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import anthropic

from passo_contracts.capture import (
    CAPTURE_SCHEMA_VERSION,
    CaptureEnvelope,
    CaptureMeta,
    CaptureOutput,
    CaptureRequest,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.extraction import (
    SCHEMA_VERSION,
    ExtractionResult,
    ExtractMeta,
    ExtractMode,
    ExtractRequest,
    ExtractResponse,
    Usage,
    validate_extraction,
)
from passo_contracts.formulary import (
    FORMULARY_SCHEMA_VERSION,
    FormularyEnvelope,
    FormularyMeta,
    FormularyOutput,
    FormularyRequest,
    validate_formulary,
)
from passo_contracts.hint import (
    HINT_SCHEMA_VERSION,
    HintEnvelope,
    HintMeta,
    HintOutput,
    HintRejected,
    HintRequest,
    validate_hint,
)
from passo_contracts.oral import (
    CompareEnvelope,
    CompareRequest,
    ConceptsEnvelope,
    ConceptsRequest,
    OralMeta,
    OralMode,
)

from . import oral_live, prompts
from .budget import BudgetExceeded, LedgerUnavailable, Price, SpendCap, estimate_input_tokens
from .replay import AdapterError

log = logging.getLogger("passo.ai.anthropic")

CAPTURE_CACHE_S = 600  # richieste identiche entro 10 minuti: una sola chiamata
CAPTURE_CACHE_MAX = 256
ATTACHMENT_TIMEOUT_S = 45
ATTACHMENT_MAX_TOKENS = 6000

FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass(frozen=True)
class Operation:
    model: str
    max_tokens: int
    timeout_s: float
    effort: str
    fallbacks: str | None = None


@dataclass(frozen=True)
class ModelConfig:
    operations: dict[str, Operation]
    prices: dict[str, Price]
    usd_to_eur: float

    @classmethod
    def load(cls, path: Path | None = None, *, override_model: str | None = None,
             section: str | None = None) -> ModelConfig:
        raw = json.loads((path or Path(__file__).with_name("models.json")).read_text(encoding="utf-8"))
        with_fallback = set(raw.get("server_side_fallback_models", []))
        operations = raw[section]["operations"] if section else raw["operations"]
        ops = {}
        for name, o in operations.items():
            model = override_model or o["model"]
            # Il parametro fallbacks esiste solo per alcuni modelli: mandarlo a Haiku 5.5 darebbe un 400.
            fallbacks = o.get("fallbacks") if model in with_fallback else None
            ops[name] = Operation(model=model, max_tokens=int(o["max_tokens"]), timeout_s=float(o["timeout_s"]),
                                  effort=o["effort"], fallbacks=fallbacks)
        prices = {m: Price(p["input"], p["output"]) for m, p in raw["prices_usd_per_mtok"].items()}
        return cls(ops, prices, float(raw["usd_to_eur"]))


def _schema(model: type) -> dict[str, Any]:
    """Schema dei contratti adattato a quanto accetta l'output strutturato dell'API.

    Tutte le proprietà diventano obbligatorie: ogni campo facoltativo dei contratti ammette già null o è una lista
    (il modello scrive null o []), e i campi facoltativi moltiplicano la grammatica compilata fino al rifiuto
    «compiled grammar is too large» (visto il 21/12 con lo schema dell'estrazione)."""
    schema = anthropic.transform_schema(model.model_json_schema(by_alias=True))
    _require_all(schema)
    return schema


def _extraction_schema() -> dict[str, Any]:
    """Schema dell'estrazione chiesto al modello, più piccolo di quello del contratto.

    Con lo schema intero la grammatica compilata supera il limite dell'API (21/12, Sonnet e Haiku 5.5). Due
    riduzioni, senza perdere informazione: niente `bbox` nelle evidenze (il modello non ha coordinate affidabili;
    il contratto lo ammette assente, si mostra la pagina intera) e `inference_note` come stringa semplice, vuota
    quando non serve. `_from_model` riporta la risposta alla forma del contratto prima della validazione."""
    schema = _schema(ExtractionResult)
    schema.get("$defs", {}).pop("BBox", None)
    _shrink(schema)
    return schema


def _shrink(node: Any) -> None:
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict):
            if "quote" in props and props.pop("bbox", None) is not None:
                node["required"] = list(props)
            if "inference_note" in props:
                props["inference_note"] = {
                    "type": "string",
                    "description": "Solo con basis INFERENCE: perché il valore si deduce (al massimo 300 caratteri). "
                    "Altrimenti stringa vuota.",
                }
        for value in node.values():
            _shrink(value)
    elif isinstance(node, list):
        for value in node:
            _shrink(value)


def _from_model(node: Any) -> Any:
    """Nota vuota → assente, come vuole il contratto (MISSING e EVIDENCE non hanno nota)."""
    if isinstance(node, dict):
        out = {k: _from_model(v) for k, v in node.items()}
        if isinstance(out.get("inference_note"), str) and not out["inference_note"].strip():
            out["inference_note"] = None
        return out
    if isinstance(node, list):
        return [_from_model(v) for v in node]
    return node


def _require_all(node: Any) -> None:
    if isinstance(node, dict):
        if node.get("type") == "object" and isinstance(node.get("properties"), dict):
            node["required"] = list(node["properties"])
        for value in node.values():
            _require_all(value)
    elif isinstance(node, list):
        for value in node:
            _require_all(value)


class AnthropicAdapter:
    mode = ExtractMode.LIVE

    def __init__(self, client: anthropic.AsyncAnthropic, config: ModelConfig, cap: SpendCap,
                 allowed_sha256: set[str], *, capture_enabled: bool = False,
                 oral_sha256: set[str] | None = None) -> None:
        if not allowed_sha256:
            raise ValueError("catalogo vuoto: nessun file ammesso")
        self.client = client
        self.config = config
        self.cap = cap
        self.allowed = frozenset(allowed_sha256)
        self._lock = threading.Lock()
        self.calls = 0
        self.hint_calls = 0
        self.formulary_calls = 0
        self.capture_calls = 0
        self.oral_calls = 0
        # CR-004: pagine e testo detto vanno al fornitore solo con PASSO_AI_ORAL_LIVE=1, e solo per i materiali
        # sintetici di cui si conosce lo sha (oral_sha256). None = spento.
        self.oral_sources = None if oral_sha256 is None else frozenset(oral_sha256)
        # CR-001: il testo libero dello studente va al fornitore solo se autorizzato a parte (PASSO_AI_CAPTURE_LIVE=1)
        self.capture_enabled = capture_enabled
        # CR-002: stessa richiesta (stesso testo, contesto e istante) entro 10 minuti = stessa risposta, senza una
        # seconda chiamata a pagamento (doppio invio, nuovo tentativo dopo una risposta persa).
        self._capture_cache: OrderedDict[str, tuple[float, CaptureEnvelope]] = OrderedDict()
        self._capture_schema = _schema(CaptureOutput)
        self._extract_schema = _extraction_schema()
        self._hint_schema = _schema(HintOutput)
        self._formulary_schema = _schema(FormularyOutput)
        self._oral_concepts_schema = _schema(oral_live.ModelConcepts)
        self._oral_compare_schema = _schema(oral_live.ModelCompare)

    @property
    def capture_mode(self) -> str:
        return "LIVE" if self.capture_enabled and "capture" in self.config.operations else "OFF"

    @property
    def oral_enabled(self) -> bool:
        return self.oral_sources is not None and {"oral_concepts", "oral_compare"} <= set(self.config.operations)

    # --- costo -----------------------------------------------------------------------------------------
    def _worst_case_eur(self, op: Operation, input_tokens: int) -> float:
        price = self.config.prices.get(op.model)
        if price is None:
            raise AdapterError(ErrorCode.BUDGET_EXCEEDED)  # senza prezzo non si può garantire il tetto
        return price.eur(input_tokens, op.max_tokens, self.config.usd_to_eur)

    def _actual(self, model: str, usage: Any) -> tuple[Usage, float | None]:
        tin = int(getattr(usage, "input_tokens", 0) or 0) + int(getattr(usage, "cache_creation_input_tokens", 0) or 0) \
            + int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        tout = int(getattr(usage, "output_tokens", 0) or 0)
        price = self.config.prices.get(model)
        if price is None:
            return Usage(cost_known=False, input_tokens=tin, output_tokens=tout), None
        eur = round(price.eur(tin, tout, self.config.usd_to_eur), 6)
        return Usage(cost_known=True, cost_eur=eur, input_tokens=tin, output_tokens=tout), eur

    # --- chiamata ----------------------------------------------------------------------------------------
    async def _call(self, op: Operation, system: str, content: list[dict], schema: dict, est_tokens: int):
        try:
            reservation = self.cap.reserve(self._worst_case_eur(op, est_tokens))
        except BudgetExceeded:
            log.warning("tetto di spesa raggiunto: chiamata non eseguita")
            raise AdapterError(ErrorCode.BUDGET_EXCEEDED) from None
        except LedgerUnavailable:
            log.warning("registro della spesa non raggiungibile: chiamata non eseguita")
            raise AdapterError(ErrorCode.AI_UNAVAILABLE) from None
        params: dict[str, Any] = {
            "model": op.model, "max_tokens": op.max_tokens, "system": system,
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": op.effort, "format": {"type": "json_schema", "schema": schema}},
        }
        started = time.monotonic()
        try:
            client = self.client.with_options(timeout=op.timeout_s, max_retries=0)
            if op.fallbacks:
                msg = await client.beta.messages.create(**params, betas=[FALLBACK_BETA], fallbacks=op.fallbacks)
            else:
                msg = await client.messages.create(**params)
        except anthropic.APITimeoutError:
            self.cap.settle(reservation, None)  # il fornitore potrebbe aver addebitato: resta la prenotazione
            raise AdapterError(ErrorCode.TIMEOUT) from None
        except anthropic.RateLimitError:
            self.cap.settle(reservation, 0.0)
            raise AdapterError(ErrorCode.TIMEOUT) from None
        except anthropic.APIStatusError as exc:
            self.cap.settle(reservation, None)
            log.warning("errore del fornitore: HTTP %s", exc.status_code)
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        except anthropic.APIConnectionError:
            self.cap.settle(reservation, None)
            raise AdapterError(ErrorCode.TIMEOUT) from None
        latency_ms = int((time.monotonic() - started) * 1000)
        model = getattr(msg, "model", None) or op.model
        usage, eur = self._actual(model, msg.usage)
        self.cap.settle(reservation, eur)
        if msg.stop_reason != "end_turn":
            log.warning("risposta non utilizzabile: stop_reason=%s", msg.stop_reason)
            raise AdapterError(ErrorCode.INVALID_RESPONSE)
        text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
        try:
            payload = json.loads(text)
        except ValueError:
            log.warning("risposta non JSON")
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        return payload, usage, latency_ms, model

    async def extract(self, req: ExtractRequest) -> ExtractResponse:
        with self._lock:
            self.calls += 1
        data = base64.b64decode(req.content_b64, validate=True)
        if hashlib.sha256(data).hexdigest() not in self.allowed:
            raise AdapterError(ErrorCode.CASE_INTEGRITY_FAILED)  # prima di qualsiasi chiamata (TC1, TC2)
        op = self.config.operations["extract"]
        if req.mime == "application/pdf":
            block = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                    "data": req.content_b64}}
            est = estimate_input_tokens(text_chars=len(prompts.EXTRACT_SYSTEM), pdf_pages=req.page_count)
        else:
            block = {"type": "image", "source": {"type": "base64", "media_type": req.mime, "data": req.content_b64}}
            est = estimate_input_tokens(text_chars=len(prompts.EXTRACT_SYSTEM), images=req.page_count)
        ask = {"type": "text", "text": f"Data di ricezione: {req.received_on.isoformat()} (fuso Europe/Rome). "
                                       f"Pagine: {req.page_count}. Proponi le bozze."}
        payload, usage, latency_ms, model = await self._call(op, prompts.EXTRACT_SYSTEM, [block, ask],
                                                             self._extract_schema, est)
        try:
            result = validate_extraction(_from_model(payload), page_count=req.page_count)
        except ValueError as exc:
            log.warning("output del modello non valido: %s", type(exc).__name__)
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        meta = ExtractMeta(schema_version=SCHEMA_VERSION, mode=self.mode, attempt=req.attempt, latency_ms=latency_ms,
                           usage=usage, model=model, prompt_version=prompts.EXTRACT_VERSION)
        return ExtractResponse(result=result, meta=meta)

    async def hint(self, req: HintRequest) -> HintEnvelope:
        with self._lock:
            self.hint_calls += 1
        op = self.config.operations["hint"]
        body = {
            "passaggio": req.step.prompt,
            "estratti": [{"id": e.excerpt_id, "pagina": e.page_ref, "testo": e.text} for e in req.excerpts],
            "da_non_scrivere": req.forbidden,
        }
        text = json.dumps(body, ensure_ascii=False)
        est = estimate_input_tokens(text_chars=len(prompts.HINT_SYSTEM) + len(text))
        payload, usage, latency_ms, model = await self._call(op, prompts.HINT_SYSTEM, [{"type": "text", "text": text}],
                                                             self._hint_schema, est)
        try:
            output = HintOutput.model_validate(payload)
        except ValueError:
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        try:
            validate_hint(output, req)  # stessa verifica del core, che resta l'autorità (RN05)
        except HintRejected as exc:
            log.info("indizio non valido: %s", exc.reason)
        meta = HintMeta(schema_version=HINT_SCHEMA_VERSION, mode=self.mode, latency_ms=latency_ms, usage=usage,
                        model=model, prompt_version=prompts.HINT_VERSION)
        return HintEnvelope(output=output, meta=meta)

    async def formulary(self, req: FormularyRequest) -> FormularyEnvelope:
        """Formulario in bozza (B20) dai soli estratti ricevuti. Le voci si controllano una per una nel core."""
        with self._lock:
            self.formulary_calls += 1
        op = self.config.operations["formulary"]
        body = {
            "materia": req.subject,
            "estratti": [{"id": e.excerpt_id, "pagina": e.page_ref, "testo": e.text} for e in req.excerpts],
        }
        text = json.dumps(body, ensure_ascii=False)
        est = estimate_input_tokens(text_chars=len(prompts.FORMULARY_SYSTEM) + len(text))
        payload, usage, latency_ms, model = await self._call(op, prompts.FORMULARY_SYSTEM,
                                                             [{"type": "text", "text": text}],
                                                             self._formulary_schema, est)
        try:
            output = FormularyOutput.model_validate(payload)
        except ValueError:
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        _, dropped = validate_formulary(output, req)  # stessa verifica del core, che resta l'autorità
        if dropped:
            log.info("formulario: %d voci non valide (%s)", len(dropped), ",".join(sorted(set(dropped))))
        meta = FormularyMeta(schema_version=FORMULARY_SCHEMA_VERSION, mode=self.mode, latency_ms=latency_ms,
                             usage=usage, model=model, prompt_version=prompts.FORMULARY_VERSION)
        return FormularyEnvelope(output=output, meta=meta)

    async def capture(self, req: CaptureRequest) -> CaptureEnvelope:
        """Interpretazione del messaggio (CR-001). Spenta finché non è autorizzata: testo libero di una persona,
        a differenza dei file del catalogo sintetico. Il core risolve date, riferimenti e duplicati."""
        with self._lock:
            self.capture_calls += 1
        if not self.capture_enabled or "capture" not in self.config.operations:
            log.info("acquisizione dal vivo non autorizzata: nessuna chiamata")
            raise AdapterError(ErrorCode.CAPTURE_UNHANDLED)
        op = self.config.operations["capture"]
        if req.attachments:  # foto e PDF: più tempo e più spazio per le trascrizioni in readings
            op = replace(op, timeout_s=max(op.timeout_s, ATTACHMENT_TIMEOUT_S),
                         max_tokens=max(op.max_tokens, ATTACHMENT_MAX_TOKENS))
        body = {
            "messaggio": req.text,
            "inviato_il": req.sent_at.isoformat(),
            "fuso": req.timezone,
            "agenda": [c.model_dump(mode="json") for c in req.context],
            "proposta": [r.model_dump(mode="json") for r in req.rows],
        }
        text = json.dumps(body, ensure_ascii=False)
        digest = hashlib.sha256(f"{op.model}|{prompts.CAPTURE_VERSION}|{req.origin}|{text}".encode())
        for a in req.attachments:
            digest.update(f"|{a.id}|{a.mime}|{a.content_b64 or ''}|{a.text or ''}".encode())
        key = digest.hexdigest()
        cached = self._cached_capture(key)
        if cached is not None:
            log.info("acquisizione: richiesta identica recente, nessuna nuova chiamata")
            return cached
        content, images, pdf_pages, chars = [], 0, 0, len(prompts.CAPTURE_SYSTEM) + len(text)
        for a in req.attachments:
            # Ogni allegato è preceduto dal suo nome: il modello lo cita in readings. Il contenuto resta un dato.
            content.append({"type": "text", "text": f"Allegato {a.id}:"})
            if a.text is not None:
                content.append({"type": "text", "text": a.text})
                chars += len(a.text)
            elif a.mime == "application/pdf":
                content.append({"type": "document", "source": {"type": "base64", "media_type": a.mime,
                                                               "data": a.content_b64}})
                pdf_pages += a.pages
            else:
                content.append({"type": "image", "source": {"type": "base64", "media_type": a.mime,
                                                            "data": a.content_b64}})
                images += 1
        content.append({"type": "text", "text": text})
        est = estimate_input_tokens(text_chars=chars, images=images, pdf_pages=pdf_pages)
        payload, usage, latency_ms, model = await self._call(op, prompts.CAPTURE_SYSTEM, content,
                                                             self._capture_schema, est)
        try:
            output = CaptureOutput.model_validate(payload)
        except ValueError:
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        sent = {a.id for a in req.attachments}
        if any(r.attachment not in sent for r in output.readings):
            log.warning("acquisizione: lettura di un allegato inesistente")
            raise AdapterError(ErrorCode.INVALID_RESPONSE)
        meta = CaptureMeta(schema_version=CAPTURE_SCHEMA_VERSION, mode=self.mode, latency_ms=latency_ms,
                           usage=usage, model=model, prompt_version=prompts.CAPTURE_VERSION)
        envelope = CaptureEnvelope(output=output, meta=meta)
        self._remember_capture(key, envelope)
        return envelope

    def _cached_capture(self, key: str) -> CaptureEnvelope | None:
        now = time.monotonic()
        with self._lock:
            for k in [k for k, (at, _) in self._capture_cache.items() if now - at > CAPTURE_CACHE_S]:
                del self._capture_cache[k]
            hit = self._capture_cache.get(key)
        if hit is None:
            return None
        env = hit[1]
        free = env.meta.model_copy(update={"usage": Usage(cost_known=True, cost_eur=0.0), "latency_ms": 0})
        return env.model_copy(update={"meta": free})

    def _remember_capture(self, key: str, envelope: CaptureEnvelope) -> None:
        with self._lock:
            self._capture_cache[key] = (time.monotonic(), envelope)
            while len(self._capture_cache) > CAPTURE_CACHE_MAX:
                self._capture_cache.popitem(last=False)

    # --- Ripeti con Passo (CR-004) ------------------------------------------------------------------------
    async def _oral_call(self, name: str, system: str, body: str, schema: dict, shas: set[str]):
        with self._lock:
            self.oral_calls += 1
        if not self.oral_enabled:
            raise AdapterError(ErrorCode.AI_UNAVAILABLE)
        if not shas <= self.oral_sources:
            raise AdapterError(ErrorCode.CASE_INTEGRITY_FAILED)  # prima di qualsiasi chiamata
        op = self.config.operations[name]
        est = estimate_input_tokens(text_chars=len(system) + len(body))
        try:
            return await self._call(op, system, [{"type": "text", "text": body}], schema, est)
        except AdapterError as exc:
            if exc.code is ErrorCode.TIMEOUT:  # fornitore irraggiungibile o lento: si dice, non si ripiega
                raise AdapterError(ErrorCode.AI_UNAVAILABLE) from None
            raise

    def _oral_meta(self, usage: Usage, latency_ms: int, model: str, prompt: str) -> OralMeta:
        return OralMeta(mode=OralMode.LIVE, engine_version=oral_live.ENGINE_VERSION, latency_ms=latency_ms,
                        usage=usage, model=model, prompt_version=prompt)

    async def oral_concepts(self, req: ConceptsRequest) -> ConceptsEnvelope:
        payload, usage, latency_ms, model = await self._oral_call(
            "oral_concepts", prompts.ORAL_CONCEPTS_SYSTEM, oral_live.concepts_body(req), self._oral_concepts_schema,
            {p.source_sha for p in req.pages})
        try:
            output = oral_live.concepts_from_model(payload, req)
        except ValueError as exc:
            log.warning("concetti dal modello non validi: %s", type(exc).__name__)
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        return ConceptsEnvelope(output=output,
                                meta=self._oral_meta(usage, latency_ms, model, prompts.ORAL_CONCEPTS_VERSION))

    async def oral_compare(self, req: CompareRequest) -> CompareEnvelope:
        payload, usage, latency_ms, model = await self._oral_call(
            "oral_compare", prompts.ORAL_COMPARE_SYSTEM, oral_live.compare_body(req), self._oral_compare_schema,
            {r.source_sha for c in req.concepts for r in c.refs})
        try:
            output = oral_live.compare_from_model(payload, req)
        except ValueError as exc:
            log.warning("confronto del modello non valido: %s", type(exc).__name__)
            raise AdapterError(ErrorCode.INVALID_RESPONSE) from None
        return CompareEnvelope(output=output,
                               meta=self._oral_meta(usage, latency_ms, model, prompts.ORAL_COMPARE_VERSION))
