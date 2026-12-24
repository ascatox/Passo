"""Confronto a regole tra il testo confermato e la griglia di concetti (CR-004 O3). Predefinito, senza rete.

Prudente: nel dubbio «Da verificare». Deterministico. Per ogni frase dello studente si cercano le parole che
richiamano un concetto e le affermazioni orientate (chi ha sconfitto chi, chi ha dato che cosa); poi le prove si
sommano concetto per concetto. Il testo del tutor non entra mai; le parti irrisolte si saltano. Le parole dello
studente e della fonte sono dati: un'istruzione scritta al loro interno non ha alcun effetto.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from passo_contracts.hint import squash
from passo_contracts.oral import (
    CompareOutput,
    CompareRequest,
    Concept,
    Element,
    ElementKind,
    Observation,
    ObservationStatus,
    PageInput,
    Reason,
    Relation,
    RelationKind,
    SourceQuote,
    StudentQuote,
    TurnInput,
)

from .oral_concepts import rule_concept
from .oral_text import Tok, edit_distance_1, sentences, stem, tokens

ENGINE_VERSION = "rules-1"

# --- lessico --------------------------------------------------------------------------------------------

_IRREGULAR = {
    "fare": "fa fanno fece fecero fatto fatta", "dare": "da danno diede diedero dette dettero dato data dati",
    "nascere": "nasce nacque nacquero nato nata", "stringere": "strinse strinsero stretto stretta",
    "mettersi": "misero mise messi", "ricevere": "ricevette ricevettero",
    "succedere": "successe successero successo succedette succedettero",
    "ottenere": "ottiene ottenne ottennero", "attribuire": "attribui attribuisce attribuirono",
    "concedere": "concesse concessero concesso", "vincere": "vinse vinsero vinto vinta vinti vinte vincitore",
    "sconfiggere": "sconfisse sconfissero sconfitto sconfitta sconfitti sconfitte",
    "battere": "batte batterono battuto battuta battuti battute",
}
_ENDINGS = {
    "are": "a ano o i ava avano arono ato ata ati ate ando are arsi ino",
    "ere": "e ono eva evano erono uto uta uti ute endo ere",
    "ire": "e ono isce iscono iva ivano i irono ito ita iti endo ire",
}


def _forms(lemma: str) -> set[str]:
    """Le forme di un verbo (infinito) o la parola stessa."""
    out = {lemma} | set(_IRREGULAR.get(lemma, "").split())
    base = lemma[:-2] if lemma.endswith("si") else lemma
    ending = base[-3:]
    if ending in _ENDINGS and len(base) >= 5:
        out |= {base[:-3] + e for e in _ENDINGS[ending].split()}
    elif base == "unire":
        out |= {"uni", "unirono", "unito", "uniti", "unita", "uniscono", "univano"}
    return out


_COMMON_VERBS = set().union(*(_forms(v) for v in (
    "essere", "avere", "formare", "unire", "allearsi", "accordarsi", "fare", "dare", "creare", "stringere",
    "nascere", "costituire", "vincere", "sconfiggere", "battere", "conferire", "assegnare", "attribuire",
    "concedere", "nominare", "proclamare", "chiamare", "ricevere", "ottenere", "diventare", "succedere",
    "morire", "istituire", "riformare", "dedicare", "costruire", "celebrare", "aprire", "cambiare", "governare",
    "comandare", "combattere", "scontrare", "affrontare", "perdere", "proteggere", "vivere", "organizzare",
    "trasformare", "salire", "prendere", "iniziare", "finire", "portare", "fondare", "lasciare", "diventare",
))) | {"e", "era", "erano", "fu", "furono", "sono", "ha", "hanno", "aveva", "avevano", "ebbe", "ebbero", "ci",
       "venne", "vennero", "stato", "stata", "morto", "mori", "divenne", "scomparve", "perse", "persero"} - {"ci"}
_VERB_SHAPE = re.compile(r"(arono|irono|erono|ssero|avano|evano|ivano|isce|iscono)$")

_HEDGE = re.compile(
    r"\b(forse|magari|boh|chissa|non so|non sono (?:sicur[oa]|cert[oa])|non mi ricordo|non ricordo|mi (?:sembra|pare)"
    r"|credo|penso|puo darsi|potrebbe|se non sbaglio|o il contrario|o viceversa|oppure il contrario)\b")
_DATE_DOUBT = re.compile(r"\bnon (?:mi )?(?:ricordo|so) (?:la data|l anno|quando)\b|\b(?:la data|l anno) non "
                         r"(?:la |lo |me lo |me la )?(?:ricordo|so)\b")
_MARKERS = (("anzi",), ("mi", "correggo"), ("volevo", "dire"), ("volevo", "intendere"), ("il", "contrario"),
            ("al", "contrario"), ("scusa",), ("scusate",), ("scusi",), ("mi", "sono", "sbagliato"),
            ("mi", "sono", "sbagliata"), ("ho", "sbagliato"), ("correzione",))
_INVERT = (("il", "contrario"), ("al", "contrario"), ("contrario",), ("viceversa",))

_DEFEAT_VERBS = {"vinse", "vinsero", "vince", "vincono", "vinto", "vinta", "vinti", "vinte", "vinceva", "vincevano",
                 "vincere"}
_BEAT_VERBS = (_forms("sconfiggere") | _forms("battere") | {
    "sconfisse", "sconfiggono", "sbaraglio", "sbaragliarono", "annientarono", "annientato", "annientati",
    "travolse", "travolsero", "supero", "superarono"}) - {"sconfitta"}
_INFINITIVES = {"vincere", "sconfiggere", "battere"}
_MANAGE = {"a", "riusci", "riuscirono", "riuscito", "riuscita", "riuscivano", "riusciva"}
_PARTICIPLES = {"sconfitto", "sconfitta", "sconfitti", "sconfitte", "battuto", "battuta", "battuti", "battute",
                "vinto", "vinta", "vinti", "vinte", "sbaragliato", "sbaragliati", "annientato", "annientati"}
_AUX_PASSIVE = {"fu", "furono", "venne", "vennero", "e", "sono", "stato", "stata", "stati", "state", "viene",
                "vengono", "era", "erano", "esce", "usci", "uscirono"}
_AUX_ACTIVE = {"ha", "hanno", "aveva", "avevano", "avra"}
_LOSE_VERBS = {"perse", "persero", "perde", "perdono", "perso", "persi", "perdette", "perdettero"}
_FACE_VERBS = _forms("combattere") | _forms("affrontare") | {"affronto", "affrontarono", "combatterono", "combatte",
                                                           "scontrarono", "sfidarono"}
_HAD = {"ebbe", "ebbero", "ha", "hanno"}
_WIN_NOUNS = {"vittoria", "trionfo"}
_LOSS_NOUNS = {"sconfitta", "disfatta"}

# Parole che si saltano cercando chi sta prima o dopo il verbo.
_FILLER = {"il", "lo", "la", "i", "gli", "le", "l", "un", "una", "uno", "quelle", "quello", "quella", "quelli",
           "forze", "truppe", "flotta", "esercito", "eserciti", "soldati", "uomini", "navi", "di", "del", "dei",
           "della", "delle", "degli", "e", "ed", "anche", "pure", "poi", "battaglia", "scontro", "guerra", "nella",
           "nel", "alla", "al", "si", "ci", "che", "invece", "infine", "cosi", "proprio", "non", "ha", "hanno",
           "aveva", "avevano", "fu", "furono", "venne", "vennero", "sono", "stato", "stati", "stata",
           "triumviri", "regina", "egitto", "marco", "navale", "definitivamente", "facilmente"}
_PLACE_PREP = {"a", "ad", "in", "presso"}
_AGAINST = {"contro", "su", "sul", "sulla", "sui", "sulle"}
_BY = {"da", "dal", "dalla", "dai", "dagli", "dalle"}
_WITH = {"con", "insieme"}


# --- griglia preparata ----------------------------------------------------------------------------------


@dataclass
class Item:
    element: Element
    forms: list[tuple[str, ...]]
    values: list[tuple[int, str | None]] = field(default_factory=list)  # date
    distinctive: bool = False


@dataclass
class Grid:
    concept: Concept
    items: dict[str, Item]


def _norm_form(text: str) -> tuple[str, ...]:
    return tuple(t.norm for t in tokens(text) if not t.punct)


def _dates(text: str) -> list[tuple[int, str | None]]:
    return [(t.num, t.era) for t in tokens(text) if t.num is not None and not t.day]


def build_grid(concepts: list[Concept]) -> list[Grid]:
    grids = []
    for c in concepts:
        items = {}
        for e in c.elements:
            texts = [e.label, *e.any_of] if not e.any_of else list(e.any_of)
            item = Item(e, [f for f in dict.fromkeys(_norm_form(t) for t in texts) if f])
            if e.kind is ElementKind.DATE:
                item.values = list(dict.fromkeys(v for t in [e.label, *e.any_of] for v in _dates(t)))
            items[e.id] = item
        grids.append(Grid(c, items))
    owners: dict[tuple, set[str]] = {}
    for g in grids:
        for item in g.items.values():
            if item.element.kind is ElementKind.PLACE and not item.element.essential:
                continue  # un luogo di contorno non toglie il carattere distintivo a chi lo ha per tema
            for key in [*item.forms, *item.values]:
                owners.setdefault(key, set()).add(g.concept.concept_id)
    for g in grids:
        for item in g.items.values():
            keys = item.values or item.forms
            shared = any(len(owners.get(k, ())) > 1 for k in keys)
            solid = item.element.essential or item.element.kind is ElementKind.DATE
            item.distinctive = solid and not shared
    return grids


# --- testo dello studente -------------------------------------------------------------------------------


@dataclass
class Match:
    start: int  # indice della prima parola nella frase
    end: int  # indice dopo l'ultima
    concept: str
    element: str


@dataclass
class Sentence:
    turn: int
    order: int
    words: list[Tok]
    commas: set[int]  # indici di parola preceduti da una virgola
    quotes: list[StudentQuote]
    matches: list[Match] = field(default_factory=list)
    corrected: bool = False  # viene dopo «anzi», «mi correggo»…
    inverts: bool = False  # «è il contrario»
    hedged: bool = False
    date_doubt: bool = False
    question: bool = False

    @property
    def norms(self) -> list[str]:
        return [w.norm for w in self.words]


def _marker_at(norms: list[str], i: int, commas: set[int]) -> int:
    """Lunghezza del segnale di autocorrezione che comincia alla parola i (0 = nessuno)."""
    for marker in _MARKERS:
        if tuple(norms[i:i + len(marker)]) == marker:
            return len(marker)
    if norms[i] == "no" and (i + 1 in commas or i == 0 or norms[i + 1:i + 2] == ["no"]):
        return 1
    return 0


def _split(sent: list[Tok]) -> list[tuple[list[Tok], set[int], bool, bool, bool]]:
    """Una frase (o un dettato senza punteggiatura) in proposizioni: (parole, virgole, corretta, inverte,
    domanda)."""
    words: list[Tok] = []
    commas: set[int] = set()
    breaks: set[int] = set()
    for t in sent:
        if not t.punct:
            words.append(t)
        elif t.norm == ",":
            commas.add(len(words))
        elif t.norm in (";", ":"):
            breaks.add(len(words))
    question = sent[-1].norm == "?"
    norms = [w.norm for w in words]
    marks: dict[int, bool] = {}  # indice del taglio -> il pezzo che comincia lì inverte
    has_date = False
    for i, w in enumerate(words):
        length = _marker_at(norms, i, commas)
        if length and (i == 0 or not (norms[i - 1] in ("e", "il", "al") and norms[i] == "contrario")):
            cut = i - 1 if i and norms[i - 1] == "e" else i
            if cut - 1 >= 0 and norms[cut - 1] in ("no", "anzi"):
                cut -= 1
            marks.setdefault(cut, False)
            marks[cut] = marks[cut] or any(tuple(norms[i:i + len(m)]) == m for m in _INVERT)
        if tuple(norms[i:i + 1]) == ("contrario",) and marks:
            marks[max(marks)] = True
        # dettato senza punteggiatura: un secondo «nel <anno>» o «poi» apre un'altra proposizione
        if norms[i] == "nel" and i + 1 < len(words) and words[i + 1].num is not None:
            if has_date and not any(c in range(i - 2, i + 1) for c in marks):
                breaks.add(i)
                has_date = False
        if w.num is not None and not w.day:
            has_date = True
        if i and norms[i] in ("poi", "mentre", "quindi", "dopodiche"):
            breaks.add(i)
    cuts = sorted({0, len(words)} | breaks | set(marks))
    out = []
    corrected = inverts = False
    for a, b in zip(cuts, cuts[1:], strict=False):
        if a in marks:
            corrected, inverts = True, marks[a]
        if a == b:
            continue
        out.append((words[a:b], {c - a for c in commas if a < c < b}, corrected, inverts, question))
        inverts = False
    return out


def read_turn(turn: TurnInput, index: int) -> tuple[list[Sentence], int, int]:
    """Le proposizioni di un turno, con le citazioni per segmento. Restituisce anche caratteri letti e irrisolti."""
    text, spans, unresolved = "", [], 0
    for seg in turn.segments:
        if seg.unresolved:
            unresolved += len(seg.text.strip()) or 1
            if text and not text.rstrip().endswith((".", "!", "?")):
                text = text.rstrip() + ". "
            continue
        spans.append((len(text), len(text) + len(seg.text), seg))
        text += seg.text + "\n"
    out: list[Sentence] = []
    for sent in sentences(tokens(text)):
        for words, commas, corrected, inverts, question in _split(sent):
            a, b = words[0].start, words[-1].end
            end = sent[-1].end if sent[-1].punct and words[-1] is [t for t in sent if not t.punct][-1] else b
            quotes = []
            for s, e, seg in spans:
                piece = text[max(a, s):min(end, e)].strip()
                if piece and max(a, s) < min(b, e):
                    quotes.append(StudentQuote(segment_id=seg.segment_id, quote=piece[:600]))
            flat = " ".join(w.norm for w in words)
            date_doubt = bool(_DATE_DOUBT.search(flat))
            hedged = bool(_HEDGE.search(_DATE_DOUBT.sub(" ", flat))) or question
            out.append(Sentence(turn=index, order=len(out), words=words, commas=commas, quotes=quotes,
                                corrected=corrected, inverts=inverts, hedged=hedged, date_doubt=date_doubt,
                                question=question))
    return out, len(text.strip()), unresolved


def _find(words: list[Tok], item: Item) -> list[tuple[int, int]]:
    """Dove la frase nomina l'elemento."""
    out = []
    if item.element.kind is ElementKind.DATE:
        for i, w in enumerate(words):
            if w.num is not None and not w.day and any(w.num == n and (w.era is None or era is None or w.era == era)
                                                       for n, era in item.values):
                out.append((i, i + 1))
        return out
    loose = item.element.kind is ElementKind.TERM
    norms = [stem(w.norm) if loose else w.norm for w in words]
    for form in item.forms:
        target = [stem(f) if loose else f for f in form]
        out += [(i, i + len(target)) for i in range(len(norms) - len(target) + 1) if norms[i:i + len(target)] == target]
    return out


