"""Scorer deterministico delle prove (S1-14).

Confronta le bozze decise di una prova con i valori attesi per campo
(synthetic/<caso>.expected.json), scritti a mano e indipendenti dal replay.
Vale allo stesso modo per prove assistite e manuali.

Regole:
- Si valutano le bozze confermate o lasciate esplicitamente da chiarire; le scartate no.
- Abbinamento: stesso tipo, poi sovrapposizione di esercizi o pagine.
- Per ogni campo atteso (tipo, materia, scadenza, pagine, esercizi; il titolo è testo libero):
  atteso presente e bozza vuota = omissione; atteso vuoto e bozza piena, o valori diversi = dato inventato.
- Elemento atteso senza bozza: un'omissione per ogni suo campo non vuoto.
- Bozza senza elemento atteso: un dato inventato per ogni suo campo non vuoto.
- Conferma corretta: bozza confermata, abbinata, senza omissioni né dati inventati.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCORED_FIELDS = ("kind", "subject", "due", "pages", "exercises")


@dataclass
class Score:
    correct_confirmations: int = 0
    omissions: int = 0
    invented: int = 0
    details: list[dict[str, Any]] = field(default_factory=list)


def _norm(name: str, value: Any) -> Any:
    if value in (None, "", []):
        return None
    if name == "subject":
        return str(value).strip().casefold()
    if name == "due":
        out = {"kind": value.get("kind")}
        if value.get("kind") == "KNOWN":
            out["date"] = value.get("date")
            if value.get("time"):
                out["time"] = value.get("time")
        return out
    if name == "pages":
        return (int(value["from"]), int(value["to"]))
    if name == "exercises":
        return sorted(str(x).strip().casefold() for x in value)
    return value


def _overlap(a: dict, b: dict) -> int:
    ex_a, ex_b = _norm("exercises", a.get("exercises")), _norm("exercises", b.get("exercises"))
    score = len(set(ex_a or []) & set(ex_b or []))
    pa, pb = _norm("pages", a.get("pages")), _norm("pages", b.get("pages"))
    if pa and pb and pa[0] <= pb[1] and pb[0] <= pa[1]:
        score += 1
    return score


def score(drafts: list[dict], expected_items: list[dict]) -> Score:
    """drafts: [{"status", "deferred", "fields"}]; expected_items: elementi di expected.json."""
    decided = [d for d in drafts if d["status"] == "CONFIRMED" or (d["status"] == "TO_CONFIRM" and d["deferred"])]
    result = Score()
    free = list(range(len(decided)))
    for item in expected_items:
        candidates = [i for i in free if decided[i]["fields"].get("kind") == item["kind"]]
        if not candidates:
            n = sum(1 for f in SCORED_FIELDS if _norm(f, item.get(f)) is not None)
            result.omissions += n
            result.details.append({"item": item["key"], "matched": False, "omissions": n})
            continue
        best = max(candidates, key=lambda i: (_overlap(decided[i]["fields"], item), -i))
        free.remove(best)
        d = decided[best]
        om = inv = 0
        for f in SCORED_FIELDS:
            exp, got = _norm(f, item.get(f)), _norm(f, d["fields"].get(f))
            if exp is not None and got is None:
                om += 1
            elif exp != got:
                inv += 1
        result.omissions += om
        result.invented += inv
        ok = d["status"] == "CONFIRMED" and om == 0 and inv == 0
        result.correct_confirmations += int(ok)
        result.details.append({"item": item["key"], "matched": True, "omissions": om, "invented": inv, "correct": ok})
    for i in free:
        n = sum(1 for f in SCORED_FIELDS if _norm(f, decided[i]["fields"].get(f)) is not None)
        result.invented += n
        result.details.append({"item": None, "matched": False, "invented": n})
    return result
