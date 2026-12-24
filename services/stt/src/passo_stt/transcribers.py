"""Adattatori di trascrizione: motore vero (faster-whisper) e replay per i test.

Regole comuni (CR-004): l'audio resta in memoria, nessun file temporaneo; nei log mai testo né audio; il testo
non si riscrive e non si inventa. Se il motore non c'è, il servizio lo dice (503) e basta.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from passo_contracts.speech import (
    MAX_SEGMENT_SECONDS,
    SpeechMode,
    SpeechPiece,
    SpeechRange,
)

log = logging.getLogger("passo.stt")

SAMPLE_RATE = 16_000
# Una parola con probabilità sotto questa soglia è «da ricontrollare». La soglia resta dentro il servizio:
# all'esterno escono solo gli intervalli di caratteri, mai percentuali.
UNCERTAIN_BELOW = 0.5
# Margine sul limite di 10 minuti: la durata reale di un segmento può superare di poco quella dichiarata.
MAX_DECODED_SECONDS = MAX_SEGMENT_SECONDS + 60
LANGUAGE = "it"
# Trascrizione fedele: niente contesto dal pezzo precedente, niente suggerimenti sul contenuto, e il filtro
# della voce per non inventare frasi nel silenzio.
TRANSCRIBE_OPTIONS: dict[str, Any] = {
    "language": LANGUAGE,
    "condition_on_previous_text": False,
    "vad_filter": True,
    "word_timestamps": True,
    "initial_prompt": None,
}
# Una pausa più lunga di così divide il pezzo: il filtro della voce unisce il parlato e, senza il taglio, un pezzo
# coprirebbe anche il silenzio, e «riascolta questo punto» partirebbe nel posto sbagliato.
SPLIT_PAUSE_S = 2.0
_PUNCTUATION = " \t\n.,;:!?…\"'«»“”()[]{}-"


class EngineUnavailable(Exception):
    """Motore non pronto o in errore: 503 STT_UNAVAILABLE."""


class AudioUnreadable(Exception):
    """Byte che non si decodificano come audio: 422 AUDIO_UNREADABLE."""


class AudioTooLong(Exception):
    """Audio più lungo del limite di un segmento: 413 TOO_LARGE."""


class Outcome:
    """Esito grezzo di un adattatore."""

    def __init__(self, pieces: list[SpeechPiece], duration_ms: int) -> None:
        self.pieces = pieces
        self.duration_ms = duration_ms


def model_label(model: str) -> str:
    """Nome da mostrare: mai il percorso completo di una cartella."""
    return Path(model).name or model


def _merge(ranges: list[tuple[int, int]]) -> list[SpeechRange]:
    """Parole incerte vicine (separate al più da uno spazio) diventano un intervallo solo."""
    out: list[list[int]] = []
    for start, end in ranges:
        if out and start - out[-1][1] <= 1:
            out[-1][1] = end
        else:
            out.append([start, end])
    return [SpeechRange(from_=a, to=b) for a, b in out]


def _piece(words: list[Any], text_alone: str, start_s: float, end_s: float) -> SpeechPiece | None:
    raw = "".join(w.word for w in words) if words else text_alone
    text = raw.strip()
    if not text:
        return None
    lead = len(raw) - len(raw.lstrip())
    ranges: list[tuple[int, int]] = []
    pos = 0
    for w in words:
        start, pos = pos, pos + len(w.word)
        if w.probability >= UNCERTAIN_BELOW:
            continue
        core = w.word.strip(_PUNCTUATION)
        if not core:
            continue
        a = start + w.word.index(core) - lead
        ranges.append((a, a + len(core)))
    start_ms = max(0, round(start_s * 1000))
    return SpeechPiece(start_ms=start_ms, end_ms=max(start_ms, round(end_s * 1000)), text=text,
                       uncertain=_merge(ranges))


def pieces_from_segment(segment: Any) -> list[SpeechPiece]:
    """Un segmento di faster-whisper -> pezzi del contratto, di solito uno. Il testo nasce dalle parole, così
    gli intervalli incerti cadono esattamente sui caratteri giusti."""
    words = list(segment.words or [])
    if not words:
        piece = _piece([], segment.text, segment.start, segment.end)
        return [piece] if piece else []
    groups = [[words[0]]]
    for before, word in zip(words, words[1:], strict=False):
        if word.start - before.end > SPLIT_PAUSE_S:
            groups.append([])
        groups[-1].append(word)
    pieces = [_piece(g, "", segment.start if i == 0 else g[0].start,
                     segment.end if i == len(groups) - 1 else g[-1].end) for i, g in enumerate(groups)]
    return [p for p in pieces if p]


def decode(data: bytes, max_seconds: int = MAX_DECODED_SECONDS):
    """Byte -> campioni mono a 16 kHz, tutto in memoria. Si ferma al limite di durata, così un file molto
    compresso e lunghissimo non riempie la memoria."""
    import av
    import numpy as np

    raw = bytearray()
    limit = max_seconds * SAMPLE_RATE * 2
    try:
        resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        with av.open(io.BytesIO(data), mode="r", metadata_errors="ignore") as container:
            if not container.streams.audio:
                raise AudioUnreadable
            for frame in container.decode(audio=0):
                for out in resampler.resample(frame):
                    raw += out.to_ndarray().tobytes()
                if len(raw) > limit:
                    raise AudioTooLong
            for out in resampler.resample(None):
                raw += out.to_ndarray().tobytes()
    except (AudioUnreadable, AudioTooLong):
        raise
    except Exception as exc:  # errori di PyAV e FFmpeg: il messaggio può citare il contenuto, non si riporta
        raise AudioUnreadable from exc
    if not raw:
        raise AudioUnreadable
    return np.frombuffer(bytes(raw), dtype=np.int16).astype(np.float32) / 32768.0


class WhisperTranscriber:
    """faster-whisper in int8 su CPU. Il modello si carica all'avvio in un thread: finché non è pronto il
    servizio risponde 503."""

    mode = SpeechMode.LOCAL

    def __init__(self, model: str = "small", threads: int = 0) -> None:
        self.model_name = model
        self.model = model_label(model)
        self.threads = threads
        self._engine: Any = None
        self._loader: threading.Thread | None = None

    @property
    def ready(self) -> bool:
        return self._engine is not None

    def start(self) -> None:
        self._loader = threading.Thread(target=self.load, name="stt-modello", daemon=True)
        self._loader.start()

    def load(self) -> None:
        started = time.monotonic()
        try:
            from faster_whisper import WhisperModel

            # Il registro di faster-whisper può citare il testo nei livelli bassi: solo avvisi ed errori.
            logging.getLogger("faster_whisper").setLevel(logging.WARNING)
            engine = WhisperModel(self.model_name, device="cpu", compute_type="int8", cpu_threads=self.threads)
        except ImportError:
            log.warning("motore non installato: serve l'extra «whisper» di passo-stt")
            return
        except Exception as exc:  # modello mancante, non scaricabile o rovinato
            log.warning("modello %s non caricato (%s)", self.model, type(exc).__name__)
            return
        self._engine = engine
        log.info("modello %s pronto in %.1f s", self.model, time.monotonic() - started)

    def transcribe(self, data: bytes, segment_ord: int | None, cancelled: threading.Event) -> Outcome:
        engine = self._engine
        if engine is None:
            raise EngineUnavailable
        audio = decode(data)
        pieces: list[SpeechPiece] = []
        try:
            segments, _info = engine.transcribe(audio, **TRANSCRIBE_OPTIONS)
            for segment in segments:  # generatore: il lavoro avviene qui
                if cancelled.is_set():
                    raise EngineUnavailable
                pieces.extend(pieces_from_segment(segment))
        except EngineUnavailable:
            raise
        except Exception as exc:
            log.warning("trascrizione non riuscita (%s)", type(exc).__name__)
            raise EngineUnavailable from None
        return Outcome(pieces, len(audio) * 1000 // SAMPLE_RATE)


class ReplayTranscriber:
    """Testi scritti in un file di scenario, per i test. Non ascolta l'audio: sceglie per impronta dei byte,
    poi per numero del segmento, poi il predefinito. Se non trova una voce adatta risponde 503, non inventa.

    Scenario: {"segments": [voce, ...], "bySha": {sha256: voce}, "default": voce}
    voce: {"text": "...", "uncertain": ["parola"], "outcome": "OK|UNAVAILABLE|UNREADABLE", "delayMs": 0,
           "durationMs": facoltativo}
    """

    mode = SpeechMode.REPLAY
    model = "replay"

    def __init__(self, scenario: Path | None) -> None:
        self.scenario = scenario

    @property
    def ready(self) -> bool:
        return self.scenario is not None and self.scenario.is_file()

    def start(self) -> None:
        log.warning("passo-stt in REPLAY: testi registrati, nessun audio viene trascritto")

    def _entry(self, data: bytes, segment_ord: int | None) -> dict:
        if not self.ready:
            raise EngineUnavailable
        try:
            doc = json.loads(self.scenario.read_text(encoding="utf-8"))  # riletto a ogni chiamata
            entry = doc.get("bySha", {}).get(hashlib.sha256(data).hexdigest())
            segments = doc.get("segments", [])
            if entry is None and segment_ord is not None and 0 <= segment_ord < len(segments):
                entry = segments[segment_ord]
            if entry is None:
                entry = doc.get("default")
        except (OSError, ValueError, AttributeError, TypeError):
            log.warning("scenario di replay non leggibile")
            raise EngineUnavailable from None
        if not isinstance(entry, dict):
            raise EngineUnavailable
        return entry

    def transcribe(self, data: bytes, segment_ord: int | None, cancelled: threading.Event) -> Outcome:
        entry = self._entry(data, segment_ord)
        if cancelled.wait(max(0, entry.get("delayMs", 0)) / 1000):
            raise EngineUnavailable
        outcome = entry.get("outcome", "OK")
        if outcome == "UNREADABLE":
            raise AudioUnreadable
        text = entry.get("text")
        if outcome != "OK" or not isinstance(text, str):
            raise EngineUnavailable
        text = text.strip()
        # Senza l'audio decodificato la durata è quella indicata, oppure una stima di 400 ms a parola.
        duration = int(entry.get("durationMs", 400 * len(text.split())))
        if not text:
            return Outcome([], duration)
        ranges: list[tuple[int, int]] = []
        for word in entry.get("uncertain", []):
            at = text.find(word, max((b for a, b in ranges if text[a:b] == word), default=0))
            if word and at >= 0:
                ranges.append((at, at + len(word)))
        return Outcome([SpeechPiece(start_ms=0, end_ms=duration, text=text, uncertain=_merge(sorted(ranges)))],
                       duration)