_NEAR_EXCLUDED = {"brutto", "brutta", "brutti", "brutte", "cassa", "antonia", "lepida"}


class NearNames:
    """I nomi per cui una parola simile va segnalata. Ogni parola si controlla una volta sola."""

    def __init__(self, grids: list[Grid]) -> None:
        self.known = {w for g in grids for item in g.items.values() for f in item.forms for w in f}
        self.forms = [(f, stem(f), g.concept.concept_id, item.element.id)
                      for g in grids for item in g.items.values()
                      if item.element.kind is not ElementKind.DATE and (item.element.essential or item.distinctive)
                      for form in item.forms for f in form
                      if len(f) >= 4 and f not in _COMMON_VERBS
                      and (item.element.kind is not ElementKind.TERM or len(f) >= 8)]
        self._memo: dict[str, frozenset[tuple[str, str]]] = {}

    def _near(self, word: str) -> frozenset[tuple[str, str]]:
        if word not in self._memo:
            root = stem(word)
            self._memo[word] = frozenset((cid, eid) for f, s, cid, eid in self.forms
                                         if abs(len(f) - len(word)) <= 1 and s != root and edit_distance_1(word, f))
        return self._memo[word]

    def unclear(self, sentence: Sentence) -> set[tuple[str, str]]:
        """Parole che somigliano a un nome atteso senza esserlo («Asio»). Non si correggono in silenzio."""
        taken = {i for m in sentence.matches for i in range(m.start, m.end)}
        out: set[tuple[str, str]] = set()
        for i, w in enumerate(sentence.words):
            if i not in taken and w.num is None and len(w.norm) >= 3 and w.norm not in self.known \
                    and w.norm not in _NEAR_EXCLUDED:
                out |= self._near(w.norm)
        return out


