"""Testo italiano per il motore a regole di «Ripeti con Passo»: parole, numeri, epoche, frasi (CR-004 O2/O3).

Puro e senza dipendenze. Ogni parola ricorda dove sta nel testo originale: le citazioni si copiano da lì.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace

_ERA_RE = r"(?<![^\W\d_])(?:(?i:a\.\s?c\b\.?|d\.\s?c\b\.?)|aC\b|dC\b|AC\b|DC\b)"
_TOKEN_RE = re.compile(rf"{_ERA_RE}|[^\W\d_]+|\d+|[.!?;:,…()«»\"]")
_PUNCT = set(".!?;:,…()«»\"")

MONTHS = {"gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
          "ottobre", "novembre", "dicembre"}


@dataclass(frozen=True)
class Tok:
    norm: str
    start: int
    end: int
    cap: bool = False  # iniziale maiuscola nell'originale
    punct: bool = False
    num: int | None = None  # valore, per i numeri
    era: str | None = None  # "aC" o "dC", per i numeri seguiti dall'epoca
    day: bool = False  # giorno del mese: non è un anno


def fold(word: str) -> str:
    """Minuscole e senza accenti."""
    d = unicodedata.normalize("NFD", word.lower())
    return "".join(c for c in d if unicodedata.category(c) != "Mn")


def stem(word: str) -> str:
    """Radice leggera: toglie la vocale finale delle parole lunghe (singolare, plurale, genere)."""
    return word[:-1] if len(word) > 4 and word[-1] in "aeio" else word


# --- numeri in lettere --------------------------------------------------------------------------------

_UNITS = {"uno": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9}
_TEENS = {"dieci": 10, "undici": 11, "dodici": 12, "tredici": 13, "quattordici": 14, "quindici": 15, "sedici": 16,
          "diciassette": 17, "diciotto": 18, "diciannove": 19}
_TENS = {"venti": 20, "trenta": 30, "quaranta": 40, "cinquanta": 50, "sessanta": 60, "settanta": 70,
         "ottanta": 80, "novanta": 90}


def _below_100(w: str) -> int | None:
    if w in _UNITS:
        return _UNITS[w]
    if w in _TEENS:
        return _TEENS[w]
    for tens, value in _TENS.items():
        if w == tens:
            return value
        for head in (tens, tens[:-1]):  # ventuno, ventotto, trentuno
            if w.startswith(head) and w[len(head):] in _UNITS:
                return value + _UNITS[w[len(head):]]
    return None


def _below_1000(w: str) -> int | None:
    m = re.match(r"^(due|tre|quattro|cinque|sei|sette|otto|nove)?cento(.*)$", w)
    if not m:
        return _below_100(w)
    total = 100 * (_UNITS[m.group(1)] if m.group(1) else 1)
    if not m.group(2):
        return total
    rest = _below_100(m.group(2))
    return None if rest is None else total + rest


def word_number(w: str) -> int | None:
    """«quarantatre» -> 43, «millenovecentoquattordici» -> 1914. Non riconosce «un» e «una»."""
    m = re.match(r"^(mille|(due|tre|quattro|cinque|sei|sette|otto|nove)mila)(.*)$", w)
    if not m:
        return _below_1000(w)
    total = 1000 * (_UNITS[m.group(2)] if m.group(2) else 1)
    if not m.group(3):
        return total
    rest = _below_1000(m.group(3))
    return None if rest is None else total + rest


def _numbers(toks: list[Tok]) -> list[Tok]:
    """Unisce «mille novecento quattordici», poi attacca al numero l'epoca che lo segue."""
    out: list[Tok] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        value = int(t.norm) if t.norm.isdigit() and len(t.norm) <= 6 else (None if t.punct else word_number(t.norm))
        if value is None:
            out.append(t)
            i += 1
            continue
        end, j = t.end, i + 1
        while j < len(toks) and not t.norm.isdigit() and value % 100 == 0:
            nxt = None if toks[j].punct else word_number(toks[j].norm)
            if nxt is None or nxt >= (1000 if value % 1000 == 0 else 100):
                break
            value, end, j = value + nxt, toks[j].end, j + 1
        era, day = None, False
        nxt_word = toks[j].norm if j < len(toks) else ""
        if nxt_word in ("aC", "dC"):
            era, end, j = nxt_word, toks[j].end, j + 1
        elif nxt_word in ("avanti", "prima", "dopo") and j + 1 < len(toks):
            k = j + 2 if nxt_word == "prima" and toks[j + 1].norm == "di" else j + 1
            if k < len(toks) and toks[k].norm == "cristo":
                era, end, j = ("dC" if nxt_word == "dopo" else "aC"), toks[k].end, k + 1
        elif nxt_word in MONTHS and value <= 31:
            day = True
        prev = out[-1].norm if out else ""
        small_word = not t.norm.isdigit() and value <= 10 and era is None and not day
        if small_word and prev not in ("nel", "del", "dal", "al", "anno"):
            out.append(t)
            i += 1
            continue
        out.append(replace(t, norm=str(value), end=end, num=value, era=era, day=day))
        i = j
    return out


def tokens(text: str) -> list[Tok]:
    out: list[Tok] = []
    for m in _TOKEN_RE.finditer(text):
        raw = m.group(0)
        if raw in _PUNCT:
            out.append(Tok(raw, m.start(), m.end(), punct=True))
            continue
        compact = re.sub(r"[.\s]", "", raw)
        if compact.lower() in ("ac", "dc") and re.match(_ERA_RE, text[m.start():]):
            out.append(Tok(compact[0].lower() + "C", m.start(), m.end()))
            continue
        out.append(Tok(fold(raw), m.start(), m.end(), cap=raw[0].isupper()))
    return _numbers(out)


# --- frasi ---------------------------------------------------------------------------------------------


def sentences(toks: list[Tok]) -> list[list[Tok]]:
    """Frasi separate da punto, punto esclamativo o interrogativo. La punteggiatura finale resta nella frase."""
    out: list[list[Tok]] = [[]]
    for t in toks:
        out[-1].append(t)
        if t.norm in (".", "!", "?", "…"):
            out.append([])
    return [s for s in out if any(not t.punct for t in s)]


def span_text(text: str, toks: list[Tok]) -> str:
    """Il testo originale coperto dalle parole date, con spazi e a capo ridotti a uno."""
    return re.sub(r"\s+", " ", text[toks[0].start:toks[-1].end]).strip() if toks else ""


def body_lines(page: str) -> str:
    """Testo di una pagina senza titolo, numeri di pagina e riga di servizio. Conserva le posizioni (le righe
    scartate diventano spazi) così le citazioni restano parti esatte della pagina."""
    lines = page.split("\n")
    out = []
    first = True
    for i, line in enumerate(lines):
        s = line.strip()
        drop = not s or s.isdigit() or s.startswith("Passo ·")
        if s and first:
            first = False
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
            drop = drop or (len(s) < 60 and s[-1] not in ".!?;:," and bool(nxt) and nxt[0].isupper())
        out.append(" " * len(line) if drop else line)
    return "\n".join(out)


def edit_distance_1(a: str, b: str) -> bool:
    """Una sola lettera diversa, in più, in meno o scambiata con la vicina."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))
