"""Motore di adattamento (CR-003 I9). Funzione pura: stessi tentativi, stessa politica e stesso giorno danno sempre la
stessa proposta, qualunque sia l'ordine di arrivo. Nessun modello, nessun database, nessuna stima.

Una prova è una sessione su un esercizio dell'abilità e vale il suo primo tentativo valutato. Si applica la prima regola
pertinente della tabella. La motivazione cita solo ciò che è registrato: un singolo errore non diventa un'etichetta.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from passo_contracts.api import Autonomy, ErrorKind, NextAction, Outcome

AUTONOMOUS = (Autonomy.ALONE, Autonomy.ALLOWED_TOOLS)


@dataclass(frozen=True)
class Policy:
    """Ipotesi di prodotto, da rivedere con le prove sul campo."""

    version: str = "2026-12-23.1"
    check_questions: int = 2
    intervals: tuple[int, ...] = (1, 3, 7)  # giorni, per riuscite autonome in giorni distinti
    error_window: int = 3
    distinct_days: int = 2


@dataclass(frozen=True)
class Trial:
    session_id: str
    attempt_id: str
    exercise_id: str
    day: date  # nel fuso dello studente
    at: datetime
    level: int
    outcome: Outcome  # NOT_ASSESSED: nessun tentativo ancora valutabile
    autonomy: Autonomy
    to_clarify: bool = False
    error: ErrorKind | None = None  # solo se confermato dallo studente

    @property
    def unclear(self) -> bool:
        return self.to_clarify or self.outcome is Outcome.NOT_ASSESSED

    @property
    def right_alone(self) -> bool:
        return not self.unclear and self.outcome is Outcome.CORRECT and self.autonomy in AUTONOMOUS


@dataclass(frozen=True)
class SkillSpec:
    pools: Mapping[int, Sequence[str]]  # esercizi equivalenti per livello, nell'ordine in cui proporli
    first: str  # esercizio guidato a passaggi


@dataclass(frozen=True)
class Check:
    """Prova iniziale scelta dallo studente. answered: prove fatte da quando è iniziata."""

    active: bool = False  # iniziata oggi e non chiusa
    ended: bool = False
    answered: int = 0


@dataclass(frozen=True)
class Decision:
    action: NextAction
    rule: int
    proposed_on: date
    level: int
    exercise_id: str | None = None
    based_on: tuple[str, ...] = ()
    session_id: str | None = None
    error: ErrorKind | None = None
    question: int | None = None


@dataclass(frozen=True)
class History:
    trials: Iterable[Trial]
    used: Mapping[str, datetime] = field(default_factory=dict)  # ultima apertura di ogni esercizio
    check: Check = Check()


def _days(trials: Iterable[Trial]) -> int:
    return len({t.day for t in trials})


def _tail(trials: Sequence[Trial]) -> list[Trial]:
    """Riuscite autonome consecutive in fondo all'elenco."""
    out: list[Trial] = []
    for t in reversed(trials):
        if not t.right_alone:
            break
        out.append(t)
    return out[::-1]


def _streak_days(trials: Sequence[Trial]) -> int:
    """Per gli intervalli i dati mancanti si ignorano: né una riuscita autonoma né un'interruzione."""
    known = [t for t in trials if not t.unclear
             and not (t.outcome is Outcome.CORRECT and t.autonomy is Autonomy.UNKNOWN)]
    return _days(_tail(known))


def _level(trials: Sequence[Trial], top: int, policy: Policy) -> int:
    """Livello consolidato: si sale solo con riuscite autonome su quel livello in giorni diversi. Non si scende."""
    level = 1
    while level < top and _days(t for t in trials if t.level == level + 1 and t.right_alone) >= policy.distinct_days:
        level += 1
    return level


def decide(history: History, skill: SkillSpec, policy: Policy, as_of: date) -> Decision:
    trials = sorted({t.session_id: t for t in history.trials}.values(), key=lambda t: (t.day, t.at, t.session_id))
    top = max(skill.pools)
    level = _level(trials, top, policy)

    def pick(at_level: int) -> str:
        pool = list(skill.pools[at_level])
        never = [e for e in pool if e not in history.used]
        return never[0] if never else min(pool, key=lambda e: (history.used[e], pool.index(e)))

    def ask(action: NextAction, rule: int, about: Trial) -> Decision:
        """Serve una risposta dello studente. Se non la sa, può sempre fare una prova nuova."""
        return Decision(action, rule, as_of, level, pick(level), (about.attempt_id,), about.session_id)

    def propose(action: NextAction, rule: int, why: Sequence[Trial], *, days: int = 1, at_level: int = level,
                error: ErrorKind | None = None) -> Decision:
        return Decision(action, rule, max(why[-1].day + timedelta(days=days), as_of), at_level, pick(at_level),
                        tuple(t.attempt_id for t in why), error=error)

    last = trials[-1] if trials else None
    if last and last.unclear:
        return ask(NextAction.CLARIFY, 1, last)

    check = history.check
    if check.active and not check.ended and check.answered < policy.check_questions:
        return Decision(NextAction.INITIAL_CHECK, 2, as_of, 1, pick(1), question=check.answered + 1)
    if last is None:
        if check.ended:
            return Decision(NextAction.FIRST_EXERCISE, 2, as_of, 1, skill.first)
        return Decision(NextAction.INITIAL_CHECK, 2, as_of, 1, pick(1), question=1)

    if last.outcome is Outcome.CORRECT and last.autonomy is Autonomy.UNKNOWN:
        return ask(NextAction.ASK_HOW, 6, last)

    if last.level > level:  # sfida: valutata a parte, non tocca il livello raggiunto
        if last.right_alone:
            return propose(NextAction.CHALLENGE, 7, [last], at_level=last.level)
        return propose(NextAction.BACK_TO_LEVEL, 7, [last])

    # Chi torna a un livello già superato fa solo esercizio: la proposta guarda le prove del livello raggiunto.
    ordinary = [t for t in trials if t.level == level and not t.unclear]
    latest = ordinary[-1]

    window = ordinary[-policy.error_window:]
    same = [t for t in window if latest.error and t.error is latest.error]
    if latest.outcome is not Outcome.CORRECT and _days(same) >= policy.distinct_days:
        return propose(NextAction.CHANGE_EXPLANATION, 3, same, error=latest.error)
    if latest.outcome is not Outcome.CORRECT:
        return propose(NextAction.ANOTHER_EXAMPLE, 4, [latest])
    if latest.autonomy is Autonomy.UNKNOWN:
        return ask(NextAction.ASK_HOW, 6, latest)
    if not latest.right_alone:
        return propose(NextAction.HINTS_CLOSED, 5, [latest])

    streak = _tail(ordinary)
    wait = policy.intervals[min(_streak_days(ordinary), len(policy.intervals)) - 1]
    if _days(streak) >= policy.distinct_days:
        why = [next(t for t in reversed(streak) if t.day != latest.day), latest]
        if level < top:
            return propose(NextAction.CHALLENGE, 7, why, days=wait, at_level=level + 1)
        return propose(NextAction.CHANGE_CONTEXT, 7, why, days=wait)
    return propose(NextAction.ANOTHER_DAY, 8, [latest], days=wait)