# --- affermazioni orientate -----------------------------------------------------------------------------


@dataclass
class Claim:
    """Chi ha vinto e chi ha perso, con gli indici delle parole. `unknown`: nomi fuori dalla griglia."""

    winners: set[tuple[int, int]] = field(default_factory=set)
    losers: set[tuple[int, int]] = field(default_factory=set)
    negated: bool = False
    unknown_winner: bool = False
    unknown_loser: bool = False
    unclear: bool = False  # «li sconfisse»: chi sia il soggetto non è sicuro


def _person_spans(sentence: Sentence, grids: list[Grid]) -> dict[int, tuple[int, int]]:
    """Parole che nominano un protagonista (un elemento NAME di una relazione orientata): indice -> intervallo."""
    ids = set()
    for g in grids:
        for r in g.concept.relations:
            if r.kind is RelationKind.DEFEATS:
                ids |= {(g.concept.concept_id, x) for x in (*r.subjects, *r.objects)}
    out: dict[int, tuple[int, int]] = {}
    for m in sorted(sentence.matches, key=lambda m: m.start - m.end):
        if (m.concept, m.element) in ids and m.start not in out:
            for i in range(m.start, m.end):
                out[i] = (m.start, m.end)
    return out


def _walk(s: Sentence, persons: dict[int, tuple[int, int]], places: set[int], start: int,
          step: int) -> tuple[dict[str, set[tuple[int, int]]], dict[str, bool]]:
    """Raccoglie i protagonisti vicino al verbo, andando indietro (step -1) o avanti. «same» è chi non ha
    preposizione; «contro», «su» e «da» assegnano il lato ai nomi che seguono."""
    found: dict[str, set] = {"same": set(), "against": set(), "by": set()}
    unknown = {"same": False, "against": False, "by": False}
    norms = s.norms
    i = start
    group: list[tuple[int, int]] = []
    stranger = False

    def flush(key: str) -> None:
        nonlocal group, stranger
        found[key].update(group)
        unknown[key] = unknown[key] or stranger
        group, stranger = [], False

    current = "same"
    while 0 <= i < len(norms):
        word = norms[i]
        if i in persons:
            a, b = persons[i]
            if step > 0:
                (found[current]).add((a, b))
                i = b
            else:
                group.append((a, b))
                i = a - 1
            continue
        if word in _AGAINST or word in _BY:
            key = "against" if word in _AGAINST else "by"
            if step > 0:
                current = key
            else:
                flush(key)
            i += step
            continue
        if step < 0 and s.words[i].num is not None:
            i -= 1
            continue
        if i in places or word in _FILLER or word in _WITH or word in _PLACE_PREP or s.words[i].num is not None \
                or word in ("parte", "contro"):
            i += step
            continue
        if step < 0 and (i + 1) in s.commas:
            # inciso tra virgole: «Ottaviano, l'erede di Cesare, sconfisse»
            back = max((c for c in s.commas if c <= i), default=None)
            if back and not any(k in persons for k in range(back, i + 1)):
                i = back - 1
                continue
        if s.words[i].cap and i and word not in _COMMON_VERBS:
            if step > 0:
                unknown[current] = True
            else:
                stranger = True
            i += step
            continue
        break
    if step < 0:
        flush("same")
    return found, unknown


