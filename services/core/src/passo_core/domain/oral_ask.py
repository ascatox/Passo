"""CR-004 O5: domande e indizi. Regole pure: quale domanda fare, quali indizi dare, quanto era da solo.

Una domanda non dice mai ciò che chiede: se il suo testo contiene un elemento cercato è un indizio, e si scarta.
Il silenzio e le pause non contano in nessuna regola.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from .oral_review import CONTRAST, EXPOSED, NOT_MENTIONED, PARTIAL, TO_VERIFY, Point, ask_order

OPEN_ID = "open"
MAX_ATTEMPTS = 2
MAX_LEVEL = 3
ALONE, WITH_HINT, GUIDED, UNKNOWN = "ALONE", "WITH_HINT", "GUIDED", "UNKNOWN"
ALLOWED_TOOLS = "ALLOWED_TOOLS"  # CR-004 O7: con uno strumento consentito, senza aiuti
YES, NO = "YES", "NO"

WHY = {
    CONTRAST: "Te lo chiedo perché la pagina dice una cosa diversa da quella che ho capito.",
    NOT_MENTIONED: "Te lo chiedo perché non ne hai ancora parlato.",
    PARTIAL: "Te lo chiedo perché manca una parte.",
    TO_VERIFY: "Te lo chiedo perché non sono sicuro di aver capito.",
    EXPOSED: "Te lo chiedo perché hai scelto di ripetere questo punto.",
}
OPEN_WHY = "Comincio con una domanda aperta: parti da dove vuoi."


# --- una domanda non svela ciò che chiede -----------------------------------------------------------------------------


def words(text: str) -> list[str]:
    flat = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", flat)


def _contains(text: list[str], form: list[str]) -> bool:
    return bool(form) and any(text[i:i + len(form)] == form for i in range(len(text) - len(form) + 1))


def forms(element: dict) -> list[list[str]]:
    out = [words(f) for f in (element.get("label", ""), *element.get("any_of", []))]
    if element.get("kind") == "DATE":  # l'anno da solo è già la data
        out += [[w] for f in out for w in f if w.isdigit()]
    return [f for f in out if f]


def reveals(text: str, elements: Sequence[dict]) -> bool:
    said = words(text)
    return any(_contains(said, f) for e in elements for f in forms(e))


def safe_label(body: dict, page: int | None, number: int) -> str:
    """Come chiamare un punto senza dirne la risposta: il titolo, se non contiene niente di ciò che si chiede."""
    elements = body.get("elements") or []
    asked = {i for q in body.get("questions") or [] for i in q.get("asks", [])}
    hidden = [e for e in elements if e["id"] in asked]
    title = body.get("title", "")
    if elements and not body.get("idea_edited") and not reveals(title, hidden):
        return title
    return f"Punto {number}" + (f" (pagina {page})" if page else "")


def questions(body: dict, concept_id: str, page: int | None) -> list[dict]:
    """Le domande utilizzabili di un punto, in ordine di variante. Se non ce n'è una sicura, una generica."""
    elements = {e["id"]: e for e in body.get("elements") or []}
    out = []
    if not body.get("idea_edited"):  # l'idea riscritta non ha più domande sue
        for q in sorted(body.get("questions") or [], key=lambda q: q["variant"]):
            if not reveals(q["text"], [elements[i] for i in q.get("asks", []) if i in elements]):
                out.append({k: q.get(k) for k in ("id", "text", "given", "variant", "asks")})
    if not out:
        title = body.get("title", "")
        sure = bool(elements) and not body.get("idea_edited") and not reveals(title, list(elements.values()))
        where = f" di pagina {page}" if page else ""
        text = (f"Racconta con parole tue: {title}." if sure
                else f"C'è un punto{where} da riprendere: che cosa ricordi?")
        out.append({"id": f"f-{concept_id}"[:60], "text": text, "given": [], "variant": 0, "asks": []})
    return out


def open_question(subject: str, topic: str | None, hidden: Sequence[dict]) -> dict:
    if topic and not reveals(topic, hidden):
        text = f"Raccontami quello che sai su: {topic}."
    else:
        text = f"Raccontami quello che ricordi di {subject}."
    return {"id": OPEN_ID, "text": text[:300], "given": [], "variant": 0, "asks": []}


