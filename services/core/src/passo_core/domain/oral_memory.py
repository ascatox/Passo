"""CR-004 O8: la memoria tra le prove. Regole pure, senza date di sistema: «oggi» arriva da chi chiama.

**Quando si ripassa.** Un punto entra nel ripasso quando l'ultima volta non è stato spiegato da soli: esito diverso da
«spiegato», oppure con un indizio, dopo la soluzione o con un aiuto non dichiarato. Si propone dal giorno dopo; ogni
volta che poi riesce da solo l'intervallo si allunga (3 giorni, poi 7); alla terza riuscita di fila non si propone più.
Mai oltre il giorno prima della verifica, se la data è nota.

**Che cosa si confronta.** Solo due tentativi comparabili: stesso punto, stessa versione della fonte, stessa regola,
una domanda che chiede almeno le stesse cose, nessuno strumento in più. Un esito contestato non produce niente; uno
senza una frase dello studente non conta come riuscita. Nessun voto e nessun numero nelle frasi.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

INTERVALS = (1, 3, 7)  # giorni: dopo un punto da rivedere, dopo la prima e dopo la seconda riuscita da soli
SOLID = ("ALONE", "ALLOWED_TOOLS")
# CR-003: un punto si collega a una competenza solo con una mappatura dichiarata. Le competenze di oggi sono di Fisica:
# nessuna mappatura, niente inventato. Qui il punto di aggancio; le decisioni sulle competenze non leggono nulla da qui.
CONCEPT_SKILLS: dict[str, str] = {}


def skill_for(concept_id: str) -> str | None:
    return CONCEPT_SKILLS.get(concept_id)


@dataclass(frozen=True)
class Attempt:
    concept_id: str
    title: str
    source_sha: str
    day: date
    first: str
    after: str | None
    autonomy: str | None
    asks: frozenset[str]
    tools: frozenset[str]
    contested: bool
    has_excerpt: bool
    rule_version: str

    @property
    def latest(self) -> str:
        return self.after or self.first


def solid(a: Attempt) -> bool:
    """Spiegato da soli, con una frase che lo documenta."""
    return a.latest == "EXPOSED" and a.autonomy in SOLID and a.has_excerpt and not a.contested


def comparable(before: Attempt, now: Attempt) -> bool:
    return (before.concept_id == now.concept_id and before.source_sha == now.source_sha
            and before.rule_version == now.rule_version and bool(before.asks) and now.asks >= before.asks
            and now.tools <= before.tools)


@dataclass(frozen=True)
class Proposal:
    concept_id: str
    title: str
    due: date
    why: str


def _why(history: Sequence[Attempt]) -> str:
    last = history[-1]
    if solid(last):
        if len(history) > 1 and not comparable(history[-2], last):
            return "Non ho due prove confrontabili: facciamo una verifica breve."
        return "L'hai spiegato da solo: lo riprendiamo più avanti."
    if last.autonomy == "GUIDED":
        return "Avevi visto la soluzione: riprovalo con una domanda diversa."
    if last.autonomy == "WITH_HINT":
        return "Ti era servito un indizio."
    if last.autonomy == "UNKNOWN" and last.latest == "EXPOSED":  # aperto, senza dire se è servito
        return "Avevi aperto un indizio: riprovalo senza."
    if last.latest == "PARTIAL":
        return "Mancava una parte."
    if last.latest == "CONTRAST":
        return "La pagina diceva una cosa diversa."
    if last.latest == "NOT_MENTIONED":
        return "Non ne avevi ancora parlato."
    return "Serve una verifica breve: non ero sicuro di aver capito."


def propose(history: Sequence[Attempt], exam: date | None, today: date) -> Proposal | None:
    """`history`: i tentativi di un punto, dal più vecchio. None se non c'è niente da proporre."""
    if not history or history[-1].contested:
        return None
    last = history[-1]
    if all(solid(a) for a in history):
        return None  # mai stato un punto da rivedere
    streak = 0
    for a in reversed(history):
        if not solid(a):
            break
        streak += 1
    if streak >= len(INTERVALS):
        return None
    due = last.day + timedelta(days=INTERVALS[streak])
    if exam is not None:  # non oltre la vigilia; comunque dal giorno dopo l'ultima prova
        due = max(min(due, exam - timedelta(days=1)), last.day + timedelta(days=1))
    return Proposal(last.concept_id, last.title, due, _why(history))


def _thing(title: str) -> str:
    """«La battaglia di Filippi» dentro una frase."""
    first = title.split(" ", 1)[0]
    if first in ("Il", "Lo", "La", "I", "Gli", "Le") or title.startswith("L'"):
        return title[0].lower() + title[1:]
    return f"«{title}»"


def progress(earlier: Sequence[Attempt], now: Attempt) -> str | None:
    """La frase sul progresso, solo se documentata: un tentativo comparabile di un giorno prima, in cui serviva ancora
    aiuto o mancava una parte, e oggi riuscito da soli."""
    if not solid(now):
        return None
    before = next((a for a in reversed(earlier) if a.day < now.day), None)
    if before is None or before.contested or not before.has_excerpt and before.autonomy not in ("WITH_HINT", "GUIDED") \
            or not comparable(before, now):
        return None
    when = "Ieri" if (now.day - before.day).days == 1 else "L'altra volta"
    how = "da solo, con la mappa" if now.autonomy == "ALLOWED_TOOLS" else "da solo"
    if before.autonomy == "WITH_HINT":
        return f"{when} ti è servito un indizio. Oggi hai ricostruito {_thing(now.title)} {how}."
    if before.autonomy == "GUIDED":
        return f"{when} avevi visto la soluzione. Oggi hai ricostruito {_thing(now.title)} {how}."
    if before.latest == "PARTIAL":
        return f"{when} mancava una parte. Oggi hai spiegato {_thing(now.title)} per intero, {how}."
    return None