def find_claims(s: Sentence, grids: list[Grid]) -> list[Claim]:
    persons = _person_spans(s, grids)
    places = set()
    place_ids = {(g.concept.concept_id, e.id) for g in grids for e in g.concept.elements
                 if e.kind is ElementKind.PLACE}
    for m in s.matches:
        if (m.concept, m.element) in place_ids:
            places.update(range(m.start, m.end))
    norms = s.norms
    out: list[Claim] = []
    for i, word in enumerate(norms):
        meglio = word == "meglio" and i >= 2 and norms[i - 1] == "la" and norms[i - 2] in _HAD
        peggio = word == "peggio" and i >= 2 and norms[i - 1] == "la"
        arrese = word in ("arrese", "arresero")
        noun = word in _WIN_NOUNS or (word in _LOSS_NOUNS and i and norms[i - 1] in ("la", "una", "della", "nella"))
        passive = word in _PARTICIPLES and not (i and norms[i - 1] in _AUX_ACTIVE)
        verb = word in _DEFEAT_VERBS or word in _BEAT_VERBS or word in _LOSE_VERBS
        if not (meglio or peggio or arrese or noun or passive or verb):
            continue
        first = i - 2 if (meglio or peggio) else i
        head = first
        lead = _AUX_ACTIVE | _AUX_PASSIVE | {"si", "non", "li", "lo", "la", "le", "gli"}
        if word in _INFINITIVES:
            lead |= _MANAGE  # «non riuscì a sconfiggere»: la negazione sta prima
        while head and norms[head - 1] in lead and head - 1 not in persons:
            head -= 1
        claim = Claim(negated="non" in norms[head:first] or (head and norms[head - 1] == "non"))
        clitic = any(norms[k] in ("li", "lo") for k in range(head, first))
        faced = next((k for k in range(head) if norms[k] in _FACE_VERBS), None) if verb else None

        if noun:
            after, unk = _noun_sides(s, persons, places, i + 1)
            if word in _LOSS_NOUNS:
                claim.losers, claim.winners = after["of"], after["against"] | after["by"]
                claim.unknown_loser, claim.unknown_winner = unk["of"], unk["against"] or unk["by"]
            else:
                claim.winners, claim.losers = after["of"], after["against"]
                claim.unknown_winner, claim.unknown_loser = unk["of"], unk["against"]
        else:
            before, ub = _walk(s, persons, places, head - 1, -1)
            after, ua = _walk(s, persons, places, i + 1, 1)
            if passive:
                claim.losers = before["same"] | (after["same"] if not before["same"] else set())
                claim.winners = after["by"] | before["by"]
                claim.unknown_loser, claim.unknown_winner = ub["same"], ua["by"]
            elif word in _LOSE_VERBS or peggio or arrese:
                claim.losers = before["same"] or after["same"]
                claim.winners = after["against"] | before["against"]
                if arrese:
                    claim.winners |= {p for k, p in persons.items() if k > i}
                    claim.winners -= claim.losers
                claim.unknown_loser, claim.unknown_winner = ub["same"], ua["against"]
            else:
                against = after["against"] | before["against"]
                adjacent = head - 1 in persons
                if against:
                    claim.losers = against
                    claim.winners = before["same"] or after["same"]
                elif word in _DEFEAT_VERBS and after["same"] and not adjacent:
                    claim.winners = after["same"]  # «vinse Ottaviano»
                    if before["same"]:
                        claim.unclear = True
                else:
                    claim.winners, claim.losers = before["same"], after["same"]
                    if not before["same"] and after["same"] and word in _DEFEAT_VERBS:
                        claim.winners, claim.losers = after["same"], set()
                claim.unknown_winner = ub["same"]
                claim.unknown_loser = ua["against"] or ua["same"]
                if clitic:
                    claim.unclear = True
        if faced is not None and not (after["same"] or after["against"]):
            claim = _after_facing(s, persons, places, faced, head, clitic, word in _LOSE_VERBS, claim.negated)
        if claim.winners or claim.losers:
            out.append(claim)
    return out