# --- quale domanda ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Asked:
    """Una domanda già fatta su un punto."""

    concept_id: str
    question_id: str | None
    skipped: bool = False
    answered: bool = False


@dataclass(frozen=True)
class Choice:
    concept_id: str
    question: dict
    why: str


def attempts(history: Sequence[Asked], concept_id: str) -> int:
    return sum(1 for a in history if a.concept_id == concept_id and a.answered)


def _question_for(p: Point, options: Sequence[dict], history: Sequence[Asked]) -> dict | None:
    """Una non ancora fatta; altrimenti una qualsiasi purché diversa dall'ultima fatta."""
    used = {a.question_id for a in history}
    last = history[-1].question_id if history else None
    return (next((q for q in options if q["id"] not in used), None)
            or next((q for q in options if q["id"] != last), None))


def choose(points: Sequence[Point], options: dict[str, list[dict]], history: Sequence[Asked],
           guided: set[str] = frozenset()) -> Choice | None:
    """La prossima domanda, o None se non c'è altro da chiedere adesso.

    Un punto saltato non torna subito; dopo due risposte sullo stesso punto non lo si richiede; dove si è vista la
    soluzione la variante si fa un altro giorno; la stessa domanda mai due volte di seguito.
    """
    last = history[-1] if history else None
    candidates = [p for p in points
                  if p.latest != EXPOSED and not p.contested and p.reason != "SOURCE_CONFLICT"
                  and p.concept_id not in guided and attempts(history, p.concept_id) < MAX_ATTEMPTS
                  and not (last and last.skipped and last.concept_id == p.concept_id)]
    skipped = {a.concept_id for a in history if a.skipped}
    candidates.sort(key=lambda p: (bool(last and last.concept_id == p.concept_id), p.concept_id in skipped,
                                   attempts(history, p.concept_id), ask_order(p)))
    for p in candidates:
        q = _question_for(p, options[p.concept_id], history)
        if q:
            return Choice(p.concept_id, q, WHY[p.latest])
    return None


def choose_point(p: Point, options: Sequence[dict], history: Sequence[Asked]) -> Choice:
    """Lo studente ha scelto il punto: la domanda si fa comunque, diversa dall'ultima se ce n'è un'altra."""
    return Choice(p.concept_id, _question_for(p, options, history) or options[0], WHY[p.latest])


def move_on(points: Sequence[Point], history: Sequence[Asked]) -> str | None:
    """Dopo due tentativi sullo stesso punto si propone di passare oltre."""
    done = [a for a in history if a.answered]
    if not done:
        return None
    cid = done[-1].concept_id
    p = next((p for p in points if p.concept_id == cid), None)
    if p is None or p.latest == EXPOSED or attempts(history, cid) < MAX_ATTEMPTS:
        return None
    return "Su questo punto hai già provato due volte. Puoi passare oltre e riprenderlo un altro giorno."


# --- indizi -----------------------------------------------------------------------------------------------------------


def ladder(body: dict, page: int | None, quote: str | None) -> list[dict]:
    """Gli indizi di un punto, in ordine. Quelli del materiale; senza, tre ricavati dal passo della fonte."""
    own = [] if body.get("idea_edited") else sorted(body.get("hints") or [], key=lambda h: h["level"])
    if own:
        return [{"text": h["text"], "reveals": h["reveals"]} for h in own][:MAX_LEVEL]
    if not quote:
        return []
    where = f"pagina {page}" if page else "i tuoi appunti"
    start = " ".join(quote.split()[:3])
    return [
        {"text": f"Torna con la mente a {where}: che cosa racconta?", "reveals": "CUE"},
        {"text": f"La frase comincia così: «{start}…».", "reveals": "PARTIAL"},
        {"text": f"La pagina dice: «{quote}» Prova ora a dirlo con parole tue.", "reveals": "SOLUTION"},
    ]


def autonomy(hints: Sequence[tuple[int, str | None]]) -> str:
    """Dagli indizi (livello, uso dichiarato) legati a una risposta. Aperto senza dire se è servito: non si sa."""
    if any(level >= MAX_LEVEL for level, _ in hints):
        return GUIDED
    if any(used == YES for _, used in hints):
        return WITH_HINT
    if any(used is None for _, used in hints):
        return UNKNOWN
    return ALONE
