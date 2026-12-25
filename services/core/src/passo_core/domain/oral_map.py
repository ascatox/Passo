"""CR-004 O7: quali collegamenti della mappa si possono disegnare. Regole pure.

Un collegamento parte dai `links` del punto e si disegna solo se le fonti lo sostengono in modo controllabile: una
stessa persona, un luogo o un termine nominato nella frase dell'uno e in quella dell'altro. Si dice solo questo: niente
cause o conseguenze che la pagina non scrive. Le date non bastano.
"""

from __future__ import annotations

from collections.abc import Sequence

from .oral_ask import words

MAX_NAMES = 3


def _says(quotes: Sequence[list[str]], form: list[str]) -> bool:
    return any(q[i:i + len(form)] == form for q in quotes for i in range(len(q) - len(form) + 1))


def _shared(a: dict, b: dict) -> list[str]:
    """I nomi presenti in entrambe le frasi, con l'etichetta del materiale."""
    qa, qb = [words(q) for q in a["quotes"]], [words(q) for q in b["quotes"]]
    out: list[str] = []
    for e in (*a["elements"], *b["elements"]):
        if e.get("kind") == "DATE" or e["label"] in out:
            continue
        forms = [f for f in (words(x) for x in (e["label"], *e.get("any_of", []))) if f]
        if any(_says(qa, f) for f in forms) and any(_says(qb, f) for f in forms):
            out.append(e["label"])
    return out[:MAX_NAMES]


def links(concepts: Sequence[dict]) -> list[dict]:
    """concepts: {id, links, elements, quotes} in ordine di griglia; quotes sono solo le frasi ancora verificabili."""
    out = []
    for i, a in enumerate(concepts):
        for b in concepts[i + 1:]:
            if b["id"] not in a["links"] and a["id"] not in b["links"]:
                continue
            names = _shared(a, b) if a["quotes"] and b["quotes"] else []
            if names:
                out.append({"fromId": a["id"], "toId": b["id"], "names": names})
    return out