def _after_facing(s: Sentence, persons: dict, places: set[int], faced: int, head: int, clitic: bool, lose: bool,
                  negated: bool) -> Claim:
    """«X affrontarono Y e persero», «X combatterono contro Y e li sconfissero», «…Y che li sconfissero»: il
    soggetto del secondo verbo è chi ha affrontato, oppure Y se lo introduce «che». Se non si capisce, è dubbio."""
    front, _ = _walk(s, persons, places, faced - 1, -1)
    back, _ = _walk(s, persons, places, faced + 1, 1)
    first, other = front["same"], back["against"] or back["same"]
    subject, object_ = (other, first) if "che" in s.norms[faced:head] else (first, other)
    claim = Claim(winners=object_ if lose else subject, losers=subject if lose else object_, negated=negated)
    if not (first and other):
        claim.winners, claim.losers, claim.unclear = first | other, set(), True
    elif clitic is False and "che" in s.norms[faced:head] and not lose:
        claim.unclear = True  # «affrontò Y che vinse»: chi abbia vinto resta incerto
    return claim


def _noun_sides(s: Sentence, persons: dict, places: set[int], start: int) -> tuple[dict, dict]:
    """«la vittoria di X su Y», «la sconfitta di Y da parte di X»."""
    found: dict[str, set] = {"of": set(), "against": set(), "by": set()}
    unknown = {"of": False, "against": False, "by": False}
    norms, current, i = s.norms, None, start
    while i < len(norms):
        word = norms[i]
        if i in persons:
            a, b = persons[i]
            if current:
                found[current].add((a, b))
            i = b
            continue
        if word in ("di", "del", "dei", "delle", "degli", "della") and current is None:
            current = "of"
        elif word in _AGAINST:
            current = "against"
        elif word in _BY:
            current = "by"
        elif i in places or word in _FILLER or word in _PLACE_PREP or s.words[i].num is not None or word == "parte":
            pass
        elif s.words[i].cap and current:
            unknown[current] = True
        else:
            break
        i += 1
    return found, unknown


# --- giudizio di una frase rispetto a un concetto ------------------------------------------------------


@dataclass
class Evidence:
    sentence: Sentence
    elements: set[str]
    covered: set[str] = field(default_factory=set)  # relazioni affermate nel verso giusto
    wrong: Reason | None = None
    unclear: set[str] = field(default_factory=set)
    ambiguous: bool = False


def _ids(spans: set[tuple[int, int]], s: Sentence, concept: str) -> set[str]:
    return {m.element for m in s.matches if m.concept == concept and (m.start, m.end) in spans}


def _sides(claim: Claim, s: Sentence, g: Grid, r: Relation) -> tuple[bool, bool] | None:
    """(c'è qualcosa al posto giusto, c'è qualcosa al posto sbagliato); None se l'affermazione non riguarda r."""
    subjects, objects = set(r.subjects), set(r.objects)
    winners, losers = _ids(claim.winners, s, g.concept.concept_id), _ids(claim.losers, s, g.concept.concept_id)
    # un protagonista di un altro episodio (Bruto, per Azio): non si parla di questa relazione
    if (claim.winners and not winners) or (claim.losers and not losers):
        return None
    if (claim.unknown_winner and not winners) or (claim.unknown_loser and not losers):
        return None
    mine = lambda spans: all(_ids({p}, s, g.concept.concept_id) & (subjects | objects) for p in spans)  # noqa: E731
    if not (mine(claim.winners) and mine(claim.losers)):
        return None
    right = bool(winners & subjects) or bool(losers & objects)
    wrong = bool(winners & objects) or bool(losers & subjects)
    return right, wrong


def _crosses(claim: Claim, s: Sentence, g: Grid, r: Relation) -> bool:
    """L'affermazione mette di fronte le due parti della relazione (in un verso o nell'altro)."""
    w, lo = _ids(claim.winners, s, g.concept.concept_id), _ids(claim.losers, s, g.concept.concept_id)
    a, b = set(r.subjects), set(r.objects)
    return _sides(claim, s, g, r) is not None and bool((w & a and lo & b) or (w & b and lo & a))


def _relation_lemmas(r: Relation) -> set[str]:
    out: set[str] = set()
    for form in r.any_of:
        norm = _norm_form(form)
        if len(norm) == 1:
            out |= _forms(norm[0])
    return out


def _relation_phrases(r: Relation) -> list[str]:
    return [" ".join(n) for n in (_norm_form(f) for f in r.any_of) if len(n) > 1]


def _verb_positions(s: Sentence, r: Relation) -> list[int]:
    lemmas = _relation_lemmas(r)
    out = [i for i, w in enumerate(s.norms) if w in lemmas]
    flat = " ".join(s.norms)
    for phrase in _relation_phrases(r):
        at = flat.find(phrase)
        if at >= 0:
            out.append(flat[:at].count(" "))
    return sorted(set(out))


def _negated_at(s: Sentence, i: int) -> bool:
    n = s.norms
    k = i - 1
    while k >= 0 and n[k] in _AUX_ACTIVE | _AUX_PASSIVE | {"si", "gli", "le", "lo", "la", "li"}:
        k -= 1
    return k >= 0 and n[k] == "non"


