"""Piano UX I4 · percorso sul libro: passaggi ricavati solo dai dati confermati dell'impegno.

La materia da sola non identifica un esercizio del catalogo, quindi «Inizia» da un blocco del piano non sceglie mai un
esercizio di Passo per somiglianza. Se ci sono pagine ed esercizi, ogni esercizio è un passaggio («Apri il libro a
pagina 142 e cerca l'esercizio 31»); se mancano, un solo passaggio che rimanda al materiale della materia, senza
riferimenti inventati. Nessun aiuto curato: restano «Chiedi a una persona», le note e i materiali scelti.
"""

from __future__ import annotations

from passo_contracts.api import Exercise, StudyStep

VERSION = "libro-1"
MAX_STEPS = 10


def exercise_id(commitment_id: object) -> str:
    return f"libro-{commitment_id}"


def is_book(exercise_id_: str) -> bool:
    return exercise_id_.startswith("libro-")


def _pages(p_from: int | None, p_to: int | None) -> str | None:
    if p_from is None:
        return None
    if p_to is None or p_to == p_from:
        return f"a pagina {p_from}"
    return f"alle pagine {p_from}–{p_to}"


def build(row: dict) -> Exercise:
    """row: la riga di app.commitment."""
    subject, title = row["subject"], row["title"]
    where = _pages(row.get("pages_from"), row.get("pages_to"))
    exercises = [e for e in (row.get("exercises") or []) if e.strip()][:MAX_STEPS]
    steps: list[StudyStep] = []
    if exercises:
        for i, ex in enumerate(exercises):
            if i == 0:
                prompt = (f"Apri il libro {where} e cerca l'esercizio {ex}." if where
                          else f"Apri il materiale di {subject} e cerca l'esercizio {ex}.")
            else:
                prompt = f"Ora l'esercizio {ex}{f', sempre {where}' if where else ''}."
            steps.append(StudyStep(id=f"es-{i + 1}", title=f"Esercizio {ex}", prompt=prompt, helps={}))
    elif where:
        steps.append(StudyStep(id="pagine", title="Sul libro",
                               prompt=f"Apri il libro {where}: «{title}».", helps={}))
    else:
        steps.append(StudyStep(id="materiale", title=f"Materiale di {subject}",
                               prompt=f"Apri il materiale di {subject}: «{title}».", helps={}))
    return Exercise(id=exercise_id(row["id"]), subject=subject, topic="Dal libro", title=title,
                    statement=title, steps=steps, content_version=VERSION,
                    reviewed=True)  # dati confermati dallo studente, nessun contenuto di Passo da rivedere
