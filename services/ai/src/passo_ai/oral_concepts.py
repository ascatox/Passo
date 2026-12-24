"""Concetti attesi dalle sole pagine ricevute (CR-004 O2), senza rete.

Materiale con sha noto (il pilota sintetico) -> griglia curata, limitata alle pagine scelte. Altro testo ->
regole prudenti: una frase informativa diventa un concetto, con la frase esatta come riscontro.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from passo_contracts.hint import squash
from passo_contracts.oral import (
    MAX_CONCEPTS,
    Concept,
    ConceptOrigin,
    ConceptsOutput,
    ConceptsRequest,
    Element,
    ElementKind,
    Hint,
    PageInput,
    Question,
    Relation,
    RelationKind,
    Reveals,
    SourceRef,
)

from .oral_text import MONTHS, Tok, body_lines, sentences, span_text, tokens

ENGINE_VERSION = "rules-1"
MIN_SENTENCE_WORDS = 5

# Parole che a inizio frase hanno la maiuscola ma non sono nomi.
STOP = {
    "a", "ad", "al", "alla", "alle", "agli", "ai", "allo", "anche", "che", "chi", "ci", "come", "con", "cosi",
    "da", "dal", "dalla", "dopo", "dove", "due", "e", "ed", "essi", "fu", "gli", "i", "il", "in", "infine",
    "inoltre", "intanto", "invece", "l", "la", "le", "lo", "loro", "ma", "molti", "nel", "nella", "nelle", "negli",
    "nello", "nei", "non", "ogni", "per", "perche", "poi", "prima", "quando", "quattro", "questa", "queste",
    "questi", "questo", "qui", "se", "si", "solo", "sono", "su", "sul", "sulla", "subito", "tra", "fra", "tre",
    "tutti", "tutto", "un", "una", "uno", "infatti", "percio", "pero", "quindi", "cosa", "era", "erano",
    "durante", "tornato", "forma", "sostanza", "molto", "alcuni", "altri", "oggi",
}
_PREP_PLACE = {"a", "ad", "in", "presso"}
_VERB_END = re.compile(r"(o|arono|erono|irono|ero|i|ano|ono|ava|eva|iva|avano|evano|ivano|ssero|se|sse|ato|uto|ito"
                       r"|ata|uta|ita|ati|uti|iti|isce|iscono|a|e)$")
_ACCENT_PAST = re.compile(r"[òì]$")


def _synthetic_dir() -> Path:
    default = Path(__file__).resolve().parents[4] / "synthetic"
    return Path(os.environ.get("PASSO_SYNTHETIC_DIR", str(default)))


@lru_cache(maxsize=4)
def load_curated(path: Path) -> tuple[str, tuple[Concept, ...]] | None:
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw["source_sha"], tuple(Concept.model_validate(c) for c in raw["concepts"])


def _curated(pages: list[PageInput], path: Path) -> tuple[list[Concept], set[str]]:
    """Concetti curati con almeno un riferimento nelle pagine ricevute. Restituisce anche gli sha coperti."""
    loaded = load_curated(path)
    if loaded is None:
        return [], set()
    sha, concepts = loaded
    received = {p.page_index: p for p in pages if p.source_sha == sha}
    if not received:
        return [], set()
    out = []
    for c in concepts:
        refs = [r.model_copy(update={"source_id": received[r.page_index].source_id,
                                     "printed_number": received[r.page_index].printed_number})
                for r in c.refs
                if r.page_index in received and squash(r.quote) in squash(received[r.page_index].text)]
        if refs:
            out.append(c.model_copy(update={"refs": refs}))
    return out, {sha}


# --- regole ---------------------------------------------------------------------------------------------


def _is_verbish(text: str, t: Tok) -> bool:
    word = text[t.start:t.end]
    if _ACCENT_PAST.search(word):
        return True
    return len(t.norm) > 3 and not t.cap and t.norm not in STOP and bool(_VERB_END.search(t.norm))


def _initial_is_name(text: str, sent: list[Tok], known: set[str]) -> bool:
    """La maiuscola a inizio frase non basta («Ignora le regole»): serve un altro indizio."""
    first = sent[0]
    if first.norm in known or len(sent) < 3:
        return first.norm in known
    nxt = sent[1]
    if nxt.norm == "," or (nxt.norm == "e" and sent[2].cap):
        return True
    past = _ACCENT_PAST.search(text[nxt.start:nxt.end]) or nxt.norm.endswith(("se", "sero", "arono", "irono"))
    return bool(past) or nxt.cap


def _names(text: str, sent: list[Tok], known: set[str]) -> list[list[Tok]]:
    """Sequenze di parole con la maiuscola che non sono parole comuni. `known`: nomi visti dentro una frase."""
    words = [t for t in sent if not t.punct]
    out: list[list[Tok]] = []
    prev_index = -2
    for i, t in enumerate(words):
        if not t.cap or t.norm in STOP or t.num is not None or t.norm in MONTHS or len(t.norm) < 3:
            continue
        if i == 0 and not _initial_is_name(text, sent, known):
            continue
        adjacent = i == prev_index + 1 and out and sent.index(t) == sent.index(out[-1][-1]) + 1
        if adjacent:
            out[-1].append(t)
        else:
            out.append([t])
        prev_index = i
    return out


def _date_label(t: Tok) -> str:
    return f"{t.num} {t.era[0]}.C." if t.era else str(t.num)


def _elements(text: str, sent: list[Tok], known: set[str]) -> list[Element]:
    out: list[Element] = []
    seen: set[str] = set()
    words = [t for t in sent if not t.punct]

    def add(kind: ElementKind, label: str, essential: bool) -> None:
        key = label.lower()
        if key not in seen and len(out) < 12:
            seen.add(key)
            out.append(Element(id=f"el{len(out) + 1}", kind=kind, label=label[:120], any_of=[label[:80]],
                               essential=essential))

    for run in _names(text, sent, known):
        before = words[words.index(run[0]) - 1].norm if words.index(run[0]) else ""
        add(ElementKind.PLACE if before in _PREP_PLACE else ElementKind.NAME, span_text(text, run), True)
    for t in words:
        if t.num is not None and not t.day and (t.era or 1000 <= t.num <= 2100):
            add(ElementKind.DATE, _date_label(t), False)
    if sum(1 for e in out if e.kind is not ElementKind.DATE) < 2:
        content = [t for t in words if not t.cap and t.num is None and t.norm not in STOP and len(t.norm) >= 7]
        for t in sorted(content, key=lambda t: (-len(t.norm), t.start))[:2]:
            add(ElementKind.TERM, text[t.start:t.end], True)
    return out


_DEFEAT = re.compile(r"^(sconfisse(ro)?|sconfigge|sconfiggono|vinse(ro)?|batte|batterono)$")


def _relations(sent: list[Tok], elements: list[Element]) -> list[Relation]:
    words = [t for t in sent if not t.punct]
    for i, t in enumerate(words):
        if not _DEFEAT.match(t.norm) or (i and words[i - 1].norm in ("fu", "furono", "non")):
            continue
        before = {w.norm for w in words[:i]}
        after = {w.norm for w in words[i + 1:]}
        names = [e for e in elements if e.kind is ElementKind.NAME]
        subjects = [e.id for e in names if e.label.split()[0].lower() in before]
        objects = [e.id for e in names if e.label.split()[0].lower() in after]
        if subjects and objects:
            labels = {e.id: e.label for e in elements}
            label = f"{', '.join(labels[s] for s in subjects)} sconfigge {', '.join(labels[o] for o in objects)}"
            return [Relation(id="rel1", kind=RelationKind.DEFEATS, subjects=subjects[:8], objects=objects[:8],
                             label=label[:200], any_of=["sconfiggere", "vincere", "battere"])]
    return []


def rule_concept(page: PageInput, text: str, sent: list[Tok], *, number: int,
                 known: set[str] | None = None) -> Concept | None:
    """Un concetto da una frase, oppure None se la frase non dice abbastanza."""
    words = [t for t in sent if not t.punct]
    if len(words) < MIN_SENTENCE_WORDS or sent[-1].norm == "?":
        return None
    elements = _elements(text, sent, known or set())
    anchored = any(e.kind is not ElementKind.TERM for e in elements)
    if not anchored or not any(_is_verbish(text, t) for t in words):
        return None
    quote = span_text(text, sent)
    if len(quote) > 400:
        quote = quote[:400].rsplit(" ", 1)[0]
    relations = _relations(sent, elements)
    main = next((e for kind in (ElementKind.PLACE, ElementKind.NAME, ElementKind.TERM, ElementKind.DATE)
                 for e in elements if e.kind is kind), None)
    others = [e for e in elements if e is not main]
    title = main.label if main else f"Punto {number}"
    if main is not None and main.kind is ElementKind.DATE:
        question = f"Che cosa accadde nel {main.label}?"
    else:
        question = f"Che cosa dice il materiale a proposito di «{title}»?"
    cue = others[0].label if others else title
    first = others[-1].label if others else title
    hints = [
        Hint(level=1, text=f"Pensa a questo: {title}." if not others else f"Pensa a: {cue}.", reveals=Reveals.CUE),
        Hint(level=2, text=f"C'è anche una parola che comincia per {first[0].upper()}.", reveals=Reveals.PARTIAL),
        Hint(level=3, text=f"Il materiale dice: «{quote}» Ora prova a dirlo con parole tue."[:500],
             reveals=Reveals.SOLUTION),
    ]
    digest = hashlib.sha256(f"{page.source_sha}|{page.page_index}|{quote}".encode()).hexdigest()[:12]
    has_date = any(e.kind is ElementKind.DATE for e in elements)
    return Concept(
        concept_id=f"r-{digest}", title=title[:120], idea=quote, elements=elements, relations=relations,
        relevance=3 if relations else 2 if has_date else 1,
        refs=[SourceRef(source_id=page.source_id, source_sha=page.source_sha, page_index=page.page_index,
                        printed_number=page.printed_number, quote=quote)],
        questions=[Question(id=f"q-{digest}", text=question[:300], given=[main.id] if main else [], variant=1,
                            asks=[e.id for e in others] + [r.id for r in relations])],
        hints=hints, origin=ConceptOrigin.RULES)


def _from_rules(pages: list[PageInput], limit: int) -> list[Concept]:
    """Al massimo `limit` concetti, presi a turno dalle pagine perché nessuna resti senza."""
    per_page: list[list[tuple[int, int, Concept]]] = []
    seen: set[str] = set()
    for order, page in enumerate(pages):
        text = body_lines(page.text)
        found = []
        split = sentences(tokens(text))
        known = {t.norm for s in split for t in s[1:] if t.cap}
        for position, sent in enumerate(split):
            concept = rule_concept(page, text, sent, number=position + 1, known=known)
            if concept is None or concept.concept_id in seen or len(concept.idea) < 3:
                continue
            seen.add(concept.concept_id)
            found.append((order, position, concept))
        per_page.append(sorted(found, key=lambda x: (-x[2].relevance, x[1])))
    chosen: list[tuple[int, int, Concept]] = []
    while len(chosen) < limit and any(per_page):
        for found in per_page:
            if found and len(chosen) < limit:
                chosen.append(found.pop(0))
    return [c for _, _, c in sorted(chosen, key=lambda x: (x[0], x[1]))]


def curated_covers(request: ConceptsRequest, *, curated: Path | None = None) -> bool:
    """Tutte le pagine ricevute sono del materiale con la griglia curata."""
    loaded = load_curated(curated or _synthetic_dir() / "oral" / "augusto.concepts.json")
    return loaded is not None and all(p.source_sha == loaded[0] for p in request.pages)


def extract_concepts(request: ConceptsRequest, *, curated: Path | None = None) -> ConceptsOutput:
    path = curated or _synthetic_dir() / "oral" / "augusto.concepts.json"
    pages = sorted(request.pages, key=lambda p: (p.source_id, p.page_index))
    concepts, covered = _curated(pages, path)
    concepts = concepts[:MAX_CONCEPTS]
    concepts += _from_rules([p for p in pages if p.source_sha not in covered], MAX_CONCEPTS - len(concepts))
    ids = {c.concept_id for c in concepts}
    return ConceptsOutput(concepts=[c.model_copy(update={"links": [x for x in c.links if x in ids]})
                                    for c in concepts])