def _other_relation(s: Sentence, g: Grid, r: Relation, found: set[str], before: set[str], ev: Evidence) -> None:
    """Relazioni diverse da DEFEATS: servono il verbo (o la locuzione) e le parti."""
    verbs = _verb_positions(s, r)
    if not verbs:
        return
    subjects, objects = set(r.subjects), set(r.objects)
    spans = {m.element: m.start for m in s.matches if m.concept == g.concept.concept_id}
    if r.kind is RelationKind.ALLIES:
        if len(found & subjects) < 2 and not found & objects:
            return
    elif r.kind is RelationKind.GIVES:
        if not found & objects:
            return
        titled = "titolo" in s.norms or "nome" in s.norms
        if not titled and not any(spans[o] > v for o in found & objects for v in verbs):
            return
        if any(spans[x] and s.norms[spans[x] - 1] in ("al", "a") and spans[x] > verbs[0] for x in found & subjects):
            ev.wrong = Reason.REVERSED_RELATION
            return
    else:
        successors, predecessors = list(found & subjects), list(found & objects)
        if not successors and not predecessors:
            return
        if any(s.norms[spans[x] - 1] in ("a", "ad") for x in successors if spans[x]) or (
                not successors and any(s.norms[spans[x] - 1] not in ("a", "ad", "di") and spans[x] > verbs[0]
                                       for x in predecessors if spans[x])):
            ev.wrong = Reason.REVERSED_RELATION
            return
        if not successors:
            return
    if all(_negated_at(s, v) for v in verbs):  # «non si proclamò re, ma il Senato gli diede…» non è una negazione
        ev.wrong = Reason.NEGATED_RELATION
        return
    present = before | found
    if subjects <= present or (r.kind is RelationKind.GIVES and subjects & present):
        ev.covered.add(r.id)


# --- somma delle prove -----------------------------------------------------------------------------------


def _has_verb(s: Sentence) -> bool:
    taken = {i for m in s.matches for i in range(m.start, m.end)}
    for i, w in enumerate(s.words):
        if i in taken or w.num is not None:
            continue
        if w.norm in _COMMON_VERBS and not (w.norm == "e" and len(s.words) <= i + 1) and w.norm != "e":
            return True
        if _VERB_SHAPE.search(w.norm):
            return True
    return False


def _question_owner(turn: TurnInput, grids: list[Grid]) -> str | None:
    if turn.concept_id:
        return turn.concept_id
    if turn.question is None:
        return None
    for g in grids:
        if any(q.id == turn.question.id for q in g.concept.questions):
            return g.concept.concept_id
    for g in grids:
        ids = set(g.items) | {r.id for r in g.concept.relations}
        if set(turn.question.asks) & ids:
            return g.concept.concept_id
    return None


def _relevant(g: Grid, s: Sentence, claims: list[Claim]) -> bool:
    """La frase parla di questo concetto di suo: elemento distintivo o le due parti di una sua relazione."""
    cid = g.concept.concept_id
    if any(m.concept == cid and g.items[m.element].distinctive for m in s.matches):
        return True
    if any(_crosses(c, s, g, r) for c in claims for r in g.concept.relations if r.kind is RelationKind.DEFEATS):
        return True
    # «ricevette il titolo di Augusto»: il titolo nominato come tale è già la relazione, anche senza chi lo dà
    named = {m.element for m in s.matches if m.concept == cid}
    return "titolo" in s.norms and any(r.kind is RelationKind.GIVES and named & set(r.objects)
                                       and _verb_positions(s, r) for r in g.concept.relations)


def _elsewhere(g: Grid, grids: list[Grid], s: Sentence) -> bool:
    """La frase sta su un altro episodio: nomina un suo luogo o una sua data e niente di distintivo di questo."""
    cid = g.concept.concept_id
    if any(m.concept == cid and g.items[m.element].distinctive for m in s.matches):
        return False
    return any(m.concept != cid and h.items[m.element].distinctive
               and h.items[m.element].element.kind is ElementKind.PLACE
               for m in s.matches for h in grids if h.concept.concept_id == m.concept)


def _unknown_place(s: Sentence) -> bool:
    taken = {i for m in s.matches for i in range(m.start, m.end)}
    return any(s.words[i].cap and s.words[i - 1].norm in _PLACE_PREP and i not in taken for i in range(1, len(s.words)))


def _stranger(s: Sentence) -> bool:
    """La frase nomina, non all'inizio, qualcuno che il materiale non ha: parla probabilmente d'altro."""
    taken = {i for m in s.matches for i in range(m.start, m.end)}
    return any(w.cap and i and i not in taken and w.norm not in _COMMON_VERBS and w.num is None
               and s.words[i - 1].norm not in _PLACE_PREP for i, w in enumerate(s.words))


def _date_contrast(g: Grid, grids: list[Grid], s: Sentence, affirmed: bool) -> bool:
    """Data diversa in una frase che identifica solo questo concetto e contiene una sola data."""
    mine = [v for i in g.items.values() if i.element.kind is ElementKind.DATE for v in i.values]
    dates = [w for w in s.words if w.num is not None and not w.day and (w.era or w.num >= 10)]
    relative = any(w in ("poi", "successivo", "seguente", "precedente") for w in s.norms) or any(
        a in ("anno", "anni") and b in ("dopo", "prima") for a, b in zip(s.norms, s.norms[1:], strict=False))
    if not mine or len(dates) != 1 or s.date_doubt or relative:
        return False
    stated = dates[0]
    if any(stated.num == n and (stated.era is None or era is None or stated.era == era) for n, era in mine):
        return False
    norms = s.norms

    def anchors(h: Grid) -> bool:
        ms = [m for m in s.matches if m.concept == h.concept.concept_id
              and h.items[m.element].element.kind is not ElementKind.DATE
              and not (m.start and norms[m.start - 1] in ("dopo", "prima"))
              and not (m.start > 1 and norms[m.start - 2] in ("dopo", "prima"))]
        # un nome solo («il Senato») non identifica l'episodio: serve un luogo, una cosa o la relazione affermata
        if any(h.items[m.element].distinctive and h.items[m.element].element.kind is not ElementKind.NAME
               for m in ms) or (h is g and affirmed):
            return True
        kinds = {h.items[m.element].element.kind for m in ms}
        return len({m.element for m in ms}) >= 2 and ElementKind.TERM in kinds

    return anchors(g) and not any(anchors(h) for h in grids if h is not g)


