"""Correzione di una risposta numerica con unità (CR-003 I8). Funzione pura: niente modello, niente database.

Si confronta la grandezza, non la scritta: «4 m/s²», «4,0 m/s^2» e «4 N/kg» sono la stessa risposta; «4000 g» vale
«4 kg». Quando la risposta non si può confrontare (numero illeggibile, unità assente, sconosciuta o di un'altra
grandezza) non è un errore: resta non valutata e si chiede di sistemarla. Il testo scritto non si modifica mai.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

from passo_contracts.api import AnswerIssue, ErrorKind, Outcome

Dim = tuple[int, int, int]  # esponenti di metro, chilogrammo, secondo
REL_TOL = 0.01  # arrotondamenti: 59 N vale per 58,8 N

UNITS: dict[str, tuple[float, Dim]] = {
    "m": (1, (1, 0, 0)), "km": (1e3, (1, 0, 0)), "dm": (1e-1, (1, 0, 0)), "cm": (1e-2, (1, 0, 0)),
    "mm": (1e-3, (1, 0, 0)),
    "kg": (1, (0, 1, 0)), "hg": (1e-1, (0, 1, 0)), "g": (1e-3, (0, 1, 0)), "mg": (1e-6, (0, 1, 0)),
    "s": (1, (0, 0, 1)), "sec": (1, (0, 0, 1)), "min": (60, (0, 0, 1)), "h": (3600, (0, 0, 1)),
    "N": (1, (1, 1, -2)), "kN": (1e3, (1, 1, -2)),
    "J": (1, (2, 1, -2)), "kJ": (1e3, (2, 1, -2)),
    "Pa": (1, (-1, 1, -2)), "hPa": (1e2, (-1, 1, -2)), "kPa": (1e3, (-1, 1, -2)),
    "L": (1e-3, (3, 0, 0)), "l": (1e-3, (3, 0, 0)), "mL": (1e-6, (3, 0, 0)), "ml": (1e-6, (3, 0, 0)),
}
# Nomi per esteso e abbreviazioni scolastiche → simbolo.
WORDS = {
    "metro": "m", "metri": "m", "chilometro": "km", "chilometri": "km", "centimetro": "cm", "centimetri": "cm",
    "chilogrammo": "kg", "chilogrammi": "kg", "chilo": "kg", "chili": "kg", "grammo": "g", "grammi": "g",
    "secondo": "s", "secondi": "s", "minuto": "min", "minuti": "min", "ora": "h", "ore": "h",
    "newton": "N", "joule": "J", "pascal": "Pa", "litro": "L", "litri": "L",
}
# Maiuscole sbagliate senza ambiguità tra le unità usate qui: «n», «j», «KG», «pa».
LOOSE = {"n": "N", "j": "J", "pa": "Pa", "kn": "kN", "kj": "kJ", "kpa": "kPa", "hpa": "hPa", "m": "m", "s": "s",
         "kg": "kg", "km": "km", "g": "g", "cm": "cm", "h": "h"}

_NUMBER = re.compile(
    r"^(?:[A-Za-zρ]{1,2}\s*=\s*)?"  # «a = 4 m/s²»
    r"(?P<sign>[+-]?)\s*(?P<num>\d+(?:[ .,]\d+)*)"
    r"(?:\s*(?:[x*×·]\s*10\s*\^?\s*|[eE])(?P<exp>[+-]?\d+))?\s*(?P<unit>.*)$", re.DOTALL)
_TOKEN = re.compile(r"\s*(?:(?P<op>[/*·])|(?P<name>[A-Za-z]+)\s*(?:\^?\s*(?P<exp>[+-]?\d+))?)")
_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


@dataclass(frozen=True)
class Solution:
    value: float
    unit: str
    tolerance: float = REL_TOL
    mistakes: tuple[tuple[ErrorKind, float], ...] = ()  # risultati di errori tipici, nell'unità della soluzione


@dataclass(frozen=True)
class Grade:
    outcome: Outcome
    issue: AnswerIssue | None = None
    error: ErrorKind | None = None  # ipotesi: la conferma tocca allo studente
    normalized: str | None = None  # la risposta nell'unità della soluzione: serve al controllo, non la sostituisce


def _clean(text: str) -> str:
    # Gli esponenti in apice diventano ^n prima di NFKC, che li appiattirebbe («10³» → «103»).
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+", lambda m: "^" + m.group().translate(_SUPERSCRIPT), text)
    t = unicodedata.normalize("NFKC", t).replace("−", "-").replace("–", "-").replace("⋅", "·").replace("∙", "·")
    return t.strip().rstrip(".").strip()


def _readings(num: str) -> list[float]:
    """Letture possibili di un numero scritto all'italiana. «1.000» può essere mille o uno: tornano entrambe, la prima
    è quella decimale. «0.004» no: è solo
    decimale. Vuota: scrittura non valida («1,2,3»)."""
    groups = re.fullmatch(r"[1-9]\d{0,2}(?:[ .]\d{3})+(?:,\d+)?", num)
    out: list[float] = []
    if re.fullmatch(r"\d+(?:[.,]\d+)?", num):
        out.append(float(num.replace(",", ".")))
    if groups:
        out.append(float(re.sub(r"[ .]", "", num).replace(",", ".")))
    return out


def parse_unit(text: str) -> tuple[float, Dim] | None:
    """Fattore verso le unità base e dimensioni; None se c'è qualcosa che non è un'unità conosciuta."""
    t = re.sub(r"\b(?:all'|al|ogni|per)\s*", lambda m: "*" if m.group().startswith("per") else "/", text)
    t = re.sub(r"\s*\b(?:quadrato|quadrati|quadro|quadri)\b", "^2", t)
    t = re.sub(r"\s*\b(?:cubo|cubi)\b", "^3", t)
    factor, dim = 1.0, [0, 0, 0]
    pos, sign, need = 0, 1, True
    while pos < len(t):
        m = _TOKEN.match(t, pos)
        if m is None:
            return None
        pos = m.end()
        if m["op"]:
            if need:
                return None
            sign, need = (-1 if m["op"] == "/" else 1), True
            continue
        name = m["name"]
        symbol = name if name in UNITS else WORDS.get(name.lower()) or LOOSE.get(name.lower())
        if symbol is None:
            return None
        exp = sign * int(m["exp"] or 1)
        if abs(exp) > 9:
            return None
        f, d = UNITS[symbol]
        factor *= f ** exp
        dim = [a + b * exp for a, b in zip(dim, d, strict=True)]
        sign, need = 1, False
    return None if need else (factor, (dim[0], dim[1], dim[2]))


def _fmt(x: float) -> str:
    return f"{x:.6g}".replace(".", ",")


def grade(answer: str, solution: Solution) -> Grade:
    text = _clean(answer)
    if not text:
        return Grade(Outcome.NOT_ASSESSED)
    m = _NUMBER.match(text)
    values = _readings(m["num"]) if m else []
    if not m or not values:
        return Grade(Outcome.NOT_ASSESSED, AnswerIssue.NUMBER_UNREADABLE)
    if not m["unit"].strip():
        return Grade(Outcome.NOT_ASSESSED, AnswerIssue.UNIT_MISSING)
    unit = parse_unit(m["unit"])
    if unit is None:
        return Grade(Outcome.NOT_ASSESSED, AnswerIssue.UNIT_UNKNOWN)
    expected = parse_unit(_clean(solution.unit))
    assert expected is not None  # controllato al caricamento dei contenuti
    if unit[1] != expected[1]:
        return Grade(Outcome.NOT_ASSESSED, AnswerIssue.UNIT_INCOMPATIBLE)
    exp = int(m["exp"] or 0)
    if abs(exp) > 30:
        return Grade(Outcome.NOT_ASSESSED, AnswerIssue.NUMBER_UNREADABLE)
    written = [(-v if m["sign"] == "-" else v) * 10.0 ** exp for v in values]
    converted = [v * unit[0] / expected[0] for v in written]

    def close(v: float) -> bool:
        return math.isclose(v, solution.value, rel_tol=solution.tolerance)

    right = next((v for v in converted if close(v)), None)
    normalized = f"{_fmt(right if right is not None else converted[0])} {solution.unit}"
    if right is not None:
        return Grade(Outcome.CORRECT, normalized=normalized)
    # Stessa grandezza e stesso numero ma con un multiplo diverso («4 km/s²»): il calcolo torna, l'unità no.
    if any(close(v) for v in written):
        return Grade(Outcome.PARTIAL, error=ErrorKind.UNIT_MULTIPLE, normalized=normalized)
    error = next((k for k, wrong in solution.mistakes
                  if any(math.isclose(v, wrong, rel_tol=solution.tolerance) for v in converted)), None)
    return Grade(Outcome.WRONG, error=error, normalized=normalized)
