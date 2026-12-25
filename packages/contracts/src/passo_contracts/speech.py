"""Contratto privato core -> stt per la trascrizione di un segmento audio (CR-004 O1).

Il core invia i soli byte dell'audio, con il formato nel Content-Type. La risposta porta i pezzi di testo con
il loro intervallo nell'audio e, per i punti che il motore segnala come poco sicuri, gli intervalli di
caratteri da ricontrollare. Nessuna percentuale esce dal servizio. Un elenco di pezzi vuoto è un esito valido:
nel segmento non c'è parlato.

JSON in snake_case, come gli altri contratti privati; fa eccezione solo il nome ``from`` degli intervalli.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import ConfigDict, Field, model_validator

from .errors import StrictModel

SPEECH_SCHEMA_VERSION = "speech-1"
TRANSCRIBE_PATH = "/internal/v1/transcribe"
SERVICE_TOKEN_HEADER = "X-Passo-Service-Token"  # noqa: S105 nome dell'intestazione, non un segreto
SEGMENT_ORD_HEADER = "X-Passo-Segment-Ord"
MAX_AUDIO_BYTES = 12 * 1024 * 1024
MAX_SEGMENT_SECONDS = 600
# Formati di registrazione dei browser (webm/opus, mp4/aac su Safari) più ogg e wav. I parametri (codecs) sono ammessi.
AUDIO_MEDIA_TYPES = frozenset({"audio/webm", "audio/mp4", "audio/ogg", "audio/wav"})


def base_media_type(content_type: str | None) -> str | None:
    """Tipo senza parametri, se ammesso: ``audio/webm;codecs=opus`` -> ``audio/webm``. Altrimenti None."""
    base = (content_type or "").split(";", 1)[0].strip().lower()
    return base if base in AUDIO_MEDIA_TYPES else None


class SpeechMode(StrEnum):
    LOCAL = "LOCAL"  # motore vero sul computer che ospita il servizio
    REPLAY = "REPLAY"  # testi registrati, solo in locale e nei test
    REMOTE = "REMOTE"  # modello esterno con la chiave della famiglia (CR-004 O9)


class SpeechRange(StrictModel):
    """Intervallo di caratteri [from, to) nel testo del pezzo. In JSON la chiave è ``from``."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, populate_by_name=True,
                              serialize_by_alias=True)

    from_: Annotated[int, Field(ge=0, alias="from")]
    to: Annotated[int, Field(gt=0)]

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.to <= self.from_:
            raise ValueError("intervallo vuoto")
        return self


class SpeechPiece(StrictModel):
    """Un pezzo di parlato: inizio e fine nell'audio del segmento, testo, punti incerti."""

    start_ms: Annotated[int, Field(ge=0)]
    end_ms: Annotated[int, Field(ge=0)]
    text: Annotated[str, Field(min_length=1, max_length=20_000)]
    uncertain: list[SpeechRange] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        if self.end_ms < self.start_ms:
            raise ValueError("fine prima dell'inizio")
        if any(r.to > len(self.text) for r in self.uncertain):
            raise ValueError("intervallo incerto oltre il testo")
        return self


class SpeechResult(StrictModel):
    pieces: list[SpeechPiece]
    language: Annotated[str, Field(max_length=8)]
    model: Annotated[str, Field(max_length=200)]
    mode: SpeechMode
    elapsed_ms: Annotated[int, Field(ge=0)]
    duration_ms: Annotated[int, Field(ge=0, description="Durata dell'audio ricevuto")]


class SpeechHealth(StrictModel):
    """GET /healthz. ``ready`` falso: il servizio è vivo ma non sa ancora (o non può) trascrivere."""

    status: Literal["ok"] = "ok"
    mode: SpeechMode
    model: Annotated[str, Field(max_length=200)]
    ready: bool