def collect(grids: list[Grid], turns: list[tuple[TurnInput, list[Sentence]]]) -> dict[str, list[Evidence]]:
    out: dict[str, list[Evidence]] = {g.concept.concept_id: [] for g in grids}
    near = NearNames(grids)
    for turn, sents in turns:
        owner = _question_owner(turn, grids)
        context: set[str] = set()  # concetti di cui parlava la frase precedente
        previous: dict[tuple[str, str], tuple[set, set]] = {}
        for s in sents:
            claims = find_claims(s, grids)
            unclear = near.unclear(s)
            relevant = {g.concept.concept_id for g in grids if _relevant(g, s, claims)}
            if not relevant and (claims or s.corrected):
                relevant = set(context)
            if owner:
                relevant.add(owner)
            for g in grids:
                cid = g.concept.concept_id
                if (turn.concept_id and cid != turn.concept_id) or cid not in relevant:
                    continue
                found = {m.element for m in s.matches if m.concept == cid}
                ev = Evidence(s, found, unclear={e for c, e in unclear if c == cid})
                before = set().union(*(x.elements for x in out[cid] if x.sentence.turn == s.turn), set())
                elsewhere = owner != cid and _elsewhere(g, grids, s)
                if owner != cid and found and all(g.items[e].element.kind is ElementKind.NAME for e in found) \
                        and _stranger(s) and not any(_crosses(c, s, g, r) for c in claims for r in g.concept.relations
                                                     if r.kind is RelationKind.DEFEATS):
                    continue
                for r in g.concept.relations:
                    if elsewhere:
                        break
                    if r.kind is RelationKind.DEFEATS:
                        _judge_defeat(g, r, s, claims, ev, before, owner == cid, previous)
                    else:
                        _other_relation(s, g, r, found, before, ev)
                if ev.wrong is None and _date_contrast(g, grids, s, bool(ev.covered)):
                    ev.wrong = Reason.DIFFERENT_DATE
                if ev.elements or ev.covered or ev.wrong or ev.unclear or ev.ambiguous:
                    out[cid].append(ev)
            context = relevant if relevant else context
        # un nome storpiato senza altri appigli: resta come segnale
        for s in sents:
            for cid, element in near.unclear(s):
                if (turn.concept_id in (None, cid)) and not any(x.sentence is s for x in out[cid]):
                    out[cid].append(Evidence(s, set(), unclear={element}))
    return out


def _judge_defeat(g: Grid, r: Relation, s: Sentence, claims: list[Claim], ev: Evidence, before: set[str],
                  asked: bool, previous: dict) -> None:
    cid = g.concept.concept_id
    subjects, objects = set(r.subjects), set(r.objects)
    anchored = asked or any(g.items[e].distinctive for e in ev.elements | before if e in g.items)
    for claim in claims:
        sides = _sides(claim, s, g, r)
        if sides is None:
            continue
        right, wrong = sides
        winners, losers = _ids(claim.winners, s, cid), _ids(claim.losers, s, cid)
        if not (anchored or _crosses(claim, s, g, r)):
            continue
        if claim.negated:
            right, wrong = wrong, right
        if claim.unclear or (right and wrong) or (wrong and not anchored and _unknown_place(s)):
            ev.ambiguous = True
        elif wrong:
            ev.wrong = Reason.NEGATED_RELATION if claim.negated else Reason.REVERSED_RELATION
            previous[(cid, r.id)] = (winners, losers)
        elif right:
            present = before | ev.elements
            both = (winners | present) & subjects and (losers | present) & objects
            if not claim.negated and both:
                ev.covered.add(r.id)
    if s.corrected and (cid, r.id) in previous and not ev.wrong:
        # «è il contrario» rovescia l'affermazione di prima; «anzi, Ottaviano» sostituisce il vincitore
        named = ev.elements & subjects
        if s.inverts or (named and not claims):
            ev.covered.add(r.id)
            ev.elements |= set().union(*previous[(cid, r.id)])


@dataclass
class Verdict:
    status: ObservationStatus
    reason: Reason
    missing: list[str]
    used: list[Evidence]
    self_corrected: bool = False


def _required(g: Grid, turns: list[tuple[TurnInput, list[Sentence]]], used: list[Evidence]) -> tuple[set, set]:
    """Elementi e relazioni richiesti: essenziali più quelli chiesti, meno quelli già dati dalla domanda."""
    elements = {e.id for e in g.concept.elements if e.essential}
    relations = {r.id for r in g.concept.relations}
    asked = [turns[x.sentence.turn][0].question for x in used]
    if asked and all(q is not None and q.asks for q in asked):
        # tutto viene da risposte a domande: si chiede ciò che le domande hanno chiesto
        elements, relations = set(), relations & set().union(*(set(q.asks) for q in asked))
    given: set[str] = set()
    for turn, _ in turns:
        q = turn.question
        if q is None or not any(x.sentence.turn == turns.index((turn, _)) for x in used):
            continue
        if not (turn.concept_id == g.concept.concept_id or any(v.id == q.id for v in g.concept.questions)):
            continue
        elements |= set(q.asks) & set(g.items)
        given |= set(q.given)
    return elements - given, relations


def judge(g: Grid, evidence: list[Evidence], turns: list[tuple[TurnInput, list[Sentence]]]) -> Verdict:
    # un turno che ne corregge un altro prevale, per i concetti di cui parla
    replaced = set()
    index = {t.turn_id: i for i, (t, _) in enumerate(turns)}
    for i, (turn, _) in enumerate(turns):
        if turn.corrects_turn_id in index and any(x.sentence.turn == i for x in evidence):
            replaced.add(index[turn.corrects_turn_id])
    evidence = [x for x in evidence if x.sentence.turn not in replaced]
    hedged = [x for x in evidence if x.sentence.hedged]
    firm = [x for x in evidence if not x.sentence.hedged]

    self_corrected, unsure = False, False
    live: list[Evidence] = []  # affermazioni sbagliate non ritirate
    for x in firm:
        right = bool(x.covered) or bool(x.sentence.corrected and x.elements and not x.wrong)
        if x.wrong:
            live.append(x)
        elif right and live:
            same_turn = [w for w in live if w.sentence.turn == x.sentence.turn]
            if same_turn and x.sentence.corrected:
                self_corrected = True
                # si ritira l'affermazione, non il contesto: luogo e avversari restano detti
                for w in same_turn:
                    x.elements |= {e for e in w.elements if g.items[e].element.kind is not ElementKind.DATE}
            elif same_turn:
                unsure = True
            live = [w for w in live if w not in same_turn and not x.covered]
    if live:
        last = live[-1]
        return Verdict(ObservationStatus.CONTRAST, last.wrong, [], [last])
    if unsure:
        return Verdict(ObservationStatus.TO_VERIFY, Reason.AMBIGUOUS, [], firm)
    used = [x for x in firm if not x.wrong]
    present = set().union(*(x.elements for x in used), set())
    covered = set().union(*(x.covered for x in used), set())
    titled = any(r.kind is RelationKind.GIVES and set(r.objects) & x.elements and "titolo" in x.sentence.norms
                 for x in used for r in g.concept.relations)
    distinctive = any(g.items[e].distinctive for e in present) or bool(covered) or titled
    asked = any(_question_owner(turns[x.sentence.turn][0], [g]) == g.concept.concept_id and x.elements for x in used)
    unclear = set().union(*(x.unclear for x in evidence), set()) - present
    if not (present or covered) or not (distinctive or asked):
        if any(x.ambiguous for x in evidence):
            return Verdict(ObservationStatus.TO_VERIFY, Reason.AMBIGUOUS, [], [x for x in evidence if x.ambiguous])
        if any(x.elements or x.covered or x.wrong for x in hedged):
            return Verdict(ObservationStatus.TO_VERIFY, Reason.HEDGED, [], hedged)
        if unclear:
            return Verdict(ObservationStatus.TO_VERIFY, Reason.UNCLEAR_NAME, [], [x for x in evidence if x.unclear])
        return Verdict(ObservationStatus.NOT_MENTIONED, Reason.NOT_MENTIONED, [], [])
    if not covered and any(x.ambiguous for x in used):
        return Verdict(ObservationStatus.TO_VERIFY, Reason.AMBIGUOUS, [], used)
    required, relations = _required(g, turns, used)
    missing = [e.id for e in g.concept.elements if e.id in required - present]
    missing += [r.id for r in g.concept.relations if r.id in relations - covered]
    used = [x for x in used if x.elements or x.covered]
    verb = any(_has_verb(x.sentence) for x in used)
    if not missing and (relations or verb):
        return Verdict(ObservationStatus.EXPOSED, Reason.ALL_PRESENT, [], used, self_corrected)
    if not missing:
        reason = Reason.NAMES_ONLY
    elif unclear & set(missing):
        reason = Reason.UNCLEAR_NAME
    else:
        reason = Reason.MISSING_PARTS if verb else Reason.NAMES_ONLY
    return Verdict(ObservationStatus.PARTIAL, reason, missing, used, self_corrected)


def _observation(g: Grid, v: Verdict, turns: list[tuple[TurnInput, list[Sentence]]]) -> Observation:
    quotes: list[StudentQuote] = []
    # prima le frasi che affermano una relazione, poi le altre; in ordine di racconto
    ranked = sorted(v.used, key=lambda x: (not (x.covered or x.wrong), -len(x.elements)))[:4]
    for x in sorted(ranked, key=lambda x: (x.sentence.turn, x.sentence.order)):
        quotes += [q for q in x.sentence.quotes if q not in quotes]
    turn_id = turns[max(x.sentence.turn for x in v.used)][0].turn_id if v.used else None
    source = []
    for ref in g.concept.refs:
        q = SourceQuote(source_id=ref.source_id, page_index=ref.page_index, quote=squash(ref.quote)[:400])
        if q not in source:
            source.append(q)
    return Observation(concept_id=g.concept.concept_id, turn_id=turn_id, status=v.status, reason=v.reason,
                       student_quotes=quotes[:8], source_quotes=source[:8], missing=v.missing,
                       self_corrected=v.self_corrected)


def _derived(concept: Concept) -> Concept:
    """Un concetto senza elementi (aggiunto o riscritto dallo studente): si ricavano dal passo citato, con le stesse
    regole prudenti. Se non bastano resta senza elementi e l'esito è «Da verificare»."""
    if concept.elements:
        return concept
    elements, relations = [], []
    ref = concept.refs[0]
    page = PageInput(source_id=ref.source_id, source_sha=ref.source_sha, page_index=ref.page_index, text=ref.quote)
    for n, sent in enumerate(sentences(tokens(ref.quote))):
        made = rule_concept(page, ref.quote, sent, number=n + 1)
        if made and not elements:
            elements, relations = made.elements, made.relations
    return concept.model_copy(update={"elements": elements, "relations": relations})


def compare(request: CompareRequest) -> CompareOutput:
    grids = build_grid([_derived(c) for c in request.concepts])
    turns: list[tuple[TurnInput, list[Sentence]]] = []
    read = unread = 0
    for index, turn in enumerate(request.turns):
        sents, chars, missing = read_turn(turn, index)
        read, unread = read + chars, unread + missing
        for s in sents:
            for g in grids:
                for item in g.items.values():
                    s.matches += [Match(a, b, g.concept.concept_id, item.element.id) for a, b in _find(s.words, item)]
            # «Antonio o Ottaviano»: chi parla non sa quale dei due
            for i, w in enumerate(s.words):
                if w.norm == "o" and any(m.end == i for m in s.matches) and any(m.start == i + 1 for m in s.matches):
                    s.hedged = True
        turns.append((turn, sents))
    evidence = collect(grids, turns)
    unreadable = read == 0 or unread > read
    out = []
    for g in grids:
        cid = g.concept.concept_id
        if not g.items:
            verdict = Verdict(ObservationStatus.TO_VERIFY, Reason.NOT_COMPARABLE, [], [])
        else:
            verdict = judge(g, evidence[cid], turns)
        if verdict.status is ObservationStatus.NOT_MENTIONED and unreadable:
            verdict = Verdict(ObservationStatus.TO_VERIFY, Reason.UNRESOLVED_TEXT, [], [])
        out.append(_observation(g, verdict, turns))
    return CompareOutput(observations=out)
